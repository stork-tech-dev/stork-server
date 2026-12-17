"""Lee la ficha que deja el motor (contrato con scripts/ficha.py de stork-agents)."""
import base64
import hashlib
import json
import re

from app.panel.costos import BOT

MARCA = "<!-- stork-ficha:"
MODELOS = ("haiku", "sonnet")


def normalizar(texto):
    return str(texto or "").replace("\r\n", "\n").strip()


def huella(titulo, cuerpo):
    return hashlib.sha256(f"{normalizar(titulo)}\n{normalizar(cuerpo)}".encode()).hexdigest()[:16]


def _lista(v, minimo, maximo, largo):
    return isinstance(v, list) and minimo <= len(v) <= maximo and all(isinstance(x, str) and 0 < len(x) <= largo for x in v)


def _valida(d):
    return (isinstance(d, dict) and d.get("v") == 1 and isinstance(d.get("que"), str) and 0 < len(d["que"]) <= 1500
            and _lista(d.get("prueba"), 1, 8, 300) and _lista(d.get("dudas"), 0, 6, 300) and _lista(d.get("alcance"), 0, 15, 200)
            and d.get("complejidad") in ("baja", "media", "alta") and d.get("sugerido") in MODELOS
            and isinstance(d.get("grande"), bool) and d.get("modelo") in MODELOS
            and re.fullmatch(r"[0-9a-f]{16}", str(d.get("pedido", ""))) is not None)


def desde_comentarios(comentarios):
    """La última ficha válida del bot, o None."""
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
        if _valida(datos):
            salida = {k: datos[k] for k in ("que", "prueba", "dudas", "alcance", "complejidad", "sugerido", "grande", "modelo", "pedido")}
    return salida
