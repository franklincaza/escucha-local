"""Consola interactiva: todas las funciones de la web, desde el teclado.

Los comandos usan la misma API local que la interfaz web, así que se comportan igual
(incluido el bloqueo: sin base de datos abierta no se ve ni se toca nada).
"""
from __future__ import annotations

import getpass
import html
import json
import os
import shlex
import shutil
import sys
import threading
import time
import urllib.parse
import uuid
import webbrowser

import requests
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

import ayuda
import instalador
from consola import CORAL, SUAVE, VERDE, consola, seguro
from nucleo.config import RAIZ

EXPORTADOS = os.path.join(RAIZ, "exportados")

PRESETS_IA = {  # los mismos de la pantalla Configuración
    "ollama": ("openai_compatible", "http://localhost:11434/v1", "", ""),
    "claude": ("anthropic", "https://api.anthropic.com", "ANTHROPIC_API_KEY", "claude-sonnet-5-5"),
    "groq": ("openai_compatible", "https://api.groq.com/openai/v1", "GROQ_API_KEY", "llama-3.3-70b-versatile"),
    "openai": ("openai_compatible", "https://api.openai.com/v1", "OPENAI_API_KEY", "gpt-4o-mini"),
    "azure": ("openai_compatible", "https://TU-RECURSO.openai.azure.com/openai/v1", "AZURE_OPENAI_API_KEY", ""),
    "litellm": ("openai_compatible", "http://localhost:4000/v1", "LITELLM_API_KEY", ""),
    "ninguno": ("ninguno", "", "", ""),
}

