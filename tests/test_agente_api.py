"""API HTTP local del agente (sesiones, config, IA, importar, estáticos, cierre). Sin audio ni IA reales."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import wave
from unittest import mock

import requests

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "agente")]

import agente  # noqa: E402
import api_boveda  # noqa: E402
import captura  # noqa: E402
from nucleo import ia, procesar  # noqa: E402
from nucleo.config import cargar_config, guardar_sesion, leer_sesion  # noqa: E402

PUERTO = 8795
URL = f"http://127.0.0.1:{PUERTO}"
CLAVE = "clave-de-prueba"
SID = "2026-01-05_1000_reunion"
VTT = b"WEBVTT\n\n00:00:03.000 --> 00:00:05.000\n<v Laura>Hola equipo</v>\n"


class ApiAgente(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.join(self.tmp.name, "grabaciones")
        carpeta = os.path.join(self.base, SID)
        os.makedirs(carpeta)
        guardar_sesion(carpeta, {"titulo": "Junta", "modo": "reunion", "inicio": 1.0, "duracion": 9,
                                 "estado": "listo"})
        for nombre, txt in (("notas.md", "## Tareas\n- [ ] algo"), ("secreto.txt", "no"),
                            ("transcripcion.json", json.dumps({"segmentos": [
                                {"ini": 1, "fin": 2, "quien": "Jefe", "texto": "hola"}]}))):
            with open(os.path.join(carpeta, nombre), "w", encoding="utf-8") as f:
                f.write(txt)
        self.dist = os.path.join(self.tmp.name, "dist")
        os.makedirs(os.path.join(self.dist, "assets"))
        for nombre, txt in (("index.html", "<html>spa</html>"), ("assets/app.js", "console.log(1)")):
            with open(os.path.join(self.dist, nombre), "w", encoding="utf-8") as f:
                f.write(txt)

        cfg = cargar_config()
        cfg["general"]["carpeta_salida"] = self.base
        cfg["boveda"] = {}
        self.cfg = cfg

        def recordar(obj, ruta):
            obj.cfg["boveda"] = {"ruta": ruta}

        parches = [mock.patch.object(api_boveda.Boveda, "_recordar", recordar),
                   mock.patch.object(agente.Escucha, "activar", lambda e: setattr(e, "activa", True)),
                   mock.patch.object(agente.Escucha, "desactivar", lambda e: setattr(e, "activa", False)),
                   mock.patch.object(agente, "RAIZ", self.tmp.name),
                   mock.patch.object(agente, "DIST", self.dist),
                   mock.patch.object(agente, "_en_cola", set()),
                   mock.patch.object(agente, "_encolar", lambda sid: self.encoladas.append(sid))]
        self.encoladas: list[str] = []
        for p in parches:
            p.start()
            self.addCleanup(p.stop)
        self.e = agente.Escucha(cfg, "reunion")
        self.srv = agente.servir_api(self.e, cfg, PUERTO, ["http://web.test"])
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.http = requests.Session()
        self.http.trust_env = False

    def pedir(self, metodo, ruta, codigo=200, **kw):
        r = self.http.request(metodo, URL + ruta, timeout=30, **kw)
        self.assertEqual(codigo, r.status_code, r.text)
        return r

    def j(self, metodo, ruta, codigo=200, **kw):
        return self.pedir(metodo, ruta, codigo, **kw).json()

    def abrir_base(self):
        self.j("POST", "/api/boveda/crear", json={"ruta": os.path.join(self.tmp.name, "b.escucha"),
                                                  "clave": CLAVE})

    # ------------------------------------------------------------ bloqueo y CORS
    def test_bloqueado_sin_base_abierta(self):
        self.j("GET", "/api/sesiones", 423)
        self.j("PATCH", f"/api/sesiones/{SID}", 423, json={})
        self.j("DELETE", f"/api/sesiones/{SID}", 423)
        self.j("POST", "/api/config", 423, json={})
        self.assertTrue(self.j("GET", "/api/salud")["ok"])
        self.assertTrue(self.j("GET", "/estado")["bloqueado"])

    def test_cors_solo_para_origenes_permitidos(self):
        r = self.pedir("OPTIONS", "/api/sesiones", 204, headers={"Origin": "http://web.test"})
        self.assertEqual("http://web.test", r.headers["Access-Control-Allow-Origin"])
        r = self.pedir("OPTIONS", "/api/sesiones", 204, headers={"Origin": "http://mala.test"})
        self.assertNotIn("Access-Control-Allow-Origin", r.headers)


    # ------------------------------------------------------------ acceso remoto (Tailscale)
    def test_remoto_sin_token_configurado_se_deniega(self):
        with mock.patch.dict(os.environ, {"ESCUCHA_TOKEN": ""}):
            self.j("GET", "/api/salud", 403, headers={"X-Forwarded-For": "100.1.1.1"})
            self.j("GET", "/api/salud", 403, headers={"Tailscale-User-Login": "yo@x"})

    def test_remoto_exige_token(self):
        tok = "t" * 20
        remoto = {"X-Forwarded-For": "100.1.1.1"}
        with mock.patch.dict(os.environ, {"ESCUCHA_TOKEN": tok}):
            self.j("GET", "/api/salud", 401, headers=remoto)
            self.j("POST", "/detener", 401, headers=remoto, json={})
            self.j("DELETE", f"/api/sesiones/{SID}", 401, headers=remoto)
            self.j("PATCH", f"/api/sesiones/{SID}", 401, headers=remoto, json={})
            self.j("GET", "/api/salud", 401, headers={**remoto, "Authorization": "Bearer mal"})
            self.assertTrue(self.j("GET", "/api/salud", headers={**remoto, "Authorization": f"Bearer {tok}"})["ok"])
            self.assertTrue(self.j("GET", "/api/salud", headers={**remoto, "Cookie": f"escucha_token={tok}"})["ok"])

    def test_remoto_entra_con_token_en_url_y_recibe_cookie(self):
        tok = "t" * 20
        with mock.patch.dict(os.environ, {"ESCUCHA_TOKEN": tok}):
            r = self.pedir("GET", f"/sesiones?token={tok}", 303, headers={"X-Forwarded-For": "1.1.1.1"},
                           allow_redirects=False)
            self.assertEqual("/sesiones", r.headers["Location"])
            self.assertIn("HttpOnly", r.headers["Set-Cookie"])
            self.assertIn(f"escucha_token={tok}", r.headers["Set-Cookie"])
            self.assertNotIn("Secure", r.headers["Set-Cookie"])
            self.assertIn("SameSite=Lax", r.headers["Set-Cookie"])
            # con cookie ya válida, ?token= la renueva igual
            self.pedir("GET", f"/?token={tok}", 303, allow_redirects=False, headers={"X-Forwarded-For": "1.1.1.1"})
            self.http.cookies.clear()
            r = self.pedir("GET", f"/?token={tok}", 303, allow_redirects=False,
                           headers={"X-Forwarded-For": "1.1.1.1", "X-Forwarded-Proto": "https"})
            self.assertIn("Secure", r.headers["Set-Cookie"])
            self.pedir("POST", f"/detener?token={tok}", 401, headers={"X-Forwarded-For": "1.1.1.1"})

    def test_boveda_por_tailscale_con_token(self):
        tok = "t" * 20
        host = "pc.tail1234.ts.net"
        h = {"X-Forwarded-For": "100.1.1.1", "Authorization": f"Bearer {tok}", "Host": host}
        with mock.patch.dict(os.environ, {"ESCUCHA_TOKEN": tok}):
            self.assertIn("abierta", self.j("GET", "/api/boveda/bloqueo", headers=h))
            self.j("GET", "/api/boveda/bloqueo", 200, headers={**h, "Origin": f"https://{host}"})
            self.j("GET", "/api/boveda/bloqueo", 403, headers={**h, "Origin": "https://mala.test"})
        with mock.patch.dict(os.environ, {"ESCUCHA_TOKEN": ""}):
            self.j("GET", "/api/boveda/bloqueo", 403, headers={"Host": host})

    def test_local_directo_no_pide_token(self):
        with mock.patch.dict(os.environ, {"ESCUCHA_TOKEN": "t" * 20}):
            self.assertTrue(self.j("GET", "/api/salud")["ok"])

    def test_token_corto_se_ignora(self):
        with mock.patch.dict(os.environ, {"ESCUCHA_TOKEN": "corto"}):
            self.j("GET", "/api/salud", 403, headers={"X-Forwarded-For": "1.1.1.1"})

    # ------------------------------------------------------------ sesiones
    def test_lista_y_detalle(self):
        self.abrir_base()
        self.assertEqual(SID, self.j("GET", "/api/sesiones")[0]["id"])
        d = self.j("GET", f"/api/sesiones/{SID}")
        self.assertIn("algo", d["notas"])
        self.assertEqual("Jefe", d["segmentos"][0]["quien"])
        self.assertEqual(["Jefe"], d["hablantes"])
        self.j("GET", "/api/sesiones/no-existe", 404)
        self.j("GET", f"/api/sesiones/{SID}/otra/cosa/mas", 404)

    def test_archivos_solo_publicos(self):
        self.abrir_base()
        r = self.pedir("GET", f"/api/sesiones/{SID}/archivos/notas.md")
        self.assertIn("algo", r.text)
        self.assertIn("inline", r.headers["Content-Disposition"])
        self.j("GET", f"/api/sesiones/{SID}/archivos/secreto.txt", 404)
        self.j("GET", f"/api/sesiones/{SID}/archivos/audio.wav", 404)

    def test_editar_titulo_y_modo(self):
        self.abrir_base()
        r = self.j("PATCH", f"/api/sesiones/{SID}", json={"titulo": "Nuevo", "modo": "clase"})
        self.assertEqual(("Nuevo", "clase"), (r["titulo"], r["modo"]))
        self.assertEqual("clase", self.j("PATCH", f"/api/sesiones/{SID}", json={"modo": "x"})["modo"])
        self.j("PATCH", "/api/sesiones/nada", 404, json={})
        self.j("PATCH", f"/api/sesiones/{SID}/mas", 404, json={})
        self.j("PATCH", "/api/otra", 404, json={})

    def test_borrar_exige_confirmacion(self):
        self.abrir_base()
        self.j("DELETE", f"/api/sesiones/{SID}", 400)
        self.assertTrue(os.path.isdir(os.path.join(self.base, SID)))
        self.j("DELETE", "/api/sesiones/nada?confirmar=true", 404)
        self.j("DELETE", "/api/otra", 404)
        self.j("DELETE", f"/api/sesiones/{SID}?confirmar=true")
        self.assertFalse(os.path.exists(os.path.join(self.base, SID)))

    def test_procesar_y_renombrar(self):
        self.abrir_base()
        self.j("POST", f"/api/sesiones/{SID}/procesar", json={})
        self.assertEqual([SID], self.encoladas)
        self.assertEqual("pendiente", leer_sesion(os.path.join(self.base, SID))["estado"])
        llamado = []
        with mock.patch.object(procesar, "renombrar", lambda *a: llamado.append(a)):
            self.j("POST", f"/api/sesiones/{SID}/renombrar", json={"Persona 1": " Ana ", "Persona 2": ""})
            for _ in range(50):
                if llamado:
                    break
                import time
                time.sleep(0.05)
        self.assertEqual({"Persona 1": "Ana"}, llamado[0][1])
        os.remove(os.path.join(self.base, SID, "transcripcion.json"))
        self.j("POST", f"/api/sesiones/{SID}/renombrar", 409, json={"a": "b"})
        self.j("POST", "/api/sesiones/nada/procesar", 404, json={})
        self.j("POST", f"/api/sesiones/{SID}/otra", 404, json={})
        self.j("POST", "/api/inexistente", 404, json={})

    # ------------------------------------------------------------ config y dispositivos
    def test_config_se_lee_y_se_guarda(self):
        self.abrir_base()
        c = self.j("GET", "/api/config")
        self.assertEqual({"ia", "transcripcion", "general", "audio"}, set(c))
        with mock.patch.object(captura, "reiniciar_audio") as reiniciar:
            self.j("POST", "/api/config", json={"audio": {"microfono": "webcam"}, "ia": {"modelo": "m"},
                                                "otra": {"x": 1}})
        reiniciar.assert_called_once()
        local = os.path.join(self.tmp.name, "config.local.json")
        with open(local, encoding="utf-8") as f:
            guardado = json.load(f)
        self.assertEqual("webcam", guardado["audio"]["microfono"])
        self.assertNotIn("otra", guardado)
        # un archivo previo roto no impide guardar
        with open(local, "w", encoding="utf-8") as f:
            f.write("{roto")
        self.j("POST", "/api/config", json={"general": {"idioma": "en"}})
        self.assertEqual("en", self.cfg["general"]["idioma"])

    def test_dispositivos(self):
        self.abrir_base()
        with mock.patch.object(captura, "obtener_lista_dispositivos", return_value={"mics": []}), \
                mock.patch.object(captura, "probar_dispositivo", return_value={"nivel": "BIEN"}) as probar:
            self.assertEqual({"mics": []}, self.j("GET", "/api/dispositivos"))
            self.assertEqual("BIEN", self.j("POST", "/api/dispositivos/probar",
                                            json={"tipo": "sistema", "nombre": "x", "segundos": 99})["nivel"])
        probar.assert_called_once_with("sistema", "x", 5)

    # ------------------------------------------------------------ IA
    def test_ajustes_de_ia(self):
        self.abrir_base()
        self.j("POST", "/api/ia/probar", 415, data="x=1")
        with mock.patch.object(ia, "listar_modelos", return_value=["a", "b"]), \
                mock.patch.object(ia, "probar", return_value={"ok": True}):
            self.assertEqual(["a", "b"], self.j("POST", "/api/ia/modelos",
                                                json={"base_url": "http://x", "llave": "k"})["modelos"])
            self.assertTrue(self.j("POST", "/api/ia/probar", json={"modelo": "m"})["ok"])
        with mock.patch.object(ia, "listar_modelos", side_effect=ia.ErrorIA("sin servidor")):
            r = self.j("POST", "/api/ia/modelos", json={})
        self.assertFalse(r["ok"])
        self.assertEqual("sin servidor", r["mensaje"])
        self.j("POST", "/api/ia/llave", 400, json={"nombre": "no valido!", "llave": "k"})
        r = self.j("POST", "/api/ia/llave", json={"nombre": "MI_LLAVE_PRUEBA", "llave": "secreto"})
        self.assertTrue(r["llave_guardada"])
        os.environ.pop("MI_LLAVE_PRUEBA", None)

    # ------------------------------------------------------------ grabar
    def test_iniciar_detener_y_modo(self):
        self.abrir_base()
        self.assertFalse(self.j("POST", "/iniciar", json={"minutos_atras": 1})["ok"])  # sin fuentes
        self.assertFalse(self.j("POST", "/detener", json={})["ok"])
        self.assertEqual("clase", self.j("POST", "/modo", json={"modo": "clase"})["modo"])
        self.assertEqual("clase", self.j("POST", "/modo", json={"modo": "raro"})["modo"])
        self.j("POST", "/iniciar", 415, data="x")
        self.j("POST", "/otra", 404, json={})
        self.pedir("POST", "/iniciar", 200, data="no es json", headers={"Content-Type": "application/json"})

    # ------------------------------------------------------------ estáticos
    def test_frontend_estatico(self):
        self.assertIn("spa", self.pedir("GET", "/").text)
        self.assertIn("console", self.pedir("GET", "/assets/app.js").text)
        self.assertIn("spa", self.pedir("GET", "/sesiones/lo-que-sea").text)  # SPA
        self.j("GET", "/%2e%2e/%2e%2e/config.toml", 404)
        with mock.patch.object(agente, "DIST", os.path.join(self.tmp.name, "no-hay")):
            self.j("GET", "/", 404)
        os.remove(os.path.join(self.dist, "index.html"))
        self.j("GET", "/ruta/sin/archivo", 404)

    # ------------------------------------------------------------ cierre
    def test_salir(self):
        self.pedir("POST", "/api/salir", 403, json={}, headers={"Origin": "http://mala.test"})
        self.pedir("POST", "/api/salir", 415, data="x")
        self.assertFalse(self.srv.salir.is_set())
        self.pedir("POST", "/api/salir", 200, json={})
        self.assertTrue(self.srv.salir.is_set())

    # ------------------------------------------------------------ importar
    def subir(self, nombre, datos, codigo=200, **campos):
        return self.j("POST", "/api/importar", codigo, files={"archivo": (nombre, datos)}, data=campos)

    def test_importar_teams(self):
        self.abrir_base()
        r = self.subir("reunion.vtt", VTT, modo="reunion")
        self.assertEqual("reunion", r["modo"])
        self.assertEqual([r["id"]], self.encoladas)
        self.assertIn("error", self.subir("malo.vtt", b"esto no es vtt", 400))

    def test_importar_validaciones(self):
        self.abrir_base()
        self.j("POST", "/api/importar", 400, json={})
        self.j("POST", "/api/importar", 400, data={"modo": "clase"}, files={"otro": ("a.txt", b"x")})

    def test_importar_rechaza_archivos_demasiado_grandes(self):
        self.abrir_base()
        with mock.patch.object(agente, "MAXIMO_IMPORTAR", 10):
            self.assertIn("máximo", self.subir("grande.mp3", b"x" * 100, 413)["error"])
        self.assertEqual([], self.encoladas)

    def _ffmpeg_falso(self, codigo=0):
        def correr(args, **kw):
            if codigo == 0:
                with wave.open(args[-1], "wb") as w:
                    w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
                    w.writeframes(b"\0\0" * 32000)
            return subprocess.CompletedProcess(args, codigo, "", "mal archivo")
        return mock.patch.object(agente.subprocess, "run", correr)

    def test_importar_audio(self):
        self.abrir_base()
        with mock.patch.object(agente.shutil, "which", return_value="ffmpeg"), self._ffmpeg_falso():
            a = self.subir("clase.mp3", b"datos", modo="inventado")
            v = self.subir("video.mp4", b"datos", modo="reunion")
        self.assertEqual(("clase", 2.0, "pendiente"), (a["modo"], a["duracion"], a["estado"]))
        self.assertIn("grabacion.mp4", v["archivos"])
        self.assertEqual(2, len(self.encoladas))

    def test_importar_audio_con_errores(self):
        self.abrir_base()
        with mock.patch.object(agente.shutil, "which", return_value=None):
            self.assertIn("ffmpeg", self.subir("a.mp3", b"x", 400)["error"])
        with mock.patch.object(agente.shutil, "which", return_value="ffmpeg"), self._ffmpeg_falso(1):
            self.assertIn("No pude leer", self.subir("a.mp3", b"x", 400)["error"])


if __name__ == "__main__":
    unittest.main()
