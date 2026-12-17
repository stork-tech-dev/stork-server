import re
import unittest

from ayudas import LectorFalso, PR, tarea
from app.panel.vistas import ctx_consumo, ctx_inicio, ctx_proyecto, ctx_proyectos, ctx_tarea, ctx_tareas, entorno

FICHA = {"que": "Hacer algo", "prueba": ["Se ve"], "dudas": ["¿Cuál?"], "alcance": ["a.py"], "complejidad": "media",
         "sugerido": "sonnet", "grande": True, "modelo": "sonnet", "pedido": "0123456789abcdef", "actual": True}


class Vistas(unittest.TestCase):
    def setUp(self):
        self.lector = LectorFalso([tarea(1, "pr_listo", pr={"number": 9, "draft": False, "merged_at": None}), tarea(2, "en_curso"),
                                   tarea(3, "integrada", cerrada="2026-12-16T14:00:00Z"), tarea(4, "bloqueada"), tarea(5, "en_cola")])

    def test_inicio_separa_lo_que_te_toca(self):
        ctx = ctx_inicio(self.lector)
        self.assertEqual(sorted(t.numero for t in ctx["te_toca"]), [1, 4])
        self.assertEqual([t.numero for t, _ in ctx["en_curso"]], [2])
        self.assertEqual((ctx["corridas"], ctx["tope"]), (4, 10))

    def test_tareas_columnas_y_filtro(self):
        cols = ctx_tareas(self.lector, "")["columnas"]
        self.assertEqual([n for n, _ in cols], ["En cola", "En curso", "Te toca", "Integradas"])
        self.assertEqual(ctx_tareas(self.lector, "otro/repo")["columnas"][0][1], [])

    def test_proyecto_historial_y_filtro_por_mes(self):
        self.assertEqual([t.numero for t in ctx_proyecto(self.lector, "o/r", "2026-12")["hechas"]], [3])
        self.assertEqual(ctx_proyecto(self.lector, "o/r", "2026-11")["hechas"], [])
        self.assertAlmostEqual(ctx_proyecto(self.lector, "o/r", "")["total"], 0.19)

    def test_consumo(self):
        ctx = ctx_consumo(self.lector)
        self.assertEqual(list(ctx["por_modelo"]), ["sonnet"])
        self.assertEqual(ctx["mas_caras"][0].numero in (1, 2, 3, 4, 5), True)

    def test_render_escapa_html(self):
        malo = tarea(7, "bloqueada", titulo="<script>alert(1)</script>")
        env = entorno()
        html = env.get_template("tareas.html").render(**ctx_tareas(LectorFalso([malo]), ""), aviso="", csrf="c", pagina="tareas", refrescar=False)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_mergear_lleva_el_numero_del_pr_no_el_del_issue(self):
        pr = {**PR, "number": 41}
        lector = LectorFalso([tarea(7, "pr_listo", pr=pr)])
        html = entorno().get_template("tarea.html").render(csrf="tok", aviso="", aviso_github="", refrescar=False, pagina="tareas",
                                                           **ctx_tarea(lector, "o/r", 7))
        formulario = re.search(r'<form(?:(?!</form>).)*name="accion" value="m"(?:(?!</form>).)*</form>', html, re.S).group(0)
        self.assertIn('name="numero" value="41"', formulario)
        self.assertNotIn('name="numero" value="7"', formulario)
        self.assertIn('name="sha" value="8e609bf"', formulario)

    def test_el_chip_y_la_tarjeta_de_riesgo(self):
        riesgo = {"nivel": "alto", "motivos": ["Cambia dependencias", "Borra archivos de tests"], "sha": "abc1234", "modo": "sombra", "fusion": False}
        lector = LectorFalso([tarea(7, "pr_listo", riesgo=riesgo)])
        html = entorno().get_template("tarea.html").render(csrf="tok", aviso="", aviso_github="", refrescar=False, pagina="tareas",
                                                           **ctx_tarea(lector, "o/r", 7))
        self.assertIn("Riesgo alto", html)
        self.assertIn("Cambia dependencias", html)
        self.assertIn("Borra archivos de tests", html)
        self.assertIn("Lo calcula código del motor", html)

    def test_riesgo_bajo_fusionada_sola(self):
        riesgo = {"nivel": "bajo", "motivos": [], "sha": "abc1234", "modo": "activo", "fusion": True}
        lector = LectorFalso([tarea(7, "integrada", riesgo=riesgo)])
        html = entorno().get_template("tarea.html").render(csrf="tok", aviso="", aviso_github="", refrescar=False, pagina="tareas",
                                                           **ctx_tarea(lector, "o/r", 7))
        self.assertIn("Riesgo bajo", html)
        self.assertIn("Se fusionó sola", html)

    def test_sin_riesgo_no_hay_chip(self):
        lector = LectorFalso([tarea(7, "pr_listo")])
        html = entorno().get_template("tarea.html").render(csrf="tok", aviso="", aviso_github="", refrescar=False, pagina="tareas",
                                                           **ctx_tarea(lector, "o/r", 7))
        self.assertNotIn("Riesgo", html)

    def test_el_motivo_se_escapa(self):
        riesgo = {"nivel": "alto", "motivos": ["<script>x</script>"], "sha": "abc1234", "modo": "sombra", "fusion": False}
        lector = LectorFalso([tarea(7, "pr_listo", riesgo=riesgo)])
        html = entorno().get_template("tarea.html").render(csrf="tok", aviso="", aviso_github="", refrescar=False, pagina="tareas",
                                                           **ctx_tarea(lector, "o/r", 7))
        self.assertNotIn("<script>x", html)

    def pagina(self, t):
        lector = LectorFalso([t])
        return entorno().get_template("tarea.html").render(csrf="tok", aviso="", aviso_github="", refrescar=False, pagina="tareas",
                                                           **ctx_tarea(lector, "o/r", t.numero))

    def formularios(self, html):
        return re.findall(r'name="accion" value="(\w)"', html)

    def test_la_ficha_para_revisar(self):
        html = self.pagina(tarea(7, "ficha_lista", ficha=FICHA))
        for esperado in ("Ficha para revisar", "Hacer algo", "Se ve", "¿Cuál?", "a.py", "Se recomienda partirlo en un plan"):
            self.assertIn(esperado, html)
        self.assertEqual(sorted(self.formularios(html)), ["a", "d", "f", "p"])

    def test_ficha_desactualizada_no_se_puede_aprobar(self):
        html = self.pagina(tarea(7, "ficha_lista", ficha={**FICHA, "actual": False}))
        self.assertIn("El pedido cambió después de esta ficha", html)
        self.assertEqual(sorted(self.formularios(html)), ["d", "f", "p"])

    def test_sin_ficha_solo_se_puede_pedir_otra(self):
        self.assertEqual(sorted(self.formularios(self.pagina(tarea(7, "ficha_lista")))), ["d", "f", "p"])

    def test_la_ficha_se_escapa(self):
        html = self.pagina(tarea(7, "ficha_lista", ficha={**FICHA, "que": "<script>x</script>"}))
        self.assertNotIn("<script>x", html)

    def test_ficha_lista_esta_en_te_toca(self):
        columnas = dict(ctx_tareas(LectorFalso([tarea(7, "ficha_lista")]), "")["columnas"])
        self.assertEqual([t.numero for t, _ in columnas["Te toca"]], [7])

    def test_sin_ejecutar_esta_en_cola_y_te_toca(self):
        lector = LectorFalso([tarea(9, "sin_ejecutar")])
        self.assertEqual([t.numero for t in ctx_inicio(lector)["te_toca"]], [9])
        columnas = dict(ctx_tareas(lector, "")["columnas"])
        self.assertEqual([t.numero for t, _ in columnas["En cola"]], [9])

    def test_renderizan_todas_las_paginas(self):
        pr = PR
        plan = [{"titulo": "Modelo", "modelo": "haiku"}, {"titulo": "Pantalla", "modelo": "sonnet"}]
        lector = LectorFalso([tarea(1, "pr_listo", pr=pr), tarea(2, "en_curso", plan=plan), tarea(3, "integrada", cerrada="2026-12-16T14:00:00Z"),
                              tarea(4, "bloqueada"), tarea(5, "plan_listo", plan=plan), tarea(6, "borrador", pr={**pr, "draft": True}),
                              tarea(7, "descartada"), tarea(8, "sin_ejecutar")])
        env = entorno()
        comun = dict(csrf="tok", aviso="", aviso_github="", refrescar=False)
        paginas = {"login.html": {"pagina": "login"},
                   "inicio.html": {**ctx_inicio(lector), "pagina": "inicio"},
                   "tareas.html": {**ctx_tareas(lector, ""), "pagina": "tareas"},
                   "tarea.html": {**ctx_tarea(lector, "o/r", 2), "pagina": "tareas"},
                   "proyectos.html": {**ctx_proyectos(lector), "pagina": "proyectos"},
                   "proyecto.html": {**ctx_proyecto(lector, "o/r", ""), "pagina": "proyectos"},
                   "consumo.html": {**ctx_consumo(lector), "pagina": "consumo"}}
        for nombre, ctx in paginas.items():
            html = env.get_template(nombre).render(**comun, **ctx)
            self.assertIn("</html>", html, nombre)
        inicio = env.get_template("inicio.html").render(**comun, **paginas["inicio.html"])
        self.assertIn('name="accion" value="m"', inicio)      # PR listo: botón Mergear
        self.assertIn('name="accion" value="e"', inicio)      # plan listo: Ejecutar
        self.assertIn('name="accion" value="r"', inicio)      # bloqueada: Reintentar
        self.assertIn('name="accion" value="h"', inicio)      # sin ejecutar: Ejecutar con Haiku
        self.assertIn('name="accion" value="p"', inicio)      # sin ejecutar: que la planifique el arquitecto
        self.assertIn('name="csrf" value="tok"', inicio)
        self.assertIn("Parte 2: Pantalla", env.get_template("tarea.html").render(**comun, **paginas["tarea.html"]))

    def test_filtros(self):
        env = entorno()
        self.assertEqual(env.filters["usd"](0.321), "US$ 0,32")
        self.assertEqual(env.filters["usd"](None), "sin dato")
        self.assertEqual(env.filters["mes"]("2026-12-16T14:00:00Z"), "2026-12")


if __name__ == "__main__":
    unittest.main()
