"""Importa las transcripciones que exporta Microsoft Teams (.vtt o .docx).

Cada archivo se convierte en una sesión normal (sin audio): así las notas, el renombrado
de hablantes y la base de datos cifrada funcionan igual que con una grabación.
Solo usa la biblioteca estándar, para correr igual en Windows y en Docker.
"""
from __future__ import annotations

import datetime as dt
import html
import io
import os
import re
import unicodedata
import zipfile
from xml.etree import ElementTree

from nucleo.config import guardar_sesion

EXTENSIONES = (".vtt", ".docx")
MAXIMO = 20 * (1 << 20)  # una transcripción de varias horas no llega a 1 MB
_MAXIMO_XML = 50 * (1 << 20)
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

_HORA = r"(?:\d{1,2}:)?\d{1,2}:\d{1,2}(?:[.,]\d{1,3})?"
_FLECHA = re.compile(rf"^\s*({_HORA})\s*-->\s*({_HORA})")
_VOZ = re.compile(r"<v(?:\.[^\s>]*)?\s+([^>]+)>")
_ETIQUETA = re.compile(r"<[^>]+>")
# Encabezado de cada turno en el .docx: "Nombre Apellido   1:02"
_TURNO = re.compile(r"^(?P<quien>\S.{0,79}?)(?P<sep>\s+)(?P<t>(?:\d{1,2}:)?\d{1,2}:\d{2})\s*$")
_AVISO = re.compile(r"(started|stopped) transcription\.?$|"
                    r"(inició|detuvo|comenzó|finalizó|ha iniciado|ha detenido) la transcripción\.?$", re.I)
_SELLO = re.compile(r"[-_ ](\d{8})_(\d{6})(UTC)?")
_COLA = re.compile(r"[-_ ]*(Meeting Recording|Meeting Transcript|Grabación de la reunión|"
                   r"Transcripción de la reunión)\s*$", re.I)


class ErrorTeams(ValueError):
    """Error con un mensaje apto para mostrar al usuario."""


def es_transcripcion(nombre: str) -> bool:
    return os.path.splitext(nombre)[1].lower() in EXTENSIONES


def _segundos(hora: str) -> float:
    total = 0.0
    for parte in hora.replace(",", ".").split(":"):
        total = total * 60 + float(parte)
    return total


def _nombre(quien: str) -> str:
    # ":" y "*" romperían el formato "**[mm:ss] Nombre:** texto" de la transcripción
    return " ".join(quien.replace(":", " ").replace("*", " ").split()) or "Otros"


def _segmento(ini: float, fin: float | None, quien: str, texto: str) -> dict:
    return {"ini": ini, "fin": fin, "quien": _nombre(quien), "texto": " ".join(texto.split())}


# ---------------------------------------------------------------------
#  .vtt
# ---------------------------------------------------------------------
def _leer_vtt(datos: bytes) -> list[dict]:
    try:
        texto = datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = datos.decode("cp1252", errors="replace")
    segs = []
    for bloque in re.split(r"\n\s*\n", texto.replace("\r\n", "\n").replace("\r", "\n")):
        lineas = bloque.strip().split("\n")
        for i, linea in enumerate(lineas):
            m = _FLECHA.match(linea)
            if not m:
                continue
            cuerpo = " ".join(lineas[i + 1:])
            voz = _VOZ.search(cuerpo)
            dicho = html.unescape(_ETIQUETA.sub("", cuerpo)).strip()
            if dicho:
                quien = html.unescape(voz[1]) if voz else "Otros"
                segs.append(_segmento(_segundos(m[1]), _segundos(m[2]), quien, dicho))
            break
    return segs


# ---------------------------------------------------------------------
#  .docx
# ---------------------------------------------------------------------
def _parrafos_docx(datos: bytes) -> list[list[str]]:
    """Cada párrafo como lista de líneas (Teams separa nombre y texto con saltos de línea)."""
    try:
        with zipfile.ZipFile(io.BytesIO(datos)) as z:
            if z.getinfo("word/document.xml").file_size > _MAXIMO_XML:
                raise ErrorTeams("El documento es demasiado grande para ser una transcripción.")
            raiz = ElementTree.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError):
        raise ErrorTeams("El archivo no es un .docx válido.") from None
    parrafos = []
    for p in raiz.iter(f"{_W}p"):
        trozos = []
        for corrida in p.iter(f"{_W}r"):  # solo dentro de corridas: <w:tab> también define topes
            for e in corrida:
                if e.tag == f"{_W}t":
                    trozos.append(e.text or "")
                elif e.tag == f"{_W}tab":
                    trozos.append("\t")
                elif e.tag in (f"{_W}br", f"{_W}cr"):
                    trozos.append("\n")
        lineas = [x.strip() for x in "".join(trozos).split("\n") if x.strip()]
        if lineas:
            parrafos.append(lineas)
    return parrafos


