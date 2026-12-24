"""Cliente mínimo de la API de GitHub: solo lo que necesitan los botones."""
import httpx


class ErrorGitHub(Exception):
    pass


class GitHub:
    def __init__(self, token, cliente=None):
        self.http = cliente or httpx.Client(base_url="https://api.github.com", timeout=20)
        self._etags = {}  # (ruta, parámetros) -> (etag, datos): si GitHub dice "sin cambios" (304) se reutiliza, y no gasta cuota
        self.http.headers.update({"Authorization": f"Bearer {token}",
                                  "Accept": "application/vnd.github+json",
                                  "X-GitHub-Api-Version": "2022-11-28"})

    def _enviar(self, metodo, ruta, **datos):
        r = self.http.request(metodo, ruta, **datos)
        if r.status_code >= 400:
            try:
                mensaje = r.json().get("message", "")
            except ValueError:
                mensaje = ""
            raise ErrorGitHub(f"{r.status_code} {mensaje}".strip())
        return r

    def _pedir(self, metodo, ruta, **datos):
        r = self._enviar(metodo, ruta, **datos)
        return r.json() if r.content else {}

    def _leer(self, ruta, params, condicional):
        if not condicional:
            return self._pedir("GET", ruta, params=params)
        clave = (ruta, tuple(sorted(params.items())))
        previo = self._etags.get(clave)
        r = self._enviar("GET", ruta, params=params, headers={"If-None-Match": previo[0]} if previo else {})
        if r.status_code == 304 and previo:
            return previo[1]
        datos = r.json() if r.content else {}
        if r.headers.get("etag"):
            self._etags[clave] = (r.headers["etag"], datos)
        return datos

    def nombre_repo(self, repo_id):
        return self._pedir("GET", f"/repositories/{repo_id}")["full_name"]

    def issue(self, repo, n):
        return self._pedir("GET", f"/repos/{repo}/issues/{n}")

    def poner_etiqueta(self, repo, n, etiqueta):
        self._pedir("POST", f"/repos/{repo}/issues/{n}/labels", json={"labels": [etiqueta]})

    def quitar_etiqueta(self, repo, n, etiqueta):
        try:
            self._pedir("DELETE", f"/repos/{repo}/issues/{n}/labels/{etiqueta}")
        except ErrorGitHub as error:
            if not str(error).startswith("404"):  # 404: la etiqueta no estaba puesta
                raise

    def cerrar_issue(self, repo, n):
        self._pedir("PATCH", f"/repos/{repo}/issues/{n}", json={"state": "closed", "state_reason": "not_planned"})

    def comentar(self, repo, n, texto):
        self._pedir("POST", f"/repos/{repo}/issues/{n}/comments", json={"body": texto})

    def pr(self, repo, n):
        return self._pedir("GET", f"/repos/{repo}/pulls/{n}")

    def mergear(self, repo, n, sha):
        # GitHub rechaza el merge si la cabeza del PR ya no es `sha`.
        self._pedir("PUT", f"/repos/{repo}/pulls/{n}/merge", json={"sha": sha, "merge_method": "merge"})

    def _lista(self, ruta, params, paginas=3, condicional=False):
        salida = []
        for pagina in range(1, paginas + 1):
            r = self._leer(ruta, {**params, "per_page": 100, "page": pagina}, condicional)
            items = r.get("workflow_runs", []) if isinstance(r, dict) else r
            salida += items
            if len(items) < 100:
                break
        return salida

    def issues(self, repo):
        todas = self._lista(f"/repos/{repo}/issues", {"state": "all", "sort": "updated", "direction": "desc"},
                             condicional=True)
        return [i for i in todas if "pull_request" not in i]

    def comentarios(self, repo, n):
        return self._lista(f"/repos/{repo}/issues/{n}/comments", {}, 2)

    def prs(self, repo):
        return self._lista(f"/repos/{repo}/pulls", {"state": "all", "sort": "updated", "direction": "desc"}, condicional=True)

    def corridas(self, repo, **filtros):
        return self._lista(f"/repos/{repo}/actions/workflows/stork.yml/runs", filtros, 1, condicional=True)

    def id_repo(self, repo):
        return self._pedir("GET", f"/repos/{repo}")["id"]

    def crear_issue(self, repo, titulo, cuerpo, etiquetas):
        return self._pedir("POST", f"/repos/{repo}/issues", json={"title": titulo, "body": cuerpo, "labels": etiquetas})

    def issues_recientes(self, repo):
        return self._pedir("GET", f"/repos/{repo}/issues",
                           params={"state": "open", "sort": "created", "direction": "desc", "per_page": 10})

    def trabajos(self, repo, corrida):
        return self._pedir("GET", f"/repos/{repo}/actions/runs/{corrida}/jobs", params={"per_page": 100}).get("jobs", [])
