"""Captura: respaldo con soundcard, vigilante de dispositivos, prueba de dispositivo, pantalla con ffmpeg."""
from __future__ import annotations

import io
import os
import subprocess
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
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "agente"), os.path.dirname(os.path.abspath(__file__))]

import captura  # noqa: E402
from test_captura import DISPOSITIVOS, BaseAudioFalso, _PyAudioFalso  # noqa: E402

SR = captura.SR


def dispositivo_sc(id_, nombre=None):
    return types.SimpleNamespace(id=id_, name=nombre or id_)


def soundcard_falso(microfonos=("m1",), parlantes=("p1",), lista_loopback=("p1 loop",)):
    sc = types.ModuleType("soundcard")
    sc.all_microphones = lambda include_loopback=False: (
        [dispositivo_sc(n) for n in microfonos] + ([dispositivo_sc(n) for n in lista_loopback] if include_loopback else []))
    sc.all_speakers = lambda: [dispositivo_sc(n) for n in parlantes]
    sc.default_microphone = lambda: dispositivo_sc(microfonos[0])
    sc.default_speaker = lambda: dispositivo_sc(parlantes[0])
    sc.get_microphone = lambda id, include_loopback: dispositivo_sc(f"loop:{id}")
    return sc


class Salida(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = io.StringIO()
        p = mock.patch.object(sys, "stdout", self.out)
        p.start()
        self.addCleanup(p.stop)

    def ruta(self, n):
        return os.path.join(self.tmp.name, n)


class Registro(Salida):
    def test_registrar_escribe_en_el_log(self):
        with mock.patch.object(captura, "RUTA_LOG", self.ruta("escucha.log")):
            captura.registrar("hola")
        with open(self.ruta("escucha.log"), encoding="utf-8") as f:
            self.assertIn("hola", f.read())
        with mock.patch.object(captura, "RUTA_LOG", self.ruta("no/existe/escucha.log")):
            captura.registrar("no falla")  # el log no se puede escribir

    def test_com_y_pyaudio(self):
        captura._init_com_en_hilo()
        with mock.patch.object(captura.sys, "platform", "linux"):
            captura._init_com_en_hilo()
            self.assertFalse(captura._usar_pyaudio())
        with mock.patch.dict(sys.modules, {"pyaudiowpatch": None}):
            self.assertFalse(captura._usar_pyaudio())
        with mock.patch.dict(sys.modules, {"pyaudiowpatch": types.ModuleType("pyaudiowpatch")}):
            self.assertTrue(captura._usar_pyaudio())
        import ctypes
        roto = types.SimpleNamespace(ole32=types.SimpleNamespace(
            CoInitializeEx=mock.Mock(side_effect=OSError)))
        with mock.patch.object(ctypes, "windll", roto, create=True):
            captura._init_com_en_hilo()


class EntradaYStream(BaseAudioFalso):
    def test_reiniciar_ignora_errores_al_terminar(self):
        pa = captura._pa()
        pa.terminate = mock.Mock(side_effect=RuntimeError)
        captura.reiniciar_audio()
        self.assertIsNone(captura._PA)

    def test_entrada_cerrar_sin_flujo_o_con_error(self):
        e = captura._Entrada(DISPOSITIVOS[1])
        e.cerrar()  # nunca se abrió
        e.stream = mock.Mock()
        e.stream.stop_stream.side_effect = OSError
        e.cerrar()
        self.assertIsNone(e.stream)

    def test_leer_espera_un_bloque_completo_tras_un_silencio(self):
        e = captura._Entrada({"index": 0, "name": "x", "defaultSampleRate": SR, "maxInputChannels": 1})
        e.continuar = 0
        e._recibir(np.full(50, 100, np.int16).tobytes(), 50, None, None)
        self.assertFalse(e.leer(100).any())  # aún no hay un bloque entero: silencio
        self.assertEqual(50, len(e.pendiente))
        e._recibir(np.full(60, 100, np.int16).tobytes(), 60, None, None)
        self.assertTrue(e.leer(100).any())

    def test_stream_completo(self):
        captura.MARGEN_SEG, antes = 0.0, captura.MARGEN_SEG
        self.addCleanup(setattr, captura, "MARGEN_SEG", antes)
        g = captura._GrabadorPA([DISPOSITIVOS[1], DISPOSITIVOS[4]])
        with g.recorder() as s:
            s.entradas[0].llegados.append(np.full(8000, 0.25, np.float32))
            s.proximo = time.monotonic() - 3  # el PC estuvo suspendido: reinicia el reloj
            datos = s.record(8000)
            self.assertEqual((8000, 1), datos.shape)
            self.assertGreater(datos.max(), 0)
        self.assertEqual(0, len(captura._ENTRADAS))

    def test_micrófono_que_deja_de_enviar_es_un_error(self):
        s = captura._StreamPA([DISPOSITIVOS[1]], True).__enter__()
        s.entradas[0].ultimo_dato = time.monotonic() - 10
        s.proximo = time.monotonic()
        with self.assertRaisesRegex(OSError, "dejó de enviar audio"):
            s.record(100)
        s.__exit__()

    def test_sin_microfono_predeterminado(self):
        with mock.patch.object(captura, "_pa_dispositivos", return_value=([], [DISPOSITIVOS[4]], [], None, None)):
            with self.assertRaisesRegex(RuntimeError, "micrófono predeterminado"):
                captura._pa_microfono("")

    def test_emparejar_salida_con_loopback(self):
        sin = {"name": "Parlante Raro"}
        self.assertIsNone(captura._loopback_de(sin, [DISPOSITIVOS[4]]))
        con_palabra = {"name": "Realtek Audio Device"}
        self.assertEqual("Speaker (Realtek) [Loopback]",
                         captura._loopback_de(con_palabra, [DISPOSITIVOS[5]])["name"])

    def test_salida_pedida_inexistente_y_sin_emparejar(self):
        g = captura._pa_loopback("no existe", False)
        self.assertEqual(["Auriculares (Lenovo Services E09) [Loopback]"], [d["name"] for d in g.infos])
        raro = {"name": "Otro", "index": 99, "hostApi": 0}
        with mock.patch.object(captura, "_pa_dispositivos",
                               return_value=([], [DISPOSITIVOS[4]], [raro], None, raro)):
            g = captura._pa_loopback("", False)
        self.assertEqual("Altavoz (NVIDIA) [Loopback]", g.infos[0]["name"])  # cae al primero


class RespaldoSoundcard(Salida):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(captura, "_usar_pyaudio", lambda: False),
                  mock.patch.dict(sys.modules, {"soundcard": soundcard_falso()})):
            p.start()
            self.addCleanup(p.stop)

    def test_buscar_microfono(self):
        self.assertEqual("m1", captura.obtener_microfono("m1").name)
        self.assertEqual("m1", captura.obtener_microfono("otro").name)  # cae al predeterminado
        self.assertIn("No encontré", self.out.getvalue())
        self.assertEqual("m1", captura.obtener_microfono("").name)

    def test_loopback(self):
        self.assertEqual("loop:p1", captura.obtener_loopback("p1").id)
        self.assertEqual("loop:p1", captura.obtener_loopback("todos").id)
        self.assertEqual("loop:p1", captura.obtener_loopback("no existe").id)
        self.assertIn("No encontré parlantes", self.out.getvalue())

    def test_listas(self):
        d = captura.obtener_lista_dispositivos()
        self.assertEqual((["m1"], ["p1"], ["p1 loop"]), (d["micros"], d["salidas"], d["loopbacks"]))
        captura.listar_dispositivos()
        self.assertIn("Micrófonos", self.out.getvalue())

    def test_firma_y_vigilante(self):
        sc = soundcard_falso()
        firmas = []
        with mock.patch.dict(sys.modules, {"soundcard": sc}):
            firmas.append(captura._firma_dispositivos())
            sc.default_speaker = mock.Mock(side_effect=RuntimeError)  # sin predeterminado
            self.assertIsNone(captura._firma_dispositivos()[2])

    def test_vigilante_reinicia_con_dos_lecturas_iguales(self):
        sc = soundcard_falso()
        estados = iter([("a",), ("b",), ("b",), RuntimeError("x"), ("b",)])
        reinicios = []

        def firma():
            e = next(estados)
            if isinstance(e, Exception):
                raise e
            return e

        v = captura.VigilanteDispositivos(cada_seg=0.001)
        esperas = iter([False] * 5 + [True])
        v.detener = types.SimpleNamespace(wait=lambda t: next(esperas), set=lambda: None)
        with mock.patch.object(captura, "_firma_dispositivos", firma), \
                mock.patch.object(captura, "reiniciar_audio", lambda: reinicios.append(1)), \
                mock.patch.object(captura, "registrar", lambda m: None):
            v.run()
        self.assertEqual(1, len(reinicios))

    def test_vigilante_sin_soundcard(self):
        v = captura.VigilanteDispositivos()
        with mock.patch.dict(sys.modules, {"soundcard": None}), \
                mock.patch.object(captura, "registrar", lambda m: self.out.write(m)):
            v.run()
        self.assertIn("No puedo vigilar", self.out.getvalue())


