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
RUTA_LOG = None       # agente.py la define: carpeta_salida/escucha.log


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


class DispositivosCambiaron(Exception):
    """PortAudio se reinició: hay que volver a abrir los dispositivos."""


_GENERACION = 0            # sube cada vez que se reinicia PortAudio
_ENTRADAS: set = set()     # flujos abiertos, para cerrarlos antes de reiniciar
MARGEN_SEG = 0.15          # colchón para que los datos alcancen a llegar


def reiniciar_audio():
    """PortAudio solo ve los dispositivos que existían al iniciarse. Para que aparezca
    un Bluetooth conectado después hay que cerrarlo todo e iniciarlo de nuevo.
    """
    global _PA, _GENERACION
    with _PA_LOCK:
        _GENERACION += 1
        for entrada in list(_ENTRADAS):
            entrada.cerrar()
        if _PA is not None:
            try:
                _PA.terminate()
            except Exception:  # noqa: BLE001
                pass
            _PA = None


class _Entrada:
    """Un dispositivo abierto en modo callback: leer nunca se bloquea, aunque el
    loopback esté en silencio o el dispositivo se haya desconectado.
    """

    def __init__(self, info: dict):
        self.info = info
        self.rate = int(info["defaultSampleRate"])
        self.ch = max(1, int(info["maxInputChannels"]))
        self.pendiente = np.zeros(0, np.float32)
        self.llegados: collections.deque = collections.deque()
        self.fluyendo = False
        self.ultimo_dato = time.monotonic()
        self.stream = None

    def abrir(self):
        import pyaudiowpatch as pyaudio
        self.continuar = pyaudio.paContinue
        # Algunos micrófonos (webcams, diademas) reportan canales/frecuencia que luego
        # no aceptan: probamos combinaciones hasta que una abra.
        canales = list(dict.fromkeys([self.ch, 1, 2, 4, 6, 8]))
        tasas = list(dict.fromkeys([self.rate, 48000, 44100, 32000, 16000]))
        ultimo = None
        for ch in canales:
            for rate in tasas:
                self.ch, self.rate = ch, rate
                try:
                    self.stream = _pa().open(format=pyaudio.paInt16, channels=ch, rate=rate,
                                             input=True, input_device_index=int(self.info["index"]),
                                             frames_per_buffer=int(rate * 0.1),
                                             stream_callback=self._recibir)
                    _ENTRADAS.add(self)
                    registrar(f"Audio abierto: {self.info['name']} ({ch} canales, {rate} Hz)")
                    return
                except OSError as e:
                    ultimo = e
        raise OSError(f"No pude abrir '{self.info['name']}' con ninguna configuración: {ultimo}")

    def _recibir(self, crudo, frames, tiempo, estado):
        x = np.frombuffer(crudo, np.int16).astype(np.float32) / 32768.0
        x = x.reshape(-1, self.ch).mean(axis=1)
        if self.rate != SR:  # re-muestreo lineal a 16 kHz
            n_out = int(len(x) * SR / self.rate)
            x = np.interp(np.linspace(0, len(x) - 1, n_out), np.arange(len(x)), x).astype(np.float32)
        self.llegados.append(x)
        self.ultimo_dato = time.monotonic()
        return (None, self.continuar)

    def leer(self, n: int) -> np.ndarray:
        """Siempre `n` muestras; lo que falte es silencio."""
        nuevos = [self.llegados.popleft() for _ in range(len(self.llegados))]
        x = np.concatenate([self.pendiente, *nuevos])
        # tras un silencio, esperar a tener un bloque completo para no entrecortar
        if not self.fluyendo and len(x) < n and nuevos:
            self.pendiente = x
            return np.zeros(n, np.float32)
        self.fluyendo = len(x) >= n
        out, self.pendiente = x[:n], x[n:][-2 * SR:]
        return np.pad(out, (0, n - len(out)))

    def cerrar(self):
        with _PA_LOCK:
            _ENTRADAS.discard(self)
            if self.stream is None:
                return
            try:
                self.stream.stop_stream()
                self.stream.close()
            except Exception:  # noqa: BLE001
                pass
            self.stream = None


class _GrabadorPA:
    """Imita la interfaz de soundcard: with disp.recorder(...) as r: r.record(n).
    Acepta varios dispositivos y los mezcla en una sola pista.
    """

    def __init__(self, infos, siempre_entrega: bool = False):
        self.infos = infos if isinstance(infos, list) else [infos]
        self.siempre_entrega = siempre_entrega  # un micrófono envía datos aun en silencio

    def recorder(self, samplerate=SR, channels=1, blocksize=None):
        return _StreamPA(self.infos, self.siempre_entrega)


