"""Servidor MCP, su registro en VS Code / Claude Desktop y las rutas /api/boveda (con manejador HTTP falso)."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
import urllib.error
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "agente")]

import api_boveda  # noqa: E402
import mcp_registro  # noqa: E402
import mcp_servidor  # noqa: E402
from nucleo import boveda  # noqa: E402
from nucleo.config import guardar_sesion  # noqa: E402

SESIONES = [
    {"id": "s1", "titulo": "Junta", "modo": "reunion", "inicio_legible": "2026-01-01", "duracion": 70,
     "estado": "listo", "hablantes": ["Yo", "Jefe"], "archivos": ["notas.md"], "notas": "- [ ] enviar informe\n- [x] hecho",
     "segmentos": [{"ini": 5, "fin": 6, "quien": "Jefe", "texto": "Envía el INFORME"}]},
    {"id": "s2", "titulo": "Clase", "modo": "clase", "inicio_legible": "2026-01-02", "duracion": 0,
     "estado": "grabado", "hablantes": [], "archivos": [], "notas": None, "segmentos": []},
]


def falso_api(ruta, **consulta):
    if ruta == "/api/sesiones":
        return SESIONES
    if ruta.startswith("/api/sesiones/"):
        return next(s for s in SESIONES if s["id"] == ruta.rsplit("/", 1)[1])
    if ruta == "/api/chats":
        return [{"id": "c1", "titulo": "Charla", "n": 2}]
    if ruta == "/api/chats/c1":
        return {"titulo": "Charla", "mensajes": [{"rol": "user", "texto": "hola"}, {"rol": "assistant", "texto": "qué tal"}]}
    raise AssertionError(ruta)


class McpHerramientas(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(mcp_servidor, "api", falso_api)
        p.start()
        self.addCleanup(p.stop)

    def test_buscar_y_ver(self):
        texto, datos = mcp_servidor.buscar_sesiones("junta", 5)
        self.assertEqual(["s1"], [s["id"] for s in datos["sesiones"]])
        self.assertIn("Junta", texto)
        self.assertIn("No hay sesiones", mcp_servidor.buscar_sesiones("zzz")[0])
        self.assertIn("Hablan: Yo, Jefe", mcp_servidor.ver_sesion("s1")[0])
        self.assertIn("Todavía no hay notas", mcp_servidor.ver_sesion("s2")[0])

    def test_transcripciones(self):
        self.assertIn("[00:05] Jefe", mcp_servidor.ver_transcripcion("s1")[0])
        self.assertIn("aún no tiene", mcp_servidor.ver_transcripcion("s2")[0])
        largo = {"id": "s3", "segmentos": [{"ini": 0, "quien": "A", "texto": "x" * 15000}] * 3}
        with mock.patch.object(mcp_servidor, "sesion", return_value=largo):
            self.assertIn("Parte 2 de", mcp_servidor.ver_transcripcion("s3", 2)[0])
        self.assertIn("1:00:00", f"{mcp_servidor.mmss(3600)}")
        with self.assertRaises(mcp_servidor.ErrorHerramienta):
            mcp_servidor.buscar_en_transcripciones("  ")
        self.assertIn("s1", mcp_servidor.buscar_en_transcripciones("informe")[0])
        self.assertIn("No apareció", mcp_servidor.buscar_en_transcripciones("nada de nada")[0])
        dos = {"segmentos": [{"ini": 0, "quien": "A", "texto": "hola"}] * 3}
        with mock.patch.object(mcp_servidor, "sesion", return_value=dos):
            self.assertEqual(1, mcp_servidor.buscar_en_transcripciones("hola", 1)[0].count("\n") + 1)

    def test_tareas_chats_botones(self):
        texto, datos = mcp_servidor.tareas_pendientes()
        self.assertIn("enviar informe", texto)
        self.assertEqual(1, len(datos["grupos"]))
        self.assertIn("No encontré", mcp_servidor.tareas_pendientes("s2")[0])
        self.assertEqual(1, len(mcp_servidor.tareas_pendientes(limite_sesiones=1)[1]["grupos"]))
        self.assertIn("Charla", mcp_servidor.historial_chats()[0])
        self.assertIn("**IA:** qué tal", mcp_servidor.historial_chats("c1")[0])
        with mock.patch.object(mcp_servidor, "api", return_value=[]):
            self.assertIn("Todavía no hay", mcp_servidor.historial_chats()[0])
        self.assertEqual("opciones", mcp_servidor.preguntar_con_botones("¿?", ["a", "b", " "])[1]["tipo"])
        with self.assertRaises(mcp_servidor.ErrorHerramienta):
            mcp_servidor.preguntar_con_botones("¿?", ["a"])

    def test_protocolo(self):
        r = mcp_servidor.resolver
        self.assertEqual("2025-06-18", r("initialize", {"protocolVersion": "2025-06-18"})["protocolVersion"])
        self.assertEqual(mcp_servidor.PROTOCOLOS[0], r("initialize", {"protocolVersion": "1"})["protocolVersion"])
        self.assertEqual({}, r("ping", {}))
        self.assertEqual(len(mcp_servidor.HERRAMIENTAS), len(r("tools/list", {})["tools"]))
        self.assertTrue(r("tools/call", {"name": "nada"})["isError"])
        self.assertTrue(r("tools/call", {"name": "ver_sesion", "arguments": {}})["isError"])  # falta el id
        self.assertEqual(1, len(r("resources/list", {})["resources"]))
        self.assertEqual([], r("resources/templates/list", {})["resourceTemplates"])
        self.assertIn("html", r("resources/read", {"uri": mcp_servidor.PANEL})["contents"][0]["text"].lower())
        with self.assertRaises(mcp_servidor.ErrorProtocolo):
            r("resources/read", {"uri": "otro"})
        with self.assertRaises(mcp_servidor.ErrorProtocolo):
            r("no/existe", {})

    def test_atender(self):
        self.assertIsNone(mcp_servidor.atender({"method": "notifications/initialized"}))
        self.assertEqual(-32601, mcp_servidor.atender({"id": 1, "method": "x"})["error"]["code"])
        with mock.patch.object(mcp_servidor, "resolver", side_effect=RuntimeError("roto")), \
                mock.patch.object(sys, "stderr", io.StringIO()):
            self.assertEqual(-32603, mcp_servidor.atender({"id": 2, "method": "ping"})["error"]["code"])

    def test_main_por_stdio(self):
        entrada = b'no es json\n[1]\n{"jsonrpc":"2.0","id":1,"method":"ping"}\n{"method":"notif"}\n'
        salida = io.BytesIO()
        with mock.patch.object(sys, "stdin", types.SimpleNamespace(buffer=io.BytesIO(entrada))), \
                mock.patch.object(sys, "stdout", types.SimpleNamespace(buffer=salida)):
            mcp_servidor.main()
        self.assertEqual({"jsonrpc": "2.0", "id": 1, "result": {}}, json.loads(salida.getvalue()))


class McpApi(unittest.TestCase):
    def llamar(self, abrir):
        with mock.patch.object(mcp_servidor, "_abrir", abrir), \
                mock.patch.dict(os.environ, {"ESCUCHA_URL": "http://x"}):
            return mcp_servidor.api("/api/sesiones", texto="a", vacio="")

    def test_respuesta_y_errores(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value = io.BytesIO(b'{"ok": 1}')
        self.assertEqual({"ok": 1}, self.llamar(lambda url, timeout: resp))
        for codigo, texto in ((423, "bloqueada"), (404, "No existe"), (500, "respondió 500")):
            def falla(url, timeout, c=codigo):
                raise urllib.error.HTTPError(url, c, "x", {}, None)
            with self.assertRaisesRegex(mcp_servidor.ErrorHerramienta, texto):
                self.llamar(falla)
        with self.assertRaisesRegex(mcp_servidor.ErrorHerramienta, "cerrada"):
            self.llamar(mock.Mock(side_effect=urllib.error.URLError("x")))

    def test_url_por_defecto(self):
        with mock.patch.dict(os.environ, {"ESCUCHA_URL": ""}), \
                mock.patch.object(mcp_servidor, "cargar_config", return_value={"agente": {"puerto": 7}}):
            self.assertEqual("http://127.0.0.1:7", mcp_servidor.url_agente())
        resp = mock.MagicMock()
        resp.__enter__.return_value = io.BytesIO(b'{"id": "a b"}')
        with mock.patch.object(mcp_servidor, "_abrir", lambda url, timeout: resp), \
                mock.patch.object(mcp_servidor, "url_agente", return_value="http://x") as _:
            self.assertEqual("a b", mcp_servidor.sesion("a b")["id"])


class McpRegistro(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.roaming = os.path.join(self.tmp.name, "Roaming")
        self.local = os.path.join(self.tmp.name, "Local")
        os.makedirs(self.local)
        p = mock.patch.dict(os.environ, {"APPDATA": self.roaming, "LOCALAPPDATA": self.local})
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(sys, "stdout", io.StringIO())
        p.start()
        self.addCleanup(p.stop)

    def test_sin_clientes_instalados(self):
        self.assertEqual([], mcp_registro.destinos())
        self.assertFalse(mcp_registro.registrado())
        self.assertFalse(mcp_registro.registrar())

    def test_registra_sin_tocar_lo_demas(self):
        claude = os.path.join(self.roaming, "Claude")
        code = os.path.join(self.roaming, "Code", "User")
        os.makedirs(claude)
        os.makedirs(code)
        with open(os.path.join(claude, "claude_desktop_config.json"), "w", encoding="utf-8") as f:
            json.dump({"mcpServers": {"otro": {"command": "x"}}}, f)
        self.assertFalse(mcp_registro.registrado())
        self.assertTrue(mcp_registro.registrar())
        self.assertTrue(mcp_registro.registrado())
        datos = json.load(open(os.path.join(claude, "claude_desktop_config.json"), encoding="utf-8"))
        self.assertEqual({"otro", "escucha-local"}, set(datos["mcpServers"]))
        self.assertTrue(os.path.isfile(os.path.join(claude, "claude_desktop_config.json.bak")))
        vscode = json.load(open(os.path.join(code, "mcp.json"), encoding="utf-8"))
        self.assertEqual("stdio", vscode["servers"]["escucha-local"]["type"])

    def test_archivo_ilegible_no_se_pisa(self):
        code = os.path.join(self.roaming, "Code", "User")
        os.makedirs(code)
        with open(os.path.join(code, "mcp.json"), "w", encoding="utf-8") as f:
            f.write("{ // comentario\n}")
        self.assertFalse(mcp_registro.registrar())
        self.assertFalse(mcp_registro.registrado())
        self.assertEqual("{ // comentario\n}", open(os.path.join(code, "mcp.json"), encoding="utf-8").read())

    def test_python_y_lectura(self):
        with mock.patch.object(mcp_registro.os.path, "isfile", return_value=False):
            self.assertEqual(sys.executable, mcp_registro._python())
        vacio = os.path.join(self.tmp.name, "vacio.json")
        open(vacio, "w").close()
        self.assertEqual({}, mcp_registro._leer(vacio))
        self.assertEqual({}, mcp_registro._leer(os.path.join(self.tmp.name, "no-existe.json")))


# ---------------------------------------------------------------------------------------------------------------
class Manejador:
    """Imita el manejador HTTP del agente: lo que usa Boveda.atender."""

    def __init__(self, headers=None, cuerpo=b"", body=None, puerto=8765):
        self.server = types.SimpleNamespace(server_address=("127.0.0.1", puerto))
        self.headers = {"Host": f"127.0.0.1:{puerto}", "Content-Type": "application/json", **(headers or {})}
        self.rfile, self.wfile = io.BytesIO(cuerpo), io.BytesIO()
        self._b, self.resp, self.cabeceras = body or {}, None, {}

    def _json(self, cod, datos):
        self.resp = (cod, datos)

    def _body(self):
        return self._b

    def send_response(self, cod):
        self.codigo = cod

    def send_header(self, k, v):
        self.cabeceras[k] = v

    def end_headers(self):
        pass


class ApiBoveda(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.join(self.tmp.name, "grabaciones")
        os.makedirs(self.base)
        os.makedirs(os.path.join(self.tmp.name, "tmp"))
        self.escucha = mock.Mock()
        p = mock.patch.object(api_boveda, "RAIZ", self.tmp.name)
        p.start()
        self.addCleanup(p.stop)
        self.cfg = {"general": {"carpeta_salida": self.base}, "boveda": {}}
        self.b = api_boveda.Boveda(self.cfg, self.escucha)
        self.ruta = os.path.join(self.tmp.name, "mi.escucha")

    def atender(self, metodo, path, **kw):
        h = Manejador(**kw)
        self.b.atender(h, metodo, path, ["http://web.test"])
        return h

    def abrir(self):
        h = self.atender("POST", "/api/boveda/crear", body={"ruta": self.ruta, "clave": "clave-larga-1"})
        self.assertEqual(200, h.resp[0], h.resp)

    def test_usar_valida_la_ruta(self):
        with self.assertRaises(boveda.ErrorBoveda):
            self.b.usar("  ", "x", True)
        self.b.usar(f'"{os.path.join(self.tmp.name, "sin_ext")}"', "clave-larga-1", True)  # añade .escucha
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, "sin_ext.escucha")))
        self.escucha.activar.assert_called_once()
        with open(os.path.join(self.tmp.name, "config.local.json"), encoding="utf-8") as f:
            self.assertNotIn("clave-larga-1", f.read())  # solo la ubicación
        self.b._recordar(self.ruta)  # con un config.local.json previo

    def test_flujo_completo(self):
        self.assertFalse(self.atender("GET", "/api/boveda/bloqueo").resp[1]["abierta"])
        self.abrir()
        self.assertTrue(self.b.abierta())
        carpeta = os.path.join(self.base, "2026-01-01_a")
        os.makedirs(carpeta)
        guardar_sesion(carpeta, {"titulo": "A", "estado": "listo", "inicio": 1})
        # el guardado automático puede adelantarse: lo que importa es que quede 1 sesión guardada
        self.assertGreaterEqual(self.atender("POST", "/api/boveda/guardar").resp[1]["cuantas"], 0)
        self.assertEqual(1, len(self.atender("GET", "/api/boveda").resp[1]["sesiones"]))
        self.assertGreaterEqual(self.atender("POST", "/api/boveda/restaurar").resp[1]["cuantas"], 0)
        self.assertTrue(self.atender("GET", "/api/boveda/bloqueo").resp[1]["abierta"])
        self.b.borrar("2026-01-01_a")
        self.b.borrar_chat("no-existe")
        self.atender("POST", "/api/boveda/cerrar")
        self.assertFalse(self.b.abierta())
        self.escucha.desactivar.assert_called()
        self.assertEqual(400, self.atender("POST", "/api/boveda/guardar").resp[0])  # bloqueada

    def test_origen_y_metodos(self):
        self.assertEqual(403, self.atender("GET", "/api/boveda", headers={"Origin": "http://mala.test"}).resp[0])
        self.assertEqual(403, self.atender("GET", "/api/boveda", headers={"Host": "otro.com"}).resp[0])
        self.assertEqual(200, self.atender("GET", "/api/boveda", headers={"Origin": "http://web.test"}).resp[0])
        self.assertEqual(415, self.atender("POST", "/api/boveda/abrir", headers={"Content-Type": "text/plain"}).resp[0])
        self.assertEqual(404, self.atender("POST", "/api/boveda/nada").resp[0])
        self.assertEqual(404, self.atender("DELETE", "/api/boveda").resp[0])
        self.assertEqual(404, self.atender("GET", "/api/boveda/otra").resp[0])
        self.assertEqual(400, self.atender("POST", "/api/boveda/abrir", body={"ruta": "", "clave": ""}).resp[0])

    def test_error_inesperado_es_500(self):
        with mock.patch.object(self.b, "estado", side_effect=RuntimeError("roto")), \
                mock.patch.object(sys, "stdout", io.StringIO()):
            self.assertEqual(500, self.atender("GET", "/api/boveda").resp[0])

    def test_elegir_archivo(self):
        ok = subprocess.CompletedProcess([], 0, "D:/x.escucha".encode(), b"")
        with mock.patch.object(api_boveda.subprocess, "run", return_value=ok) as run:
            self.assertEqual("D:/x.escucha", self.atender("POST", "/api/boveda/elegir", body={"modo": "crear"}).resp[1]["ruta"])
            self.atender("POST", "/api/boveda/elegir", body={})
        self.assertEqual(["crear", "abrir"], [c.args[0][-1] for c in run.call_args_list])

    def test_descargar_y_recibir(self):
        h = self.atender("GET", "/api/boveda/descargar")
        self.assertEqual(404, h.resp[0])
        self.abrir()
        h = self.atender("GET", "/api/boveda/descargar")
        self.assertEqual(200, h.codigo)
        self.assertEqual(os.path.getsize(self.ruta), len(h.wfile.getvalue()))
        otra = os.path.join(self.tmp.name, "otra.escucha")
        boveda.crear(otra, "otra-clave-larga")
        contenido = open(otra, "rb").read()
        h = self.atender("POST", "/api/boveda/importar", cuerpo=contenido, headers={
            "Content-Type": "application/octet-stream", "X-Clave": "otra-clave-larga", "Content-Length": str(len(contenido))})
        self.assertEqual(200, h.resp[0], h.resp)
        self.assertEqual(415, self.atender("POST", "/api/boveda/importar").resp[0])
        h = self.atender("POST", "/api/boveda/importar", cuerpo=contenido, headers={
            "Content-Type": "application/octet-stream", "X-Clave": "mala", "Content-Length": str(len(contenido))})
        self.assertEqual(400, h.resp[0])
        self.assertEqual([], [f for f in os.listdir(os.path.join(self.tmp.name, "tmp"))])  # sin restos
        self.b.clave = None
        h = self.atender("POST", "/api/boveda/importar", cuerpo=contenido, headers={
            "Content-Type": "application/octet-stream", "Content-Length": str(len(contenido))})
        self.assertEqual(400, h.resp[0])

    def test_guardado_automatico(self):
        class Espera:
            def __init__(s):
                s.n = 0

            def wait(s, t):
                s.n += 1
                if s.n > 3:
                    raise SystemExit

            def clear(s):
                pass

            def set(s):
                pass

        self.b._despertar = Espera()
        with mock.patch.object(self.b, "abierta", side_effect=[False, True, True]), \
                mock.patch.object(self.b, "guardar", side_effect=[RuntimeError("disco lleno"), 0]), \
                mock.patch.object(sys, "stdout", io.StringIO()):
            with self.assertRaises(SystemExit):
                self.b._auto()
        self.assertIn("disco lleno", self.b.ultimo)
        with self.assertRaises(boveda.ErrorBoveda):
            self.b._abierta()


if __name__ == "__main__":
    unittest.main()
