import unittest
from datetime import datetime, timedelta, timezone

from app import nueva
from app.acciones import Rechazado
from app.botones import Accion, decodificar
from app.config import Config

CONFIG = Config("1:abc", 111, "s" * 32, "ghp", frozenset({"o/r"}), "https://x.example")
VARIOS = Config("1:abc", 111, "s" * 32, "ghp", frozenset({"o/gestion-base", "o/otro"}), "https://x.example")


class GH:
    def __init__(self, corridas=0, recientes=None):
        self.n, self.recientes, self.creados = corridas, recientes or [], []

    def id_repo(self, repo):
        return 7

    def nombre_repo(self, repo_id):
        return "O/R"

    def corridas(self, repo, **filtros):
        return [{"conclusion": "success"}] * self.n + [{"conclusion": "skipped"}]

    def issues_recientes(self, repo):
        return self.recientes

    def crear_issue(self, repo, titulo, cuerpo, etiquetas):
        self.creados.append((repo, titulo, cuerpo, etiquetas))
        return {"number": 35, "html_url": "https://github.com/o/r/issues/35"}


def reciente(titulo, hace=30):
    creada = (datetime.now(timezone.utc) - timedelta(seconds=hace)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"number": 34, "title": titulo, "created_at": creada, "html_url": "https://github.com/o/r/issues/34"}


class Validar(unittest.TestCase):
    def test_titulo(self):
        for malo in ["", "abc", "x" * 91, "   \n  "]:
            with self.assertRaisesRegex(ValueError, "entre 5 y 90"):
                nueva.validar(malo, "algo", "")
        self.assertEqual(nueva.validar("  Arreglar   el login ", "", "")[0], "Arreglar el login")

    def test_descripcion_vacia_usa_el_titulo(self):
        self.assertEqual(nueva.validar("Arreglar el login", " \n ", "")[1], "Arreglar el login")
        with self.assertRaisesRegex(ValueError, "5000"):
            nueva.validar("Arreglar el login", "x" * 5001, "")

    def test_criterios(self):
        _, _, crit = nueva.validar("Arreglar el login", "d", "- uno\n\n* dos\n  tres  ")
        self.assertEqual(crit, ["uno", "dos", "tres"])
        with self.assertRaisesRegex(ValueError, "20"):
            nueva.validar("Arreglar el login", "d", "\n".join(f"c{i}" for i in range(21)))
        with self.assertRaisesRegex(ValueError, "200"):
            nueva.validar("Arreglar el login", "d", "x" * 201)

    def test_caracteres_de_control(self):
        titulo, desc, _ = nueva.validar("Arreglar\x00 el login", "hola\x07 mundo\r\nlinea", "")
        self.assertEqual((titulo, desc), ("Arreglar el login", "hola mundo\nlinea"))

    def test_cuerpo(self):
        texto = nueva.cuerpo("Que no falle", ["uno", "dos"], "el panel")
        self.assertEqual(texto, "Que no falle\n\n## Criterios de aceptación\n- uno\n- dos\n\n_Creada desde el panel._")
        self.assertEqual(nueva.cuerpo("Que no falle", [], "Telegram"), "Que no falle\n\n_Creada desde Telegram._")


class Crear(unittest.TestCase):
    def test_etiquetas_por_modo(self):
        for modo, etiqueta in (("Q", "ficha"), ("H", "dev"), ("S", "dev:sonnet"), ("P", "plan"), ("E", "espera")):
            gh = GH()
            issue, creada = nueva.crear_tarea(gh, CONFIG, "o/r", "Arreglar el login", "d", "", modo, "el panel")
            self.assertTrue(creada)
            self.assertEqual((issue["number"], gh.creados[0][3]), (35, [etiqueta]))

    def test_tope_diario_solo_frena_lo_que_ejecuta(self):
        gh = GH(corridas=10)
        with self.assertRaisesRegex(Rechazado, "10 corridas"):
            nueva.crear_tarea(gh, CONFIG, "o/r", "Arreglar el login", "d", "", "H", "el panel")
        self.assertEqual(gh.creados, [])
        nueva.crear_tarea(gh, CONFIG, "o/r", "Arreglar el login", "d", "", "E", "el panel")
        self.assertEqual(len(gh.creados), 1)

    def test_doble_toque(self):
        gh = GH(recientes=[reciente("Arreglar el login", 30)])
        issue, creada = nueva.crear_tarea(gh, CONFIG, "o/r", "Arreglar el login", "d", "", "H", "Telegram")
        self.assertEqual((issue["number"], creada, gh.creados), (34, False, []))
        gh = GH(recientes=[reciente("Arreglar el login", 600), reciente("Otro título distinto", 5)])
        self.assertTrue(nueva.crear_tarea(gh, CONFIG, "o/r", "Arreglar el login", "d", "", "H", "Telegram")[1])

    def test_repo_o_modo_invalidos(self):
        with self.assertRaises(Rechazado):
            nueva.crear_tarea(GH(), CONFIG, "x/y", "Arreglar el login", "d", "", "H", "el panel")
        with self.assertRaises(Rechazado):
            nueva.crear_tarea(GH(), CONFIG, "o/r", "Arreglar el login", "d", "", "Z", "el panel")


