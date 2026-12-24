"""Por dónde fue pasando una tarea en el mapa de caminos de la fábrica y dónde está ahora. Puro: solo mira la tarea.

Devuelve `est` (estación -> "vis" ya pasó o "act" está acá), `orden` (estación o tramo -> n; sirve para animar en secuencia),
`actual` (la estación donde está) y `texto` (qué está pasando). Las claves son las del macro `_mapa.html`.
"""
import re

AHORA = {"entrada": "En la cola, esperando su turno", "ficha": "El analista está escribiendo la ficha",
         "puerta": "Esperando tu OK a la ficha", "arq": "El arquitecto está armando el plan",
         "aprobplan": "Esperando que aprobés el plan", "partes": "Construyendo las partes del plan",
         "developer": "El developer está construyendo", "verificar": "Tests y arranque de la app en marcha",
         "qa": "El QA está revisando criterio por criterio", "supervisor": "El supervisor decide si vale otro intento",
         "bloqueada": "Bloqueada: la fábrica no pudo resolverla", "borrador": "PR en borrador: decidís vos",
         "riesgo": "Midiendo el riesgo del cambio", "fusion": "Riesgo bajo: se fusiona sola",
         "revisores": "Los cuatro revisores miran el PR", "aprobador": "El aprobador revisa los hallazgos",
         "mergear": "Esperando que mergees", "hecha": "Hecha"}

# Qué trabajo de la corrida (la última parte de su nombre, p. ej. "motor / primero / programar") corresponde a qué estación.
VIVO = {"ficha": "ficha", "publicar_ficha": "ficha", "arquitecto": "arq", "publicar_plan": "arq", "programar": "developer",
        "verificar": "verificar", "arrancar": "verificar", "revisar": "qa", "supervisor": "supervisor", "publicar": "riesgo",
        "publicar_parte": "riesgo", "riesgo": "riesgo", "preparar_revision": "revisores", "revisores": "revisores",
        "aprobador": "aprobador", "informe": "aprobador"}
DESPUES_DEL_QA = {"qa", "supervisor", "riesgo", "revisores", "aprobador"}


def _vivo(t):
    """La estación del último trabajo que está corriendo, si hay corrida en curso."""
    if t.estado != "en_curso":
        return None
    corriendo = [j for j in t.trabajos if j.get("status") == "in_progress"]
    if not corriendo:
        return None
    nombre = (corriendo[-1].get("name") or "").split(" / ")[-1]
    return VIVO.get(re.split(r"[\s(]", nombre.strip())[0])


