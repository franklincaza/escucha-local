"""Lógica interna del agente: Escucha (búfer y sesiones), cola, comandos de consola y main()."""
from __future__ import annotations

import io
import json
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

import agente  # noqa: E402
import captura  # noqa: E402
from nucleo import procesar  # noqa: E402
from nucleo.config import guardar_sesion, leer_sesion  # noqa: E402


def cfg_base(base: str, **agente_cfg) -> dict:
    return {"general": {"carpeta_salida": base, "minutos_buffer": 1, "modo_por_defecto": "reunion"},
            "agente": {"procesamiento": "local", "abrir_notas": True, **agente_cfg},
            "audio": {"grabar_microfono": True, "grabar_sistema": True, "microfono": "", "parlantes": "todos"},
            "video": {"habilitado": True}, "ia": {}, "transcripcion": {}, "hablantes": {}}


class FuenteFalsa:
    def __init__(self, nombre, abrio=True, error=None, segundos=10.0):
        self.nombre, self.abrio, self.error, self.seg = nombre, abrio, error, segundos
        self.listo = types.SimpleNamespace(wait=lambda t=None: True)
        self.eventos: list = []

    def start(self):
        self.eventos.append("start")

    def segundos_disponibles(self):
        return self.seg

    def iniciar_sesion(self, ruta, t_desde):
        self.eventos.append(("iniciar", os.path.basename(ruta)))

    def terminar_sesion(self):
        self.eventos.append("terminar")

    def parar(self):
        self.eventos.append("parar")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self._esperar_hilos)  # se ejecuta antes de borrar la carpeta
        self.base = os.path.join(self.tmp.name, "grabaciones")
        os.makedirs(self.base)
        self.salida = io.StringIO()
        for p in (mock.patch.object(sys, "stdout", self.salida),
                  mock.patch.object(captura, "registrar", lambda m: self.salida.write(m + "\n"))):
            p.start()
            self.addCleanup(p.stop)


    @staticmethod
    def _esperar_hilos():
        for h in threading.enumerate():
            if h is not threading.current_thread() and not h.daemon:
                h.join(10)


