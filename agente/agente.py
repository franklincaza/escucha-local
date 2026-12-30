"""Agente de captura de Escucha Local (corre en Windows, FUERA de Docker).

Docker no puede ver el micrófono, los parlantes ni la pantalla de Windows; por eso la
captura vive aquí. El agente:
  - graba siempre en un búfer circular (últimos N min) micrófono + todas las salidas,
  - abre/cierra sesiones (consola, atajos Ctrl+Alt o API HTTP local),
  - sirve el frontend React en http://127.0.0.1:8765  (ya no necesita Docker para la UI),
  - si el backend Docker está arriba, le deja el procesamiento (estado "pendiente");
    si no, procesa la sesión aquí mismo.

API local (solo 127.0.0.1):
  GET  /                       -> frontend (SPA)
  GET  /api/salud
  GET  /api/sesiones
  GET  /api/sesiones/{id}
  GET  /api/sesiones/{id}/archivos/{nombre}
  POST /api/sesiones/{id}/procesar
  POST /api/sesiones/{id}/renombrar
  GET  /api/chats?sesion=&q=   -> historial de conversaciones con la IA
  GET  /api/chats/{id}
  POST /api/chats              {"texto", "sesion"?}  nueva conversación
  POST /api/chats/{id}         {"texto"}             continuar una
  PATCH /api/chats/{id}        {"titulo"}
  DELETE /api/chats/{id}
  POST /api/salir              -> cierra el agente (ícono del escritorio)
  POST /api/importar           (multipart/form-data)
  PATCH /api/sesiones/{id}
  DELETE /api/sesiones/{id}?confirmar=true
  GET  /api/dispositivos              -> listas de micrófonos y salidas
  POST /api/dispositivos/probar       -> prueba un dispositivo, devuelve nivel RMS
  *    /api/boveda...          -> base de datos cifrada (ver api_boveda.py)
  GET  /estado
  POST /iniciar   {"minutos_atras": 0}
  POST /detener
  POST /modo      {"modo": "reunion" | "clase"}

Uso:
  python agente/agente.py escuchar [--modo reunion|clase] [--sin-consola]
  python agente/agente.py probar
  python agente/agente.py procesar [CARPETA]
  python agente/agente.py importar ARCHIVO [--modo clase]
  python agente/agente.py renombrar CARPETA "Persona 1=Jefe" [--notas]
  python agente/agente.py dispositivos
  python agente/agente.py diagnostico
  python agente/agente.py instalar [todo|PIEZA]
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import mimetypes
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import wave
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, RAIZ)
sys.path.insert(0, AQUI)

# Carga .env si existe (antes de cualquier import que lea os.environ)
_env_path = os.path.join(RAIZ, ".env")
if os.path.isfile(_env_path):
    try:
        from dotenv import load_dotenv
        load_dotenv(_env_path, override=False)
    except ImportError:
        # dotenv no instalado: parseamos manualmente (solo KEY=VALUE simples)
        with open(_env_path, encoding="utf-8") as _fh:
            for _line in _fh:
                _line = _line.strip()
                if _line and not _line.startswith("#") and "=" in _line:
                    _k, _, _v = _line.partition("=")
                    if _k.strip() not in os.environ:
                        os.environ[_k.strip()] = _v.strip()

import captura  # noqa: E402
import comandos  # noqa: E402
import consola  # noqa: E402
import acceso  # noqa: E402
import ia_ajustes  # noqa: E402
import instalador  # noqa: E402
from api_boveda import Boveda  # noqa: E402
from nucleo import chat, ia, teams  # noqa: E402
from subida import leer_formulario  # noqa: E402
from nucleo.config import cargar_config as _cargar, guardar_sesion  # noqa: E402

_ARCH_FALLOS = None
DIST = os.path.join(RAIZ, "frontend", "dist")
ARCHIVOS_PUBLICOS = {
    "grabacion.mp4", "grabacion.m4a", "microfono.wav", "sistema.wav", "audio.wav",
    "notas.md", "transcripcion.md", "transcripcion.srt", "transcripcion.json",
    "teams.vtt", "teams.docx",
}
NOMBRE_OK = re.compile(r"^[\w\-. ]+$")
MAXIMO_IMPORTAR = 2 << 30  # 2 GB: tope de un audio/video importado (también desde el teléfono)

_cola_proc: queue.Queue = queue.Queue()
_en_cola: set[str] = set()
_lock_cola = threading.Lock()


# =====================================================================
#  Configuración y entorno (solo Windows/host)
# =====================================================================
def asegurar_ffmpeg() -> str | None:
    """Encuentra ffmpeg aunque no esté en el PATH (winget, choco, C:\\ffmpeg)."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    local = os.environ.get("LOCALAPPDATA", "")
    candidatos = [
        os.path.join(local, "Microsoft", "WinGet", "Links", "ffmpeg.exe"),
        *glob.glob(os.path.join(local, "Microsoft", "WinGet", "Packages", "*FFmpeg*", "**", "bin", "ffmpeg.exe"),
                   recursive=True),
        r"C:\ProgramData\chocolatey\bin\ffmpeg.exe",
        r"C:\ffmpeg\bin\ffmpeg.exe",
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
    ]
    for c in candidatos:
        if c and os.path.isfile(c):
            os.environ["PATH"] = os.path.dirname(c) + os.pathsep + os.environ.get("PATH", "")
            return c
    return None


