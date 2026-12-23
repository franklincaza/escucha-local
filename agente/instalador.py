"""Instalar y diagnosticar todo lo que usa la aplicación (comando `instalar`).

Lo pesado va en la carpeta del proyecto (D:): .venv, modelos, temporales y cachés.
Los programas instalados con winget van donde Windows los ponga (normalmente C:).
"""
from __future__ import annotations

import glob
import importlib.util
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable

from rich.table import Table

import lanzador
import mcp_registro
from consola import SUAVE, VERDE, consola, seguro
from nucleo import procesar
from nucleo.config import RAIZ

WINGET = ["winget", "install", "-e", "--accept-source-agreements", "--accept-package-agreements", "--id"]
MODELO_OLLAMA = "llama3.1:8b"


@dataclass
class Pieza:
    nombre: str
    para: str
    peso: str
    esencial: bool
    instalada: Callable[[dict], bool]
    pasos: Callable[[dict], list]  # cada paso: (comando, carpeta)


def refrescar_path() -> None:
    """winget no actualiza el PATH de esta ventana: se añaden las carpetas conocidas."""
    local = os.environ.get("LOCALAPPDATA", "")
    carpetas = [os.path.join(local, "Microsoft", "WinGet", "Links"), r"C:\Program Files\nodejs",
                os.path.join(local, "Programs", "Ollama")]
    carpetas += glob.glob(os.path.join(local, "Microsoft", "WinGet", "Packages", "*FFmpeg*", "*", "bin"))
    actuales = os.environ.get("PATH", "").split(os.pathsep)
    nuevas = [c for c in carpetas if os.path.isdir(c) and c not in actuales]
    os.environ["PATH"] = os.pathsep.join(actuales + nuevas)


def _modulos(*nombres: str) -> bool:
    try:
        return all(importlib.util.find_spec(n) for n in nombres)
    except ModuleNotFoundError:  # falta el paquete padre (pyannote.audio)
        return False


def _pip(requisitos: str) -> list:
    return [([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-r",
              os.path.join(RAIZ, "agente", requisitos)], RAIZ)]


def _npm() -> list:
    npm = shutil.which("npm") or "npm"
    web = os.path.join(RAIZ, "frontend")
    return [([npm, "install", "--no-fund", "--no-audit"], web), ([npm, "run", "build"], web)]


def _carpeta_whisper(cfg: dict) -> str:
    return os.path.join(cfg["transcripcion"]["carpeta_modelos"], "whisper")


def _hay_whisper(cfg: dict) -> bool:
    modelo = cfg["transcripcion"].get("modelo_local", "small")
    patron = os.path.join(_carpeta_whisper(cfg), f"models--*faster-whisper-{modelo}", "snapshots", "*", "model.bin")
    return bool(glob.glob(patron))


def _bajar_whisper(cfg: dict) -> list:
    codigo = "import sys; from faster_whisper.utils import download_model; " \
             "download_model(sys.argv[1], cache_dir=sys.argv[2])"
    modelo = cfg["transcripcion"].get("modelo_local", "small")
    return [([sys.executable, "-c", codigo, modelo, _carpeta_whisper(cfg)], RAIZ)]


def _hay_modelo_hablantes(cfg: dict) -> bool:
    return procesar._modelo_en_cache(cfg["hablantes"].get("modelo", "pyannote/speaker-diarization-community-1"))


def _bajar_modelo_hablantes(cfg: dict) -> list:
    codigo = (
        "import os, sys\n"
        "from huggingface_hub import snapshot_download\n"
        "from huggingface_hub.errors import GatedRepoError\n"
        "modelo, var = sys.argv[1], sys.argv[2]\n"
        "t = os.environ.get(var, '')\n"
        "if not t: sys.exit(f'Falta {var}: pégalo en .env y reinicia el agente (README, sección Separar voces).')\n"
        "try:\n"
        "    snapshot_download(modelo, token=t)\n"
        "except GatedRepoError:\n"
        "    sys.exit(f'Sin acceso al modelo (falta aceptar las condiciones o el token no es válido): abre https://huggingface.co/{modelo}, '\n"
        "             'pulsa Agree and access repository (con la cuenta del token) y reintenta.')\n"
        "except Exception as e:\n"
        "    sys.exit(f'No pude descargar {modelo} ({type(e).__name__}). Revisa que el token sea válido y tu conexión.')\n"
    )
    h = cfg["hablantes"]
    return [([sys.executable, "-c", codigo, h.get("modelo", "pyannote/speaker-diarization-community-1"),
              h.get("hf_token_env", "HF_TOKEN")], RAIZ)]


def _winget(paquete: str) -> Callable[[dict], list]:
    return lambda cfg: [([*WINGET, paquete], RAIZ)]


