import json
import unittest

import httpx

from app.github import ErrorGitHub, GitHub


def cliente(respuestas):
    """respuestas: {(metodo, ruta): (estado, cuerpo)}; guarda lo pedido en .pedidos."""
    pedidos = []

    def manejar(req):
        pedidos.append((req.method, req.url.path, json.loads(req.content) if req.content else None))
        estado, cuerpo = respuestas.get((req.method, req.url.path), (404, {"message": "no existe"}))
        return httpx.Response(estado, json=cuerpo)

    http = httpx.Client(transport=httpx.MockTransport(manejar), base_url="https://api.github.com")
    http.pedidos = pedidos
    return http


class Github(unittest.TestCase):
    def test_llamadas(self):
        http = cliente({("GET", "/repositories/7"): (200, {"full_name": "o/r"}),
                        ("POST", "/repos/o/r/issues/5/labels"): (200, []),
                        ("DELETE", "/repos/o/r/issues/5/labels/bloqueada"): (200, []),
                        ("PATCH", "/repos/o/r/issues/5"): (200, {}),
                        ("POST", "/repos/o/r/issues/5/comments"): (201, {}),
                        ("PUT", "/repos/o/r/pulls/9/merge"): (200, {"merged": True})})
        gh = GitHub("tok", http)
        self.assertEqual(gh.nombre_repo(7), "o/r")
        gh.poner_etiqueta("o/r", 5, "ok")
        gh.quitar_etiqueta("o/r", 5, "bloqueada")
        gh.cerrar_issue("o/r", 5)
        gh.comentar("o/r", 5, "hola")
        gh.mergear("o/r", 9, "a" * 40)
        self.assertEqual([p[2] for p in http.pedidos[1:]],
                         [{"labels": ["ok"]}, None, {"state": "closed", "state_reason": "not_planned"},
                          {"body": "hola"}, {"sha": "a" * 40, "merge_method": "merge"}])
        self.assertEqual(http.headers["authorization"], "Bearer tok")

    def test_quitar_una_etiqueta_que_no_esta_no_falla(self):
        gh = GitHub("t", cliente({}))
        gh.quitar_etiqueta("o/r", 5, "bloqueada")

    def test_error_con_el_mensaje_de_github(self):
        gh = GitHub("t", cliente({("PUT", "/repos/o/r/pulls/9/merge"): (405, {"message": "Merge conflict"})}))
        with self.assertRaisesRegex(ErrorGitHub, "Merge conflict"):
            gh.mergear("o/r", 9, "a" * 40)


    def test_lecturas(self):
        http = cliente({("GET", "/repos/o/r/issues"): (200, [{"number": 1}, {"number": 2, "pull_request": {}}]),
                        ("GET", "/repos/o/r/issues/1/comments"): (200, [{"body": "x"}]),
                        ("GET", "/repos/o/r/pulls"): (200, [{"number": 9}]),
                        ("GET", "/repos/o/r/actions/workflows/stork.yml/runs"): (200, {"workflow_runs": [{"id": 5}]}),
                        ("GET", "/repos/o/r"): (200, {"id": 77})})
        gh = GitHub("t", http)
        self.assertEqual(gh.issues("o/r"), [{"number": 1}])
        self.assertEqual(gh.comentarios("o/r", 1), [{"body": "x"}])
        self.assertEqual(gh.prs("o/r"), [{"number": 9}])
        self.assertEqual(gh.corridas("o/r", status="in_progress"), [{"id": 5}])
        self.assertEqual(gh.id_repo("o/r"), 77)

    def test_las_listas_usan_etag_y_aceptan_304(self):
        pedidos = []

        def manejar(req):
            pedidos.append(req.headers.get("if-none-match"))
            if req.headers.get("if-none-match") == '"abc"':
                return httpx.Response(304)
            return httpx.Response(200, json=[{"number": 9}], headers={"etag": '"abc"'})

        gh = GitHub("t", httpx.Client(transport=httpx.MockTransport(manejar), base_url="https://api.github.com"))
        self.assertEqual(gh.prs("o/r"), [{"number": 9}])
        self.assertEqual(gh.prs("o/r"), [{"number": 9}])  # 304: se reutiliza lo guardado
        self.assertEqual(pedidos, [None, '"abc"'])

    def test_si_la_lista_cambio_se_usa_la_nueva(self):
        versiones = iter([("\"a\"", [{"number": 1}]), ("\"b\"", [{"number": 2}])])

        def manejar(req):
            etag, cuerpo = next(versiones)
            return httpx.Response(200, json=cuerpo, headers={"etag": etag})

        gh = GitHub("t", httpx.Client(transport=httpx.MockTransport(manejar), base_url="https://api.github.com"))
        self.assertEqual(gh.prs("o/r"), [{"number": 1}])
        self.assertEqual(gh.prs("o/r"), [{"number": 2}])

    def test_los_comentarios_no_usan_etag(self):
        pedidos = []

        def manejar(req):
            pedidos.append(req.headers.get("if-none-match"))
            return httpx.Response(200, json=[], headers={"etag": '"c"'})

        gh = GitHub("t", httpx.Client(transport=httpx.MockTransport(manejar), base_url="https://api.github.com"))
        gh.comentarios("o/r", 1)
        gh.comentarios("o/r", 1)
        self.assertEqual(pedidos, [None, None])

    def test_trabajos_de_una_corrida(self):
        http = cliente({("GET", "/repos/o/r/actions/runs/900/jobs"): (200, {"jobs": [{"name": "motor / cupo"}]})})
        self.assertEqual(GitHub("t", http).trabajos("o/r", 900), [{"name": "motor / cupo"}])

    def test_crear_y_listar_recientes(self):
        http = cliente({("POST", "/repos/o/r/issues"): (201, {"number": 35, "html_url": "https://github.com/o/r/issues/35"}),
                        ("GET", "/repos/o/r/issues"): (200, [{"number": 35}])})
        gh = GitHub("t", http)
        self.assertEqual(gh.crear_issue("o/r", "Titulo", "Cuerpo", ["dev"])["number"], 35)
        self.assertEqual(http.pedidos[0][2], {"title": "Titulo", "body": "Cuerpo", "labels": ["dev"]})
        self.assertEqual(gh.issues_recientes("o/r"), [{"number": 35}])


if __name__ == "__main__":
    unittest.main()
