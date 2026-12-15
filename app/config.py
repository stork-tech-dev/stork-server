"""Configuración del servidor: todo viene de variables de entorno."""
import os
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    telegram_token: str
    usuario: int
    secreto: str
    github_token: str
    repos: frozenset
    url_publica: str


def desde_entorno(env=os.environ):
    def pedir(nombre):
        valor = (env.get(nombre) or "").strip()
        if not valor:
            raise ValueError(f"Falta {nombre}")
        return valor

    usuario = pedir("TELEGRAM_USER_ID")
    if not usuario.isdigit():
        raise ValueError("TELEGRAM_USER_ID tiene que ser un número")
    secreto = pedir("TELEGRAM_WEBHOOK_SECRET")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", secreto):
        raise ValueError("TELEGRAM_WEBHOOK_SECRET: de 32 a 256 letras, números, _ o -")
    repos = frozenset(r.strip().lower() for r in pedir("REPOS").split(",") if r.strip())
    if not repos or not all(re.fullmatch(r"[\w.-]+/[\w.-]+", r) for r in repos):
        raise ValueError("REPOS: lista de dueño/repo separada por comas")
    url = pedir("PUBLIC_URL").rstrip("/")
    if not url.startswith("https://"):
        raise ValueError("PUBLIC_URL tiene que ser https")
    return Config(pedir("TELEGRAM_BOT_TOKEN"), int(usuario), secreto, pedir("GITHUB_TOKEN"), repos, url)
