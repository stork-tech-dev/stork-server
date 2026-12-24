"""Páginas y acciones del panel. Todo detrás de la contraseña."""
import re
from hmac import compare_digest
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app import nueva as nueva_tarea
from app.acciones import Rechazado
from app.github import ErrorGitHub
from app.panel import vistas
from app.panel.acciones_panel import pedir
from app.panel.sesion import verificar_clave
from app.telegram import ErrorTelegram

COOKIE = "stork_sesion"
CABECERAS = {"Content-Security-Policy": ("default-src 'none'; style-src 'self' https://fonts.googleapis.com; "
                                         "style-src-attr 'unsafe-inline'; font-src https://fonts.gstatic.com; img-src 'self' data:; form-action 'self'; "
                                         "base-uri 'none'; frame-ancestors 'none'"),
             "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin", "Cache-Control": "no-store",
             "X-Content-Type-Options": "nosniff"}


def _ip(request):
    cadena = request.headers.get("x-forwarded-for", "")
    return cadena.split(",")[-1].strip() or (request.client.host if request.client else "?")


async def _form(request):
    return {k: v[0] for k, v in parse_qs((await request.body()).decode(errors="replace")).items()}


def crear_panel(config, gh, tg, lector, sesiones, limitador, ahora):
    env = vistas.entorno()
    router = APIRouter()

    def pagina(plantilla, request, sesion, aviso="", refrescar=False, **ctx):
        html = env.get_template(plantilla).render(csrf=(sesion or {}).get("csrf", ""), aviso=aviso, aviso_github=lector.aviso,
                                                  refrescar=refrescar, **ctx)
        return HTMLResponse(html, headers=CABECERAS)

    def sesion_de(request):
        return sesiones.leer(request.cookies.get(COOKIE))

    def a_login():
        return RedirectResponse("/login", status_code=303)

    @router.get("/panel.css")
    def css(request: Request):
        estatico = vistas.css()
        cabeceras = {**CABECERAS, "Cache-Control": "public, max-age=31536000, immutable", "ETag": estatico["etag"],
                     "Vary": "Accept-Encoding"}  # la URL lleva la huella (?v=): si el CSS cambia, cambia la URL
        if request.headers.get("if-none-match") == estatico["etag"]:
            return Response(status_code=304, headers=cabeceras)
        if "gzip" in request.headers.get("accept-encoding", ""):
            return Response(estatico["gzip"], media_type="text/css", headers={**cabeceras, "Content-Encoding": "gzip"})
        return Response(estatico["cuerpo"], media_type="text/css", headers=cabeceras)

    @router.get("/login")
    def login(request: Request):
        return pagina("login.html", request, None, pagina="login")

    @router.post("/login")
    async def entrar(request: Request):
        ip = _ip(request)
        if limitador.bloqueado(ip):
            return HTMLResponse(env.get_template("login.html").render(pagina="login", csrf="", refrescar=False, aviso_github="",
                                                                       aviso="Demasiados intentos. Esperá 15 minutos."),
                                status_code=429, headers=CABECERAS)
        datos = await _form(request)
        if not verificar_clave(datos.get("clave", ""), config.panel_hash):
            limitador.fallo(ip)
            return pagina("login.html", request, None, aviso="Contraseña incorrecta.", pagina="login")
        limitador.exito(ip)
        cookie, _ = sesiones.crear()
        r = RedirectResponse("/", status_code=303)
        r.set_cookie(COOKIE, cookie, max_age=12 * 3600, httponly=True, secure=True, samesite="strict", path="/")
        return r

    @router.post("/salir")
    async def salir(request: Request):
        s = sesion_de(request)
        datos = await _form(request)
        r = a_login()
        if s and compare_digest(datos.get("csrf", ""), s["csrf"]):
            r.delete_cookie(COOKIE, path="/")
        return r

    def protegida(ruta, plantilla, contexto, refrescar=False, pagina_clave=None):
        @router.get(ruta, name=plantilla)
        def ver(request: Request):
            s = sesion_de(request)
            if not s:
                return a_login()
            ctx = contexto(request, {})
            if ctx is None:
                return HTMLResponse("No existe esa tarea.", status_code=404, headers=CABECERAS)
            return pagina(plantilla, request, s, aviso=request.query_params.get("aviso", "")[:200],
                          refrescar=refrescar and bool(ctx.get("en_curso")), pagina=pagina_clave, **ctx)
        return ver

    planta = lambda r, kw: vistas.ctx_planta(lector, r.query_params.get("repo", ""), ahora().strftime("%Y-%m-%d"))
    protegida("/", "inicio.html", lambda r, kw: vistas.ctx_inicio(lector, ahora().strftime("%Y-%m-%d")), True, "inicio")
    protegida("/planta", "planta.html", planta, True, "planta")

    @router.get("/tareas")
    def tareas(request: Request):
        if not sesion_de(request):
            return a_login()
        consulta = request.url.query
        return RedirectResponse(f"/planta?{consulta}" if consulta else "/planta", status_code=303)
    protegida("/proyectos", "proyectos.html", lambda r, kw: vistas.ctx_proyectos(lector), False, "proyectos")
    protegida("/consumo", "consumo.html", lambda r, kw: vistas.ctx_consumo(lector), False, "consumo")
    protegida("/fabrica", "fabrica.html", lambda r, kw: {}, False, "fabrica")

    @router.get("/tarea/{dueno}/{repo}/{numero}")
    def tarea(request: Request, dueno: str, repo: str, numero: int):
        s = sesion_de(request)
        if not s:
            return a_login()
        ctx = vistas.ctx_tarea(lector, f"{dueno}/{repo}", numero)
        if not ctx:
            return HTMLResponse("No existe esa tarea.", status_code=404, headers=CABECERAS)
        return pagina("tarea.html", request, s, aviso=request.query_params.get("aviso", "")[:200], pagina="planta", **ctx)

    @router.get("/proyecto/{dueno}/{repo}")
    def proyecto(request: Request, dueno: str, repo: str):
        s = sesion_de(request)
        if not s:
            return a_login()
        mes = request.query_params.get("mes", "")
        if mes and not re.fullmatch(r"\d{4}-\d{2}", mes):
            mes = ""
        return pagina("proyecto.html", request, s, pagina="proyectos", **vistas.ctx_proyecto(lector, f"{dueno}/{repo}", mes))

    def formulario(sesion, aviso="", valores=None):
        html = env.get_template("nueva.html").render(csrf=sesion["csrf"], aviso=aviso, aviso_github=lector.aviso, refrescar=False,
                                                     pagina="planta", valores=valores or {}, **vistas.ctx_nueva(lector))
        return HTMLResponse(html, headers=CABECERAS)

    @router.get("/tareas/nueva")
    def nueva_pagina(request: Request):
        s = sesion_de(request)
        return formulario(s) if s else a_login()

    @router.post("/tareas/nueva")
    async def nueva_crear(request: Request):
        s = sesion_de(request)
        if not s:
            return a_login()
        datos = await _form(request)
        if not compare_digest(datos.get("csrf", ""), s["csrf"]):
            return HTMLResponse("Token inválido.", status_code=403, headers=CABECERAS)
        modo = datos.get("modo", "Q") if datos.get("accion") == "ejecutar" else "E"
        try:
            issue, creada = nueva_tarea.crear_tarea(gh, config, datos.get("repo", ""), datos.get("titulo", ""),
                                                    datos.get("descripcion", ""), datos.get("criterios", ""), modo, "el panel")
        except (Rechazado, ValueError) as error:
            return formulario(s, str(error), datos)
        except ErrorGitHub as error:
            return formulario(s, f"No se pudo crear: {error}", datos)
        lector.invalidar()
        aviso = (f"Tarea #{issue['number']} creada {nueva_tarea.NOMBRES[modo]}." if creada
                 else f"Ya existía la #{issue['number']}: no se creó otra.")
        return RedirectResponse(f"/planta?aviso={quote(aviso)}", status_code=303)

    @router.post("/accion")
    async def accion(request: Request):
        s = sesion_de(request)
        if not s:
            return a_login()
        datos = await _form(request)
        if not compare_digest(datos.get("csrf", ""), s["csrf"]):
            return HTMLResponse("Token inválido.", status_code=403, headers=CABECERAS)
        try:
            aviso = pedir(datos.get("accion", ""), datos.get("repo", ""), int(datos.get("numero", "0")), datos.get("sha", ""),
                          gh, tg, config.repos, config.usuario, ahora().strftime("%H:%M"))
        except (Rechazado, ValueError) as error:
            aviso = str(error)
        except (ErrorGitHub, ErrorTelegram) as error:
            aviso = f"No se pudo: {error}"
        lector.invalidar()
        destino = request.headers.get("referer", "")
        base = "/" + destino.split("/", 3)[3] if destino.startswith("https://") and destino.count("/") >= 3 else "/"
        base = base.split("?")[0]
        if base.startswith("//") or not re.fullmatch(r"/[A-Za-z0-9_./-]*", base):
            base = "/"  # solo se vuelve a una página del propio panel
        return RedirectResponse(f"{base}?aviso={quote(aviso)}", status_code=303)

    return router
