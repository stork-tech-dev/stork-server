"""El carril de una tarea y lo que hay que decidir sobre ella. Puro: parte del recorrido del lector."""
from dataclasses import dataclass

from app.panel import revision as revision_mod
from app.panel.lector import MODELOS, recorrido

FIJOS = {"integrada": "Fusionada", "descartada": "Descartada", "en_cola": "En cola", "sin_ejecutar": "Sin ejecutar",
         "bloqueada": "Bloqueada", "borrador": "PR en borrador", "conflicto": "PR en conflicto"}


@dataclass
class Punto:
    clave: str
    titulo: str
    estado: str = "omitida"  # hecha | activa | toca | fallo | pendiente | omitida
    quien: str = ""


def _punto(clave, titulo, e):
    if e is None:
        return Punto(clave, titulo)
    estado = "toca" if e.estado == "activa" and e.nota == "te toca" else e.estado
    return Punto(clave, titulo, estado, e.quien)


def _ultimas(filas):
    """La última estación de cada clase: con varios intentos manda el último."""
    nombres = {"Merge": "merge", "Aprobación": "aprobacion"}
    return {nombres.get(e.titulo, e.clave): e for e in filas}


def _parte_actual(partes):
    for k, (titulo, filas) in enumerate(partes, 1):
        if any(e.estado != "hecha" for e in _ultimas(filas).values()):
            return k, titulo, filas
    return len(partes), partes[-1][0], partes[-1][1]


def _riesgo(t):
    if t.riesgo:
        return "hecha" if t.riesgo["nivel"] == "bajo" else "fallo"
    return "omitida" if t.pr or t.estado in ("integrada", "descartada") else "pendiente"


def _actual(t, puntos):
    if t.estado in FIJOS:
        return FIJOS[t.estado]
    for estado in ("toca", "activa"):
        p = next((p for p in puntos if p.estado == estado), None)
        if p:
            return f"{p.titulo} · {p.quien}" if estado == "activa" and p.quien else p.titulo
    return "Publicando el PR" if t.estado == "en_curso" else "PR listo"


def carril(t):
    r = recorrido(t)
    filas, parte = list(r["cabeza"]), ""
    if r["partes"]:
        k, titulo, propias = _parte_actual(r["partes"])
        parte = f"parte {k} de {len(r['partes'])} · {titulo}"
        filas += propias + r["cierre"]
    u = _ultimas(filas)
    puntos = [_punto("ficha", "Ficha", u.get("ficha"))]
    if "arq" in u:
        puntos.append(_punto("arq", "Plan", u["arq"]))
    puntos.append(_punto("ok", "Tu OK", u.get("puerta") or u.get("aprobacion")))
    puntos += [_punto(c, n, u.get(c)) for c, n in (("dev", "Dev"), ("tests", "Tests"), ("qa", "QA"))]
    if "sup" in u and u["sup"].estado != "omitida":
        puntos.append(_punto("sup", "Sup.", u["sup"]))
    puntos.append(Punto("riesgo", "Riesgo", _riesgo(t)))
    puntos.append(Punto("merge", "Merge") if t.estado == "descartada" else _punto("merge", "Merge", u.get("merge")))
    return {"puntos": puntos, "actual": _actual(t, puntos), "parte": parte}


def _cuantas(n, palabra):
    return f"{n} {palabra}{'' if n == 1 else 's'}"


def decision(t):
    """Por qué te toca y qué autoriza tu «sí»."""
    motivo, si = "", ""
    if t.estado == "ficha_lista":
        if not t.ficha:
            motivo = "Ficha para revisar"
        elif not t.ficha["actual"]:
            motivo = "El pedido cambió después de la ficha"
        else:
            motivo = f"Ficha para revisar · {_cuantas(len(t.ficha['dudas']), 'duda')}"
            si = ("Planificar con el arquitecto (la ficha recomienda partirlo); también podés construirlo así"
                  if t.ficha.get("grande") else f"Construir con {MODELOS[t.ficha['modelo']]}")
    elif t.estado == "plan_listo":
        motivo, si = f"Plan para revisar · {_cuantas(len(t.plan), 'parte')}", "Ejecutar el plan"
    elif t.estado == "pr_listo":
        alto = t.riesgo and t.riesgo["nivel"] == "alto" and t.riesgo["motivos"]
        motivo = "; ".join(t.riesgo["motivos"]) if alto else "PR listo"
        base = (t.pr.get("base") or {}).get("ref") or "la rama principal"
        si = f"Fusionar el PR #{t.pr['number']} en {base}"
    elif t.estado == "conflicto":
        motivo = "PR en conflicto: otro cambio se fusionó antes sobre lo mismo"
        si = "" if t.plan else "Rehacer la tarea sobre la rama actual; el PR se actualiza solo"
        if t.plan:
            motivo += "; en un plan resolvelo en GitHub"
    elif t.estado == "borrador":
        motivo = "; ".join(t.riesgo["motivos"] if t.riesgo else []) or "PR en borrador"
    elif t.estado == "bloqueada":
        motivo, si = "Bloqueada", "Reintentar"
    elif t.estado == "sin_ejecutar":
        motivo, si = "Sin ejecutar", "Construir"
    revision = revision_mod.resumen(t.revision) if t.revision and t.estado in ("pr_listo", "borrador") else ""
    return {"motivo": motivo, "si": si, "revision": revision}
