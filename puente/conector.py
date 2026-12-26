"""La conexión por internet propia del puente móvil: Funnel y HTTPS sin el programa de Tailscale instalado.

KizunaFunnel.exe (carpeta «conector», en Go con la biblioteca oficial de Tailscale) es un equipo más de la cuenta de
Tailscale del usuario: se entra una sola vez desde el navegador y la sesión queda en datos\\funnel. Lo abre quien
atiende el puerto 8870 (el programa o el puente solo) y se cierra con él.
"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from puente.procesos import PROTEGIDOS

PREFERENCIA = "funnel/propio"
REGLA = "KizunaImageForge.Funnel"
EQUIPOS = "https://login.tailscale.com/admin/machines"
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ejecutable():
    base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "_MEIPASS", None) else \
        Path(__file__).resolve().parent.parent / "dist"
    ruta = base / "conector" / "KizunaFunnel.exe"
    return ruta if ruta.is_file() else None


def regla_firewall(exe):
    """Windows pregunta «Permitir o Rechazar» cuando un programa nuevo escucha en la red. El conector solo necesita
    salir a internet: se bloquean sus entradas, así no hay aviso ni puerto abierto. True si la regla está."""
    def netsh(*args):
        return subprocess.run(["netsh", "advfirewall", "firewall", *args], capture_output=True, timeout=20,
                              creationflags=SIN_VENTANA).returncode == 0
    try:
        return netsh("show", "rule", f"name={REGLA}") or netsh(
            "add", "rule", f"name={REGLA}", "dir=in", "action=block", f"program={exe}", "profile=any")
    except (OSError, subprocess.SubprocessError):
        return False


class Conector:
    def __init__(self, carpeta, destino="http://127.0.0.1:8870", al_cambiar=None, comando=None):
        self.carpeta = Path(carpeta)
        self.destino = destino
        self.al_cambiar = al_cambiar      # se llama desde el hilo del conector
        self.comando = comando            # para las pruebas
        self.estado = {"estado": "apagado"}
        self.proceso = None
        self.querido = False
        self.guardia = threading.Lock()
        self.despierta = threading.Event()

    def disponible(self):
        return bool(self.comando or ejecutable())

    @property
    def url(self):
        """La dirección pública, solo mientras está publicada."""
        return self.estado.get("url", "") if self.estado.get("estado") == "activo" else ""

    def _cambiar(self, estado):
        self.estado = estado
        if self.al_cambiar:
            try:
                self.al_cambiar(estado)
            except Exception:  # noqa: BLE001 — una ventana que se cierra no corta la conexión
                pass

    def iniciar(self):
        with self.guardia:
            if self.querido or not self.disponible():
                return self.querido
            self.querido = True
            self.despierta = threading.Event()
            threading.Thread(target=self._vigilar, args=(self.despierta,), daemon=True, name="conector").start()
            return True

    def _vigilar(self, despierta):
        espera = 2
        while not despierta.is_set():
            self._cambiar({"estado": "conectando"})
            inicio, ultimo = time.monotonic(), {}
            try:
                exe = ejecutable()
                if not self.comando:
                    regla_firewall(exe)
                self.carpeta.mkdir(parents=True, exist_ok=True)
                proceso = subprocess.Popen(
                    self.comando or [str(exe), "-carpeta", str(self.carpeta), "-destino", self.destino],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=SIN_VENTANA)
                self.proceso = proceso
                PROTEGIDOS.add(proceso.pid)   # «Apagar» desde el celular deja el puente: su conexión también queda
                if despierta.is_set():        # lo apagaron mientras arrancaba
                    self._cerrar(proceso)
                for linea in proceso.stdout:
                    try:
                        dato = json.loads(linea)
                    except ValueError:
                        continue
                    if isinstance(dato, dict) and not despierta.is_set():
                        ultimo = dato
                        self._cambiar(dato)
                proceso.wait()
                PROTEGIDOS.discard(proceso.pid)
            except OSError as error:
                ultimo = {"estado": "error", "texto": str(error)}
            if despierta.is_set():
                return
            # Se cerró solo: se vuelve a abrir, cada vez más espaciado si no llega a durar.
            espera = 2 if time.monotonic() - inicio > 120 else min(300, espera * 2)
            self._cambiar(ultimo if ultimo.get("estado") == "error" else
                          {"estado": "error", "texto": "La conexión se cortó. Se reintenta sola."})
            despierta.wait(espera)

    @staticmethod
    def _cerrar(proceso):
        try:
            proceso.stdin.close()   # sin entrada, termina solo
        except OSError:
            pass
        try:
            proceso.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proceso.kill()

    def detener(self):
        with self.guardia:
            if not self.querido:
                return
            self.querido = False
            self.despierta.set()
            proceso, self.proceso = self.proceso, None
        if proceso is not None and proceso.poll() is None:
            self._cerrar(proceso)
        self._cambiar({"estado": "apagado"})


def informe(estado):
    """Lo que muestran el asistente y Ajustes: el mismo diccionario que el Funnel del programa de Tailscale."""
    tipo = estado.get("estado")
    base = {"available": True, "enabled": False, "propio": True, "url": "", "enlace": estado.get("enlace", "")}
    if tipo == "activo":
        texto = "Conexión propia activa: el celular puede conectarse desde cualquier red, sin Tailscale instalado."
        vence = vencimiento(estado.get("vence"))
        if vence:
            texto += (f" El permiso de esta PC vence el {vence}. Para que no venza nunca: «Quitar vencimiento» abre "
                      "este equipo en Tailscale; ahí elegí «Machine settings» → «Disable key expiry».")
        return dict(base, enabled=True, url=estado.get("url", ""), vence=vence, message=texto)
    if tipo == "entrar":
        return dict(base, message="Paso 1 de 2: entrá a tu cuenta de Tailscale (gratis, con Google, Microsoft, GitHub o "
                                  "Apple) y tocá «Connect». No hay que instalar nada.")
    if tipo == "permiso":
        return dict(base, message="Paso 2 de 2: aprobá HTTPS y Funnel en la página de Tailscale. "
                                  + estado.get("texto", ""))
    if tipo == "certificado":
        return dict(base, busy=True, message="Preparando el certificado HTTPS (la primera vez tarda un minuto)…")
    if tipo == "propagando":
        return dict(base, busy=True, message="Publicada. Falta que la dirección nueva se vea en internet: la primera vez "
                                             "tarda unos minutos y sigue sola.")
    if tipo == "error":
        return dict(base, message="La conexión propia no pudo publicarse: " + estado.get("texto", ""))
    return dict(base, busy=True, message="Conectando la conexión propia del puente…")


def vencimiento(texto):
    try:
        return time.strftime("%d/%m/%Y", time.strptime(str(texto)[:10], "%Y-%m-%d")) if texto else ""
    except ValueError:
        return ""
