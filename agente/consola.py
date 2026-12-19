"""Estilo de la consola: logo, colores de la aplicación y logs con color.

Los `print()` de todo el proyecto no cambian: `activar_logs()` envuelve la salida
y pinta cada línea según su prefijo ([aviso], [error], ●, ■...).
"""
from __future__ import annotations

import datetime as dt
import io
import os
import re
import sys
import threading

from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich.text import Text
from rich.theme import Theme

AQUI = os.path.dirname(os.path.abspath(__file__))

CORAL, VERDE, CREMA, VIOLETA = "#ff6b5e", "#2ec4b0", "#ede9e1", "#8f83ff"
SUAVE, AMBAR, ROJO = "#8c8880", "#e0a040", "#ff4d5e"

TEMA = Theme({
    "marca": f"bold {CREMA}", "coral": CORAL, "verde": VERDE, "suave": SUAVE,
    "acento": VIOLETA, "aviso": AMBAR, "error": f"bold {ROJO}", "ok": f"bold {VERDE}",
    "markdown.h1": f"bold {CORAL}", "markdown.h2": f"bold {VERDE}", "markdown.h3": f"bold {VIOLETA}",
    "markdown.item.bullet": VERDE, "markdown.code": VIOLETA, "markdown.block_quote": SUAVE,
})

# (expresión, icono, estilo): gana la primera que coincida
REGLAS = [
    (r"^\s*\[error\]|^Traceback|\bError\b", "✖", "error"),
    (r"^\s*\[aviso\]", "▲", "aviso"),
    (r"^●", "", f"bold {CORAL}"),
    (r"^■", "", f"bold {VIOLETA}"),
    (r"^✔|^\s*Listo\b|: ok$|activos$", "✔", "ok"),
    (r"^\s*\[info\]", "ℹ", "acento"),
    (r"^\s*(Transcribiendo|Separando|Generando|Procesando|Cargando|IA:|->)", "⟳", "verde"),
    (r"^\s*(Audio abierto|Backend de audio|microfono:|sistema:|Interfaz:)", "♪", "suave"),
]


def pintar(linea: str, hora: str) -> Text:
    """Convierte una línea de log en texto con hora, icono y color."""
    for patron, icono, estilo in REGLAS:
        if re.search(patron, linea):
            break
    else:
        icono, estilo = "·", ""
    limpio = re.sub(r"^\s*\[(aviso|error|info)\]\s*", "", linea).strip()
    if icono == "✔":
        limpio = limpio.removeprefix("✔").strip()
    texto = Text(f"{hora} ", style="suave")
    texto.append(f"{icono + ' ' if icono else ''}{limpio}", style=estilo)
    return texto


def crear_consola(salida, ancho: int | None = None) -> Console:
    return Console(file=salida, theme=TEMA, force_terminal=salida.isatty(), legacy_windows=False,
                   highlight=False, width=ancho)


class SalidaColor(io.TextIOBase):
    """Envoltorio de stdout/stderr que colorea línea por línea (seguro entre hilos)."""

    def __init__(self, destino):
        self.destino = destino
        self._pendiente: dict[int, str] = {}  # cada hilo arma sus propias líneas
        self._lock = threading.Lock()

    @property
    def encoding(self):
        return getattr(self.destino, "encoding", "utf-8")

    def isatty(self) -> bool:
        return self.destino.isatty()

    def writable(self) -> bool:
        return True

    def write(self, s: str) -> int:
        hilo = threading.get_ident()
        with self._lock:
            *lineas, resto = (self._pendiente.pop(hilo, "") + s.replace("\r", "\n")).split("\n")
            if resto:
                self._pendiente[hilo] = resto
            for linea in lineas:
                if linea.strip():
                    self._emitir(linea)
        return len(s)

    def _emitir(self, linea: str) -> None:
        bufer = crear_consola(self.destino, ancho=_ancho())
        with bufer.capture() as cap:
            bufer.print(pintar(linea, dt.datetime.now().strftime("%H:%M:%S")), soft_wrap=True)
        self.destino.write(cap.get())

    def flush(self) -> None:
        self.destino.flush()


def _ancho() -> int:
    try:
        return os.get_terminal_size().columns
    except OSError:
        return 100


def preparar_terminal() -> None:
    """UTF-8 y colores ANSI también en la consola clásica de Windows."""
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if sys.platform == "win32":
        os.system("")  # activa el modo VT


def consola() -> Console:
    """Consola para tablas y paneles: escribe directo, sin pasar por el coloreado de logs."""
    salida = sys.stdout.destino if isinstance(sys.stdout, SalidaColor) else sys.stdout
    return crear_consola(salida, ancho=_ancho())


def logo() -> Text:
    """Dibuja agente/logo.txt con medios bloques: dos píxeles por carácter."""
    colores = {"t": CREMA, "v": VERDE, "c": CORAL}
    try:
        with open(os.path.join(AQUI, "logo.txt"), encoding="utf-8") as f:
            filas = f.read().split()
    except OSError:
        return Text("●", style=CORAL)
    texto = Text()
    for arriba, abajo in zip(filas[::2], filas[1::2]):
        for a, b in zip(arriba, abajo):
            if a == "." and b == ".":
                texto.append(" ")
            elif a == ".":
                texto.append("▄", style=colores[b])
            else:
                fondo = f" on {colores[b]}" if b != "." else ""
                texto.append("▀", style=colores[a] + fondo)
        texto.append("\n")
    return texto


def portada(datos: list[tuple[str, str]]) -> None:
    """Logo a la izquierda y, al lado, el nombre y los datos del arranque."""
    info = Text("\n\n\n")
    info.append("ESCUCHA LOCAL\n", style="marca")
    info.append("solo para ti · nada sale de tu PC\n\n", style="suave")
    for clave, valor in datos:
        info.append(f"{clave:<10}", style="verde")
        info.append(f"{valor}\n")
    c = consola()
    if c.width < 80:
        c.print(logo())
        c.print(info)
        return
    rejilla = Table.grid(padding=(0, 4))
    rejilla.add_row(logo(), info)
    c.print(rejilla)


def seguro(texto: object) -> str:
    """Escapa títulos y textos del usuario para que Rich no los lea como formato."""
    return escape(str(texto))


def activar_logs() -> None:
    sys.stdout = SalidaColor(sys.stdout)
    sys.stderr = SalidaColor(sys.stderr)
