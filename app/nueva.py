"""Crear tareas: valida el pedido, arma el issue y lo crea con la etiqueta que arranca (o no) el motor."""
import re
from datetime import datetime, timedelta, timezone

from app.acciones import Rechazado, Resultado
from app.botones import Accion, codificar

ETIQUETAS = {"Q": "ficha", "H": "dev", "S": "dev:sonnet", "P": "plan", "E": "espera"}
NOMBRES = {"Q": "para que Stork decida cómo ejecutarla", "H": "con Haiku", "S": "con Sonnet", "P": "para que la planifique el arquitecto", "E": "sin ejecutar"}
CREAR = frozenset(ETIQUETAS)
MIN_TITULO, MAX_TITULO, MAX_DESCRIPCION, MAX_TELEGRAM = 5, 90, 5000, 3000
MAX_CRITERIOS, MAX_CRITERIO = 20, 200
AYUDA = "Escribí /tarea y el título; en las líneas siguientes, qué hay que hacer."
FORMATO = re.compile(r"Nueva tarea en (\S+)\n\nTítulo: ([^\n]+)\n\n(.*)\n\nHoy van [^\n]*", re.S)
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def limpiar(texto):
    return CONTROL.sub("", (texto or "").replace("\r\n", "\n").replace("\r", "\n")).strip()


def validar(titulo, descripcion, criterios):
    titulo = " ".join(limpiar(titulo).split())
    if not MIN_TITULO <= len(titulo) <= MAX_TITULO:
        raise ValueError(f"El título tiene que tener entre {MIN_TITULO} y {MAX_TITULO} caracteres (tiene {len(titulo)}).")
    descripcion = limpiar(descripcion) or titulo
    if len(descripcion) > MAX_DESCRIPCION:
        raise ValueError(f"La descripción puede tener hasta {MAX_DESCRIPCION} caracteres (tiene {len(descripcion)}).")
    lista = [linea.strip() for linea in limpiar(criterios).split("\n")]
    lista = [linea.lstrip("-* ").strip() for linea in lista if linea.lstrip("-* ").strip()]
    if len(lista) > MAX_CRITERIOS:
        raise ValueError(f"Puede haber hasta {MAX_CRITERIOS} criterios (hay {len(lista)}).")
    if any(len(c) > MAX_CRITERIO for c in lista):
        raise ValueError(f"Cada criterio puede tener hasta {MAX_CRITERIO} caracteres.")
    return titulo, descripcion, lista


def cuerpo(descripcion, criterios, origen):
    partes = [descripcion]
    if criterios:
        partes.append("## Criterios de aceptación\n" + "\n".join(f"- {c}" for c in criterios))
    partes.append(f"_Creada desde {origen}._")
    return "\n\n".join(partes)


def corridas_hoy(gh, repo):
    hoy = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return sum(1 for r in gh.corridas(repo, created=f">={hoy}") if r.get("conclusion") != "skipped")


def _duplicada(gh, repo, titulo):
    limite = datetime.now(timezone.utc) - timedelta(seconds=120)
    for issue in gh.issues_recientes(repo):
        if "pull_request" in issue or issue.get("title") != titulo:
            continue
        if datetime.fromisoformat(issue["created_at"].replace("Z", "+00:00")) >= limite:
            return issue
    return None


def crear_tarea(gh, config, repo, titulo, descripcion, criterios, modo, origen):
    """Devuelve (issue, creada). `creada` es False si ya había una igual de hace menos de 2 minutos."""
    if repo.lower() not in config.repos:
        raise Rechazado("Repositorio no permitido")
    if modo not in ETIQUETAS:
        raise Rechazado("Modo desconocido")
    titulo, descripcion, lista = validar(titulo, descripcion, criterios)
    if modo != "E" and corridas_hoy(gh, repo) >= config.max_por_dia:
        raise Rechazado(f"Ya se usaron las {config.max_por_dia} corridas de hoy: creala sin ejecutar y ejecutala mañana.")
    previa = _duplicada(gh, repo, titulo)
    if previa:
        return previa, False
    return gh.crear_issue(repo, titulo, cuerpo(descripcion, lista, origen), [ETIQUETAS[modo]]), True


def parsear_comando(texto):
    m = re.fullmatch(r"/tarea(?:@\w+)?(?:\s+(.*))?", (texto or "").strip(), re.S)
    resto = limpiar(m.group(1)) if m else ""
    if not resto:
        raise Rechazado(AYUDA)
    primera, _, descripcion = resto.partition("\n")
    return primera.strip(), descripcion.strip()


def elegir_repo(repos, primera):
    if len(repos) == 1:
        return next(iter(repos)), primera
    palabra, _, resto = primera.partition(" ")
    for repo in sorted(repos):
        if repo.split("/", 1)[1] == palabra.lower():
            return repo, resto.strip()
    raise Rechazado("Hay varios proyectos: empezá con el nombre, por ejemplo /tarea gestion-base Título")


def vista_previa(texto, config, gh):
    primera, descripcion = parsear_comando(texto)
    repo, titulo = elegir_repo(config.repos, primera)
    titulo, descripcion, _ = validar(titulo, descripcion, "")
    if len(descripcion) > MAX_TELEGRAM:
        raise Rechazado(f"Es muy largo para Telegram (hasta {MAX_TELEGRAM} caracteres): cargala desde el panel.")
    usadas, tope, repo_id = corridas_hoy(gh, repo), config.max_por_dia, gh.id_repo(repo)

    def boton(nombre, tipo):
        return {"text": nombre, "callback_data": codificar(Accion(tipo, repo_id, 1))}

    filas = []
    if usadas < tope:
        nota = f"Hoy van {usadas} de {tope} corridas."
        filas += [[boton("Que Stork decida", "Q")],
                  [boton("Ejecutar (Haiku)", "H"), boton("Ejecutar (Sonnet)", "S")],
                  [boton("Que lo planifique el arquitecto", "P")]]
    else:
        nota = f"Hoy van {usadas} de {tope} corridas: ya no entran más, solo podés crearla sin ejecutar."
    filas.append([boton("Crear sin ejecutar", "E"), boton("Cancelar", "n")])
    return f"Nueva tarea en {repo}\n\nTítulo: {titulo}\n\n{descripcion}\n\n{nota}", filas


def leer_vista_previa(texto):
    m = FORMATO.fullmatch(texto or "")
    return {"repo": m.group(1), "titulo": m.group(2), "descripcion": m.group(3)} if m else None


def crear_desde_boton(accion, texto_mensaje, gh, config):
    repo = gh.nombre_repo(accion.repo).lower()
    if repo not in config.repos:
        raise Rechazado("Repositorio no permitido")
    datos = leer_vista_previa(texto_mensaje)
    if not datos:
        raise Rechazado("No pude leer la tarea del mensaje: mandala de nuevo con /tarea")
    if datos["repo"].lower() != repo:
        raise Rechazado("El mensaje no coincide con el botón")
    issue, creada = crear_tarea(gh, config, repo, datos["titulo"], datos["descripcion"], "", accion.tipo, "Telegram")
    if not creada:
        return Resultado(f"Ya existía la #{issue['number']}: no creo otra", [])
    return Resultado(f"#{issue['number']} creada {NOMBRES[accion.tipo]}: {datos['titulo']}",
                     [[{"text": "Ver", "url": issue["html_url"]}]])
