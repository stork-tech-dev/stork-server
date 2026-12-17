"""Arma tareas, estados y recorridos con lo que hay en GitHub. No guarda nada: todo se recalcula."""
import base64
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.github import ErrorGitHub
from app.panel import costos

ZONA = ZoneInfo("America/Argentina/Buenos_Aires")
MARCA_PLAN = "<!-- stork-plan:"
ETIQUETAS_STORK = {"dev", "dev:sonnet", "plan", "ok", "bloqueada", "espera"}
MODELOS = {"haiku": "Haiku", "sonnet": "Sonnet", "opus": "Opus"}
COLORES = {"Haiku": "#7dd3fc", "Sonnet": "#a78bfa", "Opus": "#fbbf24"}
TERMINADAS = {"integrada", "descartada", "pr_listo", "borrador", "bloqueada"}


def hora(iso):
    if not iso:
        return ""
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ZONA).strftime("%H:%M")


@dataclass
class Estacion:
    clave: str
    titulo: str
    quien: str = ""
    estado: str = "pendiente"  # hecha | activa | pendiente | omitida | fallo
    hora: str = ""
    usd: float | None = None
    nota: str = ""

    @property
    def color(self):
        if self.estado == "fallo":
            return "#f87171"
        if self.estado == "pendiente":
            return "#6b6b80"
        if self.clave in ("tests", "pr"):
            return "#c8c8d8" if self.estado == "hecha" else "#8a8aa0"
        return COLORES.get(self.quien, "#e8e8f0")


@dataclass
class Tarea:
    repo: str
    numero: int
    titulo: str
    estado: str
    creada: str
    autor: str
    cerrada: str = ""
    url: str = ""
    pr: dict | None = None
    plan: list | None = None
    pasos: list = field(default_factory=list)
    etiquetas: list = field(default_factory=list)


def estado_de(issue, pr, corre, plan, pasos):
    if issue["state"] == "closed":
        return "integrada" if pr and pr.get("merged_at") else "descartada"
    etiquetas = {e["name"] for e in issue.get("labels", [])}
    if "bloqueada" in etiquetas:
        return "bloqueada"
    if "espera" in etiquetas:
        return "sin_ejecutar"
    if pr and pr["state"] == "open":
        return "borrador" if pr.get("draft") else "pr_listo"
    if corre:
        return "en_curso"
    programo = any(p["etapa"] == "programar" for p in pasos)
    if plan:
        return "en_curso" if programo else "plan_listo"
    return "en_cola"


def _modelo(paso):
    return MODELOS.get(paso.get("modelo", ""), paso.get("modelo", "").title())


def _etapas(pasos, parte, previsto):
    """Dev, Tests y QA de una tarea simple o de una parte de un plan."""
    mias = [p for p in pasos if p["parte"] == parte]
    progs = sorted((p for p in mias if p["etapa"] == "programar"), key=lambda p: p["intento"])
    qas = {p["intento"]: p for p in mias if p["etapa"] == "qa"}
    filas = []
    for p in progs:
        ok = p.get("resultado") == "ok"
        titulo = "Dev" if len(progs) == 1 else f"Dev, intento {p['intento']}"
        filas.append(Estacion("dev", titulo, _modelo(p), "hecha" if ok else "fallo", hora(p.get("hora")), p["usd"], "" if ok else "falló"))
        if ok:
            filas.append(Estacion("tests", "Tests", "", "hecha", hora(p.get("hora")), None, "en verde"))
            q = qas.get(p["intento"])
            filas.append(Estacion("qa", "QA", _modelo(q), "hecha", hora(q.get("hora")), q["usd"], q.get("resultado", "")) if q
                         else Estacion("qa", "QA", "Sonnet"))
    if not progs:
        filas += [Estacion("dev", "Dev", previsto), Estacion("tests", "Tests"), Estacion("qa", "QA", "Sonnet")]
    return filas


def _cierre(t):
    filas = []
    sup = next((p for p in t.pasos if p["etapa"] == "supervisor"), None)
    if sup:
        filas.append(Estacion("sup", "Supervisor", "Opus", "hecha", hora(sup.get("hora")), sup["usd"], sup.get("resultado", "")))
    elif t.estado in TERMINADAS:
        filas.append(Estacion("sup", "Supervisor", "Opus", "omitida"))
    if t.pr:
        filas.append(Estacion("pr", f"PR #{t.pr['number']}", "", "hecha", "", None, "borrador" if t.pr.get("draft") else ""))
    else:
        filas.append(Estacion("pr", "PR"))
    if t.estado == "integrada":
        filas.append(Estacion("vos", "Merge", "", "hecha", hora(t.cerrada)))
    elif t.estado == "pr_listo":
        filas.append(Estacion("vos", "Merge", "", "activa", "", None, "te toca"))
    else:
        filas.append(Estacion("vos", "Merge"))
    return filas


