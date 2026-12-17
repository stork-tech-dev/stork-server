import unittest

from app.panel.sesion import Limitador, Sesiones, hash_clave, verificar_clave


class Reloj:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Sesion(unittest.TestCase):
    def test_clave(self):
        guardado = hash_clave("correcta horse battery")
        self.assertTrue(verificar_clave("correcta horse battery", guardado))
        self.assertFalse(verificar_clave("otra", guardado))
        self.assertNotEqual(guardado, hash_clave("correcta horse battery"))  # sal distinta
        for malo in ["", "scrypt", "md5$aa$bb", "scrypt$%%%$%%%"]:
            self.assertFalse(verificar_clave("x", malo))

    def test_cookie(self):
        reloj = Reloj()
        s = Sesiones("s" * 32, reloj)
        cookie, csrf = s.crear()
        self.assertEqual(s.leer(cookie)["csrf"], csrf)
        self.assertIsNone(s.leer(cookie + "x"))
        self.assertIsNone(s.leer(""))
        self.assertIsNone(Sesiones("t" * 32, reloj).leer(cookie))  # otro secreto
        reloj.t += 43201
        self.assertIsNone(s.leer(cookie))

    def test_limite_de_intentos(self):
        reloj = Reloj()
        lim = Limitador(reloj)
        for _ in range(4):
            lim.fallo("1.1.1.1")
        self.assertFalse(lim.bloqueado("1.1.1.1"))
        lim.fallo("1.1.1.1")
        self.assertTrue(lim.bloqueado("1.1.1.1"))
        self.assertFalse(lim.bloqueado("2.2.2.2"))
        reloj.t += 901
        self.assertFalse(lim.bloqueado("1.1.1.1"))
        lim.fallo("3.3.3.3")
        lim.exito("3.3.3.3")
        self.assertEqual(lim.intentos("3.3.3.3"), 0)


if __name__ == "__main__":
    unittest.main()
