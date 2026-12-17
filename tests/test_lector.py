import base64
import json
import unittest
from datetime import datetime, timezone

from app.github import ErrorGitHub
from app.panel.lector import Lector, Tarea, estado_de, recorrido

BOT = {"login": "github-actions[bot]"}


def paso(etapa, intento=1, parte=0, resultado="ok", modelo="haiku", usd=0.02, hora="2026-12-17T13:10:00+00:00"):
    return {"etapa": etapa, "parte": parte, "intento": intento, "corrida": "1", "hora": hora, "modelo": modelo,
            "tokens_in": 1, "tokens_out": 1, "usd": usd, "ms": 1, "resultado": resultado}


def comentario_costos(pasos):
    cod = base64.b64encode(json.dumps({"v": 1, "pasos": pasos}, separators=(",", ":")).encode()).decode()
    return {"user": BOT, "body": f"<!-- stork-costos:{cod} -->"}


def comentario_plan(titulos):
    cod = base64.b64encode(json.dumps({"partes": [{"titulo": t, "modelo": "haiku"} for t in titulos]}).encode()).decode()
    return {"user": BOT, "body": f"<!-- stork-plan:{cod} -->"}


def tarea(estado="en_curso", pasos=(), plan=None, pr=None, etiquetas=("dev",)):
    return Tarea("o/r", 5, "Algo", estado, "2026-12-17T13:00:00Z", "yo", pr=pr, plan=plan, pasos=list(pasos), etiquetas=list(etiquetas))


class Estados(unittest.TestCase):
    def issue(self, estado="open", etiquetas=()):
        return {"state": estado, "labels": [{"name": e} for e in etiquetas]}

    def test_reglas(self):
        pr = lambda **k: {"state": "open", "draft": False, "merged_at": None, **k}  # noqa: E731
        casos = [
            (self.issue("closed"), pr(state="closed", merged_at="2026-12-17T14:00:00Z"), False, None, [], "integrada"),
            (self.issue("closed"), None, False, None, [], "descartada"),
            (self.issue(etiquetas=["bloqueada"]), None, False, None, [], "bloqueada"),
            (self.issue(), pr(), False, None, [], "pr_listo"),
            (self.issue(), pr(draft=True), False, None, [], "borrador"),
            (self.issue(etiquetas=["dev"]), None, True, None, [], "en_curso"),
            (self.issue(), None, False, [{"titulo": "a"}], [], "plan_listo"),
            (self.issue(), None, False, [{"titulo": "a"}], [paso("programar")], "en_curso"),
            (self.issue(etiquetas=["dev"]), None, False, None, [], "en_cola"),
            (self.issue(etiquetas=["espera"]), None, False, None, [], "sin_ejecutar"),
        ]
        for issue, pr_, corre, plan, pasos, esperado in casos:
            self.assertEqual(estado_de(issue, pr_, corre, plan, pasos), esperado)


class Recorrido(unittest.TestCase):
    def estados(self, filas):
        return [(e.clave, e.estado) for e in filas]

    def test_tarea_con_reintento_y_te_toca_el_merge(self):
        t = tarea("pr_listo", [paso("programar", 1, resultado="fallo"), paso("programar", 2, modelo="sonnet", usd=0.19),
                               paso("qa", 2, resultado="aprobado", modelo="sonnet")], pr={"number": 7, "draft": False, "merged_at": None})
        filas = recorrido(t)["cabeza"]
        self.assertEqual(self.estados(filas), [("vos", "hecha"), ("dev", "fallo"), ("dev", "hecha"), ("tests", "hecha"),
                                               ("qa", "hecha"), ("sup", "omitida"), ("pr", "hecha"), ("vos", "activa")])
        self.assertEqual((filas[1].titulo, filas[2].titulo, filas[2].quien), ("Dev, intento 1", "Dev, intento 2", "Sonnet"))
        self.assertEqual(filas[-1].nota, "te toca")

    def test_en_curso_marca_la_primera_pendiente(self):
        filas = recorrido(tarea("en_curso", []))["cabeza"]
        self.assertEqual(self.estados(filas), [("vos", "hecha"), ("dev", "activa"), ("tests", "pendiente"), ("qa", "pendiente"),
                                               ("pr", "pendiente"), ("vos", "pendiente")])
        self.assertEqual(filas[1].quien, "Haiku")  # por la etiqueta dev

    def test_plan_con_carriles(self):
        pasos = [paso("arquitecto", 1, usd=0.48, modelo="opus"), paso("programar", 1, 1), paso("qa", 1, 1, "aprobado", "sonnet"),
                 paso("programar", 1, 2, modelo="sonnet")]
        t = tarea("en_curso", pasos, plan=[{"titulo": "Modelo", "modelo": "haiku"}, {"titulo": "Pantalla", "modelo": "sonnet"}])
        r = recorrido(t)
        self.assertEqual([e.clave for e in r["cabeza"]], ["vos", "arq", "vos"])
        self.assertEqual([e.estado for e in r["cabeza"]], ["hecha", "hecha", "hecha"])
        self.assertEqual([x[0] for x in r["partes"]], ["Modelo", "Pantalla"])
        self.assertEqual([e.estado for e in r["partes"][1][1]], ["hecha", "hecha", "activa"])
        self.assertEqual([e.clave for e in r["cierre"]], ["pr", "vos"])

    def test_plan_para_revisar_te_toca_aprobar(self):
        r = recorrido(tarea("plan_listo", [paso("arquitecto", 1, modelo="opus")], plan=[{"titulo": "A", "modelo": "haiku"}] * 2))
        self.assertEqual((r["cabeza"][2].estado, r["cabeza"][2].nota), ("activa", "te toca"))