class Entorno(Base):
    def test_asegurar_ffmpeg(self):
        with mock.patch.object(agente.shutil, "which", return_value="C:/f/ffmpeg.exe"):
            self.assertEqual("C:/f/ffmpeg.exe", agente.asegurar_ffmpeg())
        falso = os.path.join(self.tmp.name, "ffmpeg.exe")
        open(falso, "w").close()
        with mock.patch.object(agente.shutil, "which", return_value=None), \
                mock.patch.object(agente.glob, "glob", return_value=[falso]), \
                mock.patch.dict(os.environ, {"PATH": "", "LOCALAPPDATA": self.tmp.name}):
            self.assertEqual(falso, agente.asegurar_ffmpeg())
            self.assertTrue(os.environ["PATH"].startswith(self.tmp.name))
        with mock.patch.object(agente.shutil, "which", return_value=None), \
                mock.patch.object(agente.glob, "glob", return_value=[]), \
                mock.patch.object(agente.os.path, "isfile", return_value=False), \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name}):
            self.assertIsNone(agente.asegurar_ffmpeg())

    def test_cargar_config_mezcla_overrides_y_prepara_carpetas(self):
        with open(os.path.join(self.tmp.name, "config.local.json"), "w", encoding="utf-8") as f:
            json.dump({"general": {"idioma": "en"}, "inexistente": {"x": 1}}, f)
        with mock.patch.object(agente, "RAIZ", self.tmp.name), \
                mock.patch.object(agente, "asegurar_ffmpeg"), \
                mock.patch.dict(os.environ), mock.patch("tempfile.tempdir", None), \
                mock.patch.object(captura, "RUTA_LOG", None), \
                mock.patch("faulthandler.enable"), \
                mock.patch.object(agente, "_cargar", return_value={"general": {"carpeta_salida": self.base,
                                                                                "idioma": "es"}}):
            cfg = agente.cargar_config()
            self.assertEqual("en", cfg["general"]["idioma"])
            self.assertTrue(os.path.isdir(os.path.join(self.tmp.name, "tmp")))
            self.assertTrue(captura.RUTA_LOG.endswith("escucha.log"))
            agente._ARCH_FALLOS.close()
        with open(os.path.join(self.tmp.name, "config.local.json"), "w") as f:
            f.write("{roto")
        with mock.patch.object(agente, "RAIZ", self.tmp.name), mock.patch.object(agente, "asegurar_ffmpeg"), \
                mock.patch.dict(os.environ), mock.patch("tempfile.tempdir", None), \
                mock.patch("faulthandler.enable", side_effect=RuntimeError), \
                mock.patch.object(captura, "RUTA_LOG", None), \
                mock.patch.object(agente, "_cargar", return_value={"general": {"carpeta_salida": self.base}}):
            self.assertIn("general", agente.cargar_config())
        if agente._ARCH_FALLOS and not agente._ARCH_FALLOS.closed:
            agente._ARCH_FALLOS.close()

    def test_nueva_carpeta_no_pisa_otra(self):
        cfg = cfg_base(self.base)
        a = agente.nueva_carpeta(cfg, "clase", 1_700_000_000, "importado")
        b = agente.nueva_carpeta(cfg, "clase", 1_700_000_000, "importado")
        self.assertNotEqual(a, b)
        self.assertTrue(b.endswith("_2"))
        self.assertTrue(a.endswith("_clase_importado"))

    def test_backend_disponible(self):
        cfg = cfg_base(self.base)
        resp = mock.MagicMock()
        resp.__enter__.return_value.status = 200
        with mock.patch.object(agente.urllib.request, "urlopen", return_value=resp):
            self.assertTrue(agente.backend_disponible(cfg))
        with mock.patch.object(agente.urllib.request, "urlopen", side_effect=OSError):
            self.assertFalse(agente.backend_disponible(cfg))

    def test_abrir(self):
        with mock.patch.object(agente.os, "startfile", create=True) as sf:
            agente.abrir("x.md")
        sf.assert_called_once_with("x.md")
        with mock.patch.object(agente.sys, "platform", "darwin"), \
                mock.patch.object(agente.subprocess, "Popen") as po:
            agente.abrir("x.md")
        po.assert_called_once()
        with mock.patch.object(agente.os, "startfile", side_effect=OSError, create=True):
            agente.abrir("x.md")  # no lanza

    def test_ultima_sesion(self):
        cfg = cfg_base(self.base)
        self.assertIsNone(agente.ultima_sesion(cfg))
        for sid in ("2026-01-01_a", "2026-01-02_b"):
            os.makedirs(os.path.join(self.base, sid))
            guardar_sesion(os.path.join(self.base, sid), {"estado": "listo"})
        os.makedirs(os.path.join(self.base, "sin_sesion"))
        self.assertTrue(agente.ultima_sesion(cfg).endswith("2026-01-02_b"))

    def test_crear_fuentes(self):
        cfg = cfg_base(self.base)
        with mock.patch.object(captura, "FuenteAudio", lambda n, f, m: (n, f, m)), \
                mock.patch.object(captura, "obtener_microfono", return_value="mic") as mic, \
                mock.patch.object(captura, "obtener_loopback", return_value="loop") as loop:
            f = agente.crear_fuentes(cfg, 5)
            self.assertEqual({"microfono", "sistema"}, set(f))
            self.assertEqual("mic", f["microfono"][1]())
            self.assertEqual("loop", f["sistema"][1]())
        mic.assert_called_once_with("")
        loop.assert_called_once_with("todos", con_predeterminado=True)
        cfg["audio"].update(grabar_microfono=False, grabar_sistema=False)
        self.assertEqual({}, agente.crear_fuentes(cfg, 5))


