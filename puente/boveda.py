"""Las claves del usuario (Gemini, Civitai) en una copia cifrada que el programa abre solo.

Pedido del 28-12-2026: «que el programa la desencripte por su cuenta sin necesidad de nada externo». La bóveda es
«datos/secretos.kif»: va en el respaldo privado y en otra PC devuelve las claves que falten. Cifra Windows (AES-256-GCM de
bcrypt.dll): si alguien la modifica o la clave no es, no se abre. La clave de recuperación nunca va en la bóveda ni en
GitHub: el programa la busca en las unidades («Respaldo Kizuna Image Forge») y, si se escribe una vez en Ajustes, la
recuerda atada a esta cuenta de Windows. Sin bóveda creada, este módulo no hace nada.
"""
import base64
import ctypes
import hashlib
import json
import os
import re
import string
import sys
from pathlib import Path

ARCHIVO = "secretos.kif"
RECORDADA = "boveda.llave"
RECUPERACION = Path("Respaldo Kizuna Image Forge/clave-de-recuperacion/clave-de-recuperacion.txt")
VUELTAS = 600_000
CIVITAI = re.compile(r"(?ms)^\[civitai\]\s*?$.*?^(clave=[^\r\n]+)")
_derivadas, _vista = {}, {}


class BovedaError(Exception):
    pass


class _Auth(ctypes.Structure):   # BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO
    _fields_ = [("cbSize", ctypes.c_ulong), ("version", ctypes.c_ulong), ("nonce", ctypes.c_void_p), ("cbNonce", ctypes.c_ulong),
                ("auth", ctypes.c_void_p), ("cbAuth", ctypes.c_ulong), ("tag", ctypes.c_void_p), ("cbTag", ctypes.c_ulong),
                ("mac", ctypes.c_void_p), ("cbMac", ctypes.c_ulong), ("cbAAD", ctypes.c_ulong),
                ("cbData", ctypes.c_ulonglong), ("flags", ctypes.c_ulong)]


def _gcm(clave, nonce, datos, tag=None):
    """AES-256-GCM. Sin tag cifra y devuelve (cifrado, tag); con tag descifra o levanta BovedaError."""
    if sys.platform != "win32":
        raise BovedaError("La bóveda de claves usa el cifrado de Windows.")
    b = ctypes.WinDLL("bcrypt")
    for nombre in ("BCryptOpenAlgorithmProvider", "BCryptSetProperty", "BCryptGenerateSymmetricKey", "BCryptEncrypt",
                   "BCryptDecrypt"):
        getattr(b, nombre).restype = ctypes.c_ulong
    alg, llave, hecho = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_ulong()
    if b.BCryptOpenAlgorithmProvider(ctypes.byref(alg), ctypes.c_wchar_p("AES"), None, 0):
        raise BovedaError("Windows no dejó usar su cifrado.")
    try:
        modo = ctypes.create_unicode_buffer("ChainingModeGCM")
        if b.BCryptSetProperty(alg, ctypes.c_wchar_p("ChainingMode"), modo, ctypes.sizeof(modo), 0) \
                or b.BCryptGenerateSymmetricKey(alg, ctypes.byref(llave), None, 0, clave, len(clave), 0):
            raise BovedaError("Windows no dejó usar su cifrado.")
        n, t = ctypes.create_string_buffer(nonce, len(nonce)), ctypes.create_string_buffer(tag or bytes(16), 16)
        info = _Auth(cbSize=ctypes.sizeof(_Auth), version=1, nonce=ctypes.addressof(n), cbNonce=len(nonce),
                     tag=ctypes.addressof(t), cbTag=16)
        salida = ctypes.create_string_buffer(max(1, len(datos)))
        funcion = b.BCryptDecrypt if tag else b.BCryptEncrypt
        if funcion(llave, datos, len(datos), ctypes.byref(info), None, 0, salida, len(datos), ctypes.byref(hecho), 0):
            raise BovedaError("Esa clave de recuperación no abre la bóveda, o el archivo está dañado.")
        return salida.raw[:hecho.value] if tag else (salida.raw[:hecho.value], t.raw)
    finally:
        if llave:
            b.BCryptDestroyKey(llave)
        b.BCryptCloseAlgorithmProvider(alg, 0)


