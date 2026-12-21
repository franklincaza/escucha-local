"""Chat con historial, servidor MCP, cierre e ícono. Sin audio, sin IA real ni datos del usuario."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import requests

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "agente")]

import agente  # noqa: E402
import api_boveda  # noqa: E402
import comandos  # noqa: E402
import lanzador  # noqa: E402
import mcp_registro  # noqa: E402
import mcp_servidor  # noqa: E402
from nucleo import boveda, chat, ia  # noqa: E402
from nucleo.config import cargar_config, guardar_sesion  # noqa: E402

PUERTO = 8794
URL = f"http://127.0.0.1:{PUERTO}"
CLAVE = "clave-de-prueba"
SID = "2026-01-05_1000_reunion"


def ia_falsa(cfg, sistema, mensajes, timeout=600):
    ia_falsa.visto = (sistema, mensajes)
    return f"respuesta {len(mensajes)}"


class ChatMcpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.join(self.tmp.name, "grabaciones")
        carpeta = os.path.join(self.base, SID)
        os.makedirs(carpeta)
        guardar_sesion(carpeta, {"titulo": "Junta de ventas", "modo": "reunion", "inicio": 1.0,
                                 "inicio_legible": "2026-01-05 10:00", "duracion": 90, "estado": "listo"})
        self._escribir(carpeta, "notas.md", "## Tareas\n- [ ] Enviar el informe (Jefe, [00:05])\n- [x] Hecha\n")
        self._escribir(carpeta, "transcripcion.md", "**[00:05] Jefe:** envía el informe de ventas")
        self._escribir(carpeta, "transcripcion.json", json.dumps(
            {"segmentos": [{"ini": 5, "fin": 8, "quien": "Jefe", "texto": "Envía el informe de ventas"}]}))

        cfg = cargar_config()
        cfg["general"]["carpeta_salida"] = self.base
        cfg["boveda"] = {}
        cfg["ia"].update(proveedor="openai_compatible", modelo="falso")

        def recordar(obj, ruta):  # sin tocar el config.local.json real
            obj.cfg["boveda"] = {"ruta": ruta}

        parches = [mock.patch.object(api_boveda.Boveda, "_recordar", recordar),
                   mock.patch.object(agente.Escucha, "activar", lambda e: setattr(e, "activa", True)),
                   mock.patch.object(agente.Escucha, "desactivar", lambda e: setattr(e, "activa", False)),
                   mock.patch.object(ia, "conversar", ia_falsa),
                   mock.patch.dict(os.environ, {"ESCUCHA_URL": URL})]
        for p in parches:
            p.start()
            self.addCleanup(p.stop)
        self.e = agente.Escucha(cfg, "reunion")
        self.srv = agente.servir_api(self.e, cfg, PUERTO, [])
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.bov = os.path.join(self.tmp.name, "prueba.escucha")
        self.http = requests.Session()
        self.http.trust_env = False

    @staticmethod
    def _escribir(carpeta, nombre, texto):
        with open(os.path.join(carpeta, nombre), "w", encoding="utf-8") as f:
            f.write(texto)

    def pedir(self, metodo, ruta, codigo=200, **kw):
        r = self.http.request(metodo, URL + ruta, timeout=30, **kw)
        self.assertEqual(codigo, r.status_code, r.text)
        return r.json()

    def abrir_base(self):
        self.pedir("POST", "/api/boveda/crear", json={"ruta": self.bov, "clave": CLAVE})

    # ---------------- chat ----------------
    def test_bloqueado_no_muestra_chats(self):
        self.pedir("GET", "/api/chats", 423)
        self.pedir("POST", "/api/chats", 423, json={"texto": "hola"})

    def test_conversacion_con_historial(self):
        self.abrir_base()
        c = self.pedir("POST", "/api/chats", json={"texto": "¿Qué me pidieron?", "sesion": SID})
        self.assertIn("informe de ventas", ia_falsa.visto[0])
        c = self.pedir("POST", f"/api/chats/{c['id']}", json={"texto": "¿Y para cuándo?"})
        self.assertEqual(["user", "assistant", "user"], [m["role"] for m in ia_falsa.visto[1]])
        self.assertEqual(4, len(c["mensajes"]))
        self.pedir("PATCH", f"/api/chats/{c['id']}", json={"titulo": "Informe"})
        self.assertEqual("Informe", self.pedir("GET", "/api/chats?sesion=" + SID)[0]["titulo"])
        self.assertEqual(1, len(self.pedir("GET", "/api/chats?q=cuando")))
        self.assertEqual([], self.pedir("GET", "/api/chats?q=zzz"))
        self.pedir("DELETE", f"/api/chats/{c['id']}")
        self.assertEqual([], self.pedir("GET", "/api/chats"))
        self.pedir("GET", f"/api/chats/{c['id']}", 404)

    def test_chat_general_usa_las_sesiones(self):
        self.abrir_base()
        c = self.pedir("POST", "/api/chats", json={"texto": "¿qué pasó con las ventas?"})
        self.assertIsNone(c["sesion"])
        self.assertIn("Junta de ventas", ia_falsa.visto[0])

    def test_fallo_de_la_ia_no_guarda_nada(self):
        self.abrir_base()
        with mock.patch.object(ia, "conversar", side_effect=requests.ConnectionError()):
            r = self.pedir("POST", "/api/chats", 502, json={"texto": "hola"})
        self.assertIn("Ollama", r["error"])
        self.assertEqual([], self.pedir("GET", "/api/chats"))

    def test_rechaza_id_raro_y_formulario(self):
        self.abrir_base()
        self.pedir("GET", "/api/chats/..%2F..%2Fconfig", 404)
        self.pedir("POST", "/api/chats", 415, data="texto=hola")
        self.pedir("POST", "/api/chats", 404, json={"texto": "hola", "sesion": "../.."})

    def test_la_boveda_guarda_y_restaura_chats(self):
        self.abrir_base()
        c = self.pedir("POST", "/api/chats", json={"texto": "hola", "sesion": SID})
        g = self.pedir("POST", "/api/chats", json={"texto": "general"})
        self.pedir("POST", "/api/boveda/guardar", json={})
        otra = os.path.join(self.tmp.name, "otro_pc")
        os.makedirs(otra)
        boveda.restaurar(self.bov, CLAVE, otra)
        self.assertEqual({c["id"], g["id"]}, {x["id"] for x in chat.listar(otra)})

        self.pedir("DELETE", f"/api/chats/{g['id']}")  # borrado: no debe volver
        self.pedir("DELETE", f"/api/sesiones/{SID}?confirmar=true")  # y la sesión arrastra el suyo
        self.assertEqual([], chat.listar(self.base))
        boveda.restaurar(self.bov, CLAVE, self.base)
        self.assertEqual([], chat.listar(self.base))

    def test_consola(self):
        self.abrir_base()
        c = comandos.Comandos(self.e, PUERTO, self.base)

        def correr(linea, respuestas=()):
            salida = io.StringIO()
            with mock.patch.object(sys, "stdout", salida), mock.patch("builtins.input", side_effect=respuestas):
                self.assertTrue(c.ejecutar(linea))
            return salida.getvalue()

        self.assertIn("respuesta 1", correr(f"preguntar {SID} hola"))
        self.assertIn("respuesta 3", correr("chat 1 otra"))
        self.assertIn("hola", correr("chat"))
        correr("chat titulo 1 Mi charla")
        self.assertIn("Mi charla", correr("chat"))
        correr("chat borrar 1", ("borrar",))
        self.assertEqual([], chat.listar(self.base))

    # ---------------- MCP ----------------
    def mcp(self, herramienta, **argumentos):
        r = mcp_servidor.atender({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                  "params": {"name": herramienta, "arguments": argumentos}})["result"]
        return r["content"][0]["text"], r.get("structuredContent"), r.get("isError", False)

    def test_mcp_respeta_el_bloqueo(self):
        texto, _, error = self.mcp("buscar_sesiones")
        self.assertTrue(error)
        self.assertIn("bloqueada", texto)

    def test_mcp_consultas(self):
        self.abrir_base()
        self.assertEqual(SID, self.mcp("buscar_sesiones", texto="ventas")[1]["sesiones"][0]["id"])
        self.assertIn("Enviar el informe", self.mcp("ver_sesion", id=SID)[0])
        self.assertIn("[00:05] Jefe", self.mcp("ver_transcripcion", id=SID)[0])
        self.assertIn(SID, self.mcp("buscar_en_transcripciones", texto="envia el INFORME")[0])
        grupos = self.mcp("tareas_pendientes")[1]["grupos"]
        self.assertEqual(["Enviar el informe (Jefe, [00:05])"], grupos[0]["tareas"])
        self.assertEqual("opciones", self.mcp("preguntar_con_botones", pregunta="¿Cuál?",
                                              opciones=["A", "B"])[1]["tipo"])
        self.assertTrue(self.mcp("ver_sesion", id="no-existe")[2])
        self.assertTrue(self.mcp("ver_sesion")[2])

    def test_mcp_protocolo_por_stdio(self):
        self.abrir_base()
        pedidos = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                   {"method": "notifications/initialized"},
                   {"id": 2, "method": "tools/list"},
                   {"id": 3, "method": "resources/read", "params": {"uri": mcp_servidor.PANEL}},
                   {"id": 4, "method": "tools/call", "params": {"name": "buscar_sesiones"}},
                   {"id": 5, "method": "no/existe"}]
        entrada = "".join(json.dumps({"jsonrpc": "2.0", **p}) + "\n" for p in pedidos)
        r = subprocess.run([sys.executable, mcp_registro.SERVIDOR], input=entrada.encode(),
                           capture_output=True, timeout=60)
        salida = {m["id"]: m for m in map(json.loads, r.stdout.decode().splitlines())}
        self.assertEqual([1, 2, 3, 4, 5], sorted(salida))
        self.assertEqual("2025-06-18", salida[1]["result"]["protocolVersion"])
        paneles = [t["name"] for t in salida[2]["result"]["tools"] if "_meta" in t]
        self.assertEqual(["buscar_sesiones", "tareas_pendientes", "preguntar_con_botones"], paneles)
        self.assertEqual("text/html;profile=mcp-app", salida[3]["result"]["contents"][0]["mimeType"])
        self.assertIn("Junta de ventas", salida[4]["result"]["content"][0]["text"])
        self.assertEqual(-32601, salida[5]["error"]["code"])

    def test_registro_no_pisa_otros_servidores(self):
        ruta = os.path.join(self.tmp.name, "claude_desktop_config.json")
        self._escribir(self.tmp.name, "claude_desktop_config.json", '{"mcpServers": {"otro": {}}, "x": 1}')
        with mock.patch.object(mcp_registro, "destinos", lambda: [("Claude", ruta, "mcpServers")]):
            self.assertFalse(mcp_registro.registrado())
            self.assertTrue(mcp_registro.registrar())
            self.assertTrue(mcp_registro.registrado())
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
        self.assertEqual({"otro", "escucha-local"}, set(datos["mcpServers"]))
        self.assertEqual(1, datos["x"])

    # ---------------- cierre e ícono ----------------
    def test_cierre_desde_el_icono(self):
        self.pedir("POST", "/api/salir", 415, data="x")
        self.pedir("POST", "/api/salir", 403, json={}, headers={"Origin": "http://otra.web"})
        self.assertFalse(self.srv.salir.is_set())
        self.assertTrue(lanzador.vivo(URL))
        lanzador.pedir_cierre(URL)  # funciona aunque la base esté bloqueada
        self.assertTrue(self.srv.salir.wait(5))

    @unittest.skipUnless(sys.platform == "win32", "solo Windows")
    def test_crea_el_acceso_directo(self):
        destino = lanzador.crear_acceso(self.tmp.name)  # en una carpeta temporal, no en el escritorio
        self.assertTrue(os.path.isfile(destino))


if __name__ == "__main__":
    unittest.main()
