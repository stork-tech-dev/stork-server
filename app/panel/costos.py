"""Lee el comentario de costos que escribe el motor. El formato es un contrato con stork-agents/scripts/costos.py."""
import base64
import json
import re

MARCA = "<!-- stork-costos:"
BOT = "github-actions[bot]"
OBLIGATORIOS = {"etapa", "parte", "intento", "corrida", "usd"}


def leer(cuerpo):
    marca = re.match(re.escape(MARCA) + r"([A-Za-z0-9+/=]+) -->", cuerpo or "")
    if not marca:
        return []
    try:
        pasos = json.loads(base64.b64decode(marca.group(1)).decode())["pasos"]
    except (ValueError, KeyError, TypeError):
        return []
    return [p for p in pasos if isinstance(p, dict) and OBLIGATORIOS <= set(p)
            and isinstance(p["usd"], (int, float)) and isinstance(p["parte"], int) and isinstance(p["intento"], int)]


def desde_comentarios(comentarios):
    for c in comentarios:
        if (c.get("user") or {}).get("login") == BOT:
            pasos = leer(c.get("body", ""))
            if pasos:
                return pasos
    return []


def total(pasos):
    return sum(p["usd"] for p in pasos)


def agrupar(pasos, campo):
    suma = {}
    for p in pasos:
        clave = p.get(campo) or "sin dato"
        suma[clave] = suma.get(clave, 0) + p["usd"]
    return dict(sorted(suma.items(), key=lambda kv: -kv[1]))
