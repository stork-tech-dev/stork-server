import base64
import json
import unittest

from app.panel import riesgo

# Contrato con stork-agents (scripts/riesgo.py): el mismo texto está en sus tests.
LITERAL = ("<!-- stork-riesgo:eyJ2IjoxLCJuaXZlbCI6ImFsdG8iLCJtb3Rpdm9zIjpbIlRvY2EgbGEgYmFzZSBkZSBkYXRvcyAobWlncmFjaW9uZXMgbyBlc3F1ZW1hKSJdLCJzaGEiOiJhYmMxMjM0IiwibW9kbyI6InNvbWJyYSIsImZ1c2lvbiI6ZmFsc2V9 -->\n"
           "**Riesgo: alto** (modo sombra, commit `abc1234`)\n")
BOT = {"login": "github-actions[bot]"}


def comentario(datos, usuario=BOT):
    cod = base64.b64encode(json.dumps(datos).encode()).decode()
    return {"user": usuario, "body": f"<!-- stork-riesgo:{cod} -->\nTexto"}


VALIDO = {"v": 1, "nivel": "bajo", "motivos": [], "sha": "abc1234", "modo": "sombra", "fusion": False}


class Riesgo(unittest.TestCase):
    def test_contrato_con_stork_agents(self):
        r = riesgo.desde_comentarios([{"user": BOT, "body": LITERAL}])
        self.assertEqual(r, {"nivel": "alto", "motivos": ["Toca la base de datos (migraciones o esquema)"], "sha": "abc1234",
                             "modo": "sombra", "fusion": False})

    def test_solo_cree_al_bot(self):
        self.assertIsNone(riesgo.desde_comentarios([comentario(VALIDO, {"login": "otro"})]))

    def test_sin_comentarios(self):
        self.assertIsNone(riesgo.desde_comentarios([]))
        self.assertIsNone(riesgo.desde_comentarios([{"user": BOT, "body": "hola"}]))

    def test_descarta_lo_invalido(self):
        for malo in ({**VALIDO, "v": 2}, {**VALIDO, "nivel": "medio"}, {**VALIDO, "motivos": "x"}, {**VALIDO, "motivos": [1]},
                     {**VALIDO, "motivos": ["a"] * 11}, {**VALIDO, "motivos": ["a" * 201]}, {**VALIDO, "sha": 5},
                     {**VALIDO, "modo": "raro"}, {**VALIDO, "fusion": "si"}, [1]):
            self.assertIsNone(riesgo.desde_comentarios([comentario(malo)]), malo)

    def test_basura_en_base64(self):
        self.assertIsNone(riesgo.desde_comentarios([{"user": BOT, "body": "<!-- stork-riesgo:%%% -->"}]))

    def test_usa_el_ultimo(self):
        r = riesgo.desde_comentarios([comentario({**VALIDO, "nivel": "alto"}), comentario(VALIDO)])
        self.assertEqual(r["nivel"], "bajo")