def cargar_config(ruta: str | None = None) -> dict:
    global _ARCH_FALLOS
    cfg = _cargar(ruta)
    # Merge overrides guardados desde la UI
    _arch_local = os.path.join(RAIZ, "config.local.json")
    if os.path.isfile(_arch_local):
        try:
            with open(_arch_local, encoding="utf-8") as fh:
                for sec, vals in json.load(fh).items():
                    if sec in cfg and isinstance(vals, dict):
                        cfg[sec].update(vals)
        except Exception:  # noqa: BLE001
            pass
    tmp = os.path.join(RAIZ, "tmp")
    os.makedirs(tmp, exist_ok=True)
    os.environ["TEMP"] = os.environ["TMP"] = tmp
    import tempfile
    tempfile.tempdir = tmp
    asegurar_ffmpeg()
    captura.RUTA_LOG = os.path.join(cfg["general"]["carpeta_salida"], "escucha.log")
    try:
        import faulthandler
        _ARCH_FALLOS = open(captura.RUTA_LOG, "a", encoding="utf-8")
        faulthandler.enable(_ARCH_FALLOS)
    except Exception:  # noqa: BLE001
        pass
    return cfg


def nueva_carpeta(cfg: dict, modo: str, t: float, sufijo: str = "") -> str:
    nombre = dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d_%H%M") + f"_{modo}" + (f"_{sufijo}" if sufijo else "")
    ruta = os.path.join(cfg["general"]["carpeta_salida"], nombre)
    base, i = ruta, 2
    while os.path.exists(ruta):
        ruta = f"{base}_{i}"
        i += 1
    os.makedirs(ruta)
    return ruta


def backend_disponible(cfg: dict) -> bool:
    url = cfg["agente"].get("url_backend", "http://localhost:8000/api/salud")
    try:
        with urllib.request.urlopen(url, timeout=1.5) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def abrir(ruta: str):
    try:
        if sys.platform == "win32":
            os.startfile(ruta)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", ruta])
    except Exception:  # noqa: BLE001
        pass


# =====================================================================
#  Procesamiento en cola (recoge sesiones "pendiente")
# =====================================================================
def _encolar(sid: str):
    with _lock_cola:
        if sid in _en_cola:
            return
        _en_cola.add(sid)
    _cola_proc.put(sid)


def _arrancar_trabajador(cfg: dict):
    base = cfg["general"]["carpeta_salida"]

    def _trabajador():
        while True:
            sid = _cola_proc.get()
            ruta = os.path.join(base, sid)
            try:
                from nucleo import procesar as _proc
                _proc.procesar_sesion(ruta, cfg, quien="agente")
            except Exception as ex:  # noqa: BLE001
                captura.registrar(f"[error] procesando {sid}: {ex}")
            finally:
                with _lock_cola:
                    _en_cola.discard(sid)

    def _vigilante():
        from nucleo.config import leer_sesion
        while True:
            try:
                for sid in os.listdir(base):
                    sj = os.path.join(base, sid, "sesion.json")
                    if os.path.isfile(sj):
                        try:
                            if leer_sesion(os.path.join(base, sid)).get("estado") == "pendiente":
                                _encolar(sid)
                        except Exception:  # noqa: BLE001
                            pass
            except FileNotFoundError:
                pass
            time.sleep(3)

    threading.Thread(target=_trabajador, daemon=True).start()
    threading.Thread(target=_vigilante, daemon=True).start()


# =====================================================================
#  Resumen de sesión (mismo formato que backend/api.py)
# =====================================================================
def _resumen(base: str, sid: str) -> dict:
    from nucleo.config import leer_sesion
    ruta = os.path.join(base, sid)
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
    with _lock_cola:
        en_cola = sid in _en_cola
    estado = meta.get("estado") or ("listo" if "notas.md" in archivos else "grabado")
    return {
        "id": sid,
        "titulo": (meta.get("titulo") or sid).replace("_", " "),
        "modo": meta.get("modo", "reunion"),
        "inicio": meta.get("inicio"),
        "inicio_legible": meta.get("inicio_legible", ""),
        "duracion": meta.get("duracion", 0),
        "estado": "en cola" if en_cola and estado == "pendiente" else estado,
        "error": meta.get("error"),
        "diarizacion": meta.get("diarizacion"),
        "archivos": archivos,
        "hablantes": hablantes,
    }


# =====================================================================
#  Fuentes de audio
# =====================================================================
def crear_fuentes(cfg: dict, minutos: float) -> dict:
    a = cfg["audio"]
    fuentes = {}
    if a.get("grabar_microfono", True):
        fuentes["microfono"] = captura.FuenteAudio(
            "microfono", lambda: captura.obtener_microfono(a.get("microfono", "")), minutos)
    if a.get("grabar_sistema", True):
        fuentes["sistema"] = captura.FuenteAudio(
            "sistema",
            lambda: captura.obtener_loopback(a.get("parlantes", ""), con_predeterminado=True),
            minutos)
    return fuentes