def recorrido(t):
    previsto = "Sonnet" if "dev:sonnet" in t.etiquetas else "Haiku"
    pedido = Estacion("vos", "Pedido", "", "hecha", hora(t.creada))
    if not t.plan:
        r = {"cabeza": [pedido] + _etapas(t.pasos, 0, previsto) + _cierre(t), "partes": [], "cierre": []}
    else:
        arq = next((p for p in t.pasos if p["etapa"] == "arquitecto"), None)
        arquitecto = (Estacion("arq", "Arquitecto", "Opus", "hecha", hora(arq.get("hora")), arq["usd"], f"plan de {len(t.plan)} partes")
                      if arq else Estacion("arq", "Arquitecto", "Opus"))
        siguio = t.estado in ("en_curso", "pr_listo", "borrador", "integrada") or any(p["parte"] >= 1 for p in t.pasos)
        aprobacion = (Estacion("vos", "Aprobación", "", "hecha") if siguio else
                      Estacion("vos", "Aprobación", "", "activa", "", None, "te toca") if t.estado == "plan_listo" else
                      Estacion("vos", "Aprobación"))
        partes = [(p["titulo"], _etapas(t.pasos, k, MODELOS.get(p.get("modelo"), "Haiku"))) for k, p in enumerate(t.plan, 1)]
        r = {"cabeza": [pedido, arquitecto, aprobacion], "partes": partes, "cierre": _cierre(t)}
    if t.estado == "en_curso":
        todas = r["cabeza"] + [e for _, fila in r["partes"] for e in fila] + r["cierre"]
        primera = next((e for e in todas if e.estado == "pendiente"), None)
        if primera:
            primera.estado = "activa"
    return r


def _plan_de(comentarios):
    for c in comentarios:
        if (c.get("user") or {}).get("login") == costos.BOT and (c.get("body") or "").startswith(MARCA_PLAN):
            try:
                cod = re.match(re.escape(MARCA_PLAN) + r"([A-Za-z0-9+/=]+) -->", c["body"]).group(1)
                return json.loads(base64.b64decode(cod).decode())["partes"]
            except (AttributeError, ValueError, KeyError):
                return None
    return None


class Lector:
    def __init__(self, gh, repos, ahora=time.monotonic, ttl=60, max_por_dia=10):
        self.gh, self.repos, self._ahora, self._ttl, self.max_por_dia = gh, set(repos), ahora, ttl, max_por_dia
        self._cache, self._comentarios, self.aviso = {}, {}, ""

    def _cacheado(self, clave, calcular):
        hit = self._cache.get(clave)
        if hit and self._ahora() - hit[0] < self._ttl:
            return hit[1]
        try:
            valor = calcular()
        except ErrorGitHub as error:
            if hit:
                self.aviso = f"GitHub no respondió ({error}): se muestra lo último que se pudo leer."
                return hit[1]
            raise
        self.aviso = ""
        self._cache[clave] = (self._ahora(), valor)
        return valor

    def _comentarios_de(self, repo, issue):
        clave = (repo, issue["number"])
        guardado = self._comentarios.get(clave)
        if guardado and guardado[0] == issue.get("updated_at"):
            return guardado[1]
        lista = self.gh.comentarios(repo, issue["number"])
        self._comentarios[clave] = (issue.get("updated_at"), lista)
        return lista

    def _calcular(self, repo):
        prs = {}
        for pr in self.gh.prs(repo):
            ref = (pr.get("head") or {}).get("ref", "")
            if ref.startswith("agent/") and ref[6:].isdigit():
                prs.setdefault(int(ref[6:]), pr)
        corriendo = self.gh.corridas(repo, status="in_progress") + self.gh.corridas(repo, status="queued")
        numeros = {int(m.group(1)) for r in corriendo if (m := re.match(r"#(\d+)", r.get("display_title") or ""))}
        tareas = []
        for issue in self.gh.issues(repo):
            n = issue["number"]
            etiquetas = [e["name"] for e in issue.get("labels", [])]
            if not (n in prs or n in numeros or ETIQUETAS_STORK & set(etiquetas)):
                continue
            comentarios = self._comentarios_de(repo, issue)
            pasos, plan = costos.desde_comentarios(comentarios), _plan_de(comentarios)
            pr = prs.get(n)
            estado = estado_de(issue, pr, n in numeros, plan, pasos)
            tareas.append(Tarea(repo, n, issue["title"], estado, issue["created_at"], (issue.get("user") or {}).get("login", ""),
                                (pr or {}).get("merged_at") or issue.get("closed_at") or "", issue.get("html_url", ""),
                                pr, plan, pasos, etiquetas))
        return tareas

    def invalidar(self):
        """Después de una acción: la próxima lectura va a GitHub."""
        self._cache.clear()

    def tareas(self, repo):
        if repo.lower() not in self.repos:
            return []
        return self._cacheado(("t", repo), lambda: self._calcular(repo))

    def tarea(self, repo, n):
        return next((t for t in self.tareas(repo) if t.numero == n), None)

    def corridas_hoy(self, repo):
        hoy = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        corridas = self._cacheado(("h", repo), lambda: self.gh.corridas(repo, created=f">={hoy}"))
        return sum(1 for r in corridas if r.get("conclusion") != "skipped")