class Cola(Base):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(agente, "_en_cola", set()),
                  mock.patch.object(agente, "_cola_proc", agente.queue.Queue())):
            p.start()
            self.addCleanup(p.stop)

    def test_encolar_no_duplica(self):
        agente._encolar("a")
        agente._encolar("a")
        self.assertEqual(1, agente._cola_proc.qsize())

    def test_trabajador_y_vigilante(self):
        hilos = []

        class Hilo:
            def __init__(self, target, daemon=None):
                hilos.append(target)

            def start(self):
                pass

        cfg = cfg_base(self.base)
        with mock.patch.object(agente.threading, "Thread", Hilo):
            agente._arrancar_trabajador(cfg)
        trabajador, vigilante = hilos

        llamadas = []
        with mock.patch.object(procesar, "procesar_sesion",
                               side_effect=lambda r, c, quien: llamadas.append(os.path.basename(r))):
            agente._encolar("ok")
            threading.Thread(target=trabajador, daemon=True).start()
            for _ in range(100):
                if llamadas and "ok" not in agente._en_cola:
                    break
                time.sleep(0.02)
        self.assertEqual(["ok"], llamadas)

        with mock.patch.object(procesar, "procesar_sesion", side_effect=RuntimeError("boom")):
            agente._encolar("falla")
            for _ in range(100):
                if "boom" in self.salida.getvalue():
                    break
                time.sleep(0.02)
        self.assertIn("procesando falla: boom", self.salida.getvalue())

        for sid, estado in (("p1", "pendiente"), ("l1", "listo")):
            os.makedirs(os.path.join(self.base, sid))
            guardar_sesion(os.path.join(self.base, sid), {"estado": estado})
        os.makedirs(os.path.join(self.base, "roto"))
        with open(os.path.join(self.base, "roto", "sesion.json"), "w") as f:
            f.write("{no")
        vistos = []
        with mock.patch.object(agente, "_encolar", vistos.append), \
                mock.patch.object(agente.time, "sleep", side_effect=StopIteration):
            with self.assertRaises(StopIteration):
                vigilante()
        self.assertEqual(["p1"], vistos)

        cfg["general"]["carpeta_salida"] = os.path.join(self.tmp.name, "no-existe")
        with mock.patch.object(agente.threading, "Thread", Hilo):
            agente._arrancar_trabajador(cfg)
        with mock.patch.object(agente.time, "sleep", side_effect=StopIteration):
            with self.assertRaises(StopIteration):
                hilos[-1]()  # carpeta inexistente: FileNotFoundError controlado

    def test_resumen(self):
        sid = "2026-01-01_x"
        carpeta = os.path.join(self.base, sid)
        os.makedirs(carpeta)
        guardar_sesion(carpeta, {"estado": "pendiente", "titulo": "Mi_titulo"})
        with open(os.path.join(carpeta, "transcripcion.json"), "w") as f:
            f.write("no es json")
        agente._en_cola.add(sid)
        r = agente._resumen(self.base, sid)
        self.assertEqual(("en cola", "Mi titulo", []), (r["estado"], r["titulo"], r["hablantes"]))
        sin_estado = os.path.join(self.base, "y")
        os.makedirs(sin_estado)
        guardar_sesion(sin_estado, {})
        with open(os.path.join(sin_estado, "notas.md"), "w") as f:
            f.write("x")
        self.assertEqual("listo", agente._resumen(self.base, "y")["estado"])


