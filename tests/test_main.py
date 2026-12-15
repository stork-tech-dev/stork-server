import unittest
from datetime import datetime

from fastapi.testclient import TestClient

from app.config import Config
from app.github import ErrorGitHub
from app.main import crear_app

SECRETO = "s" * 32
CONFIG = Config("1:abc", 111, SECRETO, "ghp", frozenset({"o/r"}), "https://x.example")


class GitHubFalso:
    def __init__(self):
        self.llamadas, self.fallar = [], None

    def nombre_repo(self, repo_id):
        if self.fallar:
            raise self.fallar
        return "o/r"

    def issue(self, repo, n):
        return {"state": "open"}

    def poner_etiqueta(self, *args):
        self.llamadas.append(args)


class TelegramFalso:
    def __init__(self):
        self.respuestas, self.ediciones, self.webhooks = [], [], []

    def responder(self, callback_id, texto="", alerta=False):
        self.respuestas.append((callback_id, texto, alerta))

    def editar(self, chat_id, message_id, texto, botones):
        self.ediciones.append((chat_id, message_id, texto, botones))

    def registrar_webhook(self, url, secreto):
        self.webhooks.append((url, secreto))


def clic(usuario=111, data="e:7:24:"):
    return {"callback_query": {"id": "cb1", "from": {"id": usuario}, "data": data,
                               "message": {"message_id": 9, "chat": {"id": 111},
                                           "text": "Plan para revisar: #24 Algo\nhttps://x/y\n\nviejo resultado"}}}


class Servidor(unittest.TestCase):
    def setUp(self):
        self.gh, self.tg = GitHubFalso(), TelegramFalso()
        app = crear_app(CONFIG, self.gh, self.tg, lambda: datetime(2026, 12, 15, 15, 30))
        self.http = TestClient(app)
        self.ruta = f"/telegram/{SECRETO}"
        self.cab = {"X-Telegram-Bot-Api-Secret-Token": SECRETO}

    def test_salud_y_registro_del_webhook(self):
        with self.http:
            self.assertEqual(self.http.get("/salud").json(), {"ok": True})
        self.assertEqual(self.tg.webhooks, [(f"https://x.example/telegram/{SECRETO}", SECRETO)])

    def test_clic_valido(self):
        r = self.http.post(self.ruta, json=clic(), headers=self.cab)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.gh.llamadas, [("o/r", 24, "ok")])
        self.assertEqual(self.tg.respuestas, [("cb1", "", False)])
        chat, mensaje, texto, botones = self.tg.ediciones[0]
        self.assertEqual((chat, mensaje, botones), (111, 9, []))
        self.assertEqual(texto, "Plan para revisar: #24 Algo\nhttps://x/y\n\nEjecutando el plan (15:30)")

    def test_ruta_o_cabecera_incorrectas(self):
        self.assertEqual(self.http.post("/telegram/otra", json=clic(), headers=self.cab).status_code, 404)
        self.assertEqual(self.http.post(self.ruta, json=clic()).status_code, 404)
        self.assertEqual(self.http.post(self.ruta, json=clic(), headers={"X-Telegram-Bot-Api-Secret-Token": "x"}).status_code, 404)
        self.assertEqual(self.gh.llamadas, [])

    def test_otro_usuario_se_ignora_sin_responder(self):
        r = self.http.post(self.ruta, json=clic(usuario=999), headers=self.cab)
        self.assertEqual(r.status_code, 200)
        self.assertEqual((self.gh.llamadas, self.tg.respuestas, self.tg.ediciones), ([], [], []))

    def test_boton_invalido_o_rechazado_avisa_y_no_edita(self):
        self.http.post(self.ruta, json=clic(data="basura"), headers=self.cab)
        self.assertEqual(self.tg.respuestas[0][1:], ("botón inválido", True))
        self.assertEqual(self.tg.ediciones, [])

    def test_error_de_github(self):
        self.gh.fallar = ErrorGitHub("403 sin permiso")
        r = self.http.post(self.ruta, json=clic(), headers=self.cab)
        self.assertEqual(r.status_code, 200)
        self.assertIn("403 sin permiso", self.tg.respuestas[0][1])

    def test_update_que_no_es_un_clic(self):
        r = self.http.post(self.ruta, json={"message": {"text": "hola"}}, headers=self.cab)
        self.assertEqual((r.status_code, self.tg.respuestas), (200, []))


if __name__ == "__main__":
    unittest.main()