class ListasConPyAudio(BaseAudioFalso):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(captura, "_usar_pyaudio", lambda: True)
        p.start()
        self.addCleanup(p.stop)
        self.out = io.StringIO()
        p = mock.patch.object(sys, "stdout", self.out)
        p.start()
        self.addCleanup(p.stop)

    def test_lista_para_la_api(self):
        d = captura.obtener_lista_dispositivos()
        self.assertIn("Micrófono (GENERAL WEBCAM)", d["micros"])
        self.assertEqual(3, len(d["loopbacks"]) - 1)
        self.assertEqual("Auriculares (Lenovo Services E09)", d["default_salida"])

    def test_lista_con_error(self):
        with mock.patch.object(captura, "_pa_dispositivos", side_effect=RuntimeError("sin audio")):
            self.assertEqual("sin audio", captura.obtener_lista_dispositivos()["error"])

    def test_listar_en_consola(self):
        captura.listar_dispositivos()
        self.assertIn("Predeterminados", self.out.getvalue())
        with mock.patch.object(captura, "_pa_dispositivos", return_value=([], [], [], None, None)):
            captura.listar_dispositivos()

    def test_obtener_con_pyaudio(self):
        self.assertTrue(captura.obtener_microfono("webcam").siempre_entrega)
        self.assertEqual(3, len(captura.obtener_loopback("todos").infos))