# =====================================================================
#  Escucha: búfer continuo + sesiones
# =====================================================================
class Escucha:
    def __init__(self, cfg: dict, modo: str):
        self.cfg = cfg
        self.modo = modo
        g = cfg["general"]
        self.minutos = int(g.get("minutos_buffer", 30))
        self.fuentes: dict = {}
        self.pantalla = None
        self.vigilante = None
        self.activa = False  # sin base de datos abierta no se captura nada
        self.sesion: dict | None = None
        self.ultima: dict | None = None
        self.lock = threading.Lock()
        self._activacion = threading.Lock()

    def activar(self):
        """Empieza a capturar (búfer). Se llama al abrir la base de datos."""
        with self._activacion:
            if self.activa:
                return
            g = self.cfg["general"]
            self.fuentes = crear_fuentes(self.cfg, self.minutos)
            for f in self.fuentes.values():
                f.start()
            for f in self.fuentes.values():
                f.listo.wait(10)
            self.vigilante = captura.VigilanteDispositivos()
            self.vigilante.start()
            if self.cfg["video"].get("habilitado", True) and shutil.which("ffmpeg"):
                self.pantalla = captura.GrabadorPantalla(
                    self.cfg["video"], self.minutos, os.path.join(g["carpeta_salida"], ".buffer_pantalla"))
                self.pantalla.arrancar_buffer()
            self.activa = True
            for n, f in self.fuentes.items():
                print(f"  {n}: {'ERROR ' + str(f.error) if f.error else 'ok'}")

    def desactivar(self):
        """Detiene la sesión y la captura, y descarta el búfer."""
        with self._activacion:
            if not self.activa:
                return
            with self.lock:
                self.activa = False
            if self.sesion:
                self.detener()
            self.vigilante.detener.set()
            for f in self.fuentes.values():
                f.parar()
            if self.pantalla:
                self.pantalla.parar()
            self.fuentes, self.pantalla = {}, None

    def disponible(self) -> float:
        vivas = [f.segundos_disponibles() for f in self.fuentes.values()]
        return max(vivas, default=0.0)

    def estado(self) -> dict:
        s = self.sesion
        return {
            "bloqueado": not self.activa,
            "grabando": bool(s),
            "modo": self.modo,
            "carpeta": os.path.basename(s["carpeta"]) if s else None,
            "desde": s["t_desde"] if s else None,
            "segundos": (time.time() - s["t_desde"]) if s else 0,
            "buffer_segundos": self.disponible(),
            "buffer_max_segundos": self.minutos * 60,
            "fuentes": {f.nombre: ("error: " + str(f.error)) if f.error else "ok" for f in self.fuentes.values()},
            "pantalla": ("continuo" if self.pantalla.continuo else "sesiones") if self.pantalla else "no",
            "ultima": self.ultima,
        }

    def iniciar(self, segundos_atras: float = 0.0) -> dict:
        with self.lock:
            if not self.activa:
                mensaje = "Bloqueado: abre tu base de datos (desbloquear, o en la web) para poder grabar."
                print(f"[aviso] {mensaje}")
                return {"ok": False, "mensaje": mensaje}
            if self.sesion:
                return {"ok": False, "mensaje": "Ya hay una sesión grabando."}
            ahora = time.time()
            atras = min(segundos_atras, self.disponible())
            t_desde = ahora - atras
            carpeta = nueva_carpeta(self.cfg, self.modo, t_desde)
            pistas = {}
            for nombre, f in self.fuentes.items():
                if not f.abrio:  # si solo se cayó un momento, igual entra: se reconecta
                    continue
                archivo = f"{nombre}.wav"
                f.iniciar_sesion(os.path.join(carpeta, archivo), t_desde)
                pistas[nombre] = archivo
            if not pistas:
                captura.registrar("[error] Ninguna fuente de audio funciona. Ejecuta probar_audio.bat")
                return {"ok": False, "mensaje": "Ninguna fuente de audio funciona."}
            if self.pantalla:
                self.pantalla.iniciar_sesion(carpeta)
            self.sesion = {"carpeta": carpeta, "t_desde": t_desde, "pistas": pistas}
            previo = f"{atras / 60:.1f} min" if atras >= 60 else f"{atras:.0f} s"
            extra = f" (incluye los {previo} anteriores)" if atras > 1 else ""
            print(f"● GRABANDO [{self.modo}]{extra} -> {carpeta}")
            return {"ok": True, "carpeta": os.path.basename(carpeta), "segundos_atras": atras}

    def detener(self) -> dict:
        with self.lock:
            if not self.sesion:
                return {"ok": False, "mensaje": "No hay sesión activa."}
            s, self.sesion = self.sesion, None
            s["pantalla"] = self.pantalla  # al bloquear se descarta; el video aún hay que unirlo
            t_hasta = time.time()
            for f in self.fuentes.values():
                f.terminar_sesion()
        carpeta = s["carpeta"]
        meta = {"modo": self.modo, "inicio": s["t_desde"], "fin": t_hasta,
                "inicio_legible": dt.datetime.fromtimestamp(s["t_desde"]).strftime("%Y-%m-%d %H:%M"),
                "duracion": t_hasta - s["t_desde"], "pistas": s["pistas"], "estado": "grabado"}
        guardar_sesion(carpeta, meta)
        print(f"■ Sesión guardada ({(t_hasta - s['t_desde']) / 60:.1f} min).")
        self.ultima = {"carpeta": os.path.basename(carpeta), "fin": t_hasta}
        threading.Thread(target=self._post_sesion, args=(carpeta, s, t_hasta), daemon=False).start()
        return {"ok": True, "carpeta": os.path.basename(carpeta)}

    def _post_sesion(self, carpeta: str, s: dict, t_hasta: float):
        try:
            video, desfase = (None, 0.0)
            if s["pantalla"]:
                video, desfase = s["pantalla"].terminar_sesion(carpeta, s["t_desde"], t_hasta)
            if shutil.which("ffmpeg"):
                captura.unir_video_y_audio(
                    carpeta, video, desfase, [os.path.join(carpeta, p) for p in s["pistas"].values()])
            from nucleo.config import marcar_estado
            modo_proc = self.cfg["agente"].get("procesamiento", "auto")
            if modo_proc == "docker" or (modo_proc == "auto" and backend_disponible(self.cfg)):
                marcar_estado(carpeta, "pendiente")
                print("  -> El backend (Docker) generará las notas.")
                return
            from nucleo import procesar
            print("  Procesando aquí (backend Docker no disponible)...")
            procesar.procesar_sesion(carpeta, self.cfg, quien="agente")
            print("✔ Notas listas:", os.path.join(carpeta, "notas.md"))
            if self.cfg["agente"].get("abrir_notas", True):
                abrir(os.path.join(carpeta, "notas.md"))
        except Exception as e:  # noqa: BLE001
            import traceback
            captura.registrar(traceback.format_exc())
            print(f"[error] Procesando {carpeta}: {e}\n  Reintenta con procesar_ultima.bat")

    def parar(self):
        self.desactivar()


