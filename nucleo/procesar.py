"""Transcribe, separa por persona, une las pistas y genera notas.

Salida en la carpeta de la sesión:
  transcripcion.md   -> legible, con [mm:ss] y nombre de quien habla
  transcripcion.srt  -> subtítulos (se pueden cargar sobre grabacion.mp4 en VLC)
  transcripcion.json -> datos crudos, para renombrar hablantes sin re-transcribir
  notas.md           -> resumen / tareas / apuntes según el modo
"""
from __future__ import annotations

import difflib
import json
import os
import subprocess
import tempfile
import wave

import numpy as np

from nucleo import ia, teams
from nucleo.config import guardar_sesion, leer_sesion, marcar_estado

_MODELO_WHISPER = None


# ---------------------------------------------------------------------
#  utilidades
# ---------------------------------------------------------------------
def mmss(s: float) -> str:
    s = int(s)
    h, m, sec = s // 3600, (s % 3600) // 60, s % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def srt_t(s: float) -> str:
    ms = int(round(s * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    sec, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"


def leer_wav(ruta: str) -> np.ndarray:
    """WAV -> float32 mono 16 kHz (lo que espera Whisper)."""
    with wave.open(ruta, "rb") as w:
        sr, ch = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    if sr != 16000:
        n = int(len(x) * 16000 / sr)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    return x


def tiene_voz(ruta: str, umbral_rms: float = 120.0) -> bool:
    """Descarta pistas en silencio (ej. no había nadie más o el mic estaba muteado)."""
    try:
        with wave.open(ruta, "rb") as w:
            datos = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
    except Exception:  # noqa: BLE001
        return False
    if datos.size == 0:
        return False
    ventanas = datos[: datos.size // 16000 * 16000].reshape(-1, 16000) if datos.size >= 16000 else datos[None, :]
    rms = np.sqrt((ventanas ** 2).mean(axis=1))
    return bool((rms > umbral_rms).sum() >= 3)


# ---------------------------------------------------------------------
#  Transcripción
# ---------------------------------------------------------------------
def _cargar_whisper(cfg: dict, disp: str):
    from faster_whisper import WhisperModel
    tipo = "float16" if disp == "cuda" else "int8"
    raiz = cfg.get("carpeta_modelos") or None
    if raiz:
        raiz = os.path.join(os.path.expanduser(raiz), "whisper")
        os.makedirs(raiz, exist_ok=True)
    print(f"  Cargando Whisper '{cfg.get('modelo_local', 'base')}' en {disp} (la primera vez lo descarga)...")
    return WhisperModel(cfg.get("modelo_local", "base"), device=disp, compute_type=tipo, download_root=raiz)


def _es_error_gpu(e: Exception) -> bool:
    t = str(e).lower()
    return any(x in t for x in ("cuda", "cublas", "cudnn", "gpu", ".dll"))


def _whisper_local(ruta: str, cfg: dict, idioma: str) -> list[dict]:
    global _MODELO_WHISPER
    disp = cfg.get("dispositivo", "auto")
    if disp == "auto":
        try:
            import ctranslate2
            disp = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:  # noqa: BLE001
            disp = "cpu"

    audio = leer_wav(ruta)  # se pasa ya cargado: evita depender de PyAV (cambia entre versiones)

    def correr(modelo):
        segs, _ = modelo.transcribe(audio, language=idioma or None, vad_filter=True, beam_size=5,
                                    condition_on_previous_text=False)
        return [{"ini": float(s.start), "fin": float(s.end), "texto": s.text.strip()}
                for s in segs if s.text.strip()]

    try:
        if _MODELO_WHISPER is None:
            _MODELO_WHISPER = _cargar_whisper(cfg, disp)
        return correr(_MODELO_WHISPER)
    except Exception as e:  # noqa: BLE001
        if disp == "cuda" and _es_error_gpu(e):
            print(f"  [info] La GPU no está lista ({str(e)[:80]}...). Sigo con CPU.")
            _MODELO_WHISPER = _cargar_whisper(cfg, "cpu")
            return correr(_MODELO_WHISPER)
        if "112" in str(e) or "espacio" in str(e).lower() or "disk space" in str(e).lower():
            raise RuntimeError("No hay espacio en el disco para descargar el modelo de Whisper. "
                               "Libera espacio o usa 'carpeta_modelos' en otro disco (config.toml).") from e
        raise


def _whisper_api(ruta: str, cfg: dict, idioma: str, trozo_seg: int = 600) -> list[dict]:
    """Cualquier endpoint compatible con OpenAI /audio/transcriptions (OpenAI, Groq...)."""
    import requests
    url = cfg["api_base_url"].rstrip("/") + "/audio/transcriptions"
    key = os.environ.get(cfg.get("api_key_env", ""), "")
    with wave.open(ruta, "rb") as w:
        dur = w.getnframes() / w.getframerate()
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        ini = 0.0
        while ini < dur:
            parte = os.path.join(tmp, "parte.m4a")
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", str(ini),
                            "-t", str(trozo_seg), "-i", ruta, "-c:a", "aac", "-b:a", "48k", parte], check=True)
            with open(parte, "rb") as f:
                datos = {"model": cfg["api_modelo"], "response_format": "verbose_json"}
                if idioma:
                    datos["language"] = idioma
                r = requests.post(url, headers={"Authorization": f"Bearer {key}"},
                                  files={"file": ("audio.m4a", f, "audio/mp4")}, data=datos, timeout=600)
            r.raise_for_status()
            for s in r.json().get("segments", []):
                txt = s.get("text", "").strip()
                if txt:
                    out.append({"ini": ini + float(s["start"]), "fin": ini + float(s["end"]), "texto": txt})
            ini += trozo_seg
    return out


def transcribir(ruta: str, cfg_t: dict, idioma: str) -> list[dict]:
    if cfg_t.get("motor", "local") == "api":
        return _whisper_api(ruta, cfg_t, idioma)
    return _whisper_local(ruta, cfg_t, idioma)


# ---------------------------------------------------------------------
#  Separación de hablantes (diarización con pyannote, 100% local tras descargar)
# ---------------------------------------------------------------------
def _modelo_en_cache(modelo: str) -> bool:
    """¿Ya está descargado el modelo en HF_HOME (modelos/)? Entonces se trabaja sin conexión."""
    base = os.path.join(os.environ.get("HF_HOME", ""), "hub", "models--" + modelo.replace("/", "--"), "snapshots")
    return os.path.isdir(base) and bool(os.listdir(base))


def _privacidad_hf(modelo: str) -> None:
    """Sin telemetría de pyannote ni de Hugging Face; sin red si el modelo ya está en disco."""
    os.environ.setdefault("PYANNOTE_METRICS_ENABLED", "0")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    if _modelo_en_cache(modelo):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")


def diarizar(ruta: str, cfg_h: dict, info: dict | None = None) -> list[tuple[float, float, str]] | None:
    """Turnos (inicio, fin, etiqueta) o None. Si pasas `info`, se llena con ok / motivo / n_hablantes."""
    info = info if info is not None else {}

    def falla(motivo: str, detalle: str = "") -> None:
        info.update(ok=False, motivo=motivo, n_hablantes=0)
        print(f"  [aviso] {motivo}" + (f"\n          {detalle}" if detalle else ""))

    if not cfg_h.get("separar", True):
        info.update(ok=False, motivo="La separación de hablantes está desactivada en config.toml.", n_hablantes=0)
        return None
    modelo = cfg_h.get("modelo", "pyannote/speaker-diarization-community-1")
    _privacidad_hf(modelo)
    try:
        import torch
        from pyannote.audio import Pipeline
    except ImportError:
        falla("pyannote.audio no está instalado: los demás quedarán como 'Otros'.",
              "Instálalo con:  instalar hablantes")
        return None
    token = os.environ.get(cfg_h.get("hf_token_env", "HF_TOKEN"), "") or None
    if not token and not _modelo_en_cache(modelo):
        falla("Falta HF_TOKEN para descargar el modelo de voces.",
              "Pégalo en .env (HF_TOKEN=...) y acepta las condiciones de " + modelo + " en huggingface.co")
        return None
    try:
        try:
            pipe = Pipeline.from_pretrained(modelo, token=token)
        except TypeError:  # pyannote 3.x
            pipe = Pipeline.from_pretrained(modelo, use_auth_token=token)
    except Exception as e:  # noqa: BLE001
        falla(f"No pude cargar {modelo}: {e}",
              "Revisa HF_TOKEN y que aceptaste las condiciones del modelo en huggingface.co")
        return None
    if pipe is None:
        falla(f"No pude cargar {modelo}: acceso denegado.",
              "Acepta las condiciones del modelo en huggingface.co con la misma cuenta del token.")
        return None
    if torch.cuda.is_available():
        pipe.to(torch.device("cuda"))
    kwargs = {}
    if cfg_h.get("min_hablantes"):
        kwargs["min_speakers"] = int(cfg_h["min_hablantes"])
    if cfg_h.get("max_hablantes"):
        kwargs["max_speakers"] = int(cfg_h["max_hablantes"])
    try:
        # Cargamos el audio nosotros (evita depender de torchcodec/ffmpeg dentro de pyannote)
        with wave.open(ruta, "rb") as w:
            sr = w.getframerate()
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0
        resultado = pipe({"waveform": torch.from_numpy(x)[None, :], "sample_rate": sr}, **kwargs)
        anot = getattr(resultado, "speaker_diarization", resultado)  # pyannote 4 vs 3
        turnos = [(t.start, t.end, lab) for t, _, lab in anot.itertracks(yield_label=True)]
    except Exception as e:  # noqa: BLE001
        falla(f"Falló la separación de voces: {e}")
        return None
    info.update(ok=True, motivo="", n_hablantes=len({t[2] for t in turnos}))
    return turnos


def asignar_hablantes(segs: list[dict], turnos, prefijo: str = "Persona") -> None:
    if not turnos:
        for s in segs:
            s["quien"] = "Otros"
        return
    nombres: dict[str, str] = {}
    for s in segs:
        mejor, solape_max = None, 0.0
        for a, b, lab in turnos:
            solape = min(s["fin"], b) - max(s["ini"], a)
            if solape > solape_max:
                mejor, solape_max = lab, solape
        if mejor is None:  # sin solape: el turno más cercano
            mejor = min(turnos, key=lambda t: min(abs(t[0] - s["fin"]), abs(t[1] - s["ini"])))[2]
        if mejor not in nombres:
            nombres[mejor] = f"{prefijo} {len(nombres) + 1}"
        s["quien"] = nombres[mejor]


# ---------------------------------------------------------------------
#  Unir pistas
# ---------------------------------------------------------------------
def _norm(t: str) -> str:
    return "".join(c for c in t.lower() if c.isalnum() or c == " ")


def quitar_eco(mios: list[dict], otros: list[dict], umbral: float = 0.75) -> list[dict]:
    """Si no usas audífonos, el mic capta los parlantes: quita esas frases duplicadas."""
    limpios = []
    for s in mios:
        eco = False
        for o in otros:
            if min(s["fin"], o["fin"]) - max(s["ini"], o["ini"]) > -1.0:
                if difflib.SequenceMatcher(None, _norm(s["texto"]), _norm(o["texto"])).ratio() >= umbral:
                    eco = True
                    break
        if not eco:
            limpios.append(s)
    return limpios


def unir(segs: list[dict], pausa: float = 1.5) -> list[dict]:
    segs = sorted(segs, key=lambda s: s["ini"])
    out: list[dict] = []
    for s in segs:
        if out and out[-1]["quien"] == s["quien"] and s["ini"] - out[-1]["fin"] <= pausa:
            out[-1]["fin"] = max(out[-1]["fin"], s["fin"])
            out[-1]["texto"] += " " + s["texto"]
        else:
            out.append(dict(s))
    return out


# ---------------------------------------------------------------------
#  Salidas
# ---------------------------------------------------------------------
def texto_transcripcion(segs: list[dict]) -> str:
    return "\n\n".join(f"**[{mmss(s['ini'])}] {s['quien']}:** {s['texto']}" for s in segs)


def escribir_salidas(carpeta: str, meta: dict, segs: list[dict], cfg: dict, con_notas: bool = True):
    with open(os.path.join(carpeta, "transcripcion.json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "segmentos": segs}, f, ensure_ascii=False, indent=1)
    cuerpo = texto_transcripcion(segs)
    titulo = (meta.get("titulo") or os.path.basename(carpeta)).replace("_", " ")
    with open(os.path.join(carpeta, "transcripcion.md"), "w", encoding="utf-8") as f:
        f.write(f"# Transcripción — {titulo}\n\n"
                f"- Inicio: {meta.get('inicio_legible', '')}\n- Duración: {mmss(meta.get('duracion', 0))}\n"
                f"- Modo: {meta.get('modo', '')}\n\n---\n\n{cuerpo}\n")
    with open(os.path.join(carpeta, "transcripcion.srt"), "w", encoding="utf-8") as f:
        for i, s in enumerate(segs, 1):
            f.write(f"{i}\n{srt_t(s['ini'])} --> {srt_t(s['fin'])}\n{s['quien']}: {s['texto']}\n\n")
    if not con_notas:
        return
    if not segs:
        notas = "_No se detectó voz en la grabación._"
    else:
        print("  Generando notas...")
        contexto = ""
        yo = cfg.get("hablantes", {}).get("nombre_yo", "Yo")
        if meta.get("fuente") == "teams" and not any(s["quien"] == yo for s in segs):
            contexto = ('Es una transcripción de Teams y no sé cuál de los participantes soy yo: '
                        'no hay un hablante "Yo". Lista las tareas agrupadas por persona.')
        try:
            notas = ia.generar_notas(cuerpo, meta.get("modo", "reunion"), cfg.get("ia", {}), contexto)
        except Exception as e:  # noqa: BLE001
            print(f"  [aviso] Falló la IA ({e}); genero notas sin IA.")
            notas = ia.notas_sin_ia(cuerpo, meta.get("modo", "reunion"))
    with open(os.path.join(carpeta, "notas.md"), "w", encoding="utf-8") as f:
        f.write(f"# Notas — {titulo}\n\n{notas}\n\n---\n_Transcripción completa: transcripcion.md_\n")


# ---------------------------------------------------------------------
#  Proceso completo de una sesión
# ---------------------------------------------------------------------
def procesar_sesion(carpeta: str, cfg: dict, quien: str = "local"):
    """Procesa una sesión y deja su estado en sesion.json (procesando -> listo | error)."""
    marcar_estado(carpeta, "procesando", quien=quien)
    try:
        _procesar(carpeta, cfg)
    except Exception as e:  # noqa: BLE001
        marcar_estado(carpeta, "error", error=str(e), quien=quien)
        raise
    marcar_estado(carpeta, "listo", quien=quien)


def _procesar(carpeta: str, cfg: dict):
    meta = leer_sesion(carpeta)
    if meta.get("fuente") == "teams":
        _procesar_teams(carpeta, meta, cfg)
        return
    idioma = cfg["general"].get("idioma", "es")
    cfg_t, cfg_h = cfg["transcripcion"], cfg["hablantes"]
    nombre_yo = cfg_h.get("nombre_yo", "Yo")
    pistas = meta.get("pistas", {})
    mic = os.path.join(carpeta, pistas["microfono"]) if pistas.get("microfono") else None
    sis = os.path.join(carpeta, pistas["sistema"]) if pistas.get("sistema") else None

    mios, otros = [], []
    diar: dict = {}  # resultado de la separación de voces: se guarda en sesion.json
    if sis and tiene_voz(sis):
        print("  Transcribiendo audio de los demás (sistema)...")
        otros = transcribir(sis, cfg_t, idioma)
        print("  Separando hablantes...")
        asignar_hablantes(otros, diarizar(sis, cfg_h, diar))
    if mic and tiene_voz(mic):
        print("  Transcribiendo tu micrófono...")
        mios = transcribir(mic, cfg_t, idioma)
        etiqueta_mic = nombre_yo if sis else None
        if etiqueta_mic:
            for s in mios:
                s["quien"] = etiqueta_mic
            if cfg["audio"].get("quitar_eco", True) and otros:
                mios = quitar_eco(mios, otros)
        else:  # solo hay una pista (ej. clase presencial o archivo importado): diarizar esa
            print("  Separando hablantes...")
            asignar_hablantes(mios, diarizar(mic, cfg_h, diar))
    segs = unir(otros + mios)
    if diar:
        meta["diarizacion"] = diar
        guardar_sesion(carpeta, meta)
    escribir_salidas(carpeta, meta, segs, cfg)
    print(f"  Listo -> {carpeta}")


def _procesar_teams(carpeta: str, meta: dict, cfg: dict):
    """La transcripción ya viene hecha por Teams: solo se lee y se generan las notas."""
    original = os.path.join(carpeta, meta["transcripcion_original"])
    with open(original, "rb") as f:
        segs = teams.leer(original, f.read())
    cfg_h = cfg["hablantes"]
    teams.marcar_mis_intervenciones(segs, cfg_h.get("nombre_teams", ""), cfg_h.get("nombre_yo", "Yo"))
    escribir_salidas(carpeta, meta, unir(segs), cfg)
    print(f"  Listo -> {carpeta}")


def renombrar(carpeta: str, cambios: dict[str, str], cfg: dict, regenerar_notas: bool):
    ruta = os.path.join(carpeta, "transcripcion.json")
    with open(ruta, encoding="utf-8") as f:
        datos = json.load(f)
    for s in datos["segmentos"]:
        s["quien"] = cambios.get(s["quien"], s["quien"])
    escribir_salidas(carpeta, datos["meta"], unir(datos["segmentos"]), cfg, con_notas=regenerar_notas)