class FuenteFalsaPrueba:
    """Sustituye a FuenteAudio dentro de probar_dispositivo."""
    modo = "ok"
    datos = np.full(8000, 3000, np.int16)

    def __init__(self, nombre, fabrica, minutos):
        self.error = OSError("no abre") if self.modo == "error" else None
        self.listo = types.SimpleNamespace(wait=lambda t: self.modo != "tarda")
        self.lock = threading.Lock()
        self.buffer = [(0, self.datos)] if self.modo != "vacio" else []
        self.fabrica = fabrica

    def start(self):
        pass

    def parar(self):
        pass


class ProbarDispositivo(unittest.TestCase):
    def correr(self, modo, datos=None, tipo="microfono"):
        FuenteFalsaPrueba.modo = modo
        if datos is not None:
            FuenteFalsaPrueba.datos = datos
        with mock.patch.object(captura, "FuenteAudio", FuenteFalsaPrueba), \
                mock.patch.object(captura.time, "sleep"):
            return captura.probar_dispositivo(tipo, "x", 1)

    def test_tipos_y_errores(self):
        self.assertFalse(self.correr("ok", tipo="otro")["ok"])
        self.assertIn("tardó", self.correr("tarda")["mensaje"])
        self.assertIn("no abre", self.correr("error")["mensaje"])
        self.assertIn("No se capturó", self.correr("vacio")["mensaje"])

    def test_niveles(self):
        casos = [(0, "Silencio total"), (100, "muy baja"), (1000, "nivel bajo"), (8000, "Señal buena")]
        for pico, texto in casos:
            r = self.correr("ok", np.full(8000, pico, np.int16), tipo="salida")
            self.assertIn(texto, r["mensaje"], pico)
        self.assertLessEqual(r["nivel"], 1.0)

    def test_las_fabricas_usan_el_nombre(self):
        usadas = []

        class Captura(FuenteFalsaPrueba):
            def __init__(self, nombre, fabrica, minutos):
                super().__init__(nombre, fabrica, minutos)
                usadas.append(fabrica)

        FuenteFalsaPrueba.modo = "ok"
        with mock.patch.object(captura, "FuenteAudio", Captura), mock.patch.object(captura.time, "sleep"), \
                mock.patch.object(captura, "obtener_microfono", return_value="m") as mic, \
                mock.patch.object(captura, "obtener_loopback", return_value="l") as loop:
            captura.probar_dispositivo("microfono", "a", 1)
            captura.probar_dispositivo("salida", "b", 1)
            self.assertEqual(["m", "l"], [f() for f in usadas])
        mic.assert_called_with("a")
        loop.assert_called_with("b")


