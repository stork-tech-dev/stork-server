import unittest

from app.acciones import Rechazado, ejecutar
from app.botones import Accion, decodificar

SHA = "8e609bf" + "0" * 33
REPOS = frozenset({"o/r"})


class GitHubFalso:
    def __init__(self, issue=None, pr=None, nombre="o/r"):
        self.estado = issue or {"state": "open"}
        self.datos_pr = pr
        self.nombre = nombre
        self.llamadas = []
        self.lista_comentarios = []

    def comentarios(self, repo, n):
        return self.lista_comentarios

    def nombre_repo(self, repo_id):
        return self.nombre

    def issue(self, repo, n):
        return self.estado

    def pr(self, repo, n):
        return self.datos_pr

    def __getattr__(self, metodo):
        def registrar(*args):
            self.llamadas.append((metodo, *args[1:]))
        return registrar


def pr(**cambios):
    base = {"state": "open", "draft": False, "mergeable": True, "html_url": "https://github.com/o/r/pull/27",
            "user": {"login": "github-actions[bot]"},
            "head": {"ref": "agent/26", "sha": SHA, "repo": {"full_name": "o/r"}},
            "base": {"ref": "dev", "repo": {"default_branch": "dev", "full_name": "o/r"}}}
    base.update(cambios)
    return base


def correr(tipo, gh, sha="", repos=REPOS):
    return ejecutar(Accion(tipo, 7, 27, sha), gh, repos, "15:30")


