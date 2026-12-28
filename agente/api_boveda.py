"""Rutas /api/boveda del agente. La contraseña se queda en memoria: al reiniciar hay que desbloquear."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.parse

import acceso
from nucleo import boveda
from nucleo.config import RAIZ

CADA_SEG = 60  # cada cuánto se guardan solas las sesiones nuevas o modificadas

_DIALOGO = """
import sys, tkinter as tk
from tkinter import filedialog
r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)
f = filedialog.asksaveasfilename if sys.argv[1] == 'crear' else filedialog.askopenfilename
o = {'confirmoverwrite': False} if sys.argv[1] == 'crear' else {}
sys.stdout.buffer.write((f(parent=r, title='Base de datos de Escucha Local', defaultextension='.escucha',
    filetypes=[('Escucha Local', '*.escucha'), ('Todos', '*.*')], **o) or '').encode('utf-8'))
"""


class Boveda:
    def __init__(self, cfg: dict, escucha):
        self.cfg = cfg
        self.escucha = escucha  # solo captura mientras la base esté abierta
        self.base = cfg["general"]["carpeta_salida"]
        self.clave: str | None = None
        self.ultimo = ""  # resultado del último guardado, para la interfaz
        self._despertar = threading.Event()
        threading.Thread(target=self._auto, daemon=True).start()

    def ruta(self) -> str:
        r = (self.cfg.get("boveda", {}).get("ruta") or "").strip()
        return os.path.normpath(os.path.join(RAIZ, os.path.expanduser(r))) if r else ""

    def abierta(self) -> bool:
        return self.clave is not None and os.path.isfile(self.ruta())

    def estado(self) -> dict:
        ruta = self.ruta()
        existe = bool(ruta) and os.path.isfile(ruta)
        abierta = self.abierta()
        sesiones = boveda.listar(ruta, self.clave) if abierta else []
        for s in sesiones:
            s["local"] = os.path.isdir(os.path.join(self.base, s["id"]))
        return {"ruta": ruta, "existe": existe, "abierta": abierta, "sesiones": sesiones,
                "tam": os.path.getsize(ruta) if existe else 0, "ultimo": self.ultimo}

    def _recordar(self, ruta: str):
        """Guarda solo la UBICACIÓN en config.local.json (nunca la contraseña)."""
        local = os.path.join(RAIZ, "config.local.json")
        datos = {}
        if os.path.isfile(local):
            with open(local, encoding="utf-8") as f:
                datos = json.load(f)
        datos.setdefault("boveda", {})["ruta"] = ruta
        with open(local + ".tmp", "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=2)
        os.replace(local + ".tmp", local)
        self.cfg.setdefault("boveda", {})["ruta"] = ruta

    def usar(self, ruta: str, clave: str, crear: bool):
        ruta = ruta.strip().strip('"')
        if not ruta:
            raise boveda.ErrorBoveda("Indica dónde está (o dónde crear) el archivo.")
        if not ruta.lower().endswith(boveda.EXTENSION):
            ruta += boveda.EXTENSION
        completa = os.path.normpath(os.path.join(RAIZ, os.path.expanduser(ruta)))
        (boveda.crear if crear else boveda.comprobar)(completa, clave)
        self._recordar(completa)
        self.clave = clave
        self.ultimo = ""
        boveda.restaurar(completa, clave, self.base)  # como KeePass: al abrir, todo está ahí
        self.escucha.activar()
        self._despertar.set()

    def cerrar(self):
        """Bloquear: detiene la captura, guarda lo pendiente y olvida la contraseña."""
        self.escucha.desactivar()
        if self.abierta():
            self.guardar()
        self.clave = None

    def borrar(self, sid: str):
        boveda.borrar(self.ruta(), self._abierta(), sid)

    def borrar_chat(self, chat_id: str):
        boveda.borrar_chat(self.ruta(), self._abierta(), chat_id)

    def _abierta(self) -> str:
        if not self.abierta():
            raise boveda.ErrorBoveda("Primero abre la base de datos con tu contraseña.")
        return self.clave

    def guardar(self) -> int:
        n = boveda.guardar(self.ruta(), self._abierta(), self.base)
        if n:
            self.ultimo = f"{n} sesión(es) guardada(s)"
        return n

    def _auto(self):
        while True:
            self._despertar.wait(CADA_SEG)
            self._despertar.clear()
            if not self.abierta():
                continue
            try:
                self.guardar()
            except Exception as e:  # noqa: BLE001
                self.ultimo = f"No se pudo guardar: {e}"
                print(f"[aviso] Bóveda: {e}")

    def importar(self, temporal: str, clave: str) -> int:
        """Trae las sesiones de otro archivo .escucha; las locales no se tocan."""
        self._abierta()
        boveda.comprobar(temporal, clave)
        n = boveda.restaurar(temporal, clave, self.base)
        self._despertar.set()
        return n

    # ---------------- HTTP ----------------
    def atender(self, h, metodo: str, path: str, origenes: list[str]):
        """Responde una petición /api/boveda... usando el manejador HTTP `h`."""
        puerto = h.server.server_address[1]
        propios = [f"http://127.0.0.1:{puerto}", f"http://localhost:{puerto}"]
        origen = h.headers.get("Origin")
        host = (h.headers.get("Host") or "").split(":")[0]
        # otras webs abiertas en el navegador no deben poder tocar el historial
        if acceso.es_remota(h.headers) and acceso.token_configurado():
            # Llegó por Tailscale y ya pasó la verificación del token: el Host es el nombre .ts.net.
            # Solo se acepta un Origin que sea esa misma web.
            completo = h.headers.get("Host") or ""
            if origen and origen not in (f"https://{completo}", f"http://{completo}"):
                return h._json(403, {"error": "origen no permitido"})
        elif host not in ("127.0.0.1", "localhost") or (origen and origen not in [*origenes, *propios]):
            return h._json(403, {"error": "origen no permitido"})
        accion = path[len("/api/boveda"):].strip("/")
        try:
            if metodo == "GET" and accion == "":
                return h._json(200, self.estado())
            if metodo == "GET" and accion == "bloqueo":  # consulta ligera, sin descifrar
                return h._json(200, {"abierta": self.abierta(), "existe": os.path.isfile(self.ruta()),
                                     "ruta": self.ruta()})
            if metodo == "GET" and accion == "descargar":
                return self._descargar(h)
            if metodo == "POST" and accion == "importar":
                return self._recibir(h)
            if metodo == "POST":
                if "application/json" not in (h.headers.get("Content-Type") or ""):
                    return h._json(415, {"error": "se requiere Content-Type: application/json"})
                b = h._body()
                extra = {}
                if accion in ("crear", "abrir"):
                    self.usar(str(b.get("ruta", "")), str(b.get("clave", "")), accion == "crear")
                elif accion == "cerrar":
                    self.cerrar()
                elif accion == "guardar":
                    extra["cuantas"] = self.guardar()
                elif accion == "restaurar":
                    extra["cuantas"] = boveda.restaurar(self.ruta(), self._abierta(), self.base)
                elif accion == "elegir":
                    modo = "crear" if b.get("modo") == "crear" else "abrir"
                    r = subprocess.run([sys.executable, "-c", _DIALOGO, modo], capture_output=True, timeout=600)
                    return h._json(200, {"ruta": r.stdout.decode("utf-8", "replace")})
                else:
                    return h._json(404, {"error": "no existe"})
                return h._json(200, {**self.estado(), **extra})
            return h._json(404, {"error": "no existe"})
        except boveda.ErrorBoveda as e:
            return h._json(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            print(f"[error] Bóveda: {e!r}")
            return h._json(500, {"error": str(e)})

    def _descargar(self, h):
        ruta = self.ruta()
        if not ruta or not os.path.isfile(ruta):
            return h._json(404, {"error": "no hay base de datos"})
        with boveda.en_reposo(), open(ruta, "rb") as f:
            h.send_response(200)
            h.send_header("Content-Type", "application/octet-stream")
            h.send_header("Content-Length", str(os.path.getsize(ruta)))
            h.send_header("Content-Disposition", "attachment; filename*=UTF-8''"
                          + urllib.parse.quote(os.path.basename(ruta)))
            h.end_headers()
            while bloque := f.read(boveda.TROZO):
                h.wfile.write(bloque)

    def _recibir(self, h):
        """El cuerpo es el archivo tal cual; la contraseña viaja en la cabecera X-Clave."""
        if h.headers.get("Content-Type") != "application/octet-stream":
            return h._json(415, {"error": "se requiere application/octet-stream"})
        clave = urllib.parse.unquote(h.headers.get("X-Clave", ""))
        falta = int(h.headers.get("Content-Length") or 0)
        temporal = os.path.join(RAIZ, "tmp", f"importada_{threading.get_ident()}{boveda.EXTENSION}")
        try:
            self._abierta()
            with open(temporal, "wb") as f:
                while falta > 0 and (bloque := h.rfile.read(min(falta, boveda.TROZO))):
                    f.write(bloque)
                    falta -= len(bloque)
            return h._json(200, {"cuantas": self.importar(temporal, clave)})
        finally:
            if os.path.exists(temporal):
                os.remove(temporal)
