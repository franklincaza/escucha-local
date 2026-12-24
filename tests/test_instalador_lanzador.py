"""Instalador (piezas y diagnóstico) y lanzador del escritorio, sin instalar nada ni abrir ventanas."""
from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "agente")]

import instalador  # noqa: E402
import lanzador  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = io.StringIO()
        p = mock.patch.object(sys, "stdout", self.out)
        p.start()
        self.addCleanup(p.stop)
        self.cfg = {"transcripcion": {"carpeta_modelos": os.path.join(self.tmp.name, "modelos"),
                                      "modelo_local": "small"},
                    "hablantes": {"modelo": "org/modelo", "hf_token_env": "HF_TOKEN_PRUEBA_Z", "separar": True}}


class Piezas(Base):
    def test_refrescar_path_agrega_carpetas_existentes(self):
        links = os.path.join(self.tmp.name, "Microsoft", "WinGet", "Links")
        os.makedirs(links)
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name, "PATH": "x"}):
            instalador.refrescar_path()
            self.assertIn(links, os.environ["PATH"].split(os.pathsep))

    def test_modulos(self):
        self.assertTrue(instalador._modulos("os", "json"))
        self.assertFalse(instalador._modulos("no_existe_xyz"))
        self.assertFalse(instalador._modulos("no_existe_xyz.sub"))  # falta el paquete padre

    def test_pasos_de_cada_pieza(self):
        self.assertIn("requirements.txt", instalador._pip("requirements.txt")[0][0][-1])
        with mock.patch.object(instalador.shutil, "which", return_value=None):
            self.assertEqual(["npm", "install", "--no-fund", "--no-audit"], instalador._npm()[0][0])
        self.assertEqual("small", instalador._bajar_whisper(self.cfg)[0][0][3])
        self.assertIn("snapshot_download", instalador._bajar_modelo_hablantes(self.cfg)[0][0][2])
        self.assertEqual("HF_TOKEN_PRUEBA_Z", instalador._bajar_modelo_hablantes(self.cfg)[0][0][4])
        self.assertEqual("Gyan.FFmpeg", instalador._winget("Gyan.FFmpeg")(self.cfg)[0][0][-1])

    def test_hay_whisper(self):
        self.assertFalse(instalador._hay_whisper(self.cfg))
        modelo = os.path.join(instalador._carpeta_whisper(self.cfg), "models--Systran--faster-whisper-small",
                              "snapshots", "abc")
        os.makedirs(modelo)
        open(os.path.join(modelo, "model.bin"), "w").close()
        self.assertTrue(instalador._hay_whisper(self.cfg))

    def test_hay_modelo_ia(self):
        with mock.patch.object(instalador.shutil, "which", return_value=None):
            self.assertFalse(instalador._hay_modelo_ia(self.cfg))
        ok = subprocess.CompletedProcess([], 0, "NAME\nllama3\n", "")
        with mock.patch.object(instalador.shutil, "which", return_value="ollama"):
            with mock.patch.object(instalador.subprocess, "run", return_value=ok):
                self.assertTrue(instalador._hay_modelo_ia(self.cfg))
            with mock.patch.object(instalador.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "NAME\n", "")):
                self.assertFalse(instalador._hay_modelo_ia(self.cfg))
            with mock.patch.object(instalador.subprocess, "run", side_effect=OSError):
                self.assertFalse(instalador._hay_modelo_ia(self.cfg))

    def test_cada_pieza_responde_instalada_y_pasos(self):
        with mock.patch.object(instalador, "_hay_modelo_hablantes", return_value=False), \
                mock.patch.object(instalador.mcp_registro, "registrado", return_value=False), \
                mock.patch.object(instalador.shutil, "which", return_value=None):
            for p in instalador.PIEZAS:
                self.assertIsInstance(p.instalada(self.cfg), bool, p.nombre)
                self.assertTrue(p.pasos(self.cfg), p.nombre)
        self.assertEqual(len(instalador.PIEZAS), len(instalador.NOMBRES))
        with mock.patch.object(instalador.procesar, "_modelo_en_cache", return_value=True):
            self.assertTrue(instalador._hay_modelo_hablantes(self.cfg))


class Diagnostico(Base):
    def test_lista_lo_que_falta(self):
        with mock.patch.object(instalador, "refrescar_path"), mock.patch.object(instalador.shutil, "which", return_value=None), \
                mock.patch.object(instalador, "_hay_modelo_hablantes", return_value=False), \
                mock.patch.dict(os.environ, {"HF_TOKEN_PRUEBA_Z": ""}):
            faltan = instalador.diagnostico(self.cfg)
        self.assertIn("ffmpeg", faltan)
        self.assertNotIn("docker", faltan)
        self.assertIn("falta HF_TOKEN", self.out.getvalue())
        self.assertIn("Libre en C:", self.out.getvalue())


