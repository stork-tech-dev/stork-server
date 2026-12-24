import re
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
        return re.search(r'name="csrf" value="([^"]+)"', self.http.get("/").text).group(1)

    def accion(self, **datos):
        return self.http.post("/accion", content=urlencode(datos), headers={"content-type": "application/x-www-form-urlencoded"}, follow_redirects=False)

    def test_sin_sesion_no_se_ve_nada(self):
        for ruta in ["/", "/planta", "/fabrica", "/tareas", "/tarea/o/r/1", "/proyectos", "/consumo"]:
            r = self.http.get(ruta, follow_redirects=False)
            self.assertEqual((r.status_code, r.headers["location"]), (303, "/login"), ruta)
        self.assertEqual(self.accion(accion="e", repo="o/r", numero="1").status_code, 303)

    def test_login_ok_y_cookie_segura(self):
        r = self.entrar()
        self.assertEqual(r.status_code, 200)
        cookie = self.http.cookies  # el cliente la guardó
        self.assertTrue(cookie)
        self.assertIn("Nueva tarea", r.text)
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
        self.assertNotIn("<b>x</b>", self.http.get("/planta").text)

    def test_tareas_redirige_a_la_planta(self):
        self.entrar()
        r = self.http.get("/tareas?repo=o%2Fr", follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/planta?repo=o%2Fr"))

    def test_cabeceras_de_seguridad(self):
        self.entrar()
        h = self.http.get("/").headers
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
        csp = self.http.get("/").headers["content-security-policy"]
        self.assertIn("style-src-attr 'unsafe-inline'", csp)
        self.assertNotIn("script-src", csp)
        self.assertIn("default-src 'none'", csp)

    def nueva(self, **datos):
        base = {"repo": "o/r", "titulo": "Arreglar el login", "descripcion": "Que no falle", "criterios": "- uno\n- dos",
                "modo": "H", "accion": "ejecutar"}
        return self.http.post("/tareas/nueva", content=urlencode({**base, **datos}),
                              headers={"content-type": "application/x-www-form-urlencoded"}, follow_redirects=False)

    def test_la_pagina_de_nueva_tarea_pide_sesion_y_se_ve(self):
        self.assertEqual(self.http.get("/tareas/nueva", follow_redirects=False).status_code, 303)
        self.entrar()
        r = self.http.get("/tareas/nueva")
        self.assertIn("Hoy van 4 de 10 corridas", r.text)
        self.assertIn('value="espera"', r.text)

    def test_el_formulario_propone_que_stork_decida_por_defecto(self):
        self.entrar()
        html = self.http.get("/tareas/nueva").text
        self.assertRegex(html, r'value="Q" checked')
        self.assertLess(html.index('value="Q"'), html.index('value="H"'))

    def test_el_inicio_resume_el_dia(self):
        r = self.entrar()
        self.assertEqual(r.status_code, 200)
        for texto in ("Esperan tu decisión", "En marcha", "Corridas hoy", "Costo", "Nueva tarea"):
            self.assertIn(texto, r.text)
        self.assertIn("4 / 10", r.text)

    def test_el_menu_marca_la_pagina_activa(self):
        self.entrar()
        self.assertRegex(self.http.get("/").text, r'<a href="/" aria-current="page">Inicio</a>')
        self.assertRegex(self.http.get("/planta").text, r'<a href="/planta" aria-current="page">Planta</a>')

    def test_la_fabrica_se_ve_y_no_usa_style_ni_scripts_en_linea(self):
        self.entrar()
        r = self.http.get("/fabrica")
        self.assertEqual(r.status_code, 200)
        for rol in ("Orquestador", "Analista", "Arquitecto", "Developer", "QA", "Supervisor", "Cuatro revisores", "Aprobador", "Vos"):
            self.assertIn(rol, r.text)
        self.assertEqual(r.text.count('class="esc '), 8)
        self.assertNotIn("<style", r.text)   # la CSP no permite estilos en bloque
        self.assertNotIn("<script", r.text)
        self.assertRegex(r.text, r'<a href="/fabrica" aria-current="page">Fábrica</a>')

    def test_el_css_se_guarda_en_el_navegador_y_viaja_comprimido(self):
        self.entrar()
        pagina = self.http.get("/planta").text
        version = re.search(r'href="/panel\.css\?v=([0-9a-f]+)"', pagina)
        self.assertTrue(version)
        r = self.http.get(f"/panel.css?v={version.group(1)}")
        self.assertIn("immutable", r.headers["cache-control"])
        self.assertEqual(r.headers["content-encoding"], "gzip")
        self.assertIn("--fondo", r.text)
        etag = r.headers["etag"]
        self.assertEqual(self.http.get("/panel.css", headers={"if-none-match": etag}).status_code, 304)
        sin = self.http.get("/panel.css", headers={"accept-encoding": "identity"})
        self.assertNotIn("content-encoding", sin.headers)
        self.assertIn("--fondo", sin.text)

    def test_las_paginas_se_comprimen_salvo_que_traigan_datos_de_la_url(self):
        self.entrar()
        self.assertEqual(self.http.get("/fabrica").headers.get("content-encoding"), "gzip")
        self.assertIsNone(self.http.get("/fabrica?aviso=hola").headers.get("content-encoding"))  # el texto de la URL se refleja: sin comprimir

    def test_la_planta_vive_en_planta(self):
        self.entrar()
        r = self.http.get("/planta")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Te toca", r.text)
        self.assertIn('href="/planta?repo=o/r"', r.text)

    def test_crear_y_ejecutar(self):
        self.entrar()
        r = self.nueva(csrf=self.csrf())
        self.assertEqual(r.status_code, 303)
        self.assertTrue(r.headers["location"].startswith("/planta?aviso="))
        crear = [x for x in self.gh.llamadas if x[0] == "crear"][0]
        self.assertEqual((crear[1], crear[2], crear[4]), ("o/r", "Arreglar el login", ["dev"]))
        self.assertIn("## Criterios de aceptación\n- uno\n- dos", crear[3])
        self.assertEqual(self.lector.invalidaciones, 1)

    def test_crear_sin_ejecutar_y_planificada(self):
        self.entrar()
        token = self.csrf()
        self.nueva(csrf=token, accion="espera", modo="S")
        self.nueva(csrf=token, titulo="Otra tarea distinta", modo="P")
        self.assertEqual([x[4] for x in self.gh.llamadas if x[0] == "crear"], [["espera"], ["plan"]])

    def test_sin_token_no_crea(self):
        self.entrar()
        self.assertEqual(self.nueva().status_code, 403)
        self.assertEqual(self.nueva(csrf="malo").status_code, 403)
        self.assertEqual([x for x in self.gh.llamadas if x[0] == "crear"], [])

    def test_errores_vuelven_al_formulario_con_lo_escrito(self):
        self.entrar()
        r = self.nueva(csrf=self.csrf(), titulo="abc", descripcion="mi descripción larga")
        self.assertEqual(r.status_code, 200)
        self.assertIn("entre 5 y 90", r.text)
        self.assertIn("mi descripción larga", r.text)
        self.assertEqual([x for x in self.gh.llamadas if x[0] == "crear"], [])

    def test_repo_ajeno_y_tope(self):
        self.entrar()
        token = self.csrf()
        self.assertIn("no permitido", self.nueva(csrf=token, repo="otro/repo").text)
        self.gh.n_corridas = 10
        self.assertIn("10 corridas", self.nueva(csrf=token).text)
        self.assertEqual([x for x in self.gh.llamadas if x[0] == "crear"], [])
        self.assertEqual(self.nueva(csrf=token, accion="espera").status_code, 303)

    def test_las_acciones_vacian_el_cache(self):
        self.entrar()
        self.accion(accion="e", repo="o/r", numero="1", csrf=self.csrf())
        self.assertEqual(self.lector.invalidaciones, 1)

    def test_panel_apagado_sin_hash(self):
        sin = Config(telegram_token="1:abc", usuario=111, secreto=SECRETO, github_token="ghp", repos=frozenset({"o/r"}),
                     url_publica="https://x.example")
        http = TestClient(crear_app(sin, self.gh, self.tg, lambda: datetime(2026, 12, 17)))
        self.assertEqual(http.get("/login").status_code, 404)
        self.assertEqual(http.get("/salud").status_code, 200)


if __name__ == "__main__":
    unittest.main()
