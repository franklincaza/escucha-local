"""Carga de config.toml compartida por el agente (Windows) y el backend (Docker).

Las rutas relativas se resuelven contra la raíz del proyecto, así funciona igual en
D:\\App.Proyectos\\EscuchaLocal (agente) y en /app (contenedor).

Variables de entorno que sobreescriben el config (útiles en docker-compose):
  ESCUCHA_RAIZ          raíz del proyecto (por defecto, la carpeta padre de nucleo/)
  ESCUCHA_CONFIG        ruta a config.toml
  ESCUCHA_IA_BASE_URL   reemplaza [ia].base_url completo
  ESCUCHA_HOST_LOCAL    en Docker = host.docker.internal: cambia "localhost" de base_url
                        por ese host (así Ollama/LM Studio del PC siguen funcionando)
  ESCUCHA_DISPOSITIVO   cpu | cuda | auto
"""
from __future__ import annotations

import json
import os
import time

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib  # type: ignore

RAIZ = os.environ.get("ESCUCHA_RAIZ") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ruta(r: str | None, defecto: str) -> str:
    r = os.path.expanduser(r or defecto)
    return os.path.normpath(r if os.path.isabs(r) else os.path.join(RAIZ, r))


def cargar_config(ruta: str | None = None) -> dict:
    ruta = ruta or os.environ.get("ESCUCHA_CONFIG") or os.path.join(RAIZ, "config.toml")
    with open(ruta, "rb") as f:
        cfg = tomllib.load(f)
    g, t = cfg.setdefault("general", {}), cfg.setdefault("transcripcion", {})
    cfg.setdefault("audio", {})
    cfg.setdefault("video", {})
    cfg.setdefault("hablantes", {})
    cfg.setdefault("ia", {})
    cfg.setdefault("agente", {})
    cfg.setdefault("boveda", {})

    g["carpeta_salida"] = _ruta(g.get("carpeta_salida"), "grabaciones")
    os.makedirs(g["carpeta_salida"], exist_ok=True)

    # Todos los modelos (Whisper, pyannote) van aquí: nunca al disco C:
    t["carpeta_modelos"] = _ruta(t.get("carpeta_modelos"), "modelos")
    os.makedirs(t["carpeta_modelos"], exist_ok=True)
    os.environ["HF_HOME"] = t["carpeta_modelos"]
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

    if os.environ.get("ESCUCHA_IA_BASE_URL"):
        cfg["ia"]["base_url"] = os.environ["ESCUCHA_IA_BASE_URL"]
    elif os.environ.get("ESCUCHA_HOST_LOCAL") and cfg["ia"].get("base_url"):
        h = os.environ["ESCUCHA_HOST_LOCAL"]
        cfg["ia"]["base_url"] = (cfg["ia"]["base_url"]
                                 .replace("//localhost", "//" + h).replace("//127.0.0.1", "//" + h))
    if os.environ.get("ESCUCHA_DISPOSITIVO"):
        t["dispositivo"] = os.environ["ESCUCHA_DISPOSITIVO"]
    return cfg


# ---------------------------------------------------------------------
#  Estado de una sesión (sesion.json) — evita que agente y backend
#  procesen la misma sesión a la vez.
#    pendiente -> procesando -> listo | error
# ---------------------------------------------------------------------
def leer_sesion(carpeta: str) -> dict:
    with open(os.path.join(carpeta, "sesion.json"), encoding="utf-8") as f:
        return json.load(f)


def guardar_sesion(carpeta: str, meta: dict) -> None:
    tmp = os.path.join(carpeta, "sesion.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(carpeta, "sesion.json"))


def marcar_estado(carpeta: str, estado: str, error: str | None = None, quien: str = "") -> dict:
    meta = leer_sesion(carpeta)
    meta["estado"] = estado
    meta["estado_actualizado"] = time.time()
    if quien:
        meta["procesado_por"] = quien
    if error:
        meta["error"] = error
    else:
        meta.pop("error", None)
    guardar_sesion(carpeta, meta)
    return meta
