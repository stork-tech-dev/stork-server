"""callback_data de los botones de Telegram: 64 bytes como máximo."""
import re
from dataclasses import dataclass

TIPOS = {"e": "ejecutar", "d": "descartar", "r": "reintentar", "m": "mergear",
         "M": "confirmar el merge", "x": "cancelar", "n": "cancelar sin más",
         "q": "que Stork decida cómo ejecutarla", "Q": "crear y que Stork decida",
         "H": "crear con Haiku", "S": "crear con Sonnet", "P": "crear y planificar", "E": "crear sin ejecutar",
         "h": "ejecutar con Haiku", "s": "ejecutar con Sonnet", "p": "planificar",
         "a": "aprobar la ficha", "f": "pedir otra ficha"}


@dataclass(frozen=True)
class Accion:
    tipo: str
    repo: int      # id numérico del repositorio
    numero: int    # issue o PR
    sha: str = ""  # primeros 7 caracteres del commit del PR


def codificar(accion):
    texto = f"{accion.tipo}:{accion.repo}:{accion.numero}:{accion.sha}"
    if len(texto.encode()) > 64:
        raise ValueError("callback_data demasiado largo")
    return texto


def decodificar(texto):
    partes = str(texto).split(":")
    if len(partes) != 4:
        raise ValueError("botón inválido")
    tipo, repo, numero, sha = partes
    if (tipo not in TIPOS or not repo.isdigit() or not numero.isdigit() or int(numero) < 1
            or not re.fullmatch(r"[0-9a-f]{0,7}", sha)):
        raise ValueError("botón inválido")
    return Accion(tipo, int(repo), int(numero), sha)