class EscuchaTest(Base):
    def setUp(self):
        super().setUp()
        self.cfg = cfg_base(self.base)
        self.mic, self.sis = FuenteFalsa("microfono"), FuenteFalsa("sistema", error=OSError("x"))
        self.pantalla = mock.MagicMock()
        self.pantalla.continuo = False
        self.pantalla.terminar_sesion.return_value = ("v.mp4", 0.5)
        parches = [mock.patch.object(agente, "crear_fuentes",
                                     lambda cfg, m: {"microfono": self.mic, "sistema": self.sis}),
                   mock.patch.object(captura, "VigilanteDispositivos"),
                   mock.patch.object(captura, "GrabadorPantalla", return_value=self.pantalla),
                   mock.patch.object(agente.shutil, "which", return_value="ffmpeg"),
                   mock.patch.object(captura, "unir_video_y_audio"),
                   mock.patch.object(agente, "abrir"),
                   mock.patch.object(procesar, "procesar_sesion")]  # nunca cargar Whisper de verdad
        self.mocks = [p.start() for p in parches]
        for p in parches:
            self.addCleanup(p.stop)
        self.e = agente.Escucha(self.cfg, "reunion")

    def test_bloqueada_no_graba(self):
        self.assertTrue(self.e.estado()["bloqueado"])
        self.assertFalse(self.e.iniciar()["ok"])
        self.e.desactivar()  # no hace nada

    def test_activar_y_desactivar(self):
        self.e.activar()
        self.e.activar()  # la segunda vez no repite
        self.assertEqual(["start"], self.mic.eventos)
        self.assertIn("ERROR", self.salida.getvalue())
        self.pantalla.arrancar_buffer.assert_called_once()
        self.assertEqual("sesiones", self.e.estado()["pantalla"])
        self.pantalla.continuo = True
        self.assertEqual("continuo", self.e.estado()["pantalla"])
        self.assertEqual(10.0, self.e.disponible())
        self.e.iniciar(0)
        self.e.parar()  # detiene la sesión y la captura
        self.assertIn("parar", self.mic.eventos)
        self.pantalla.parar.assert_called_once()
        self.assertEqual({}, self.e.fuentes)
        self.assertEqual(0.0, self.e.disponible())

    def test_sesion_completa_procesando_aqui(self):
        self.e.activar()
        r = self.e.iniciar(120)
        self.assertTrue(r["ok"])
        self.assertEqual(10.0, r["segundos_atras"])
        self.assertFalse(self.e.iniciar()["ok"])  # ya graba
        self.assertTrue(self.e.estado()["grabando"])
        with mock.patch.object(procesar, "procesar_sesion") as proc:
            r = self.e.detener()
            for h in threading.enumerate():
                if h is not threading.current_thread() and not h.daemon:
                    h.join(5)
        self.assertTrue(r["ok"])
        carpeta = os.path.join(self.base, r["carpeta"])
        self.assertEqual("grabado", leer_sesion(carpeta)["estado"])
        proc.assert_called_once()
        self.pantalla.terminar_sesion.assert_called_once()
        agente.abrir.assert_called_once()
        self.assertFalse(self.e.detener()["ok"])
        self.assertEqual(r["carpeta"], self.e.estado()["ultima"]["carpeta"])

    def test_iniciar_sin_fuentes_que_abran(self):
        self.e.activar()
        self.mic.abrio = self.sis.abrio = False
        self.assertIn("Ninguna", self.e.iniciar()["mensaje"])

    def _post(self, **cfg):
        self.e.cfg["agente"].update(cfg)
        carpeta = os.path.join(self.base, "s")
        os.makedirs(carpeta)
        guardar_sesion(carpeta, {"estado": "grabado"})
        self.e._post_sesion(carpeta, {"pantalla": None, "pistas": {"microfono": "m.wav"}, "t_desde": 0}, 1)
        return carpeta

    def test_post_sesion_deja_pendiente_para_docker(self):
        with mock.patch.object(agente, "backend_disponible", return_value=True):
            self.assertEqual("pendiente", leer_sesion(self._post(procesamiento="auto"))["estado"])

    def test_post_sesion_docker_siempre(self):
        self.assertEqual("pendiente", leer_sesion(self._post(procesamiento="docker"))["estado"])

    def test_post_sesion_auto_sin_backend_procesa_aqui(self):
        with mock.patch.object(agente, "backend_disponible", return_value=False), \
                mock.patch.object(procesar, "procesar_sesion") as proc:
            self._post(procesamiento="auto", abrir_notas=False)
        proc.assert_called_once()
        agente.abrir.assert_not_called()

    def test_post_sesion_error_se_registra(self):
        with mock.patch.object(procesar, "procesar_sesion", side_effect=RuntimeError("fallo")):
            self._post()
        self.assertIn("Procesando", self.salida.getvalue())
        self.assertIn("fallo", self.salida.getvalue())


