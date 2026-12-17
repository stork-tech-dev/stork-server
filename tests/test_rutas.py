import unittest
from datetime import datetime
from urllib.parse import urlencode

from fastapi.testclient import TestClient

from app.config import Config
from app.main import crear_app
from app.panel.sesion import hash_clave
from ayudas import GitHubFalso, LectorFalso, TelegramFalso, tarea

SECRETO = "s" * 32
CLAVE = "una clave larga de prueba"
CONFIG = Config(telegram_token="1:abc", usuario=111, secreto=SECRETO, github_token="ghp", repos=frozenset({"o/r"}),
                url_publica="https://x.example", panel_hash=hash_clave(CLAVE), panel_secreto="p" * 32, max_por_dia=10)


class Panel(unittest.TestCase):
    def setUp(self):
        self.gh, self.tg = GitHubFalso(), TelegramFalso()
        self.lector = LectorFalso([tarea(1, "pr_listo"), tarea(4, "bloqueada", titulo="<b>x</b>")])
        self.http = TestClient(crear_app(CONFIG, self.gh, self.tg, lambda: datetime(2026, 12, 17, 15, 30), lector=self.lector),
                               base_url="https://panel.example")

    def entrar(self):
        r = self.http.post("/login", content=urlencode({"clave": CLAVE}), headers={"content-type": "application/x-www-form-urlencoded"}, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        return self.http.get("/", follow_redirects=False)

    def csrf(self):
        import re
        return re.search(r'name="csrf" value="([^"]+)"', self.http.get("/tareas").text).group(1)

    def accion(self, **datos):
        return self.http.post("/accion", content=urlencode(datos), headers={"content-type": "application/x-www-form-urlencoded"}, follow_redirects=False)

    def test_sin_sesion_no_se_ve_nada(self):
        for ruta in ["/", "/tareas", "/tarea/o/r/1", "/proyectos", "/consumo"]:
            r = self.http.get(ruta, follow_redirects=False)
            self.assertEqual((r.status_code, r.headers["location"]), (303, "/login"), ruta)
        self.assertEqual(self.accion(accion="e", repo="o/r", numero="1").status_code, 303)

    def test_login_ok_y_cookie_segura(self):
        r = self.entrar()
        self.assertEqual(r.status_code, 200)
        cookie = self.http.cookies  # el cliente la guardó
        self.assertTrue(cookie)
        self.assertIn("Hola", r.text)
        cabecera = self.http.post("/login", content=urlencode({"clave": CLAVE}), headers={"content-type": "application/x-www-form-urlencoded"},
                                  follow_redirects=False).headers["set-cookie"]
        for pedazo in ("HttpOnly", "Secure", "SameSite=strict"):
            self.assertIn(pedazo.lower(), cabecera.lower())

    def test_clave_mala_y_bloqueo(self):
        for _ in range(5):
            r = self.http.post("/login", content=urlencode({"clave": "mala"}), headers={"content-type": "application/x-www-form-urlencoded"})
            self.assertIn("Contraseña incorrecta", r.text)
        r = self.http.post("/login", content=urlencode({"clave": CLAVE}), headers={"content-type": "application/x-www-form-urlencoded"})
        self.assertEqual(r.status_code, 429)

    def test_accion_sin_token_o_con_token_malo(self):
        self.entrar()
        self.assertEqual(self.accion(accion="e", repo="o/r", numero="1").status_code, 403)
        self.assertEqual(self.accion(accion="e", repo="o/r", numero="1", csrf="malo").status_code, 403)
        self.assertEqual(self.gh.llamadas, [])

    def test_ejecutar_actua_y_mergear_solo_pide_confirmacion(self):
        self.entrar()
        token = self.csrf()
        self.assertEqual(self.accion(accion="e", repo="o/r", numero="1", csrf=token).status_code, 303)
        self.assertEqual(self.gh.llamadas, [("etiqueta", "o/r", 1, "ok")])
        self.accion(accion="m", repo="o/r", numero="1", sha="8e609bf", csrf=token)
        self.assertEqual(len(self.tg.enviados), 1)
        self.assertNotIn("mergear", [x[0] for x in self.gh.llamadas])

    def test_repo_fuera_de_la_lista(self):
        self.entrar()
        r = self.accion(accion="e", repo="otro/repo", numero="1", csrf=self.csrf())
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.gh.llamadas, [])

    def test_html_del_titulo_se_escapa(self):
        self.entrar()
        self.assertNotIn("<b>x</b>", self.http.get("/tareas").text)

    def test_cabeceras_de_seguridad(self):
        self.entrar()
        h = self.http.get("/tareas").headers
        self.assertIn("default-src 'none'", h["content-security-policy"])
        self.assertEqual((h["x-frame-options"], h["cache-control"]), ("DENY", "no-store"))

    def test_vuelve_a_la_pagina_de_origen_y_nunca_a_otro_sitio(self):
        self.entrar()
        token = self.csrf()
        r = self.http.post("/accion", content=urlencode({"accion": "e", "repo": "o/r", "numero": "1", "csrf": token}),
                           headers={"content-type": "application/x-www-form-urlencoded", "referer": "https://panel.example/tarea/o/r/1?x=1"},
                           follow_redirects=False)
        self.assertTrue(r.headers["location"].startswith("/tarea/o/r/1?aviso="))
        r = self.http.post("/accion", content=urlencode({"accion": "e", "repo": "o/r", "numero": "1", "csrf": token}),
                           headers={"content-type": "application/x-www-form-urlencoded", "referer": "https://panel.example//otro.com/x"},
                           follow_redirects=False)
        self.assertTrue(r.headers["location"].startswith("/?aviso="))

    def test_la_csp_deja_los_estilos_en_linea_pero_no_scripts(self):
        self.entrar()
        csp = self.http.get("/tareas").headers["content-security-policy"]
        self.assertIn("style-src-attr 'unsafe-inline'", csp)
        self.assertNotIn("script-src", csp)
        self.assertIn("default-src 'none'", csp)

    def test_panel_apagado_sin_hash(self):
        sin = Config(telegram_token="1:abc", usuario=111, secreto=SECRETO, github_token="ghp", repos=frozenset({"o/r"}),
                     url_publica="https://x.example")
        http = TestClient(crear_app(sin, self.gh, self.tg, lambda: datetime(2026, 12, 17)))
        self.assertEqual(http.get("/login").status_code, 404)
        self.assertEqual(http.get("/salud").status_code, 200)


if __name__ == "__main__":
    unittest.main()
