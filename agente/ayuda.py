"""Ayuda de la consola y autocompletado con "/"."""
from __future__ import annotations

import difflib
import unicodedata

from prompt_toolkit.completion import Completer, Completion
from rich.panel import Panel
from rich.table import Table

from consola import CORAL, SUAVE, VERDE, consola, seguro
from instalador import NOMBRES as PIEZAS

# comando: (grupo, argumentos, explicación, ejemplo)
COMANDOS = {
    "r": ("grabar", "[min]", "rescatar lo ya dicho y seguir grabando", "r 5"),
    "n": ("grabar", "", "nueva sesión desde ahora", "n"),
    "s": ("grabar", "", "detener y generar notas", "s"),
    "c": ("grabar", "[reunion|clase]", "cambiar el modo", "c clase"),
    "e": ("grabar", "", "estado del agente", "e"),
    "sesiones": ("sesiones", "[texto]", "listar o buscar", "sesiones informe"),
    "ver": ("sesiones", "[N]", "notas y tareas de la sesión", "ver 1"),
    "transcripcion": ("sesiones", "[N]", "texto por persona", "transcripcion 1"),
    "preguntar": ("sesiones", "N [pregunta]", "preguntar a la IA", "preguntar 1 qué me pidieron"),
    "chat": ("sesiones", "[N|nuevo|borrar N|titulo N texto]", "conversaciones con la IA y su historial", "chat 1"),
    "hablantes": ("sesiones", "[N]", "quién aparece", "hablantes 1"),
    "renombrar": ("sesiones", 'N "Antes=Después"', "poner nombres", 'renombrar 1 "Persona 1=Jefe"'),
    "titulo": ("sesiones", "N texto", "cambiar el título", "titulo 1 Junta de equipo"),
    "tipo": ("sesiones", "N reunion|clase", "cambiar el tipo de la sesión", "tipo 1 clase"),
    "procesar": ("sesiones", "N", "volver a generar notas", "procesar 1"),
    "exportar": ("sesiones", "N formato [carpeta]", "guardar txt md json api srt notas original medio", "exportar 1 md"),
    "reproducir": ("sesiones", "[N]", "abrir el video o audio", "reproducir 1"),
    "carpeta": ("sesiones", "[N]", "abrir la carpeta", "carpeta 1"),
    "importar": ("sesiones", "archivo [modo]", "audio, video o transcripción de Teams", 'importar "D:\\junta.vtt"'),
    "borrar": ("sesiones", "N", "borrar para siempre", "borrar 1"),
    "desbloquear": ("base", "[archivo]", "abrir tu base con la contraseña y empezar a capturar", "desbloquear"),
    "crear-base": ("base", "archivo", "crear una base de datos nueva", "crear-base D:\\Respaldos\\historial"),
    "bloquear": ("base", "", "guardar, bloquear y dejar de capturar", "bloquear"),
    "base": ("base", "[guardar|restaurar|copia|importar] [ruta]", "estado, respaldo y restauración de la base",
             "base copia D:\\copia.escucha"),
    "instalar": ("instalar", "[todo|pieza]", "instalar lo que falte", "instalar todo"),
    "diagnostico": ("instalar", "", "qué está instalado y qué falta", "diagnostico"),
    "config": ("ajustes", "[sec.clave valor]", "ver o cambiar la configuración", "config general.idioma es"),
    "ia": ("ajustes", "ollama|claude|groq|openai|azure|litellm|ninguno|probar|modelos|llave", "elegir proveedor, guardar la llave y probar la IA", "ia claude"),
    "dispositivos": ("ajustes", "", "micrófonos y salidas disponibles", "dispositivos"),
    "usar": ("ajustes", "mic|salida N|todos|defecto", "elegir micrófono o salida", "usar salida todos"),
    "probar": ("ajustes", "mic|salida [N]", "medir el nivel durante 3 s", "probar mic"),
    "web": ("otros", "", "abrir la interfaz en el navegador", "web"),
    "limpiar": ("otros", "", "limpiar la pantalla", "limpiar"),
    "ayuda": ("otros", "[grupo|comando|palabra|todo]", "esta ayuda", "ayuda grabar"),
    "q": ("otros", "", "salir", "q"),
}

GRUPOS = ("grabar", "sesiones", "base", "ajustes", "instalar", "otros")

ALIAS = {
    "rescatar": "r", "nueva": "n", "grabar": "n", "detener": "s", "modo": "c", "estado": "e",
    "ls": "sesiones", "notas": "ver", "abrir": "desbloquear", "salir": "q", "?": "ayuda", "help": "ayuda",
}

# Sin datos no hacen nada: al elegirlos se deja el cursor listo para escribirlos
PIDEN_DATOS = {"preguntar", "renombrar", "titulo", "tipo", "procesar", "exportar", "importar", "borrar",
               "crear-base", "ia", "usar", "probar"}

OPCIONES = {
    "ia": ("ollama", "claude", "groq", "openai", "azure", "litellm", "ninguno", "probar", "modelos", "llave"), "base": ("guardar", "restaurar", "copia", "importar"),
    "usar": ("mic", "salida"), "probar": ("mic", "salida"), "c": ("reunion", "clase"),
    "instalar": ("todo", *PIEZAS), "ayuda": (*GRUPOS, "todo"), "chat": ("nuevo", "borrar", "titulo"),
}

