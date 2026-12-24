import base64
import json
import threading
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


class ConConflicto(unittest.TestCase):
    def test_estado_de_un_pr_en_conflicto(self):
        pr = {"state": "open", "draft": False, "merged_at": None}
        issue = {"state": "open", "labels": []}
        self.assertEqual(estado_de(issue, pr, False, None, [], conflicto=True), "conflicto")
        self.assertEqual(estado_de(issue, {**pr, "draft": True}, False, None, [], conflicto=True), "conflicto")
        self.assertEqual(estado_de(issue, pr, False, None, []), "pr_listo")
        # un PR cerrado o integrado no está en conflicto
        self.assertEqual(estado_de({"state": "closed", "labels": []}, {**pr, "state": "closed", "merged_at": "x"}, False, None, [],
                                   conflicto=True), "integrada")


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


def trabajo(nombre, estado, conclusion=None, inicio="2026-12-17T13:10:00Z"):
    return {"name": f"motor / {nombre}", "status": estado, "conclusion": conclusion, "started_at": inicio}


def en_vivo(trabajos, plan=None, pasos=()):
    t = tarea("en_curso", pasos, plan=plan)
    t.trabajos = trabajos
    return t


PREVIOS = [trabajo("cupo", "completed", "success"), trabajo("inicio", "completed", "success")]


class ConFicha(unittest.TestCase):
    FICHA = {"que": "Algo", "prueba": ["Se ve"], "dudas": [], "alcance": [], "complejidad": "baja", "sugerido": "haiku",
             "grande": False, "modelo": "haiku", "pedido": "0123456789abcdef", "actual": True}

    def claves(self, t):
        return [(e.clave, e.estado) for e in recorrido(t)["cabeza"]]

    def test_esperando_tu_ok(self):
        t = tarea("ficha_lista")
        t.ficha = self.FICHA
        self.assertEqual([c for c, _ in self.claves(t)], ["vos", "ficha", "puerta", "dev", "tests", "qa", "pr", "vos"])
        self.assertEqual(self.claves(t)[1:3], [("ficha", "hecha"), ("puerta", "activa")])

    def test_con_el_costo_de_la_ficha_y_ya_aprobada(self):
        t = tarea("en_curso", [paso("ficha", modelo="sonnet", usd=0.05)])
        t.ficha = self.FICHA
        filas = recorrido(t)["cabeza"]
        self.assertEqual((filas[1].clave, filas[1].estado, filas[1].usd, filas[1].quien), ("ficha", "hecha", 0.05, "Sonnet"))
        self.assertEqual((filas[2].clave, filas[2].estado), ("puerta", "hecha"))

    def test_descartada_antes_de_aprobar(self):
        t = tarea("descartada")
        t.ficha = self.FICHA
        self.assertEqual(self.claves(t)[2], ("puerta", "omitida"))

    def test_sin_ficha_no_hay_estaciones_nuevas(self):
        self.assertEqual([c for c, _ in self.claves(tarea("en_curso"))], ["vos", "dev", "tests", "qa", "pr", "vos"])


class FichaEnVivo(unittest.TestCase):
    def estados(self, trabajos):
        return {e.clave: e.estado for e in recorrido(en_vivo(trabajos))["cabeza"]}

    def test_escribiendo_la_ficha(self):
        e = self.estados([trabajo("cupo", "completed", "success"), trabajo("ficha", "in_progress")])
        self.assertEqual((e["ficha"], e["puerta"], e["dev"]), ("activa", "pendiente", "pendiente"))

    def test_publicando_la_ficha_sigue_en_ficha(self):
        e = self.estados([trabajo("ficha", "completed", "success"), trabajo("publicar_ficha", "in_progress")])
        self.assertEqual((e["ficha"], e["puerta"], e["dev"]), ("activa", "pendiente", "pendiente"))

    def test_la_ficha_fallada(self):
        self.assertEqual(self.estados([trabajo("ficha", "completed", "failure")])["ficha"], "fallo")

    def test_al_construir_el_trabajo_de_ficha_salteado_no_cuenta(self):
        e = self.estados([trabajo("ficha", "completed", "skipped"), trabajo("primero / programar", "in_progress")])
        self.assertNotIn("ficha", e)
        self.assertEqual(e["dev"], "activa")


