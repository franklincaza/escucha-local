"""Conector de IA genérico + notas sin IA.

proveedor = "ninguno"            -> reglas locales (sin internet, sin modelo)
proveedor = "openai_compatible"  -> cualquier API con /chat/completions
                                    (Ollama, LM Studio, OpenAI, Groq, OpenRouter, Gemini, Azure...)
proveedor = "anthropic"          -> Claude (/v1/messages)
"""
from __future__ import annotations

import os
import re

import requests

# ---------------------------------------------------------------------
#  Prompts
# ---------------------------------------------------------------------
SISTEMA = ("Eres mi asistente personal de notas. Trabajas sobre la transcripción de una sesión "
           "que grabé para mí. Responde SIEMPRE en español, en Markdown, sin inventar nada que no "
           "esté en la transcripción. Si algo es ambiguo, márcalo como '(por confirmar)'.")

PROMPTS = {
    "reunion": """Esta es la transcripción de una reunión de trabajo. "Yo" soy yo; los demás son mis
compañeros o mi jefe. Necesito poder EJECUTAR lo que me pidieron. Entrega:

## Resumen (3-5 líneas)
## Tareas para mí
Lista de checklist `- [ ]` con: qué hacer, detalle/criterio de aceptación, quién lo pidió,
fecha o plazo si se mencionó, y la marca de tiempo [mm:ss] donde se dijo.
## Tareas de otras personas
## Decisiones tomadas
## Datos clave (cifras, nombres, sistemas, enlaces, credenciales NO)
## Dudas o cosas por confirmar con mi jefe
""",
    "clase": """Esta es la transcripción de una clase. Necesito estudiar después y hacer la tarea. Entrega:

## Tema y resumen (5-8 líneas)
## Apuntes estructurados
Por secciones, con los conceptos explicados en orden y la marca [mm:ss] donde se explicó.
## Definiciones y fórmulas clave
## Ejemplos que dio el profesor
## TAREA / entregables
Checklist `- [ ]` con enunciado, formato, fecha de entrega y [mm:ss]. Si no hubo tarea, dilo.
## Fechas importantes (exámenes, entregas)
## Preguntas de repaso (5-10, con respuesta breve)
""",
}

PROMPT_PARCIAL = """Este es un FRAGMENTO ({i}/{n}) de una sesión más larga (modo: {modo}).
Extrae en viñetas concisas todo lo útil: temas, explicaciones, tareas/pedidos (con quién y [mm:ss]),
fechas, cifras y decisiones. No resumas en exceso: estas notas se combinarán después."""


# ---------------------------------------------------------------------
#  Llamadas
# ---------------------------------------------------------------------
def _key(cfg):
    nombre = cfg.get("api_key_env", "")
    if not nombre:
        return ""
    k = os.environ.get(nombre, "")
    if not k:
        raise RuntimeError(f"Falta la variable de entorno {nombre} con tu API key.")
    return k


def _modelo_auto(base_url: str, headers: dict) -> str:
    """Si no se indicó modelo, usa el primero disponible (útil con Ollama / LM Studio)."""
    r = requests.get(base_url.rstrip("/") + "/models", headers=headers, timeout=10)
    r.raise_for_status()
    modelos = [m["id"] for m in r.json().get("data", [])
               if "embed" not in m["id"].lower()]
    if not modelos:
        raise RuntimeError("No hay modelos instalados. En Ollama: ollama pull llama3.1:8b")
    print(f"  IA: usando el modelo '{modelos[0]}'")
    return modelos[0]


def completar(cfg: dict, sistema: str, usuario: str, timeout: int = 600) -> str:
    return conversar(cfg, sistema, [{"role": "user", "content": usuario}], timeout)