class Correr(Base):
    def test_ejecuta_y_muestra_la_salida(self):
        ok = instalador.correr([sys.executable, "-c", "print('hola mundo'); print('.')"], self.tmp.name)
        self.assertTrue(ok)
        self.assertIn("hola mundo", self.out.getvalue())
        self.assertFalse(instalador.correr([sys.executable, "-c", "raise SystemExit(3)"], self.tmp.name))
        self.assertFalse(instalador.correr(["programa-que-no-existe-xyz"], self.tmp.name))
        self.assertIn("No pude ejecutar", self.out.getvalue())


class Instalar(Base):
    def pieza(self, nombre, instalada, ok=True):
        return instalador.Pieza(nombre, "para algo", "1 MB", True, lambda c: instalada, lambda c: [(["x"], ".")])

    def test_nada_que_instalar(self):
        with mock.patch.object(instalador, "PIEZAS", [self.pieza("a", True)]), mock.patch.object(instalador, "refrescar_path"):
            self.assertTrue(instalador.instalar(self.cfg, "todo", lambda t: True))
        self.assertIn("No hay nada que instalar", self.out.getvalue())

    def test_pide_confirmacion_e_instala(self):
        piezas = [self.pieza("ffmpeg", False), self.pieza("b", False)]
        with mock.patch.object(instalador, "PIEZAS", piezas), mock.patch.object(instalador, "refrescar_path"):
            self.assertFalse(instalador.instalar(self.cfg, "todo", lambda t: False))
            self.assertIn("No se instaló nada", self.out.getvalue())
            with mock.patch.object(instalador, "correr", return_value=True) as correr:
                self.assertTrue(instalador.instalar(self.cfg, "todo", lambda t: True))
            self.assertEqual(2, correr.call_count)
            with mock.patch.object(instalador, "correr", return_value=False):
                self.assertFalse(instalador.instalar(self.cfg, "b", lambda t: True))
        self.assertIn("winget aceptará", self.out.getvalue())
        self.assertIn("Falló la instalación", self.out.getvalue())


# ---------------------------------------------------------------------------------------------------------------
class Boton:
    def __init__(self, fila, text="", command=None, **kw):
        self.command, self.estado = command, "normal"
        fila.hijos.append(self)

    def pack(self, **kw):
        pass

    def config(self, **kw):
        self.estado = kw.get("state", self.estado)


class Etiqueta:
    def __init__(self, v, text="", **kw):
        self.text = text

    def pack(self, **kw):
        pass

    def config(self, **kw):
        self.text = kw.get("text", self.text)


class Fila:
    def __init__(self, v, **kw):
        self.hijos = []

    def pack(self, **kw):
        pass


class Ventana:
    ultima = None

    def __init__(self):
        Ventana.ultima = self
        self.destruida, self.programadas, self.ocultar = False, [], False

    def title(self, t): pass
    def resizable(self, a, b): pass
    def attributes(self, *a): pass
    def iconbitmap(self, ruta): raise tk_falso.TclError
    def eval(self, c): pass
    def destroy(self): self.destruida = True
    def withdraw(self): self.ocultar = True
    def deiconify(self): self.ocultar = False
    def after(self, ms, f): self.programadas.append(f)
    def mainloop(self): pass


tk_falso = types.ModuleType("tkinter")
tk_falso.Tk, tk_falso.Label, tk_falso.Frame, tk_falso.Button = Ventana, Etiqueta, Fila, Boton
tk_falso.TclError = type("TclError", (Exception,), {})