def mmss(s: float) -> str:
    m, s = divmod(int(s or 0), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def partir(linea: str) -> list[str]:
    """Separa en palabras respetando comillas y las barras invertidas de Windows."""
    try:
        partes = shlex.split(linea, posix=False)
    except ValueError:
        partes = linea.split()
    return [p[1:-1] if len(p) > 1 and p[0] == p[-1] and p[0] in "\"'" else p for p in partes]


def exportar_texto(s: dict, formato: str) -> str:
    """Los mismos formatos del menú Exportar de la web."""
    segs, tipo = s["segmentos"], "reunión" if s["modo"] == "reunion" else "clase"
    if formato == "txt":
        lineas = ["Escucha Local — Transcripción", f"Título: {s['titulo']}", f"Fecha: {s['inicio_legible']}",
                  f"Duración: {mmss(s['duracion'])}", ""]
        quien = None
        for g in segs:
            if g["quien"] != quien:
                quien = g["quien"]
                lineas += ["", f"[{mmss(g['ini'])}] {quien}"]
            lineas.append(f"  {g['texto']}")
        return "\n".join(lineas)
    if formato == "md":
        lineas = [f"# {s['titulo']}", "", f"**Tipo:** {tipo} · **Fecha:** {s['inicio_legible']} · "
                  f"**Duración:** {mmss(s['duracion'])}", "", "## Transcripción", ""]
        lineas += [f"**[{mmss(g['ini'])}] {g['quien']}:** {g['texto']}\n" for g in segs]
        if s.get("notas"):
            lineas += ["## Notas generadas por IA", "", s["notas"]]
        return "\n".join(lineas)
    if formato == "json":
        datos = {"titulo": s["titulo"], "tipo": s["modo"], "fecha": s["inicio_legible"],
                 "duracion_segundos": s["duracion"], "participantes": s["hablantes"], "notas": s.get("notas"),
                 "conversacion": [{"tiempo": mmss(g["ini"]), "tiempo_segundos": round(g["ini"]),
                                   "hablante": g["quien"], "texto": g["texto"]} for g in segs]}
    else:  # api
        cuerpo = "\n".join(f"[{mmss(g['ini'])}] {g['quien']}: {g['texto']}" for g in segs)
        datos = {"model": "claude-haiku-5-5", "messages": [{"role": "user", "content":
                 f"Transcripción de {tipo}: \"{s['titulo']}\" ({s['inicio_legible']})\n\n{cuerpo}"
                 f"\n\n---\n\n¿En qué te puedo ayudar sobre esta {tipo}?"}]}
    return json.dumps(datos, ensure_ascii=False, indent=2)


class _Multiparte:
    """Cuerpo multipart que se lee por trozos: un video grande no entra en memoria."""

    def __init__(self, ruta: str, modo: str):
        self.limite = uuid.uuid4().hex
        nombre = os.path.basename(ruta).replace('"', "'")
        inicio = (f"--{self.limite}\r\nContent-Disposition: form-data; name=\"modo\"\r\n\r\n{modo}\r\n"
                  f"--{self.limite}\r\nContent-Disposition: form-data; name=\"archivo\"; "
                  f"filename=\"{nombre}\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode()
        fin = f"\r\n--{self.limite}--\r\n".encode()
        self.largo = len(inicio) + os.path.getsize(ruta) + len(fin)
        self._partes = self._leer_todo(inicio, ruta, fin)
        self._resto = b""

    @staticmethod
    def _leer_todo(inicio: bytes, ruta: str, fin: bytes):
        yield inicio
        with open(ruta, "rb") as f:
            while bloque := f.read(1 << 20):
                yield bloque
        yield fin

    def __len__(self) -> int:
        return self.largo

    def read(self, n: int = -1) -> bytes:
        while n < 0 or len(self._resto) < n:
            bloque = next(self._partes, None)
            if bloque is None:
                break
            self._resto += bloque
        n = len(self._resto) if n < 0 else n
        salida, self._resto = self._resto[:n], self._resto[n:]
        return salida


def interactiva() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def leer_clave(texto: str) -> str:
    """Contraseña con asteriscos, para que se vea que se está escribiendo."""
    if not interactiva():
        return getpass.getpass(texto)
    from prompt_toolkit import prompt
    return prompt(texto, is_password=True)


def leer(texto: str) -> str:
    """Pide un dato con el texto visible (el coloreado de logs retiene las líneas sin salto)."""
    if interactiva():
        from prompt_toolkit import prompt
        return prompt(texto)
    c = consola()
    c.print(f"[acento]{seguro(texto)}[/]", end="")
    c.file.flush()
    return input()


class ErrorComando(Exception):
    pass


class Comandos:
    def __init__(self, escucha, puerto: int, base: str, abierta=lambda: False):
        self.e = escucha
        self.abierta = abierta
        self.url = f"http://127.0.0.1:{puerto}"
        self.base = base
        self.http = requests.Session()
        self.http.trust_env = False  # nada de proxies para 127.0.0.1
        self.lista: list[str] = []  # ids del último listado: N = posición
        self.chats: list[str] = []  # ídem para las conversaciones

    # ---------------- utilidades ----------------
    def pedir(self, metodo: str, ruta: str, **kw):
        try:
            r = self.http.request(metodo, self.url + ruta, timeout=kw.pop("timeout", 900), **kw)
        except requests.RequestException as ex:
            raise ErrorComando(f"El agente no responde: {ex}") from ex
        if r.status_code == 423:
            raise ErrorComando("Bloqueado: escribe 'desbloquear' para abrir tu base de datos.")
        if not r.ok:
            try:
                raise ErrorComando(r.json().get("error") or r.reason)
            except ValueError as ex:
                raise ErrorComando(f"{r.status_code} {r.reason}") from ex
        return r

    def api(self, metodo: str, ruta: str, datos: dict | None = None, **kw) -> dict:
        if datos is not None:
            kw["json"] = datos
        return self.pedir(metodo, ruta, **kw).json()

    def sid(self, ref: str | None) -> str:
        """Convierte un número del listado (o un id) en id. Sin valor: la más reciente."""
        if not self.lista or ref is None:
            self.lista = [s["id"] for s in self.api("GET", "/api/sesiones")]
        if not self.lista:
            raise ErrorComando("Todavía no hay sesiones.")
        if ref is None:
            return self.lista[0]
        if ref.isdigit() and 1 <= int(ref) <= len(self.lista):
            return self.lista[int(ref) - 1]
        if ref in self.lista:
            return ref
        raise ErrorComando(f"No encuentro la sesión '{ref}'. Escribe 'sesiones' para ver los números.")

    def sesion(self, ref: str | None) -> dict:
        return self.api("GET", f"/api/sesiones/{urllib.parse.quote(self.sid(ref))}")

    def ruta_sesion(self, ref: str | None, extra: str = "") -> str:
        return f"/api/sesiones/{urllib.parse.quote(self.sid(ref))}{extra}"

    @staticmethod
    def ok(texto: str) -> None:
        consola().print(f"[ok]✔[/] {seguro(texto)}")

    @staticmethod
    def necesita(args: list[str], n: int, uso: str) -> None:
        if len(args) < n:
            raise ErrorComando(f"Uso: {uso}")

    # ---------------- entrada ----------------
    def ejecutar(self, linea: str) -> bool:
        """Ejecuta una línea. Devuelve False para salir."""
        partes = partir(linea.strip())
        if not partes:
            return True
        nombre, args = partes[0].lower(), partes[1:]
        barra = nombre.startswith("/")
        nombre = nombre.lstrip("/") or "ayuda"
        if nombre[0] == "r" and nombre[1:].replace(".", "", 1).isdigit():
            nombre, args = "r", [nombre[1:]]
        nombre = ayuda.ALIAS.get(nombre, nombre)
        if barra and nombre not in ayuda.COMANDOS:  # "/ses" -> sesiones
            unico, candidatas = ayuda.resolver(nombre)
            if not unico:
                ayuda.mostrar(nombre, self.abierta())
                return True
            nombre = unico
            consola().print(f"[suave]→ /{nombre}[/]")
        if nombre == "q":
            return False
        funcion = getattr(self, "cmd_" + nombre.replace("-", "_"), None)
        try:
            if not funcion:
                parecidos = " · ".join("/" + n for n in ayuda.buscar(nombre)[:3])
                raise ErrorComando(f"No conozco '{partes[0]}'. " +
                                   (f"¿Quisiste decir {parecidos}?" if parecidos else "Escribe /ayuda."))
            funcion(args)
        except (ErrorComando, OSError) as ex:
            consola().print(f"[error]✖[/] {seguro(ex)}")
            if str(ex).startswith("Uso:"):
                consola().print(f"[suave]Más: /ayuda {nombre}[/]")
        except KeyboardInterrupt:
            consola().print("[aviso]cancelado[/]")
        return True

    # ---------------- grabar ----------------
    def cmd_r(self, args):
        try:
            minutos = float(args[0]) if args else self.e.minutos
        except ValueError as ex:
            raise ErrorComando("Uso: r [minutos]") from ex
        self._resultado(self.e.iniciar(minutos * 60))

    def cmd_n(self, args):
        self._resultado(self.e.iniciar(0))

    def cmd_s(self, args):
        self._resultado(self.e.detener())

    def _resultado(self, r: dict):
        if not r.get("ok") and r.get("mensaje") and not r["mensaje"].startswith("Bloqueado"):
            consola().print(f"[aviso]▲ {seguro(r['mensaje'])}[/]")

    def cmd_c(self, args):
        nuevo = args[0].lower() if args else ("clase" if self.e.modo == "reunion" else "reunion")
        if nuevo not in ("reunion", "clase"):
            raise ErrorComando("El modo es 'reunion' o 'clase'.")
        if self.e.sesion:
            raise ErrorComando("No se puede cambiar el modo mientras grabas.")
        self.e.modo = nuevo
        self.ok(f"Modo: {nuevo}")

    def cmd_e(self, args):
        est = self.e.estado()
        t = Table.grid(padding=(0, 3))
        estado = (f"[coral]● GRABANDO {mmss(est['segundos'])}[/]" if est["grabando"]
                  else "[suave]■ bloqueado[/]" if est["bloqueado"] else "[ok]● escuchando[/]")
        t.add_row("[verde]Estado[/]", estado)
        t.add_row("[verde]Modo[/]", est["modo"])
        t.add_row("[verde]Búfer[/]", f"{est['buffer_segundos'] / 60:.1f} de {est['buffer_max_segundos'] / 60:.0f} min")
        t.add_row("[verde]Pantalla[/]", est["pantalla"])
        for nombre, v in est["fuentes"].items():
            t.add_row(f"[verde]{nombre}[/]", "[ok]ok[/]" if v == "ok" else f"[error]{seguro(v)}[/]")
        consola().print(Panel.fit(t, title="Agente", border_style=SUAVE))

    # ---------------- sesiones ----------------
    def cmd_sesiones(self, args):
        todas = self.api("GET", "/api/sesiones")
        self.lista = [s["id"] for s in todas]
        busca = " ".join(args).lower()
        t = Table(border_style=SUAVE, header_style=f"bold {VERDE}")
        for col in ("N", "Título", "Modo", "Fecha", "Duración", "Estado"):
            t.add_column(col, justify="right" if col in ("N", "Duración") else "left")
        colores = {"listo": "ok", "error": "error", "grabado": "aviso"}
        for n, s in enumerate(todas, 1):
            if busca and busca not in f"{s['titulo']} {' '.join(s['hablantes'])} {s['inicio_legible']}".lower():
                continue
            t.add_row(str(n), seguro(s["titulo"]), s["modo"], s["inicio_legible"], mmss(s["duracion"]),
                      f"[{colores.get(s['estado'], 'acento')}]{s['estado']}[/]")
        consola().print(t if t.row_count else "[suave]No hay sesiones que mostrar.[/]")

    def cmd_ver(self, args):
        s = self.sesion(args[0] if args else None)
        cuerpo = Markdown(s["notas"]) if s.get("notas") else Text(
            s.get("error") or f"Sin notas todavía (estado: {s['estado']}).")
        consola().print(Panel(cuerpo, title=seguro(s["titulo"]), border_style=CORAL, padding=(1, 2)))

    def cmd_transcripcion(self, args):
        s = self.sesion(args[0] if args else None)
        if not s["segmentos"]:
            raise ErrorComando("La sesión aún no tiene transcripción.")
        paleta = ["#5b9dff", CORAL, VERDE, "#f5b040", "#b77be0", "#ff7ac0"]
        colores = {h: paleta[i % len(paleta)] for i, h in enumerate(s["hablantes"])}
        for g in s["segmentos"]:
            linea = Text(f"[{mmss(g['ini'])}] ", style=SUAVE)
            linea.append(f"{g['quien']}: ", style=f"bold {colores.get(g['quien'], VERDE)}")
            linea.append(g["texto"])
            consola().print(linea)

    def cmd_hablantes(self, args):
        s = self.sesion(args[0] if args else None)
        for h in s["hablantes"] or ["(todavía no hay)"]:
            consola().print(f"  [verde]●[/] {seguro(h)}")

    def cmd_renombrar(self, args):
        self.necesita(args, 2, 'renombrar N "Persona 1=Jefe"')
        if any("=" not in a for a in args[1:]):
            raise ErrorComando('Cada cambio va como "Nombre actual=Nombre nuevo".')
        cambios = dict(a.split("=", 1) for a in args[1:])
        self.api("POST", self.ruta_sesion(args[0], "/renombrar"), cambios)
        self.ok("Renombrando; las notas se regeneran en segundo plano.")

    def cmd_titulo(self, args):
        self.necesita(args, 2, "titulo N nuevo título")
        self.api("PATCH", self.ruta_sesion(args[0]), {"titulo": " ".join(args[1:])})
        self.ok("Título actualizado.")

    def cmd_tipo(self, args):
        self.necesita(args, 2, "tipo N reunion|clase")
        if args[1] not in ("reunion", "clase"):
            raise ErrorComando("El tipo es 'reunion' o 'clase'.")
        self.api("PATCH", self.ruta_sesion(args[0]), {"modo": args[1]})
        self.ok("Tipo actualizado.")

    def cmd_procesar(self, args):
        self.necesita(args, 1, "procesar N")
        self.api("POST", self.ruta_sesion(args[0], "/procesar"))
        self.ok("En cola de procesamiento.")

    def cmd_preguntar(self, args):
        self.necesita(args, 1, "preguntar N [pregunta]")
        self._conversar(None, self.sid(args[0]), " ".join(args[1:]))

    def cmd_chat(self, args):
        """chat · chat N · chat nuevo [sesión] · chat borrar N · chat titulo N texto"""
        accion = args[0].lower() if args else ""
        if accion == "nuevo":
            return self._conversar(None, self.sid(args[1]) if len(args) > 1 else None)
        if accion == "borrar":
            self.necesita(args, 2, "chat borrar N")
            chat_id = self._chat_id(args[1])
            if leer("Escribe 'borrar' para confirmar: ").strip().lower() != "borrar":
                consola().print("[suave]No se borró nada.[/]")
                return
            self.api("DELETE", f"/api/chats/{chat_id}")
            self.chats = []
            return self.ok("Conversación borrada.")
        if accion == "titulo":
            self.necesita(args, 3, "chat titulo N nuevo título")
            self.api("PATCH", f"/api/chats/{self._chat_id(args[1])}", {"titulo": " ".join(args[2:])})
            return self.ok("Título actualizado.")
        if accion.isdigit():
            return self._conversar(self._chat_id(accion), None, " ".join(args[1:]))
        self._listar_chats()

    def _listar_chats(self):
        chats = self.api("GET", "/api/chats")
        self.chats = [c["id"] for c in chats]
        if not chats:
            consola().print("[suave]Todavía no hay conversaciones. Empieza una con: chat nuevo[/]")
            return
        t = Table(border_style=SUAVE, header_style=f"bold {VERDE}")
        for col in ("N", "Conversación", "Sobre", "Mensajes", "Última vez"):
            t.add_column(col, justify="right" if col in ("N", "Mensajes") else "left")
        for n, c in enumerate(chats, 1):
            t.add_row(str(n), seguro(c["titulo"]), seguro(c["sesion"] or "todas las sesiones"), str(c["n"]),
                      time.strftime("%Y-%m-%d %H:%M", time.localtime(c["actualizado"])))
        consola().print(t)

    def _chat_id(self, ref: str) -> str:
        if not self.chats:
            self.chats = [c["id"] for c in self.api("GET", "/api/chats")]
        if ref.isdigit() and 1 <= int(ref) <= len(self.chats):
            return self.chats[int(ref) - 1]
        raise ErrorComando("No encuentro esa conversación. Escribe 'chat' para ver los números.")

    def _conversar(self, chat_id: str | None, sesion: str | None, unica: str = ""):
        """Turnos de una conversación; queda guardada en el historial."""
        if chat_id and not unica:
            for m in self.api("GET", f"/api/chats/{chat_id}")["mensajes"]:
                self._pintar_mensaje(m)
        if not unica:
            consola().print("[suave]Escribe tus preguntas; línea vacía para volver.[/]")
        while pregunta := unica or leer("pregunta> ").strip():
            ruta = f"/api/chats/{chat_id}" if chat_id else "/api/chats"
            with consola().status("Pensando…", spinner_style=CORAL):
                r = self.api("POST", ruta, {"texto": pregunta, "sesion": sesion})
            chat_id, self.chats = r["id"], []
            self._pintar_mensaje(r["mensajes"][-1])
            if unica:
                break

    @staticmethod
    def _pintar_mensaje(m: dict):
        if m["rol"] == "user":
            consola().print(Text(f"› {m['texto']}", style=f"bold {CORAL}"))
        else:
            consola().print(Panel(Markdown(m["texto"]), border_style=VERDE))

    def cmd_exportar(self, args):
        self.necesita(args, 2, "exportar N txt|md|json|api|srt|notas|original|medio [carpeta]")
        formato = args[1].lower()
        s = self.sesion(args[0])
        destino = os.path.abspath(args[2] if len(args) > 2 else EXPORTADOS)
        os.makedirs(destino, exist_ok=True)
        nombre = "".join(c if c.isalnum() else "-" for c in s["titulo"]).strip("-").lower()[:40] or "sesion"
        if formato in ("txt", "md", "json", "api"):
            if not s["segmentos"]:
                raise ErrorComando("La sesión aún no tiene transcripción.")
            ext = "json" if formato == "api" else formato
            salida = os.path.join(destino, f"{nombre}{'-api' if formato == 'api' else ''}.{ext}")
            with open(salida, "w", encoding="utf-8") as f:
                f.write(exportar_texto(s, formato))
        else:
            opciones = {"srt": ["transcripcion.srt"], "notas": ["notas.md"],
                        "original": ["teams.vtt", "teams.docx"],
                        "medio": ["grabacion.mp4", "grabacion.m4a", "audio.wav"]}.get(formato)
            if not opciones:
                raise ErrorComando(f"Formato desconocido: {formato}")
            archivo = next((a for a in opciones if a in s["archivos"]), None)
            if not archivo:
                raise ErrorComando("Esa sesión no tiene ese archivo.")
            salida = os.path.join(destino, f"{nombre}_{archivo}")
            shutil.copyfile(os.path.join(self.base, s["id"], archivo), salida)
        self.ok(f"Guardado en {salida}")

    def cmd_reproducir(self, args):
        s = self.sesion(args[0] if args else None)
        archivo = next((a for a in ("grabacion.mp4", "grabacion.m4a", "audio.wav", "sistema.wav", "microfono.wav")
                        if a in s["archivos"]), None)
        if not archivo:
            raise ErrorComando("La sesión no tiene audio ni video.")
        os.startfile(os.path.join(self.base, s["id"], archivo))  # type: ignore[attr-defined]

    def cmd_carpeta(self, args):
        os.startfile(os.path.join(self.base, self.sid(args[0] if args else None)))  # type: ignore[attr-defined]

    def cmd_importar(self, args):
        self.necesita(args, 1, "importar archivo [reunion|clase]")
        ruta = os.path.abspath(args[0])
        if not os.path.isfile(ruta):
            raise ErrorComando(f"No existe el archivo: {ruta}")
        modo = args[1] if len(args) > 1 else self.e.modo
        cuerpo = _Multiparte(ruta, modo)
        with consola().status("Importando…", spinner_style=CORAL):
            s = self.api("POST", "/api/importar", data=cuerpo, timeout=3600,
                         headers={"Content-Type": f"multipart/form-data; boundary={cuerpo.limite}"})
        self.lista = []
        self.ok(f"Importado: {s['titulo']}")

    def cmd_borrar(self, args):
        self.necesita(args, 1, "borrar N")
        s = self.sesion(args[0])
        consola().print(f"[aviso]Vas a borrar para siempre «{seguro(s['titulo'])}» "
                        "(de este PC y de la base).[/]")
        if leer("Escribe 'borrar' para confirmar: ").strip().lower() != "borrar":
            consola().print("[suave]No se borró nada.[/]")
            return
        self.api("DELETE", f"/api/sesiones/{urllib.parse.quote(s['id'])}?confirmar=true")
        self.lista = []
        self.ok("Sesión borrada.")

    # ---------------- base de datos ----------------
    def cmd_desbloquear(self, args, crear: bool = False):
        ruta = args[0] if args else self.api("GET", "/api/boveda/bloqueo")["ruta"]
        if not ruta:
            raise ErrorComando("Indica el archivo: desbloquear D:\\Respaldos\\historial.escucha")
        consola().print(f"[suave]Base: {seguro(ruta)}[/]")
        clave = leer_clave("Contraseña maestra: ")
        if crear and leer_clave("Repítela: ") != clave:
            raise ErrorComando("Las dos contraseñas no coinciden.")
        self.api("POST", f"/api/boveda/{'crear' if crear else 'abrir'}", {"ruta": ruta, "clave": clave})
        self.ok("Base abierta. Capturando en segundo plano.")

    def cmd_crear_base(self, args):
        self.necesita(args, 1, "crear-base D:\\Respaldos\\historial")
        self.cmd_desbloquear(args, crear=True)

    def cmd_bloquear(self, args):
        self.api("POST", "/api/boveda/cerrar", {})
        self.lista = []
        self.ok("Bloqueado.")

    def cmd_base(self, args):
        accion = args[0].lower() if args else ""
        if accion in ("guardar", "restaurar"):
            r = self.api("POST", f"/api/boveda/{accion}", {})
            self.ok(f"{r['cuantas']} conversación(es) {'guardadas' if accion == 'guardar' else 'restauradas'}.")
        elif accion == "copia":
            self.necesita(args, 2, "base copia D:\\destino\\copia.escucha")
            self._copiar_base(os.path.abspath(args[1]))
        elif accion == "importar":
            self.necesita(args, 2, "base importar otro.escucha")
            self._importar_base(os.path.abspath(args[1]))
        else:
            self._estado_base()

    def _estado_base(self):
        b = self.api("GET", "/api/boveda")
        consola().print(f"[verde]Base:[/] {seguro(b['ruta'] or '(sin elegir)')} · "
                        f"{'[ok]abierta[/]' if b['abierta'] else '[aviso]bloqueada[/]'} · {b['tam'] / 1e6:.1f} MB")
        for s in b["sesiones"]:
            falta = "" if s["local"] else "  [aviso](no está en este PC)[/]"
            consola().print(f"  · {seguro(s['titulo'].replace('_', ' '))} · {mmss(s['duracion'])}{falta}")

    def _copiar_base(self, destino: str):
        if os.path.isdir(destino):
            raise ErrorComando("Indica también el nombre del archivo.")
        if os.path.exists(destino):
            raise ErrorComando("Ya existe un archivo con ese nombre.")
        self.api("POST", "/api/boveda/guardar", {})  # exige base abierta y copia lo último
        with self.pedir("GET", "/api/boveda/descargar", stream=True) as r, open(destino, "xb") as f:
            for bloque in r.iter_content(1 << 20):
                f.write(bloque)
        self.ok(f"Copia guardada en {destino}")

    def _importar_base(self, ruta: str):
        clave = leer_clave("Contraseña de ese archivo: ")
        with open(ruta, "rb") as f, consola().status("Importando…", spinner_style=CORAL):
            r = self.api("POST", "/api/boveda/importar", data=f, timeout=3600, headers={
                "Content-Type": "application/octet-stream", "X-Clave": urllib.parse.quote(clave)})
        self.lista = []
        self.ok(f"{r['cuantas']} conversación(es) importada(s).")

    # ---------------- ajustes ----------------
    def cmd_config(self, args):
        cfg = self.api("GET", "/api/config")
        if not args:
            t = Table(border_style=SUAVE, header_style=f"bold {VERDE}")
            t.add_column("Clave")
            t.add_column("Valor")
            for sec, vals in cfg.items():
                for k, v in vals.items():
                    t.add_row(f"{sec}.{k}", seguro(v))
            consola().print(t)
            return
        self.necesita(args, 2, "config seccion.clave valor")
        sec, _, clave = args[0].partition(".")
        if clave not in cfg.get(sec, {}):
            raise ErrorComando("No existe esa clave. Escribe 'config' para verlas.")
        self.api("POST", "/api/config", {sec: {clave: self._convertir(cfg[sec][clave], " ".join(args[1:]))}})
        self.ok("Guardado en config.local.json")

    @staticmethod
    def _convertir(actual, texto: str):
        if isinstance(actual, bool):
            if texto.lower() in ("si", "sí", "true", "1"):
                return True
            if texto.lower() in ("no", "false", "0"):
                return False
            raise ErrorComando("Escribe 'si' o 'no'.")
        if isinstance(actual, int):
            if not texto.isdigit():
                raise ErrorComando("Debe ser un número.")
            return int(texto)
        return "" if texto in ('""', "vacio", "vacío") else texto

    def cmd_ia(self, args):
        sub = args[0].lower() if args else ""
        if sub in ("probar", "modelos", "llave"):
            return self._ia_extra(sub, args[1:])
        preset = PRESETS_IA.get(sub)
        if not preset:
            raise ErrorComando("Uso: ia " + "|".join(PRESETS_IA) + "|probar|modelos|llave")
        claves = ("proveedor", "base_url", "api_key_env", "modelo")
        self.api("POST", "/api/config", {"ia": dict(zip(claves, preset))})
        self.ok(f"IA: {args[0].lower()}")
        if sub == "azure":
            consola().print("[suave]Falta tu recurso y tu despliegue: config ia.base_url https://MI-RECURSO.openai.azure.com/openai/v1"
                            " · config ia.modelo NOMBRE-DEL-DESPLIEGUE · ia llave[/]")

    def _ia_extra(self, sub: str, args: list[str]) -> None:
        """ia probar | ia modelos | ia llave [valor]: lo mismo que la pantalla Configuración."""
        ia = self.api("GET", "/api/config")["ia"]
        if sub == "llave":
            if ia["proveedor"] == "ninguno":
                raise ErrorComando("Primero elige un proveedor: ia claude, ia groq, ia openai…")
            if not ia["api_key_env"]:
                raise ErrorComando("Este proveedor no usa llave (es local).")
            valor = args[0] if args else leer_clave(f"Llave de {ia['api_key_env']} (vacío = borrar): ")
            self.api("POST", "/api/ia/llave", {"nombre": ia["api_key_env"], "llave": valor})
            self.ok("Llave guardada." if valor else "Llave borrada.")
        elif sub == "modelos":
            r = self.api("POST", "/api/ia/modelos", {})
            if not r["ok"]:
                raise ErrorComando(r["mensaje"])
            for n, m in enumerate(r["modelos"], 1):
                consola().print(f"  [coral]{n}[/] {seguro(m)}")
            consola().print("[suave]Para usar uno: config ia.modelo NOMBRE[/]")
        else:
            r = self.api("POST", "/api/ia/probar", {})
            if not r["ok"]:
                raise ErrorComando(r["mensaje"])
            self.ok(f"{r['mensaje']} ({r['modelo'] or 'sin modelo'}, {r['ms']} ms)")

    def _dispositivos(self) -> tuple[list[str], list[str]]:
        d = self.api("GET", "/api/dispositivos")
        if d.get("error"):
            raise ErrorComando(d["error"])
        return d["micros"], d["salidas"]

    def cmd_dispositivos(self, args):
        for titulo, lista in zip(("Micrófonos (mic)", "Salidas (salida)"), self._dispositivos()):
            consola().print(f"[verde]{titulo}[/]")
            for n, nombre in enumerate(lista, 1):
                consola().print(f"  [coral]{n}[/] {seguro(nombre)}")

    def _elegir(self, tipo: str, ref: str) -> str:
        if tipo not in ("mic", "salida"):
            raise ErrorComando("El tipo es 'mic' o 'salida'.")
        if ref in ("defecto", "todos"):
            return "" if ref == "defecto" else "todos"
        lista = self._dispositivos()[0 if tipo == "mic" else 1]
        if ref.isdigit() and 1 <= int(ref) <= len(lista):
            return lista[int(ref) - 1]
        return ref

    def cmd_usar(self, args):
        self.necesita(args, 2, "usar mic|salida N|todos|defecto")
        tipo = args[0].lower()
        nombre = self._elegir(tipo, " ".join(args[1:]))
        clave = "microfono" if tipo == "mic" else "parlantes"
        self.api("POST", "/api/config", {"audio": {clave: nombre}})
        self.ok(f"{clave}: {nombre or 'predeterminado'}")

    def cmd_probar(self, args):
        self.necesita(args, 1, "probar mic|salida [N]")
        tipo = args[0].lower()
        nombre = self._elegir(tipo, " ".join(args[1:]) or "defecto")
        with consola().status("Grabando 3 s… habla o pon algo a sonar", spinner_style=CORAL):
            r = self.api("POST", "/api/dispositivos/probar",
                         {"tipo": "microfono" if tipo == "mic" else "salida", "nombre": nombre, "segundos": 3})
        barras = int(min(1.0, r.get("nivel", 0)) * 30)
        consola().print(f"[verde]{'█' * barras}[/][suave]{'░' * (30 - barras)}[/] {seguro(r.get('mensaje', ''))}")

    # ---------------- otros ----------------
    def cmd_web(self, args):
        webbrowser.open(self.url + "/sesiones")

    def cmd_limpiar(self, args):
        os.system("cls" if sys.platform == "win32" else "clear")

    def cmd_ayuda(self, args):
        ayuda.mostrar(args[0] if args else "", self.abierta())

    # ---------------- instalar ----------------
    def cmd_diagnostico(self, args):
        instalador.diagnostico(self.cfg())

    def cmd_instalar(self, args):
        if not args:
            return self.cmd_diagnostico(args)
        nombre = args[0].lower()
        if nombre != "todo" and nombre not in instalador.NOMBRES:
            raise ErrorComando("Uso: instalar todo|" + "|".join(instalador.NOMBRES))
        si = lambda texto: leer(texto).strip().lower() in ("si", "sí", "s")
        if instalador.instalar(self.cfg(), nombre, si) and nombre in ("todo", "agente", "ffmpeg"):
            consola().print("[suave]Si acabas de instalar algo, reinicia el agente (q y vuelve a abrirlo).[/]")

    def cfg(self) -> dict:
        return self.e.cfg


# =====================================================================
def _barra(escucha, cola, abierta, escrito: str = ""):
    """Barra de estado en vivo bajo el prompt."""
    from prompt_toolkit.formatted_text import HTML
    est = escucha.estado()
    giro = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    paso = int(time.time() * 4)
    if est["grabando"]:
        punto = "●" if paso % 4 < 3 else " "
        estado = f'<style bg="{CORAL}" fg="#000000"> {punto} GRABANDO {mmss(est["segundos"])} </style>'
    elif abierta():
        estado = f'<style bg="{VERDE}" fg="#000000"> ● escuchando </style>'
    else:
        estado = ' <style bg="#8c8880" fg="#000000"> bloqueado: escribe desbloquear </style>'
    lleno = int(10 * min(1.0, est["buffer_segundos"] / max(1, est["buffer_max_segundos"])))
    texto = (f"{estado}  modo {est['modo']}  búfer {'▰' * lleno}{'▱' * (10 - lleno)} "
             f"{est['buffer_segundos'] / 60:.0f} min")
    n = cola()
    if n:
        texto += f"  {giro[paso % len(giro)]} procesando {n}"
    consejo = ayuda.pista(escrito)
    if consejo:
        texto += f"\n {html.escape(consejo)}"
    return HTML(texto)


def _teclas():
    """Enter sobre "/pala" completa el comando; si necesita datos, espera a que se escriban."""
    from prompt_toolkit.filters import Condition
    from prompt_toolkit.application import get_app
    from prompt_toolkit.key_binding import KeyBindings

    teclas = KeyBindings()

    @Condition
    def a_medias() -> bool:
        texto = get_app().current_buffer.text
        return texto.startswith("/") and len(texto) > 1 and " " not in texto

    @teclas.add("enter", filter=a_medias)
    def _(evento):
        bufer = evento.current_buffer
        menu = bufer.complete_state
        if menu and menu.current_completion:  # elegido con las flechas
            nombre = menu.current_completion.text
        else:
            nombre, candidatas = ayuda.resolver(bufer.text[1:])
            nombre = nombre or next(iter(candidatas), None)
        if not nombre:
            return bufer.validate_and_handle()
        bufer.text = f"/{nombre}" + (" " if nombre in ayuda.PIDEN_DATOS else "")
        bufer.cursor_position = len(bufer.text)
        if nombre not in ayuda.PIDEN_DATOS:
            bufer.validate_and_handle()

    return teclas


def _cerrar_prompt(sesion, salir: threading.Event) -> None:
    """Cuando piden cerrar desde fuera, interrumpe la espera de teclado."""
    salir.wait()

    def interrumpir():
        if sesion.app.is_running and not sesion.app.is_done:
            sesion.app.exit(exception=EOFError())

    while True:  # si hay un comando en curso, se espera a que vuelva el prompt
        bucle_pt = sesion.app.loop if sesion.app.is_running else None
        if bucle_pt:
            bucle_pt.call_soon_threadsafe(interrumpir)
            return
        time.sleep(0.3)


def bucle(comandos: Comandos, cola, abierta, salir: threading.Event | None = None) -> None:
    """Lee comandos hasta 'q'. Con terminal real: autocompletado, historial y barra en vivo."""
    ayuda.inicio(abierta())
    salir = salir or threading.Event()
    if not interactiva():
        while not salir.is_set() and comandos.ejecutar(leer("> ")):
            pass
        return

    from prompt_toolkit import PromptSession
    from prompt_toolkit.formatted_text import HTML
    from prompt_toolkit.patch_stdout import patch_stdout
    from prompt_toolkit.styles import Style

    import consola as estilo

    # prompt_toolkit dibuja en la terminal real: el coloreado se quita ANTES de crearlo,
    # o retendría lo que se teclea hasta el siguiente salto de línea
    originales = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = (getattr(f, "destino", f) for f in originales)
    sesion = PromptSession(completer=ayuda.Completador(), complete_while_typing=True, key_bindings=_teclas(),
                           reserve_space_for_menu=8,
                           style=Style.from_dict({"bottom-toolbar": "noreverse bg:#242320 #ede9e1",
                                                  "completion-menu.completion": "bg:#242320 #ede9e1",
                                                  "completion-menu.completion.current": "bg:#ff6b5e #000000",
                                                  "completion-menu.meta.completion": "bg:#302e2a #8c8880",
                                                  "completion-menu.meta.completion.current": "bg:#2ec4b0 #000000"}))
    threading.Thread(target=_cerrar_prompt, args=(sesion, salir), daemon=True).start()
    with patch_stdout(raw=True):  # los logs salen encima del prompt sin romperlo
        sys.stdout, sys.stderr = estilo.SalidaColor(sys.stdout), estilo.SalidaColor(sys.stderr)
        try:
            seguir = True
            while seguir and not salir.is_set():
                try:
                    linea = sesion.prompt(HTML(f'<style fg="{CORAL}">●</style> <b>escucha</b> › '),
                                          bottom_toolbar=lambda: _barra(comandos.e, cola, abierta, sesion.default_buffer.text),
                                          refresh_interval=0.25)
                except KeyboardInterrupt:
                    consola().print("[suave]Para salir escribe q[/]")
                    continue
                except EOFError:
                    break
                seguir = comandos.ejecutar(linea)
        finally:
            sys.stdout, sys.stderr = originales
