"""Consola interactiva (comandos, ayuda, estilo) con una API local falsa: sin servidor, sin terminal."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

import requests

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "agente")]

import ayuda  # noqa: E402
import comandos  # noqa: E402
import consola  # noqa: E402
from comandos import Comandos, ErrorComando  # noqa: E402

SESION = {"id": "2026-01-01_x", "titulo": "Junta", "modo": "reunion", "inicio_legible": "2026-01-01 10:00",
          "duracion": 3725, "estado": "listo", "hablantes": ["Yo", "Jefe"], "archivos": ["notas.md", "transcripcion.srt"],
          "notas": "## Tareas\n- algo", "error": None,
          "segmentos": [{"ini": 1, "fin": 2, "quien": "Jefe", "texto": "hola"},
                        {"ini": 3, "fin": 4, "quien": "Jefe", "texto": "de nuevo"},
                        {"ini": 5, "fin": 6, "quien": "Yo", "texto": "listo"}]}
CHAT = {"id": "c1", "titulo": "Charla", "sesion": None, "n": 2, "actualizado": 1.0,
        "mensajes": [{"rol": "user", "texto": "q"}, {"rol": "assistant", "texto": "**r**"}]}


class EscuchaFalsa:
    modo, minutos, sesion = "reunion", 30, None
    cfg = {"general": {}}

    def __init__(self):
        self.llamadas = []

    def iniciar(self, seg):
        self.llamadas.append(("iniciar", seg))
        return {"ok": False, "mensaje": "Ya hay una sesión grabando."}

    def detener(self):
        self.llamadas.append("detener")
        return {"ok": True}

    def estado(self):
        return {"grabando": self.sesion is not None, "bloqueado": False, "modo": self.modo, "segundos": 70,
                "buffer_segundos": 120, "buffer_max_segundos": 1800, "pantalla": "no",
                "fuentes": {"microfono": "ok", "sistema": "error: x"}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = io.StringIO()
        p = mock.patch.object(sys, "stdout", self.out)
        p.start()
        self.addCleanup(p.stop)
        self.e = EscuchaFalsa()
        self.c = Comandos(self.e, 8765, self.tmp.name, abierta=lambda: True)
        self.rutas: dict = {}
        self.llamadas: list = []

        def api(metodo, ruta, datos=None, **kw):
            self.llamadas.append((metodo, ruta, datos))
            v = self.rutas[(metodo, ruta)] if (metodo, ruta) in self.rutas else self.rutas[(metodo, ruta.split("?")[0])]
            return v(datos) if callable(v) else v

        self.c.api = api
        self.rutas.update({("GET", "/api/sesiones"): [SESION], ("GET", f"/api/sesiones/{SESION['id']}"): SESION})
        self.texto = lambda: self.out.getvalue()

    def ejecutar(self, linea):
        return self.c.ejecutar(linea)


class Utilidades(unittest.TestCase):
    def test_tiempos_y_palabras(self):
        self.assertEqual("01:05", comandos.mmss(65))
        self.assertEqual("1:02:05", comandos.mmss(3725))
        self.assertEqual("00:00", comandos.mmss(None))
        self.assertEqual(["a", "b c", "d"], comandos.partir("a 'b c' d"))
        self.assertEqual(["a", '"b', "c"], comandos.partir('a "b c'))  # comilla sin cerrar

    def test_exportar_texto(self):
        self.assertIn("[00:01] Jefe", comandos.exportar_texto(SESION, "txt"))
        md = comandos.exportar_texto(SESION, "md")
        self.assertIn("## Notas generadas por IA", md)
        self.assertEqual("Jefe", json.loads(comandos.exportar_texto(SESION, "json"))["conversacion"][0]["hablante"])
        api = json.loads(comandos.exportar_texto({**SESION, "modo": "clase"}, "api"))
        self.assertIn("clase", api["messages"][0]["content"])

    def test_multiparte_se_lee_por_trozos(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "a b.mp3")
            with open(ruta, "wb") as f:
                f.write(b"x" * 100)
            m = comandos._Multiparte(ruta, "clase")
            cuerpo = m.read(10) + m.read(-1)
            self.assertEqual(len(m), len(cuerpo))
            self.assertIn(b"name=\"modo\"", cuerpo)
            self.assertEqual(b"", m.read(5))

    def test_lectura_de_datos(self):
        with mock.patch.object(comandos, "interactiva", return_value=False), \
                mock.patch.object(comandos.getpass, "getpass", return_value="clave") as gp, \
                mock.patch("builtins.input", return_value="dato"), mock.patch.object(sys, "stdout", io.StringIO()):
            self.assertEqual("clave", comandos.leer_clave("?"))
            self.assertEqual("dato", comandos.leer("?"))
        gp.assert_called_once()
        with mock.patch.object(comandos, "interactiva", return_value=True), \
                mock.patch("prompt_toolkit.prompt", return_value="x") as pr:
            self.assertEqual("x", comandos.leer_clave("?"))
            self.assertEqual("x", comandos.leer("?"))
        self.assertTrue(pr.call_args_list[0].kwargs["is_password"])

    def test_interactiva(self):
        with mock.patch.object(sys, "stdin", types.SimpleNamespace(isatty=lambda: True)), \
                mock.patch.object(sys, "stdout", types.SimpleNamespace(isatty=lambda: True)):
            self.assertTrue(comandos.interactiva())


class Pedir(Base):
    def setUp(self):
        super().setUp()
        self.c2 = Comandos(self.e, 8765, self.tmp.name)  # con la API real, pero sesión HTTP falsa

    def _resp(self, codigo, datos=None, ok=None):
        r = mock.Mock(status_code=codigo, ok=codigo < 400 if ok is None else ok, reason="Mal")
        if datos is None:
            r.json.side_effect = ValueError
        else:
            r.json.return_value = datos
        return r

    def test_errores_de_red_y_de_servidor(self):
        self.c2.http = mock.Mock()
        self.c2.http.request.side_effect = requests.ConnectionError("caído")
        with self.assertRaisesRegex(ErrorComando, "no responde"):
            self.c2.pedir("GET", "/x")
        self.c2.http.request.side_effect = None
        self.c2.http.request.return_value = self._resp(423)
        with self.assertRaisesRegex(ErrorComando, "Bloqueado"):
            self.c2.pedir("GET", "/x")
        self.c2.http.request.return_value = self._resp(400, {"error": "mal pedido"})
        with self.assertRaisesRegex(ErrorComando, "mal pedido"):
            self.c2.pedir("GET", "/x")
        self.c2.http.request.return_value = self._resp(500)
        with self.assertRaisesRegex(ErrorComando, "500 Mal"):
            self.c2.pedir("GET", "/x")
        self.c2.http.request.return_value = self._resp(200, {"ok": 1})
        self.assertEqual({"ok": 1}, self.c2.api("POST", "/x", {"a": 1}))

    def test_sid_y_ref(self):
        self.assertEqual(SESION["id"], self.c.sid(None))
        self.assertEqual(SESION["id"], self.c.sid("1"))
        self.assertEqual(SESION["id"], self.c.sid(SESION["id"]))
        with self.assertRaisesRegex(ErrorComando, "No encuentro"):
            self.c.sid("9")
        self.rutas[("GET", "/api/sesiones")] = []
        self.c.lista = []
        with self.assertRaisesRegex(ErrorComando, "Todavía no hay"):
            self.c.sid(None)


class Ejecutar(Base):
    def test_lineas_y_alias(self):
        self.assertTrue(self.ejecutar(""))
        self.assertFalse(self.ejecutar("q"))
        self.assertTrue(self.ejecutar("zzzz"))
        self.assertIn("No conozco", self.texto())
        self.ejecutar("r5")
        self.ejecutar("r1.5")
        self.assertEqual([("iniciar", 300.0), ("iniciar", 90.0)], self.e.llamadas)
        self.ejecutar("r x")
        self.assertIn("Uso: r", self.texto())
        self.assertIn("Más: /ayuda", self.texto())

    def test_barra_resuelve_prefijos(self):
        self.ejecutar("/sesion")
        self.assertIn("→ /sesiones", self.texto())
        self.ejecutar("/zzzzqq")  # sin candidatas: muestra la ayuda
        self.ejecutar("/")

    def test_ctrl_c_cancela(self):
        self.c.cmd_n = mock.Mock(side_effect=KeyboardInterrupt)
        self.assertTrue(self.ejecutar("n"))
        self.assertIn("cancelado", self.texto())

    def test_grabar(self):
        self.ejecutar("n")
        self.ejecutar("s")
        self.ejecutar("c")
        self.assertEqual("clase", self.e.modo)
        self.ejecutar("c reunion")
        self.ejecutar("c raro")
        self.assertIn("El modo es", self.texto())
        self.e.sesion = {"t": 1}
        self.ejecutar("c clase")
        self.assertIn("mientras grabas", self.texto())
        self.ejecutar("e")
        self.assertIn("GRABANDO", self.texto())
        self.e.sesion = None
        self.ejecutar("e")
        self.assertIn("escuchando", self.texto())
        self.assertIn("error: x", self.texto())
        self.e.estado = lambda: {**EscuchaFalsa().estado(), "bloqueado": True}
        self.ejecutar("e")
        self.assertIn("bloqueado", self.texto())
        self.c._resultado({"ok": False, "mensaje": "Bloqueado: x"})


class Sesiones(Base):
    def test_listado_y_busqueda(self):
        self.ejecutar("sesiones")
        self.assertIn("Junta", self.texto())
        self.ejecutar("sesiones nada-que-ver")
        self.assertIn("No hay sesiones", self.texto())

    def test_ver_transcripcion_hablantes(self):
        self.ejecutar("ver 1")
        self.assertIn("Tareas", self.texto())
        self.rutas[("GET", f"/api/sesiones/{SESION['id']}")] = {**SESION, "notas": None, "error": "falló"}
        self.ejecutar("ver")
        self.assertIn("falló", self.texto())
        self.rutas[("GET", f"/api/sesiones/{SESION['id']}")] = SESION
        self.ejecutar("transcripcion 1")
        self.assertIn("de nuevo", self.texto())
        self.ejecutar("hablantes")
        self.assertIn("Jefe", self.texto())
        self.rutas[("GET", f"/api/sesiones/{SESION['id']}")] = {**SESION, "segmentos": [], "hablantes": []}
        self.ejecutar("transcripcion")
        self.assertIn("aún no tiene transcripción", self.texto())
        self.ejecutar("hablantes")
        self.assertIn("todavía no hay", self.texto())

    def test_editar(self):
        r = f"/api/sesiones/{SESION['id']}"
        for metodo, sufijo in (("POST", "/renombrar"), ("PATCH", ""), ("POST", "/procesar")):
            self.rutas[(metodo, r + sufijo)] = {"ok": True}
        self.ejecutar('renombrar 1 "Persona 1=Jefe"')
        self.ejecutar("renombrar 1 sin-igual")
        self.assertIn("Nombre actual=Nombre nuevo", self.texto())
        self.ejecutar("titulo 1 Nuevo nombre")
        self.ejecutar("tipo 1 clase")
        self.ejecutar("tipo 1 raro")
        self.ejecutar("procesar 1")
        self.ejecutar("procesar")
        self.assertEqual({"titulo": "Nuevo nombre"}, [c[2] for c in self.llamadas if c[0] == "PATCH"][0])
        self.assertIn("En cola", self.texto())

    def test_borrar(self):
        r = f"/api/sesiones/{SESION['id']}"
        self.rutas[("DELETE", r)] = {"ok": True}
        with mock.patch.object(comandos, "leer", return_value="no"):
            self.ejecutar("borrar 1")
        self.assertIn("No se borró", self.texto())
        with mock.patch.object(comandos, "leer", return_value="borrar"):
            self.ejecutar("borrar 1")
        self.assertIn("Sesión borrada", self.texto())

    def test_reproducir_y_carpeta(self):
        with mock.patch.object(comandos.os, "startfile", create=True) as sf:
            self.rutas[("GET", f"/api/sesiones/{SESION['id']}")] = {**SESION, "archivos": ["audio.wav"]}
            self.ejecutar("reproducir 1")
            self.ejecutar("carpeta 1")
        self.assertEqual(2, sf.call_count)
        self.rutas[("GET", f"/api/sesiones/{SESION['id']}")] = {**SESION, "archivos": []}
        self.ejecutar("reproducir 1")
        self.assertIn("no tiene audio", self.texto())

    def test_exportar(self):
        destino = os.path.join(self.tmp.name, "out")
        os.makedirs(os.path.join(self.tmp.name, SESION["id"]))
        for n in ("notas.md", "transcripcion.srt"):
            with open(os.path.join(self.tmp.name, SESION["id"], n), "w") as f:
                f.write("x")
        for fmt in ("txt", "md", "json", "api", "srt", "notas"):
            self.ejecutar(f"exportar 1 {fmt} {destino}")
        self.assertEqual(6, len(os.listdir(destino)))
        self.ejecutar(f"exportar 1 original {destino}")
        self.assertIn("no tiene ese archivo", self.texto())
        self.ejecutar(f"exportar 1 raro {destino}")
        self.assertIn("Formato desconocido", self.texto())
        self.rutas[("GET", f"/api/sesiones/{SESION['id']}")] = {**SESION, "segmentos": []}
        self.ejecutar(f"exportar 1 txt {destino}")
        self.assertIn("aún no tiene transcripción", self.texto())

    def test_importar(self):
        ruta = os.path.join(self.tmp.name, "a.mp3")
        with open(ruta, "wb") as f:
            f.write(b"datos")
        self.rutas[("POST", "/api/importar")] = {"titulo": "a.mp3"}
        self.ejecutar(f"importar {ruta} clase")
        self.assertIn("Importado: a.mp3", self.texto())
        self.ejecutar(f"importar {ruta}.no")
        self.assertIn("No existe el archivo", self.texto())


class Chats(Base):
    def setUp(self):
        super().setUp()
        self.rutas.update({("GET", "/api/chats"): [CHAT], ("GET", "/api/chats/c1"): CHAT,
                           ("POST", "/api/chats"): CHAT, ("POST", "/api/chats/c1"): CHAT,
                           ("DELETE", "/api/chats/c1"): {"ok": True}, ("PATCH", "/api/chats/c1"): {"ok": True}})

    def test_listar_y_abrir(self):
        self.ejecutar("chat")
        self.assertIn("Charla", self.texto())
        with mock.patch.object(comandos, "leer", return_value=""):
            self.ejecutar("chat 1")
        self.assertIn("línea vacía", self.texto())
        self.ejecutar("chat 1 otra pregunta")
        self.rutas[("GET", "/api/chats")] = []
        self.c.chats = []
        self.ejecutar("chat")
        self.assertIn("Todavía no hay conversaciones", self.texto())
        self.ejecutar("chat 7")
        self.assertIn("No encuentro esa conversación", self.texto())

    def test_nuevo_borrar_titulo(self):
        with mock.patch.object(comandos, "leer", side_effect=["hola", ""]):
            self.ejecutar("chat nuevo")
        with mock.patch.object(comandos, "leer", side_effect=[""]):
            self.ejecutar(f"chat nuevo {SESION['id']}")
        self.ejecutar("preguntar 1 ¿qué pasó?")
        self.ejecutar("preguntar")
        with mock.patch.object(comandos, "leer", return_value="no"):
            self.ejecutar("chat borrar 1")
        self.assertIn("No se borró nada", self.texto())
        with mock.patch.object(comandos, "leer", return_value="borrar"):
            self.ejecutar("chat borrar 1")
        self.assertIn("Conversación borrada", self.texto())
        self.ejecutar("chat titulo 1 Nuevo")
        self.assertIn("Título actualizado", self.texto())


class BaseDeDatos(Base):
    def test_desbloquear_crear_bloquear(self):
        self.rutas[("GET", "/api/boveda/bloqueo")] = {"ruta": "D:/b.escucha"}
        self.rutas[("POST", "/api/boveda/abrir")] = {"ok": True}
        self.rutas[("POST", "/api/boveda/crear")] = {"ok": True}
        self.rutas[("POST", "/api/boveda/cerrar")] = {"ok": True}
        with mock.patch.object(comandos, "leer_clave", return_value="clave"):
            self.ejecutar("desbloquear")
            self.ejecutar("crear-base D:/nueva.escucha")
        self.assertIn("Base abierta", self.texto())
        with mock.patch.object(comandos, "leer_clave", side_effect=["a", "b"]):
            self.ejecutar("crear-base D:/otra.escucha")
        self.assertIn("no coinciden", self.texto())
        self.rutas[("GET", "/api/boveda/bloqueo")] = {"ruta": ""}
        self.ejecutar("desbloquear")
        self.assertIn("Indica el archivo", self.texto())
        self.ejecutar("crear-base")
        self.ejecutar("bloquear")
        self.assertIn("Bloqueado.", self.texto())

    def test_base(self):
        self.rutas[("POST", "/api/boveda/guardar")] = {"cuantas": 2}
        self.rutas[("POST", "/api/boveda/restaurar")] = {"cuantas": 1}
        self.rutas[("GET", "/api/boveda")] = {"ruta": "", "abierta": False, "tam": 2e6,
                                              "sesiones": [{"local": False, "titulo": "a_b", "duracion": 5},
                                                           {"local": True, "titulo": "c", "duracion": 5}]}
        self.ejecutar("base")
        self.assertIn("no está en este PC", self.texto())
        self.ejecutar("base guardar")
        self.ejecutar("base restaurar")
        self.assertIn("guardadas", self.texto())
        self.assertIn("restauradas", self.texto())
        self.ejecutar("base copia")
        self.ejecutar("base importar")
        self.assertEqual(2, self.texto().count("Uso: base"))

    def test_copiar_e_importar_base(self):
        destino = os.path.join(self.tmp.name, "copia.escucha")
        self.rutas[("POST", "/api/boveda/guardar")] = {"cuantas": 2}
        resp = mock.MagicMock()
        resp.__enter__.return_value.iter_content.return_value = [b"ab", b"cd"]
        self.c.pedir = lambda *a, **k: resp
        self.ejecutar(f"base copia {destino}")
        self.assertEqual(b"abcd", open(destino, "rb").read())
        self.ejecutar(f"base copia {destino}")
        self.assertIn("Ya existe", self.texto())
        self.ejecutar(f"base copia {self.tmp.name}")
        self.assertIn("nombre del archivo", self.texto())
        origen = os.path.join(self.tmp.name, "otro.escucha")
        open(origen, "wb").write(b"x")
        self.rutas[("POST", "/api/boveda/importar")] = {"cuantas": 3}
        with mock.patch.object(comandos, "leer_clave", return_value="c"):
            self.ejecutar(f"base importar {origen}")
        self.assertIn("3 conversación(es) importada(s)", self.texto())


class Ajustes(Base):
    CFG = {"ia": {"proveedor": "anthropic", "api_key_env": "K", "modelo": "m", "base_url": "u"},
           "general": {"minutos_buffer": 30, "idioma": "es"}, "audio": {"quitar_eco": True, "microfono": ""}}

    def setUp(self):
        super().setUp()
        self.rutas[("GET", "/api/config")] = self.CFG
        self.rutas[("POST", "/api/config")] = {"ok": True}
        self.rutas[("GET", "/api/dispositivos")] = {"micros": ["Mic A"], "salidas": ["Sal A"]}

    def test_config(self):
        self.ejecutar("config")
        self.assertIn("general.idioma", self.texto())
        self.ejecutar("config general.minutos_buffer 45")
        self.assertEqual({"general": {"minutos_buffer": 45}}, self.llamadas[-1][2])
        self.ejecutar("config audio.quitar_eco no")
        self.ejecutar("config audio.quitar_eco quizás")
        self.assertIn("Escribe 'si' o 'no'", self.texto())
        self.ejecutar("config general.minutos_buffer x")
        self.assertIn("Debe ser un número", self.texto())
        self.ejecutar("config general.nada 1")
        self.assertIn("No existe esa clave", self.texto())
        self.ejecutar("config audio.microfono vacio")
        self.assertEqual({"audio": {"microfono": ""}}, self.llamadas[-1][2])
        self.assertTrue(comandos.Comandos._convertir(False, "sí"))

    def test_ia_presets_y_extras(self):
        self.ejecutar("ia ollama")
        self.ejecutar("ia azure")
        self.assertIn("Falta tu recurso", self.texto())
        self.ejecutar("ia nada")
        self.assertIn("Uso: ia", self.texto())
        self.rutas[("POST", "/api/ia/llave")] = {"ok": True}
        self.rutas[("POST", "/api/ia/modelos")] = {"ok": True, "modelos": ["a", "b"]}
        self.rutas[("POST", "/api/ia/probar")] = {"ok": True, "mensaje": "ok", "modelo": "", "ms": 5}
        self.ejecutar("ia llave secreto")
        with mock.patch.object(comandos, "leer_clave", return_value="valor"):
            self.ejecutar("ia llave")  # pide la llave
        self.ejecutar("ia modelos")
        self.ejecutar("ia probar")
        self.assertIn("Llave guardada", self.texto())
        self.assertIn("sin modelo", self.texto())
        with mock.patch.object(comandos, "leer_clave", return_value=""):
            self.ejecutar("ia llave")
        self.assertIn("Llave borrada", self.texto())
        self.rutas[("POST", "/api/ia/modelos")] = {"ok": False, "mensaje": "caído"}
        self.rutas[("POST", "/api/ia/probar")] = {"ok": False, "mensaje": "no responde"}
        self.ejecutar("ia modelos")
        self.ejecutar("ia probar")
        self.rutas[("GET", "/api/config")] = {"ia": {"proveedor": "ninguno", "api_key_env": ""}}
        self.ejecutar("ia llave")
        self.assertIn("Primero elige un proveedor", self.texto())
        self.rutas[("GET", "/api/config")] = {"ia": {"proveedor": "openai_compatible", "api_key_env": ""}}
        self.ejecutar("ia llave")
        self.assertIn("no usa llave", self.texto())

    def test_dispositivos(self):
        self.ejecutar("dispositivos")
        self.assertIn("Mic A", self.texto())
        self.ejecutar("usar mic 1")
        self.assertEqual({"audio": {"microfono": "Mic A"}}, self.llamadas[-1][2])
        self.ejecutar("usar salida todos")
        self.ejecutar("usar salida defecto")
        self.ejecutar("usar mic otro nombre")
        self.ejecutar("usar raro 1")
        self.assertIn("'mic' o 'salida'", self.texto())
        self.rutas[("GET", "/api/dispositivos")] = {"error": "sin audio", "micros": [], "salidas": []}
        self.ejecutar("dispositivos")
        self.assertIn("sin audio", self.texto())

    def test_probar_dispositivo(self):
        self.rutas[("POST", "/api/dispositivos/probar")] = {"nivel": 0.5, "mensaje": "bien"}
        self.ejecutar("probar mic")
        self.ejecutar("probar salida 1")
        self.assertIn("bien", self.texto())

    def test_otros(self):
        with mock.patch.object(comandos.webbrowser, "open") as web:
            self.ejecutar("web")
        web.assert_called_once()
        with mock.patch.object(comandos.os, "system") as sistema:
            self.ejecutar("limpiar")
        sistema.assert_called_once()
        self.ejecutar("ayuda")
        self.ejecutar("ayuda grabar")
        with mock.patch.object(comandos.instalador, "diagnostico") as dia:
            self.ejecutar("diagnostico")
            self.ejecutar("instalar")
        self.assertEqual(2, dia.call_count)
        self.ejecutar("instalar raro")
        self.assertIn("Uso: instalar", self.texto())
        with mock.patch.object(comandos.instalador, "instalar", return_value=True) as ins, \
                mock.patch.object(comandos, "leer", return_value="s"):
            self.ejecutar("instalar todo")
            self.assertTrue(ins.call_args.args[2]("¿?"))
        self.assertIn("reinicia el agente", self.texto())
        self.assertIs(self.e.cfg, self.c.cfg())


class Bucle(Base):
    def test_barra_de_estado(self):
        for sesion, abierta, cola in ((None, True, 0), (None, False, 2), ({"t": 1}, True, 0)):
            self.e.sesion = sesion
            html = comandos._barra(self.e, lambda: cola, lambda: abierta, "/ses")
            self.assertTrue(html.value)

    def test_teclas(self):
        teclas = comandos._teclas()
        enlace = teclas.bindings[0]
        enlace.filter()  # sin aplicación en marcha: el texto está vacío
        bufer = mock.Mock(text="/ses", complete_state=None)
        with mock.patch.object(comandos.ayuda, "resolver", return_value=("sesiones", [])):
            enlace.handler(types.SimpleNamespace(current_buffer=bufer))
        bufer.validate_and_handle.assert_called_once()
        bufer = mock.Mock(text="/titulo", complete_state=None)
        with mock.patch.object(comandos.ayuda, "resolver", return_value=("titulo", [])):
            enlace.handler(types.SimpleNamespace(current_buffer=bufer))
        self.assertEqual("/titulo ", bufer.text)
        bufer.validate_and_handle.assert_not_called()
        bufer = mock.Mock(text="/zz", complete_state=types.SimpleNamespace(
            current_completion=types.SimpleNamespace(text="ver")))
        enlace.handler(types.SimpleNamespace(current_buffer=bufer))
        self.assertEqual("/ver", bufer.text)
        bufer = mock.Mock(text="/qqqq", complete_state=None)
        with mock.patch.object(comandos.ayuda, "resolver", return_value=(None, [])):
            enlace.handler(types.SimpleNamespace(current_buffer=bufer))
        bufer.validate_and_handle.assert_called_once()

    def test_cerrar_prompt(self):
        llamadas = []
        app = types.SimpleNamespace(is_running=True, is_done=False, exit=lambda exception: llamadas.append(exception))
        app.loop = types.SimpleNamespace(call_soon_threadsafe=lambda f: f())
        salir = threading.Event()
        salir.set()
        comandos._cerrar_prompt(types.SimpleNamespace(app=app), salir)
        self.assertIsInstance(llamadas[0], EOFError)
        # primero no hay prompt en marcha: espera y reintenta
        estados = iter([False, True, True])
        class App2:
            is_done = False
            loop = app.loop
            is_running = property(lambda s: next(estados))
            exit = staticmethod(lambda exception: None)

        app2 = App2()
        with mock.patch.object(comandos.time, "sleep"):
            comandos._cerrar_prompt(types.SimpleNamespace(app=app2), salir)

    def test_bucle_sin_terminal(self):
        with mock.patch.object(comandos, "interactiva", return_value=False), \
                mock.patch.object(comandos, "leer", side_effect=["n", "q"]):
            comandos.bucle(self.c, lambda: 0, lambda: True)
        self.assertEqual([("iniciar", 0)], self.e.llamadas)
        with mock.patch.object(comandos, "interactiva", return_value=False):
            comandos.bucle(self.c, lambda: 0, lambda: True, salir=types.SimpleNamespace(is_set=lambda: True))

    def test_bucle_interactivo(self):
        lineas = iter(["n", KeyboardInterrupt, "q"])

        class Sesion:
            def __init__(s, **kw):
                s.default_buffer = types.SimpleNamespace(text="")
                s.app = types.SimpleNamespace(is_running=False, is_done=True)

            def prompt(s, *a, **kw):
                kw["bottom_toolbar"]()
                v = next(lineas)
                if v is KeyboardInterrupt:
                    raise KeyboardInterrupt
                return v

        import contextlib

        @contextlib.contextmanager
        def sin_parche(raw=False):
            yield

        with mock.patch.object(comandos, "interactiva", return_value=True), \
                mock.patch("prompt_toolkit.patch_stdout.patch_stdout", sin_parche), \
                mock.patch("prompt_toolkit.PromptSession", Sesion):
            comandos.bucle(self.c, lambda: 0, lambda: True)
        self.assertIn("Para salir escribe q", self.texto())
        self.assertEqual([("iniciar", 0)], self.e.llamadas)

        class Cierra(Sesion):
            def prompt(s, *a, **kw):
                raise EOFError

        with mock.patch.object(comandos, "interactiva", return_value=True), \
                mock.patch("prompt_toolkit.patch_stdout.patch_stdout", sin_parche), \
                mock.patch("prompt_toolkit.PromptSession", Cierra):
            comandos.bucle(self.c, lambda: 0, lambda: True)


class Ayuda(unittest.TestCase):
    def test_resolver_y_buscar(self):
        self.assertEqual(("sesiones", []), ayuda.resolver("sesiones"))
        self.assertEqual(("sesiones", []), ayuda.resolver("sesion"))
        unico, candidatas = ayuda.resolver("zzzzz")
        self.assertIsNone(unico)
        self.assertEqual([], candidatas)
        self.assertTrue(ayuda.buscar("transcrip"))
        self.assertEqual(ayuda.buscar("s"), [c for c in ayuda.COMANDOS if c.startswith("s")])

    def test_completador(self):
        from prompt_toolkit.completion import CompleteEvent
        from prompt_toolkit.document import Document
        comp = ayuda.Completador()

        def completar(texto, pedido=False):
            return [c.text for c in comp.get_completions(Document(texto), CompleteEvent(completion_requested=pedido))]

        self.assertIn("sesiones", completar("/ses"))
        self.assertEqual([], completar("ses"))
        self.assertIn("sesiones", completar("ses", pedido=True))
        opciones = next((k for k, v in ayuda.OPCIONES.items() if v), None)
        if opciones:
            self.assertTrue(completar(f"/{opciones} "))
            self.assertEqual([], completar(f"/{opciones} a b"))

    def test_pista_e_inicio(self):
        self.assertEqual("", ayuda.pista("ver"))
        self.assertEqual("", ayuda.pista("nada 1"))
        self.assertIn("ejemplo", ayuda.pista("/ver 1"))
        salida = io.StringIO()
        with mock.patch.object(sys, "stdout", salida):
            ayuda.inicio(True)
            ayuda.inicio(False)
            ayuda.mostrar("", True)
            ayuda.mostrar("todo", True)
            ayuda.mostrar(next(iter(ayuda.GRUPOS)), True)
            ayuda.mostrar("ver", True)
            ayuda.mostrar("/ses", True)
            ayuda.mostrar("zzzzzzz", True)
        self.assertIn("¿Qué quieres hacer?", salida.getvalue())


class Estilo(unittest.TestCase):
    def test_pintar(self):
        casos = {"[error] malo": "✖", "[aviso] ojo": "▲", "✔ hecho": "✔", "[info] dato": "ℹ",
                 "Transcribiendo x": "⟳", "Audio abierto: x": "♪", "otra cosa": "·"}
        for linea, icono in casos.items():
            self.assertIn(icono, consola.pintar(linea, "10:00:00").plain, linea)

    def test_salida_con_colores(self):
        destino = io.StringIO()
        s = consola.SalidaColor(destino)
        self.assertEqual(11, s.write("[aviso] x\ny"))
        s.write("\n\n")
        s.flush()
        self.assertIn("x", destino.getvalue())
        self.assertTrue(s.writable())
        self.assertFalse(s.isatty())
        self.assertEqual("utf-8", consola.SalidaColor(types.SimpleNamespace()).encoding)

    def test_terminal_y_consola(self):
        with mock.patch.object(consola.os, "system"), mock.patch.object(sys, "stdout", io.StringIO()), \
                mock.patch.object(sys, "stderr", io.StringIO()):
            consola.preparar_terminal()  # StringIO no tiene reconfigure
        with mock.patch.object(consola.os, "get_terminal_size", side_effect=OSError):
            self.assertEqual(100, consola._ancho())
        with mock.patch.object(consola.os, "get_terminal_size", return_value=os.terminal_size((120, 30))):
            self.assertEqual(120, consola._ancho())
        envuelta = consola.SalidaColor(io.StringIO())
        with mock.patch.object(sys, "stdout", envuelta):
            self.assertIs(envuelta.destino, consola.consola().file)
        self.assertEqual("a\\[bold]", consola.seguro("a[bold]"))

    def test_logo_y_portada(self):
        self.assertTrue(consola.logo().plain)
        with mock.patch("builtins.open", side_effect=OSError):
            self.assertEqual("●", consola.logo().plain)
        for ancho in (60, 140):
            salida = io.StringIO()
            with mock.patch.object(sys, "stdout", salida), mock.patch.object(consola, "_ancho", lambda a=ancho: a):
                consola.portada([("Interfaz", "http://x")])
            self.assertIn("ESCUCHA LOCAL", salida.getvalue())

    def test_activar_logs(self):
        with mock.patch.object(sys, "stdout", io.StringIO()), mock.patch.object(sys, "stderr", io.StringIO()):
            consola.activar_logs()
            self.assertIsInstance(sys.stdout, consola.SalidaColor)


if __name__ == "__main__":
    unittest.main()