def _derivar(secreto, sal):
    if (secreto, sal) not in _derivadas:
        _derivadas[(secreto, sal)] = hashlib.pbkdf2_hmac("sha256", secreto.encode(), sal, VUELTAS)
    return _derivadas[(secreto, sal)]


def cifrar(claves, secreto):
    sal, nonce = os.urandom(16), os.urandom(12)
    cifrado, tag = _gcm(_derivar(secreto, sal), nonce, json.dumps(claves, ensure_ascii=False).encode())
    return json.dumps({"v": 1, **{k: base64.b64encode(x).decode() for k, x in
                                  (("sal", sal), ("nonce", nonce), ("tag", tag), ("datos", cifrado))}}, indent=1)


def abrir(texto, secreto):
    try:
        sal, nonce, tag, datos = (base64.b64decode(json.loads(texto)[k], validate=True) for k in ("sal", "nonce", "tag", "datos"))
    except (ValueError, KeyError, TypeError) as error:
        raise BovedaError("La bóveda de claves está dañada.") from error
    if len(tag) != 16:
        raise BovedaError("La bóveda de claves está dañada.")
    return json.loads(_gcm(_derivar(secreto, sal), nonce, datos, tag))


def _dpapi(crudo, proteger):
    """Cifra o descifra con la cuenta de Windows: el archivo copiado a otra PC no sirve."""
    class Blob(ctypes.Structure):
        _fields_ = [("n", ctypes.c_ulong), ("p", ctypes.c_void_p)]
    origen = ctypes.create_string_buffer(crudo, len(crudo))
    entra, sale = Blob(len(crudo), ctypes.addressof(origen)), Blob()
    c = ctypes.WinDLL("crypt32")
    funcion = c.CryptProtectData if proteger else c.CryptUnprotectData
    if not funcion(ctypes.byref(entra), None, None, None, None, 1, ctypes.byref(sale)):   # 1: sin ventanas
        raise BovedaError("Windows no pudo proteger la clave.")
    try:
        return ctypes.string_at(sale.p, sale.n)
    finally:
        libre = ctypes.WinDLL("kernel32").LocalFree
        libre.argtypes = [ctypes.c_void_p]
        libre(sale.p)


def _unidades():
    return [Path(f"{letra}:/") for letra in string.ascii_uppercase[2:] if os.path.isdir(f"{letra}:/")]


def secretos_posibles(datos):
    """Las claves de recuperación a mano: la recordada en esta PC y las de las unidades."""
    lista = []
    try:
        lista.append(_dpapi((Path(datos) / RECORDADA).read_bytes(), False).decode())
    except (OSError, BovedaError, ValueError):
        pass
    for unidad in _unidades():
        try:
            lista.append((unidad / RECUPERACION).read_text(encoding="utf-8-sig").strip())
        except (OSError, ValueError):
            continue
    return [s for s in dict.fromkeys(lista) if s]


def _leer(datos):
    """Las claves que hoy usa el programa: {"gemini.json": texto, "civitai": «clave=…»}."""
    claves = {}
    try:
        texto = (Path(datos) / "gemini.json").read_text(encoding="utf-8-sig")
        if json.loads(texto).get("clave"):
            claves["gemini.json"] = texto
    except (OSError, ValueError, AttributeError):
        pass
    try:
        hallada = CIVITAI.search((Path(datos) / "preferencias.ini").read_text(encoding="utf-8"))
        if hallada:
            claves["civitai"] = hallada.group(1).strip()
    except (OSError, ValueError):
        pass
    return claves


def _escribir(ruta, texto):
    temporal = ruta.with_name(ruta.name + ".tmp")
    temporal.write_text(texto, encoding="utf-8", newline="")
    temporal.replace(ruta)


