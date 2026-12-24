"""Captura de audio sin hardware: PyAudioWPatch falso.

Cubre los "Problemas ya resueltos" de CLAUDE.md: cruce de dispositivos, canales de la webcam,
búfer circular, rescate, relleno de silencio y reapertura tras un error.
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import types
import unittest
import wave
from unittest import mock

import numpy as np

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "agente")]

import captura  # noqa: E402

SR = captura.SR
WASAPI = {"index": 0, "defaultInputDevice": 1, "defaultOutputDevice": 3}


def _disp(i, nombre, entrada=0, salida=0, loop=False, tasa=48000):
    return {"index": i, "name": nombre, "hostApi": 0, "maxInputChannels": entrada,
            "maxOutputChannels": salida, "defaultSampleRate": tasa, "isLoopbackDevice": loop}


DISPOSITIVOS = [
    _disp(0, "Altavoz (NVIDIA)", salida=2),
    _disp(1, "Micrófono (GENERAL WEBCAM)", entrada=2),
    _disp(2, "Speaker (Realtek)", salida=2),
    _disp(3, "Auriculares (Lenovo Services E09)", salida=2),
    _disp(4, "Altavoz (NVIDIA) [Loopback]", entrada=2, loop=True),
    _disp(5, "Speaker (Realtek) [Loopback]", entrada=2, loop=True),
    _disp(6, "Auriculares (Lenovo Services E09) [Loopback]", entrada=2, loop=True),
    _disp(7, "Steam Streaming Speakers [Loopback]", entrada=2, loop=True),
]


class _PyAudioFalso:
    """Imita pyaudiowpatch.PyAudio. `solo_canales` simula la webcam que solo acepta mono."""
    abiertos: list = []
    solo_canales: set | None = None

    def get_host_api_info_by_type(self, _tipo):
        return WASAPI

    def get_device_count(self):
        return len(DISPOSITIVOS)

    def get_device_info_by_index(self, i):
        return DISPOSITIVOS[i]

    def open(self, **kw):
        if self.solo_canales is not None and kw["channels"] not in self.solo_canales:
            raise OSError("Invalid number of channels")
        flujo = mock.Mock()
        flujo.kw = kw
        _PyAudioFalso.abiertos.append(flujo)
        return flujo

    def terminate(self):
        pass


def _modulo_falso():
    m = types.ModuleType("pyaudiowpatch")
    m.PyAudio = _PyAudioFalso
    m.paWASAPI, m.paInt16, m.paContinue = 13, 8, 0
    return m


class BaseAudioFalso(unittest.TestCase):
    def setUp(self):
        _PyAudioFalso.abiertos = []
        _PyAudioFalso.solo_canales = None
        capt = mock.patch.dict(sys.modules, {"pyaudiowpatch": _modulo_falso()})
        capt.start()
        self.addCleanup(capt.stop)
        capt = mock.patch.object(captura, "_PA", None)
        capt.start()
        self.addCleanup(capt.stop)
        capt = mock.patch.object(captura, "registrar", lambda m: None)
        capt.start()
        self.addCleanup(capt.stop)


class SeleccionDeDispositivos(BaseAudioFalso):
    def test_microfono_por_nombre_no_abre_una_salida(self):
        g = captura._pa_microfono("webcam")
        self.assertEqual([d["name"] for d in g.infos], ["Micrófono (GENERAL WEBCAM)"])
        self.assertTrue(g.siempre_entrega)

    def test_microfono_inexistente_cae_al_predeterminado(self):
        g = captura._pa_microfono("no existe")
        self.assertEqual(g.infos[0]["index"], WASAPI["defaultInputDevice"])

    def test_todos_graba_todas_las_salidas_menos_steam(self):
        nombres = [d["name"] for d in captura._pa_loopback("todos", False).infos]
        self.assertEqual(len(nombres), 3)
        self.assertFalse(any("Steam" in n for n in nombres))

    def test_salida_concreta_empareja_su_loopback(self):
        g = captura._pa_loopback("realtek", False)
        self.assertEqual([d["name"] for d in g.infos], ["Speaker (Realtek) [Loopback]"])

    def test_salida_concreta_incluye_la_predeterminada_si_se_pide(self):
        g = captura._pa_loopback("realtek", True)
        nombres = {d["name"] for d in g.infos}
        self.assertEqual(nombres, {"Speaker (Realtek) [Loopback]", "Auriculares (Lenovo Services E09) [Loopback]"})

    def test_sin_nombre_usa_la_salida_predeterminada(self):
        g = captura._pa_loopback("", False)
        self.assertEqual([d["name"] for d in g.infos], ["Auriculares (Lenovo Services E09) [Loopback]"])

    def test_sin_loopback_da_error_claro(self):
        with mock.patch.object(captura, "_pa_dispositivos", return_value=([], [], [], None, None)):
            with self.assertRaisesRegex(RuntimeError, "loopback"):
                captura._pa_loopback("", False)


class AperturaYCanales(BaseAudioFalso):
    def test_webcam_solo_mono_abre_probando_canales(self):
        _PyAudioFalso.solo_canales = {1}
        e = captura._Entrada(DISPOSITIVOS[1])  # reporta 2 canales
        e.abrir()
        self.assertEqual(e.ch, 1)
        self.assertEqual(_PyAudioFalso.abiertos[-1].kw["channels"], 1)
        self.assertIn(e, captura._ENTRADAS)
        e.cerrar()
        self.assertNotIn(e, captura._ENTRADAS)

    def test_ninguna_configuracion_valida_levanta_error(self):
        _PyAudioFalso.solo_canales = set()
        with self.assertRaisesRegex(OSError, "ninguna configuración"):
            captura._Entrada(DISPOSITIVOS[1]).abrir()

    def test_stream_sin_dispositivos_abribles_falla(self):
        _PyAudioFalso.solo_canales = set()
        with self.assertRaisesRegex(OSError, "ningún dispositivo"):
            captura._StreamPA([DISPOSITIVOS[1]], True).__enter__()

    def test_una_sola_instancia_de_portaudio(self):
        self.assertIs(captura._pa(), captura._pa())

    def test_reiniciar_audio_cierra_flujos_y_sube_generacion(self):
        e = captura._Entrada(DISPOSITIVOS[1])
        e.abrir()
        antes = captura._GENERACION
        captura.reiniciar_audio()
        self.assertEqual(captura._GENERACION, antes + 1)
        self.assertIsNone(e.stream)
        self.assertIsNone(captura._PA)

    def test_record_avisa_si_los_dispositivos_cambiaron(self):
        s = captura._StreamPA([DISPOSITIVOS[1]], False).__enter__()
        s.proximo = time.monotonic()
        captura.reiniciar_audio()
        with self.assertRaises(captura.DispositivosCambiaron):
            s.record(100)


class Entrada(unittest.TestCase):
    def _entrada(self, ch=1, rate=SR):
        e = captura._Entrada({"index": 0, "name": "x", "defaultSampleRate": rate, "maxInputChannels": ch})
        e.continuar = 0
        return e

    def test_leer_sin_datos_devuelve_silencio_de_n_muestras(self):
        x = self._entrada().leer(8000)
        self.assertEqual(x.shape, (8000,))
        self.assertFalse(x.any())

    def test_recibir_mezcla_canales_y_remuestrea_a_16k(self):
        e = self._entrada(ch=2, rate=48000)
        est = np.full(48000 * 2, 16384, np.int16)  # 1 s estéreo a 48 kHz
        e._recibir(est.tobytes(), 48000, None, None)
        x = e.leer(SR)
        self.assertEqual(len(x), SR)
        self.assertAlmostEqual(float(x.mean()), 0.5, places=2)

    def test_leer_completa_con_silencio_lo_que_falta(self):
        e = self._entrada()
        e.fluyendo = True
        e._recibir((np.full(100, 3276, np.int16)).tobytes(), 100, None, None)
        x = e.leer(300)
        self.assertEqual(len(x), 300)
        self.assertTrue(x[:100].all())
        self.assertFalse(x[100:].any())


class _Dispositivo:
    """Fuente falsa: entrega bloques de un valor fijo, o falla las primeras `fallos` veces."""

    def __init__(self, valor=0.25, fallos=0, ritmo=0.0):
        self.valor, self.fallos, self.ritmo = valor, fallos, ritmo
        self.aperturas = 0

    def recorder(self, samplerate=SR, channels=1, blocksize=None):
        dispositivo = self
        dispositivo.aperturas += 1

        class Rec:
            def __enter__(s):
                if dispositivo.aperturas <= dispositivo.fallos:
                    raise OSError("desconectado")
                return s

            def __exit__(s, *a):
                pass

            def record(s, numframes):
                time.sleep(dispositivo.ritmo)
                return np.full((numframes, 1), dispositivo.valor, np.float32)

        return Rec()


def _esperar(cond, seg=3.0):
    fin = time.time() + seg
    while time.time() < fin:
        if cond():
            return True
        time.sleep(0.02)
    return False


class BufferCircularYRescate(unittest.TestCase):
    def _fuente(self, minutos=1):
        f = captura.FuenteAudio("prueba", lambda: None, minutos)
        f.t0, f.total = time.time(), 0
        return f

    def test_el_buffer_descarta_lo_mas_viejo(self):
        f = self._fuente(minutos=1)  # 60 s
        t = f.t0
        for _ in range(5):  # 5 bloques de 20 s = 100 s
            f._agregar(t, np.ones(20 * SR, np.int16))
            t += 20
        self.assertLessEqual(f.segundos_disponibles(), 60 + 1e-6)
        self.assertGreaterEqual(f.segundos_disponibles(), 40)

    def test_rescate_vuelca_el_buffer_y_sigue_grabando(self):
        f = self._fuente()
        ahora = time.time()
        f._agregar(ahora - 10, np.full(5 * SR, 1000, np.int16))      # t-10 .. t-5
        f._agregar(ahora - 5, np.full(5 * SR, 2000, np.int16))       # t-5 .. t
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "m.wav")
            f.iniciar_sesion(ruta, ahora - 7)                       # rescatar los últimos 7 s
            f._agregar(ahora, np.full(SR, 3000, np.int16))          # sigue entrando audio
            f.terminar_sesion()
            with wave.open(ruta, "rb") as w:
                datos = np.frombuffer(w.readframes(w.getnframes()), np.int16)
            self.assertEqual(w.getframerate(), SR)
        self.assertAlmostEqual(len(datos) / SR, 8.0, places=2)      # 2 + 5 + 1
        self.assertEqual(datos[0], 1000)
        self.assertEqual(datos[-1], 3000)

    def test_rescate_rellena_el_inicio_si_la_fuente_arranco_tarde(self):
        f = self._fuente()
        ahora = time.time()
        f._agregar(ahora - 2, np.full(2 * SR, 500, np.int16))
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "s.wav")
            f.iniciar_sesion(ruta, ahora - 5)
            f.terminar_sesion()
            with wave.open(ruta, "rb") as w:
                datos = np.frombuffer(w.readframes(w.getnframes()), np.int16)
        self.assertAlmostEqual(len(datos) / SR, 5.0, places=1)
        self.assertEqual(int(datos[0]), 0)
        self.assertEqual(int(datos[-1]), 500)

    def test_hueco_largo_se_rellena_con_silencio_segun_el_reloj(self):
        f = self._fuente()
        f.t0 = time.time() - 10        # "llevamos 10 s" pero no ha entrado nada
        f._guardar(np.full(SR, 1, np.int16))
        self.assertAlmostEqual(f.segundos_disponibles(), 10.0, delta=0.5)

    def test_hueco_pequeno_no_se_rellena(self):
        f = self._fuente()
        f._guardar(np.full(SR, 1, np.int16))
        self.assertAlmostEqual(f.segundos_disponibles(), 1.0, places=2)


class HiloDeCaptura(unittest.TestCase):
    def setUp(self):
        capt = mock.patch.object(captura, "registrar", lambda m: None)
        capt.start()
        self.addCleanup(capt.stop)
        capt = mock.patch.object(captura, "BLOQUE_SEG", 0.05)
        capt.start()
        self.addCleanup(capt.stop)

    def test_graba_en_el_buffer(self):
        disp = _Dispositivo(0.5, ritmo=0.02)
        f = captura.FuenteAudio("ok", lambda: disp, 1)
        f.start()
        try:
            self.assertTrue(_esperar(lambda: f.segundos_disponibles() > 0.3))
            self.assertTrue(f.abrio)
            self.assertIsNone(f.error)
        finally:
            f.parar()

    def test_reabre_tras_un_error_de_dispositivo(self):
        disp = _Dispositivo(0.5, fallos=1, ritmo=0.02)
        f = captura.FuenteAudio("falla", lambda: disp, 1)
        with mock.patch.object(threading.Event, "wait", lambda self, t=None: time.sleep(0.05) or self.is_set()):
            f.start()
            try:
                self.assertTrue(_esperar(lambda: f.abrio and f.segundos_disponibles() > 0.2))
            finally:
                f.parar()
        self.assertGreaterEqual(disp.aperturas, 2)

    def test_error_se_reporta_una_sola_vez(self):
        disp = _Dispositivo(fallos=99)
        f = captura.FuenteAudio("repite", lambda: disp, 1)
        with mock.patch.object(f, "_reportar") as rep, \
                mock.patch.object(threading.Event, "wait", lambda self, t=None: time.sleep(0.02) or self.is_set()):
            f.start()
            try:
                self.assertTrue(_esperar(lambda: disp.aperturas >= 4))
            finally:
                f.parar()
        self.assertEqual(rep.call_count, 1)


if __name__ == "__main__":
    unittest.main()
