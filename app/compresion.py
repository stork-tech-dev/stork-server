"""Compresión gzip de las páginas, salvo cuando la URL trae datos.

Comprimir una página que lleva un secreto (el token de las acciones) y refleja texto que el atacante pone en la URL
permite adivinar el secreto midiendo el tamaño (BREACH). Sin datos en la URL no hay nada que el atacante controle.
"""
from starlette.middleware.gzip import GZipMiddleware


class GzipSinConsulta:
    def __init__(self, app, minimum_size=1024):
        self.app = app
        self.comprimida = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope, receive, send):
        con_datos = scope["type"] == "http" and scope.get("query_string")
        await (self.app if con_datos or scope["type"] != "http" else self.comprimida)(scope, receive, send)
