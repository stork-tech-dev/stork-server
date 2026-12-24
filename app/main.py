"""Servidor de los botones de Telegram. Sin estado: GitHub es la fuente de verdad."""
import logging
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime
from hmac import compare_digest
from zoneinfo import ZoneInfo

from fastapi import Body, FastAPI, Header, HTTPException

from app.acciones import Rechazado, ejecutar
from app.botones import decodificar
from app.compresion import GzipSinConsulta
from app.config import desde_entorno
from app.github import ErrorGitHub, GitHub
from app.nueva import CREAR, crear_desde_boton, vista_previa
from app.telegram import ErrorTelegram, Telegram

registro = logging.getLogger("stork")


def crear_app(config, gh, tg, ahora, lector=None):
    @asynccontextmanager
    async def ciclo(_app):
        try:
            tg.registrar_webhook(f"{config.url_publica}/telegram/{config.secreto}", config.secreto)
        except ErrorTelegram as error:
            registro.error("No se pudo registrar el webhook: %s", error)
        propio = getattr(app.state, "lector_propio", None)
        if propio:
            propio.arrancar()  # mantiene el caché al día para que las páginas respondan sin esperar a GitHub
        yield
        if propio:
            propio.parar()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=ciclo)

    @app.get("/salud")
    def salud():
        return {"ok": True}

    def atender_clic(clic):
        try:
            accion = decodificar(clic.get("data", ""))
            if accion.tipo in CREAR:
                resultado = crear_desde_boton(accion, (clic.get("message") or {}).get("text", ""), gh, config)
            else:
                resultado = ejecutar(accion, gh, config.repos, ahora().strftime("%H:%M"))
        except (ValueError, Rechazado) as error:
            tg.responder(clic["id"], str(error), True)
            return
        except ErrorGitHub as error:
            tg.responder(clic["id"], f"GitHub respondió: {error}", True)
            return
        tg.responder(clic["id"])
        mensaje = clic.get("message") or {}
        base = (mensaje.get("text") or "").split("\n\n")[0]
        tg.editar(mensaje["chat"]["id"], mensaje["message_id"], f"{base}\n\n{resultado.texto}", resultado.botones)

    def atender_mensaje(mensaje):
        chat = mensaje.get("chat") or {}
        if chat.get("type") != "private" or not re.match(r"/tarea(@\w+)?(\s|$)", mensaje.get("text") or ""):
            return
        try:
            texto, botones = vista_previa(mensaje["text"], config, gh)
        except (ValueError, Rechazado) as error:
            tg.enviar(chat["id"], str(error), [])
            return
        except ErrorGitHub as error:
            tg.enviar(chat["id"], f"GitHub respondió: {error}", [])
            return
        tg.enviar(chat["id"], texto, botones)

    @app.post("/telegram/{secreto}")
    def webhook(secreto: str, update: dict = Body(...),
                x_telegram_bot_api_secret_token: str | None = Header(default=None)):
        if not (compare_digest(secreto, config.secreto)
                and compare_digest(x_telegram_bot_api_secret_token or "", config.secreto)):
            raise HTTPException(status_code=404)
        clic, mensaje = update.get("callback_query"), update.get("message")
        # Telegram reintenta si no recibe 200: siempre se responde 200.
        if ((clic or mensaje or {}).get("from") or {}).get("id") != config.usuario:
            return {"ok": True}
        try:
            if clic:
                atender_clic(clic)
            else:
                atender_mensaje(mensaje)
        except (ErrorTelegram, KeyError) as error:
            registro.error("No se pudo responder: %s", error)
        return {"ok": True}

    if config.panel_hash:
        from app.panel.lector import Lector
        from app.panel.rutas import crear_panel
        from app.panel.sesion import Limitador, Sesiones
        reloj = time.monotonic
        if not lector:
            lector = app.state.lector_propio = Lector(gh, config.repos, reloj, max_por_dia=config.max_por_dia, servir_viejo=True)
        app.include_router(crear_panel(config, gh, tg, lector, Sesiones(config.panel_secreto, time.time), Limitador(reloj), ahora))
        app.add_middleware(GzipSinConsulta)
    return app


def crear():
    config = desde_entorno()
    zona = ZoneInfo("America/Argentina/Buenos_Aires")
    return crear_app(config, GitHub(config.github_token), Telegram(config.telegram_token),
                     lambda: datetime.now(zona))
