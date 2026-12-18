import base64
import json
import unittest

from app.panel import revision

# Contrato con stork-agents (scripts/revision.py): el mismo texto está en sus tests.
LITERAL = ("<!-- stork-revision:eyJ2IjoxLCJzaGEiOiJhYmMxMjM0IiwiZXN0YWRvIjoiY29tcGxldGEiLCJyZXZpc29yZXMiOjQsInJlZnV0YWRvcyI6MSwiaGFsbGF6Z29zIjpbeyJzZXYiOiJncmF2ZSIsImFyY2hpdm8iOiJhcHAvYXV0aC5weSIsImxpbmVhIjoxMiwidGl0dWxvIjoiTGEgY2xhdmUgc2UgY29tcGFyYSBzaW4gdGllbXBvIGNvbnN0YW50ZSIsImV2aWRlbmNpYSI6ImlmIGNsYXZlID09IGd1YXJkYWRhOiBlbiBsYSBsw61uZWEgMTIiLCJmb2NvIjoic2VndXJpZGFkIn1dfQ== -->\n"
           "**Revisión: 1 grave, 0 medias, 0 bajas** (commit `abc1234`)\n")
BOT = {"login": "github-actions[bot]"}
HALLAZGO = {"sev": "media", "archivo": "app/x.py", "linea": 3, "titulo": "Titulo", "evidencia": "Evidencia", "foco": "logica"}
VALIDO = {"v": 1, "sha": "abc1234", "estado": "completa", "revisores": 4, "refutados": 0, "hallazgos": [HALLAZGO]}


def comentario(datos, usuario=BOT):
    cod = base64.b64encode(json.dumps(datos).encode()).decode()
    return {"user": usuario, "body": f"<!-- stork-revision:{cod} -->\nTexto"}


class Revision(unittest.TestCase):
    def test_contrato_con_stork_agents(self):
        r = revision.desde_comentarios([{"user": BOT, "body": LITERAL}])
        self.assertEqual(r["sha"], "abc1234")
        self.assertEqual((r["estado"], r["revisores"], r["refutados"]), ("completa", 4, 1))
        self.assertEqual(r["hallazgos"], [{"sev": "grave", "archivo": "app/auth.py", "linea": 12,
                                           "titulo": "La clave se compara sin tiempo constante",
                                           "evidencia": "if clave == guardada: en la línea 12", "foco": "seguridad"}])

    def test_solo_cree_al_bot(self):
        self.assertIsNone(revision.desde_comentarios([comentario(VALIDO, {"login": "otro"})]))

    def test_sin_comentarios(self):
        self.assertIsNone(revision.desde_comentarios([]))
        self.assertIsNone(revision.desde_comentarios([{"user": BOT, "body": "hola"}]))
        self.assertIsNone(revision.desde_comentarios([{"user": BOT, "body": "<!-- stork-revision:%%% -->"}]))

    def test_descarta_lo_invalido(self):
        malos = [{**VALIDO, "v": 2}, {**VALIDO, "estado": "rara"}, {**VALIDO, "revisores": 5}, {**VALIDO, "revisores": "4"},
                 {**VALIDO, "refutados": -1}, {**VALIDO, "sha": 5}, {**VALIDO, "hallazgos": "x"},
                 {**VALIDO, "hallazgos": [HALLAZGO] * 33}, [1],
                 {**VALIDO, "hallazgos": [{**HALLAZGO, "sev": "critica"}]},
                 {**VALIDO, "hallazgos": [{**HALLAZGO, "linea": "3"}]},
                 {**VALIDO, "hallazgos": [{**HALLAZGO, "titulo": "t" * 101}]},
                 {**VALIDO, "hallazgos": [{**HALLAZGO, "evidencia": "e" * 401}]},
                 {**VALIDO, "hallazgos": [{**HALLAZGO, "foco": "otro"}]},
                 {**VALIDO, "hallazgos": [{**HALLAZGO, "archivo": 7}]}]
        for malo in malos:
            self.assertIsNone(revision.desde_comentarios([comentario(malo)]), malo)

    def test_usa_el_ultimo(self):
        r = revision.desde_comentarios([comentario({**VALIDO, "refutados": 1}), comentario({**VALIDO, "refutados": 2})])
        self.assertEqual(r["refutados"], 2)

    def test_resumen(self):
        def con(*sevs, estado="completa"):
            return {"estado": estado, "hallazgos": [{**HALLAZGO, "sev": s} for s in sevs]}
        self.assertEqual(revision.resumen(con("grave", "media", "media")), "Revisión: 1 grave, 2 medias, 0 bajas")
        self.assertEqual(revision.resumen(con()), "Revisión: 0 graves, 0 medias, 0 bajas")
        self.assertEqual(revision.resumen(con("baja", estado="incompleta")), "Revisión incompleta: 0 graves, 0 medias, 1 baja")
        self.assertEqual(revision.resumen(con(estado="incompleta")), "Revisión incompleta")
