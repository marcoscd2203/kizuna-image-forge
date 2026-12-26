"""Lector de los registros de la PC y de la app, por Wi-Fi o internet, siempre con el código de vinculación.

La app manda lo suyo (pantallas, cambios de red, errores, cierres) a POST /api/registro/app; todo se lee con GET /api/registro.
Desde una terminal: python -m puente.registro app -n 100 [--buscar texto] [--desde "2026-12-26 03:00"] [--internet]
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from threading import Lock

FUENTES = {   # nombre fijo → archivo: nunca una ruta que llegue de afuera
    "app": ("App del celular", "app-movil.log"),
    "puente": ("Pedidos al puente", "puente.log"),
    "errores": ("Errores del programa", "errores.log"),
    "graves": ("Cierres del programa", "errores-graves.log"),
    "motor": ("Motor ComfyUI", "comfyui.log"),
    "entrenamiento": ("Último entrenamiento", None),
}
MAX_LINEAS = 2000
MAX_LECTURA = 2_000_000
MAX_ARCHIVO = 1_000_000
MAX_ENVIO = 200_000
_guardar = Lock()

SECRETOS = (
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[correo]"),
    (re.compile(r"[\w-]+(?:\.[\w-]+)*\.ts\.net", re.I), "[dirección]"),
    (re.compile(r"https://login\.tailscale\.com/\S+", re.I), "[enlace de Tailscale]"),
    (re.compile(r"\b(?:hf_|sk-|tskey-|gh[pousr]_|github_pat_|AIza)[\w-]{8,}"), "[clave]"),
    (re.compile(r"(?i)(authorization:\s*(?:bearer\s+)?|bearer\s+|x-studio-key[\"']?\s*[:=]\s*[\"']?"
                r"|(?:api[_-]?key|token|password|contraseña|secret|asn_sesion)[\"']?\s*[:=]\s*[\"']?)[^\s\"'&,;]{4,}"), r"\1[clave]"),
)


def limpiar(texto, codigo=""):
    """Sin claves, correos ni la dirección de internet: el registro se lee desde afuera."""
    if codigo and len(codigo) >= 4:
        texto = texto.replace(codigo, "[código]")
    for patron, cambio in SECRETOS:
        texto = patron.sub(cambio, texto)
    return texto


def archivo(carpeta, fuente):
    carpeta = Path(carpeta)
    if fuente == "entrenamiento":
        corridas = sorted((carpeta / "entrenamientos").glob("2*/registro.log"), key=lambda p: p.parent.name)
        return corridas[-1] if corridas else None
    return carpeta / FUENTES[fuente][1]


def _cola(ruta, tope):
    """El final del archivo, sin leerlo entero (el del motor pesa decenas de MB)."""
    try:
        with open(ruta, "rb") as file:
            largo = file.seek(0, os.SEEK_END)
            file.seek(max(0, largo - tope))
            datos = file.read(tope)
    except OSError:
        return []
    lineas = datos.decode("utf-8", "replace").replace("\r", "\n").split("\n")
    return [linea for linea in (lineas[1:] if largo > tope else lineas) if linea.strip()]


def lista(carpeta):
    salida = []
    for clave, (nombre, _) in FUENTES.items():
        ruta = archivo(carpeta, clave)
        try:
            datos = ruta.stat() if ruta else None
        except OSError:
            datos = None
        salida.append({"id": clave, "nombre": nombre, "bytes": datos.st_size if datos else 0,
                       "modificado": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(datos.st_mtime)) if datos else ""})
    return salida


def leer(carpeta, fuente, lineas=200, buscar="", desde="", codigo=""):
    if fuente not in FUENTES:
        raise ValueError("Registro desconocido: " + ", ".join(FUENTES))
    try:
        lineas = max(1, min(MAX_LINEAS, int(lineas)))
    except (TypeError, ValueError):
        lineas = 200
    ruta = archivo(carpeta, fuente)
    todas = _cola(ruta, MAX_LECTURA) if ruta else []
    if ruta and len(todas) < lineas or desde:
        todas = (_cola(ruta.with_suffix(".anterior.log"), MAX_LECTURA) if ruta else []) + todas
    if desde:
        todas = [linea for linea in todas if re.match(r"\d{4}-\d\d-\d\d", linea) and linea[:19] >= desde]
    todas = [limpiar(linea[:4000], codigo) for linea in todas]   # se busca en lo ya limpio: no sirve para adivinar claves
    if buscar:
        todas = [linea for linea in todas if buscar.casefold() in linea.casefold()]
    return todas[-lineas:]


def guardar_app(carpeta, datos):
    """Suma lo que manda la app. Devuelve cuántas líneas entraron."""
    texto = datos.get("texto")
    if not isinstance(texto, str) or len(texto) > MAX_ENVIO:
        raise ValueError("Registro inválido.")
    equipo = re.sub(r"[^\w .()-]", "", str(datos.get("equipo", "")))[:60].strip() or "celular"
    limpias = [re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", linea)[:4000] for linea in texto.split("\n") if linea.strip()]
    if not limpias:
        return 0
    ruta = archivo(carpeta, "app")
    with _guardar:
        if ruta.exists() and ruta.stat().st_size > MAX_ARCHIVO:
            ruta.replace(ruta.with_suffix(".anterior.log"))
        with open(ruta, "a", encoding="utf-8") as file:
            file.writelines(f"{linea} [{equipo}]\n" for linea in limpias)
    return len(limpias)


# Lectura desde una terminal ---------------------------------------------------------------------
def _datos():
    elegida = os.environ.get("KIF_DATOS")
    for carpeta in ([Path(elegida)] if elegida else [p / "datos" for p in Path(__file__).resolve().parents]):
        if (carpeta / "preferencias.ini").is_file():
            return carpeta
    return None


def _codigo():
    if os.environ.get("KIF_CODIGO"):
        return os.environ["KIF_CODIGO"]
    carpeta = _datos()
    seccion = ""
    for linea in (carpeta / "preferencias.ini").read_text(encoding="utf-8", errors="replace").splitlines() if carpeta else ():
        if linea.startswith("["):
            seccion = linea.strip("[] ")
        elif seccion == "movil" and linea.startswith("codigo="):
            return linea[7:].strip().strip('"')
    return ""


def _ip_publica(nombre):
    """Con Tailscale instalado, la PC traduce su dirección a la red privada, donde el Funnel no atiende: se le pregunta a
    un DNS público, como hace el celular."""
    from urllib.request import Request, urlopen
    with urlopen(Request(f"https://8.8.8.8/resolve?name={nombre}&type=A", headers={"accept": "application/dns-json"}), timeout=10) as r:
        return next((x["data"] for x in json.loads(r.read()).get("Answer", ()) if x.get("type") == 1), None)


def _pedir(base, ruta, codigo):
    import http.client
    import socket
    import ssl
    from urllib.error import HTTPError
    from urllib.parse import urlsplit
    partes = urlsplit(base)
    segura = partes.scheme == "https"
    puerto = partes.port or (443 if segura else 80)
    conexion = (http.client.HTTPSConnection if segura else http.client.HTTPConnection)(partes.hostname, puerto, timeout=25)
    if segura and partes.hostname.endswith(".ts.net"):
        ip = _ip_publica(partes.hostname)
        if ip:   # el certificado se comprueba igual, contra el nombre
            conexion.sock = ssl.create_default_context().wrap_socket(socket.create_connection((ip, puerto), 25),
                                                                     server_hostname=partes.hostname)
    try:
        conexion.request("GET", ruta, headers={"X-Studio-Key": codigo})
        respuesta = conexion.getresponse()
        datos = respuesta.read()
    finally:
        conexion.close()
    if respuesta.status != 200:
        raise HTTPError(ruta, respuesta.status, "", respuesta.headers, None)
    return json.loads(datos)


def main(argumentos=None):
    from urllib.parse import urlencode
    parser = argparse.ArgumentParser(description="Lee los registros de la PC y de la app por Wi-Fi o internet.")
    parser.add_argument("fuente", nargs="?", choices=list(FUENTES), help="sin nada: lista los registros")
    parser.add_argument("-n", "--lineas", type=int, default=100)
    parser.add_argument("--buscar", default="")
    parser.add_argument("--desde", default="", help="AAAA-MM-DD HH:MM")
    parser.add_argument("--url", default=os.environ.get("KIF_URL", "http://127.0.0.1:8870"), help="también KIF_URL")
    parser.add_argument("--internet", action="store_true", help="por la dirección de internet del puente")
    opciones = parser.parse_args(argumentos)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    codigo, base = _codigo(), opciones.url.rstrip("/")
    if not codigo:
        parser.exit(2, "Falta el código de vinculación (KIF_CODIGO).\n")
    try:
        if opciones.internet:
            base = ((_pedir(base, "/api/info", codigo).get("internet") or {}).get("url") or "").rstrip("/")
            if not base:
                parser.exit(2, "La conexión por internet no está activa.\n")
        if not opciones.fuente:
            for f in _pedir(base, "/api/registro", codigo)["fuentes"]:
                print(f"{f['id']:14} {f['bytes'] / 1024:9.0f} KB  {f['modificado']:19}  {f['nombre']}")
            return 0
        consulta = urlencode({"fuente": opciones.fuente, "lineas": opciones.lineas, "buscar": opciones.buscar,
                              "desde": opciones.desde})
        print("\n".join(_pedir(base, "/api/registro?" + consulta, codigo)["lineas"]))
        return 0
    except OSError as error:   # sin mostrar la dirección
        parser.exit(1, f"No se pudo leer: {getattr(error, 'code', '') or type(getattr(error, 'reason', error)).__name__}\n")


if __name__ == "__main__":
    raise SystemExit(main())
