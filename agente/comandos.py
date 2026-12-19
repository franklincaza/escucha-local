"""Consola interactiva: todas las funciones de la web, desde el teclado.

Los comandos usan la misma API local que la interfaz web, así que se comportan igual
(incluido el bloqueo: sin base de datos abierta no se ve ni se toca nada).
"""
from __future__ import annotations

import getpass
import json
import os
import shlex
import shutil
import sys
import urllib.parse
import uuid
import webbrowser

import requests
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from consola import CORAL, SUAVE, VERDE, consola, seguro
from nucleo.config import RAIZ

EXPORTADOS = os.path.join(RAIZ, "exportados")

PRESETS_IA = {  # los mismos de la pantalla Configuración
    "ollama": ("openai_compatible", "http://localhost:11434/v1", "", ""),
    "claude": ("anthropic", "https://api.anthropic.com", "ANTHROPIC_API_KEY", "claude-sonnet-5-5"),
    "groq": ("openai_compatible", "https://api.groq.com/openai/v1", "GROQ_API_KEY", "llama-3.3-70b-versatile"),
    "openai": ("openai_compatible", "https://api.openai.com/v1", "OPENAI_API_KEY", "gpt-4o-mini"),
    "ninguno": ("ninguno", "", "", ""),
}

# (grupo, comando, argumentos, explicación)
AYUDA = [
    ("Grabar", "r", "[min]", "rescatar lo ya dicho y seguir grabando (también r5)"),
    ("Grabar", "n", "", "nueva sesión desde ahora"),
    ("Grabar", "s", "", "detener y generar notas"),
    ("Grabar", "c", "[reunion|clase]", "cambiar el modo"),
    ("Grabar", "e", "", "estado del agente"),
    ("Sesiones", "sesiones", "[texto]", "listar o buscar"),
    ("Sesiones", "ver", "[N]", "notas de la sesión"),
    ("Sesiones", "transcripcion", "[N]", "texto por persona"),
    ("Sesiones", "preguntar", "N [pregunta]", "preguntar a la IA"),
    ("Sesiones", "hablantes", "N", "quién aparece"),
    ("Sesiones", "renombrar", 'N "Persona 1=Jefe"', "poner nombres"),
    ("Sesiones", "titulo", "N texto", "cambiar el título"),
    ("Sesiones", "tipo", "N reunion|clase", "cambiar el tipo de la sesión"),
    ("Sesiones", "procesar", "N", "volver a generar notas"),
    ("Sesiones", "exportar", "N formato [carpeta]", "txt md json api srt notas original medio"),
    ("Sesiones", "reproducir", "N", "abrir el video o audio"),
    ("Sesiones", "carpeta", "N", "abrir la carpeta"),
    ("Sesiones", "importar", "archivo [modo]", "audio, video o transcripción de Teams"),
    ("Sesiones", "borrar", "N", "borrar para siempre"),
    ("Base", "desbloquear", "[archivo]", "abrir tu base y empezar a capturar"),
    ("Base", "crear-base", "archivo", "crear una base nueva"),
    ("Base", "bloquear", "", "guardar, bloquear y dejar de capturar"),
    ("Base", "base", "", "estado y contenido"),
    ("Base", "base", "guardar|restaurar", "guardar ahora o restaurar en este PC"),
    ("Base", "base", "copia|importar ruta", "copiar la base o traer otra"),
    ("Ajustes", "config", "[sec.clave valor]", "ver o cambiar la configuración"),
    ("Ajustes", "ia", "ollama|claude|groq|openai|ninguno", "proveedor de IA"),
    ("Ajustes", "dispositivos", "", "micrófonos y salidas"),
    ("Ajustes", "usar", "mic|salida N|todos|defecto", "elegir dispositivo"),
    ("Ajustes", "probar", "mic|salida [N]", "medir el nivel 3 s"),
    ("Otros", "web", "", "abrir la interfaz"),
    ("Otros", "limpiar", "", "limpiar la pantalla"),
    ("Otros", "ayuda", "", "esta lista"),
    ("Otros", "q", "", "salir"),
]

