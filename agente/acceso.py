"""Acceso remoto (Tailscale serve = HTTPS): token obligatorio solo para peticiones que llegan por proxy.

`tailscale serve` reenvía desde 127.0.0.1, así que el agente las vería como locales. Por eso se
detectan las cabeceras que añade el proxy: si están, se exige el token (ESCUCHA_TOKEN en .env).
Las peticiones directas desde este PC siguen sin token.
"""
from __future__ import annotations

import hmac
import os
import urllib.parse
from http.cookies import SimpleCookie

COOKIE = "escucha_token"
CABECERAS_PROXY = ("X-Forwarded-For", "Forwarded", "X-Forwarded-Host", "Tailscale-User-Login")
MIN_TOKEN = 16

PERMITIDO, DENEGADO_SIN_TOKEN, NO_AUTORIZADO, ENTRAR = "ok", "sin_token", "no_autorizado", "entrar"


def token_configurado() -> str:
    t = os.environ.get("ESCUCHA_TOKEN", "").strip()
    return t if len(t) >= MIN_TOKEN else ""


def es_remota(headers) -> bool:
    return any(headers.get(c) for c in CABECERAS_PROXY)


def _iguales(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def evaluar(headers, metodo: str, ruta_completa: str) -> str:
    """PERMITIDO | DENEGADO_SIN_TOKEN | NO_AUTORIZADO | ENTRAR (GET con ?token= válido: poner cookie)."""
    if not es_remota(headers):
        return PERMITIDO
    token = token_configurado()
    if not token:
        return DENEGADO_SIN_TOKEN
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(ruta_completa).query).get("token", [""])[0]
    if metodo == "GET" and q and _iguales(q, token):  # renueva la cookie aunque ya hubiera una
        return ENTRAR
    auth = headers.get("Authorization", "")
    if auth.startswith("Bearer ") and _iguales(auth[7:].strip(), token):
        return PERMITIDO
    galleta = SimpleCookie(headers.get("Cookie", "")).get(COOKIE)
    if galleta and _iguales(galleta.value, token):
        return PERMITIDO
    return NO_AUTORIZADO


def cabecera_cookie(headers=None) -> str:
    """`Secure` solo si la petición llegó por HTTPS; si no, el navegador descarta la cookie."""
    https = (headers.get("X-Forwarded-Proto", "") if headers else "").lower() == "https"
    return (f"{COOKIE}={token_configurado()}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax"
            + ("; Secure" if https else ""))
