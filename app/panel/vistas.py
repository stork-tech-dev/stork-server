"""Contextos de cada página (puros) y el entorno de Jinja2."""
import gzip
import hashlib
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.panel import costos, revision as revision_mod
from app.panel.carril import carril, decision
from app.panel.mapa import ctx_mapa
from app.panel.lector import ZONA, hora

AQUI = Path(__file__).parent
PUNTOS = {"hecha": "hecha", "activa": "en curso", "toca": "te toca", "fallo": "falló o riesgo alto",
          "pendiente": "pendiente", "omitida": "no participa"}
TOCA = ("plan_listo", "pr_listo", "conflicto", "borrador", "bloqueada", "sin_ejecutar", "ficha_lista")
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _usd(valor):
    return "sin dato" if valor is None else "US$ " + f"{valor:.2f}".replace(".", ",")


def _fecha(iso):
    if not iso:
        return ""
    d = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ZONA)
    return f"{d.day} {MESES[d.month - 1]}"


def _mes(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ZONA).strftime("%Y-%m") if iso else ""


@lru_cache(maxsize=1)
def css():
    """El CSS del panel: texto, versión comprimida y una huella. La huella va en la URL, así el navegador lo guarda hasta que cambie."""
    cuerpo = (AQUI / "estatico" / "panel.css").read_bytes()
    huella = hashlib.sha256(cuerpo).hexdigest()[:12]
    return {"cuerpo": cuerpo, "gzip": gzip.compress(cuerpo, 9, mtime=0), "version": huella, "etag": f'"{huella}"'}


def entorno():
    env = Environment(loader=FileSystemLoader(AQUI / "plantillas"), autoescape=select_autoescape(["html"]))
    env.filters.update({"usd": _usd, "fecha": _fecha, "mes": _mes})
    env.globals.update({"css_version": css()["version"], "PUNTOS": PUNTOS, "costo_total": lambda t: costos.total(t.pasos),
                       "resumen_revision": revision_mod.resumen})
    return env


def _todas(lector, repo=""):
    repos = [repo] if repo else sorted(lector.repos)
    return [t for r in repos for t in lector.tareas(r)]


def ctx_nueva(lector):
    return {"repos": sorted(lector.repos), "corridas": sum(lector.corridas_hoy(r) for r in lector.repos),
            "tope": lector.max_por_dia}


