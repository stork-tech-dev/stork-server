"""Cliente mínimo de la API de bots de Telegram."""
import httpx


class ErrorTelegram(Exception):
    pass


class Telegram:
    def __init__(self, token, cliente=None):
        self._token = token
        self.http = cliente or httpx.Client(timeout=20)

    def _llamar(self, metodo, **datos):
        r = self.http.post(f"https://api.telegram.org/bot{self._token}/{metodo}", json=datos)
        # Sin raise_for_status: su mensaje incluiría la URL, que lleva el token.
        if r.status_code >= 400:
            raise ErrorTelegram(f"{metodo}: {r.status_code}")

    def responder(self, callback_id, texto="", alerta=False):
        self._llamar("answerCallbackQuery", callback_query_id=callback_id, text=texto, show_alert=alerta)

    def enviar(self, chat_id, texto, botones):
        self._llamar("sendMessage", chat_id=chat_id, text=texto, disable_web_page_preview=True,
                     reply_markup={"inline_keyboard": botones})

    def editar(self, chat_id, message_id, texto, botones):
        self._llamar("editMessageText", chat_id=chat_id, message_id=message_id, text=texto,
                     disable_web_page_preview=True, reply_markup={"inline_keyboard": botones})

    def registrar_webhook(self, url, secreto):
        self._llamar("setWebhook", url=url, secret_token=secreto, allowed_updates=["callback_query", "message"])