class _StreamPA:
    def __init__(self, infos, siempre_entrega):
        self.infos = infos
        self.siempre_entrega = siempre_entrega
        self.entradas: list[_Entrada] = []

    def __enter__(self):
        ultimo = None
        with _PA_LOCK:
            self.generacion = _GENERACION
            for info in self.infos:
                entrada = _Entrada(info)
                try:
                    entrada.abrir()
                    self.entradas.append(entrada)
                except OSError as e:
                    ultimo = e
                    registrar(f"[aviso] {e}")
        if not self.entradas:
            raise OSError(f"No pude abrir ningún dispositivo: {ultimo}")
        self.proximo = time.monotonic() + MARGEN_SEG
        return self

    def __exit__(self, *a):
        for entrada in self.entradas:
            entrada.cerrar()

    def record(self, numframes: int) -> np.ndarray:
        """Devuelve `numframes` muestras a 16 kHz, float32, forma (n, 1)."""
        self.proximo += numframes / SR
        espera = self.proximo - time.monotonic()
        if espera < -2:  # el PC estuvo suspendido: no intentar "alcanzar" el reloj
            self.proximo = time.monotonic()
        time.sleep(max(0.0, espera))
        if self.generacion != _GENERACION:
            raise DispositivosCambiaron()
        if self.siempre_entrega and time.monotonic() - self.entradas[0].ultimo_dato > 5:
            raise OSError(f"'{self.entradas[0].info['name']}' dejó de enviar audio")
        total = np.zeros(numframes, np.float32)
        for entrada in self.entradas:
            total += entrada.leer(numframes)
        return total[:, None]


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
                return _GrabadorPA(d, siempre_entrega=True)
        registrar(f"[aviso] No encontré un micrófono con '{nombre}', uso el predeterminado.")
    if def_in is None:
        raise RuntimeError("Windows no tiene micrófono predeterminado.")
    return _GrabadorPA(def_in, siempre_entrega=True)


def _loopback_de(salida: dict, loops: list) -> dict | None:
    """Encuentra el loopback que corresponde a una salida."""
    nombre = salida["name"]
    palabras = [p.lower() for p in nombre.split() if len(p) > 4]
    criterios = (
        lambda d: d["name"].startswith(nombre),
        lambda d: nombre[:25] in d["name"],
        lambda d: any(p in d["name"].lower() for p in palabras),
    )
    for criterio in criterios:
        for d in loops:
            if criterio(d):
                return d
    return None


def _pa_loopback(nombre: str, con_predeterminado: bool):
    """Loopbacks a grabar:
      "todos" -> todas las salidas
      ""      -> la predeterminada de Windows
      texto   -> esa salida (y además la predeterminada si con_predeterminado,
                 para no perder la llamada si suena por un Bluetooth recién puesto)
    """
    _, loops, salidas, _, def_out = _pa_dispositivos()
    if not loops:
        raise RuntimeError(
            "No hay dispositivos de loopback WASAPI. "
            "Verifica que el driver de audio soporte WASAPI loopback (pyaudiowpatch)."
        )

    nombre = (nombre or "").strip()
    if nombre.lower() == "todos":
        reales = [d for d in loops if "steam" not in d["name"].lower()]
        return _GrabadorPA(reales or loops)

    elegidas = []
    if nombre:
        pedida = next((d for d in salidas if nombre.lower() in d["name"].lower()), None)
        if pedida:
            elegidas.append(pedida)
        else:
            registrar(f"[aviso] No encontré parlantes con '{nombre}', uso el predeterminado.")
    if def_out and (con_predeterminado or not elegidas):
        elegidas.append(def_out)

    elegidos: dict = {}
    for salida in elegidas:
        d = _loopback_de(salida, loops)
        if d:
            elegidos[d["index"]] = d
    if not elegidos:
        registrar(f"[aviso] No pude emparejar la salida con un loopback, uso: {loops[0]['name']}")
        return _GrabadorPA(loops[0])
    return _GrabadorPA(list(elegidos.values()))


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


