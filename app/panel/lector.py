"""Arma tareas, estados y recorridos con lo que hay en GitHub. No guarda nada: todo se recalcula."""
import base64
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.github import ErrorGitHub
from app.panel import costos, ficha as ficha_mod, revision as revision_mod, riesgo as riesgo_mod

registro = logging.getLogger("stork")
ZONA = ZoneInfo("America/Argentina/Buenos_Aires")
MARCA_PLAN = "<!-- stork-plan:"
ETIQUETAS_STORK = {"dev", "dev:sonnet", "plan", "ok", "bloqueada", "espera", "ficha", "ficha-lista", "aprobada"}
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
    trabajos: list = field(default_factory=list)  # trabajos de la corrida en curso, si la hay
    riesgo: dict | None = None  # lo calcula el motor; solo si es del commit actual del PR
    ficha: dict | None = None  # la ficha del motor; "actual" dice si el issue sigue igual que cuando se escribió
    revision: dict | None = None  # informe de la revisión profunda; solo si es del commit actual del PR
    conflicto: bool = False  # el PR abierto no se puede fusionar: otro cambio entró antes sobre lo mismo


def estado_de(issue, pr, corre, plan, pasos, conflicto=False):
    if issue["state"] == "closed":
        return "integrada" if pr and pr.get("merged_at") else "descartada"
    etiquetas = {e["name"] for e in issue.get("labels", [])}
    if "bloqueada" in etiquetas:
        return "bloqueada"
    if "ficha-lista" in etiquetas:
        return "ficha_lista"
    if "espera" in etiquetas:
        return "sin_ejecutar"
    if pr and pr["state"] == "open":
        if conflicto:
            return "conflicto"
        return "borrador" if pr.get("draft") else "pr_listo"
    if corre:
        return "en_curso"
    programo = any(p["etapa"] == "programar" for p in pasos)
    if plan:
        return "en_curso" if programo else "plan_listo"
    return "en_cola"


def _modelo(paso):
    return MODELOS.get(paso.get("modelo", ""), paso.get("modelo", "").title())


INTENTOS = (("primero", 1), ("segundo", 2), ("tercero", 3))


def _por_nombre(trabajos):
    """'motor / primero / programar' -> ('primero', 'programar')."""
    salida = {}
    for t in trabajos:
        partes = tuple(x.strip() for x in (t.get("name") or "").split(" / "))
        salida[partes[1:] if len(partes) > 1 else partes] = t
    return salida


def _estado_trabajo(t):
    if not t:
        return None
    if t.get("status") != "completed":
        return "activa" if t.get("status") == "in_progress" else "pendiente"
    return {"success": "hecha", "failure": "fallo", "timed_out": "fallo", "cancelled": "fallo"}.get(t.get("conclusion"))


def _etapas_en_vivo(trabajos, previsto):
    """Dev, Tests y QA según los trabajos de la corrida en curso (los costos recién se anotan al final)."""
    por = _por_nombre(trabajos)
    intentos = [(clave, n) for clave, n in INTENTOS if _estado_trabajo(por.get((clave, "programar")))]
    filas = []
    for clave, n in intentos:
        prog = por[(clave, "programar")]
        estado = _estado_trabajo(prog)
        filas.append(Estacion("dev", "Dev" if len(intentos) == 1 else f"Dev, intento {n}", previsto if n == 1 else "Sonnet",
                              estado, hora(prog.get("started_at")), None, "falló" if estado == "fallo" else ""))
        for nombre, estacion, titulo, quien in (("verificar", "tests", "Tests", ""), ("revisar", "qa", "QA", "Sonnet")):
            trabajo = por.get((clave, nombre))
            e = _estado_trabajo(trabajo) if trabajo else ("pendiente" if estado != "fallo" else None)
            if e:
                filas.append(Estacion(estacion, titulo, quien, e, hora((trabajo or {}).get("started_at")), None,
                                      "en verde" if estacion == "tests" and e == "hecha" else ""))
    return filas


def _etapas_de(t, parte, previsto):
    if t.estado == "en_curso" and t.trabajos:
        filas = _etapas_en_vivo(t.trabajos, previsto)
        if filas:
            return filas
    return _etapas(t.pasos, parte, previsto)


