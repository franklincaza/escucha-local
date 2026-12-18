"""Captura de audio (micrófono + audio del sistema) y de pantalla.

Idea clave: el audio se graba SIEMPRE en un búfer circular en memoria
(los últimos N minutos). Cuando presionas "rescatar", ese búfer se vuelca
a disco y la grabación continúa. Así no pierdes las indicaciones que
empezaron antes de que alcanzaras a darle "grabar".

Se graban dos pistas separadas:
  - microfono.wav  -> tu voz  (se etiqueta como "Yo")
  - sistema.wav    -> lo que suena en el PC (Teams/Zoom/Meet/clase): los demás
Tener las pistas separadas ya resuelve el "quién habló" entre tú y los demás;
luego la diarización separa a los demás entre sí.
"""
from __future__ import annotations

import collections
import datetime as dt
import glob
import os
import shutil
import subprocess
import sys
import threading
import time
import wave

import numpy as np

SR = 16000            # 16 kHz mono es lo que usa Whisper
BLOQUE_SEG = 0.5
RUTA_LOG = None       # app.py la define: carpeta_salida/escucha.log


def registrar(msg: str):
    """Imprime y guarda en escucha.log (para poder diagnosticar errores)."""
    print(msg)
    if RUTA_LOG:
        try:
            with open(RUTA_LOG, "a", encoding="utf-8") as f:
                f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
        except OSError:
            pass