class FuenteAudioExtra(unittest.TestCase):
    def test_reporta_un_loopback_ausente_como_aviso(self):
        f = captura.FuenteAudio("sistema", lambda: None, 1)
        vistos = []
        with mock.patch.object(captura, "registrar", vistos.append):
            f._reportar(RuntimeError("no hay loopback"))
            f._reportar(ValueError("otro"))
        self.assertIn("no está disponible", vistos[0])
        self.assertIn("[error]", vistos[1])

    def test_dispositivos_cambiaron_reintenta_y_error_mantiene_la_linea_de_tiempo(self):
        intentos = []

        def fabrica():
            intentos.append(1)
            if len(intentos) == 1:
                raise captura.DispositivosCambiaron()
            raise RuntimeError("sin dispositivo")

        f = captura.FuenteAudio("x", fabrica, 1)
        f.abrio = True
        f.t0 = time.time() - 3
        f.total = 0
        esperas = []

        def esperar(t=None):
            esperas.append(t)
            if len(esperas) >= 2:
                f.detener.set()
            return f.detener.is_set()

        f.detener = types.SimpleNamespace(is_set=f.detener.is_set, wait=esperar, set=f.detener.set)
        with mock.patch.object(captura, "registrar", lambda m: None):
            f.run()
        self.assertEqual([0.3, 3], esperas[:2])
        self.assertEqual(2, len(intentos))

    def test_sesion_ignora_lo_anterior_al_inicio(self):
        f = captura.FuenteAudio("x", lambda: None, 1)
        ahora = time.time()
        f._agregar(ahora - 100, np.ones(SR, np.int16))  # termina mucho antes
        f._agregar(ahora - 1, np.full(SR, 7, np.int16))
        with tempfile.TemporaryDirectory() as d:
            f.iniciar_sesion(os.path.join(d, "a.wav"), ahora - 2)
            f.terminar_sesion()
            with wave.open(os.path.join(d, "a.wav"), "rb") as w:
                self.assertAlmostEqual(1.0, w.getnframes() / SR, places=1)