class Comandos(Base):
    def test_atajos_globales(self):
        teclado = types.ModuleType("keyboard")
        registrados = {}
        teclado.add_hotkey = lambda tecla, f: registrados.__setitem__(tecla, f)
        e = mock.MagicMock(minutos=30)
        with mock.patch.dict(sys.modules, {"keyboard": teclado}):
            agente._atajos_globales(e)
            for f in registrados.values():
                f()
        self.assertEqual({"ctrl+alt+r", "ctrl+alt+n", "ctrl+alt+s"}, set(registrados))
        e.iniciar.assert_any_call(1800)
        e.detener.assert_called_once()
        with mock.patch.dict(sys.modules, {"keyboard": None}):
            agente._atajos_globales(e)
        self.assertIn("no disponibles", self.salida.getvalue())

    def test_cerrar_todo(self):
        e, srv = mock.MagicMock(), mock.MagicMock()
        agente._cerrar_todo(e, srv)
        srv.boveda.cerrar.assert_called_once()
        e.parar.assert_called_once()
        srv.boveda.cerrar.side_effect = RuntimeError("sin base")
        agente._cerrar_todo(e, srv)
        self.assertIn("No se pudo guardar", self.salida.getvalue())
        agente._cerrar_todo(e, None)

    def test_cmd_probar(self):
        niveles = {"microfono": 5000, "sistema": 100}
        fuentes = {}
        for nombre, pico in niveles.items():
            f = FuenteFalsa(nombre)
            f.detener, f.lock = threading.Event(), threading.Lock()
            f.buffer = [(0, np.full(100, pico, np.int16))]
            fuentes[nombre] = f
        fuentes["roto"] = FuenteFalsa("sistema2", error=OSError("x"))
        fuentes["roto"].detener, fuentes["roto"].lock, fuentes["roto"].buffer = threading.Event(), threading.Lock(), []
        with mock.patch.object(captura, "listar_dispositivos"), \
                mock.patch.object(agente, "crear_fuentes", return_value=fuentes), \
                mock.patch.object(agente.time, "sleep"):
            agente.cmd_probar(cfg_base(self.base), 1)
        self.assertIn("SILENCIO", self.salida.getvalue())
        fuentes["microfono"].buffer = [(0, np.full(100, 300, np.int16))]
        fuentes["sistema"].buffer = []
        with mock.patch.object(captura, "listar_dispositivos"), \
                mock.patch.object(agente, "crear_fuentes", return_value=fuentes), \
                mock.patch.object(agente.time, "sleep"):
            agente.cmd_probar(cfg_base(self.base), 1)
        self.assertIn("revisa 'microfono'", self.salida.getvalue())
        fuentes["microfono"].buffer = [(0, np.full(100, 9000, np.int16))]
        fuentes["sistema"].buffer = [(0, np.full(100, 9000, np.int16))]
        with mock.patch.object(captura, "listar_dispositivos"), \
                mock.patch.object(agente, "crear_fuentes", return_value=fuentes), \
                mock.patch.object(agente.time, "sleep"):
            agente.cmd_probar(cfg_base(self.base), 1)
        self.assertIn("TODO OK", self.salida.getvalue())

    def test_cmd_importar_teams_y_audio(self):
        cfg = cfg_base(self.base)
        vtt = os.path.join(self.tmp.name, "r.vtt")
        with open(vtt, "wb") as f:
            f.write(b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v A>Hola</v>\n")
        with mock.patch.object(procesar, "procesar_sesion") as proc, mock.patch.object(agente, "abrir"):
            agente.cmd_importar(cfg, vtt, "reunion")
            proc.assert_called_once()

            audio = os.path.join(self.tmp.name, "a.mp3")
            open(audio, "wb").close()

            def ffmpeg(args, check):
                with wave.open(args[-1], "wb") as w:
                    w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
                    w.writeframes(b"\0\0" * 16000)

            with mock.patch.object(agente.subprocess, "run", ffmpeg):
                agente.cmd_importar(cfg, audio, "clase")
            self.assertEqual(2, proc.call_count)

    def _main(self, *args, **parches):
        with mock.patch.object(sys, "argv", ["agente", *args]), \
                mock.patch.object(agente.consola, "preparar_terminal"), \
                mock.patch.object(agente.consola, "activar_logs"), \
                mock.patch.object(agente, "cargar_config", return_value=cfg_base(self.base)):
            agente.main()

    def test_main_despacha_los_comandos(self):
        with mock.patch.object(agente, "cmd_escuchar") as esc:
            self._main("escuchar", "--modo", "clase", "--sin-consola")
        esc.assert_called_once()
        self.assertEqual(("clase", True), esc.call_args.args[1:])
        with mock.patch.object(agente, "cmd_importar") as imp:
            self._main("importar", "x.mp3")
        imp.assert_called_once()
        with mock.patch.object(agente, "cmd_probar") as pro:
            self._main("probar")
        pro.assert_called_once()
        with mock.patch.object(agente.instalador, "diagnostico") as dia:
            self._main("diagnostico")
        dia.assert_called_once()
        with mock.patch.object(captura, "listar_dispositivos") as lis:
            self._main("dispositivos")
        lis.assert_called_once()
        with mock.patch.object(procesar, "renombrar") as ren:
            self._main("renombrar", "carpeta", "Persona 1=Jefe", "--notas")
        self.assertEqual({"Persona 1": "Jefe"}, ren.call_args.args[1])

    def test_main_procesar(self):
        self._main("procesar")
        self.assertIn("No hay sesiones", self.salida.getvalue())
        sid = os.path.join(self.base, "2026-01-01_a")
        os.makedirs(sid)
        guardar_sesion(sid, {"estado": "grabado"})
        with mock.patch.object(procesar, "procesar_sesion") as proc, mock.patch.object(agente, "abrir"):
            self._main("procesar")
        proc.assert_called_once()

    def test_main_instalar(self):
        with mock.patch.object(agente.instalador, "instalar", return_value=True) as ins, \
                mock.patch.object(agente.instalador, "diagnostico"):
            self._main("instalar", "todo")
            with mock.patch.object(agente.comandos, "leer", return_value=" Sí "):
                self.assertTrue(ins.call_args.args[2]("¿instalar?"))
        with mock.patch.object(agente.instalador, "instalar", return_value=False):
            with self.assertRaises(SystemExit):
                self._main("instalar")


class CmdEscuchar(Base):
    def setUp(self):
        super().setUp()
        self.srv = mock.MagicMock()
        self.srv.salir.wait.return_value = True
        self.cfg = cfg_base(self.base)
        self.cfg["agente"].update(puerto=8799, origenes_permitidos=[])
        for p in (mock.patch.object(agente.consola, "portada"),
                  mock.patch.object(agente, "_arrancar_trabajador"),
                  mock.patch.object(agente, "_atajos_globales"),
                  mock.patch.object(agente, "_cerrar_todo"),
                  mock.patch.object(agente.webbrowser, "open")):
            p.start()
            self.addCleanup(p.stop)

    def test_con_consola(self):
        with mock.patch.object(agente, "servir_api", return_value=self.srv), \
                mock.patch.object(agente, "DIST", self.tmp.name), \
                mock.patch.object(agente.comandos, "bucle") as bucle:
            agente.cmd_escuchar(self.cfg, "reunion")
        bucle.assert_called_once()
        agente.webbrowser.open.assert_called_once()
        agente._cerrar_todo.assert_called_once()

    def test_sin_consola_y_sin_frontend(self):
        with mock.patch.object(agente, "servir_api", return_value=self.srv), \
                mock.patch.object(agente, "DIST", os.path.join(self.tmp.name, "no")):
            agente.cmd_escuchar(self.cfg, "reunion", sin_consola=True)
        self.assertIn("frontend/dist no encontrado", self.salida.getvalue())
        self.assertIn("Sin consola", self.salida.getvalue())

    def test_puerto_ocupado_y_ctrl_c(self):
        with mock.patch.object(agente, "servir_api", side_effect=OSError("ocupado")), \
                mock.patch.object(agente.time, "sleep", side_effect=KeyboardInterrupt):
            agente.cmd_escuchar(self.cfg, "reunion")
        self.assertIn("API local no disponible", self.salida.getvalue())


if __name__ == "__main__":
    unittest.main()
