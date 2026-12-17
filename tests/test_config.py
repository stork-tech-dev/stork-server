import unittest

from app.config import desde_entorno

BASE = {"TELEGRAM_BOT_TOKEN": "1:abc", "TELEGRAM_USER_ID": "5667846417",
        "TELEGRAM_WEBHOOK_SECRET": "a" * 32, "GITHUB_TOKEN": "ghp_x",
        "REPOS": "Stork-Tech-Dev/Gestion-base, otro/repo", "PUBLIC_URL": "https://x.up.railway.app/"}


class Config(unittest.TestCase):
    def test_valida(self):
        c = desde_entorno(BASE)
        self.assertEqual(c.usuario, 5667846417)
        self.assertEqual(c.repos, frozenset({"stork-tech-dev/gestion-base", "otro/repo"}))
        self.assertEqual(c.url_publica, "https://x.up.railway.app")

    def test_invalida(self):
        casos = [{**BASE, "TELEGRAM_BOT_TOKEN": ""}, {**BASE, "TELEGRAM_USER_ID": "abc"},
                 {**BASE, "TELEGRAM_WEBHOOK_SECRET": "corto"},
                 {**BASE, "TELEGRAM_WEBHOOK_SECRET": "a/" * 20}, {**BASE, "REPOS": ""},
                 {**BASE, "REPOS": "sinbarra"}, {**BASE, "PUBLIC_URL": "http://x"}]
        casos.append({k: v for k, v in BASE.items() if k != "GITHUB_TOKEN"})
        for env in casos:
            with self.assertRaises(ValueError, msg=env):
                desde_entorno(env)

    def test_panel_opcional_y_validado(self):
        self.assertEqual(desde_entorno(BASE).panel_hash, "")
        c = desde_entorno({**BASE, "PANEL_PASSWORD_HASH": "scrypt$aa$bb", "PANEL_SESSION_SECRET": "p" * 32, "MAX_POR_DIA": "7"})
        self.assertEqual((c.panel_hash, c.panel_secreto, c.max_por_dia), ("scrypt$aa$bb", "p" * 32, 7))
        for malo in [{"PANEL_PASSWORD_HASH": "scrypt$aa$bb"},  # sin secreto de sesión
                     {"PANEL_PASSWORD_HASH": "scrypt$aa$bb", "PANEL_SESSION_SECRET": "corto"},
                     {"MAX_POR_DIA": "x"}]:
            with self.assertRaises(ValueError, msg=malo):
                desde_entorno({**BASE, **malo})


if __name__ == "__main__":
    unittest.main()