def obtener_loopback(nombre: str = "", con_predeterminado: bool = False):
    """Devuelve el 'micrófono loopback' de los parlantes: graba lo que suena."""
    if _usar_pyaudio():
        return _pa_loopback(nombre, con_predeterminado)
    import soundcard as sc
    parlante = None
    if nombre and nombre.lower() != "todos":
        parlante = _buscar(sc.all_speakers(), nombre)
        if not parlante:
            print(f"[aviso] No encontré parlantes con '{nombre}', uso los predeterminados.")
    parlante = parlante or sc.default_speaker()
    return sc.get_microphone(id=str(parlante.name), include_loopback=True)


def _firma_dispositivos():
    """Foto de los dispositivos activos y predeterminados. soundcard consulta a Windows
    en cada llamada, así que ve los cambios sin reiniciar PortAudio.
    """
    import soundcard as sc

    def predeterminado(funcion):
        try:
            return funcion().id
        except Exception:  # noqa: BLE001
            return None

    return (tuple(sorted(s.id for s in sc.all_speakers())),
            tuple(sorted(m.id for m in sc.all_microphones())),
            predeterminado(sc.default_speaker), predeterminado(sc.default_microphone))


class VigilanteDispositivos(threading.Thread):
    """Reinicia el audio cuando se conecta, desconecta o cambia un dispositivo."""

    def __init__(self, cada_seg: float = 2.0):
        super().__init__(daemon=True, name="vigilante-audio")
        self.cada_seg = cada_seg
        self.detener = threading.Event()

    def run(self):
        try:
            # soundcard inicializa COM al importarse y falla si el hilo ya lo hizo antes
            import soundcard  # noqa: F401
            _init_com_en_hilo()
            actual = anterior = _firma_dispositivos()
        except Exception as e:  # noqa: BLE001
            registrar(f"[aviso] No puedo vigilar cambios de dispositivos de audio: {e!r}")
            return
        while not self.detener.wait(self.cada_seg):
            try:
                firma = _firma_dispositivos()
            except Exception:  # noqa: BLE001
                continue
            # dos lecturas iguales: Bluetooth tarda unos segundos en estabilizarse
            if firma != actual and firma == anterior:
                registrar("[info] Cambiaron los dispositivos de audio: reabro la captura.")
                actual = firma
                reiniciar_audio()
            anterior = firma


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
        self.abrio = False
        self.listo = threading.Event()

    # ---------------- hilo de captura ----------------
    def run(self):
        """Graba hasta que se pida parar; si el dispositivo falla o cambia, reabre."""
        _init_com_en_hilo()
        self.t0 = time.time()
        self.total = 0
        while not self.detener.is_set():
            try:
                self._capturar()
            except DispositivosCambiaron:
                self.detener.wait(0.3)
            except Exception as e:  # noqa: BLE001
                if repr(e) != repr(self.error):  # no repetir el mismo error en cada reintento
                    self._reportar(e)
                self.error = e
                self.listo.set()
                self.detener.wait(3)
                if self.abrio:  # mantener la línea de tiempo mientras no hay dispositivo
                    self._guardar(np.zeros(0, np.int16))

    def _capturar(self):
        n = int(SR * BLOQUE_SEG)
        with _PA_LOCK:  # abrir dispositivos de a uno (evita que se crucen)
            disp = self.fabrica()
            ctx = disp.recorder(samplerate=SR, channels=1, blocksize=n)
            rec = ctx.__enter__()
        with _Cerrar(ctx):
            self.error = None
            self.abrio = True
            self.listo.set()
            while not self.detener.is_set():
                datos = rec.record(numframes=n)
                if datos.ndim > 1:
                    datos = datos.mean(axis=1)
                self._guardar((np.clip(datos, -1.0, 1.0) * 32767).astype(np.int16))

    def _guardar(self, pcm: np.ndarray):
        # Rellenar con silencio según el reloj (huecos al reconectar o suspender)
        # para no desincronizar las pistas.
        falta = int((time.time() - self.t0) * SR) - (self.total + len(pcm))
        if falta > int(SR * 0.5):
            pcm = np.concatenate([np.zeros(falta, np.int16), pcm])
        if len(pcm):
            t_ini = self.t0 + self.total / SR
            self.total += len(pcm)
            self._agregar(t_ini, pcm)

    def _reportar(self, e: Exception):
        import traceback
        if isinstance(e, RuntimeError) and "loopback" in str(e):
            registrar(f"[aviso] '{self.nombre}' no está disponible ahora (¿desconectado?). Reintento.")
        else:
            registrar(f"[error] Fuente '{self.nombre}': {e!r} (reintento)\n{traceback.format_exc()}")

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
