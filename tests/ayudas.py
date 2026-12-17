"""Falsos compartidos por los tests del panel."""
from app.panel.lector import Tarea

P = {"etapa": "programar", "parte": 0, "intento": 1, "corrida": "1", "hora": "2026-12-17T13:10:00+00:00", "modelo": "sonnet",
     "tokens_in": 1, "tokens_out": 1, "usd": 0.19, "ms": 1, "resultado": "ok"}


PR = {"number": 9, "state": "open", "draft": False, "merged_at": None, "html_url": "https://github.com/o/r/pull/9",
      "head": {"sha": "8e609bf" + "0" * 33}}


def tarea(n, estado, titulo="Algo", **k):
    if estado in ("pr_listo", "borrador") and "pr" not in k:
        k["pr"] = {**PR, "draft": estado == "borrador"}
    return Tarea("o/r", n, titulo, estado, "2026-12-17T13:00:00Z", "yo", pasos=[P], cerrada=k.pop("cerrada", ""), **k)


class LectorFalso:
    aviso = ""
    max_por_dia = 10
    repos = {"o/r"}

    def __init__(self, tareas):
        self._t = tareas
        self.invalidaciones = 0

    def invalidar(self):
        self.invalidaciones += 1

    def tareas(self, repo):
        return self._t if repo in self.repos else []

    def tarea(self, repo, n):
        return next((t for t in self._t if t.numero == n), None)

    def corridas_hoy(self, repo):
        return 4


class GitHubFalso:
    def __init__(self):
        self.llamadas = []
        self.n_corridas = 0

    def corridas(self, repo, **filtros):
        return [{"conclusion": "success"}] * self.n_corridas

    def issues_recientes(self, repo):
        return []

    def crear_issue(self, repo, titulo, cuerpo, etiquetas):
        self.llamadas.append(("crear", repo, titulo, cuerpo, etiquetas))
        return {"number": 35, "html_url": "https://github.com/o/r/issues/35"}

    def id_repo(self, repo):
        return 7

    def nombre_repo(self, repo_id):
        return "o/r"

    def issue(self, repo, n):
        return {"state": "open"}

    def pr(self, repo, n):
        return {"state": "open", "draft": False, "mergeable": True, "html_url": "https://github.com/o/r/pull/9",
                "user": {"login": "github-actions[bot]"},
                "head": {"ref": "agent/1", "sha": "8e609bf" + "0" * 33, "repo": {"full_name": "o/r"}},
                "base": {"ref": "dev", "repo": {"default_branch": "dev", "full_name": "o/r"}}}

    def poner_etiqueta(self, *a):
        self.llamadas.append(("etiqueta",) + a)

    def quitar_etiqueta(self, *a):
        self.llamadas.append(("quitar",) + a)

    def cerrar_issue(self, *a):
        self.llamadas.append(("cerrar",) + a)

    def comentar(self, *a):
        self.llamadas.append(("comentar",) + a)

    def mergear(self, *a):
        self.llamadas.append(("mergear",) + a)


class TelegramFalso:
    def __init__(self):
        self.enviados = []

    def enviar(self, chat_id, texto, botones):
        self.enviados.append((chat_id, texto, botones))

    def responder(self, *a, **k):
        pass

    def editar(self, *a, **k):
        pass

    def registrar_webhook(self, *a, **k):
        pass
