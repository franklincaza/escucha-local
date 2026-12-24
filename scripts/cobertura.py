"""Política de calidad: las pruebas deben pasar y la cobertura TOTAL del código debe ser >= 95 %.

Lo usa el hook `.githooks/pre-commit`. También se puede correr a mano:

    .venv\\Scripts\\python scripts\\cobertura.py            # verifica lo que está en el área de preparación
    .venv\\Scripts\\python scripts\\cobertura.py --total     # informe por archivo, sin bloquear

Se mide agente/, nucleo/ y backend/ (no tests/). Reglas por commit:
  - toca código de esas carpetas  -> pruebas OK y cobertura total >= 95 %
  - toca solo tests/ o scripts/*.py -> pruebas OK (así se puede subir la cobertura commit a commit)
  - no toca Python                 -> no corre nada
`coverage` y las dependencias del backend se instalan solas en tmp/deps (gitignored, sin caché en C:).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

MINIMO = 95.0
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


def archivos_preparados() -> list[str]:
    r = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"], cwd=RAIZ,
                       capture_output=True, text=True, encoding="utf-8")
    return [a.strip() for a in r.stdout.splitlines() if a.strip().endswith(".py")]


def correr_suite() -> bool:
    os.makedirs(os.path.dirname(JSON), exist_ok=True)
    env = _entorno()
    r = subprocess.run([sys.executable, "-m", "coverage", "run", f"--source={','.join(CARPETAS)}",
                        "-m", "unittest", "discover", "tests"], cwd=RAIZ, env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        print(r.stdout[-3000:], r.stderr[-3000:])
        print("\n  [ERROR] Las pruebas fallan: arréglalas antes de hacer commit.\n")
        return False
    subprocess.run([sys.executable, "-m", "coverage", "json", "-q", "-o", JSON], cwd=RAIZ, env=env, check=True)
    return True


def _resumen() -> tuple[int, int, list[tuple[str, int, int]]]:
    """(líneas, probadas, [(archivo, líneas, probadas)]) de todo el código medido."""
    with open(JSON, encoding="utf-8") as f:
        datos = json.load(f)["files"]
    filas = []
    for nombre, v in sorted(datos.items()):
        n, c = len(v["executed_lines"]) + len(v["missing_lines"]), len(v["executed_lines"])
        filas.append((nombre.replace("\\", "/"), n, c))
    return sum(f[1] for f in filas), sum(f[2] for f in filas), filas


def informe_total() -> int:
    if not correr_suite():
        return 1
    tot, cub, filas = _resumen()
    print(f"{'archivo':32} {'líneas':>7} {'sin probar':>11} {'cobertura':>10}")
    for nombre, n, c in filas:
        print(f"{nombre:32} {n:7} {n - c:11} {100 * c / max(n, 1):9.0f}%")
    print(f"{'TOTAL':32} {tot:7} {tot - cub:11} {100 * cub / max(tot, 1):9.1f}%  (mínimo {MINIMO:.0f} %)")
    return 0


def verificar_commit() -> int:
    py = archivos_preparados()
    toca_codigo = any(a.split("/")[0] in CARPETAS for a in py)
    toca_pruebas = any(a.startswith(("tests/", "scripts/")) for a in py)
    if not toca_codigo and not toca_pruebas:
        print("[cobertura] El commit no cambia Python: nada que medir.")
        return 0
    print("[cobertura] Corriendo las pruebas...")
    if not correr_suite():
        return 1
    tot, cub, filas = _resumen()
    pct = 100 * cub / max(tot, 1)
    print(f"[cobertura] Cobertura total: {cub}/{tot} líneas = {pct:.1f} % (mínimo {MINIMO:.0f} %)")
    if not toca_codigo:
        print("[cobertura] Solo cambian pruebas o scripts: se exigen pruebas OK, no el 95 %.")
        return 0
    if pct >= MINIMO:
        return 0
    print(f"\n  [ERROR] Cobertura insuficiente ({pct:.1f} % < {MINIMO:.0f} %). Peor cubiertos:")
    for nombre, n, c in sorted(filas, key=lambda f: f[2] - f[1])[:8]:
        print(f"    {nombre:32} {n - c:5} líneas sin probar ({100 * c / max(n, 1):.0f} %)")
    print("\n  Agrega pruebas en tests/. Cómo correrlas a mano: docs/pruebas.md\n")
    return 1


if __name__ == "__main__":
    _asegurar_dependencias()
    sys.exit(informe_total() if "--total" in sys.argv else verificar_commit())
