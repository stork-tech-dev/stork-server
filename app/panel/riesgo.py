"""Lee el comentario de riesgo que deja el motor (contrato con scripts/riesgo.py de stork-agents)."""
import base64
import json
import re

from app.panel.costos import BOT

MARCA = "<!-- stork-riesgo:"
MODOS = {"apagado", "sombra", "activo"}


def _valido(d):
    return (isinstance(d, dict) and d.get("v") == 1 and d.get("nivel") in ("bajo", "alto")
            and isinstance(d.get("motivos"), list) and len(d["motivos"]) <= 10
            and all(isinstance(m, str) and len(m) <= 200 for m in d["motivos"])
            and isinstance(d.get("sha"), str) and len(d["sha"]) <= 40
            and d.get("modo") in MODOS and isinstance(d.get("fusion"), bool))


def desde_comentarios(comentarios):
    """El último comentario válido del bot, o None."""
    salida = None
    for c in comentarios:
        if (c.get("user") or {}).get("login") != BOT:
            continue
        m = re.match(re.escape(MARCA) + r"([A-Za-z0-9+/=]+) -->", c.get("body") or "")
        if not m:
            continue
        try:
            datos = json.loads(base64.b64decode(m.group(1)).decode())
        except ValueError:
            continue
        if _valido(datos):
            salida = {k: datos[k] for k in ("nivel", "motivos", "sha", "modo", "fusion")}
    return salida
