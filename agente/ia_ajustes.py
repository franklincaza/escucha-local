"""Llaves de API guardadas desde la web (sin que el usuario toque .env).

La llave se escribe en `.env` (gitignored) y se carga en `os.environ` al instante.
Nunca se devuelve a la web: solo se informa si existe.
"""
from __future__ import annotations

import os
import re

NOMBRE_OK = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
LLAVE_OK = re.compile(r"^\S{1,500}$")


def hay_llave(nombre: str) -> bool:
    return bool(nombre) and bool(os.environ.get(nombre))


def guardar_llave(ruta_env: str, nombre: str, valor: str) -> None:
    """Escribe (o borra, si `valor` está vacío) NOMBRE=valor en .env conservando el resto del archivo."""
    if not NOMBRE_OK.match(nombre or ""):
        raise ValueError("El nombre de la variable debe ir en MAYÚSCULAS, por ejemplo ANTHROPIC_API_KEY.")
    valor = (valor or "").strip()
    if valor and not LLAVE_OK.match(valor):
        raise ValueError("La llave no puede tener espacios ni saltos de línea.")
    lineas: list[str] = []
    if os.path.isfile(ruta_env):
        with open(ruta_env, encoding="utf-8") as f:
            lineas = f.read().splitlines()
    nuevas, puesta = [], False
    for ln in lineas:
        if ln.split("=", 1)[0].strip() == nombre and "=" in ln and not ln.lstrip().startswith("#"):
            if valor and not puesta:
                nuevas.append(f"{nombre}={valor}")
                puesta = True
            continue
        nuevas.append(ln)
    if valor and not puesta:
        nuevas.append(f"{nombre}={valor}")
    tmp = ruta_env + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(nuevas) + ("\n" if nuevas else ""))
    os.replace(tmp, ruta_env)
    if valor:
        os.environ[nombre] = valor
    else:
        os.environ.pop(nombre, None)