def _parte_en_vivo(t):
    """En un plan corre una parte por vez: la primera que todavía no terminó de programarse."""
    if t.estado != "en_curso" or not t.trabajos or not t.plan:
        return None
    for k in range(1, len(t.plan) + 1):
        if not any(p["etapa"] == "programar" and p["parte"] == k and p.get("resultado") == "ok" for p in t.pasos):
            return k
    return None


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
    por = _por_nombre(t.trabajos) if t.estado == "en_curso" else {}
    sup = next((p for p in t.pasos if p["etapa"] == "supervisor"), None)
    sup_vivo = _estado_trabajo(por.get(("supervisor",)))
    if sup:
        filas.append(Estacion("sup", "Supervisor", "Opus", "hecha", hora(sup.get("hora")), sup["usd"], sup.get("resultado", "")))
    elif sup_vivo:
        filas.append(Estacion("sup", "Supervisor", "Opus", sup_vivo, hora(por[("supervisor",)].get("started_at"))))
    elif t.estado in TERMINADAS:
        filas.append(Estacion("sup", "Supervisor", "Opus", "omitida"))
    if t.pr:
        filas.append(Estacion("pr", f"PR #{t.pr['number']}", "", "hecha", "", None, "borrador" if t.pr.get("draft") else ""))
    else:
        publicando = _estado_trabajo(por.get(("publicar",)) or por.get(("publicar_parte",)))
        filas.append(Estacion("pr", "PR", "", publicando or "pendiente"))
    if t.estado == "integrada":
        filas.append(Estacion("vos", "Merge", "", "hecha", hora(t.cerrada)))
    elif t.estado == "pr_listo":
        filas.append(Estacion("vos", "Merge", "", "activa", "", None, "te toca"))
    else:
        filas.append(Estacion("vos", "Merge"))
    return filas


def _ficha_y_ok(t):
    """Estaciones de la ficha y de tu OK, solo si la tarea pasó o está pasando por una ficha."""
    trabajo = _por_nombre(t.trabajos).get(("ficha",)) if t.estado == "en_curso" else None
    en_vivo = _estado_trabajo(trabajo)  # None si no hay corrida o el trabajo se salteó
    if en_vivo:  # sigue en la ficha hasta que se publique
        return [Estacion("ficha", "Ficha", "Sonnet", "fallo" if en_vivo == "fallo" else "activa", hora(trabajo.get("started_at"))),
                Estacion("puerta", "Tu OK")]
    paso = next((p for p in reversed(t.pasos) if p["etapa"] == "ficha"), None)
    if not (t.ficha or paso):
        return []
    ficha = (Estacion("ficha", "Ficha", _modelo(paso), "hecha", hora(paso.get("hora")), paso["usd"]) if paso
             else Estacion("ficha", "Ficha", "Sonnet", "hecha"))
    if t.estado == "ficha_lista":
        puerta = Estacion("puerta", "Tu OK", "", "activa", "", None, "te toca")
    elif t.estado == "descartada":
        puerta = Estacion("puerta", "Tu OK", "", "omitida")
    else:
        puerta = Estacion("puerta", "Tu OK", "", "hecha")
    return [ficha, puerta]


def recorrido(t):
    previsto = "Sonnet" if "dev:sonnet" in t.etiquetas else "Haiku"
    pedido = Estacion("vos", "Pedido", "", "hecha", hora(t.creada))
    if not t.plan:
        r = {"cabeza": [pedido] + _ficha_y_ok(t) + _etapas_de(t, 0, previsto) + _cierre(t), "partes": [], "cierre": []}
    else:
        arq = next((p for p in t.pasos if p["etapa"] == "arquitecto"), None)
        arquitecto = (Estacion("arq", "Arquitecto", "Opus", "hecha", hora(arq.get("hora")), arq["usd"], f"plan de {len(t.plan)} partes")
                      if arq else Estacion("arq", "Arquitecto", "Opus"))
        siguio = t.estado in ("en_curso", "pr_listo", "borrador", "integrada") or any(p["parte"] >= 1 for p in t.pasos)
        aprobacion = (Estacion("vos", "Aprobación", "", "hecha") if siguio else
                      Estacion("vos", "Aprobación", "", "activa", "", None, "te toca") if t.estado == "plan_listo" else
                      Estacion("vos", "Aprobación"))
        vivo = _parte_en_vivo(t)
        partes = []
        for k, p in enumerate(t.plan, 1):
            modelo = MODELOS.get(p.get("modelo"), "Haiku")
            partes.append((p["titulo"], _etapas_de(t, k, modelo) if k == vivo else _etapas(t.pasos, k, modelo)))
        r = {"cabeza": [pedido, arquitecto, aprobacion], "partes": partes, "cierre": _cierre(t)}
    if t.estado == "en_curso":
        todas = r["cabeza"] + [e for _, fila in r["partes"] for e in fila] + r["cierre"]
        primera = next((e for e in todas if e.estado == "pendiente"), None)
        if primera and not any(e.estado == "activa" or (e.clave == "ficha" and e.estado == "fallo") for e in todas):
            primera.estado = "activa"
    return r


