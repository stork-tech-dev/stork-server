import unittest

from app.acciones import Rechazado
from app.botones import decodificar
from app.panel.acciones_panel import pedir

SHA = "8e609bf" + "0" * 33


class GH:
    def __init__(self, pr=None):
        self.llamadas, self.datos_pr = [], pr

    def id_repo(self, repo):
        return 7

    def nombre_repo(self, repo_id):
        return "o/r"

    def issue(self, repo, n):
        return {"state": "open", "labels": [{"name": "ficha-lista"}]}

    def pr(self, repo, n):
        return self.datos_pr

    def poner_etiqueta(self, *a):
        self.llamadas.append(("etiqueta",) + a)

    def quitar_etiqueta(self, *a):
        self.llamadas.append(("quitar",) + a)

    def mergear(self, *a):
        self.llamadas.append(("mergear",) + a)


class TG:
    def __init__(self):
        self.enviados = []

    def enviar(self, chat_id, texto, botones):
        self.enviados.append((chat_id, texto, botones))


def pr():
    return {"state": "open", "draft": False, "mergeable": True, "html_url": "https://x/pr/27", "user": {"login": "github-actions[bot]"},
            "head": {"ref": "agent/26", "sha": SHA, "repo": {"full_name": "o/r"}},
            "base": {"ref": "dev", "repo": {"default_branch": "dev", "full_name": "o/r"}}}


class Panel(unittest.TestCase):
    def test_ejecutar_actua_directo(self):
        gh, tg = GH(), TG()
        self.assertIn("Ejecutando", pedir("e", "o/r", 5, "", gh, tg, {"o/r"}, 111, "10:00"))
        self.assertEqual(gh.llamadas, [("etiqueta", "o/r", 5, "ok")])
        self.assertEqual(tg.enviados, [])

    def test_mergear_solo_manda_la_confirmacion(self):
        gh, tg = GH(pr()), TG()
        texto = pedir("m", "o/r", 27, "8e609bf", gh, tg, {"o/r"}, 111, "10:00")
        self.assertIn("Telegram", texto)
        self.assertEqual(gh.llamadas, [])
        chat, mensaje, botones = tg.enviados[0]
        self.assertEqual(chat, 111)
        self.assertIn("panel", mensaje)
        self.assertEqual([decodificar(b["callback_data"]).tipo for b in botones[0]], ["M", "x"])

    def test_descartar_manda_si_y_cancelar(self):
        gh, tg = GH(), TG()
        pedir("d", "o/r", 5, "", gh, tg, {"o/r"}, 111, "10:00")
        self.assertEqual([decodificar(b["callback_data"]).tipo for b in tg.enviados[0][2][0]], ["d", "n"])
        self.assertEqual(gh.llamadas, [])

    def test_mergear_un_pr_invalido_no_manda_nada(self):
        datos = pr()
        datos["draft"] = True
        gh, tg = GH(datos), TG()
        with self.assertRaises(Rechazado):
            pedir("m", "o/r", 27, "8e609bf", gh, tg, {"o/r"}, 111, "10:00")
        self.assertEqual(tg.enviados, [])

    def test_aprobar_y_pedir_otra_ficha_actuan_directo(self):
        gh, tg = GH(), TG()
        self.assertIn("Aprobada", pedir("a", "o/r", 5, "", gh, tg, {"o/r"}, 111, "10:00"))
        self.assertIn("otra ficha", pedir("f", "o/r", 5, "", gh, tg, {"o/r"}, 111, "10:00"))
        self.assertEqual(gh.llamadas, [("quitar", "o/r", 5, "ficha-lista"), ("etiqueta", "o/r", 5, "aprobada"),
                                       ("quitar", "o/r", 5, "ficha-lista"), ("etiqueta", "o/r", 5, "ficha")])
        self.assertEqual(tg.enviados, [])

    def test_que_stork_decida_pide_la_ficha_sin_elegir_modelo(self):
        gh, tg = GH(), TG()
        self.assertIn("Ejecutando", pedir("q", "o/r", 5, "", gh, tg, {"o/r"}, 111, "10:00"))
        self.assertEqual(gh.llamadas[-1], ("etiqueta", "o/r", 5, "ficha"))
        self.assertEqual(tg.enviados, [])

    def test_accion_desconocida(self):
        with self.assertRaises(Rechazado):
            pedir("x", "o/r", 5, "", GH(), TG(), {"o/r"}, 111, "10:00")

    def test_lanzar_actua_directo(self):
        gh, tg = GH(), TG()
        pedir("s", "o/r", 5, "", gh, tg, {"o/r"}, 111, "10:00")
        self.assertEqual(gh.llamadas, [("quitar", "o/r", 5, "espera"), ("quitar", "o/r", 5, "ficha-lista"), ("etiqueta", "o/r", 5, "dev:sonnet")])
        self.assertEqual(tg.enviados, [])


if __name__ == "__main__":
    unittest.main()