ALIAS = {
    "rescatar": "r", "nueva": "n", "grabar": "n", "detener": "s", "modo": "c", "estado": "e",
    "ls": "sesiones", "notas": "ver", "abrir": "desbloquear", "salir": "q", "?": "ayuda", "help": "ayuda",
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
    def __init__(self, escucha, puerto: int, base: str):
        self.e = escucha
        self.url = f"http://127.0.0.1:{puerto}"
        self.base = base
        self.http = requests.Session()
        self.http.trust_env = False  # nada de proxies para 127.0.0.1
        self.lista: list[str] = []  # ids del último listado: N = posición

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
        if nombre[0] == "r" and nombre[1:].replace(".", "", 1).isdigit():
            nombre, args = "r", [nombre[1:]]
        nombre = ALIAS.get(nombre, nombre)
        if nombre == "q":
            return False
        funcion = getattr(self, "cmd_" + nombre.replace("-", "_"), None)
        try:
            if not funcion:
                raise ErrorComando(f"No conozco '{partes[0]}'. Escribe 'ayuda'.")
            funcion(args)
        except (ErrorComando, OSError) as ex:
            consola().print(f"[error]✖[/] {seguro(ex)}")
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
        ruta = self.ruta_sesion(args[0], "/preguntar")
        unica = " ".join(args[1:])
        if not unica:
            consola().print("[suave]Escribe tus preguntas; línea vacía para volver.[/]")
        while pregunta := unica or leer("pregunta> ").strip():
            with consola().status("Pensando…", spinner_style=CORAL):
                r = self.api("POST", ruta, {"pregunta": pregunta})
            consola().print(Panel(Markdown(r["respuesta"]), border_style=VERDE))
            if unica:
                break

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
        preset = PRESETS_IA.get(args[0].lower() if args else "")
        if not preset:
            raise ErrorComando("Uso: ia " + "|".join(PRESETS_IA))
        claves = ("proveedor", "base_url", "api_key_env", "modelo")
        self.api("POST", "/api/config", {"ia": dict(zip(claves, preset))})
        self.ok(f"IA: {args[0].lower()}")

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
        t = Table(border_style=SUAVE, header_style=f"bold {VERDE}", show_edge=False)
        for col in ("", "Comando", "Argumentos", "Qué hace"):
            t.add_column(col)
        grupo = None
        for g, cmd, argumentos, texto in AYUDA:
            if g != grupo and grupo:
                t.add_section()
            t.add_row(f"[acento]{g}[/]" if g != grupo else "", f"[coral]{cmd}[/]", seguro(argumentos), texto)
            grupo = g
        consola().print(t)
        consola().print("[suave]N = número del listado 'sesiones'. Tab completa. "
                        "Atajos globales: Ctrl+Alt+R / N / S.[/]")


# =====================================================================
#  Bucle interactivo
# =====================================================================
def _barra(escucha, cola, abierta):
    """Barra de estado en vivo bajo el prompt."""
    from prompt_toolkit.formatted_text import HTML
    est = escucha.estado()
    giro = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    import time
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
    return HTML(texto)


def bucle(comandos: Comandos, cola, abierta) -> None:
    """Lee comandos hasta 'q'. Con terminal real: autocompletado, historial y barra en vivo."""
    comandos.cmd_ayuda([])
    if not interactiva():
        while comandos.ejecutar(leer("> ")):
            pass
        return

    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import NestedCompleter
    from prompt_toolkit.formatted_text import HTML
    from prompt_toolkit.patch_stdout import patch_stdout
    from prompt_toolkit.styles import Style

    nombres = {c: None for _, c, _, _ in AYUDA}
    nombres.update({"ia": dict.fromkeys(PRESETS_IA), "base": dict.fromkeys(("guardar", "restaurar", "copia", "importar")),
                    "usar": dict.fromkeys(("mic", "salida")), "probar": dict.fromkeys(("mic", "salida")),
                    "c": dict.fromkeys(("reunion", "clase"))})
    import consola as estilo

    # prompt_toolkit dibuja en la terminal real: el coloreado se quita ANTES de crearlo,
    # o retendría lo que se teclea hasta el siguiente salto de línea
    originales = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = (getattr(f, "destino", f) for f in originales)
    sesion = PromptSession(completer=NestedCompleter.from_nested_dict(nombres), complete_while_typing=False,
                           style=Style.from_dict({"bottom-toolbar": "noreverse bg:#242320 #ede9e1"}))
    with patch_stdout(raw=True):  # los logs salen encima del prompt sin romperlo
        sys.stdout, sys.stderr = estilo.SalidaColor(sys.stdout), estilo.SalidaColor(sys.stderr)
        try:
            seguir = True
            while seguir:
                try:
                    linea = sesion.prompt(HTML(f'<style fg="{CORAL}">●</style> <b>escucha</b> › '),
                                          bottom_toolbar=lambda: _barra(comandos.e, cola, abierta),
                                          refresh_interval=0.25)
                except KeyboardInterrupt:
                    consola().print("[suave]Para salir escribe q[/]")
                    continue
                except EOFError:
                    break
                seguir = comandos.ejecutar(linea)
        finally:
            sys.stdout, sys.stderr = originales
