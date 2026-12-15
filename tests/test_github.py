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


if __name__ == "__main__":
    unittest.main()