class GitHubFalso:
    def __init__(self):
        self.pedidos, self.fallar = [], False
        self.lista = [{"number": 5, "title": "Algo", "state": "open", "created_at": "2026-12-17T13:00:00Z", "updated_at": "u1",
                       "user": {"login": "yo"}, "labels": [{"name": "dev"}], "html_url": "u"},
                      {"number": 6, "title": "Ajeno", "state": "open", "created_at": "2026-12-17T13:00:00Z", "updated_at": "u1",
                       "user": {"login": "yo"}, "labels": [], "html_url": "u"}]

    def issues(self, repo):
        self.pedidos.append("issues")
        if self.fallar:
            raise ErrorGitHub("500 caído")
        return self.lista

    def prs(self, repo):
        return []

    def comentarios(self, repo, n):
        self.pedidos.append(f"c{n}")
        return [comentario_costos([paso("programar")])]

    def corridas(self, repo, **filtros):
        if filtros.get("status") == "in_progress":
            return [{"display_title": "#5 Algo", "conclusion": None}]
        return [{"conclusion": "success"}, {"conclusion": "skipped"}, {"conclusion": "failure"}]


class LectorTest(unittest.TestCase):
    def setUp(self):
        self.t = [0.0]
        self.gh = GitHubFalso()
        self.lector = Lector(self.gh, {"o/r"}, lambda: self.t[0], ttl=60)

    def test_solo_son_tareas_las_que_tienen_etiquetas_o_pr(self):
        ts = self.lector.tareas("o/r")
        self.assertEqual([t.numero for t in ts], [5])
        self.assertEqual(ts[0].estado, "en_curso")
        self.assertEqual(len(ts[0].pasos), 1)

    def test_cache(self):
        self.lector.tareas("o/r")
        self.lector.tareas("o/r")
        self.assertEqual(self.gh.pedidos.count("issues"), 1)
        self.t[0] += 61
        self.lector.tareas("o/r")
        self.assertEqual(self.gh.pedidos.count("issues"), 2)
        self.assertEqual(self.gh.pedidos.count("c5"), 1)  # mismo updated_at: no vuelve a pedir comentarios

    def test_github_caido_sirve_lo_ultimo_con_aviso(self):
        self.lector.tareas("o/r")
        self.t[0] += 61
        self.gh.fallar = True
        self.assertEqual(len(self.lector.tareas("o/r")), 1)
        self.assertIn("GitHub", self.lector.aviso)

    def test_github_caido_sin_datos(self):
        self.gh.fallar = True
        with self.assertRaises(ErrorGitHub):
            self.lector.tareas("o/r")

    def test_corridas_hoy_no_cuenta_las_salteadas(self):
        self.assertEqual(self.lector.corridas_hoy("o/r"), 2)

    def test_invalidar_vuelve_a_leer(self):
        self.lector.tareas("o/r")
        self.lector.invalidar()
        self.lector.tareas("o/r")
        self.assertEqual(self.gh.pedidos.count("issues"), 2)

    def test_una_tarea_sin_ejecutar_es_tarea(self):
        self.gh.lista.append({"number": 7, "title": "Esperando", "state": "open", "created_at": "2026-12-17T13:00:00Z",
                              "updated_at": "u1", "user": {"login": "yo"}, "labels": [{"name": "espera"}], "html_url": "u"})
        estados = {t.numero: t.estado for t in self.lector.tareas("o/r")}
        self.assertEqual(estados[7], "sin_ejecutar")


if __name__ == "__main__":
    unittest.main()
