"""Lee el informe de la revisión profunda que deja el motor (contrato con scripts/revision.py de stork-agents)."""
import base64
import json
import re

from app.panel.costos import BOT

MARCA = "<!-- stork-revision:"
FOCOS = {"logica", "seguridad", "consistencia", "pruebas"}
SEVERIDADES = ("grave", "media", "baja")


def _texto(x, limite):
    return isinstance(x, str) and len(x) <= limite


def _entero(x, minimo, maximo):
    return isinstance(x, int) and not isinstance(x, bool) and minimo <= x <= maximo


def _hallazgo_valido(h):
    return (isinstance(h, dict) and h.get("sev") in SEVERIDADES and _texto(h.get("archivo"), 200)
            and _entero(h.get("linea"), 0, 10**7) and _texto(h.get("titulo"), 100)
            and _texto(h.get("evidencia"), 400) and h.get("foco") in FOCOS)


def _valido(d):
    return (isinstance(d, dict) and d.get("v") == 1 and _texto(d.get("sha"), 40)
            and d.get("estado") in ("completa", "incompleta") and _entero(d.get("revisores"), 0, 4)
            and _entero(d.get("refutados"), 0, 1000) and isinstance(d.get("hallazgos"), list)
            and len(d["hallazgos"]) <= 32 and all(_hallazgo_valido(h) for h in d["hallazgos"]))


def _plural(n, uno, varios):
    return f"{n} {uno if n == 1 else varios}"


def resumen(r):
    """Frase fija con números: «Revisión: 1 grave, 2 medias, 0 bajas»."""
    cuenta = {s: sum(1 for h in r["hallazgos"] if h["sev"] == s) for s in SEVERIDADES}
    texto = (f"{_plural(cuenta['grave'], 'grave', 'graves')}, {_plural(cuenta['media'], 'media', 'medias')}, "
             f"{_plural(cuenta['baja'], 'baja', 'bajas')}")
    if r["estado"] == "completa":
        return f"Revisión: {texto}"
    return f"Revisión incompleta: {texto}" if r["hallazgos"] else "Revisión incompleta"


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
            salida = {k: datos[k] for k in ("sha", "estado", "revisores", "refutados", "hallazgos")}
    return salida