# =====================================================================
#  API HTTP local — agente + frontend + sesiones
# =====================================================================
def servir_api(e: Escucha, cfg: dict, puerto: int, origenes: list[str]):
    base = cfg["general"]["carpeta_salida"]
    bov = Boveda(cfg, e)

    class H(BaseHTTPRequestHandler):
        def _bloqueado(self, path: str) -> bool:
            """Sin base abierta no se muestra ni se toca ningún dato."""
            if not path.startswith("/api/") or path in ("/api/salud", "/api/salir") or bov.abierta():
                return False
            self._json(423, {"error": "Bloqueado: abre tu base de datos.", "detail": "Bloqueado"})
            return True

        def _acceso(self, metodo: str) -> bool:
            """Peticiones por proxy (Tailscale) exigen token. True = ya respondí, no sigas."""
            r = acceso.evaluar(self.headers, metodo, self.path)
            if r == acceso.PERMITIDO:
                return False
            if r == acceso.ENTRAR:
                destino = urllib.parse.urlsplit(self.path).path or "/"
                self.send_response(303)
                self.send_header("Set-Cookie", acceso.cabecera_cookie(self.headers))
                self.send_header("Location", destino)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return True
            if r == acceso.DENEGADO_SIN_TOKEN:
                self._json(403, {"error": "Acceso remoto desactivado: define ESCUCHA_TOKEN en .env (16+ caracteres)."})
            else:
                self._json(401, {"error": "Falta el token de acceso.", "detail": "Falta el token"})
            return True

        def _cors(self):
            origen = self.headers.get("Origin", "")
            if origen in origenes or "*" in origenes:
                self.send_header("Access-Control-Allow-Origin", origen or "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Access-Control-Allow-Private-Network", "true")

        def _json(self, cod: int, datos):
            cuerpo = json.dumps(datos, ensure_ascii=False).encode()
            self.send_response(cod)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self._cors()
            self.end_headers()
            self.wfile.write(cuerpo)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            try:
                return json.loads(self.rfile.read(n))
            except Exception:  # noqa: BLE001
                return {}

        def _estatico(self, url_path: str) -> bool:
            """Sirve archivos de frontend/dist/. Devuelve True si se sirvió algo."""
            if not os.path.isdir(DIST):
                return False
            ruta_limpia = urllib.parse.unquote(url_path.split("?")[0])
            if ruta_limpia in ("/", ""):
                ruta_limpia = "/index.html"
            ruta_archivo = os.path.normpath(os.path.join(DIST, ruta_limpia.lstrip("/")))
            if not ruta_archivo.startswith(DIST):
                return False
            if not os.path.isfile(ruta_archivo):
                # SPA fallback: cualquier ruta desconocida sirve index.html
                ruta_archivo = os.path.join(DIST, "index.html")
                if not os.path.isfile(ruta_archivo):
                    return False
            mime, _ = mimetypes.guess_type(ruta_archivo)
            with open(ruta_archivo, "rb") as f:
                contenido = f.read()
            self.send_response(200)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(contenido)))
            self.end_headers()
            self.wfile.write(contenido)
            return True

        def _archivo_sesion(self, sid: str, nombre: str):
            if nombre not in ARCHIVOS_PUBLICOS:
                return self._json(404, {"error": "archivo no disponible"})
            ruta = os.path.join(base, sid, nombre)
            if not os.path.isfile(ruta):
                return self._json(404, {"error": "archivo no encontrado"})
            mime, _ = mimetypes.guess_type(ruta)
            with open(ruta, "rb") as f:
                contenido = f.read()
            self.send_response(200)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(contenido)))
            self.send_header("Content-Disposition", f'inline; filename="{sid}_{nombre}"')
            self.end_headers()
            self.wfile.write(contenido)

        def _sid_valido(self, sid: str) -> bool:
            return bool(NOMBRE_OK.match(sid)) and os.path.isfile(os.path.join(base, sid, "sesion.json"))

        def do_OPTIONS(self):  # noqa: N802
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self):  # noqa: N802
            if self._acceso("GET"):
                return
            path = urllib.parse.unquote(self.path.split("?")[0]).rstrip("/")
            if path.startswith("/api/boveda"):
                return bov.atender(self, "GET", path, origenes)
            if self._bloqueado(path):
                return

            # ── Agente ──────────────────────────────────────────────
            if path == "/estado":
                return self._json(200, e.estado())

            # ── API sesiones ─────────────────────────────────────────
            if path == "/api/salud":
                with _lock_cola:
                    n = len(_en_cola)
                return self._json(200, {"ok": True, "cola": n})

            if path == "/api/config":
                return self._json(200, {
                    "ia": {**{k: cfg["ia"].get(k, "") for k in
                              ["proveedor", "base_url", "api_key_env", "modelo", "max_caracteres_por_bloque"]},
                           "llave_guardada": ia_ajustes.hay_llave(cfg["ia"].get("api_key_env", ""))},
                    "transcripcion": {k: cfg["transcripcion"].get(k, "") for k in
                                      ["motor", "modelo_local", "dispositivo"]},
                    "general": {k: cfg["general"].get(k) for k in
                                ["idioma", "minutos_buffer", "modo_por_defecto"]},
                    "audio": {k: cfg["audio"].get(k) for k in
                              ["microfono", "parlantes", "quitar_eco", "grabar_microfono", "grabar_sistema"]},
                })

            if path == "/api/dispositivos":
                return self._json(200, captura.obtener_lista_dispositivos())

            if path == "/api/chats":
                q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                return self._json(200, chat.listar(base, q.get("sesion", [None])[0], q.get("q", [""])[0]))
            if path.startswith("/api/chats/"):
                return self._chat(lambda: chat.leer(base, path[len("/api/chats/"):]))

            if path == "/api/sesiones":
                out = []
                for sid in os.listdir(base):
                    if os.path.isfile(os.path.join(base, sid, "sesion.json")):
                        try:
                            out.append(_resumen(base, sid))
                        except Exception:  # noqa: BLE001
                            pass
                return self._json(200, sorted(out, key=lambda s: s.get("inicio") or 0, reverse=True))

            if path.startswith("/api/sesiones/"):
                partes = path[len("/api/sesiones/"):].split("/")
                sid = partes[0]
                if not self._sid_valido(sid):
                    return self._json(404, {"error": "sesión no encontrada"})
                if len(partes) == 1:
                    r = _resumen(base, sid)
                    ruta = os.path.join(base, sid)
                    notas_f = os.path.join(ruta, "notas.md")
                    r["notas"] = open(notas_f, encoding="utf-8").read() if os.path.exists(notas_f) else None
                    r["segmentos"] = []
                    tj = os.path.join(ruta, "transcripcion.json")
                    if os.path.exists(tj):
                        with open(tj, encoding="utf-8") as f:
                            r["segmentos"] = json.load(f)["segmentos"]
                    return self._json(200, r)
                if len(partes) == 3 and partes[1] == "archivos":
                    return self._archivo_sesion(sid, partes[2])
                return self._json(404, {"error": "no existe"})

            # ── Archivos estáticos del frontend ──────────────────────
            if not self._estatico(self.path):
                self._json(404, {"error": "no encontrado"})

        def _chat(self, accion):
            try:
                return self._json(200, accion())
            except chat.ErrorChat as ex:
                return self._json(ex.codigo, {"error": str(ex), "detail": str(ex)})

        def do_PATCH(self):  # noqa: N802
            if self._acceso("PATCH"):
                return
            path = urllib.parse.unquote(self.path).rstrip("/")
            if self._bloqueado(path):
                return
            if path.startswith("/api/chats/"):
                titulo = str(self._body().get("titulo", ""))
                return self._chat(lambda: chat.renombrar(base, path[len("/api/chats/"):], titulo))
            if path.startswith("/api/sesiones/"):
                sid = path[len("/api/sesiones/"):]
                if "/" in sid or not self._sid_valido(sid):
                    return self._json(404, {"error": "sesión no encontrada"})
                b = self._body()
                from nucleo.config import leer_sesion
                meta = leer_sesion(os.path.join(base, sid))
                if "titulo" in b:
                    meta["titulo"] = str(b["titulo"])[:200]
                if b.get("modo") in ("reunion", "clase"):
                    meta["modo"] = b["modo"]
                guardar_sesion(os.path.join(base, sid), meta)
                return self._json(200, _resumen(base, sid))
            self._json(404, {"error": "no existe"})

        def do_DELETE(self):  # noqa: N802
            if self._acceso("DELETE"):
                return
            path = urllib.parse.unquote(self.path.split("?")[0]).rstrip("/")
            query = self.path.split("?")[1] if "?" in self.path else ""
            if self._bloqueado(path):
                return
            if path.startswith("/api/chats/"):
                chat_id = path[len("/api/chats/"):]

                def _borrar():
                    from nucleo.boveda import en_reposo
                    with en_reposo():
                        chat.borrar(base, chat_id)
                        bov.borrar_chat(chat_id)
                    return {"ok": True}
                return self._chat(_borrar)
            if path.startswith("/api/sesiones/"):
                sid = path[len("/api/sesiones/"):]
                if "/" in sid or not self._sid_valido(sid):
                    return self._json(404, {"error": "sesión no encontrada"})
                if "confirmar=true" not in query:
                    return self._json(400, {"error": "Añade ?confirmar=true: borrar es permanente."})
                from nucleo.boveda import en_reposo
                with en_reposo():  # sin guardados a la vez; y que no reaparezca al abrir
                    shutil.rmtree(os.path.join(base, sid))
                    chat.borrar_de_sesion(base, sid)
                    bov.borrar(sid)
                return self._json(200, {"ok": True})
            self._json(404, {"error": "no existe"})

        def _ia_ajustes(self, path: str, b: dict):
            """Llave, modelos y prueba de conexión de la IA, con lo que hay en la pantalla (aún sin guardar)."""
            def texto(k: str) -> str:
                return str(b.get(k) or "").strip()

            if path == "/api/ia/llave":
                try:
                    ia_ajustes.guardar_llave(os.path.join(RAIZ, ".env"), texto("nombre"), texto("llave"))
                except ValueError as ex:
                    return self._json(400, {"error": str(ex)})
                return self._json(200, {"ok": True, "llave_guardada": ia_ajustes.hay_llave(texto("nombre"))})
            borrador = {**cfg["ia"], **{k: texto(k) for k in ("proveedor", "base_url", "api_key_env", "modelo")
                                        if k in b}}
            if texto("llave"):
                borrador["_llave"] = texto("llave")
            if path == "/api/ia/modelos":
                try:
                    return self._json(200, {"ok": True, "modelos": ia.listar_modelos(borrador)})
                except ia.ErrorIA as ex:
                    return self._json(200, {"ok": False, "modelos": [], "mensaje": str(ex)})
            return self._json(200, ia.probar(borrador))

        def do_POST(self):  # noqa: N802
            if self._acceso("POST"):
                return
            path = urllib.parse.unquote(self.path).rstrip("/")

            if path.startswith("/api/boveda"):
                return bov.atender(self, "POST", path, origenes)
            if self._bloqueado(path):
                return

            # ── Rutas de API (sin exigir JSON Content-Type) ──────────
            if path.startswith("/api/"):
                ct = self.headers.get("Content-Type", "")

                if path == "/api/config":
                    b = self._body()
                    secs_ok = {"ia", "transcripcion", "general", "audio"}
                    local_path = os.path.join(RAIZ, "config.local.json")
                    existente: dict = {}
                    if os.path.isfile(local_path):
                        try:
                            with open(local_path, encoding="utf-8") as fh:
                                existente = json.load(fh)
                        except Exception:  # noqa: BLE001
                            pass
                    for sec, vals in b.items():
                        if sec in secs_ok and isinstance(vals, dict):
                            existente.setdefault(sec, {}).update(vals)
                            cfg.setdefault(sec, {}).update(vals)
                    tmp = local_path + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as fh:
                        json.dump(existente, fh, ensure_ascii=False, indent=2)
                    os.replace(tmp, local_path)
                    if "audio" in b:
                        captura.reiniciar_audio()  # aplica el dispositivo elegido sin reiniciar
                    return self._json(200, {"ok": True})

                if path in ("/api/ia/llave", "/api/ia/modelos", "/api/ia/probar"):
                    # exigir JSON evita que otra web del navegador toque tus llaves o gaste tu IA
                    if "application/json" not in ct:
                        return self._json(415, {"error": "se requiere Content-Type: application/json"})
                    return self._ia_ajustes(path, self._body())

                if path == "/api/dispositivos/probar":
                    b = self._body()
                    tipo = str(b.get("tipo", "microfono"))
                    nombre = str(b.get("nombre", ""))
                    segs = max(1, min(5, int(b.get("segundos", 3))))
                    resultado = captura.probar_dispositivo(tipo, nombre, segs)
                    return self._json(200, resultado)

                if path == "/api/importar":
                    return self._importar()

                if path == "/api/salir":
                    return self._salir()

                if path == "/api/chats" or path.startswith("/api/chats/"):
                    # exigir JSON evita que otra web del navegador gaste la IA con un formulario
                    if "application/json" not in ct:
                        return self._json(415, {"error": "se requiere Content-Type: application/json"})
                    b = self._body()
                    chat_id = path[len("/api/chats/"):] or None
                    sesion = str(b.get("sesion") or "") or None
                    if sesion and not chat_id and not self._sid_valido(sesion):
                        return self._json(404, {"error": "sesión no encontrada"})
                    return self._chat(lambda: chat.enviar(base, cfg["ia"], str(b.get("texto", "")),
                                                          chat_id, sesion))

                if path.startswith("/api/sesiones/"):
                    partes = path[len("/api/sesiones/"):].split("/")
                    sid = partes[0]
                    if not self._sid_valido(sid):
                        return self._json(404, {"error": "sesión no encontrada"})
                    if len(partes) == 2 and partes[1] == "procesar":
                        from nucleo.config import marcar_estado
                        marcar_estado(os.path.join(base, sid), "pendiente")
                        _encolar(sid)
                        return self._json(200, {"ok": True})
                    if len(partes) == 2 and partes[1] == "renombrar":
                        b = self._body()
                        ruta = os.path.join(base, sid)
                        if not os.path.exists(os.path.join(ruta, "transcripcion.json")):
                            return self._json(409, {"error": "La sesión aún no tiene transcripción."})
                        limpios = {str(k): str(v).strip() for k, v in b.items() if str(v).strip()}
                        def _renom():
                            from nucleo import procesar as _p
                            _p.renombrar(ruta, limpios, cfg, True)
                        threading.Thread(target=_renom, daemon=True).start()
                        return self._json(200, {"ok": True})

                return self._json(404, {"error": "no existe"})

            # ── Rutas del agente (exigen JSON para prevenir CSRF) ────
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                return self._json(415, {"error": "se requiere Content-Type: application/json"})
            b = self._body()
            if path == "/iniciar":
                return self._json(200, e.iniciar(float(b.get("minutos_atras", 0)) * 60))
            if path == "/detener":
                return self._json(200, e.detener())
            if path == "/modo":
                if b.get("modo") in ("reunion", "clase"):
                    e.modo = b["modo"]
                return self._json(200, {"ok": True, "modo": e.modo})
            self._json(404, {"error": "no existe"})

        def _salir(self):
            """Cierre ordenado pedido por el ícono del escritorio. Solo desde este PC."""
            host = (self.headers.get("Host") or "").split(":")[0]
            if host not in ("127.0.0.1", "localhost") or self.headers.get("Origin"):
                return self._json(403, {"error": "origen no permitido"})
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                return self._json(415, {"error": "se requiere Content-Type: application/json"})
            self._json(200, {"ok": True})
            self.server.salir.set()

        def _importar(self):
            ct = self.headers.get("Content-Type", "")
            if "multipart/form-data" not in ct:
                return self._json(400, {"error": "se requiere multipart/form-data"})
            if int(self.headers.get("Content-Length") or 0) > MAXIMO_IMPORTAR:
                self.close_connection = True  # no se lee el cuerpo
                return self._json(413, {"error": f"El archivo supera el máximo de {MAXIMO_IMPORTAR >> 30} GB."})
            with tempfile.TemporaryDirectory() as tmp:
                subido = os.path.join(tmp, "subido")
                try:
                    with open(subido, "wb") as f:
                        campos, nombre_original = leer_formulario(
                            self.rfile, ct, int(self.headers.get("Content-Length") or 0), f)
                except Exception as ex:  # noqa: BLE001
                    return self._json(400, {"error": f"error leyendo el archivo: {ex}"})
                if nombre_original is None:
                    return self._json(400, {"error": "no llegó ningún archivo"})
                modo = campos.get("modo", "clase")
                if modo not in ("reunion", "clase"):
                    modo = "clase"
                if teams.es_transcripcion(nombre_original):
                    return self._importar_teams(subido, nombre_original, modo)
                return self._importar_medio(subido, nombre_original or "importado", modo)

        def _importar_teams(self, subido: str, nombre: str, modo: str):
            try:
                with open(subido, "rb") as f:
                    sid = teams.crear_sesion(base, nombre, f.read(teams.MAXIMO + 1), modo)
            except teams.ErrorTeams as ex:
                return self._json(400, {"error": str(ex), "detail": str(ex)})
            _encolar(sid)
            return self._json(200, _resumen(base, sid))

        def _importar_medio(self, subido: str, nombre_original: str, modo: str):
            t = time.time()
            sid_base = dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d_%H%M") + f"_{modo}_importado"
            ruta = os.path.join(base, sid_base)
            i = 2
            while os.path.exists(ruta):
                ruta = os.path.join(base, f"{sid_base}_{i}")
                i += 1
            os.makedirs(ruta)

            ext = os.path.splitext(nombre_original)[1][:10]
            original = os.path.join(ruta, f"_original{ext}")
            shutil.move(subido, original)

            wav = os.path.join(ruta, "audio.wav")
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                shutil.rmtree(ruta, ignore_errors=True)
                return self._json(400, {"error": "ffmpeg no encontrado"})
            r = subprocess.run(
                [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", original,
                 "-ac", "1", "-ar", "16000", "-vn", wav],
                capture_output=True, text=True)
            if r.returncode != 0:
                shutil.rmtree(ruta, ignore_errors=True)
                return self._json(400, {"error": f"No pude leer el archivo: {r.stderr[-300:]}"})

            with wave.open(wav, "rb") as wf:
                dur = wf.getnframes() / wf.getframerate()

            if ext.lower() in (".mp4", ".m4a"):
                os.replace(original, os.path.join(ruta, f"grabacion{ext.lower()}"))
            else:
                os.remove(original)

            sid = os.path.basename(ruta)
            guardar_sesion(ruta, {
                "modo": modo, "titulo": nombre_original, "inicio": t,
                "inicio_legible": dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M"),
                "duracion": dur, "pistas": {"microfono": "audio.wav"}, "estado": "pendiente",
            })
            _encolar(sid)
            return self._json(200, _resumen(base, sid))

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", puerto), H)
    srv.boveda = bov
    srv.salir = threading.Event()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# =====================================================================
