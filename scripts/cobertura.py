"""Política de cobertura: el 80 % de las líneas de Python que cambia un commit debe estar probado.

Lo usa el hook `.githooks/pre-commit`. También se puede correr a mano:

    .venv\\Scripts\\python scripts\\cobertura.py            # lo que está en el área de preparación (git add)
    .venv\\Scripts\\python scripts\\cobertura.py --total     # informe de toda la suite, sin bloquear

Solo cuentan los archivos de agente/, nucleo/ y backend/ (no tests/). Si el commit no toca
ninguno, no corre nada. `coverage` y las dependencias del backend se instalan solas en tmp/deps
(gitignored, sin caché en C:).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

MINIMO = 80.0
CARPETAS = ("agente", "nucleo", "backend")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEPS = os.path.join(RAIZ, "tmp", "deps")
JSON = os.path.join(RAIZ, "tmp", "coverage.json")
PAQUETES = ["coverage", "fastapi", "httpx", "python-multipart"]


def _entorno() -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (DEPS, env.get("PYTHONPATH", "")) if p)
    env["COVERAGE_FILE"] = os.path.join(RAIZ, "tmp", ".coverage")
    return env


def _asegurar_dependencias():
    probar = [sys.executable, "-c", "import coverage, fastapi, httpx, multipart"]
    if subprocess.run(probar, env=_entorno(), capture_output=True).returncode == 0:
        return
    print("[info] Instalando coverage y dependencias del backend en tmp/deps (una sola vez)...")
    os.makedirs(DEPS, exist_ok=True)
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-q", "--target", DEPS,
                        *PAQUETES])
    if r.returncode:
        sys.exit("[error] No pude instalar las dependencias de cobertura.")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True,
                          encoding="utf-8").stdout


def lineas_cambiadas() -> dict[str, set[int]]:
    """{archivo: líneas añadidas o modificadas} del área de preparación, solo código de la app."""
    salida = _git("diff", "--cached", "-U0", "--diff-filter=ACM", "--", *[f"{c}/**/*.py" for c in CARPETAS],
                  *[f"{c}/*.py" for c in CARPETAS])
    cambios: dict[str, set[int]] = {}
    actual = None
    for linea in salida.splitlines():
        if linea.startswith("+++ b/"):
            actual = linea[6:]
            cambios.setdefault(actual, set())
        elif linea.startswith("@@") and actual:
            m = re.search(r"\+(\d+)(?:,(\d+))?", linea)
            ini, n = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            cambios[actual].update(range(ini, ini + n))
    return {a: ls for a, ls in cambios.items() if ls}


def correr_suite() -> bool:
    os.makedirs(os.path.dirname(JSON), exist_ok=True)
    env = _entorno()
    r = subprocess.run([sys.executable, "-m", "coverage", "run", f"--source={','.join(CARPETAS)}",
                        "-m", "unittest", "discover", "tests"], cwd=RAIZ, env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        print(r.stdout[-3000:], r.stderr[-3000:])
        print("[error] Las pruebas fallan: arréglalas antes de hacer commit.")
        return False
    subprocess.run([sys.executable, "-m", "coverage", "json", "-q", "-o", JSON], cwd=RAIZ, env=env, check=True)
    return True


def _datos() -> dict:
    with open(JSON, encoding="utf-8") as f:
        return {k.replace("\\", "/"): v for k, v in json.load(f)["files"].items()}


def informe_total() -> int:
    if not correr_suite():
        return 1
    d = _datos()
    print(f"{'archivo':32} {'líneas':>7} {'sin probar':>11} {'cobertura':>10}")
    tot = cub = 0
    for nombre, v in sorted(d.items()):
        n, c = len(v["executed_lines"]) + len(v["missing_lines"]), len(v["executed_lines"])
        tot, cub = tot + n, cub + c
        print(f"{nombre:32} {n:7} {n - c:11} {100 * c / max(n, 1):9.0f}%")
    print(f"{'TOTAL':32} {tot:7} {tot - cub:11} {100 * cub / max(tot, 1):9.0f}%")
    return 0


def verificar_commit() -> int:
    cambios = lineas_cambiadas()
    if not cambios:
        print("[cobertura] El commit no cambia código de agente/, nucleo/ ni backend/: nada que medir.")
        return 0
    print(f"[cobertura] Corriendo las pruebas para medir {len(cambios)} archivo(s) cambiados...")
    if not correr_suite():
        return 1
    d = _datos()
    total = cubiertas = 0
    sin_probar: dict[str, list[int]] = {}
    for archivo, lineas in cambios.items():
        v = d.get(archivo)
        if v is None:  # nunca se importó en las pruebas: todo su código nuevo cuenta como sin probar
            ejecutables = lineas
            falta = sorted(lineas)
        else:
            ejecutables = lineas & (set(v["executed_lines"]) | set(v["missing_lines"]))
            falta = sorted(lineas & set(v["missing_lines"]))
        total += len(ejecutables)
        cubiertas += len(ejecutables) - len(falta)
        if falta:
            sin_probar[archivo] = falta
    if total == 0:
        print("[cobertura] Los cambios no tienen líneas ejecutables (comentarios o textos): OK.")
        return 0
    pct = 100 * cubiertas / total
    print(f"[cobertura] Líneas nuevas o modificadas probadas: {cubiertas}/{total} = {pct:.0f} % (mínimo {MINIMO:.0f} %)")
    if pct >= MINIMO:
        return 0
    print("\n  [ERROR] Cobertura insuficiente: agrega pruebas en tests/ para estas líneas:")
    for archivo, ls in sin_probar.items():
        print(f"    {archivo}: {', '.join(map(str, ls[:25]))}{' ...' if len(ls) > 25 else ''}")
    print("\n  Cómo correr las pruebas a mano: docs/pruebas.md\n")
    return 1


if __name__ == "__main__":
    _asegurar_dependencias()
    sys.exit(informe_total() if "--total" in sys.argv else verificar_commit())
