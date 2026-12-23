"""Backend de Escucha Local (corre en Docker).

- Lee/escribe la carpeta grabaciones/ compartida con el agente de Windows.
- Procesa en cola (un hilo) las sesiones en estado "pendiente".
- Sirve la API que consume el frontend (vía nginx en /api).

No graba nada: la captura la hace el agente en Windows (Docker no ve el audio del host).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import wave

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from nucleo import procesar, teams
from nucleo.config import cargar_config, guardar_sesion, leer_sesion, marcar_estado

CFG = cargar_config()
BASE = CFG["general"]["carpeta_salida"]
NOMBRE_OK = re.compile(r"^[\w\-. ]+$")
ARCHIVOS_PUBLICOS = {"grabacion.mp4", "grabacion.m4a", "microfono.wav", "sistema.wav", "audio.wav",
                     "notas.md", "transcripcion.md", "transcripcion.srt", "transcripcion.json",
                     "teams.vtt", "teams.docx"}

app = FastAPI(title="Escucha Local", version="0.2.0")
cola: "queue.Queue[str]" = queue.Queue()
_en_cola: set[str] = set()
_lock = threading.Lock()


# ---------------------------------------------------------------------
#  utilidades
# ---------------------------------------------------------------------
def carpeta_de(sid: str) -> str:
    if not NOMBRE_OK.match(sid) or sid.startswith("."):
        raise HTTPException(400, "id de sesión inválido")
    ruta = os.path.join(BASE, sid)
    if not os.path.isfile(os.path.join(ruta, "sesion.json")):
        raise HTTPException(404, "sesión no encontrada")
    return ruta


def resumen(sid: str) -> dict:
    ruta = os.path.join(BASE, sid)
    meta = leer_sesion(ruta)
    archivos = sorted(f for f in os.listdir(ruta) if f in ARCHIVOS_PUBLICOS)
    hablantes: list[str] = []
    tj = os.path.join(ruta, "transcripcion.json")
    if os.path.exists(tj):
        try:
            with open(tj, encoding="utf-8") as f:
                hablantes = list(dict.fromkeys(s["quien"] for s in json.load(f)["segmentos"]))
        except Exception:  # noqa: BLE001
            pass
    estado = meta.get("estado") or ("listo" if "notas.md" in archivos else "grabado")
    return {
        "id": sid,
        "titulo": (meta.get("titulo") or sid).replace("_", " "),
        "modo": meta.get("modo", "reunion"),
        "inicio": meta.get("inicio"),
        "inicio_legible": meta.get("inicio_legible", ""),
        "duracion": meta.get("duracion", 0),
        "estado": "en cola" if sid in _en_cola and estado == "pendiente" else estado,
        "error": meta.get("error"),
        "diarizacion": meta.get("diarizacion"),
        "archivos": archivos,
        "hablantes": hablantes,
    }


def encolar(sid: str):
    with _lock:
        if sid in _en_cola:
            return
        _en_cola.add(sid)
    cola.put(sid)


# ---------------------------------------------------------------------
#  trabajador: procesa la cola y vigila sesiones "pendiente"
# ---------------------------------------------------------------------
def trabajador():
    while True:
        sid = cola.get()
        try:
            ruta = os.path.join(BASE, sid)
            print(f"[backend] procesando {sid}", flush=True)
            procesar.procesar_sesion(ruta, CFG, quien="backend")
            print(f"[backend] listo {sid}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"[backend] error en {sid}: {e}", flush=True)
        finally:
            with _lock:
                _en_cola.discard(sid)


def vigilante():
    """Encola lo que el agente deja en 'pendiente', y recupera 'procesando' huérfanos."""
    for sid in os.listdir(BASE):  # al arrancar: lo que quedó a medias por un reinicio
        try:
            m = leer_sesion(os.path.join(BASE, sid))
            if m.get("estado") == "procesando" and m.get("procesado_por") == "backend":
                marcar_estado(os.path.join(BASE, sid), "pendiente")
        except Exception:  # noqa: BLE001
            pass
    while True:
        try:
            for sid in os.listdir(BASE):
                sj = os.path.join(BASE, sid, "sesion.json")
                if not os.path.isfile(sj):
                    continue
                try:
                    if leer_sesion(os.path.join(BASE, sid)).get("estado") == "pendiente":
                        encolar(sid)
                except Exception:  # noqa: BLE001
                    pass
        except FileNotFoundError:
            pass
        time.sleep(3)


@app.on_event("startup")
def _arranque():
    threading.Thread(target=trabajador, daemon=True).start()
    threading.Thread(target=vigilante, daemon=True).start()


# ---------------------------------------------------------------------
#  API
# ---------------------------------------------------------------------
@app.get("/api/salud")
def salud():
    return {"ok": True, "cola": len(_en_cola), "carpeta": BASE}


@app.get("/api/config")
def config_publica():
    t, ia, h = CFG["transcripcion"], CFG["ia"], CFG["hablantes"]
    return {
        "transcripcion": {"motor": t.get("motor"), "modelo": t.get("modelo_local"), "dispositivo": t.get("dispositivo")},
        "ia": {"proveedor": ia.get("proveedor"), "modelo": ia.get("modelo") or "(automático)",
               "base_url": ia.get("base_url")},
        "hablantes": {"separar": h.get("separar"), "modelo": h.get("modelo")},
        "agente": {"puerto": CFG["agente"].get("puerto", 8765)},
    }


@app.get("/api/sesiones")
def listar():
    out = []
    for sid in os.listdir(BASE):
        if os.path.isfile(os.path.join(BASE, sid, "sesion.json")):
            try:
                out.append(resumen(sid))
            except Exception:  # noqa: BLE001
                pass
    return sorted(out, key=lambda s: s.get("inicio") or 0, reverse=True)


@app.get("/api/sesiones/{sid}")
def detalle(sid: str):
    ruta = carpeta_de(sid)
    r = resumen(sid)
    notas = os.path.join(ruta, "notas.md")
    r["notas"] = open(notas, encoding="utf-8").read() if os.path.exists(notas) else None
    tj = os.path.join(ruta, "transcripcion.json")
    r["segmentos"] = []
    if os.path.exists(tj):
        with open(tj, encoding="utf-8") as f:
            r["segmentos"] = json.load(f)["segmentos"]
    return r


@app.post("/api/sesiones/{sid}/procesar")
def reprocesar(sid: str):
    ruta = carpeta_de(sid)
    marcar_estado(ruta, "pendiente")
    encolar(sid)
    return {"ok": True}


@app.post("/api/sesiones/{sid}/renombrar")
def renombrar(sid: str, cambios: dict, tareas: BackgroundTasks, notas: bool = True):
    ruta = carpeta_de(sid)
    if not os.path.exists(os.path.join(ruta, "transcripcion.json")):
        raise HTTPException(409, "La sesión aún no tiene transcripción.")
    limpios = {str(k): str(v).strip() for k, v in cambios.items() if str(v).strip()}
    procesar.renombrar(ruta, limpios, CFG, regenerar_notas=False)
    if notas:  # las notas (posible IA) se regeneran en segundo plano
        tareas.add_task(procesar.renombrar, ruta, {}, CFG, True)
    return {"ok": True}


@app.patch("/api/sesiones/{sid}")
def editar(sid: str, datos: dict):
    ruta = carpeta_de(sid)
    meta = leer_sesion(ruta)
    if "titulo" in datos:
        meta["titulo"] = str(datos["titulo"])[:200]
    if datos.get("modo") in ("reunion", "clase"):
        meta["modo"] = datos["modo"]
    guardar_sesion(ruta, meta)
    return resumen(sid)


@app.delete("/api/sesiones/{sid}")
def borrar(sid: str, confirmar: bool = False):
    if not confirmar:
        raise HTTPException(400, "Añade ?confirmar=true: borrar es permanente.")
    shutil.rmtree(carpeta_de(sid))
    return {"ok": True}


@app.get("/api/sesiones/{sid}/archivos/{nombre}")
def archivo(sid: str, nombre: str):
    ruta = carpeta_de(sid)
    if nombre not in ARCHIVOS_PUBLICOS:
        raise HTTPException(404, "archivo no disponible")
    f = os.path.join(ruta, nombre)
    if not os.path.isfile(f):
        raise HTTPException(404, "archivo no encontrado")
    return FileResponse(f, filename=f"{sid}_{nombre}")


@app.post("/api/importar")
async def importar(archivo: UploadFile = File(...), modo: str = Form("clase")):
    """Sube una grabación existente (Teams, clase, nota de voz) y la procesa."""
    if modo not in ("reunion", "clase"):
        modo = "clase"
    if teams.es_transcripcion(archivo.filename or ""):
        try:
            sid = teams.crear_sesion(BASE, archivo.filename, await archivo.read(teams.MAXIMO + 1), modo)
        except teams.ErrorTeams as e:
            raise HTTPException(400, str(e)) from None
        encolar(sid)
        return resumen(sid)
    t = time.time()
    nombre = dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d_%H%M") + f"_{modo}_importado"
    ruta, i = os.path.join(BASE, nombre), 2
    while os.path.exists(ruta):
        ruta = os.path.join(BASE, f"{nombre}_{i}")
        i += 1
    os.makedirs(ruta)
    original = os.path.join(ruta, "_original" + os.path.splitext(archivo.filename or "")[1][:10])
    with open(original, "wb") as f:
        while bloque := await archivo.read(1 << 20):
            f.write(bloque)
    wav = os.path.join(ruta, "audio.wav")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", original,
                        "-ac", "1", "-ar", "16000", "-vn", wav], capture_output=True, text=True)
    if r.returncode != 0:
        shutil.rmtree(ruta, ignore_errors=True)
        raise HTTPException(400, f"No pude leer el archivo: {r.stderr[-300:]}")
    with wave.open(wav, "rb") as w:
        dur = w.getnframes() / w.getframerate()
    if original.lower().endswith((".mp4", ".m4a")):
        os.replace(original, os.path.join(ruta, "grabacion" + os.path.splitext(original)[1].lower()))
    else:
        os.remove(original)
    guardar_sesion(ruta, {
        "modo": modo, "titulo": archivo.filename, "inicio": t,
        "inicio_legible": dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M"),
        "duracion": dur, "pistas": {"microfono": "audio.wav"}, "estado": "pendiente"})
    sid = os.path.basename(ruta)
    encolar(sid)
    return resumen(sid)