#  Comandos
# =====================================================================
def _cerrar_todo(e: Escucha, srv):
    """Al salir: detener y dejar lo último guardado en la base de datos."""
    try:
        if srv:
            srv.boveda.cerrar()
    except Exception as ex:  # noqa: BLE001
        captura.registrar(f"[aviso] No se pudo guardar en la base al salir: {ex}")
    e.parar()


def _atajos_globales(e: Escucha):
    try:
        import keyboard
        keyboard.add_hotkey("ctrl+alt+r", lambda: e.iniciar(e.minutos * 60))
        keyboard.add_hotkey("ctrl+alt+n", lambda: e.iniciar(0))
        keyboard.add_hotkey("ctrl+alt+s", lambda: e.detener())
        print("  atajos globales: activos")
    except Exception:  # noqa: BLE001
        print("  atajos globales: no disponibles (pip install keyboard)")


def cmd_escuchar(cfg: dict, modo: str, sin_consola: bool = False):
    e = Escucha(cfg, modo)
    ag = cfg["agente"]
    puerto = int(ag.get("puerto", 8765))
    url = f"http://127.0.0.1:{puerto}"
    consola.portada([("Interfaz", url), ("Modo", modo), ("Búfer", f"{e.minutos} min"),
                     ("Atajos", "Ctrl+Alt+R · N · S")])
    captura.registrar("Backend de audio: " + ("PyAudioWPatch" if captura._usar_pyaudio() else "soundcard"))
    print("[aviso] Bloqueado: abre tu base de datos (escribe 'desbloquear' o hazlo en la web).")

    _arrancar_trabajador(cfg)

    srv = None
    try:
        srv = servir_api(e, cfg, puerto, ag.get("origenes_permitidos", ["http://127.0.0.1:8765"]))
        print(f"  Interfaz: {url}")
        if os.path.isdir(DIST):
            webbrowser.open(url + "/sesiones")
        else:
            print("  [aviso] frontend/dist no encontrado. Ejecuta: cd frontend && npm install && npm run build")
    except OSError as err:
        print(f"[error] API local no disponible ({err}). ¿Ya hay otro agente abierto?")

    _atajos_globales(e)

    try:
        if sin_consola or not srv:
            print(f"  Sin consola: usa {url} o Ctrl+Alt+R/N/S. Ctrl+C para salir.")
            while not (srv and srv.salir.wait(1)):
                time.sleep(1)
        else:
            comandos.bucle(comandos.Comandos(e, puerto, cfg["general"]["carpeta_salida"], srv.boveda.abierta),
                           cola=lambda: len(_en_cola), abierta=srv.boveda.abierta, salir=srv.salir)
    except (KeyboardInterrupt, EOFError):
        pass
    print("Cerrando...")
    _cerrar_todo(e, srv)


