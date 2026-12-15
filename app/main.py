"""Servidor de los botones de Telegram. Sin estado: GitHub es la fuente de verdad."""
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from hmac import compare_digest
from zoneinfo import ZoneInfo

from fastapi import Body, FastAPI, Header, HTTPException

from app.acciones import Rechazado, ejecutar
from app.botones import decodificar
from app.config import desde_entorno
from app.github import ErrorGitHub, GitHub
from app.telegram import ErrorTelegram, Telegram

registro = logging.getLogger("stork")


def crear_app(config, gh, tg, ahora):
    @asynccontextmanager
    async def ciclo(_app):
        try:
            tg.registrar_webhook(f"{config.url_publica}/telegram/{config.secreto}", config.secreto)
        except ErrorTelegram as error:
            registro.error("No se pudo registrar el webhook: %s", error)
        yield

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=ciclo)

    @app.get("/salud")
    def salud():
        return {"ok": True}

    @app.post("/telegram/{secreto}")
    def webhook(secreto: str, update: dict = Body(...),
                x_telegram_bot_api_secret_token: str | None = Header(default=None)):
        if not (compare_digest(secreto, config.secreto)
                and compare_digest(x_telegram_bot_api_secret_token or "", config.secreto)):
            raise HTTPException(status_code=404)
        clic = update.get("callback_query")
        # Telegram reintenta si no recibe 200: siempre se responde 200.
        if not clic or (clic.get("from") or {}).get("id") != config.usuario:
            return {"ok": True}
        try:
            try:
                resultado = ejecutar(decodificar(clic.get("data", "")), gh, config.repos,
                                     ahora().strftime("%H:%M"))
            except (ValueError, Rechazado) as error:
                tg.responder(clic["id"], str(error), True)
                return {"ok": True}
            except ErrorGitHub as error:
                tg.responder(clic["id"], f"GitHub respondió: {error}", True)
                return {"ok": True}
            tg.responder(clic["id"])
            mensaje = clic.get("message") or {}
            base = (mensaje.get("text") or "").split("\n\n")[0]
            tg.editar(mensaje["chat"]["id"], mensaje["message_id"], f"{base}\n\n{resultado.texto}",
                      resultado.botones)
        except (ErrorTelegram, KeyError) as error:
            registro.error("No se pudo responder al botón: %s", error)
        return {"ok": True}

    return app


def crear():
    config = desde_entorno()
    zona = ZoneInfo("America/Argentina/Buenos_Aires")
    return crear_app(config, GitHub(config.github_token), Telegram(config.telegram_token),
                     lambda: datetime.now(zona))
