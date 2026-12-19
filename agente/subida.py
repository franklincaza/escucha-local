"""Lee un formulario multipart/form-data sin cargar el archivo en memoria.

Reemplaza a `cgi.FieldStorage`, que Python 3.13 eliminó.
"""
from __future__ import annotations

import mmap
import re
import tempfile

_TROZO = 1 << 20


def _copiar(origen, destino, cantidad: int) -> None:
    while cantidad > 0:
        bloque = origen.read(min(_TROZO, cantidad))
        if not bloque:
            raise ValueError("la subida llegó incompleta")
        destino.write(bloque)
        cantidad -= len(bloque)


def leer_formulario(rfile, content_type: str, largo: int, salida) -> tuple[dict[str, str], str | None]:
    """Devuelve (campos de texto, nombre del archivo) y escribe el archivo en `salida`."""
    m = re.search(r'boundary="?([^";]+)', content_type)
    if not m or largo <= 0:
        raise ValueError("formulario inválido")
    marca = b"--" + m[1].encode()
    campos: dict[str, str] = {}
    nombre = None
    with tempfile.TemporaryFile() as cuerpo:  # en tmp/ del proyecto, no en C:
        _copiar(rfile, cuerpo, largo)
        cuerpo.flush()
        with mmap.mmap(cuerpo.fileno(), 0, access=mmap.ACCESS_READ) as datos:
            pos = datos.find(marca)
            while pos >= 0:
                fin_cab = datos.find(b"\r\n\r\n", pos)
                if fin_cab < 0:
                    break
                cabecera = datos[pos:fin_cab].decode("utf-8", errors="replace")
                ini = fin_cab + 4
                fin = datos.find(b"\r\n" + marca, ini)
                if fin < 0:
                    raise ValueError("la subida llegó incompleta")
                campo = re.search(r'\bname="([^"]*)"', cabecera)
                archivo = re.search(r'\bfilename="([^"]*)"', cabecera)
                if archivo:
                    nombre = archivo[1]
                    datos.seek(ini)
                    _copiar(datos, salida, fin - ini)
                elif campo:
                    campos[campo[1]] = datos[ini:fin].decode("utf-8", errors="replace")
                pos = fin + 2
    return campos, nombre
