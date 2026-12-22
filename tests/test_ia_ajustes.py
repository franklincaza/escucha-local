"""Configurar la IA desde la web: llave, modelos y prueba de conexión (con un proveedor falso, sin internet)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import requests

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "agente")]

import agente  # noqa: E402
import api_boveda  # noqa: E402
import comandos  # noqa: E402
import ia_ajustes  # noqa: E402
from nucleo import ia  # noqa: E402
from nucleo.config import cargar_config  # noqa: E402

PUERTO, PUERTO_IA = 8796, 8797
URL = f"http://127.0.0.1:{PUERTO}"
LLAVE = "sk-prueba-123"


class ProveedorFalso(BaseHTTPRequestHandler):
    """Imita /v1/models y /v1/chat/completions; con exige_llave pide Authorization."""
    exige_llave = False
    cabeceras: dict = {}

    def log_message(self, *a):  # silencio
        pass

    def _responder(self, cod, datos):
        cuerpo = json.dumps(datos).encode()
        self.send_response(cod)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _autorizado(self):
        if self.exige_llave and self.headers.get("Authorization") != f"Bearer {LLAVE}":
            self._responder(401, {"error": "llave"})
            return False
        return True

    def do_GET(self):  # noqa: N802
        ProveedorFalso.cabeceras = dict(self.headers)
        if self._autorizado():
            self._responder(200, {"data": [{"id": "llama3.1:8b"}, {"id": "nomic-embed-text"}, {"id": "qwen2.5:7b"}]})

    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self._autorizado():
            self._responder(200, {"choices": [{"message": {"content": "listo"}}]})


def servir_proveedor(exige_llave: bool) -> ThreadingHTTPServer:
    clase = type("P", (ProveedorFalso,), {"exige_llave": exige_llave})
    srv = ThreadingHTTPServer(("127.0.0.1", PUERTO_IA), clase)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class IAAjustesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        cfg = cargar_config()
        cfg["general"]["carpeta_salida"] = os.path.join(self.tmp.name, "grabaciones")
        os.makedirs(cfg["general"]["carpeta_salida"])
        cfg["boveda"] = {}
        cfg["ia"].update(proveedor="openai_compatible", base_url=f"http://127.0.0.1:{PUERTO_IA}/v1",
                         api_key_env="", modelo="")
        self.cfg = cfg
        parches = [mock.patch.object(api_boveda.Boveda, "_recordar", lambda o, r: None),
                   mock.patch.object(agente.Escucha, "activar", lambda e: setattr(e, "activa", True)),
                   mock.patch.object(agente.Escucha, "desactivar", lambda e: setattr(e, "activa", False)),
                   mock.patch.object(agente, "RAIZ", self.tmp.name),  # el .env de prueba, no el real
                   mock.patch.dict(os.environ, {"ESCUCHA_URL": URL}),
                   mock.patch.object(api_boveda.Boveda, "abierta", lambda o: True)]
        for p in parches:
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("LLAVE_DE_PRUEBA", None)
        self.e = agente.Escucha(cfg, "reunion")
        self.srv = agente.servir_api(self.e, cfg, PUERTO, [])
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.http = requests.Session()
        self.http.trust_env = False

    def proveedor(self, exige_llave: bool):
        srv = servir_proveedor(exige_llave)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

    def post(self, ruta, datos, codigo=200):
        r = self.http.post(URL + ruta, json=datos, timeout=30)
        self.assertEqual(codigo, r.status_code, r.text)
        return r.json()

    # ---------------- modelos y prueba ----------------
    def test_lista_modelos_sin_embeddings(self):
        self.proveedor(False)
        r = self.post("/api/ia/modelos", {})
        self.assertEqual(["llama3.1:8b", "qwen2.5:7b"], r["modelos"])

    def test_probar_responde_y_no_guarda_el_modelo_automatico(self):
        self.proveedor(False)
        r = self.post("/api/ia/probar", {})
        self.assertTrue(r["ok"], r)
        self.assertEqual("llama3.1:8b", r["modelo"])
        self.assertEqual("", self.cfg["ia"]["modelo"])

    def test_servidor_apagado_explica_que_pasa(self):
        r = self.post("/api/ia/probar", {})
        self.assertFalse(r["ok"])
        self.assertIn("Ollama", r["mensaje"])
        self.assertFalse(self.post("/api/ia/modelos", {})["ok"])

    def test_llave_escrita_en_pantalla_se_prueba_sin_guardarla(self):
        self.proveedor(True)
        con = {"api_key_env": "LLAVE_DE_PRUEBA"}
        self.assertIn("rechazada", self.post("/api/ia/probar", con)["mensaje"])  # local sin llave: la prueba la pide
        self.assertIn("rechazada", self.post("/api/ia/probar", {**con, "llave": "mala"})["mensaje"])
        r = self.post("/api/ia/probar", {**con, "llave": LLAVE})
        self.assertTrue(r["ok"], r)
        self.assertNotIn("LLAVE_DE_PRUEBA", os.environ)
        self.assertEqual(["llama3.1:8b", "qwen2.5:7b"],
                         self.post("/api/ia/modelos", {**con, "llave": LLAVE})["modelos"])

    def test_litellm_local_funciona_sin_llave(self):
        self.proveedor(False)
        r = self.post("/api/ia/modelos", {"api_key_env": "LITELLM_API_KEY"})  # no hay llave guardada
        self.assertTrue(r["ok"], r)
        self.assertNotIn("Authorization", ProveedorFalso.cabeceras)
        self.assertTrue(self.post("/api/ia/probar", {"api_key_env": "LITELLM_API_KEY"})["ok"])

    def test_litellm_con_master_key_la_envia_como_bearer(self):
        self.proveedor(True)
        r = self.post("/api/ia/modelos", {"api_key_env": "LITELLM_API_KEY", "llave": LLAVE})
        self.assertTrue(r["ok"], r)
        self.assertEqual(f"Bearer {LLAVE}", ProveedorFalso.cabeceras["Authorization"])

    def test_azure_pide_url_y_despliegue_y_envia_api_key(self):
        azure = {"proveedor": "openai_compatible", "api_key_env": "AZURE_OPENAI_API_KEY", "base_url": ""}
        self.assertIn("URL", self.post("/api/ia/probar", azure)["mensaje"])
        self.assertIn("URL", self.post("/api/ia/modelos", azure)["mensaje"])
        azure["base_url"] = "https://mi-recurso.openai.azure.com/openai/v1"
        self.assertIn("despliegue", self.post("/api/ia/probar", azure)["mensaje"])
        # sin llave y con una URL que no es local, se pide la llave
        self.assertIn("Falta la llave", self.post("/api/ia/probar", {**azure, "modelo": "mi-gpt"})["mensaje"])
        self.assertEqual({"Authorization": f"Bearer {LLAVE}", "api-key": LLAVE},
                         {k: v for k, v in ia._cabeceras_openai({**self.cfg["ia"], **azure, "_llave": LLAVE}).items()
                          if k in ("Authorization", "api-key")})

    def test_sin_ia_no_llama_a_nadie(self):
        r = self.post("/api/ia/probar", {"proveedor": "ninguno"})
        self.assertTrue(r["ok"])

    def test_claude_sin_modelo_pide_elegir_uno(self):
        r = self.post("/api/ia/probar", {"proveedor": "anthropic", "base_url": "http://127.0.0.1:9", "modelo": ""})
        self.assertFalse(r["ok"])
        self.assertIn("modelo", r["mensaje"])

    # ---------------- llave ----------------
    def test_guardar_llave_la_escribe_en_env_y_nunca_la_devuelve(self):
        self.proveedor(True)
        self.cfg["ia"]["api_key_env"] = "LLAVE_DE_PRUEBA"
        ruta = os.path.join(self.tmp.name, ".env")
        with open(ruta, "w", encoding="utf-8") as f:
            f.write("# mis llaves\nHF_TOKEN=hf_abc\nLLAVE_DE_PRUEBA=vieja\n")
        self.assertFalse(self.http.get(URL + "/api/config").json()["ia"]["llave_guardada"])
        self.assertTrue(self.post("/api/ia/llave", {"nombre": "LLAVE_DE_PRUEBA", "llave": LLAVE})["llave_guardada"])
        with open(ruta, encoding="utf-8") as f:
            self.assertEqual(f"# mis llaves\nHF_TOKEN=hf_abc\nLLAVE_DE_PRUEBA={LLAVE}\n", f.read())
        texto = self.http.get(URL + "/api/config").text
        self.assertTrue(json.loads(texto)["ia"]["llave_guardada"])
        self.assertNotIn(LLAVE, texto)
        self.assertTrue(self.post("/api/ia/probar", {"api_key_env": "LLAVE_DE_PRUEBA"})["ok"])  # usa la guardada
        self.assertFalse(self.post("/api/ia/llave", {"nombre": "LLAVE_DE_PRUEBA", "llave": ""})["llave_guardada"])
        with open(ruta, encoding="utf-8") as f:
            self.assertEqual("# mis llaves\nHF_TOKEN=hf_abc\n", f.read())

    def test_llave_invalida_se_rechaza(self):
        self.post("/api/ia/llave", {"nombre": "minuscula", "llave": "x"}, 400)
        self.post("/api/ia/llave", {"nombre": "OK_KEY", "llave": "con espacio"}, 400)
        self.post("/api/ia/llave", {"nombre": "OK_KEY", "llave": "a\nHF_TOKEN=robado"}, 400)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, ".env")))

    def test_otra_web_no_puede_tocar_la_llave(self):
        r = self.http.post(URL + "/api/ia/llave", data="nombre=A_KEY&llave=x",
                           headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=30)
        self.assertEqual(415, r.status_code)

    # ---------------- consola ----------------
    def test_consola_probar_modelos_y_llave(self):
        self.proveedor(True)
        self.cfg["ia"]["api_key_env"] = "LLAVE_DE_PRUEBA"
        c = comandos.Comandos(self.e, PUERTO, self.cfg["general"]["carpeta_salida"])
        c.api = lambda m, ruta, datos=None, **kw: self.http.request(m, URL + ruta, json=datos, timeout=30).json()
        with self.assertRaises(comandos.ErrorComando):
            c.cmd_ia(["probar"])
        c.cmd_ia(["llave", LLAVE])
        c.cmd_ia(["probar"])
        c.cmd_ia(["modelos"])


class EscribirEnvTest(unittest.TestCase):
    def test_crea_el_archivo_y_conserva_el_resto(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ):
            ruta = os.path.join(d, ".env")
            ia_ajustes.guardar_llave(ruta, "A_KEY", "uno")
            ia_ajustes.guardar_llave(ruta, "B_KEY", "dos")
            ia_ajustes.guardar_llave(ruta, "A_KEY", "tres")
            with open(ruta, encoding="utf-8") as f:
                self.assertEqual("A_KEY=tres\nB_KEY=dos\n", f.read())
            self.assertEqual("tres", os.environ["A_KEY"])

    def test_ia_key_override_tiene_prioridad(self):
        self.assertEqual("x", ia._key({"api_key_env": "NO_EXISTE_XYZ", "_llave": "x"}))


if __name__ == "__main__":
    unittest.main()
