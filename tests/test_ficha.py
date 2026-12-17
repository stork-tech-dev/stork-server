import base64
import json
import unittest

from app.panel import ficha

# Contrato con stork-agents (scripts/ficha.py): el mismo texto está en sus tests.
LITERAL = ("<!-- stork-ficha:eyJ2IjoxLCJxdWUiOiJBZ3JlZ2FyIHVuYSBub3RhIGFsIFJFQURNRSIsInBydWViYSI6WyJFbCBSRUFETUUgdGVybWluYSBjb24gbGEgbm90YSJdLCJkdWRhcyI6W10sImFsY2FuY2UiOlsiUkVBRE1FLm1kIl0sImNvbXBsZWppZGFkIjoiYmFqYSIsInN1Z2VyaWRvIjoiaGFpa3UiLCJncmFuZGUiOmZhbHNlLCJtb2RlbG8iOiJoYWlrdSIsInBlZGlkbyI6ImJkMThiMWEwYmM4NWQ5ZjQifQ== -->\n"
           "## Ficha\n")
BOT = {"login": "github-actions[bot]"}
VALIDA = {"v": 1, "que": "Algo", "prueba": ["Se ve"], "dudas": [], "alcance": ["a.py"], "complejidad": "media",
          "sugerido": "sonnet", "grande": False, "modelo": "sonnet", "pedido": "0123456789abcdef"}


def comentario(datos, usuario=BOT):
    cod = base64.b64encode(json.dumps(datos).encode()).decode()
    return {"user": usuario, "body": f"<!-- stork-ficha:{cod} -->\nTexto"}


class Ficha(unittest.TestCase):
    def test_contrato_con_stork_agents(self):
        f = ficha.desde_comentarios([{"user": BOT, "body": LITERAL}])
        self.assertEqual(f, {"que": "Agregar una nota al README", "prueba": ["El README termina con la nota"], "dudas": [],
                             "alcance": ["README.md"], "complejidad": "baja", "sugerido": "haiku", "grande": False,
                             "modelo": "haiku", "pedido": "bd18b1a0bc85d9f4"})

    def test_la_huella_coincide_con_la_del_motor(self):
        self.assertEqual(ficha.huella("Título", "Cuerpo\r\ncon línea "), "bd18b1a0bc85d9f4")
        self.assertEqual(ficha.huella(" Título ", "Cuerpo\ncon línea"), "bd18b1a0bc85d9f4")
        self.assertEqual(ficha.huella(None, None), ficha.huella("", ""))

    def test_solo_cree_al_bot(self):
        self.assertIsNone(ficha.desde_comentarios([comentario(VALIDA, {"login": "otro"})]))

    def test_sin_comentarios(self):
        self.assertIsNone(ficha.desde_comentarios([]))
        self.assertIsNone(ficha.desde_comentarios([{"user": BOT, "body": "hola"}]))
        self.assertIsNone(ficha.desde_comentarios([{"user": BOT, "body": "<!-- stork-ficha:%%% -->"}]))

    def test_descarta_lo_invalido(self):
        for malo in ({**VALIDA, "v": 2}, {**VALIDA, "que": 5}, {**VALIDA, "que": "x" * 1501}, {**VALIDA, "prueba": []},
                     {**VALIDA, "prueba": ["a"] * 9}, {**VALIDA, "dudas": ["a"] * 7}, {**VALIDA, "alcance": ["a"] * 16},
                     {**VALIDA, "prueba": [1]}, {**VALIDA, "complejidad": "x"}, {**VALIDA, "sugerido": "opus"},
                     {**VALIDA, "modelo": "opus"}, {**VALIDA, "grande": "si"}, {**VALIDA, "pedido": "zz"}, [1]):
            self.assertIsNone(ficha.desde_comentarios([comentario(malo)]), malo)

    def test_usa_la_ultima(self):
        f = ficha.desde_comentarios([comentario({**VALIDA, "que": "vieja"}), comentario(VALIDA)])
        self.assertEqual(f["que"], "Algo")