def _devolver(datos, claves):
    """Repone solo lo que falta por completo: una clave borrada a propósito deja su archivo y no vuelve."""
    hecho, gemini, ini = [], Path(datos) / "gemini.json", Path(datos) / "preferencias.ini"
    if claves.get("gemini.json") and not gemini.exists():
        _escribir(gemini, claves["gemini.json"])
        hecho.append("La clave de Gemini faltaba: se recuperó de la copia cifrada")
    if claves.get("civitai"):
        texto = ini.read_bytes().decode("utf-8") if ini.exists() else ""
        if "[civitai]" not in texto:
            _escribir(ini, texto + ("\n" if texto and not texto.endswith("\n") else "") + f"\n[civitai]\n{claves['civitai']}\n")
            hecho.append("La clave de Civitai faltaba: se recuperó de la copia cifrada")
    return hecho


def crear(datos, secreto):
    """Guarda las claves de hoy en la bóveda y recuerda la clave de recuperación en esta PC."""
    _escribir(Path(datos) / ARCHIVO, cifrar(_leer(datos), secreto))
    (Path(datos) / RECORDADA).write_bytes(_dpapi(secreto.encode(), True))


def recuperar(datos, secreto):
    """Con la clave escrita en Ajustes: abre la bóveda, repone lo que falta y no la vuelve a pedir en esta PC."""
    secreto = secreto.strip()
    hecho = _devolver(datos, abrir((Path(datos) / ARCHIVO).read_text(encoding="utf-8"), secreto))
    (Path(datos) / RECORDADA).write_bytes(_dpapi(secreto.encode(), True))
    return hecho


def reponer(datos, texto, claves, secreto=""):
    """Restaurar a pedido: deja en uso las claves de la copia, también si hoy hay otra. Los demás ajustes no se tocan."""
    hecho, ruta = _devolver(datos, claves), Path(datos) / "gemini.json"
    if claves.get("gemini.json"):
        guardada = json.loads(claves["gemini.json"])
        try:
            actual = json.loads(ruta.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            actual = {}
        if not isinstance(actual, dict):
            actual = {}
        if actual.get("clave") != guardada["clave"]:
            _escribir(ruta, json.dumps({**guardada, **actual, "clave": guardada["clave"], "activo": True},
                                       ensure_ascii=False, indent=1))
            hecho.append("La clave de Gemini volvió a ser la de la copia")
    if not (Path(datos) / ARCHIVO).is_file():
        _escribir(Path(datos) / ARCHIVO, texto)
    if secreto:
        (Path(datos) / RECORDADA).write_bytes(_dpapi(secreto.encode(), True))
    return [h.rstrip(".") + "." for h in hecho]


def _marca(datos):
    def una(nombre):
        try:
            estado = (Path(datos) / nombre).stat()
            return estado.st_mtime_ns, estado.st_size
        except OSError:
            return None
    return tuple(map(una, (ARCHIVO, RECORDADA, "gemini.json", "preferencias.ini")))


def pide_clave(datos):
    """¿Hay bóveda y esta PC no tiene cómo abrirla?"""
    return (Path(datos) / ARCHIVO).is_file() and not secretos_posibles(datos)


def revisar(datos):
    """Repone las claves que falten y pone la bóveda al día si alguna cambió. Devuelve lo que hizo."""
    ruta = Path(datos) / ARCHIVO
    if not ruta.is_file() or _vista.get(str(datos)) == _marca(datos):
        return []
    hecho = []
    for secreto in secretos_posibles(datos):
        try:
            guardadas = abrir(ruta.read_text(encoding="utf-8"), secreto)
        except (BovedaError, ValueError):
            continue
        hecho = _devolver(datos, guardadas)
        ahora = _leer(datos)
        if ahora != guardadas:
            _escribir(ruta, cifrar(ahora, secreto))
        break
    _vista[str(datos)] = _marca(datos)
    return hecho