def ctx_mapa(t):
    if t.estado in ("en_cola", "sin_ejecutar"):
        return {"est": {"entrada": "act"}, "orden": {"entrada": 0}, "actual": "entrada", "texto": AHORA["entrada"]}
    pasos, vivo = t.pasos, _vivo(t)
    hay = lambda etapa: any(p["etapa"] == etapa for p in pasos)  # noqa: E731
    intentos = max((p["intento"] for p in pasos if p["etapa"] == "programar"), default=0)
    entradas = [([], "entrada")]  # (tramos que se recorren, estación a la que se llega), en orden

    def ir(tramos, estacion):
        entradas.append((tramos, estacion))

    def llegado(estacion):
        return any(e == estacion for _, e in entradas)

    ficha = bool(t.ficha) or hay("ficha") or vivo == "ficha"
    plan = bool(t.plan) or hay("arquitecto") or vivo == "arq"
    puerta_pasada = ficha and t.estado != "ficha_lista" and vivo != "ficha"
    construyendo = (hay("programar") or t.estado in ("pr_listo", "borrador", "conflicto", "integrada", "bloqueada")
                    or vivo in ({"developer", "verificar", "partes"} | DESPUES_DEL_QA)
                    or (t.estado == "en_curso" and vivo is None and not ficha and not plan))
    if ficha:
        ir(["s1"], "ficha")
        if vivo != "ficha":
            ir(["s2"], "puerta")
    if plan:
        ir(["p1"], "arq")
        if t.plan:
            ir(["p2"], "aprobplan")
            if construyendo:
                ir(["p3"], "partes")
    if construyendo and (not ficha or puerta_pasada) and (not plan or llegado("partes")):
        ir(["p4"] if plan else ["s3"] if ficha else ["s1", "s2", "s3"], "developer")
        # Tras cada intento del developer corren los tests, hayan pasado o no.
        if hay("programar") or vivo in {"verificar"} | DESPUES_DEL_QA or t.estado in ("pr_listo", "borrador", "conflicto", "integrada"):
            ir(["s4"], "verificar")
        if hay("qa") or vivo in DESPUES_DEL_QA or t.estado in ("pr_listo", "borrador", "conflicto", "integrada"):
            ir(["s5"], "qa")
        if intentos >= 2:
            ir(["falla2"], "falla2")
        if hay("supervisor") or vivo == "supervisor":
            ir(["supin"], "supervisor")
            if intentos >= 3:
                ir(["int3"], "int3")
        if t.estado == "bloqueada":
            ir(["supbloq"] if llegado("supervisor") else [], "bloqueada")
        elif t.estado == "borrador":
            ir(["s6a", "borr"], "borrador")
        elif t.riesgo or t.estado in ("pr_listo", "conflicto", "integrada") or vivo in {"riesgo", "revisores", "aprobador"}:
            ir(["s6a", "s6b"], "riesgo")
            nivel = (t.riesgo or {}).get("nivel")
            if nivel == "bajo":
                ir(["b1"], "fusion")
                if t.estado == "integrada":
                    ir(["b2"], "hecha")
            elif nivel == "alto" or vivo in {"revisores", "aprobador"}:
                evidencia = bool(t.revision) or hay("revisor") or vivo == "revisores"
                ir(["a1"], "revisores") if evidencia else ir(["a1"], None)
                if hay("aprobador") or vivo == "aprobador":
                    ir(["a2"], "aprobador")
                if t.estado in ("pr_listo", "conflicto", "integrada"):
                    ir(["a2", "a3"] if not llegado("aprobador") else ["a3"], "mergear")
                    if t.estado == "integrada":
                        ir(["a4"], "hecha")
            elif t.estado == "integrada":
                ir([], "hecha")
    elif t.estado == "en_curso" and vivo is None and len(entradas) == 1:
        ir(["s1", "s2", "s3"], "developer")
    if t.estado == "bloqueada" and not llegado("bloqueada"):
        ir([], "bloqueada")
    elif t.estado == "integrada" and not llegado("hecha"):
        ir([], "hecha")

    actual = {"ficha_lista": "puerta", "plan_listo": "aprobplan", "bloqueada": "bloqueada", "borrador": "borrador", "integrada": "hecha"}.get(t.estado)
    nivel = (t.riesgo or {}).get("nivel")
    if actual is None and t.estado in ("pr_listo", "conflicto"):
        actual = "mergear" if nivel == "alto" or t.estado == "conflicto" and nivel != "bajo" else "fusion" if nivel == "bajo" else "riesgo"
    if actual is None:
        actual = vivo or next((e for _, e in reversed(entradas) if e not in ("falla2", "int3")), "entrada")
    est, orden = {}, {}
    for n, (tramos, estacion) in enumerate(entradas):
        for tramo in tramos:
            orden.setdefault(tramo, n)
        if estacion:
            est[estacion] = "vis"
            orden.setdefault(estacion, n)
    if actual not in est:
        est[actual] = "vis"
        orden.setdefault(actual, len(entradas))
    if actual != "hecha":
        est[actual] = "act"
    if t.estado == "descartada":
        est = {k: "vis" for k in est}  # terminó sin llegar a ningún lado: se ve el camino que hizo, sin latido
    texto = "Descartada" if t.estado == "descartada" else AHORA.get(actual, "")
    if t.estado == "conflicto":
        texto = "PR en conflicto: hay que rehacerlo antes de mergear"
    return {"est": est, "orden": orden, "actual": actual, "texto": texto}
