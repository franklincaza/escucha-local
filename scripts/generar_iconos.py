"""Genera el logo (SVG, PNG e ICO) desde una sola geometría.

Uso (necesita Pillow):  python scripts/generar_iconos.py
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

PUBLICO = Path(__file__).resolve().parent.parent / "frontend" / "public"

TINTA, VERDE, CORAL = "#132040", "#2ec4b0", "#ff6b5e"
TINTA_OSCURO = "#ede9e1"  # igual que --texto en tema oscuro

# Lienzo de 400x400. Cada marca: (ángulo horario desde las 12, radio interior, radio exterior, color)
COMPLETO = {
    "grosor": 23, "punto": 40,
    "marcas": [
        (0, 115, 178, TINTA), (15, 128, 162, TINTA), (31, 128, 182, TINTA), (45, 133, 165, VERDE),
        (61, 115, 180, TINTA), (76, 133, 165, VERDE), (90, 115, 180, TINTA), (120, 115, 178, TINTA),
        (134, 130, 165, VERDE), (150, 122, 178, TINTA), (165, 130, 162, TINTA), (180, 115, 178, TINTA),
        (195, 130, 162, TINTA), (210, 118, 180, TINTA), (225, 130, 165, VERDE), (240, 115, 178, TINTA),
        (255, 126, 164, VERDE), (270, 115, 178, TINTA), (285, 130, 165, TINTA),
    ],
    # flecha de "rescatar": curva Bézier desde la marca de las 12 hacia la izquierda
    "arco": [(200, 57), (168, 55), (138, 64), (112, 82)],
    "punta": [(120, 46), (108, 85), (148, 95)],
}

# Versión para 16-32 px: menos marcas y más gruesas, para que no se empaste
SIMPLE = {
    "grosor": 36, "grosor_flecha": 28, "punto": 58,
    "marcas": [
        (0, 118, 172, TINTA), (45, 118, 172, VERDE), (90, 118, 172, TINTA), (135, 118, 172, VERDE),
        (180, 118, 172, TINTA), (225, 118, 172, VERDE), (270, 118, 172, TINTA),
    ],
    "arco": [(200, 55), (165, 52), (128, 64), (100, 90)],
    "punta": [(104, 40), (93, 95), (149, 100)],
}


# Para la consola: con tan pocos "píxeles" la flecha necesita aire a su alrededor
CONSOLA = {
    "grosor": 24, "punto": 50,
    "marcas": [(a, 122 if i % 2 == 0 else 134, 184, VERDE if a in (60, 120, 210, 255) else TINTA)
               for i, a in enumerate((0, 30, 60, 90, 120, 150, 180, 210, 240, 255, 270))],
    "arco": [(200, 46), (160, 40), (122, 54), (92, 86)],
    "punta": [(90, 36), (84, 94), (142, 98)],
}


def _polar(angulo: float, radio: float) -> tuple[float, float]:
    a = math.radians(angulo)
    return 200 + radio * math.sin(a), 200 - radio * math.cos(a)


def _bezier(p: list[tuple[float, float]], pasos: int = 40) -> list[tuple[float, float]]:
    puntos = []
    for i in range(pasos + 1):
        t = i / pasos
        c = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t**2 * (1 - t), t**3)
        puntos.append((sum(k * q[0] for k, q in zip(c, p)), sum(k * q[1] for k, q in zip(c, p))))
    return puntos


def svg(d: dict) -> str:
    """SVG transparente; las marcas oscuras se aclaran si el sistema usa tema oscuro."""
    def clase(color: str) -> str:
        return 'class="t"' if color == TINTA else f'stroke="{color}"'

    lineas = []
    for ang, r1, r2, color in d["marcas"]:
        (x1, y1), (x2, y2) = _polar(ang, r1), _polar(ang, r2)
        lineas.append(f'<path {clase(color)} d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}"/>')
    a, b, c, e = d["arco"]
    punta = d["punta"]
    flecha = d.get("grosor_flecha", d["grosor"])
    lineas.append(f'<path class="t" stroke-width="{flecha}" d="M{a[0]} {a[1]}C{b[0]} {b[1]} {c[0]} {c[1]} {e[0]} {e[1]}"/>')
    lineas.append(f'<path class="t" stroke-width="{flecha}" d="M{punta[0][0]} {punta[0][1]}L{punta[1][0]} {punta[1][1]}L{punta[2][0]} {punta[2][1]}"/>')
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400">\n'
        f"<style>.t{{stroke:{TINTA}}}@media (prefers-color-scheme:dark){{.t{{stroke:{TINTA_OSCURO}}}}}</style>\n"
        f'<g fill="none" stroke-width="{d["grosor"]}" stroke-linecap="round" stroke-linejoin="round">\n'
        + "\n".join(lineas)
        + f'\n</g>\n<circle cx="200" cy="200" r="{d["punto"]}" fill="{CORAL}"/>\n</svg>\n'
    )


def png(d: dict, lado: int) -> Image.Image:
    """Rasteriza con sobremuestreo para que los bordes queden suaves."""
    grande = 1600
    k = grande / 400
    img = Image.new("RGBA", (grande, grande), (0, 0, 0, 0))
    lienzo = ImageDraw.Draw(img)

    def trazo(puntos: list[tuple[float, float]], color: str, grosor: float = d["grosor"]) -> None:
        r = grosor * k / 2
        for (x1, y1), (x2, y2) in zip(puntos, puntos[1:]):  # círculos encadenados: extremos redondos
            pasos = max(1, int(math.dist((x1, y1), (x2, y2)) * k / 4))
            for i in range(pasos + 1):
                x, y = (x1 + (x2 - x1) * i / pasos) * k, (y1 + (y2 - y1) * i / pasos) * k
                lienzo.ellipse((x - r, y - r, x + r, y + r), fill=color)

    for ang, r1, r2, color in d["marcas"]:
        trazo([_polar(ang, r1), _polar(ang, r2)], color)
    flecha = d.get("grosor_flecha", d["grosor"])
    trazo(_bezier(d["arco"]), TINTA, flecha)
    trazo(d["punta"], TINTA, flecha)
    p = d["punto"]
    lienzo.ellipse(((200 - p) * k, (200 - p) * k, (200 + p) * k, (200 + p) * k), fill=CORAL)
    return img.resize((lado, lado), Image.LANCZOS)


def terminal(lado: int = 36) -> str:
    """Matriz del logo para la consola: t = tinta, v = verde, c = coral, . = vacío."""
    img = png(CONSOLA, lado)
    colores = {"t": TINTA, "v": VERDE, "c": CORAL}
    rgb = {k: tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) for k, h in colores.items()}

    def letra(p: tuple) -> str:
        if p[3] < 110:
            return "."
        return min(rgb, key=lambda k: sum((a - b) ** 2 for a, b in zip(p, rgb[k])))

    filas = ["".join(letra(img.getpixel((x, y))) for x in range(lado)) for y in range(lado)]
    filas = [f for f in filas if f.strip(".")]
    return "\n".join(filas + ["." * lado] * (len(filas) % 2)) + "\n"


def fijo(svg_auto: str, tinta: str) -> str:
    """Variante con un color fijo: la interfaz elige el tema, no el sistema."""
    ini, fin = svg_auto.index("<style>"), svg_auto.index("</style>") + len("</style>")
    return svg_auto[:ini] + f"<style>.t{{stroke:{tinta}}}</style>" + svg_auto[fin:]


def main() -> None:
    PUBLICO.mkdir(parents=True, exist_ok=True)
    (PUBLICO / "logo.svg").write_text(svg(COMPLETO), encoding="utf-8")
    (PUBLICO / "logo-claro.svg").write_text(fijo(svg(COMPLETO), TINTA), encoding="utf-8")
    (PUBLICO / "logo-oscuro.svg").write_text(fijo(svg(COMPLETO), TINTA_OSCURO), encoding="utf-8")
    (PUBLICO.parent.parent / "agente" / "logo.txt").write_text(terminal(), encoding="utf-8")
    (PUBLICO / "favicon.svg").write_text(svg(SIMPLE), encoding="utf-8")

    for lado in (192, 512):
        png(COMPLETO, lado).save(PUBLICO / f"icon-{lado}.png", optimize=True)

    # iOS no admite transparencia: fondo blanco con margen
    apple = Image.new("RGB", (180, 180), "white")
    marca = png(COMPLETO, 156)
    apple.paste(marca, (12, 12), marca)
    apple.save(PUBLICO / "apple-touch-icon.png", optimize=True)

    # ICO para Windows: los tamaños pequeños usan la versión simple
    capas = [png(SIMPLE if n <= 32 else COMPLETO, n) for n in (16, 24, 32, 48, 64, 128, 256)]
    capas[-1].save(PUBLICO / "favicon.ico", sizes=[c.size for c in capas], append_images=capas[:-1])
    print(f"[info] Íconos generados en {PUBLICO}")


if __name__ == "__main__":
    main()
