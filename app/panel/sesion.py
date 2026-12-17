"""Contraseña con scrypt, cookie de sesión firmada y límite de intentos."""
import base64
import getpass
import hashlib
import hmac
import json
import os
import secrets


def _scrypt(clave, sal):
    return hashlib.scrypt(clave.encode(), salt=sal, n=2 ** 14, r=8, p=1, dklen=32)


def hash_clave(clave):
    sal = os.urandom(16)
    return "scrypt$" + base64.b64encode(sal).decode() + "$" + base64.b64encode(_scrypt(clave, sal)).decode()


def verificar_clave(clave, guardado):
    try:
        marca, sal, esperado = guardado.split("$")
        if marca != "scrypt":
            return False
        return hmac.compare_digest(_scrypt(clave, base64.b64decode(sal, validate=True)),
                                   base64.b64decode(esperado, validate=True))
    except (ValueError, TypeError):
        return False


class Sesiones:
    def __init__(self, secreto, ahora, duracion=12 * 3600):
        self._clave, self._ahora, self._duracion = secreto.encode(), ahora, duracion

    def _firma(self, cuerpo):
        return hmac.new(self._clave, cuerpo.encode(), hashlib.sha256).hexdigest()

    def crear(self):
        csrf = secrets.token_urlsafe(16)
        cuerpo = base64.urlsafe_b64encode(json.dumps({"exp": int(self._ahora() + self._duracion), "csrf": csrf}).encode()).decode()
        return f"{cuerpo}.{self._firma(cuerpo)}", csrf

    def leer(self, cookie):
        try:
            cuerpo, firma = (cookie or "").rsplit(".", 1)
            if not hmac.compare_digest(firma, self._firma(cuerpo)):
                return None
            datos = json.loads(base64.urlsafe_b64decode(cuerpo))
        except (ValueError, TypeError):
            return None
        return datos if datos.get("exp", 0) > self._ahora() else None


class Limitador:
    def __init__(self, ahora, maximo=5, bloqueo=900):
        self._ahora, self._maximo, self._bloqueo, self._fallos = ahora, maximo, bloqueo, {}

    def _recientes(self, ip):
        limite = self._ahora() - self._bloqueo
        self._fallos[ip] = [t for t in self._fallos.get(ip, []) if t > limite]
        return self._fallos[ip]

    def intentos(self, ip):
        return len(self._recientes(ip))

    def bloqueado(self, ip):
        return self.intentos(ip) >= self._maximo

    def fallo(self, ip):
        self._recientes(ip).append(self._ahora())

    def exito(self, ip):
        self._fallos.pop(ip, None)


if __name__ == "__main__":
    print(hash_clave(getpass.getpass("Contraseña del panel: ")))