def _momento(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _dia(iso):
    return _momento(iso).astimezone(ZONA).strftime("%Y-%m-%d") if iso else ""


def _espera_desde(t):
    return max((_momento(p["hora"]) for p in t.pasos if p.get("hora")), default=_momento(t.creada))


def ctx_planta(lector, repo, hoy):
    repo = repo if repo in lector.repos else ""
    todas = _todas(lector, repo)

    def de(*estados):
        return [t for t in todas if t.estado in estados]

    grupos = [("toca", "Te toca", sorted(de(*TOCA), key=_espera_desde)),
              ("marcha", "En marcha", sorted(de("en_curso"), key=lambda t: t.creada, reverse=True)),
              ("cola", "En cola", sorted(de("en_cola"), key=lambda t: t.creada)),
              ("hechas", "Terminadas hoy", sorted((t for t in de("integrada", "descartada") if _dia(t.cerrada) == hoy),
                                                  key=lambda t: t.cerrada, reverse=True))]
    return {"grupos": [(clave, titulo, [{"t": t, "carril": carril(t), "decision": decision(t)} for t in ts])
                       for clave, titulo, ts in grupos],
            "repo": repo, "repos": sorted(lector.repos), "tope": lector.max_por_dia,
            "corridas": sum(lector.corridas_hoy(r) for r in lector.repos),
            "consumo_hoy": sum(p["usd"] for t in todas for p in t.pasos if _dia(p.get("hora")) == hoy),
            "en_curso": bool(de("en_curso", "en_cola"))}  # hace que la página se recargue


def ctx_inicio(lector, hoy):
    """Resumen del día: reutiliza los grupos de la Planta y suma el consumo del mes."""
    p = ctx_planta(lector, "", hoy)
    grupos = {clave: items for clave, _, items in p["grupos"]}
    mes = hoy[:7]
    consumo_mes = sum(x["usd"] for t in _todas(lector) for x in t.pasos if _dia(x.get("hora"))[:7] == mes)
    uso = min(100, round(100 * p["corridas"] / p["tope"])) if p["tope"] else 0
    return {"decision": grupos["toca"], "marcha": grupos["marcha"] + grupos["cola"], "hechas": grupos["hechas"],
            "corridas": p["corridas"], "tope": p["tope"], "uso": uso,
            "consumo_hoy": p["consumo_hoy"], "consumo_mes": consumo_mes, "en_curso": p["en_curso"]}


ETAPAS = {"ficha": "Ficha", "arquitecto": "Arquitecto", "programar": "Dev", "qa": "QA", "supervisor": "Supervisor",
          "revisor": "Revisor", "aprobador": "Aprobador"}


def _duracion(ms):
    if not isinstance(ms, (int, float)) or ms <= 0:
        return ""
    s = round(ms / 1000)
    return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


def _orden(p):
    """Los pasos de una corrida comparten la hora: se ordenan por cómo corre el motor (el supervisor va antes del intento 3)."""
    fijo = {"ficha": -2, "arquitecto": -1, "supervisor": 5.5, "revisor": 100, "aprobador": 101}
    turno = fijo.get(p["etapa"], p["intento"] * 2 + (p["etapa"] == "qa"))
    return (p.get("hora") or "", p["parte"], turno)


def _linea(pasos):
    filas = []
    for p in sorted(pasos, key=_orden):
        partes = [ETAPAS.get(p["etapa"], p["etapa"].capitalize())]
        if p["parte"]:
            partes.append(f"parte {p['parte']}")
        if p.get("foco"):
            partes.append(str(p["foco"])[:20])
        if p["etapa"] in ("programar", "qa"):
            partes.append(f"intento {p['intento']}")
        momento = f"{_fecha(p.get('hora'))} {hora(p.get('hora'))}".strip()
        datos = [p.get("resultado"), p.get("modelo"), _usd(p["usd"]), _duracion(p.get("ms"))]
        texto = p.get("detalle")
        texto = texto[:1500] if isinstance(texto, str) else ""
        es_dev = p["etapa"] == "programar"
        filas.append({"hora": momento, "titulo": " · ".join(partes), "datos": " · ".join(d for d in datos if d),
                      "fallo": p.get("resultado") == "fallo", "detalle": "" if es_dev else texto})
        if es_dev and p.get("resultado") == "ok":
            filas.append({"hora": momento, "titulo": " · ".join(["Tests"] + partes[1:-1]), "datos": "en verde",
                          "fallo": False, "detalle": ""})
            if p.get("arranque") in ("si", "no"):
                falla = p["arranque"] == "no"
                filas.append({"hora": momento, "titulo": " · ".join(["Arranque"] + partes[1:-1]),
                              "datos": "no levantó" if falla else "levantó", "fallo": falla,
                              "detalle": texto if falla else ""})
    return filas


def ctx_tarea(lector, repo, n):
    t = lector.tarea(repo, n)
    if not t:
        return None
    return {"t": t, "carril": carril(t), "decision": decision(t) if t.estado in TOCA else None,
            "linea": _linea(t.pasos), "total": costos.total(t.pasos), "mapa_ctx": ctx_mapa(t)}


def ctx_proyectos(lector):
    filas = []
    for repo in sorted(lector.repos):
        ts = lector.tareas(repo)
        filas.append({"repo": repo, "abiertas": sum(1 for t in ts if t.estado not in ("integrada", "descartada")),
                      "hechas": sum(1 for t in ts if t.estado == "integrada"),
                      "costo": sum(costos.total(t.pasos) for t in ts)})
    return {"proyectos": filas}


def ctx_proyecto(lector, repo, mes):
    ts = lector.tareas(repo)
    hechas = sorted((t for t in ts if t.estado == "integrada" and (not mes or _mes(t.cerrada) == mes)), key=lambda t: t.cerrada, reverse=True)
    total = sum(costos.total(t.pasos) for t in hechas)
    meses = sorted({_mes(t.cerrada) for t in ts if t.estado == "integrada" and t.cerrada}, reverse=True)
    return {"repo": repo, "hechas": hechas, "total": total, "promedio": total / len(hechas) if hechas else 0, "mes": mes, "meses": meses}


def ctx_consumo(lector):
    todas = _todas(lector)
    pasos = [p for t in todas for p in t.pasos]
    por_proyecto = {}
    for t in todas:
        por_proyecto[t.repo] = por_proyecto.get(t.repo, 0) + costos.total(t.pasos)
    return {"total": costos.total(pasos), "por_modelo": costos.agrupar(pasos, "modelo"), "por_etapa": costos.agrupar(pasos, "etapa"),
            "por_proyecto": dict(sorted(por_proyecto.items(), key=lambda kv: -kv[1])),
            "mas_caras": sorted(todas, key=lambda t: -costos.total(t.pasos))[:5],
            "corridas": sum(lector.corridas_hoy(r) for r in lector.repos), "tope": lector.max_por_dia,
            "promedio": costos.total(pasos) / len(todas) if todas else 0}
