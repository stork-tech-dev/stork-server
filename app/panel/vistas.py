"""Contextos de cada página (puros) y el entorno de Jinja2."""
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.panel import costos
from app.panel.carril import carril, decision
from app.panel.lector import ZONA, recorrido

AQUI = Path(__file__).parent
ESTADOS = {"hecha": "hecha", "activa": "en curso", "pendiente": "pendiente", "omitida": "no hizo falta", "fallo": "falló"}
PUNTOS = {"hecha": "hecha", "activa": "en curso", "toca": "te toca", "fallo": "falló o riesgo alto",
          "pendiente": "pendiente", "omitida": "no participa"}
ICONOS = {
    "vos": '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c0-4 3-6 7-6s7 2 7 6"/>',
    "arq": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/>',
    "dev": '<path d="M8 8l-4 4 4 4M16 8l4 4-4 4"/>',
    "tests": '<path d="M9 3h6M10 3v6l-5 9a2 2 0 002 3h10a2 2 0 002-3l-5-9V3"/>',
    "qa": '<circle cx="12" cy="12" r="8"/><path d="M8.5 12.5l2.5 2.5 4.5-5"/>',
    "sup": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "ficha": '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M9.5 12h6M9.5 16h6"/>',
    "puerta": '<rect x="5" y="3" width="14" height="18" rx="1.5"/><circle cx="15" cy="12" r="1"/>',
    "pr": '<circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><circle cx="18" cy="12" r="2.5"/><path d="M6 8.5v7M8.5 6H12a3 3 0 013 3v.5"/>',
}
TOCA = ("plan_listo", "pr_listo", "borrador", "bloqueada", "sin_ejecutar", "ficha_lista")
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


def entorno():
    env = Environment(loader=FileSystemLoader(AQUI / "plantillas"), autoescape=select_autoescape(["html"]))
    env.filters.update({"usd": _usd, "fecha": _fecha, "mes": _mes})
    env.globals.update({"ICONOS": ICONOS, "ESTADOS": ESTADOS, "PUNTOS": PUNTOS, "costo_total": lambda t: costos.total(t.pasos)})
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
            "en_curso": bool(de("en_curso"))}


def ctx_tarea(lector, repo, n):
    t = lector.tarea(repo, n)
    if not t:
        return None
    return {"t": t, "r": recorrido(t), "total": costos.total(t.pasos), "pasos": t.pasos}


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
