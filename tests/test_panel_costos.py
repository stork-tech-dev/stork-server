import unittest

from app.panel import costos

LITERAL = ("<!-- stork-costos:eyJ2IjoxLCJwYXNvcyI6W3siZXRhcGEiOiJwcm9ncmFtYXIiLCJwYXJ0ZSI6MCwiaW50ZW50byI6MSwiY29ycmlkYSI6IjEwMCIsImhvcmEiOiIyMDI2LTEyLTE3VDEzOjA5OjAwKzAwOjAwIiwibW9kZWxvIjoiaGFpa3UiLCJ0b2tlbnNfaW4iOjEyMDAsInRva2Vuc19vdXQiOjMwMCwidXNkIjowLjAyLCJtcyI6NjAwMDAsInJlc3VsdGFkbyI6ImZhbGxvIn1dfQ== -->")
# Contrato con stork-agents: el mismo texto está en sus tests.
LITERAL_DETALLE = "<!-- stork-costos:eyJ2IjoxLCJwYXNvcyI6W3siZXRhcGEiOiJxYSIsInBhcnRlIjowLCJpbnRlbnRvIjoxLCJjb3JyaWRhIjoiMTAwIiwiaG9yYSI6IjIwMjYtMTItMTdUMTM6MTA6MDArMDA6MDAiLCJtb2RlbG8iOiJzb25uZXQiLCJ0b2tlbnNfaW4iOjkwMCwidG9rZW5zX291dCI6MTAwLCJ1c2QiOjAuMDYsIm1zIjo0NTAwMCwicmVzdWx0YWRvIjoib2JzZXJ2YWNpb25lcyIsImRldGFsbGUiOiJGYWx0YSB2YWxpZGFyIGVsIGVtYWlsIHZhY1x1MDBlZG8uIn1dfQ== -->"

LITERAL_ARRANQUE = "<!-- stork-costos:eyJ2IjoxLCJwYXNvcyI6W3siZXRhcGEiOiJwcm9ncmFtYXIiLCJwYXJ0ZSI6MCwiaW50ZW50byI6MSwiY29ycmlkYSI6IjEwMCIsImhvcmEiOiIyMDI2LTEyLTE3VDEzOjEwOjAwKzAwOjAwIiwibW9kZWxvIjoiaGFpa3UiLCJ0b2tlbnNfaW4iOjkwMCwidG9rZW5zX291dCI6MTAwLCJ1c2QiOjAuMDIsIm1zIjo0NTAwMCwicmVzdWx0YWRvIjoib2siLCJhcnJhbnF1ZSI6Im5vIiwiZGV0YWxsZSI6IkZBTExcdTAwZDMgZW46IGVzcGVyYXIgbGEgYXBwIn1dfQ== -->"


class Costos(unittest.TestCase):
    def test_contrato_con_el_motor(self):
        p = costos.leer(LITERAL)[0]
        self.assertEqual((p["etapa"], p["modelo"], p["usd"], p["resultado"]), ("programar", "haiku", 0.02, "fallo"))

    def test_dañado_o_ajeno(self):
        for texto in ["", "x", "<!-- stork-costos:@@@ -->", "<!-- stork-costos:e30= -->"]:
            self.assertEqual(costos.leer(texto), [])

    def test_contrato_con_detalle(self):
        self.assertEqual(costos.leer(LITERAL_DETALLE)[0]["detalle"], "Falta validar el email vacío.")

    def test_contrato_del_arranque(self):
        p = costos.leer(LITERAL_ARRANQUE)[0]
        self.assertEqual((p["arranque"], p["detalle"]), ("no", "FALLÓ en: esperar la app"))

    def test_solo_cuenta_el_bot(self):
        bot = {"user": {"login": "github-actions[bot]"}, "body": LITERAL}
        otro = {"user": {"login": "alguien"}, "body": LITERAL}
        self.assertEqual(len(costos.desde_comentarios([otro, bot])), 1)
        self.assertEqual(costos.desde_comentarios([otro]), [])

    def test_sumas(self):
        pasos = [{"modelo": "opus", "usd": 0.5}, {"modelo": "haiku", "usd": 0.1}, {"modelo": "opus", "usd": 0.25}]
        self.assertAlmostEqual(costos.total(pasos), 0.85)
        self.assertEqual(list(costos.agrupar(pasos, "modelo")), ["opus", "haiku"])
        self.assertAlmostEqual(costos.agrupar(pasos, "modelo")["opus"], 0.75)


if __name__ == "__main__":
    unittest.main()