# lo que alguien escribiría cuando no sabe el nombre del comando
CLAVES = {
    "r": "rescatar grabar recuperar", "n": "grabar empezar iniciar", "s": "parar detener terminar",
    "ver": "notas tareas resumen", "desbloquear": "contraseña clave abrir entrar", "base": "respaldo copia backup",
    "usar": "microfono parlantes audio", "probar": "microfono sonido nivel", "exportar": "descargar guardar",
    "chat": "historial conversacion preguntar ia",
    "instalar": "dependencias ffmpeg whisper ollama acceso icono mcp", "importar": "teams subir", "c": "clase reunion",
}


def sin_tildes(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not unicodedata.combining(c))


def buscar(palabra: str) -> list[str]:
    """Primero los que empiezan así; luego los que lo mencionan en su explicación."""
    p = sin_tildes(palabra)
    empiezan = [c for c in COMANDOS if c.startswith(p)]
    if len(p) < 3:
        return empiezan
    mencionan = [c for c, (g, _, texto, _e) in COMANDOS.items()
                 if c not in empiezan and p in sin_tildes(f"{c} {g} {texto} {CLAVES.get(c, '')}")]
    return empiezan + mencionan


def resolver(palabra: str) -> tuple[str | None, list[str]]:
    """De lo escrito tras "/" al comando. Sin una única respuesta, devuelve las candidatas."""
    p = ALIAS.get(palabra.lower(), palabra.lower())
    if p in COMANDOS:
        return p, []
    empiezan = [c for c in COMANDOS if c.startswith(p)]
    candidatas = empiezan if len(empiezan) == 1 else buscar(p)
    return (candidatas[0], []) if len(candidatas) == 1 else (None, candidatas)


class Completador(Completer):
    """Con "/" el menú aparece solo; sin ella, al pulsar Tab."""

    def get_completions(self, documento, evento):
        texto = documento.text_before_cursor.lstrip()
        if not (texto.startswith("/") or evento.completion_requested):
            return
        comando, espacio, resto = texto.lstrip("/").partition(" ")
        if not espacio:
            for nombre in buscar(comando):
                yield Completion(nombre, start_position=-len(comando), display_meta=COMANDOS[nombre][2])
            return
        if " " not in resto:
            for opcion in OPCIONES.get(ALIAS.get(comando, comando), ()):
                if opcion.startswith(resto):
                    yield Completion(opcion, start_position=-len(resto))


def pista(texto: str) -> str:
    """Cómo se usa el comando que se está escribiendo (para la barra de abajo)."""
    partes = texto.lstrip().lstrip("/").split(" ")
    nombre = ALIAS.get(partes[0], partes[0])
    if len(partes) < 2 or nombre not in COMANDOS:
        return ""
    _, args, explicacion, ejemplo = COMANDOS[nombre]
    return f"{nombre} {args} — {explicacion} · ejemplo: {ejemplo}"


def _tabla(nombres: list[str]) -> Table:
    t = Table(border_style=SUAVE, header_style=f"bold {VERDE}", show_edge=False)
    for col in ("Comando", "Argumentos", "Qué hace"):
        t.add_column(col)
    for n in nombres:
        _, args, texto, _e = COMANDOS[n]
        t.add_row(f"[coral]/{n}[/]", seguro(args), texto)
    return t


def inicio(abierta: bool) -> None:
    """Pantalla corta: qué hacer ahora, según si la base está abierta."""
    t = Table.grid(padding=(0, 3))
    if abierta:
        filas = [("¿Te están dando indicaciones?", "/r"), ("Grabar desde ahora", "/n"),
                 ("Detener y sacar las notas", "/s"), ("Ver tus sesiones y tareas", "/sesiones  →  /ver 1"),
                 ("Preguntarle a la IA", "/preguntar 1")]
    else:
        filas = [("1. ¿Primera vez? Revisa lo instalado", "/diagnostico  →  /instalar todo"),
                 ("2. ¿Sin base de datos todavía?", "/crear-base D:\\Respaldos\\historial"),
                 ("3. Abre tu base para empezar", "/desbloquear")]
    for que, como in filas:
        t.add_row(que, f"[coral]{seguro(como)}[/]")
    consola().print(Panel.fit(t, title="¿Qué quieres hacer?", border_style=CORAL, padding=(1, 2)))
    consola().print("[suave]Escribe [/][coral]/[/][suave] y una palabra: se completa sola (Enter). "
                    "Más: /ayuda grabar · sesiones · base · ajustes · instalar · todo[/]")


def mostrar(tema: str, abierta: bool) -> None:
    """ayuda [grupo | comando | palabra | todo]"""
    tema = tema.lstrip("/").lower()
    if not tema:
        return inicio(abierta)
    if tema == "todo":
        for g in GRUPOS:
            consola().print(f"\n[acento]{g.upper()}[/]")
            consola().print(_tabla([c for c, v in COMANDOS.items() if v[0] == g]))
        return
    if tema in GRUPOS:
        consola().print(_tabla([c for c, v in COMANDOS.items() if v[0] == tema]))
        return
    nombre = ALIAS.get(tema, tema)
    if nombre in COMANDOS:
        _, args, texto, ejemplo = COMANDOS[nombre]
        consola().print(Panel.fit(f"{texto}\n\n[verde]Uso:[/]     {nombre} {seguro(args)}\n"
                                  f"[verde]Ejemplo:[/] {seguro(ejemplo)}",
                                  title=f"/{nombre}", border_style=VERDE))
        return
    parecidos = buscar(tema) or difflib.get_close_matches(tema, COMANDOS, n=3)
    consola().print(_tabla(parecidos) if parecidos else "[suave]No encontré nada. Prueba /ayuda todo.[/]")
