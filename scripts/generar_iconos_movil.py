"""Genera los iconos de la app móvil (movil/assets/images) desde la misma geometría del logo web.

Uso (necesita Pillow):  .venv\\Scripts\\python scripts\\generar_iconos_movil.py
Fondo de marca = TINTA; las marcas oscuras del logo se aclaran (TINTA_OSCURO) para verse sobre él.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generar_iconos as g  # noqa: E402

SALIDA = Path(__file__).resolve().parent.parent / "movil" / "assets" / "images"


def _hex(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]


def logo_claro(lado: int) -> Image.Image:
    """Logo con la tinta aclarada (para fondos oscuros), conservando el verde y el coral."""
    img = g.png(g.COMPLETO, lado)
    destino = {g.TINTA: _hex(g.TINTA_OSCURO), g.VERDE: _hex(g.VERDE), g.CORAL: _hex(g.CORAL)}
    origen = {k: _hex(k) for k in destino}
    px = img.load()
    for y in range(lado):
        for x in range(lado):
            r, gg, b, a = px[x, y]
            if a:
                k = min(origen, key=lambda c: sum((u - v) ** 2 for u, v in zip((r, gg, b), origen[c])))
                px[x, y] = (*destino[k], a)
    return img


def sobre_fondo(logo: Image.Image, lado: int, escala: float) -> Image.Image:
    lienzo = Image.new("RGBA", (lado, lado), (*_hex(g.TINTA), 255))
    n = int(lado * escala)
    lienzo.alpha_composite(logo.resize((n, n), Image.LANCZOS), ((lado - n) // 2, (lado - n) // 2))
    return lienzo


def centrado(logo: Image.Image, lado: int, escala: float) -> Image.Image:
    lienzo = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
    n = int(lado * escala)
    lienzo.alpha_composite(logo.resize((n, n), Image.LANCZOS), ((lado - n) // 2, (lado - n) // 2))
    return lienzo


def main() -> None:
    SALIDA.mkdir(parents=True, exist_ok=True)
    logo = logo_claro(1024)
    sobre_fondo(logo, 1024, 0.86).convert("RGB").save(SALIDA / "icon.png")
    centrado(logo, 1024, 0.62).save(SALIDA / "android-icon-foreground.png")  # zona segura del icono adaptable
    Image.new("RGBA", (1024, 1024), (*_hex(g.TINTA), 255)).save(SALIDA / "android-icon-background.png")
    mono = centrado(logo, 1024, 0.62)
    mono.putdata([(255, 255, 255, p[3]) for p in mono.getdata()])
    mono.save(SALIDA / "android-icon-monochrome.png")
    centrado(logo, 1024, 0.9).save(SALIDA / "splash-icon.png")
    sobre_fondo(logo, 48, 0.92).convert("RGB").save(SALIDA / "favicon.png")
    logo.resize((256, 256), Image.LANCZOS).save(SALIDA / "logo.png")
    print("Iconos de la app móvil generados en", SALIDA)


if __name__ == "__main__":
    main()
