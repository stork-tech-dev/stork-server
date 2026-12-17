import unittest

from app.botones import Accion, codificar, decodificar


class Botones(unittest.TestCase):
    def test_ida_y_vuelta(self):
        for a in (Accion("e", 1128812345, 24), Accion("m", 1128812345, 27, "8e609bf"), Accion("M", 1, 2, "abc1234")):
            self.assertEqual(decodificar(codificar(a)), a)
            self.assertLessEqual(len(codificar(a).encode()), 64)

    def test_cancelar_sin_mas(self):
        self.assertEqual(decodificar(codificar(Accion("n", 1, 2))), Accion("n", 1, 2))

    def test_invalidos(self):
        for texto in ["z:1:2:", "m:1:2:ZZZ", "m:1:2", "m:a:2:", "m:1:0:", "m:1:-2:", "", "m:1:2:abcdefgh", "m:1:2:3:4"]:
            with self.assertRaises(ValueError, msg=texto):
                decodificar(texto)

    def test_tipos_de_crear_y_de_lanzar(self):
        for tipo in "HSPEhspnaf":
            self.assertEqual(decodificar(codificar(Accion(tipo, 1128812345, 1))), Accion(tipo, 1128812345, 1))


if __name__ == "__main__":
    unittest.main()