class EnVivo(unittest.TestCase):
    def pares(self, t):
        return [(e.clave, e.estado) for e in recorrido(t)["cabeza"]]

    def test_el_dev_trabajando(self):
        t = en_vivo(PREVIOS + [trabajo("primero / programar", "in_progress"), trabajo("primero / verificar", "queued"),
                               trabajo("primero / revisar", "queued"), trabajo("segundo", "completed", "skipped")])
        self.assertEqual(self.pares(t), [("vos", "hecha"), ("dev", "activa"), ("tests", "pendiente"), ("qa", "pendiente"),
                                         ("pr", "pendiente"), ("vos", "pendiente")])

    def test_los_tests_corriendo(self):
        t = en_vivo(PREVIOS + [trabajo("primero / programar", "completed", "success"), trabajo("primero / verificar", "in_progress"),
                               trabajo("primero / revisar", "queued")])
        self.assertEqual(self.pares(t)[1:4], [("dev", "hecha"), ("tests", "activa"), ("qa", "pendiente")])

    def test_la_revision_corriendo(self):
        t = en_vivo(PREVIOS + [trabajo("primero / programar", "completed", "success"), trabajo("primero / verificar", "completed", "success"),
                               trabajo("primero / revisar", "in_progress")])
        self.assertEqual(self.pares(t)[1:4], [("dev", "hecha"), ("tests", "hecha"), ("qa", "activa")])
        self.assertEqual(recorrido(t)["cabeza"][3].quien, "Sonnet")

    def test_publicando_el_pr(self):
        t = en_vivo(PREVIOS + [trabajo("primero / programar", "completed", "success"), trabajo("primero / verificar", "completed", "success"),
                               trabajo("primero / revisar", "completed", "success"), trabajo("publicar", "in_progress")])
        self.assertEqual(self.pares(t)[1:], [("dev", "hecha"), ("tests", "hecha"), ("qa", "hecha"), ("pr", "activa"), ("vos", "pendiente")])

    def test_reintento_dentro_de_la_misma_corrida(self):
        t = en_vivo(PREVIOS + [trabajo("primero / programar", "completed", "failure"), trabajo("primero / verificar", "completed", "skipped"),
                               trabajo("primero / revisar", "completed", "skipped"), trabajo("segundo / programar", "in_progress"),
                               trabajo("segundo / verificar", "queued"), trabajo("segundo / revisar", "queued")])
        filas = recorrido(t)["cabeza"]
        self.assertEqual([(e.clave, e.estado) for e in filas][1:5], [("dev", "fallo"), ("dev", "activa"), ("tests", "pendiente"), ("qa", "pendiente")])
        self.assertEqual((filas[1].titulo, filas[2].titulo, filas[2].quien), ("Dev, intento 1", "Dev, intento 2", "Sonnet"))

    def test_el_supervisor_aparece_si_intervino(self):
        t = en_vivo(PREVIOS + [trabajo("primero / programar", "completed", "failure"), trabajo("segundo / programar", "completed", "failure"),
                               trabajo("supervisor", "in_progress")])
        self.assertIn(("sup", "activa"), self.pares(t))

    def test_sin_trabajos_de_dev_todavia_marca_el_primero_pendiente(self):
        t = en_vivo(PREVIOS)
        self.assertEqual(self.pares(t)[1:3], [("dev", "activa"), ("tests", "pendiente")])

    def test_en_un_plan_la_parte_en_vivo_es_la_primera_sin_dev_terminado(self):
        plan = [{"titulo": "Modelo", "modelo": "haiku"}, {"titulo": "Pantalla", "modelo": "sonnet"}]
        pasos = [paso("arquitecto", 1, modelo="opus"), paso("programar", 1, 1), paso("qa", 1, 1, "aprobado", "sonnet")]
        t = en_vivo(PREVIOS + [trabajo("primero / programar", "in_progress")], plan=plan, pasos=pasos)
        partes = recorrido(t)["partes"]
        self.assertEqual([e.estado for e in partes[0][1]], ["hecha", "hecha", "hecha"])
        self.assertEqual([e.estado for e in partes[1][1]], ["activa", "pendiente", "pendiente"])


