"""Qué hace cada botón. Siempre revisa el estado actual en GitHub antes de actuar."""
from dataclasses import dataclass

from app.botones import Accion, codificar

LANZAR = {"h": "dev", "s": "dev:sonnet", "p": "plan", "q": "ficha"}  # «q»: que el Analista diga si es chica, mediana o grande


def _destino_del_reintento(gh, nombre, n):
    """Etiqueta con la que se reintenta una tarea bloqueada: la que corresponde a lo último que el motor intentó.
    Si el plan no llegó a armarse, se vuelve a pedir el plan; si hay ficha, se construye desde ella; si no, desde cero."""
    destino = "dev"
    for c in gh.comentarios(nombre, n):
        if (c.get("user") or {}).get("login") != "github-actions[bot]":
            continue
        cuerpo = c.get("body") or ""
        if cuerpo.startswith("<!-- stork-ficha:"):
            destino = "aprobada"
        elif cuerpo.startswith("No pude armar un plan válido"):
            destino = "plan"
    return destino


class Rechazado(Exception):
    """No se hace nada; el mensaje se le muestra al usuario."""


@dataclass
class Resultado:
    texto: str
    botones: list  # filas de inline_keyboard; [] quita los botones


def _boton(texto, tipo, accion):
    return {"text": texto, "callback_data": codificar(Accion(tipo, accion.repo, accion.numero, accion.sha))}


def _botones_del_pr(accion, pr):
    return [[_boton("Mergear", "m", accion), {"text": "Ver", "url": pr["html_url"]}]]


def _validar_pr(pr, accion, nombre):
    if pr["state"] != "open":
        raise Rechazado("El PR ya no está abierto")
    if pr.get("draft"):
        raise Rechazado("El PR está en borrador")
    if pr["user"]["login"] != "github-actions[bot]" or not pr["head"]["ref"].startswith("agent/"):
        raise Rechazado("Solo se mergean PR creados por el agente")
    if pr["head"]["repo"]["full_name"].lower() != nombre.lower():
        raise Rechazado("El PR viene de otro repositorio")
    if pr["base"]["ref"] != pr["base"]["repo"]["default_branch"]:
        raise Rechazado("El PR no apunta a la rama principal")
    if not accion.sha or not pr["head"]["sha"].startswith(accion.sha):
        raise Rechazado("El PR cambió después del aviso: revisalo en GitHub")
    if pr.get("mergeable") is None:
        raise Rechazado("GitHub todavía está calculando si se puede mergear: probá de nuevo")
    if pr["mergeable"] is False:
        raise Rechazado("El PR tiene conflictos: otro cambio se fusionó antes. Reintentá la tarea para rehacerla sobre la rama actual")


def ejecutar(accion, gh, repos, hora):
    nombre = gh.nombre_repo(accion.repo)
    if nombre.lower() not in repos:
        raise Rechazado("Repositorio no permitido")
    n = accion.numero
    if accion.tipo == "n":
        return Resultado("Cancelado", [])
    if accion.tipo in ("H", "S", "P", "Q", "E"):
        raise Rechazado("Esa acción se hace desde el mensaje de la tarea nueva")
    if accion.tipo in ("e", "d", "r", "h", "s", "p", "q", "a", "f"):
        issue = gh.issue(nombre, n)
        if "pull_request" in issue:
            raise Rechazado("Eso es un PR, no una tarea")
        if issue["state"] != "open":
            return Resultado("La tarea ya estaba cerrada", [])
        if accion.tipo in ("a", "f"):
            if "ficha-lista" not in {e["name"] for e in issue.get("labels", [])}:
                raise Rechazado("Esa tarea no tiene una ficha esperando")
            gh.quitar_etiqueta(nombre, n, "ficha-lista")
            if accion.tipo == "a":
                gh.poner_etiqueta(nombre, n, "aprobada")
                return Resultado(f"Aprobada, construyendo ({hora})", [])
            gh.poner_etiqueta(nombre, n, "ficha")
            return Resultado(f"Pidiendo otra ficha ({hora})", [])
        if accion.tipo == "e":
            gh.poner_etiqueta(nombre, n, "ok")
            return Resultado(f"Ejecutando el plan ({hora})", [])
        if accion.tipo in LANZAR:
            gh.quitar_etiqueta(nombre, n, "espera")
            gh.quitar_etiqueta(nombre, n, "ficha-lista")
            gh.poner_etiqueta(nombre, n, LANZAR[accion.tipo])
            return Resultado(f"Ejecutando ({hora})", [])
        if accion.tipo == "d":
            gh.cerrar_issue(nombre, n)
            gh.comentar(nombre, n, "Descartada desde Telegram.")
            return Resultado(f"Descartada ({hora})", [])
        destino = _destino_del_reintento(gh, nombre, n)
        gh.quitar_etiqueta(nombre, n, "bloqueada")
        gh.quitar_etiqueta(nombre, n, destino)  # si ya estaba puesta, GitHub no dispara el evento al ponerla de nuevo
        gh.poner_etiqueta(nombre, n, destino)
        return Resultado(f"Reintentando ({hora})", [])
    pr = gh.pr(nombre, n)
    if accion.tipo == "x":
        return Resultado("Cancelado", _botones_del_pr(accion, pr))
    _validar_pr(pr, accion, nombre)
    if accion.tipo == "m":
        return Resultado(f"¿Mergear #{n}?", [[_boton("Sí, mergear", "M", accion), _boton("Cancelar", "x", accion)]])
    gh.mergear(nombre, n, pr["head"]["sha"])
    gh.comentar(nombre, n, "Merge aprobado desde Telegram.")
    return Resultado(f"Mergeado ({hora})", [])