def conversar(cfg: dict, sistema: str, mensajes: list[dict], timeout: int = 600) -> str:
    """Envía una conversación completa: [{"role": "user" | "assistant", "content": ...}]."""
    prov = cfg.get("proveedor", "ninguno")
    if prov == "openai_compatible":
        url = cfg["base_url"].rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        k = _key(cfg)
        if k:
            headers["Authorization"] = f"Bearer {k}"
        if not cfg.get("modelo"):
            cfg["modelo"] = _modelo_auto(cfg["base_url"], headers)
        body = {"model": cfg["modelo"], "temperature": 0.2,
                "messages": [{"role": "system", "content": sistema}, *mensajes]}
        r = requests.post(url, json=body, headers=headers, timeout=timeout)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    if prov == "anthropic":
        url = cfg.get("base_url", "https://api.anthropic.com").rstrip("/") + "/v1/messages"
        headers = {"x-api-key": _key(cfg), "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}
        body = {"model": cfg["modelo"], "max_tokens": 8000, "system": sistema, "messages": mensajes}
        r = requests.post(url, json=body, headers=headers, timeout=timeout)
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"])
    raise ValueError(f"Proveedor de IA desconocido: {prov}")


def _bloques(texto: str, maximo: int) -> list[str]:
    if len(texto) <= maximo:
        return [texto]
    out, actual = [], []
    tam = 0
    for linea in texto.splitlines(keepends=True):
        if tam + len(linea) > maximo and actual:
            out.append("".join(actual))
            actual, tam = [], 0
        actual.append(linea)
        tam += len(linea)
    if actual:
        out.append("".join(actual))
    return out


def generar_notas(transcripcion: str, modo: str, cfg: dict, contexto: str = "") -> str:
    if cfg.get("proveedor", "ninguno") == "ninguno":
        return notas_sin_ia(transcripcion, modo)
    instr = PROMPTS.get(modo, PROMPTS["reunion"])
    sistema = f"{SISTEMA} {contexto}".strip()
    bloques = _bloques(transcripcion, int(cfg.get("max_caracteres_por_bloque", 24000)))
    if len(bloques) == 1:
        return completar(cfg, sistema, f"{instr}\n\n--- TRANSCRIPCIÓN ---\n{transcripcion}")
    parciales = []
    for i, b in enumerate(bloques, 1):
        print(f"  IA: fragmento {i}/{len(bloques)}...")
        p = PROMPT_PARCIAL.format(i=i, n=len(bloques), modo=modo)
        parciales.append(completar(cfg, sistema, f"{p}\n\n--- FRAGMENTO ---\n{b}"))
    juntas = "\n\n".join(f"### Parte {i}\n{p}" for i, p in enumerate(parciales, 1))
    return completar(cfg, sistema, f"{instr}\n\n(Trabaja sobre estas notas parciales de toda la sesión)\n\n{juntas}")


# ---------------------------------------------------------------------
#  Notas SIN IA: reglas simples en español
# ---------------------------------------------------------------------
_PEDIDOS = [
    r"\bnecesito\b", r"\bnecesitamos\b", r"\bhay que\b", r"\btienes que\b", r"\btiene que\b",
    r"\bpor favor\b", r"\bme (?:haces|ayudas|envías|mandas|revisas|preparas)\b", r"\bencárgate\b",
    r"\bte encargo\b", r"\bpendiente\b", r"\bqueda(?:s)? (?:a cargo|encargad[oa])\b", r"\bentrega(?:r)?\b",
    r"\bpara (?:el|la|este|esta|mañana|hoy|el lunes|el martes|el miércoles|el jueves|el viernes)\b",
    r"\bsería bueno que\b", r"\bno olvides\b", r"\bacuérdate\b", r"\brevisa\b", r"\benvía\b", r"\bmanda\b",
]
_CLASE = [
    r"\btarea\b", r"\btaller\b", r"\bentrega\b", r"\bexamen\b", r"\bparcial\b", r"\bquiz\b",
    r"\bpara la (?:próxima|siguiente) clase\b", r"\bimportante\b", r"\bva a salir\b",
    r"\bse define\b", r"\bes decir\b", r"\bla fórmula\b", r"\brecuerden\b", r"\blean\b", r"\bcapítulo\b",
]
_FECHAS = (r"\b(?:hoy|mañana|pasado mañana|lunes|martes|miércoles|jueves|viernes|sábado|domingo|"
           r"próxima semana|fin de mes|\d{1,2} de (?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
           r"septiembre|octubre|noviembre|diciembre)|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|"
           r"a las \d{1,2}(?::\d{2})?)\b")

_LINEA = re.compile(r"^\*\*\[(?P<t>[\d:]+)\] (?P<quien>[^:*]+):\*\* (?P<texto>.*)$")


def notas_sin_ia(transcripcion: str, modo: str) -> str:
    patrones = [re.compile(p, re.I) for p in (_CLASE + _PEDIDOS if modo == "clase" else _PEDIDOS)]
    fechas = re.compile(_FECHAS, re.I)
    tareas, con_fecha, tiempos = [], [], {}
    for linea in transcripcion.splitlines():
        m = _LINEA.match(linea.strip())
        if not m:
            continue
        t, quien, texto = m["t"], m["quien"].strip(), m["texto"].strip()
        tiempos[quien] = tiempos.get(quien, 0) + len(texto.split())
        if any(p.search(texto) for p in patrones):
            tareas.append(f"- [ ] {texto}  _({quien}, [{t}])_")
        for f in sorted(set(x.lower() for x in fechas.findall(texto))):
            con_fecha.append(f"- **{f}** → {texto}  _([{t}])_")
    titulo = "Posibles tareas / puntos importantes" if modo == "clase" else "Posibles tareas y pedidos"
    total = sum(tiempos.values()) or 1
    partes = "\n".join(f"- {q}: {round(100 * n / total)}% de las palabras" for q, n in
                       sorted(tiempos.items(), key=lambda x: -x[1]))
    return (
        "> Notas generadas **sin IA** (reglas). Revisa la transcripción completa para el contexto.\n"
        "> Para notas más completas configura un proveedor en `[ia]` de config.toml.\n\n"
        f"## {titulo}\n" + ("\n".join(tareas) or "_No detecté frases de tarea._") + "\n\n"
        "## Fechas y plazos mencionados\n" + ("\n".join(con_fecha) or "_No detecté fechas._") + "\n\n"
        "## Participación\n" + (partes or "_Sin datos._") + "\n"
    )