class GitHubFalso:
    def __init__(self):
        self.pedidos, self.fallar, self.comentarios_de = [], False, {}
        self.lista_prs, self.mergeable, self.fallar_pr = [], True, False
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
        return self.lista_prs

    def pr(self, repo, n):
        self.pedidos.append(f"pr{n}")
        if self.fallar_pr:
            raise ErrorGitHub("502 mal")
        return {"number": n, "mergeable": self.mergeable, "mergeable_state": "dirty" if self.mergeable is False else "clean"}

    def comentarios(self, repo, n):
        self.pedidos.append(f"c{n}")
        return self.comentarios_de.get(n, [comentario_costos([paso("programar")])])

    def corridas(self, repo, **filtros):
        if filtros.get("status") == "in_progress":
            return [{"id": 900, "display_title": "#5 Algo", "conclusion": None}]
        return [{"conclusion": "success"}, {"conclusion": "skipped"}, {"conclusion": "failure"}]

    def trabajos(self, repo, corrida):
        self.pedidos.append(f"trabajos{corrida}")
        return [trabajo("primero / programar", "in_progress")]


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

    def test_un_plan_para_revisar_se_ve_aunque_no_tenga_etiqueta_pr_ni_corrida(self):
        # El motor saca la etiqueta `plan` al publicar el plan: lo único que queda es su comentario.
        self.gh.lista.append({"number": 7, "title": "Grande", "state": "open", "created_at": "2026-12-17T13:00:00Z", "updated_at": "u1",
                              "user": {"login": "yo"}, "labels": [], "html_url": "u"})
        self.gh.comentarios_de[7] = [comentario_plan(["API", "Pantalla"])]
        ts = {t.numero: t for t in self.lector.tareas("o/r")}
        self.assertEqual(sorted(ts), [5, 7])  # el #6, un issue común sin plan, sigue sin ser una tarea
        self.assertEqual(ts[7].estado, "plan_listo")
        self.assertEqual(len(ts[7].plan), 2)

    def test_un_issue_cerrado_o_un_pr_con_plan_no_se_cuela(self):
        for n, extra in ((8, {"state": "closed"}), (9, {"pull_request": {}})):
            self.gh.lista.append({"number": n, "title": "x", "state": "open", "created_at": "2026-12-17T13:00:00Z", "updated_at": "u1",
                                  "user": {"login": "yo"}, "labels": [], "html_url": "u", **extra})
            self.gh.comentarios_de[n] = [comentario_plan(["A", "B"])]
        self.assertEqual([t.numero for t in self.lector.tareas("o/r")], [5])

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

    def test_lee_los_trabajos_de_la_corrida_en_curso(self):
        t = self.lector.tareas("o/r")[0]
        self.assertEqual([x["name"] for x in t.trabajos], ["motor / primero / programar"])
        self.assertIn("trabajos900", self.gh.pedidos)

    def test_en_cola_tambien_se_relee_seguido(self):
        self.assertEqual(self.lector._vigencia([tarea("en_cola")]), 10)
        self.assertEqual(self.lector._vigencia([tarea("pr_listo")]), 60)

    def test_con_una_corrida_en_curso_se_relee_cada_10_segundos(self):
        self.lector.tareas("o/r")
        self.t[0] += 11
        self.lector.tareas("o/r")
        self.assertEqual(self.gh.pedidos.count("issues"), 2)

    def test_el_riesgo_se_lee_del_comentario_del_bot(self):
        cuerpo = base64.b64encode(json.dumps({"v": 1, "nivel": "bajo", "motivos": [], "sha": "abc1234", "modo": "sombra", "fusion": False}).encode()).decode()
        self.gh.comentarios = lambda repo, n: [comentario_costos([paso("programar")]), {"user": BOT, "body": f"<!-- stork-riesgo:{cuerpo} -->"}]
        self.assertEqual(self.lector.tareas("o/r")[0].riesgo["nivel"], "bajo")

    def test_sin_comentario_de_riesgo_no_hay_riesgo(self):
        self.assertIsNone(self.lector.tareas("o/r")[0].riesgo)

    def test_el_riesgo_de_otro_commit_se_descarta(self):
        cuerpo = base64.b64encode(json.dumps({"v": 1, "nivel": "bajo", "motivos": [], "sha": "abc1234", "modo": "sombra", "fusion": False}).encode()).decode()
        self.gh.comentarios = lambda repo, n: [{"user": BOT, "body": f"<!-- stork-riesgo:{cuerpo} -->"}]
        self.gh.prs = lambda repo: [{"number": 9, "state": "open", "draft": False, "merged_at": None, "head": {"ref": "agent/5", "sha": "fff9999" + "0" * 33}}]
        self.assertIsNone(self.lector.tareas("o/r")[0].riesgo)
        self.gh.prs = lambda repo: [{"number": 9, "state": "open", "draft": False, "merged_at": None, "head": {"ref": "agent/5", "sha": "abc1234" + "0" * 33}}]
        self.lector.invalidar()
        self.assertEqual(self.lector.tareas("o/r")[0].riesgo["nivel"], "bajo")

    def revision_comentario(self, sha="abc1234"):
        datos = {"v": 1, "sha": sha, "estado": "completa", "revisores": 4, "refutados": 0, "hallazgos": []}
        cuerpo = base64.b64encode(json.dumps(datos).encode()).decode()
        return {"user": BOT, "body": f"<!-- stork-revision:{cuerpo} -->"}

    def test_la_revision_se_lee_del_comentario_del_bot(self):
        self.gh.comentarios = lambda repo, n: [self.revision_comentario()]
        self.assertEqual(self.lector.tareas("o/r")[0].revision["estado"], "completa")

    def test_sin_comentario_de_revision_no_hay_revision(self):
        self.assertIsNone(self.lector.tareas("o/r")[0].revision)

    def test_la_revision_de_otro_commit_se_descarta(self):
        self.gh.comentarios = lambda repo, n: [self.revision_comentario()]
        self.gh.prs = lambda repo: [{"number": 9, "state": "open", "draft": False, "merged_at": None, "head": {"ref": "agent/5", "sha": "fff9999" + "0" * 33}}]
        self.assertIsNone(self.lector.tareas("o/r")[0].revision)
        self.gh.prs = lambda repo: [{"number": 9, "state": "open", "draft": False, "merged_at": None, "head": {"ref": "agent/5", "sha": "abc1234" + "0" * 33}}]
        self.lector.invalidar()
        self.assertEqual(self.lector.tareas("o/r")[0].revision["estado"], "completa")

    def ficha_comentario(self, titulo="Algo", cuerpo="cuerpo"):
        from app.panel import ficha as ficha_mod
        datos = {"v": 1, "que": "Algo", "prueba": ["Se ve"], "dudas": [], "alcance": [], "complejidad": "baja", "sugerido": "haiku",
                 "grande": False, "modelo": "haiku", "pedido": ficha_mod.huella(titulo, cuerpo)}
        return {"user": BOT, "body": "<!-- stork-ficha:" + base64.b64encode(json.dumps(datos).encode()).decode() + " -->"}

    def test_una_tarea_con_ficha_lista_espera_tu_decision(self):
        self.gh.lista[0]["labels"] = [{"name": "ficha-lista"}]
        self.gh.lista[0]["body"] = "cuerpo"
        self.gh.comentarios = lambda repo, n: [self.ficha_comentario()]
        self.gh.corridas = lambda repo, **f: []
        t = self.lector.tareas("o/r")[0]
        self.assertEqual(t.estado, "ficha_lista")
        self.assertTrue(t.ficha["actual"])

    def test_la_ficha_queda_desactualizada_si_el_issue_cambio(self):
        self.gh.lista[0]["labels"] = [{"name": "ficha-lista"}]
        self.gh.lista[0]["body"] = "cuerpo editado"
        self.gh.comentarios = lambda repo, n: [self.ficha_comentario()]
        self.gh.corridas = lambda repo, **f: []
        self.assertFalse(self.lector.tareas("o/r")[0].ficha["actual"])

    def test_sin_ficha_no_hay_ficha(self):
        self.assertIsNone(self.lector.tareas("o/r")[0].ficha)

    def test_ficha_lista_no_pisa_a_bloqueada(self):
        self.assertEqual(estado_de({"state": "open", "labels": [{"name": "bloqueada"}, {"name": "ficha-lista"}]}, None, False, None, []), "bloqueada")

    def test_invalidar_vuelve_a_leer(self):
        self.lector.tareas("o/r")
        self.lector.invalidar()
        self.lector.tareas("o/r")
        self.assertEqual(self.gh.pedidos.count("issues"), 2)

    def segundo_plano(self):
        self.lector._fondo.submit(lambda: None).result()  # el ejecutor de fondo es de un solo hilo: espera lo anterior

    def test_vencido_se_sirve_lo_viejo_y_se_refresca_aparte(self):
        self.lector.servir_viejo = True
        self.lector.tareas("o/r")
        self.t[0] += 61
        self.gh.lista[0]["title"] = "Nuevo"
        self.assertEqual(self.lector.tareas("o/r")[0].titulo, "Algo")  # contesta al instante con lo último que había
        self.segundo_plano()
        self.assertEqual(self.lector.tareas("o/r")[0].titulo, "Nuevo")
        self.assertEqual(self.gh.pedidos.count("issues"), 2)

    def test_varios_pedidos_vencidos_lanzan_un_solo_refresco(self):
        self.lector.servir_viejo = True
        self.lector.tareas("o/r")
        self.t[0] += 61
        for _ in range(5):
            self.lector.tareas("o/r")
        self.segundo_plano()
        self.assertEqual(self.gh.pedidos.count("issues"), 2)

    def test_tras_una_accion_no_se_sirve_lo_viejo(self):
        self.lector.servir_viejo = True
        self.lector.tareas("o/r")
        self.gh.lista[0]["title"] = "Nuevo"
        self.lector.invalidar()
        self.assertEqual(self.lector.tareas("o/r")[0].titulo, "Nuevo")  # se espera lo fresco: acaba de pasar algo

    def test_invalidar_con_github_caido_sirve_lo_ultimo(self):
        self.lector.tareas("o/r")
        self.lector.invalidar()
        self.gh.fallar = True
        self.assertEqual(len(self.lector.tareas("o/r")), 1)
        self.assertIn("GitHub", self.lector.aviso)

    def test_mantener_refresca_lo_vencido_sin_que_nadie_lo_pida(self):
        self.lector.tareas("o/r")
        self.lector.corridas_hoy("o/r")
        self.lector.mantener()
        self.assertEqual(self.gh.pedidos.count("issues"), 1)  # todo vigente: no hace nada
        self.t[0] += 61
        self.lector.mantener()
        self.assertEqual(self.gh.pedidos.count("issues"), 2)
        self.lector.tareas("o/r")
        self.assertEqual(self.gh.pedidos.count("issues"), 2)  # la visita ya lo encuentra al día

    def test_mantener_calienta_un_repo_nunca_leido_y_aguanta_a_github_caido(self):
        self.lector.mantener()
        self.assertEqual(self.gh.pedidos.count("issues"), 1)
        self.t[0] += 61
        self.gh.fallar = True
        self.lector.mantener()  # no levanta la excepción

    def test_lee_en_paralelo_las_cuatro_listas_de_github(self):
        barrera = threading.Barrier(4, timeout=3)  # si se leyeran de a una, se rompería por tiempo
        gh = self.gh
        prs, issues, corridas = gh.prs, gh.issues, gh.corridas
        gh.prs = lambda repo: (barrera.wait(), prs(repo))[1]
        gh.issues = lambda repo: (barrera.wait(), issues(repo))[1]
        gh.corridas = lambda repo, **f: (barrera.wait(), corridas(repo, **f))[1]
        self.assertEqual([t.numero for t in self.lector.tareas("o/r")], [5])

    def con_pr(self, abierto=True):
        self.gh.lista_prs = [{"number": 9, "state": "open" if abierto else "closed", "draft": False, "merged_at": None,
                              "head": {"ref": "agent/5", "sha": "abc1234" + "0" * 33}}]
        self.gh.lista[0]["labels"] = []

    def test_un_pr_que_no_se_puede_fusionar_es_conflicto(self):
        self.con_pr()
        self.gh.mergeable = False
        t = self.lector.tareas("o/r")[0]
        self.assertEqual((t.estado, t.conflicto), ("conflicto", True))

    def test_un_pr_limpio_sigue_listo(self):
        self.con_pr()
        t = self.lector.tareas("o/r")[0]
        self.assertEqual((t.estado, t.conflicto), ("pr_listo", False))

    def test_si_github_todavia_calcula_no_se_marca_conflicto(self):
        self.con_pr()
        self.gh.mergeable = None
        self.assertEqual(self.lector.tareas("o/r")[0].estado, "pr_listo")

    def test_si_falla_el_detalle_del_pr_no_se_cae_la_lectura(self):
        self.con_pr()
        self.gh.fallar_pr = True
        self.assertEqual(self.lector.tareas("o/r")[0].estado, "pr_listo")

    def test_el_detalle_solo_se_pide_para_prs_abiertos(self):
        self.con_pr(abierto=False)
        self.lector.tareas("o/r")
        self.assertNotIn("pr9", self.gh.pedidos)

    def test_el_conflicto_se_ve_al_releer(self):
        self.con_pr()
        self.assertEqual(self.lector.tareas("o/r")[0].estado, "pr_listo")
        self.gh.mergeable = False
        self.t[0] += 61
        self.assertEqual(self.lector.tareas("o/r")[0].estado, "conflicto")

    def test_una_tarea_sin_ejecutar_es_tarea(self):
        self.gh.lista.append({"number": 7, "title": "Esperando", "state": "open", "created_at": "2026-12-17T13:00:00Z",
                              "updated_at": "u1", "user": {"login": "yo"}, "labels": [{"name": "espera"}], "html_url": "u"})
        estados = {t.numero: t.estado for t in self.lector.tareas("o/r")}
        self.assertEqual(estados[7], "sin_ejecutar")


if __name__ == "__main__":
    unittest.main()