class Lanzador(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(sys.modules, {"tkinter": tk_falso})
        p.start()
        self.addCleanup(p.stop)

    def test_acceso_directo(self):
        self.assertTrue(lanzador.ruta_acceso(self.tmp.name).endswith("Escucha Local.lnk"))
        self.assertTrue(lanzador.escritorio())
        self.assertTrue(lanzador.ruta_acceso().endswith("Escucha Local.lnk"))
        with mock.patch.object(lanzador.subprocess, "run") as run:
            destino = lanzador.crear_acceso(self.tmp.name)
        self.assertEqual(os.path.join(self.tmp.name, "Escucha Local.lnk"), destino)
        self.assertEqual(destino, run.call_args.kwargs["env"]["EL_LNK"])
        with mock.patch.object(lanzador.os.path, "isfile", return_value=False), mock.patch.object(lanzador.subprocess, "run"):
            lanzador.crear_acceso(self.tmp.name)

    def test_vivo_y_cierre(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value = io.BytesIO(b'{"ok": true}')
        with mock.patch.object(lanzador, "_abrir", return_value=resp):
            self.assertTrue(lanzador.vivo("http://x"))
            lanzador.pedir_cierre("http://x")
        with mock.patch.object(lanzador, "_abrir", side_effect=OSError):
            self.assertFalse(lanzador.vivo("http://x"))
        with mock.patch.object(lanzador, "cargar_config", return_value={"agente": {"puerto": 9}}):
            self.assertEqual("http://127.0.0.1:9", lanzador.url_agente())

    def test_arrancar(self):
        with mock.patch.object(lanzador.subprocess, "Popen") as popen, \
                mock.patch.object(lanzador.subprocess, "STARTUPINFO", create=True, return_value=types.SimpleNamespace()), \
                mock.patch.object(lanzador.subprocess, "STARTF_USESHOWWINDOW", 1, create=True), \
                mock.patch.object(lanzador.subprocess, "CREATE_NEW_CONSOLE", 16, create=True):
            lanzador.arrancar()
        self.assertEqual("1", popen.call_args.kwargs["env"]["ESCUCHA_ATAJO"])

    def test_ventana_abierta_abrir_y_cerrar(self):
        with mock.patch.object(lanzador.webbrowser, "open") as web:
            lanzador.ventana_abierta("http://x")
            v = Ventana.ultima
            abrir, cerrar, cancelar = Boton_hijos(v)
            abrir.command()
            web.assert_called_once()
            self.assertTrue(v.destruida)
        # cerrar: pide el cierre y espera a que deje de responder
        lanzador.ventana_abierta("http://x")
        v = Ventana.ultima
        _, cerrar, _ = Boton_hijos(v)
        with mock.patch.object(lanzador, "pedir_cierre"), mock.patch.object(lanzador, "vivo", side_effect=[True, False]):
            cerrar.command()
            v.programadas[-1]()  # sigue viva: vuelve a esperar
            v.programadas[-1]()  # ya cerró
        self.assertTrue(v.destruida)
        # cerrar con error
        lanzador.ventana_abierta("http://x")
        v = Ventana.ultima
        _, cerrar, cancelar = Boton_hijos(v)
        with mock.patch.object(lanzador, "pedir_cierre", side_effect=OSError("sin red")):
            cerrar.command()
        self.assertEqual("normal", cancelar.estado)

    def test_ventana_de_arranque(self):
        for estado in ("listo", "fallo", "tarda"):
            proceso = mock.Mock()
            proceso.poll.return_value = 1 if estado == "fallo" else None
            with mock.patch.object(lanzador, "arrancar", return_value=proceso), \
                    mock.patch.object(lanzador, "vivo", return_value=estado == "listo"), \
                    mock.patch.object(lanzador.time, "time", side_effect=lambda: 10 ** 12 if estado == "tarda" else 0):
                lanzador.ventana_arranque("http://x")
                v = Ventana.ultima
                v.programadas[0]()  # revisar: lanza el hilo que consulta
                import time
                time.sleep(0.1)
                v.programadas[-1]()  # decidir
            if estado == "listo":
                self.assertTrue(v.destruida)
            else:
                self.assertFalse(v.ocultar)

    def test_main(self):
        with mock.patch.object(lanzador, "url_agente", return_value="http://x"):
            with mock.patch.object(lanzador, "vivo", return_value=True), \
                    mock.patch.object(lanzador, "ventana_abierta") as abierta:
                lanzador.main()
            abierta.assert_called_once()
            kernel = types.SimpleNamespace(CreateMutexW=lambda *a: None, GetLastError=lambda: 183)
            with mock.patch.object(lanzador, "vivo", return_value=False), \
                    mock.patch.object(lanzador.ctypes, "windll", types.SimpleNamespace(kernel32=kernel), create=True):
                lanzador.main()  # ya se está abriendo: ventana informativa
                self.assertTrue(Boton_hijos(Ventana.ultima))
                kernel.GetLastError = lambda: 0
                with mock.patch.object(lanzador, "ventana_arranque") as arranque:
                    lanzador.main()
                arranque.assert_called_once()


def Boton_hijos(v):
    """Botones de la ventana creada más recientemente (el tkinter falso los apila en su fila)."""
    return [b for b in Fila_actual.hijos]


Fila_actual = None
_Fila_init = Fila.__init__


def _fila_init(self, *a, **k):
    global Fila_actual
    _Fila_init(self, *a, **k)
    Fila_actual = self


Fila.__init__ = _fila_init


if __name__ == "__main__":
    unittest.main()
