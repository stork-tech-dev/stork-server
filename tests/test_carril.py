import unittest
from dataclasses import replace

from ayudas import P, PR, tarea
from app.panel.carril import carril, decision

FICHA = {"dudas": ["¿Cuál?"], "modelo": "sonnet", "actual": True}
RIESGO = {"nivel": "alto", "motivos": ["Cambia dependencias", "Borra tests"]}


def estados(t):
    return [(p.titulo, p.estado) for p in carril(t)["puntos"]]


class Carril(unittest.TestCase):
    def test_pr_listo(self):
        t = tarea(1, "pr_listo")
        self.assertEqual(estados(t), [("Ficha", "omitida"), ("Tu OK", "omitida"), ("Dev", "hecha"), ("Tests", "hecha"),
                                      ("QA", "pendiente"), ("Riesgo", "omitida"), ("Merge", "toca")])
        self.assertEqual(carril(t)["actual"], "Merge")

    def test_en_curso_dice_la_estacion_y_el_modelo(self):
        self.assertEqual(carril(tarea(2, "en_curso"))["actual"], "QA · Sonnet")

    def test_con_dos_intentos_vale_el_ultimo(self):
        t = replace(tarea(3, "pr_listo"), pasos=[dict(P, resultado="fallo"), dict(P, intento=2)])
        self.assertIn(("Dev", "hecha"), estados(t))

    def test_la_revision_aparece_debajo_del_motivo(self):
        rev = {"sha": "8e609bf", "estado": "completa", "revisores": 4, "refutados": 0,
               "hallazgos": [{"sev": "grave", "archivo": "a.py", "linea": 1, "titulo": "t", "evidencia": "e", "foco": "logica"}]}
        d = decision(tarea(1, "pr_listo", riesgo=RIESGO, revision=rev))
        self.assertEqual(d["revision"], "Revisión: 1 grave, 0 medias, 0 bajas")

    def test_sin_revision_la_linea_esta_vacia(self):
        self.assertEqual(decision(tarea(1, "pr_listo", riesgo=RIESGO))["revision"], "")

    def test_riesgo(self):
        self.assertIn(("Riesgo", "fallo"), estados(tarea(1, "pr_listo", riesgo=RIESGO)))
        self.assertIn(("Riesgo", "hecha"), estados(tarea(1, "pr_listo", riesgo={"nivel": "bajo", "motivos": []})))
        self.assertIn(("Riesgo", "pendiente"), estados(tarea(2, "en_curso")))

    def test_ficha_lista(self):
        t = replace(tarea(4, "ficha_lista", ficha=FICHA), pasos=[])
        self.assertEqual(estados(t)[:2], [("Ficha", "hecha"), ("Tu OK", "toca")])

    def test_plan_muestra_la_parte_en_curso_y_el_arquitecto(self):
        plan = [{"titulo": "Modelo", "modelo": "haiku"}, {"titulo": "Pantalla", "modelo": "sonnet"}]
        pasos = [dict(P, parte=1), dict(P, etapa="qa", parte=1, resultado="aprobado")]
        c = carril(replace(tarea(5, "en_curso", plan=plan), pasos=pasos))
        self.assertEqual(c["parte"], "parte 2 de 2 · Pantalla")
        self.assertEqual([p.titulo for p in c["puntos"]][:3], ["Ficha", "Plan", "Tu OK"])

    def test_el_supervisor_solo_si_participo(self):
        t = replace(tarea(6, "pr_listo"), pasos=[P, dict(P, etapa="supervisor", intento=0, resultado="intentar")])
        self.assertIn(("Sup.", "hecha"), estados(t))
        self.assertNotIn("Sup.", [p for p, _ in estados(tarea(1, "pr_listo"))])

    def test_estados_con_texto_fijo(self):
        for estado, texto in (("integrada", "Fusionada"), ("descartada", "Descartada"), ("en_cola", "En cola"),
                              ("bloqueada", "Bloqueada"), ("sin_ejecutar", "Sin ejecutar"), ("borrador", "PR en borrador")):
            self.assertEqual(carril(tarea(7, estado))["actual"], texto, estado)
        self.assertIn(("Merge", "omitida"), estados(tarea(7, "descartada")))


class Decision(unittest.TestCase):
    def test_por_estado(self):
        plan = [{"titulo": "a"}, {"titulo": "b"}]
        casos = [
            (tarea(1, "ficha_lista", ficha=FICHA), ("Ficha para revisar · 1 duda", "Construir con Sonnet")),
            (tarea(1, "ficha_lista", ficha={**FICHA, "grande": True}),
             ("Ficha para revisar · 1 duda", "Planificar con el arquitecto (la ficha recomienda partirlo); también podés construirlo así")),
            (tarea(1, "ficha_lista", ficha={**FICHA, "actual": False}), ("El pedido cambió después de la ficha", "")),
            (tarea(1, "ficha_lista"), ("Ficha para revisar", "")),
            (tarea(1, "plan_listo", plan=plan), ("Plan para revisar · 2 partes", "Ejecutar el plan")),
            (tarea(1, "pr_listo", pr={**PR, "base": {"ref": "dev"}}, riesgo=RIESGO),
             ("Cambia dependencias; Borra tests", "Fusionar el PR #9 en dev")),
            (tarea(1, "pr_listo"), ("PR listo", "Fusionar el PR #9 en la rama principal")),
            (tarea(1, "borrador"), ("PR en borrador", "")),
            (tarea(1, "borrador", riesgo={"nivel": "alto", "motivos": ["La app no levanta"]}), ("La app no levanta", "")),
            (tarea(1, "bloqueada"), ("Bloqueada", "Reintentar")),
            (tarea(1, "sin_ejecutar"), ("Sin ejecutar", "Construir")),
        ]
        for t, (motivo, si) in casos:
            self.assertEqual(decision(t), {"motivo": motivo, "si": si, "revision": ""}, t.estado)


if __name__ == "__main__":
    unittest.main()