class Acciones(unittest.TestCase):
    def test_cancelar_sin_mas(self):
        gh = GitHubFalso()
        r = correr("n", gh)
        self.assertEqual((r.texto, r.botones, gh.llamadas), ("Cancelado", [], []))

    def test_repo_no_permitido(self):
        with self.assertRaisesRegex(Rechazado, "no permitido"):
            correr("e", GitHubFalso(), repos=frozenset({"x/y"}))

    def test_ejecutar_pone_ok(self):
        gh = GitHubFalso()
        r = correr("e", gh)
        self.assertEqual(gh.llamadas, [("poner_etiqueta", 27, "ok")])
        self.assertEqual(r.botones, [])
        self.assertIn("15:30", r.texto)

    def test_ejecutar_sobre_un_pr_o_un_issue_cerrado(self):
        with self.assertRaises(Rechazado):
            correr("e", GitHubFalso(issue={"state": "open", "pull_request": {}}))
        gh = GitHubFalso(issue={"state": "closed"})
        self.assertIn("cerrada", correr("e", gh).texto)
        self.assertEqual(gh.llamadas, [])

    def test_descartar(self):
        gh = GitHubFalso()
        correr("d", gh)
        self.assertEqual([x[0] for x in gh.llamadas], ["cerrar_issue", "comentar"])

    def test_reintentar(self):
        gh = GitHubFalso()
        correr("r", gh)
        self.assertEqual(gh.llamadas, [("quitar_etiqueta", 27, "bloqueada"), ("quitar_etiqueta", 27, "dev"), ("poner_etiqueta", 27, "dev")])

    def test_pedir_confirmacion(self):
        gh = GitHubFalso(pr=pr())
        r = correr("m", gh, "8e609bf")
        self.assertEqual(gh.llamadas, [])
        confirmar = decodificar(r.botones[0][0]["callback_data"])
        self.assertEqual((confirmar.tipo, confirmar.numero, confirmar.sha), ("M", 27, "8e609bf"))
        self.assertEqual(decodificar(r.botones[0][1]["callback_data"]).tipo, "x")

    def test_confirmar_mergea_con_el_sha_completo(self):
        gh = GitHubFalso(pr=pr())
        r = correr("M", gh, "8e609bf")
        self.assertEqual(gh.llamadas[0], ("mergear", 27, SHA))
        self.assertEqual(gh.llamadas[1][0], "comentar")
        self.assertEqual(r.botones, [])

    def test_cancelar_devuelve_el_boton_de_mergear(self):
        r = correr("x", GitHubFalso(pr=pr()), "8e609bf")
        self.assertEqual(decodificar(r.botones[0][0]["callback_data"]).tipo, "m")
        self.assertEqual(r.botones[0][1]["url"], "https://github.com/o/r/pull/27")

    def test_pr_que_no_se_puede_mergear(self):
        casos = {"borrador": pr(draft=True), "cerrado": pr(state="closed"),
                 "de otro autor": pr(user={"login": "alguien"}),
                 "rama ajena": pr(head={"ref": "feature/x", "sha": SHA, "repo": {"full_name": "o/r"}}),
                 "de un fork": pr(head={"ref": "agent/1", "sha": SHA, "repo": {"full_name": "z/r"}}),
                 "base distinta": pr(base={"ref": "qa", "repo": {"default_branch": "dev", "full_name": "o/r"}}),
                 "con conflicto": pr(mergeable=False),
                 "cambió después del aviso": pr(head={"ref": "agent/26", "sha": "1234567" + "0" * 33,
                                                      "repo": {"full_name": "o/r"}})}
        for nombre, datos in casos.items():
            for tipo in ("m", "M"):
                gh = GitHubFalso(pr=datos)
                with self.assertRaises(Rechazado, msg=f"{nombre} {tipo}"):
                    correr(tipo, gh, "8e609bf")
                self.assertEqual(gh.llamadas, [], nombre)

    def test_el_conflicto_explica_como_seguir(self):
        with self.assertRaisesRegex(Rechazado, "conflictos.*Reintentá la tarea"):
            correr("M", GitHubFalso(pr=pr(mergeable=False)), "8e609bf")

    def test_mergeable_todavia_no_calculado(self):
        with self.assertRaisesRegex(Rechazado, "calculando"):
            correr("M", GitHubFalso(pr=pr(mergeable=None)), "8e609bf")

    def test_sin_sha_no_se_mergea(self):
        with self.assertRaises(Rechazado):
            correr("M", GitHubFalso(pr=pr()), "")

    def test_lanzar_una_tarea_sin_ejecutar(self):
        for tipo, etiqueta in (("h", "dev"), ("s", "dev:sonnet"), ("p", "plan"), ("q", "ficha")):
            gh = GitHubFalso()
            r = correr(tipo, gh)
            self.assertEqual(gh.llamadas, [("quitar_etiqueta", 27, "espera"), ("quitar_etiqueta", 27, "ficha-lista"), ("poner_etiqueta", 27, etiqueta)])
            self.assertEqual(r.texto, "Ejecutando (15:30)")

    def test_lanzar_una_tarea_cerrada_no_hace_nada(self):
        gh = GitHubFalso(issue={"state": "closed"})
        self.assertEqual(correr("h", gh).texto, "La tarea ya estaba cerrada")
        self.assertEqual(gh.llamadas, [])

    def test_aprobar_la_ficha(self):
        gh = GitHubFalso(issue={"state": "open", "labels": [{"name": "ficha-lista"}]})
        r = correr("a", gh)
        self.assertEqual(gh.llamadas, [("quitar_etiqueta", 27, "ficha-lista"), ("poner_etiqueta", 27, "aprobada")])
        self.assertEqual(r.texto, "Aprobada, construyendo (15:30)")

    def test_pedir_otra_ficha(self):
        gh = GitHubFalso(issue={"state": "open", "labels": [{"name": "ficha-lista"}]})
        r = correr("f", gh)
        self.assertEqual(gh.llamadas, [("quitar_etiqueta", 27, "ficha-lista"), ("poner_etiqueta", 27, "ficha")])
        self.assertEqual(r.texto, "Pidiendo otra ficha (15:30)")

    def test_sin_ficha_esperando_no_se_aprueba(self):
        for tipo in ("a", "f"):
            gh = GitHubFalso(issue={"state": "open", "labels": [{"name": "dev"}]})
            with self.assertRaisesRegex(Rechazado, "no tiene una ficha esperando"):
                correr(tipo, gh)
            self.assertEqual(gh.llamadas, [])

    def test_aprobar_una_tarea_cerrada_no_hace_nada(self):
        gh = GitHubFalso(issue={"state": "closed", "labels": [{"name": "ficha-lista"}]})
        self.assertEqual(correr("a", gh).texto, "La tarea ya estaba cerrada")
        self.assertEqual(gh.llamadas, [])

    def test_reintentar_usa_la_ficha_si_existe(self):
        gh = GitHubFalso()
        gh.lista_comentarios = [{"user": {"login": "github-actions[bot]"}, "body": "<!-- stork-ficha:e30= -->\nx"}]
        correr("r", gh)
        self.assertEqual(gh.llamadas, [("quitar_etiqueta", 27, "bloqueada"), ("quitar_etiqueta", 27, "aprobada"), ("poner_etiqueta", 27, "aprobada")])

    def test_reintentar_sin_ficha_usa_dev(self):
        gh = GitHubFalso()
        gh.lista_comentarios = [{"user": {"login": "otro"}, "body": "<!-- stork-ficha:e30= -->"}, {"user": {"login": "github-actions[bot]"}, "body": "hola"}]
        correr("r", gh)
        self.assertEqual(gh.llamadas, [("quitar_etiqueta", 27, "bloqueada"), ("quitar_etiqueta", 27, "dev"), ("poner_etiqueta", 27, "dev")])

    def test_reintentar_un_plan_que_no_se_armo_vuelve_a_pedir_el_plan(self):
        gh = GitHubFalso()
        gh.lista_comentarios = [{"user": {"login": "github-actions[bot]"}, "body": "No pude armar un plan válido: Parte 2: instrucciones demasiado largo. Detalle: x"}]
        correr("r", gh)
        self.assertEqual(gh.llamadas, [("quitar_etiqueta", 27, "bloqueada"), ("quitar_etiqueta", 27, "plan"), ("poner_etiqueta", 27, "plan")])

    def test_reintentar_toma_lo_ultimo_que_intento_el_motor(self):
        falla_plan = {"user": {"login": "github-actions[bot]"}, "body": "No pude armar un plan válido: x"}
        ficha = {"user": {"login": "github-actions[bot]"}, "body": "<!-- stork-ficha:e30= -->\nx"}
        gh = GitHubFalso()
        gh.lista_comentarios = [falla_plan, ficha]
        correr("r", gh)
        self.assertEqual(gh.llamadas[-1], ("poner_etiqueta", 27, "aprobada"))
        gh = GitHubFalso()
        gh.lista_comentarios = [ficha, falla_plan]
        correr("r", gh)
        self.assertEqual(gh.llamadas[-1], ("poner_etiqueta", 27, "plan"))

    def test_crear_no_pasa_por_aca(self):
        for tipo in "HSPE":
            with self.assertRaises(Rechazado):
                correr(tipo, GitHubFalso())


if __name__ == "__main__":
    unittest.main()