def _leer_docx(datos: bytes) -> list[dict]:
    """Acepta los dos diseños de Teams: "Nombre  m:ss" + texto, o "inicio --> fin" + nombre + texto."""
    turnos: list[dict] = []
    actual = None
    for lineas in _parrafos_docx(datos):
        for i, linea in enumerate(lineas):
            flecha = _FLECHA.match(linea)
            turno = None if flecha else _TURNO.match(linea)
            # con un solo espacio solo vale si abre el párrafo y debajo viene lo dicho
            if turno and not (len(turno["sep"]) > 1 or "\t" in turno["sep"] or (i == 0 and len(lineas) > 1)):
                turno = None
            if flecha:
                actual = {"ini": _segundos(flecha[1]), "fin": _segundos(flecha[2]), "quien": None, "texto": []}
                turnos.append(actual)
            elif turno:
                actual = {"ini": _segundos(turno["t"]), "fin": None, "quien": turno["quien"], "texto": []}
                turnos.append(actual)
            elif actual is None or _AVISO.search(linea):
                continue  # título, fecha, duración y avisos de Teams
            elif actual["quien"] is None:
                actual["quien"] = linea
            else:
                actual["texto"].append(linea)
    return [_segmento(t["ini"], t["fin"], t["quien"] or "Otros", " ".join(t["texto"]))
            for t in turnos if t["texto"]]


# ---------------------------------------------------------------------
#  segmentos y sesión
# ---------------------------------------------------------------------
def leer(nombre: str, datos: bytes) -> list[dict]:
    """Transcripción de Teams -> segmentos {ini, fin, quien, texto}."""
    if not es_transcripcion(nombre):
        raise ErrorTeams("Solo se aceptan transcripciones .vtt o .docx.")
    if len(datos) > MAXIMO:
        raise ErrorTeams("El archivo es demasiado grande para ser una transcripción.")
    segs = _leer_vtt(datos) if nombre.lower().endswith(".vtt") else _leer_docx(datos)
    if not segs:
        raise ErrorTeams("No encontré intervenciones. ¿Es la transcripción descargada desde Teams?")
    for i, s in enumerate(segs):  # el .docx no trae el final: llega hasta el siguiente turno
        if s["fin"] is None:
            siguiente = segs[i + 1]["ini"] if i + 1 < len(segs) else s["ini"] + len(s["texto"].split()) / 2.5
            s["fin"] = max(siguiente, s["ini"])
    return segs


def _sin_tildes(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not unicodedata.combining(c))


def marcar_mis_intervenciones(segs: list[dict], mi_nombre: str, etiqueta: str) -> None:
    """Cambia mi nombre de Teams por "Yo" para que las tareas salgan a mi nombre."""
    buscadas = set(_sin_tildes(mi_nombre).split())
    if not buscadas:
        return
    for s in segs:
        if buscadas <= set(_sin_tildes(s["quien"]).replace(",", " ").split()):
            s["quien"] = etiqueta


def _titulo_y_fecha(nombre: str) -> tuple[str, float]:
    """Teams suele nombrar "Reunión-20261215_140000UTC-Meeting Recording.vtt"."""
    titulo = os.path.splitext(os.path.basename(nombre.replace("\\", "/")))[0]
    inicio = dt.datetime.now()
    m = _SELLO.search(titulo)
    if m:
        try:
            fecha = dt.datetime.strptime(m[1] + m[2], "%Y%m%d%H%M%S")
            if m[3]:
                fecha = fecha.replace(tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None)
            inicio, titulo = fecha, titulo[:m.start()] + titulo[m.end():]
        except ValueError:
            pass
    titulo = _COLA.sub("", titulo).strip(" -_")
    return titulo or "Reunión de Teams", inicio.timestamp()


def crear_sesion(base: str, nombre: str, datos: bytes, modo: str = "reunion") -> str:
    """Valida el archivo y crea la sesión en estado "pendiente". Devuelve su id."""
    segs = leer(nombre, datos)  # antes de crear nada: si está mal, no queda basura
    titulo, inicio = _titulo_y_fecha(nombre)
    momento = dt.datetime.fromtimestamp(inicio)
    sid_base = momento.strftime("%Y-%m-%d_%H%M") + f"_{modo}_teams"
    sid, i = sid_base, 2
    while os.path.exists(os.path.join(base, sid)):
        sid, i = f"{sid_base}_{i}", i + 1
    carpeta = os.path.join(base, sid)
    os.makedirs(carpeta)
    original = "teams" + os.path.splitext(nombre)[1].lower()
    with open(os.path.join(carpeta, original), "wb") as f:
        f.write(datos)
    guardar_sesion(carpeta, {
        "modo": modo, "titulo": titulo, "inicio": inicio,
        "inicio_legible": momento.strftime("%Y-%m-%d %H:%M"),
        "duracion": max(s["fin"] for s in segs), "pistas": {},
        "fuente": "teams", "transcripcion_original": original, "estado": "pendiente"})
    return sid