class Pantalla(Salida):
    def setUp(self):
        super().setUp()
        self.cfg = {"fps": 5, "pantalla": "desktop", "calidad_crf": 30}
        p = mock.patch.object(captura.shutil, "which", return_value="ffmpeg")
        p.start()
        self.addCleanup(p.stop)

    def proc(self, vivo=True, falla_q=False):
        p = mock.MagicMock()
        p.poll.return_value = None if vivo else 0
        if falla_q:
            p.stdin.write.side_effect = OSError
        return p

    def test_ffmpeg_ausente_y_argumentos_por_sistema(self):
        with mock.patch.object(captura.shutil, "which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "ffmpeg"):
                captura._ffmpeg()
        for plataforma, texto in (("win32", "gdigrab"), ("darwin", "avfoundation"), ("linux", "x11grab")):
            with mock.patch.object(captura.sys, "platform", plataforma):
                self.assertIn(texto, captura._args_entrada_pantalla(self.cfg))
        self.assertIn("libx264", captura._args_codec(self.cfg))

    def test_cerrar_proceso(self):
        vivo = self.proc()
        captura.GrabadorPantalla._cerrar(vivo)
        vivo.stdin.write.assert_called_once_with(b"q")
        roto = self.proc(falla_q=True)
        captura.GrabadorPantalla._cerrar(roto)
        roto.kill.assert_called_once()
        captura.GrabadorPantalla._cerrar(self.proc(vivo=False))
        captura.GrabadorPantalla._cerrar(None)

    def test_modo_por_sesion(self):
        g = captura.GrabadorPantalla(self.cfg, 30, self.ruta("buf"))
        g.arrancar_buffer()  # no hace nada sin buffer continuo
        carpeta = self.ruta("s")
        os.makedirs(carpeta)
        with mock.patch.object(captura.subprocess, "Popen", return_value=self.proc()) as popen:
            g.iniciar_sesion(carpeta)
        self.assertIn("_pantalla.mp4", popen.call_args.args[0][-1])
        self.assertEqual((None, 0.0), g.terminar_sesion(carpeta, 0, 1))
        open(os.path.join(carpeta, "_pantalla.mp4"), "w").close()
        ruta, desfase = g.terminar_sesion(carpeta, g.t_sesion_video - 2, 1)
        self.assertTrue(ruta.endswith("_pantalla.mp4"))
        self.assertAlmostEqual(2.0, desfase, places=1)
        g.parar()

    def test_modo_continuo(self):
        cfg = {**self.cfg, "buffer_continuo": True}
        g = captura.GrabadorPantalla(cfg, 1, self.ruta("buf"))
        carpeta = self.ruta("s")
        os.makedirs(carpeta)
        with mock.patch.object(captura.subprocess, "Popen", return_value=self.proc()):
            g.arrancar_buffer()
            g.iniciar_sesion(carpeta)  # en continuo no lanza nada más
        g.parar()
        self.assertEqual((None, 0.0), self._terminar(g, carpeta, 100, 200))  # sin segmentos

        t = 1_700_000_000
        nombres = []
        for i in range(3):
            n = os.path.join(g.tmp, time.strftime("seg_%Y%m%d-%H%M%S.mp4", time.localtime(t + 30 * i)))
            open(n, "w").close()
            nombres.append(n)

        def ffmpeg(cmd, check):
            open(cmd[-1], "w").close()

        with mock.patch.object(captura.subprocess, "run", ffmpeg):
            ruta, desfase = self._terminar(g, carpeta, t + 10, t + 70)
        self.assertTrue(ruta.endswith("_pantalla.mp4"))
        self.assertEqual(0.0, desfase)
        self.assertFalse(os.path.exists(os.path.join(carpeta, "_segmentos.txt")))
        with mock.patch.object(captura.subprocess, "run", lambda cmd, check: None):
            os.remove(ruta)
            self.assertIsNone(self._terminar(g, carpeta, t + 10, t + 70)[0])

    def _terminar(self, g, carpeta, a, b):
        with mock.patch.object(captura.time, "sleep"):
            return g.terminar_sesion(carpeta, a, b)

    def test_limpiador_borra_segmentos_viejos(self):
        g = captura.GrabadorPantalla({**self.cfg, "buffer_continuo": True}, 1, self.ruta("buf"))
        viejo = os.path.join(g.tmp, "seg_20200101-000000.mp4")
        nuevo = os.path.join(g.tmp, time.strftime("seg_%Y%m%d-%H%M%S.mp4"))
        for n in (viejo, nuevo):
            open(n, "w").close()
        esperas = iter([False, True])
        g._stop = types.SimpleNamespace(wait=lambda t: next(esperas))
        with mock.patch.object(captura.os, "remove", wraps=os.remove) as rm:
            g._limpiar()
        self.assertFalse(os.path.exists(viejo))
        self.assertTrue(os.path.exists(nuevo))
        esperas = iter([False, True])
        g._stop = types.SimpleNamespace(wait=lambda t: next(esperas))
        with mock.patch.object(captura.os, "remove", side_effect=OSError):
            g._limpiar()

    def test_unir_video_y_audio(self):
        carpeta = self.ruta("u")
        os.makedirs(carpeta)
        a, b, v = (os.path.join(carpeta, n) for n in ("a.wav", "b.wav", "v.mp4"))
        for n in (a, b, v):
            open(n, "w").close()
        self.assertIsNone(captura.unir_video_y_audio(carpeta, None, 0, []))
        self.assertIsNone(captura.unir_video_y_audio(carpeta, None, 0, [self.ruta("no-hay.wav")]))

        def ffmpeg(cmd, check):
            open(cmd[-1], "w").close()
            return subprocess.CompletedProcess(cmd, 0)

        with mock.patch.object(captura.subprocess, "run", ffmpeg):
            self.assertTrue(captura.unir_video_y_audio(carpeta, v, 1.5, [a, b]).endswith("grabacion.mp4"))
            self.assertFalse(os.path.exists(v))  # el video suelto se descarta
            self.assertTrue(captura.unir_video_y_audio(carpeta, None, 0, [a]).endswith("grabacion.m4a"))
        with mock.patch.object(captura.subprocess, "run",
                               lambda cmd, check: subprocess.CompletedProcess(cmd, 1)):
            self.assertIsNone(captura.unir_video_y_audio(carpeta, None, 0, [a, b]))

    def ruta(self, n):
        return os.path.join(self.tmp.name, n)


if __name__ == "__main__":
    unittest.main()
