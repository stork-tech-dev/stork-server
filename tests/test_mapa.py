import unittest

from app.panel.mapa import ctx_mapa
from ayudas import P, PR, tarea

BAJO = {"nivel": "bajo", "motivos": [], "sha": "8e609bf", "modo": "codigo"}
ALTO = {"nivel": "alto", "motivos": ["toca login"], "sha": "8e609bf", "modo": "codigo"}
FICHA = {"que": "x", "prueba": [], "dudas": [], "alcance": [], "complejidad": "baja", "sugerido": "haiku", "grande": False,
         "modelo": "haiku", "pedido": "0" * 16, "actual": True}


def p(etapa, intento=1, parte=0, resultado="ok"):
    return {**P, "etapa": etapa, "intento": intento, "parte": parte, "resultado": resultado}


def trabajo(nombre, estado="in_progress", conclusion=None):
    return {"name": nombre, "status": estado, "conclusion": conclusion, "started_at": "2026-12-17T13:10:00Z"}


def estaciones(m, estado):
    return {k for k, v in m["est"].items() if v == estado}


class Mapa(unittest.TestCase):
    def test_tarea_simple_de_riesgo_bajo_ya_fusionada(self):
        t = tarea(1, "integrada", cerrada="2026-12-17T14:00:00Z", pr={**PR, "merged_at": "2026-12-17T14:00:00Z", "state": "closed"},
                  riesgo=BAJO)
        t.pasos = [p("programar"), p("qa")]
        m = ctx_mapa(t)
        self.assertEqual(estaciones(m, "vis") - {"falla2", "int3"},
                         {"entrada", "developer", "verificar", "qa", "riesgo", "fusion", "hecha"})
        self.assertEqual(estaciones(m, "act"), set())
        self.assertEqual(m["actual"], "hecha")
        for tramo in ("s1", "s2", "s3", "s4", "s5", "s6a", "s6b", "b1", "b2"):
            self.assertIn(tramo, m["orden"], tramo)
        for tramo in ("a1", "p1", "falla2", "borr"):
            self.assertNotIn(tramo, m["orden"], tramo)

    def test_el_orden_sigue_el_recorrido(self):
        t = tarea(1, "pr_listo", riesgo=BAJO)
        t.pasos = [p("programar"), p("qa")]
        o = ctx_mapa(t)["orden"]
        self.assertEqual(o["entrada"], 0)
        self.assertLess(o["s3"], o["s4"])
        self.assertLess(o["s4"], o["s5"])
        self.assertLess(o["s5"], o["s6b"])

    def test_con_la_ficha_aprobada_pasa_por_ficha_y_puerta(self):
        t = tarea(1, "en_curso", ficha=FICHA)
        t.pasos = [p("ficha"), p("programar")]
        m = ctx_mapa(t)
        self.assertTrue({"ficha", "puerta", "developer"} <= estaciones(m, "vis") | estaciones(m, "act"))
        self.assertIn("s2", m["orden"])
        self.assertNotIn("p1", m["orden"])

    def test_esperando_el_ok_de_la_ficha(self):
        t = tarea(1, "ficha_lista", ficha=FICHA)
        t.pasos = [p("ficha")]
        m = ctx_mapa(t)
        self.assertEqual((m["actual"], estaciones(m, "act")), ("puerta", {"puerta"}))
        self.assertIn("ficha", estaciones(m, "vis"))
        self.assertNotIn("developer", m["est"])
        self.assertIn("Esperando tu OK", m["texto"])

    def test_riesgo_alto_esperando_tu_merge(self):
        t = tarea(1, "pr_listo", riesgo=ALTO, revision={"sha": "8e609bf", "estado": "completa", "revisores": 4, "refutados": 0, "hallazgos": []})
        t.pasos = [p("programar"), p("qa"), p("revisor"), p("aprobador")]
        m = ctx_mapa(t)
        self.assertEqual(m["actual"], "mergear")
        self.assertEqual(estaciones(m, "act"), {"mergear"})
        self.assertTrue({"riesgo", "revisores", "aprobador"} <= estaciones(m, "vis"))
        for tramo in ("a1", "a2", "a3"):
            self.assertIn(tramo, m["orden"])
        self.assertNotIn("b1", m["orden"])
        self.assertNotIn("hecha", m["est"])

    def test_riesgo_alto_sin_revision_igual_llega_al_merge(self):
        t = tarea(1, "pr_listo", riesgo=ALTO)
        t.pasos = [p("programar"), p("qa")]
        m = ctx_mapa(t)
        self.assertEqual(m["actual"], "mergear")
        self.assertNotIn("revisores", m["est"])  # no hubo revisión: la estación no se ilumina
        self.assertIn("a2", m["orden"])           # el tramo sí: el camino pasa por ahí

    def test_riesgo_bajo_esperando_la_fusion(self):
        t = tarea(1, "pr_listo", riesgo=BAJO)
        t.pasos = [p("programar"), p("qa")]
        self.assertEqual(ctx_mapa(t)["actual"], "fusion")

    def test_tres_intentos_y_bloqueada(self):
        t = tarea(1, "bloqueada")
        t.pasos = [p("programar", 1, resultado="fallo"), p("programar", 2, resultado="fallo"), p("qa", 2), p("supervisor"),
                   p("programar", 3, resultado="fallo")]
        m = ctx_mapa(t)
        self.assertEqual(m["actual"], "bloqueada")
        self.assertEqual(estaciones(m, "act"), {"bloqueada"})
        for clave in ("falla2", "supin", "int3", "supbloq"):
            self.assertIn(clave, m["orden"], clave)
        self.assertTrue({"falla2", "int3", "supervisor"} <= estaciones(m, "vis"))  # los carteles de los reintentos se iluminan
        self.assertNotIn("riesgo", m["est"])

    def test_un_intento_fallido_igual_paso_por_los_tests(self):
        t = tarea(1, "bloqueada")
        t.pasos = [p("programar", 1, resultado="fallo")]
        m = ctx_mapa(t)
        self.assertIn("verificar", estaciones(m, "vis"))
        self.assertNotIn("qa", m["est"])

    def test_pr_en_borrador(self):
        t = tarea(1, "borrador")
        t.pasos = [p("programar"), p("qa", resultado="no aprobado")]
        m = ctx_mapa(t)
        self.assertEqual((m["actual"], estaciones(m, "act")), ("borrador", {"borrador"}))
        self.assertIn("borr", m["orden"])
        self.assertNotIn("s6b", m["orden"])

    def test_plan_esperando_tu_aprobacion(self):
        t = tarea(1, "plan_listo", plan=[{"titulo": "A", "modelo": "haiku"}])
        t.pasos = [p("arquitecto")]
        m = ctx_mapa(t)
        self.assertEqual(m["actual"], "aprobplan")
        self.assertTrue({"arq"} <= estaciones(m, "vis"))
        self.assertIn("p1", m["orden"])
        self.assertIn("p2", m["orden"])
        self.assertNotIn("p3", m["orden"])

    def test_plan_construyendo_una_parte(self):
        t = tarea(1, "en_curso", plan=[{"titulo": "A", "modelo": "haiku"}])
        t.pasos = [p("arquitecto"), p("programar", parte=1)]
        m = ctx_mapa(t)
        for tramo in ("p1", "p2", "p3", "p4"):
            self.assertIn(tramo, m["orden"])
        self.assertTrue({"arq", "aprobplan", "partes"} <= estaciones(m, "vis"))
        self.assertNotIn("s3", m["orden"])

    def test_en_vivo_manda_el_trabajo_que_corre(self):
        t = tarea(1, "en_curso")
        t.trabajos = [trabajo("motor / primero / programar", "completed", "success"), trabajo("motor / primero / verificar")]
        m = ctx_mapa(t)
        self.assertEqual((m["actual"], estaciones(m, "act")), ("verificar", {"verificar"}))
        self.assertIn("developer", estaciones(m, "vis"))
        self.assertIn("Tests", m["texto"])

    def test_en_vivo_el_developer_construye(self):
        t = tarea(1, "en_curso")
        t.trabajos = [trabajo("motor / primero / programar")]
        self.assertEqual(ctx_mapa(t)["actual"], "developer")

    def test_en_vivo_la_ficha(self):
        t = tarea(1, "en_curso")
        t.trabajos = [trabajo("motor / ficha")]
        m = ctx_mapa(t)
        self.assertEqual((m["actual"], "puerta" in m["est"]), ("ficha", False))

    def test_en_cola_o_sin_ejecutar_es_la_entrada(self):
        for estado in ("en_cola", "sin_ejecutar"):
            m = ctx_mapa(tarea(1, estado))
            self.assertEqual((m["actual"], estaciones(m, "act")), ("entrada", {"entrada"}))
        self.assertEqual(ctx_mapa(tarea(1, "en_cola"))["orden"], {"entrada": 0})

    def test_en_curso_sin_datos_todavia_arranca_en_el_developer(self):
        t = tarea(1, "en_curso")
        t.pasos = []
        self.assertEqual(ctx_mapa(t)["actual"], "developer")

    def test_pr_en_conflicto_espera_en_el_merge(self):
        t = tarea(1, "conflicto", riesgo=ALTO, conflicto=True)
        t.pasos = [p("programar"), p("qa")]
        self.assertEqual(ctx_mapa(t)["actual"], "mergear")


if __name__ == "__main__":
    unittest.main()
