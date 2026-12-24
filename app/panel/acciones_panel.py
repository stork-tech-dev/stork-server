"""Las acciones del panel. Mergear y descartar solo mandan la confirmación a Telegram."""
from app.acciones import Rechazado, ejecutar
from app.botones import Accion, codificar


def pedir(tipo, repo, numero, sha, gh, tg, repos, usuario, hora):
    if tipo not in ("e", "r", "d", "m", "h", "s", "p", "q", "a", "f"):
        raise Rechazado("Acción desconocida")
    if repo.lower() not in repos:
        raise Rechazado("Repositorio no permitido")
    accion = Accion(tipo, gh.id_repo(repo), numero, sha)
    if tipo in ("e", "r", "h", "s", "p", "q", "a", "f"):
        return ejecutar(accion, gh, repos, hora).texto
    if tipo == "m":
        pedido = ejecutar(accion, gh, repos, hora)  # valida el PR y devuelve el teclado Sí / Cancelar
        tg.enviar(usuario, f"{pedido.texto} (pedido desde el panel)", pedido.botones)
    else:
        teclado = [[{"text": "Sí, descartar", "callback_data": codificar(Accion("d", accion.repo, numero))},
                    {"text": "Cancelar", "callback_data": codificar(Accion("n", accion.repo, numero))}]]
        tg.enviar(usuario, f"¿Descartar #{numero}? (pedido desde el panel)", teclado)
    return "Te mandamos la confirmación a Telegram. Solo se hace si tocás Sí allá."
