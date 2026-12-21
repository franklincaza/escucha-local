"""Registra el servidor MCP en Claude Desktop y en VS Code (comando `instalar mcp`)."""
from __future__ import annotations

import json
import os
import shutil
import sys

from nucleo.config import RAIZ

NOMBRE = "escucha-local"
SERVIDOR = os.path.join(RAIZ, "agente", "mcp_servidor.py")


def _python() -> str:
    venv = os.path.join(RAIZ, ".venv", "Scripts", "python.exe")
    return venv if os.path.isfile(venv) else sys.executable


def destinos() -> list[tuple[str, str, str]]:
    """(cliente, archivo de configuración, clave de los servidores) de lo que esté instalado."""
    roaming = os.environ.get("APPDATA", "")
    local = os.environ.get("LOCALAPPDATA", "")
    candidatos = [
        ("Claude Desktop", os.path.join(roaming, "Claude"), "claude_desktop_config.json", "mcpServers"),
        # la versión de Microsoft Store guarda su AppData aparte
        ("Claude Desktop (Store)", os.path.join(local, "Packages", "Claude_pzs8sxrjxfjjc", "LocalCache",
                                                "Roaming", "Claude"), "claude_desktop_config.json", "mcpServers"),
        ("VS Code", os.path.join(roaming, "Code", "User"), "mcp.json", "servers"),
    ]
    return [(cliente, os.path.join(carpeta, archivo), clave)
            for cliente, carpeta, archivo, clave in candidatos if carpeta and os.path.isdir(carpeta)]


def _leer(ruta: str) -> dict:
    if not os.path.isfile(ruta):
        return {}
    with open(ruta, encoding="utf-8-sig") as f:
        texto = f.read()
    return json.loads(texto) if texto.strip() else {}


def registrado() -> bool:
    encontrados = destinos()
    try:
        return bool(encontrados) and all(NOMBRE in _leer(ruta).get(clave, {}) for _, ruta, clave in encontrados)
    except (OSError, ValueError):
        return False


def registrar() -> bool:
    """Añade el servidor sin tocar los demás. Deja una copia .bak antes de escribir."""
    encontrados = destinos()
    if not encontrados:
        print("[aviso] No encontré Claude Desktop ni VS Code en este usuario.")
        return False
    bien = True
    for cliente, ruta, clave in encontrados:
        entrada = {"command": _python(), "args": [SERVIDOR]}
        if clave == "servers":
            entrada = {"type": "stdio", **entrada}
        try:
            datos = _leer(ruta)
        except (OSError, ValueError):  # p. ej. comentarios: no se arriesga a perder nada
            print(f"[aviso] No pude leer {ruta}. Añade a mano en \"{clave}\": "
                  f"{json.dumps({NOMBRE: entrada})}")
            bien = False
            continue
        datos.setdefault(clave, {})[NOMBRE] = entrada
        if os.path.isfile(ruta):
            shutil.copyfile(ruta, ruta + ".bak")
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=2)
        print(f"✔ MCP registrado en {cliente}. Reinícialo para verlo.")
    print("[aviso] Lo que consultes desde esos programas se envía a su modelo (sale de tu PC).")
    return bien


if __name__ == "__main__":
    sys.path.insert(0, RAIZ)
    sys.exit(0 if registrar() else 1)