def cmd_probar(cfg: dict, segundos: int = 8):
    import numpy as np
    captura.listar_dispositivos()
    fuentes = {f.nombre: f for f in crear_fuentes(cfg, 1).values()}
    captura.registrar("Backend de audio: " + ("PyAudioWPatch" if captura._usar_pyaudio() else "soundcard"))
    print(f"\nPRUEBA: durante {segundos} s habla y pon a sonar un video o una llamada...")
    for f in fuentes.values():
        f.start()
    time.sleep(segundos)
    captura.registrar("Fin de la grabación de prueba, calculando niveles...")
    niveles = {}
    for nombre, f in fuentes.items():
        f.detener.set()
        if f.error:
            niveles[nombre] = "ERROR"
            continue
        with f.lock:
            datos = np.concatenate([c for _, c in f.buffer]) if f.buffer else np.zeros(1, np.int16)
        pico = int(np.abs(datos.astype(np.int32)).max())
        niveles[nombre] = "BIEN" if pico > 1500 else ("BAJO" if pico > 200 else "SILENCIO")
        captura.registrar(f"PRUEBA {nombre}: {niveles[nombre]} (pico {pico})")
    sis = [v for k, v in niveles.items() if k.startswith("sistema")]
    mic = [v for k, v in niveles.items() if k.startswith("microfono")]
    print()
    if mic and mic[0] != "BIEN":
        print("Micrófono: revisa 'microfono' en config.toml y el volumen de entrada de Windows.")
    if sis and "BIEN" not in sis:
        print("Audio de la reunión en SILENCIO: ¿estaba sonando algo? Si sí, revisa 'parlantes' en config.toml.")
    if (not mic or mic[0] == "BIEN") and (not sis or "BIEN" in sis):
        print("TODO OK. La captura sigue a tus dispositivos aunque conectes un Bluetooth.")


