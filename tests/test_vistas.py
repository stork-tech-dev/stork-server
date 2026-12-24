import re
import unittest
from dataclasses import replace

from ayudas import LectorFalso, P, PR, tarea
from app.panel.vistas import _linea, ctx_consumo, ctx_inicio, ctx_planta, ctx_proyecto, ctx_proyectos, ctx_tarea, entorno

FICHA = {"que": "Hacer algo", "prueba": ["Se ve"], "dudas": ["¿Cuál?"], "alcance": ["a.py"], "complejidad": "media",
         "sugerido": "sonnet", "grande": True, "modelo": "sonnet", "pedido": "0123456789abcdef", "actual": True}


class Vistas(unittest.TestCase):
    def setUp(self):
        self.lector = LectorFalso([tarea(1, "pr_listo", pr={"number": 9, "draft": False, "merged_at": None}), tarea(2, "en_curso"),
                                   tarea(3, "integrada", cerrada="2026-12-16T14:00:00Z"), tarea(4, "bloqueada"), tarea(5, "en_cola")])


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
        html = self.planta(LectorFalso([malo]))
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

    def pagina_tarea(self, tarea_):
        lector = LectorFalso([tarea_])
        return entorno().get_template("tarea.html").render(csrf="tok", aviso="", aviso_github="", refrescar=False, pagina="tareas",
                                                           **ctx_tarea(lector, "o/r", tarea_.numero))

    def test_el_detalle_termina_con_el_mapa_de_caminos_y_marca_donde_esta(self):
        t = tarea(7, "bloqueada")
        html = self.pagina_tarea(t)
        self.assertIn("Por dónde va", html)
        self.assertIn('class="mapa mapa-t"', html)
        self.assertIn("Bloqueada: la fábrica no pudo resolverla", html)
        self.assertRegex(html, r'class="est act"[^>]*><circle class="anillo"')   # la estación actual late
        self.assertRegex(html, r'<path class="rec"')                            # los tramos recorridos se iluminan
        self.assertGreater(html.rindex("Por dónde va"), html.rindex("</summary>") if "</summary>" in html else 0)  # al final

    def test_una_ficha_grande_recomienda_planificar_y_una_chica_aprobar(self):
        grande = self.pagina_tarea(tarea(7, "ficha_lista", ficha=FICHA))
        self.assertLess(grande.index("Planificar con el arquitecto (recomendado)"), grande.index("Aprobar y construir así"))
        self.assertNotIn(">Aprobar<", grande)
        chica = self.pagina_tarea(tarea(7, "ficha_lista", ficha={**FICHA, "grande": False}))
        self.assertLess(chica.index(">Aprobar<"), chica.index("Que la planifique el arquitecto"))
        self.assertNotIn("(recomendado)", chica)

    def test_una_tarea_sin_ejecutar_ofrece_primero_que_stork_decida(self):
        html = self.pagina_tarea(tarea(7, "sin_ejecutar"))
        self.assertLess(html.index("Que Stork decida"), html.index("Ejecutar (Haiku)"))
        self.assertIn('name="accion" value="q"', html)

    def test_el_mapa_de_la_tarea_va_antes_del_recorrido(self):
        t = tarea(7, "pr_listo", pr=PR, ficha={**FICHA}, riesgo={"nivel": "alto", "motivos": ["x"], "sha": "8e609bf", "modo": "codigo"})
        html = self.pagina_tarea(t)
        self.assertLess(html.index("Por dónde va"), html.index("Recorrido"))
        self.assertLess(html.index("Por dónde va"), html.index("Línea de tiempo"))

    def test_el_mapa_arranca_del_lado_donde_esta_la_tarea(self):
        derecha = self.pagina_tarea(tarea(7, "pr_listo", pr=PR, riesgo={"nivel": "alto", "motivos": ["x"], "sha": "8e609bf", "modo": "codigo"}))
        izquierda = self.pagina_tarea(tarea(8, "bloqueada"))
        self.assertIn("mapa-der", derecha)
        self.assertNotIn("mapa-der", izquierda)

    def test_el_mapa_de_la_fabrica_sigue_fijo(self):
        html = entorno().get_template("fabrica.html").render(csrf="tok", aviso="", aviso_github="", refrescar=False, pagina="fabrica")
        self.assertIn('class="mapa"', html)
        self.assertNotIn("mapa-t", html)
        self.assertNotIn('class="rec"', html)
        self.assertEqual(html.count('id="shd"'), 1)   # los símbolos se definen una sola vez

    def test_un_pr_en_conflicto_se_ofrece_rehacerlo(self):
        t = tarea(7, "conflicto", pr=PR, conflicto=True)
        html = self.pagina_tarea(t)
        self.assertIn("PR en conflicto", html)
        self.assertIn('name="accion" value="r"', html)          # Rehacer = reintentar sobre la base actual
        self.assertIn("Rehacer sobre la rama actual", html)
        self.assertNotIn('name="accion" value="m"', html)       # no se puede mergear
        self.assertIn("https://github.com/o/r/pull/9", html)

    def test_en_un_plan_con_conflicto_no_se_ofrece_rehacer(self):
        t = tarea(7, "conflicto", pr=PR, conflicto=True, plan=[{"titulo": "A", "modelo": "haiku"}])
        html = self.pagina_tarea(t)
        self.assertIn("PR en conflicto", html)
        self.assertNotIn('name="accion" value="r"', html)       # el motor sigue sobre la rama existente: se resuelve en GitHub
        self.assertIn("resolvelo en GitHub", html)

    def test_el_conflicto_espera_tu_decision_en_inicio_y_planta(self):
        lector = LectorFalso([tarea(7, "conflicto", pr=PR, conflicto=True)])
        self.assertEqual([i["t"].numero for i in ctx_inicio(lector, "2026-12-16")["decision"]], [7])
        self.assertIn("Rehacer sobre la rama actual", self.planta(lector))

    def test_la_tarjeta_de_revision_profunda(self):
        rev = {"sha": "abc1234", "estado": "completa", "revisores": 4, "refutados": 2,
               "hallazgos": [{"sev": "grave", "archivo": "app/auth.py", "linea": 12, "titulo": "Clave sin tiempo constante <b>",
                              "evidencia": "if a == b:", "foco": "seguridad"}]}
        html = self.pagina_tarea(tarea(7, "pr_listo", revision=rev))
        self.assertIn("Revisión profunda", html)
        self.assertIn("app/auth.py:12", html)
        self.assertIn("2 refutados", html)
        self.assertIn("Clave sin tiempo constante &lt;b&gt;", html)
        self.assertNotIn("constante <b>", html)

    def test_sin_revision_no_hay_tarjeta(self):
        self.assertNotIn("Revisión profunda", self.pagina_tarea(tarea(7, "pr_listo")))

    def test_los_pasos_de_revision_en_la_linea_de_tiempo(self):
        base = {**P, "intento": 1, "parte": 0}
        pasos = [{**base, "etapa": "aprobador", "modelo": "opus", "resultado": "ok"},
                 {**base, "etapa": "revisor", "foco": "seguridad", "modelo": "sonnet", "resultado": "ok"},
                 {**base, "etapa": "qa", "resultado": "aprobado"}]
        self.assertEqual([f["titulo"] for f in _linea(pasos)], ["QA · intento 1", "Revisor · seguridad", "Aprobador"])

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
        self.assertNotIn("Riesgo alto", html)
        self.assertNotIn("Riesgo bajo", html)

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


    def test_inicio_agrupa_lo_que_espera_lo_que_corre_y_lo_hecho(self):
        ctx = ctx_inicio(self.lector, "2026-12-16")
        self.assertEqual([i["t"].numero for i in ctx["decision"]], [1, 4])
        self.assertEqual([i["t"].numero for i in ctx["marcha"]], [2, 5])
        self.assertEqual([i["t"].numero for i in ctx["hechas"]], [3])
        self.assertEqual((ctx["corridas"], ctx["tope"], ctx["uso"]), (4, 10, 40))
        self.assertTrue(ctx["en_curso"])

    def test_inicio_consumo_de_hoy_y_del_mes(self):
        ctx = ctx_inicio(self.lector, "2026-12-17")
        self.assertAlmostEqual(ctx["consumo_hoy"], 0.95)
        self.assertAlmostEqual(ctx["consumo_mes"], 0.95)
        self.assertAlmostEqual(ctx_inicio(self.lector, "2026-12-18")["consumo_hoy"], 0)
        self.assertAlmostEqual(ctx_inicio(self.lector, "2027-01-02")["consumo_mes"], 0)

    def test_inicio_sin_tareas_muestra_los_vacios(self):
        html = entorno().get_template("inicio.html").render(csrf="tok", aviso="", aviso_github="", refrescar=False, pagina="inicio",
                                                            **ctx_inicio(LectorFalso([]), "2026-12-16"))
        self.assertIn("Nada espera tu decisión", html)
        self.assertIn("Nada en marcha", html)
        self.assertIn("Todavía no se terminó nada hoy", html)

    def test_renderizan_todas_las_paginas(self):
        pr = PR
        plan = [{"titulo": "Modelo", "modelo": "haiku"}, {"titulo": "Pantalla", "modelo": "sonnet"}]
        lector = LectorFalso([tarea(1, "pr_listo", pr=pr), tarea(2, "en_curso", plan=plan), tarea(3, "integrada", cerrada="2026-12-16T14:00:00Z"),
                              tarea(4, "bloqueada"), tarea(5, "plan_listo", plan=plan), tarea(6, "borrador", pr={**pr, "draft": True}),
                              tarea(7, "descartada"), tarea(8, "sin_ejecutar")])
        env = entorno()
        comun = dict(csrf="tok", aviso="", aviso_github="", refrescar=False)
        paginas = {"login.html": {"pagina": "login"},
                   "inicio.html": {**ctx_inicio(lector, "2026-12-16"), "pagina": "inicio"},
                   "fabrica.html": {"pagina": "fabrica"},
                   "planta.html": {**ctx_planta(lector, "", "2026-12-16"), "pagina": "planta"},
                   "tarea.html": {**ctx_tarea(lector, "o/r", 2), "pagina": "tareas"},
                   "proyectos.html": {**ctx_proyectos(lector), "pagina": "proyectos"},
                   "proyecto.html": {**ctx_proyecto(lector, "o/r", ""), "pagina": "proyectos"},
                   "consumo.html": {**ctx_consumo(lector), "pagina": "consumo"}}
        for nombre, ctx in paginas.items():
            html = env.get_template(nombre).render(**comun, **ctx)
            self.assertIn("</html>", html, nombre)
        inicio = env.get_template("inicio.html").render(**comun, **paginas["inicio.html"])
        self.assertIn('name="accion" value="m"', inicio)      # PR listo: botón Mergear
        self.assertIn('name="csrf" value="tok"', inicio)
        planta = env.get_template("planta.html").render(**comun, **paginas["planta.html"])
        self.assertIn('name="accion" value="m"', planta)      # PR listo: botón Mergear
        self.assertIn('name="accion" value="e"', planta)      # plan listo: Ejecutar
        self.assertIn('name="accion" value="r"', planta)      # bloqueada: Reintentar
        self.assertIn('name="accion" value="h"', planta)      # sin ejecutar: Ejecutar con Haiku
        self.assertIn('name="accion" value="p"', planta)      # sin ejecutar: que la planifique el arquitecto
        self.assertIn('name="csrf" value="tok"', planta)
        self.assertIn("parte 1 de 2 · Modelo", env.get_template("tarea.html").render(**comun, **paginas["tarea.html"]))

    def grupos(self, lector, repo="", hoy="2026-12-16"):
        return {clave: [i["t"].numero for i in items] for clave, _, items in ctx_planta(lector, repo, hoy)["grupos"]}

    def planta(self, lector, hoy="2026-12-16"):
        return entorno().get_template("planta.html").render(csrf="tok", aviso="", aviso_github="", refrescar=False,
                                                            pagina="planta", **ctx_planta(lector, "", hoy))

    def test_con_una_tarea_en_cola_la_planta_se_recarga(self):
        self.assertTrue(ctx_planta(LectorFalso([tarea(5, "en_cola")]), "", "2026-12-16")["en_curso"])
        self.assertFalse(ctx_planta(LectorFalso([tarea(4, "bloqueada")]), "", "2026-12-16")["en_curso"])

    def test_la_planta_agrupa(self):
        self.assertEqual(self.grupos(self.lector), {"toca": [1, 4], "marcha": [2], "cola": [5], "hechas": [3]})
        ctx = ctx_planta(self.lector, "", "2026-12-16")
        self.assertEqual((ctx["corridas"], ctx["tope"], ctx["en_curso"]), (4, 10, True))

    def test_las_terminadas_de_otro_dia_no_aparecen(self):
        self.assertEqual(self.grupos(self.lector, hoy="2026-12-17")["hechas"], [])

    def test_consumo_de_hoy(self):
        self.assertAlmostEqual(ctx_planta(self.lector, "", "2026-12-17")["consumo_hoy"], 0.95)
        self.assertEqual(ctx_planta(self.lector, "", "2026-12-16")["consumo_hoy"], 0)

    def test_te_toca_primero_la_que_mas_espera(self):
        vieja = replace(tarea(8, "bloqueada"), pasos=[dict(P, hora="2026-12-17T08:00:00+00:00")])
        nueva = tarea(9, "bloqueada")
        self.assertEqual(self.grupos(LectorFalso([nueva, vieja]))["toca"], [8, 9])

    def test_filtro_por_proyecto(self):
        self.assertEqual(ctx_planta(self.lector, "o/r", "2026-12-16")["repo"], "o/r")
        self.assertEqual(ctx_planta(self.lector, "otro/repo", "2026-12-16")["repo"], "")

    def test_la_planta_muestra_botones_solo_en_te_toca(self):
        lector = LectorFalso([tarea(1, "pr_listo"), tarea(4, "bloqueada"), tarea(5, "plan_listo", plan=[{"titulo": "a"}]),
                              tarea(8, "sin_ejecutar"), tarea(9, "ficha_lista", ficha=FICHA)])
        html = self.planta(lector)
        for accion in "merhpad":
            self.assertIn(f'name="accion" value="{accion}"', html)
        self.assertIn('name="csrf" value="tok"', html)
        self.assertIn("Ver ficha", html)
        self.assertIn("Tu sí: Planificar con el arquitecto", html)  # esta ficha es grande
        self.assertIn("Que Stork decida", html)
        self.assertNotIn('name="accion"', self.planta(LectorFalso([tarea(2, "en_curso")])))

    def test_la_planta_vacia(self):
        self.assertIn("Todavía no hay tareas.", self.planta(LectorFalso([])))

    def test_linea_de_tiempo_en_orden_con_duracion_y_detalle(self):
        pasos = [dict(P, resultado="fallo", ms=185000), dict(P, intento=3, ms=45000),
                 dict(P, etapa="supervisor", intento=0, resultado="intentar", detalle="Revisar el <b>import</b>", ms=0)]
        t = replace(tarea(7, "pr_listo"), pasos=pasos)
        linea = ctx_tarea(LectorFalso([t]), "o/r", 7)["linea"]
        self.assertEqual([f["titulo"] for f in linea], ["Dev · intento 1", "Supervisor", "Dev · intento 3", "Tests"])
        self.assertEqual([f["fallo"] for f in linea], [True, False, False, False])
        self.assertIn("3 min 05 s", linea[0]["datos"])
        self.assertIn("45 s", linea[2]["datos"])
        self.assertNotRegex(linea[1]["datos"], r"\d s$")
        html = self.pagina(t)
        self.assertIn("Revisar el &lt;b&gt;import&lt;/b&gt;", html)

    def test_un_detalle_que_no_es_texto_se_ignora(self):
        t = replace(tarea(7, "pr_listo"), pasos=[dict(P, detalle={"x": 1})])
        self.assertEqual(ctx_tarea(LectorFalso([t]), "o/r", 7)["linea"][0]["detalle"], "")

    def test_que_te_toca_solo_si_hay_algo(self):
        self.assertIn("Qué te toca", self.pagina(tarea(7, "bloqueada")))
        self.assertNotIn("Qué te toca", self.pagina(tarea(7, "en_curso")))

    def test_la_fila_del_arranque(self):
        t = replace(tarea(7, "borrador"), pasos=[dict(P, arranque="no", detalle="boom")])
        linea = ctx_tarea(LectorFalso([t]), "o/r", 7)["linea"]
        self.assertEqual([(f["titulo"], f["datos"] if f["titulo"] != "Dev · intento 1" else "", f["fallo"], f["detalle"]) for f in linea],
                         [("Dev · intento 1", "", False, ""), ("Tests", "en verde", False, ""), ("Arranque", "no levantó", True, "boom")])
        bien = replace(tarea(7, "pr_listo"), pasos=[dict(P, arranque="si")])
        self.assertEqual(ctx_tarea(LectorFalso([bien]), "o/r", 7)["linea"][-1]["datos"], "levantó")

    def test_filtros(self):
        env = entorno()
        self.assertEqual(env.filters["usd"](0.321), "US$ 0,32")
        self.assertEqual(env.filters["usd"](None), "sin dato")
        self.assertEqual(env.filters["mes"]("2026-12-16T14:00:00Z"), "2026-12")


if __name__ == "__main__":
    unittest.main()