def _init_com_en_hilo():
    """soundcard usa WASAPI (COM) en Windows; cada hilo debe inicializar COM."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
        except Exception:
            pass


# =====================================================================
#  Backend 1 (Windows, recomendado): PyAudioWPatch -> WASAPI + loopback
# =====================================================================
_PA = None
_PA_LOCK = threading.RLock()   # PortAudio NO es seguro si dos hilos lo inician a la vez


def _pa():
    """Una sola instancia de PyAudio para todo el programa."""
    global _PA
    with _PA_LOCK:
        if _PA is None:
            import pyaudiowpatch as pyaudio
            _PA = pyaudio.PyAudio()
        return _PA


def _usar_pyaudio() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import pyaudiowpatch  # noqa: F401
        return True
    except ImportError:
        return False


class _GrabadorPA:
    """Imita la interfaz de soundcard: with disp.recorder(...) as r: r.record(n)."""

    def __init__(self, info: dict):
        self.info = info

    def recorder(self, samplerate=SR, channels=1, blocksize=None):
        return _StreamPA(self.info)


class _StreamPA:
    def __init__(self, info):
        self.info = info
        self.rate = int(info["defaultSampleRate"])
        self.ch = max(1, int(info["maxInputChannels"]))
        self.resto = np.zeros(0, np.float32)

    def __enter__(self):
        import pyaudiowpatch as pyaudio
        self.pa = _pa()
        # Algunos micrófonos (webcams, diademas) reportan canales/frecuencia que luego
        # no aceptan: probamos combinaciones hasta que una abra.
        canales = list(dict.fromkeys([self.ch, 1, 2, 4, 6, 8]))
        tasas = list(dict.fromkeys([self.rate, 48000, 44100, 32000, 16000]))
        ultimo = None
        for ch in canales:
            for rate in tasas:
                try:
                    self.stream = self.pa.open(format=pyaudio.paInt16, channels=ch, rate=rate,
                                               input=True, input_device_index=int(self.info["index"]),
                                               frames_per_buffer=int(rate * 0.1))
                    self.ch, self.rate = ch, rate
                    registrar(f"Audio abierto: {self.info['name']} ({ch} canales, {rate} Hz)")
                    return self
                except OSError as e:
                    ultimo = e
        raise OSError(f"No pude abrir '{self.info['name']}' con ninguna configuración: {ultimo}")

    def __exit__(self, *a):
        with _PA_LOCK:
            try:
                self.stream.stop_stream()
                self.stream.close()
            except Exception:  # noqa: BLE001
                pass

    def record(self, numframes: int) -> np.ndarray:
        """Devuelve `numframes` muestras a 16 kHz, float32, forma (n, 1)."""
        necesarias = int(np.ceil(numframes * self.rate / SR))
        crudo = self.stream.read(necesarias, exception_on_overflow=False)
        x = np.frombuffer(crudo, np.int16).astype(np.float32) / 32768.0
        x = x.reshape(-1, self.ch).mean(axis=1)
        if self.rate != SR:  # re-muestreo lineal a 16 kHz
            n_out = int(len(x) * SR / self.rate)
            x = np.interp(np.linspace(0, len(x) - 1, n_out), np.arange(len(x)), x).astype(np.float32)
        x = np.concatenate([self.resto, x])
        out, self.resto = x[:numframes], x[numframes:]
        if len(out) < numframes:
            out = np.concatenate([out, np.zeros(numframes - len(out), np.float32)])
        return out[:, None]


def _pa_dispositivos():
    import pyaudiowpatch as pyaudio
    with _PA_LOCK:
        pa = _pa()
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        todos = [pa.get_device_info_by_index(i) for i in range(pa.get_device_count())]
        todos = [d for d in todos if d["hostApi"] == wasapi["index"]]
        mics = [d for d in todos if d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice")]
        loops = [d for d in todos if d.get("isLoopbackDevice")]
        salidas = [d for d in todos if d["maxOutputChannels"] > 0 and not d.get("isLoopbackDevice")]
        def_in = pa.get_device_info_by_index(wasapi["defaultInputDevice"]) if wasapi["defaultInputDevice"] >= 0 else None
        def_out = pa.get_device_info_by_index(wasapi["defaultOutputDevice"]) if wasapi["defaultOutputDevice"] >= 0 else None
        return mics, loops, salidas, def_in, def_out


def _pa_microfono(nombre: str):
    mics, _, _, def_in, _ = _pa_dispositivos()
    if nombre:
        for d in mics:
            if nombre.lower() in d["name"].lower():
                return _GrabadorPA(d)
        registrar(f"[aviso] No encontré un micrófono con '{nombre}', uso el predeterminado.")
    if def_in is None:
        raise RuntimeError("Windows no tiene micrófono predeterminado.")
    return _GrabadorPA(def_in)


def _pa_loopback(nombre: str):
    _, loops, salidas, _, def_out = _pa_dispositivos()

    if not loops:
        raise RuntimeError(
            "No hay dispositivos de loopback WASAPI. "
            "Verifica que el driver de audio soporte WASAPI loopback (pyaudiowpatch)."
        )

    objetivo = None
    if nombre:
        objetivo = next((d for d in salidas if nombre.lower() in d["name"].lower()), None)
        if not objetivo:
            registrar(f"[aviso] No encontré parlantes con '{nombre}', pruebo con el predeterminado.")
    objetivo = objetivo or def_out

    if objetivo:
        nombre_obj = objetivo["name"]
        # intento 1: el loopback empieza con el nombre de la salida
        for d in loops:
            if d["name"].startswith(nombre_obj):
                return _GrabadorPA(d)
        # intento 2: los primeros 25 chars del nombre de salida están en el loopback
        for d in loops:
            if nombre_obj[:25] in d["name"]:
                return _GrabadorPA(d)
        # intento 3: alguna palabra significativa (>4 chars) del nombre salida en el loopback
        palabras = [p for p in nombre_obj.split() if len(p) > 4]
        for d in loops:
            if any(p.lower() in d["name"].lower() for p in palabras):
                return _GrabadorPA(d)
        registrar(
            f"[aviso] No pude emparejar '{nombre_obj}' con un loopback. "
            f"Loopbacks disponibles: {[d['name'] for d in loops]}"
        )

    # fallback: usar el primer loopback disponible
    registrar(f"[aviso] Usando loopback: {loops[0]['name']}")
    return _GrabadorPA(loops[0])


def _buscar(lista, texto):
    texto = (texto or "").lower()
    for d in lista:
        if texto in d.name.lower():
            return d
    return None


def obtener_microfono(nombre: str = ""):
    if _usar_pyaudio():
        return _pa_microfono(nombre)
    import soundcard as sc
    if nombre:
        d = _buscar(sc.all_microphones(include_loopback=False), nombre)
        if d:
            return d
        print(f"[aviso] No encontré un micrófono con '{nombre}', uso el predeterminado.")
    return sc.default_microphone()


def obtener_loopback(nombre: str = ""):
    """Devuelve el 'micrófono loopback' de los parlantes: graba lo que suena."""
    if _usar_pyaudio():
        return _pa_loopback(nombre)
    import soundcard as sc
    parlante = None
    if nombre:
        parlante = _buscar(sc.all_speakers(), nombre)
        if not parlante:
            print(f"[aviso] No encontré parlantes con '{nombre}', uso los predeterminados.")
    parlante = parlante or sc.default_speaker()
    return sc.get_microphone(id=str(parlante.name), include_loopback=True)


def listar_salidas() -> list[str]:
    """Nombres de las salidas reales (sin dispositivos virtuales como Steam)."""
    if _usar_pyaudio():
        _, _, salidas, _, _ = _pa_dispositivos()
        nombres = [d["name"] for d in salidas]
    else:
        import soundcard as sc
        nombres = [x.name for x in sc.all_speakers()]
    return [n for n in nombres if "steam" not in n.lower()]


def listar_loopbacks() -> list[str]:
    """Nombres de los dispositivos de loopback WASAPI disponibles en este equipo."""
    if _usar_pyaudio():
        _, loops, _, _, _ = _pa_dispositivos()
        return [d["name"] for d in loops]
    import soundcard as sc
    normales = {m.name for m in sc.all_microphones(include_loopback=False)}
    return [m.name for m in sc.all_microphones(include_loopback=True) if m.name not in normales]


def obtener_loopback_directo(nombre_loopback: str):
    """Abre un loopback por su nombre exacto (como lo devuelve listar_loopbacks).
    Evita el mapeo output→loopback y es más fiable en equipos desconocidos.
    """
    if _usar_pyaudio():
        _, loops, _, _, _ = _pa_dispositivos()
        # match exacto
        for d in loops:
            if d["name"] == nombre_loopback:
                return _GrabadorPA(d)
        # match parcial como fallback
        for d in loops:
            if nombre_loopback.lower() in d["name"].lower():
                return _GrabadorPA(d)
        if loops:
            registrar(f"[aviso] No encontré loopback '{nombre_loopback}', uso el primero disponible.")
            return _GrabadorPA(loops[0])
        raise RuntimeError("No hay dispositivos de loopback disponibles en este equipo.")
    import soundcard as sc
    return sc.get_microphone(id=nombre_loopback, include_loopback=True)


def mezclar_wavs(rutas: list[str], salida: str):
    """Suma varias pistas mono 16 kHz alineadas desde el inicio."""
    pistas = []
    for r in rutas:
        with wave.open(r, "rb") as w:
            pistas.append(np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.int32))
    largo = max((len(p) for p in pistas), default=0)
    total = np.zeros(largo, np.int32)
    for p in pistas:
        total[: len(p)] += p
    with wave.open(salida, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(np.clip(total, -32768, 32767).astype(np.int16).tobytes())


def obtener_lista_dispositivos() -> dict:
    """Devuelve listas de micrófonos, salidas y loopbacks como diccionario (para la API)."""
    try:
        if _usar_pyaudio():
            mics, loops, salidas, def_in, def_out = _pa_dispositivos()
            return {
                "micros": [d["name"] for d in mics],
                "salidas": [d["name"] for d in salidas],
                "loopbacks": [d["name"] for d in loops],
                "default_mic": def_in["name"] if def_in else "",
                "default_salida": def_out["name"] if def_out else "",
            }
        import soundcard as sc
        normales = {m.name for m in sc.all_microphones(include_loopback=False)}
        return {
            "micros": [m.name for m in sc.all_microphones(include_loopback=False)],
            "salidas": [s.name for s in sc.all_speakers()],
            "loopbacks": [m.name for m in sc.all_microphones(include_loopback=True) if m.name not in normales],
            "default_mic": sc.default_microphone().name,
            "default_salida": sc.default_speaker().name,
        }
    except Exception as e:  # noqa: BLE001
        return {"micros": [], "salidas": [], "loopbacks": [], "default_mic": "", "default_salida": "", "error": str(e)}


def probar_dispositivo(tipo: str, nombre: str, segundos: int = 3) -> dict:
    """Graba brevemente y devuelve el nivel RMS detectado.
    tipo: "microfono" | "salida"
    """
    if tipo == "microfono":
        fabrica = lambda: obtener_microfono(nombre)  # noqa: E731
    elif tipo == "salida":
        fabrica = lambda: obtener_loopback(nombre)  # noqa: E731
    else:
        return {"ok": False, "nivel": 0.0, "mensaje": "Tipo inválido. Usa 'microfono' o 'salida'."}

    fuente = FuenteAudio(f"prueba_{tipo}", fabrica, 1)
    fuente.start()
    if not fuente.listo.wait(6.0):
        fuente.parar()
        return {"ok": False, "nivel": 0.0, "mensaje": "El dispositivo tardó demasiado en responder."}
    if fuente.error:
        fuente.parar()
        return {"ok": False, "nivel": 0.0, "mensaje": str(fuente.error)}

    time.sleep(max(1, int(segundos)))
    fuente.parar()

    with fuente.lock:
        if not fuente.buffer:
            return {"ok": True, "nivel": 0.0, "mensaje": "No se capturó audio. ¿Está silenciado el dispositivo?"}
        datos = np.concatenate([pcm for _, pcm in fuente.buffer]).astype(np.float32) / 32767.0

    rms = float(np.sqrt(np.mean(datos ** 2)))
    nivel = min(1.0, rms * 8)

    if rms < 0.001:
        mensaje = "Silencio total — ¿está silenciado o desconectado?"
    elif rms < 0.01:
        mensaje = "Señal muy baja. Habla más fuerte o sube el volumen."
    elif rms < 0.05:
        mensaje = "Señal detectada (nivel bajo)."
    else:
        mensaje = "Señal buena — el dispositivo funciona correctamente."

    return {"ok": True, "nivel": nivel, "rms": round(rms, 5), "mensaje": mensaje}


def listar_dispositivos():
    if _usar_pyaudio():
        mics, _, salidas, def_in, def_out = _pa_dispositivos()
        print("Micrófonos:")
        for m in mics:
            print("  -", m["name"])
        print("Parlantes / salidas (se graba lo que suena aquí):")
        for s_ in salidas:
            print("  -", s_["name"])
        print(f"\nPredeterminados -> mic: {def_in['name'] if def_in else '-'} | "
              f"salida: {def_out['name'] if def_out else '-'}")
        return
    import soundcard as sc
    print("Micrófonos:")
    for m in sc.all_microphones(include_loopback=False):
        print("  -", m.name)
    print("Parlantes / salidas (se graba lo que suena aquí):")
    for s in sc.all_speakers():
        print("  -", s.name)
    print(f"\nPredeterminados -> mic: {sc.default_microphone().name} | salida: {sc.default_speaker().name}")


class _Cerrar:
    def __init__(self, ctx):
        self.ctx = ctx

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.ctx.__exit__(*a)


class FuenteAudio(threading.Thread):
    """Graba una fuente de audio en un búfer circular y, si hay sesión, a disco."""

    def __init__(self, nombre: str, fabrica_dispositivo, minutos_buffer: int):
        super().__init__(daemon=True, name=f"audio-{nombre}")
        self.nombre = nombre
        self.fabrica = fabrica_dispositivo
        self.max_muestras = int(minutos_buffer * 60 * SR)
        self.buffer: collections.deque = collections.deque()  # (t_inicio, int16[])
        self.n_buffer = 0
        self.lock = threading.Lock()
        self.detener = threading.Event()
        self.escritor: wave.Wave_write | None = None
        self.error: Exception | None = None
        self.listo = threading.Event()

    # ---------------- hilo de captura ----------------
    def run(self):
        _init_com_en_hilo()
        try:
            n = int(SR * BLOQUE_SEG)
            with _PA_LOCK:  # abrir dispositivos de a uno (evita que se crucen)
                disp = self.fabrica()
                ctx = disp.recorder(samplerate=SR, channels=1, blocksize=n)
                rec = ctx.__enter__()
            with _Cerrar(ctx):
                t0 = time.time()
                total = 0
                self.listo.set()
                while not self.detener.is_set():
                    datos = rec.record(numframes=n)
                    if datos.ndim > 1:
                        datos = datos.mean(axis=1)
                    pcm = (np.clip(datos, -1.0, 1.0) * 32767).astype(np.int16)
                    # El loopback de Windows no entrega datos cuando no suena nada:
                    # rellenamos con silencio según el reloj para no desincronizar pistas.
                    esperado = int((time.time() - t0) * SR)
                    falta = esperado - (total + len(pcm))
                    if falta > int(SR * 0.3):
                        pcm = np.concatenate([np.zeros(falta, np.int16), pcm])
                    t_ini = t0 + total / SR
                    total += len(pcm)
                    self._agregar(t_ini, pcm)
        except Exception as e:  # noqa: BLE001
            import traceback
            self.error = e
            self.listo.set()
            if isinstance(e, RuntimeError) and "loopback" in str(e):
                registrar(f"[aviso] '{self.nombre}' no está disponible ahora (¿desconectado?). Se ignora.")
            else:
                registrar(f"[error] Fuente '{self.nombre}': {e!r}\n{traceback.format_exc()}")

    def _agregar(self, t_ini: float, pcm: np.ndarray):
        with self.lock:
            self.buffer.append((t_ini, pcm))
            self.n_buffer += len(pcm)
            while self.n_buffer > self.max_muestras and len(self.buffer) > 1:
                _, viejo = self.buffer.popleft()
                self.n_buffer -= len(viejo)
            if self.escritor:
                self.escritor.writeframes(pcm.tobytes())

    # ---------------- sesiones ----------------
    def segundos_disponibles(self) -> float:
        with self.lock:
            return self.n_buffer / SR

    def iniciar_sesion(self, ruta: str, t_desde: float):
        """Empieza a escribir en `ruta` incluyendo el audio del búfer desde t_desde."""
        with self.lock:
            w = wave.open(ruta, "wb")
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            primero = self.buffer[0][0] if self.buffer else time.time()
            if primero > t_desde:  # esta fuente arrancó después: rellenar al inicio
                w.writeframes(np.zeros(int((primero - t_desde) * SR), np.int16).tobytes())
            for t_ini, pcm in self.buffer:
                t_fin = t_ini + len(pcm) / SR
                if t_fin <= t_desde:
                    continue
                if t_ini < t_desde:
                    pcm = pcm[int((t_desde - t_ini) * SR):]
                w.writeframes(pcm.tobytes())
            self.escritor = w

    def terminar_sesion(self):
        with self.lock:
            if self.escritor:
                self.escritor.close()
                self.escritor = None

    def parar(self):
        self.detener.set()
        self.terminar_sesion()


# =====================================================================
#  Pantalla (ffmpeg + gdigrab en Windows)
# =====================================================================
def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("No encontré ffmpeg. Instálalo con:  winget install Gyan.FFmpeg")
    return exe


def _args_entrada_pantalla(cfg_video):
    fps = str(cfg_video.get("fps", 5))
    pantalla = cfg_video.get("pantalla", "desktop")
    if sys.platform == "win32":
        return ["-f", "gdigrab", "-framerate", fps, "-i", pantalla]
    if sys.platform == "darwin":
        return ["-f", "avfoundation", "-framerate", fps, "-i", "1:none"]
    return ["-f", "x11grab", "-framerate", fps, "-i", os.environ.get("DISPLAY", ":0")]


def _args_codec(cfg_video):
    return ["-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264",
            "-preset", "veryfast", "-crf", str(cfg_video.get("calidad_crf", 30)),
            "-pix_fmt", "yuv420p"]


class GrabadorPantalla:
    """Dos modos:
    - buffer_continuo=False: graba solo mientras hay sesión.
    - buffer_continuo=True : graba siempre en segmentos de 30 s y borra los viejos,
      así también se puede rescatar el video de los últimos N minutos.
    """
    SEG = 30

    def __init__(self, cfg_video: dict, minutos_buffer: int, carpeta_tmp: str):
        self.cfg = cfg_video
        self.continuo = bool(cfg_video.get("buffer_continuo", False))
        self.minutos = minutos_buffer
        self.tmp = carpeta_tmp
        os.makedirs(self.tmp, exist_ok=True)
        self.proc: subprocess.Popen | None = None
        self.t_inicio_proc = 0.0
        self._limpiador = None
        self._stop = threading.Event()

    def _lanzar(self, salida_args):
        cmd = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
               *_args_entrada_pantalla(self.cfg), *_args_codec(self.cfg), *salida_args]
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        self.t_inicio_proc = time.time()
        return subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=flags)

    @staticmethod
    def _cerrar(proc):
        if proc and proc.poll() is None:
            try:
                proc.stdin.write(b"q")
                proc.stdin.flush()
                proc.wait(timeout=15)
            except Exception:  # noqa: BLE001
                proc.kill()

    # --- modo continuo ---
    def arrancar_buffer(self):
        if not self.continuo:
            return
        patron = os.path.join(self.tmp, "seg_%Y%m%d-%H%M%S.mp4")
        self.proc = self._lanzar(["-f", "segment", "-segment_time", str(self.SEG),
                                  "-reset_timestamps", "1", "-strftime", "1", patron])
        self._limpiador = threading.Thread(target=self._limpiar, daemon=True)
        self._limpiador.start()

    def _limpiar(self):
        while not self._stop.wait(30):
            limite = time.time() - self.minutos * 60 - 2 * self.SEG
            for f in glob.glob(os.path.join(self.tmp, "seg_*.mp4")):
                if self._t_segmento(f) < limite:
                    try:
                        os.remove(f)
                    except OSError:
                        pass

    @staticmethod
    def _t_segmento(ruta):
        base = os.path.basename(ruta)[4:-4]
        return dt.datetime.strptime(base, "%Y%m%d-%H%M%S").timestamp()

    # --- sesiones ---
    def iniciar_sesion(self, carpeta: str):
        if not self.continuo:
            self.proc_sesion = self._lanzar([os.path.join(carpeta, "_pantalla.mp4")])
            self.t_sesion_video = self.t_inicio_proc

    def terminar_sesion(self, carpeta: str, t_desde: float, t_hasta: float) -> tuple[str | None, float]:
        """Devuelve (ruta_video, desfase_seg): el video empieza `desfase` s después del audio."""
        if not self.continuo:
            self._cerrar(getattr(self, "proc_sesion", None))
            ruta = os.path.join(carpeta, "_pantalla.mp4")
            if os.path.exists(ruta):
                return ruta, max(0.0, self.t_sesion_video - t_desde)
            return None, 0.0
        # Modo continuo: concatenar segmentos que cubren [t_desde, t_hasta]
        time.sleep(1)
        segs = sorted(glob.glob(os.path.join(self.tmp, "seg_*.mp4")), key=self._t_segmento)
        elegidos = [s for s in segs
                    if self._t_segmento(s) + self.SEG >= t_desde and self._t_segmento(s) <= t_hasta]
        # el último segmento puede estar abierto aún; lo omitimos si no es legible
        if not elegidos:
            return None, 0.0
        lista = os.path.join(carpeta, "_segmentos.txt")
        with open(lista, "w", encoding="utf-8") as f:
            for s in elegidos:
                f.write(f"file '{os.path.abspath(s)}'\n")
        ruta = os.path.join(carpeta, "_pantalla.mp4")
        t0 = self._t_segmento(elegidos[0])
        ss = max(0.0, t_desde - t0)
        subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "concat",
                        "-safe", "0", "-i", lista, "-ss", f"{ss:.2f}", "-t", f"{t_hasta - t_desde:.2f}",
                        "-c", "copy", ruta], check=False)
        os.remove(lista)
        return (ruta if os.path.exists(ruta) else None), max(0.0, t0 - t_desde)

    def parar(self):
        self._stop.set()
        self._cerrar(self.proc)
        self._cerrar(getattr(self, "proc_sesion", None))


def unir_video_y_audio(carpeta: str, video: str | None, desfase: float, pistas: list[str]) -> str | None:
    """Crea grabacion.mp4 (video + audio mezclado) o grabacion.m4a si no hay video."""
    pistas = [p for p in pistas if p and os.path.exists(p)]
    if not pistas:
        return None
    ff = _ffmpeg()
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y"]
    if video:
        cmd += ["-itsoffset", f"{desfase:.2f}", "-i", video]
    for p in pistas:
        cmd += ["-i", p]
    base = 1 if video else 0
    if len(pistas) > 1:
        entradas = "".join(f"[{base + i}:a]" for i in range(len(pistas)))
        cmd += ["-filter_complex", f"{entradas}amix=inputs={len(pistas)}:normalize=0[a]", "-map", "[a]"]
    else:
        cmd += ["-map", f"{base}:a"]
    if video:
        salida = os.path.join(carpeta, "grabacion.mp4")
        cmd += ["-map", "0:v", "-c:v", "copy", "-c:a", "aac", "-b:a", "96k", salida]
    else:
        salida = os.path.join(carpeta, "grabacion.m4a")
        cmd += ["-c:a", "aac", "-b:a", "96k", salida]
    r = subprocess.run(cmd, check=False)
    if r.returncode == 0 and os.path.exists(salida):
        if video:
            os.remove(video)
        return salida
    return None