def cmd_importar(cfg: dict, archivo: str, modo: str):
    from nucleo import procesar
    archivo = os.path.abspath(archivo)
    if teams.es_transcripcion(archivo):
        base = cfg["general"]["carpeta_salida"]
        with open(archivo, "rb") as f:
            sid = teams.crear_sesion(base, os.path.basename(archivo), f.read(teams.MAXIMO + 1), modo)
        carpeta = os.path.join(base, sid)
        procesar.procesar_sesion(carpeta, cfg, quien="agente")
        abrir(os.path.join(carpeta, "notas.md"))
        return
    t = os.path.getmtime(archivo)
    carpeta = nueva_carpeta(cfg, modo, t, "importado")
    wav = os.path.join(carpeta, "audio.wav")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", archivo,
                    "-ac", "1", "-ar", "16000", "-vn", wav], check=True)
    with wave.open(wav, "rb") as w:
        dur = w.getnframes() / w.getframerate()
    meta = {"modo": modo, "titulo": os.path.basename(archivo), "inicio": t,
            "inicio_legible": dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M"),
            "duracion": dur, "origen": archivo, "pistas": {"microfono": "audio.wav"}, "estado": "pendiente"}
    guardar_sesion(carpeta, meta)
    procesar.procesar_sesion(carpeta, cfg, quien="agente")
    abrir(os.path.join(carpeta, "notas.md"))