class Comando(unittest.TestCase):
    def test_parsear(self):
        self.assertEqual(nueva.parsear_comando("/tarea Arreglar el login\nQue no falle\ncon tildes"),
                         ("Arreglar el login", "Que no falle\ncon tildes"))
        self.assertEqual(nueva.parsear_comando("/tarea@stork_bot Arreglar el login"), ("Arreglar el login", ""))
        for malo in ["/tarea", "/tarea   ", "/tareas algo largo"]:
            with self.assertRaises(Rechazado):
                nueva.parsear_comando(malo)

    def test_elegir_repo(self):
        self.assertEqual(nueva.elegir_repo(CONFIG.repos, "Arreglar el login"), ("o/r", "Arreglar el login"))
        self.assertEqual(nueva.elegir_repo(VARIOS.repos, "gestion-base Arreglar el login"), ("o/gestion-base", "Arreglar el login"))
        with self.assertRaisesRegex(Rechazado, "varios proyectos"):
            nueva.elegir_repo(VARIOS.repos, "Arreglar el login")


class VistaPrevia(unittest.TestCase):
    def test_botones_y_texto(self):
        texto, botones = nueva.vista_previa("/tarea Arreglar el login\nQue no falle", CONFIG, GH(corridas=3))
        self.assertEqual(texto, "Nueva tarea en o/r\n\nTítulo: Arreglar el login\n\nQue no falle\n\nHoy van 3 de 10 corridas.")
        tipos = [[decodificar(b["callback_data"]).tipo for b in fila] for fila in botones]
        self.assertEqual(tipos, [["Q"], ["H", "S"], ["P"], ["E", "n"]])
        self.assertEqual(decodificar(botones[0][0]["callback_data"]).repo, 7)

    def test_con_el_tope_lleno_solo_sin_ejecutar(self):
        texto, botones = nueva.vista_previa("/tarea Arreglar el login", CONFIG, GH(corridas=10))
        self.assertEqual([[decodificar(b["callback_data"]).tipo for b in fila] for fila in botones], [["E", "n"]])
        self.assertIn("ya no entran más", texto)

    def test_demasiado_largo_para_telegram(self):
        with self.assertRaisesRegex(Rechazado, "panel"):
            nueva.vista_previa("/tarea Arreglar el login\n" + "x" * 3001, CONFIG, GH())

    def test_titulo_invalido_se_avisa(self):
        with self.assertRaises(ValueError):
            nueva.vista_previa("/tarea abc", CONFIG, GH())

    def test_leer_ida_y_vuelta(self):
        texto, _ = nueva.vista_previa("/tarea Arreglar el login\nLinea uno\n\nHoy van muchos\n\nLinea final", CONFIG, GH(corridas=3))
        datos = nueva.leer_vista_previa(texto)
        self.assertEqual((datos["repo"], datos["titulo"]), ("o/r", "Arreglar el login"))
        self.assertEqual(datos["descripcion"], "Linea uno\n\nHoy van muchos\n\nLinea final")
        for ajeno in ["", "hola", "Nueva tarea en o/r\n\nsin formato"]:
            self.assertIsNone(nueva.leer_vista_previa(ajeno))


class DesdeBoton(unittest.TestCase):
    def preview(self, gh=None):
        texto, botones = nueva.vista_previa("/tarea Arreglar el login\nQue no falle", CONFIG, gh or GH())
        return texto, {decodificar(b["callback_data"]).tipo: decodificar(b["callback_data"]) for fila in botones for b in fila}

    def test_crear_y_ejecutar(self):
        gh = GH()
        texto, acciones = self.preview(gh)
        r = nueva.crear_desde_boton(acciones["S"], texto, gh, CONFIG)
        self.assertEqual(gh.creados[0][0:2] + (gh.creados[0][3],), ("o/r", "Arreglar el login", ["dev:sonnet"]))
        self.assertIn("Que no falle", gh.creados[0][2])
        self.assertIn("Telegram", gh.creados[0][2])
        self.assertEqual(r.texto, "#35 creada con Sonnet: Arreglar el login")
        self.assertEqual(r.botones[0][0]["url"], "https://github.com/o/r/issues/35")

    def test_crear_sin_ejecutar(self):
        gh = GH()
        texto, acciones = self.preview(gh)
        r = nueva.crear_desde_boton(acciones["E"], texto, gh, CONFIG)
        self.assertEqual(gh.creados[0][3], ["espera"])
        self.assertEqual(r.texto, "#35 creada sin ejecutar: Arreglar el login")

    def test_doble_toque_no_duplica(self):
        gh = GH(recientes=[reciente("Arreglar el login", 10)])
        texto, acciones = self.preview(gh)
        r = nueva.crear_desde_boton(acciones["H"], texto, gh, CONFIG)
        self.assertEqual((gh.creados, r.texto), ([], "Ya existía la #34: no creo otra"))

    def test_mensaje_ilegible_o_de_otro_repo(self):
        gh = GH()
        _, acciones = self.preview(gh)
        with self.assertRaisesRegex(Rechazado, "mandala de nuevo"):
            nueva.crear_desde_boton(acciones["H"], "cualquier cosa", gh, CONFIG)
        otro = "Nueva tarea en x/y\n\nTítulo: Arreglar el login\n\nd\n\nHoy van 0 de 10 corridas."
        with self.assertRaisesRegex(Rechazado, "no coincide"):
            nueva.crear_desde_boton(acciones["H"], otro, gh, CONFIG)
        self.assertEqual(gh.creados, [])

    def test_el_tope_se_revisa_otra_vez_al_tocar(self):
        gh = GH(corridas=0)
        texto, acciones = self.preview(gh)
        gh.n = 10
        with self.assertRaisesRegex(Rechazado, "corridas"):
            nueva.crear_desde_boton(acciones["H"], texto, gh, CONFIG)
        self.assertEqual(gh.creados, [])


if __name__ == "__main__":
    unittest.main()