def _hay_modelo_ia(cfg: dict) -> bool:
    if not shutil.which("ollama"):
        return False
    try:
        r = subprocess.run(["ollama", "list"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and len(r.stdout.strip().splitlines()) > 1


PIEZAS = [
    Pieza("agente", "grabar y transcribir (librerías de Python)", "~500 MB en el proyecto", True,
          lambda c: _modulos("numpy", "faster_whisper", "rich", "prompt_toolkit", "sqlcipher3", "soundcard"),
          lambda c: _pip("requirements.txt")),
    Pieza("ffmpeg", "video de pantalla e importar archivos", "~200 MB en C:", True,
          lambda c: bool(shutil.which("ffmpeg")), _winget("Gyan.FFmpeg")),
    Pieza("node", "construir la interfaz web", "~100 MB en C:", True,
          lambda c: bool(shutil.which("npm")), _winget("OpenJS.NodeJS.LTS")),
    Pieza("web", "la interfaz en el navegador", "~100 MB en el proyecto", True,
          lambda c: os.path.isfile(os.path.join(RAIZ, "frontend", "dist", "index.html")), lambda c: _npm()),
    Pieza("whisper", "modelo de transcripción", "145 MB a 1.6 GB en modelos/", True, _hay_whisper, _bajar_whisper),
    Pieza("acceso", "ícono en el escritorio para abrir y cerrar", "nada", True,
          lambda c: sys.platform != "win32" or os.path.isfile(lanzador.ruta_acceso()),
          lambda c: [([sys.executable, lanzador.__file__, "--crear-acceso"], RAIZ)]),
    Pieza("mcp", "consultar desde VS Code (Copilot) y Claude Desktop", "nada", False,
          lambda c: mcp_registro.registrado(),
          lambda c: [([sys.executable, "-m", "mcp_registro"], os.path.join(RAIZ, "agente"))]),
    Pieza("hablantes", "separar quién habla (necesita HF_TOKEN)", "~2 GB en el proyecto", False,
          lambda c: _modulos("pyannote.audio"), lambda c: _pip("requirements-hablantes.txt")),
    Pieza("modelo-hablantes", "modelo de voces de pyannote (necesita HF_TOKEN)", "~1.5 GB en modelos/", False,
          lambda c: _hay_modelo_hablantes(c), lambda c: _bajar_modelo_hablantes(c)),
    Pieza("ollama", "notas con IA en tu PC", "~1 GB en C:", False,
          lambda c: bool(shutil.which("ollama")), _winget("Ollama.Ollama")),
    Pieza("modelo-ia", f"el modelo {MODELO_OLLAMA} para Ollama", "~5 GB (C: salvo OLLAMA_MODELS)", False,
          _hay_modelo_ia, lambda c: [(["ollama", "pull", MODELO_OLLAMA], RAIZ)]),
    Pieza("docker", "backend en Docker (opcional)", "varios GB (pide Docker Desktop)", False,
          lambda c: False, lambda c: [(["docker", "compose", "up", "-d", "--build"], RAIZ)]),
]
NOMBRES = [p.nombre for p in PIEZAS]


def diagnostico(cfg: dict) -> list[str]:
    """Muestra qué está instalado y devuelve lo esencial que falta."""
    refrescar_path()
    t = Table(border_style=SUAVE, header_style=f"bold {VERDE}")
    for col in ("Pieza", "Para qué", "Peso", "Estado"):
        t.add_column(col)
    faltan = []
    for p in PIEZAS:
        if p.nombre == "docker":
            estado = "[suave]a pedido[/]"
        elif p.instalada(cfg):
            estado = "[ok]✔ instalado[/]"
        else:
            estado = "[aviso]falta[/]" if p.esencial else "[suave]opcional[/]"
            if p.esencial:
                faltan.append(p.nombre)
        t.add_row(f"[coral]{p.nombre}[/]", p.para, p.peso, estado)
    consola().print(t)
    h = cfg["hablantes"]
    if h.get("separar", True) and not os.environ.get(h.get("hf_token_env", "HF_TOKEN")) and not _hay_modelo_hablantes(cfg):
        consola().print("[aviso]Separar voces: falta HF_TOKEN en .env (y aceptar las condiciones del modelo en huggingface.co).[/]")
    libre = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + os.sep).free / 1e9
    consola().print(f"[suave]Libre en C: {libre:.1f} GB · Instalar lo que falta: instalar todo · "
                    "Una sola pieza: instalar <nombre>[/]")
    return faltan


def correr(comando: list[str], carpeta: str) -> bool:
    """Ejecuta un paso y muestra su salida con el formato de la consola."""
    entorno = {**os.environ, "PYTHONUTF8": "1", "PYTHONPATH": RAIZ, "npm_config_cache": os.path.join(RAIZ, "tmp", "npm")}
    try:
        with subprocess.Popen(comando, cwd=carpeta, env=entorno, stdin=subprocess.DEVNULL, text=True,
                              encoding="utf-8", errors="replace",
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as p:
            for linea in p.stdout:
                if len(linea.strip()) > 2:  # fuera las animaciones de progreso de winget
                    print(f"  {linea.rstrip()}")
    except OSError as ex:
        print(f"[error] No pude ejecutar {comando[0]}: {ex}")
        return False
    return p.returncode == 0


def instalar(cfg: dict, nombre: str, confirmar: Callable[[str], bool]) -> bool:
    """Instala una pieza, o todo lo esencial que falte con 'todo'. Siempre pregunta antes."""
    refrescar_path()
    elegidas = [p for p in PIEZAS if (p.esencial if nombre == "todo" else p.nombre == nombre)]
    pendientes = [p for p in elegidas if not p.instalada(cfg)]
    if not pendientes:
        consola().print("[ok]✔ No hay nada que instalar: ya está.[/]")
        return True
    for p in pendientes:
        consola().print(f"  [coral]{p.nombre}[/] — {seguro(p.para)} [suave]({seguro(p.peso)})[/]")
    if any(p.nombre in ("ffmpeg", "node", "ollama") for p in pendientes):
        consola().print("[suave]winget aceptará las licencias de esos programas y Windows puede pedir permiso.[/]")
    if not confirmar("¿Instalar? (si/no): "):
        consola().print("[suave]No se instaló nada.[/]")
        return False
    for p in pendientes:
        print(f"  Instalando {p.nombre}...")
        for comando, carpeta in p.pasos(cfg):
            if not correr(comando, carpeta):
                print(f"[error] Falló la instalación de {p.nombre}. Revisa los mensajes de arriba.")
                return False
        refrescar_path()
        print(f"✔ {p.nombre}: listo")
    return True