def _en_conflicto(futuro):
    """GitHub calcula si un PR se puede fusionar la primera vez que alguien lo mira: hasta entonces `mergeable` es null, y no se marca."""
    try:
        detalle = futuro.result()
    except ErrorGitHub:
        return False
    return detalle.get("mergeable") is False or detalle.get("mergeable_state") == "dirty"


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
    """Lee GitHub y guarda el resultado. Dos ideas para que el panel responda al instante:
    un hilo (`arrancar`) mantiene el caché al día, y si una página lo encuentra vencido igual contesta con lo último
    que había (`servir_viejo`) mientras se refresca aparte. Tras una acción (`invalidar`) sí se espera lo fresco."""

    def __init__(self, gh, repos, ahora=time.monotonic, ttl=60, max_por_dia=10, servir_viejo=False):
        self.gh, self.repos, self._ahora, self._ttl, self.max_por_dia = gh, set(repos), ahora, ttl, max_por_dia
        self.servir_viejo = servir_viejo
        self._cache, self._comentarios, self.aviso = {}, {}, ""  # _cache: clave -> (momento o None si está sucio, valor)
        self._candados, self._guarda, self._refrescando = {}, threading.Lock(), set()
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="gh")  # lecturas en paralelo
        self._fondo = ThreadPoolExecutor(max_workers=1, thread_name_prefix="fondo")  # refrescos que nadie espera
        self._parado, self._hilo = threading.Event(), None

    def _vigencia(self, valor):
        """Con una tarea en curso o en cola se relee más seguido: la corrida puede tardar en aparecer."""
        activa = isinstance(valor, list) and any(getattr(t, "estado", "") in ("en_curso", "en_cola") for t in valor)
        return min(self._ttl, 10) if activa else self._ttl

    def _vigente(self, hit):
        return bool(hit) and hit[0] is not None and self._ahora() - hit[0] < self._vigencia(hit[1])

    def _candado(self, clave):
        with self._guarda:
            return self._candados.setdefault(clave, threading.Lock())

    def _refrescar(self, clave, calcular):
        """Lee de GitHub. Si dos piden lo mismo a la vez, uno lee y el otro reutiliza el resultado."""
        with self._candado(clave):
            hit = self._cache.get(clave)
            if self._vigente(hit):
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

    def _en_segundo_plano(self, clave, calcular):
        with self._guarda:
            if clave in self._refrescando:
                return
            self._refrescando.add(clave)

        def tarea():
            try:
                self._refrescar(clave, calcular)
            except Exception:  # noqa: BLE001 - un refresco de fondo nunca debe tumbar nada
                registro.exception("No se pudo refrescar %s", clave)
            finally:
                with self._guarda:
                    self._refrescando.discard(clave)
        self._fondo.submit(tarea)

    def _cacheado(self, clave, calcular):
        hit = self._cache.get(clave)
        if self._vigente(hit):
            return hit[1]
        if hit and hit[0] is not None and self.servir_viejo:
            self._en_segundo_plano(clave, calcular)
            return hit[1]
        return self._refrescar(clave, calcular)

    def _comentarios_de(self, repo, issue):
        clave = (repo, issue["number"])
        guardado = self._comentarios.get(clave)
        if guardado and guardado[0] == issue.get("updated_at"):
            return guardado[1]
        lista = self.gh.comentarios(repo, issue["number"])
        self._comentarios[clave] = (issue.get("updated_at"), lista)
        return lista

    def _calcular(self, repo):
        # Las cuatro listas no dependen entre sí: se piden juntas.
        f_prs = self._pool.submit(self.gh.prs, repo)
        f_curso = self._pool.submit(self.gh.corridas, repo, status="in_progress")
        f_cola = self._pool.submit(self.gh.corridas, repo, status="queued")
        f_issues = self._pool.submit(self.gh.issues, repo)
        prs = {}
        for pr in f_prs.result():
            ref = (pr.get("head") or {}).get("ref", "")
            if ref.startswith("agent/") and ref[6:].isdigit():
                prs.setdefault(int(ref[6:]), pr)
        # El listado de PR no dice si se pueden fusionar: eso está en el detalle de cada PR abierto.
        detalles = {n: self._pool.submit(self.gh.pr, repo, pr["number"]) for n, pr in prs.items() if pr.get("state") == "open"}
        corridas_de = {}
        for r in f_curso.result() + f_cola.result():
            if m := re.match(r"#(\d+)", r.get("display_title") or ""):
                corridas_de.setdefault(int(m.group(1)), r.get("id"))
        numeros = set(corridas_de)
        abiertos = f_issues.result()
        relevantes = [i for i in abiertos
                      if i["number"] in prs or i["number"] in numeros or ETIQUETAS_STORK & {e["name"] for e in i.get("labels", [])}]
        todos_los_comentarios = list(self._pool.map(lambda i: self._comentarios_de(repo, i), relevantes))
        # Un plan para revisar no tiene etiqueta (el motor saca `plan` al publicarlo), ni PR, ni corrida: solo se lo reconoce por su comentario.
        # Los comentarios se guardan por `updated_at`, así que esto cuesta una lectura por issue ajeno y no se repite hasta que cambie.
        ya = {i["number"] for i in relevantes}
        sueltos = [i for i in abiertos if i["state"] == "open" and "pull_request" not in i and i["number"] not in ya]
        for issue, comentarios in zip(sueltos, self._pool.map(lambda i: self._comentarios_de(repo, i), sueltos)):
            if _plan_de(comentarios):
                relevantes.append(issue)
                todos_los_comentarios.append(comentarios)
        tareas, trabajos_de = [], {}
        for issue, comentarios in zip(relevantes, todos_los_comentarios):
            n = issue["number"]
            etiquetas = [e["name"] for e in issue.get("labels", [])]
            pasos, plan = costos.desde_comentarios(comentarios), _plan_de(comentarios)
            pr = prs.get(n)
            riesgo = riesgo_mod.desde_comentarios(comentarios)
            if riesgo and pr and (pr.get("head") or {}).get("sha", "")[:7] != riesgo["sha"]:
                riesgo = None  # se evaluó otra versión del PR
            revision = revision_mod.desde_comentarios(comentarios)
            if revision and pr and (pr.get("head") or {}).get("sha", "")[:7] != revision["sha"]:
                revision = None  # se revisó otra versión del PR
            ficha = ficha_mod.desde_comentarios(comentarios)
            if ficha:
                ficha["actual"] = ficha["pedido"] == ficha_mod.huella(issue["title"], issue.get("body"))
            conflicto = n in detalles and _en_conflicto(detalles[n])
            estado = estado_de(issue, pr, n in numeros, plan, pasos, conflicto)
            if estado == "en_curso" and corridas_de.get(n):
                trabajos_de[n] = self._pool.submit(self.gh.trabajos, repo, corridas_de[n])
            tareas.append(Tarea(repo, n, issue["title"], estado, issue["created_at"], (issue.get("user") or {}).get("login", ""),
                                (pr or {}).get("merged_at") or issue.get("closed_at") or "", issue.get("html_url", ""),
                                pr, plan, pasos, etiquetas, [], riesgo, ficha, revision=revision, conflicto=conflicto))
        for t in tareas:
            if t.numero in trabajos_de:
                try:
                    t.trabajos = trabajos_de[t.numero].result()
                except ErrorGitHub:
                    t.trabajos = []  # sin el detalle en vivo, el recorrido sigue con lo que hay
        return tareas

    def _leer_corridas_hoy(self, repo):
        return self.gh.corridas(repo, created=f">={datetime.now(timezone.utc).strftime('%Y-%m-%d')}")

    def _claves(self, repo):
        return ((("t", repo), lambda: self._calcular(repo)), (("h", repo), lambda: self._leer_corridas_hoy(repo)))

    def invalidar(self):
        """Después de una acción: lo guardado queda sucio. La próxima lectura espera a GitHub (y si no responde, usa lo viejo)."""
        for clave, (_, valor) in list(self._cache.items()):
            self._cache[clave] = (None, valor)

    def mantener(self):
        """Una vuelta del mantenimiento: relee lo que venció, así las visitas encuentran todo al día."""
        for repo in sorted(self.repos):
            for clave, calcular in self._claves(repo):
                if self._vigente(self._cache.get(clave)):
                    continue
                try:
                    self._refrescar(clave, calcular)
                except ErrorGitHub as error:
                    registro.warning("GitHub no respondió al refrescar %s: %s", clave, error)

    def arrancar(self, intervalo=2.0):
        if self._hilo:
            return

        def bucle():
            while not self._parado.is_set():
                try:
                    self.mantener()
                except Exception:  # noqa: BLE001 - el hilo no se puede morir por un error suelto
                    registro.exception("Falló el mantenimiento del caché")
                self._parado.wait(intervalo)
        self._hilo = threading.Thread(target=bucle, daemon=True, name="lector")
        self._hilo.start()

    def parar(self):
        self._parado.set()
        if self._hilo:
            self._hilo.join(timeout=5)
        self._fondo.shutdown(wait=False)
        self._pool.shutdown(wait=False)

    def tareas(self, repo):
        if repo.lower() not in self.repos:
            return []
        clave, calcular = self._claves(repo)[0]
        return self._cacheado(clave, calcular)

    def tarea(self, repo, n):
        return next((t for t in self.tareas(repo) if t.numero == n), None)

    def corridas_hoy(self, repo):
        clave, calcular = self._claves(repo)[1]
        corridas = self._cacheado(clave, calcular)
        return sum(1 for r in corridas if r.get("conclusion") != "skipped")
