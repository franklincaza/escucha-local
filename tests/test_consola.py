"""La consola contra la API real, sin audio ni datos del usuario."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "agente")]

import agente  # noqa: E402
import api_boveda  # noqa: E402
import ayuda  # noqa: E402
import instalador  # noqa: E402
import comandos  # noqa: E402
import consola  # noqa: E402
from nucleo.config import cargar_config, guardar_sesion, leer_sesion  # noqa: E402

PUERTO = 8793


class ConsolaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.base = os.path.join(cls.tmp.name, "grabaciones")
        os.makedirs(cls.base)
        cfg = cargar_config()
        cfg["general"]["carpeta_salida"] = cls.base
        cfg["boveda"] = {}

        def recordar(self, ruta):  # sin tocar el config.local.json real
            self.cfg["boveda"] = {"ruta": ruta}

        cls.parches = [mock.patch.object(api_boveda.Boveda, "_recordar", recordar),
                       mock.patch.object(agente.Escucha, "activar", lambda self: setattr(self, "activa", True)),
                       mock.patch.object(agente.Escucha, "desactivar", lambda self: setattr(self, "activa", False))]
        for p in cls.parches:
            p.start()
        cls.e = agente.Escucha(cfg, "reunion")
        cls.srv = agente.servir_api(cls.e, cfg, PUERTO, [])
        cls.c = comandos.Comandos(cls.e, PUERTO, cls.base)
        cls.bov = os.path.join(cls.tmp.name, "prueba.escucha")

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        for p in cls.parches:
            p.stop()
        cls.tmp.cleanup()

    def correr(self, linea: str, respuestas: tuple[str, ...] = ()) -> str:
        salida = io.StringIO()
        with mock.patch.object(sys, "stdout", salida), mock.patch("builtins.input", side_effect=respuestas), \
                mock.patch("getpass.getpass", return_value="clave-de-prueba"):
            self.c.ejecutar(linea)
        return salida.getvalue()

    def test_1_bloqueado(self):
        self.assertIn("Bloqueado", self.correr("sesiones"))

    def test_2_sesiones(self):
        self.assertIn("Base abierta", self.correr(f'crear-base "{self.bov}"'))
        carpeta = os.path.join(self.base, "2026-01-02_1000_reunion")
        os.makedirs(carpeta)
        guardar_sesion(carpeta, {"modo": "reunion", "inicio": 1, "duracion": 65, "estado": "listo",
                                 "inicio_legible": "2026-01-02 10:00"})
        with open(os.path.join(carpeta, "transcripcion.json"), "w", encoding="utf-8") as f:
            json.dump({"meta": {}, "segmentos": [{"ini": 3, "fin": 4, "quien": "Persona 1",
                                                  "texto": "Envía el informe [hoy]"}]}, f)
        with open(os.path.join(carpeta, "notas.md"), "w", encoding="utf-8") as f:
            f.write("## Tareas para mí\n- [ ] enviar informe\n")
        self.assertIn("01:05", self.correr("sesiones"))
        self.assertIn("enviar informe", self.correr("ver 1"))
        self.assertIn("Envía el informe [hoy]", self.correr("transcripcion 1"))
        self.correr("titulo 1 Reunión [urgente]")
        self.assertEqual(leer_sesion(carpeta)["titulo"], "Reunión [urgente]")
        self.assertIn("[urgente]", self.correr("sesiones urgente"))
        destino = os.path.join(self.tmp.name, "exp")
        for formato in ("txt", "md", "json", "api", "notas"):
            self.assertIn("Guardado", self.correr(f'exportar 1 {formato} "{destino}"'), formato)
        self.assertEqual(len(os.listdir(destino)), 5)

    def test_3_importar_base_y_borrar(self):
        vtt = os.path.join(self.tmp.name, "junta equipo.vtt")
        with open(vtt, "w", encoding="utf-8") as f:
            f.write("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ana>Hola a todos</v>\n")
        self.assertIn("Importado", self.correr(f'importar "{vtt}"'))
        self.assertIn("Copia guardada", self.correr(f'base copia "{self.tmp.name}/copia.escucha"'))
        self.assertIn("conversación", self.correr("base guardar"))
        self.correr("sesiones")
        self.assertIn("No se borró", self.correr("borrar 1", ("no",)))
        self.assertIn("borrada", self.correr("borrar 1", ("borrar",)))

    def test_4_ajustes_y_bloqueo(self):
        self.assertIn("ia.proveedor", self.correr("config"))
        self.assertIn("No existe", self.correr("config ia.nada 1"))
        self.assertIn("Modo: clase", self.correr("c"))
        self.assertIn("No conozco", self.correr("xyz"))
        self.assertIn("Bloqueado", self.correr("bloquear"))
        self.assertFalse(self.e.activa)

    def test_prompt_en_la_terminal_real(self):
        """Regresión: si prompt_toolkit escribe a través del coloreado, no se ve lo tecleado."""
        vistos = []

        class Sesion:
            def __init__(self, **kw):
                vistos.append(sys.stdout)

            def prompt(self, *a, **kw):
                raise EOFError

        envuelta = consola.SalidaColor(io.StringIO())
        with mock.patch.object(sys, "stdout", envuelta), mock.patch.object(comandos, "interactiva", lambda: True), \
                mock.patch("prompt_toolkit.PromptSession", Sesion), \
                mock.patch("prompt_toolkit.patch_stdout.patch_stdout"):
            comandos.bucle(self.c, cola=lambda: 0, abierta=lambda: False)
            self.assertIs(sys.stdout, envuelta)
        self.assertIs(vistos[0], envuelta.destino)

    def test_barra_completa_el_comando(self):
        self.assertEqual(ayuda.resolver("ses")[0], "sesiones")
        self.assertEqual(ayuda.resolver("contraseña")[0], "desbloquear")
        self.assertIsNone(ayuda.resolver("b")[0])
        for nombre in ayuda.COMANDOS:
            if nombre != "q":
                self.assertTrue(hasattr(comandos.Comandos, "cmd_" + nombre.replace("-", "_")), nombre)
        self.assertIn("→ /dispositivos", self.correr("/dispo"))
        self.assertIn("/borrar", self.correr("/b"))
        self.assertIn("¿Quisiste decir /sesiones", self.correr("sesio"))
        self.assertIn("Ejemplo", self.correr("/ayuda exportar"))

    def test_instalar_pregunta_antes(self):
        pieza = instalador.Pieza("prueba", "x", "1 MB", True, lambda c: False, lambda c: [(["x"], ".")])
        salida = io.StringIO()
        with mock.patch.object(instalador, "PIEZAS", [pieza]), mock.patch.object(sys, "stdout", salida), \
                mock.patch.object(instalador, "correr", return_value=True) as correr:
            self.assertFalse(instalador.instalar({}, "todo", lambda t: False))
            correr.assert_not_called()
            self.assertTrue(instalador.instalar({}, "todo", lambda t: True))
            correr.assert_called_once()

    def test_logs_y_logo(self):
        self.assertIn("▲ cuidado", consola.pintar("[aviso] cuidado", "10:00:00").plain)
        self.assertIn("▀", consola.logo().plain)
        self.assertEqual(comandos.partir(r'importar "D:\mis cosas\a.vtt" clase'),
                         ["importar", r"D:\mis cosas\a.vtt", "clase"])


if __name__ == "__main__":
    unittest.main()