def ultima_sesion(cfg: dict) -> str | None:
    base = cfg["general"]["carpeta_salida"]
    ses = sorted(d for d in os.listdir(base) if os.path.exists(os.path.join(base, d, "sesion.json")))
    return os.path.join(base, ses[-1]) if ses else None


def main():
    p = argparse.ArgumentParser(description="Agente de Escucha Local: graba en Windows y (opcional) procesa.")
    p.add_argument("--config", help="ruta a config.toml")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("escuchar")
    a.add_argument("--modo", choices=["reunion", "clase"])
    a.add_argument("--sin-consola", action="store_true")
    b = sub.add_parser("importar")
    b.add_argument("archivo")
    b.add_argument("--modo", choices=["reunion", "clase"])
    c = sub.add_parser("procesar")
    c.add_argument("carpeta", nargs="?")
    d = sub.add_parser("renombrar")
    d.add_argument("carpeta")
    d.add_argument("cambios", nargs="+", help='"Persona 1=Jefe"')
    d.add_argument("--notas", action="store_true")
    sub.add_parser("dispositivos")
    sub.add_parser("diagnostico")
    f = sub.add_parser("instalar")
    f.add_argument("pieza", nargs="?", default="todo", choices=["todo", *instalador.NOMBRES])
    sub.add_parser("probar")
    args = p.parse_args()

    consola.preparar_terminal()
    consola.activar_logs()

    cfg = cargar_config(args.config)
    modo = getattr(args, "modo", None) or cfg["general"].get("modo_por_defecto", "reunion")

    if args.cmd == "escuchar":
        cmd_escuchar(cfg, modo, args.sin_consola)
    elif args.cmd == "importar":
        cmd_importar(cfg, args.archivo, modo)
    elif args.cmd == "procesar":
        from nucleo import procesar
        carpeta = args.carpeta or ultima_sesion(cfg)
        if not carpeta:
            print("No hay sesiones.")
            return
        print("Procesando:", carpeta)
        procesar.procesar_sesion(carpeta, cfg, quien="agente")
        abrir(os.path.join(carpeta, "notas.md"))
    elif args.cmd == "renombrar":
        from nucleo import procesar
        procesar.renombrar(args.carpeta, dict(x.split("=", 1) for x in args.cambios), cfg, args.notas)
        print("Hablantes renombrados.")
    elif args.cmd == "probar":
        cmd_probar(cfg)
    elif args.cmd == "diagnostico":
        instalador.diagnostico(cfg)
    elif args.cmd == "instalar":
        si = lambda texto: comandos.leer(texto).strip().lower() in ("si", "sí", "s")
        if not instalador.instalar(cfg, args.pieza, si):
            sys.exit(1)
        instalador.diagnostico(cfg)
    elif args.cmd == "dispositivos":
        captura.listar_dispositivos()


if __name__ == "__main__":
    main()
