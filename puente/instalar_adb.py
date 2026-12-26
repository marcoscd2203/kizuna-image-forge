"""Instala la APK en un teléfono por la depuración inalámbrica de Android, sin tocarlo.

Es opcional y se activa en la app: los Xiaomi, Redmi y POCO rechazan que una app se actualice sola. La PC solo instala
en el teléfono que lo pide (su propia IP, dentro de la red local) y solo la APK que ella misma publica.
"""
import ipaddress
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from threading import Lock, Thread

PAQUETE = "studio.nuevo"
PUERTO = "5048"   # servidor propio: no toca el ADB que el usuario tenga abierto (5037)
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MENSAJES = (
    ("USER_RESTRICTED", "El teléfono no deja instalar por depuración: activá «Instalar vía USB» en Opciones de desarrollador."),
    ("UPDATE_INCOMPATIBLE", "La app instalada tiene otra firma: hay que instalarla a mano."),
    ("INSUFFICIENT_STORAGE", "El teléfono no tiene espacio libre."),
    ("VERSION_DOWNGRADE", "El teléfono ya tiene una versión más nueva."),
)


class ErrorAdb(Exception):
    pass


def buscar_adb():
    carpetas = [os.getenv(n) for n in ("ANDROID_HOME", "ANDROID_SDK_ROOT")]
    carpetas += [Path(os.getenv("LOCALAPPDATA", "")) / "Android/Sdk", "D:/Android/Sdk", "C:/Android/Sdk", "F:/Herramientas/android-sdk"]
    for carpeta in filter(None, carpetas):
        adb = Path(carpeta) / "platform-tools" / "adb.exe"
        if adb.is_file():
            return str(adb)
    return shutil.which("adb")


def ip_de_la_red(texto):
    """La IP si es de la red local; un pedido por internet o desde la propia PC no sirve para instalar."""
    try:
        ip = ipaddress.ip_address(texto)
    except ValueError:
        return None
    return str(ip) if ip.version == 4 and ip.is_private and not ip.is_loopback and not ip.is_link_local else None


def puerto_de(servicios, ip, tipo):
    """Puerto que el teléfono anuncia: cambia cada vez que se prende la depuración inalámbrica."""
    hallado = re.findall(rf"_adb-tls-{tipo}\._tcp\.?\s+{re.escape(ip)}:(\d+)", servicios)
    return hallado[-1] if hallado else None


def motivo(salida):
    for clave, mensaje in MENSAJES:
        if clave in salida:
            return mensaje
    fallo = re.search(r"INSTALL_[A-Z_]+", salida)
    return f"El teléfono rechazó la instalación ({fallo[0] if fallo else 'sin detalle'})."


class InstaladorAdb:
    def __init__(self, adb=None, correr=None, espera=12):
        self.adb = adb
        self.correr = correr or self._correr
        self.espera = espera
        self.uno = Lock()      # un teléfono por vez: comparten el servidor de ADB
        self.guard = Lock()
        self.estados = {}

    def _correr(self, *args, limite=20):
        self.adb = self.adb or buscar_adb()
        if not self.adb:
            raise ErrorAdb("La PC no tiene ADB (las herramientas de Android).")
        try:
            r = subprocess.run([self.adb, "-P", PUERTO, *args], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=limite, stdin=subprocess.DEVNULL, creationflags=SIN_VENTANA)
        except subprocess.TimeoutExpired as error:
            raise ErrorAdb("El teléfono no contestó a tiempo.") from error
        except OSError as error:
            raise ErrorAdb("No se pudo abrir ADB en la PC.") from error
        return (r.stdout or "") + (r.stderr or "")

    def _puerto(self, ip, tipo):
        limite = time.monotonic() + self.espera
        while True:
            puerto = puerto_de(self.correr("mdns", "services"), ip, tipo)
            if puerto or time.monotonic() > limite:
                return puerto
            time.sleep(1)

    def _cerrar(self):
        try:
            self.correr("kill-server")
        except ErrorAdb:
            pass

    def vincular(self, ip, codigo):
        """Con el código de seis números que muestra el teléfono. El código no se guarda ni se registra."""
        if not re.fullmatch(r"\d{6}", str(codigo or "")):
            raise ErrorAdb("El código tiene seis números.")
        with self.uno:
            try:
                puerto = self._puerto(ip, "pairing")
                if not puerto:
                    raise ErrorAdb("No encontré el teléfono: dejá abierta la ventana del código y usá la misma Wi-Fi que la PC.")
                if "Successfully paired" not in self.correr("pair", f"{ip}:{puerto}", str(codigo)):
                    raise ErrorAdb("El teléfono no aceptó el código: abrí la ventana de nuevo y usá el nuevo.")
            finally:
                self._cerrar()

    def instalar(self, ip, apk):
        with self.uno:
            destino = None
            try:
                puerto = self._puerto(ip, "connect")
                if not puerto:
                    raise ErrorAdb("La depuración inalámbrica del teléfono está apagada.")
                if "connected to" not in self.correr("connect", f"{ip}:{puerto}"):
                    raise ErrorAdb("El teléfono no está vinculado con la PC: vinculalo otra vez.")
                destino = f"{ip}:{puerto}"
                if "package:" not in self.correr("-s", destino, "shell", "pm", "path", PAQUETE):
                    raise ErrorAdb("Ese teléfono no tiene la app instalada.")
                salida = self.correr("-s", destino, "install", "-r", str(apk), limite=90)
                if "Success" not in salida:
                    raise ErrorAdb(motivo(salida))
            finally:
                if destino:
                    try:
                        self.correr("disconnect", destino)
                    except ErrorAdb:
                        pass
                self._cerrar()

    def estado(self, ip):
        with self.guard:
            return dict(self.estados.get(ip) or {"estado": "libre", "mensaje": ""})

    def empezar(self, ip, apk):
        """En segundo plano: al instalarse, Android cierra la app que hizo el pedido."""
        with self.guard:
            if (self.estados.get(ip) or {}).get("estado") == "instalando":
                return
            self.estados[ip] = {"estado": "instalando", "mensaje": ""}

        def tarea():
            final = {"estado": "listo", "mensaje": ""}
            try:
                self.instalar(ip, apk)
            except ErrorAdb as error:
                final = {"estado": "error", "mensaje": str(error)}
            except Exception:
                final = {"estado": "error", "mensaje": "Falló la instalación desde la PC."}
            with self.guard:
                self.estados[ip] = final
        Thread(target=tarea, daemon=True, name="instalar-adb").start()
