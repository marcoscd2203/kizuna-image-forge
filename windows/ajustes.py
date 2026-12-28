import sys
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QCheckBox, QFileDialog, QInputDialog, QLineEdit, QMessageBox, QTabWidget, QVBoxLayout, QWidget

from puente import conector
from puente.perfiles import PROFILES

from windows import ayuda, creditos, limpieza, red, rutas
from windows.deteccion import output_folder
from windows.galeria import save_folder
from windows.ui import (ANIMATION, ANIMATION_STYLES, Card, Dot, GeneratingOverlay, ImageView, Page, button, field, label,
                        page_header, row, scroll, set_animation_style)
from windows.version import VERSION

RUN_KEY = r"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run"


class Connection(QObject):
    """Estado de la conexión con el celular: red, firewall, código y teléfonos vinculados."""
    diagnosed = Signal(dict)
    fixed = Signal(bool, str)
    code_changed = Signal(str)
    phone_seen = Signal(str)
    funnel_changed = Signal(dict)

    def __init__(self, studio, preferences, server_ref):
        super().__init__()
        self.studio = studio
        self.preferences = preferences
        self.server_ref = server_ref
        self.last = None
        self.working = False
        self.auto_fixed = False
        self.phones = {}
        self.funnel_url = ""
        self.funnel_on = False
        self.funnel_last = {}
        self.abrir_enlace = set()      # pasos cuyo enlace se abre solo (al tocar «Activar»), una vez cada uno
        # La conexión propia del puente (puente/conector.py). La abre main() cuando el puente ya atiende.
        self.propio = preferences.value(conector.PREFERENCIA, False, type=bool)
        self.guiar = preferences.value("funnel/configurar", False, type=bool)   # se marcó en el instalador
        self.externo_url = ""
        self.conector = conector.Conector(rutas.datos() / "funnel", al_cambiar=self._conector_cambio)
        self.funnel_changed.connect(self._remember_funnel)
        studio.state_changed.connect(self.watch_clients)

    def _remember_funnel(self, result):
        """En el hilo de la ventana (la señal llega encolada desde los hilos de trabajo)."""
        self.funnel_last = result
        if not result.get("busy"):
            self.funnel_on = bool(result.get("enabled"))
        if result.get("open"):
            QDesktopServices.openUrl(QUrl(result["open"]))

    @property
    def code(self):
        return self.studio.key

    def regenerate(self):
        from secrets import randbelow
        code = f"{randbelow(1_000_000):06d}"
        self.preferences.setValue("movil/codigo", code)
        self.preferences.sync()
        self.studio.key = code
        server = self.server_ref()
        if server is not None:
            server.pairing_key = code
            with server.guard:
                server.clients.clear()
        self.phones.clear()
        self.code_changed.emit(code)

    def addresses(self):
        return [item for item in red.local_addresses() if item[2] in ("wifi", "ethernet")] or red.local_addresses()

    def best_address(self):
        addresses = self.addresses()
        return addresses[0][0] if addresses else ""

    def diagnose(self):
        if self.working:
            return
        self.working = True

        def work():
            result = red.diagnose()
            # El programa corre como administrador: si faltan las reglas, las repara solo, sin aviso de Windows
            # (una vez por sesión, así un fallo no queda en bucle).
            if (not result.get("error") and not result.get("firewall_ok") and not self.auto_fixed
                    and red.is_admin()):
                self.auto_fixed = True
                if red.fix_firewall()[0]:
                    result = red.diagnose()
            self.working = False
            self.last = result
            self.diagnosed.emit(result)

        threading.Thread(target=work, daemon=True).start()

    def fix(self, private_aliases=()):
        def work():
            # Las reglas nuevas valen en cualquier perfil (solo red local y Tailscale): no hace falta cambiar la red.
            ok, message = red.fix_firewall()
            self.fixed.emit(ok, message)
            self.diagnose()

        threading.Thread(target=work, daemon=True).start()

    def watch_clients(self, state):
        for client in state.get("clientes", []):
            if client["hace"] < 15 and client["ip"] not in self.phones:
                self.phones[client["ip"]] = True
                self.phone_seen.emit(client["ip"])

    def connected(self):
        return [client for client in self.studio.state.get("clientes", []) if client["hace"] < 30]

    @staticmethod
    def tailscale_cli():
        executable = shutil.which("tailscale")
        if executable:
            return executable
        program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        candidate = program_files / "Tailscale" / "tailscale.exe"
        return str(candidate) if candidate.is_file() else None

    FUNNEL_PORT = 10000
    NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    def tailscale(self, *args, timeout=8):
        return subprocess.run([self.tailscale_cli(), *args], capture_output=True, text=True,
                              timeout=timeout, creationflags=self.NO_WINDOW, stdin=subprocess.DEVNULL)

    def _conector_cambio(self, estado):
        """Desde el hilo del conector: cada paso (entrar, permiso, certificado, activo) llega a la ventana."""
        if not self.propio:
            return
        result = conector.informe(estado)
        self.funnel_url = result["url"] or self.externo_url
        if result["enlace"] and estado.get("estado") in self.abrir_enlace:
            self.abrir_enlace.discard(estado["estado"])
            result["open"] = result["enlace"]
        self.funnel_changed.emit(result)

    def iniciar_conector(self):
        if self.propio:
            self.conector.iniciar()

    def funnel_info(self):
        """Estado de la conexión por internet: la propia del puente o, si no se usa, la del programa de Tailscale."""
        externo = self._funnel_info() if self.tailscale_cli() or not self.conector.disponible() else {}
        self.externo_url = externo.get("url", "") if externo.get("enabled") else ""
        if self.propio:
            result = conector.informe(self.conector.estado)
        elif externo.get("enabled"):
            result = dict(externo, mudar=self.conector.disponible())
            if result["mudar"]:
                result["message"] += (" Usa el programa de Tailscale instalado; el puente ya trae su propia conexión: "
                                      "con «Usar la conexión propia» deja de necesitarlo.")
        elif self.conector.disponible():
            result = {"available": True, "enabled": False, "url": "",
                      "message": "Apagado. El puente trae su propia conexión HTTPS: al activarla se abre el navegador para "
                                 "entrar una sola vez a tu cuenta de Tailscale (gratis). No hay que instalar nada."}
        else:
            result = externo
        self.funnel_url = (result.get("url", "") if result.get("enabled") else "") or self.externo_url
        return result

    @staticmethod
    def funnel_botones(result):
        """(texto, habilitado) del botón principal y del secundario («» = oculto), según el paso en que está."""
        if result.get("propio") and not result.get("enabled"):
            enlace = result.get("enlace")
            return (("Abrir la página de Tailscale" if enlace else "Conectando…", bool(enlace)), "Cancelar")
        if result.get("enabled"):
            if result.get("mudar"):
                return ("Usar la conexión propia", True), "Desactivar"
            return ("Desactivar Funnel HTTPS", True), "Quitar vencimiento" if result.get("vence") else ""
        return ("Activar Funnel HTTPS", bool(result.get("available")) and not result.get("conflict")), ""

    def funnel_principal(self):
        last = self.funnel_last
        if last.get("propio") and not last.get("enabled"):
            if last.get("enlace"):
                QDesktopServices.openUrl(QUrl(last["enlace"]))
        elif last.get("enabled") and not last.get("mudar"):
            self.set_funnel(False)
        elif self.conector.disponible():
            self.usar_propio(True)
        else:
            self.set_funnel(True)

    def funnel_secundario(self):
        last = self.funnel_last
        if last.get("vence"):
            QDesktopServices.openUrl(QUrl(last.get("enlace") or conector.EQUIPOS))
        elif last.get("propio"):
            self.usar_propio(False)
        else:
            self.set_funnel(False)

    def guiar_ahora(self):
        """Se marcó en el instalador: al llegar a ese paso, el asistente lo activa y abre las páginas solo."""
        if self.guiar:
            self.guiar = False
            self.preferences.remove("funnel/configurar")
            self.usar_propio(True)

    def usar_propio(self, activar):
        self.propio = activar
        self.preferences.setValue(conector.PREFERENCIA, activar)
        self.preferences.sync()
        # Todo seguido: entrar, aprobar Funnel y, ya activa, quitar el vencimiento. Cada página se abre sola una vez.
        self.abrir_enlace = {"entrar", "permiso", "activo"} if activar else set()
        if activar:
            self.funnel_changed.emit(conector.informe({"estado": "conectando"}))
            self.conector.iniciar()
            if self.conector.estado.get("enlace"):
                self._conector_cambio(self.conector.estado)   # ya estaba esperando en un paso
            return

        def apagar():
            self.conector.detener()
            self.funnel_changed.emit(self.funnel_info())
        threading.Thread(target=apagar, daemon=True).start()

    @classmethod
    def funnel_publica(cls):
        """La dirección pública de Funnel hacia el puente, o «» si está apagado. Sin ventana ni estado: la usa el
        puente que arranca solo con Windows, que no recibe la dirección del programa."""
        suelta = cls.__new__(cls)
        info = suelta._funnel_info()
        return info.get("url", "") if info.get("enabled") else ""

    def _funnel_info(self):
        if not self.tailscale_cli():
            return {"available": False, "enabled": False, "url": "",
                    "message": "No se encontró Tailscale en esta PC. Instalalo desde tailscale.com e iniciá sesión."}
        target = f"http://127.0.0.1:{red.HTTP_PORT}"
        try:
            state = self.tailscale("status", "--json")
            info = json.loads(state.stdout or "{}") if state.returncode == 0 else {}
            backend = info.get("BackendState", "")
            if backend != "Running":
                return {"available": False, "enabled": False, "url": "",
                        "message": "Tailscale no está conectado en esta PC. Abrilo e iniciá sesión."
                        if backend in ("", "NeedsLogin", "Stopped", "NoState") else f"Tailscale: {backend}."}
            me = info.get("Self") or {}
            machine = str(me.get("DNSName", "")).rstrip(".")
            caps = set((me.get("CapMap") or {}).keys()) | set(me.get("Capabilities") or [])
            if "https" not in caps or "funnel" not in caps:
                missing = "HTTPS y Funnel" if "https" not in caps and "funnel" not in caps else (
                    "HTTPS" if "https" not in caps else "Funnel")
                return {"available": True, "enabled": False, "url": "", "permission": False,
                        "message": f"Falta habilitar {missing} en la consola de Tailscale "
                                   "(login.tailscale.com/admin/dns y la política de acceso). Al activar se abre el enlace."}
            status = self.tailscale("funnel", "status", "--json")
            if status.returncode:
                return {"available": True, "enabled": False, "url": "",
                        "message": status.stderr.strip() or "Tailscale no pudo consultar Funnel."}
            data = json.loads(status.stdout or "{}")
            public = data.get("AllowFunnel") or {}
            mine, tailnet_only, occupied = [], False, False
            for hostport, config in (data.get("Web") or {}).items():
                route = (config.get("Handlers") or {}).get("/") or {}
                ours = route.get("Proxy", "").rstrip("/") in (target, f"http://localhost:{red.HTTP_PORT}",
                                                              str(red.HTTP_PORT))
                port = hostport.rsplit(":", 1)[-1]
                if ours and public.get(hostport):
                    mine.append(port)
                elif ours:
                    tailnet_only = True
                elif port == str(self.FUNNEL_PORT):
                    occupied = True
            if mine:
                port = "443" if "443" in mine else mine[0]
                url = f"https://{machine}" + ("" if port == "443" else f":{port}")
                return {"available": True, "enabled": True, "url": url, "ports": mine,
                        "message": "Funnel está activo: el celular puede conectarse desde cualquier red."}
            if occupied:
                return {"available": True, "enabled": False, "conflict": True, "url": "",
                        "message": f"El puerto Funnel {self.FUNNEL_PORT} ya está ocupado por otro servicio."}
            return {"available": True, "enabled": False,
                    "url": f"https://{machine}:{self.FUNNEL_PORT}" if machine else "",
                    "message": "Kizuna Image Forge solo es visible dentro de Tailscale, no desde internet." if tailnet_only
                    else "Funnel está apagado para Kizuna Image Forge."}
        except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, AttributeError) as error:
            return {"available": True, "enabled": False, "url": "", "message": f"No se pudo leer Funnel: {error}"}

    def refresh_funnel(self):
        threading.Thread(target=lambda: self.funnel_changed.emit(self.funnel_info()), daemon=True).start()

    def set_funnel(self, enabled):
        """Corre en otro hilo: tailscale puede tardar o pedir permiso en el navegador."""
        if self.propio:
            return self.usar_propio(enabled)
        if getattr(self, "funnel_busy", False):
            return
        self.funnel_busy = True
        self.funnel_changed.emit({"available": False, "enabled": enabled, "busy": True, "url": "",
                                  "message": "Activando Funnel…" if enabled else "Desactivando Funnel…"})
        threading.Thread(target=self._set_funnel, args=(enabled,), daemon=True).start()

    def _set_funnel(self, enabled):
        try:
            current = self._funnel_info()
            if enabled and (not current.get("available") or current.get("conflict") or current.get("enabled")):
                if current.get("permission") is False:
                    current["open"] = "https://login.tailscale.com/admin/dns"
                return self.funnel_changed.emit(current)
            ports = [str(self.FUNNEL_PORT)] if enabled else (current.get("ports") or [str(self.FUNNEL_PORT)])
            detail = ""
            for port in ports:
                args = (["funnel", "--bg", f"--https={port}", f"http://127.0.0.1:{red.HTTP_PORT}"] if enabled
                        else ["funnel", f"--https={port}", "off"])
                try:
                    command = self.tailscale(*args, timeout=30)
                    if command.returncode:
                        detail = (command.stderr or command.stdout).strip()
                except subprocess.TimeoutExpired as error:
                    detail = ((error.stdout or b"") if isinstance(error.stdout, bytes) else (error.stdout or "").encode())\
                        .decode(errors="replace").strip() or "Tailscale no respondió."
            result = self.funnel_info()
            link = next((word for word in detail.split() if word.startswith("https://login.tailscale.com")), "")
            if link:
                result["open"] = link
                result["message"] = "Tailscale pide habilitar Funnel: se abrió el enlace. Aprobalo y volvé a activar."
            elif detail and result.get("enabled") != enabled:
                result["message"] = detail
            elif enabled and result.get("enabled"):
                result["message"] = "Funnel HTTPS activo. El celular toma la dirección sola al conectarse por Wi‑Fi."
            elif not enabled and not result.get("enabled"):
                result["message"] = "Funnel HTTPS desactivado."
            self.funnel_changed.emit(result)
        except OSError as error:
            self.funnel_changed.emit({"available": True, "enabled": False, "url": "",
                                      "message": f"No se pudo cambiar Funnel: {error}"})
        finally:
            self.funnel_busy = False

TASK_NAME = "Kizuna Image Forge"
OLD_TASK_NAME = "Anime Studio Nuevo"  # nombre hasta 1.6.40
BRIDGE_TASK_NAME = "Kizuna Image Forge (puente)"   # solo el puente móvil, sin el programa
BOOT_TASK_NAME = "Kizuna Image Forge (encendido)"   # el mismo puente, con la PC en la pantalla de inicio de sesión
TASK_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{description}</Description></RegistrationInfo>
  <Triggers><LogonTrigger><Enabled>true</Enabled><UserId>{user}</UserId><Delay>PT10S</Delay></LogonTrigger></Triggers>
  <Principals><Principal id="Author"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType>
    <RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author"><Exec><Command>{exe}</Command><Arguments>{arguments}</Arguments></Exec></Actions>
</Task>
"""

# Al encender la PC, sin que nadie inicie sesión (S4U: con la cuenta del usuario y sin guardar su contraseña). También al
# cerrar sesión (Winlogon 7002) y al volver de un apagado con «inicio rápido», que no cuenta como arranque (Kernel-Boot 27).
BOOT_TASK_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{description}</Description></RegistrationInfo>
  <Triggers>
    <BootTrigger><Enabled>true</Enabled><Delay>PT15S</Delay></BootTrigger>
    <EventTrigger><Enabled>true</Enabled><Subscription>&lt;QueryList&gt;&lt;Query Id="0" Path="System"&gt;&lt;Select Path="System"&gt;*[System[(Provider[@Name='Microsoft-Windows-Winlogon'] and EventID=7002) or (Provider[@Name='Microsoft-Windows-Kernel-Boot'] and EventID=27)]]&lt;/Select&gt;&lt;/Query&gt;&lt;/QueryList&gt;</Subscription><Delay>PT15S</Delay></EventTrigger>
  </Triggers>
  <Principals><Principal id="Author"><UserId>{user}</UserId><LogonType>S4U</LogonType>
    <RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <RestartOnFailure><Interval>PT1M</Interval><Count>3</Count></RestartOnFailure>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author"><Exec><Command>{exe}</Command><Arguments>{arguments}</Arguments></Exec></Actions>
</Task>
"""


def _schtasks(*args):
    return subprocess.run(["schtasks", *args], capture_output=True, text=True, errors="replace",
                          creationflags=subprocess.CREATE_NO_WINDOW)


def _create_logon_task(name, arguments, description, template=TASK_XML):
    """Tarea al iniciar sesión (o la de «template»), con los privilegios más altos (sin pedir permiso cada vez)."""
    user = f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".lstrip("\\")
    xml = Path(os.environ.get("TEMP", ".")) / "anime_studio_inicio.xml"
    escape = lambda text: text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    xml.write_text(template.format(user=escape(user), exe=escape(str(Path(sys.executable))), arguments=arguments,
                                   description=escape(description)), encoding="utf-16")
    try:
        return _schtasks("/Create", "/TN", name, "/XML", str(xml), "/F").returncode == 0
    finally:
        xml.unlink(missing_ok=True)


def start_with_windows(enabled=None):
    """Inicio con Windows. El programa corre como administrador y Windows no abre esos programas desde la clave Run,
    así que va como tarea programada al iniciar sesión, con los privilegios más altos (sin pedir permiso cada vez)."""
    exe = str(Path(sys.executable))
    # Hasta 1.6.37 iba en la clave Run del usuario: se borra para que no quede un inicio que Windows ignora.
    legacy = QSettings(RUN_KEY, QSettings.Format.NativeFormat)
    if legacy.contains("AnimeStudioNuevo"):
        legacy.remove("AnimeStudioNuevo")
        legacy.sync()
        if enabled is None and not _schtasks("/Query", "/TN", TASK_NAME).returncode == 0:
            enabled = True  # migra el inicio que estaba activado
    # Hasta 1.6.40 la tarea se llamaba «Anime Studio Nuevo» y abría AnimeStudioNuevo.exe: se reemplaza por la nueva.
    if _schtasks("/Query", "/TN", OLD_TASK_NAME).returncode == 0:
        _schtasks("/Delete", "/TN", OLD_TASK_NAME, "/F")
        if enabled is None:
            enabled = True
    if enabled is None:
        result = _schtasks("/Query", "/TN", TASK_NAME, "/XML")
        return result.returncode == 0 and exe.lower() in result.stdout.lower()
    if enabled:
        return _create_logon_task(TASK_NAME, "--bandeja", "Abre Kizuna Image Forge en la bandeja al iniciar sesión.")
    _schtasks("/Delete", "/TN", TASK_NAME, "/F")
    return False


def background_active(preferences):
    """«Servicios en segundo plano»: la única opción que decide si el puente móvil queda siempre activo."""
    return preferences.value("segundo_plano/activo", True, type=bool)


def ensure_bridge_start(preferences):
    """Inicio del puente móvil con Windows, sin el programa. Va con «Servicios en segundo plano»: activada, crea la
    tarea si falta o es de otra carpeta; desactivada, la borra. Devuelve si quedó como corresponde."""
    tasks = ((BRIDGE_TASK_NAME, "--solo-puente --inicio", TASK_XML, "InteractiveToken",
              "Arranca solo el puente móvil al iniciar sesión: el celular puede abrir el programa."),
             # con la PC encendida alcanza: el puente atiende también en la pantalla de inicio de sesión
             (BOOT_TASK_NAME, "--solo-puente --encendido", BOOT_TASK_XML, "S4U",
              "Arranca el puente móvil al encender la PC, sin que nadie inicie sesión en Windows."))
    result = True
    for name, arguments, template, logon, description in tasks:
        query = _schtasks("/Query", "/TN", name, "/XML")
        if not background_active(preferences):
            ok = query.returncode != 0 or _schtasks("/Delete", "/TN", name, "/F").returncode == 0
        else:
            ok = (query.returncode == 0 and str(Path(sys.executable)).lower() in query.stdout.lower()
                  and logon in query.stdout) or _create_logon_task(name, arguments, description, template)
        result = ok and result
    return result


def ensure_start_with_windows(preferences):
    """Deja las tareas de inicio como corresponde: el puente, con «Servicios en segundo plano»; el programa en la
    bandeja, solo si además se marcó «Iniciar el programa con Windows»."""
    bridge = ensure_bridge_start(preferences)
    wanted, exists = preferences.value("inicio/con_windows", False, type=bool), start_with_windows()
    if not background_active(preferences):
        if exists:
            start_with_windows(False)
        return bridge
    if wanted and not exists:
        return start_with_windows(True) and bridge
    return bridge


class SettingsPage(Page):
    open_wizard = Signal()
    hide_to_tray = Signal()
    background_changed = Signal(bool)       # «Servicios en segundo plano»
    cleanup_event = Signal(str)             # el servicio de limpieza avisa (desde su hilo): analizado, limpiado, auto
    cleanup_suggested = Signal(int)         # bytes recomendados para limpiar (aviso semanal)
    cleanup_cleaned = Signal(str)           # la limpieza automática terminó: qué hizo

    def __init__(self, studio, engine, connection, gallery, config, data_dir):
        super().__init__()
        self.studio = studio
        self.engine = engine
        self.connection = connection
        self.gallery = gallery
        self.config = config
        self.data_dir = data_dir
        wizard = button("Asistente de configuración", "spark", "accent")
        wizard.clicked.connect(self.open_wizard)
        guide = button("Instructivo", "info", "ghost", "Abre el instructivo de uso del programa y de la app del celular")
        guide.clicked.connect(lambda: ayuda.abrir())
        self.layout_.addLayout(page_header("Ajustes", "Celular, galería, inicio y la configuración de cada modelo.",
                                           guide, wizard))
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(14)
        layout.addWidget(self.build_phone())
        layout.addWidget(self.build_gallery())
        layout.addWidget(self.build_animation())
        layout.addWidget(self.build_startup())
        layout.addWidget(self.build_civitai())
        layout.addWidget(self.build_gemini())
        layout.addWidget(self.build_updates())
        layout.addWidget(self.build_backup())
        layout.addWidget(self.build_cleanup())
        layout.addWidget(self.build_repair())
        layout.addWidget(self.build_about())
        layout.addStretch()
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(scroll(content), "General")
        models = QWidget()
        self.models_layout = QVBoxLayout(models)
        self.models_layout.setContentsMargins(0, 12, 8, 0)
        self.models_layout.setSpacing(14)
        self.models_layout.addWidget(self.build_profiles())
        self.tabs.addTab(scroll(models), "Motores y modelos")
        self.layout_.addWidget(self.tabs, 1)
        connection.diagnosed.connect(self.show_diagnosis)
        connection.fixed.connect(self.show_fixed)
        connection.code_changed.connect(lambda code: self.code.setText(code))
        connection.funnel_changed.connect(self.show_funnel)
        studio.state_changed.connect(self.show_clients)
        self.diagnosed_once = False

    # Motores y modelos -------------------------------------------------------------
    def build_profiles(self):
        card = Card("Perfiles óptimos", "Cada modelo se reconoce por su motor y su nombre y arranca con la configuración "
                    "óptima de su perfil. En Crear solo elegís modelo, prompt, relación de aspecto y semilla.", icon="spark")
        families = {"anima": "Anima (Cosmos · Qwen)"}
        for family, title in families.items():
            card.add(label(title, "h2"))
            for profile in PROFILES.values():
                if profile["familia"] == family:
                    card.add(label(f"<b>{profile['nombre']}</b> · {profile['pasos']} pasos · CFG {profile['cfg']:g} · "
                                   f"{profile['sampler']} / {profile['scheduler']}<br><span style='color:#8a8aa3'>"
                                   f"{profile['nota']}</span>", None, True))
        return card

    def add_models(self, card):
        """Recibe la tarjeta de modelos (lista + editor) de la página del motor."""
        self.models_layout.insertWidget(0, card)
        self.models_layout.addStretch()

    def show_models_tab(self):
        self.tabs.setCurrentIndex(1)

    # Celular ----------------------------------------------------------------------
    def build_phone(self):
        card = Card("Celular", "La APK se conecta por Wi‑Fi a esta PC con la dirección y el código de abajo.", icon="phone")
        self.code = label(self.connection.code, "code")
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        copy = button("Copiar", "copy")
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.connection.code))
        regenerate = button("Nuevo código", "refresh", "ghost", "Desvincula los teléfonos actuales")
        regenerate.clicked.connect(self.regenerate)
        self.addresses = label("", "h2")
        self.addresses.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.address_detail = label("", "faint", True)
        card.add(row(field("Código", self.code), field("Dirección de esta PC", self.addresses), None))
        card.add(self.address_detail)
        card.add(row(copy, regenerate, None))
        self.clients_dot = Dot(10)
        self.clients = label("Ningún teléfono conectado todavía", "muted")
        card.add(row(self.clients_dot, self.clients, None))
        card.add(label("", "faint"))
        self.firewall_dot = Dot(10)
        self.firewall = label("Revisando la red y el firewall…", "muted", True)
        self.fix_button = button("Reparar", "check", "accent", "Crea las reglas del firewall. Windows pide permiso.")
        self.fix_button.hide()
        self.fix_button.clicked.connect(self.fix)
        check = button("Revisar", "refresh", "ghost")
        check.clicked.connect(self.connection.diagnose)
        card.add(row(self.firewall_dot, self.firewall, check, self.fix_button, grow=1))
        self.apk_hint = label("", "hint", True)
        self.apk_hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card.add(self.apk_hint)
        funnel = Card("Funnel HTTPS", "Usar el celular fuera de casa. El puente trae su propia conexión: no hace falta instalar Tailscale.", icon="open")
        self.funnel_status = label("Consultando estado de Funnel…", "muted", True)
        self.funnel_url = label("", "code")
        self.funnel_url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.funnel_toggle = button("Activar Funnel HTTPS", "open", "accent")
        self.funnel_toggle.clicked.connect(self.connection.funnel_principal)
        self.funnel_extra = button("", None, "ghost")
        self.funnel_extra.clicked.connect(self.connection.funnel_secundario)
        self.funnel_extra.hide()
        self.funnel_copy = button("Copiar URL", "copy", "ghost")
        self.funnel_copy.clicked.connect(lambda: self.funnel_url.text() and
                                         QGuiApplication.clipboard().setText(self.funnel_url.text()))
        self.funnel_refresh = button("Actualizar", "refresh", "ghost")
        self.funnel_refresh.clicked.connect(self.connection.refresh_funnel)
        funnel.add(self.funnel_status)
        funnel.add(row(self.funnel_url, self.funnel_copy, None))
        funnel.add(row(self.funnel_toggle, self.funnel_extra, self.funnel_refresh, None))
        funnel.add(label("Funnel publica esta URL en Internet; la app sigue solicitando el código de vinculación. "
                         "El celular la guarda solo la próxima vez que se conecte.",
                         "hint", True))
        card.add(funnel)
        self.connection.refresh_funnel()
        self.show_addresses()
        return card

    def show_funnel(self, result):
        if not hasattr(self, "funnel_toggle"):
            return
        self.funnel_status.setText(result.get("message", "Estado de Funnel desconocido."))
        self.funnel_url.setText(result.get("url", ""))
        (text, enabled), extra = self.connection.funnel_botones(result)
        self.funnel_toggle.setText(text)
        self.funnel_toggle.setEnabled(enabled)
        self.funnel_extra.setText(extra)
        self.funnel_extra.setVisible(bool(extra))
        self.funnel_copy.setEnabled(bool(result.get("url")))

    def show_addresses(self):
        addresses = self.connection.addresses()
        best = self.connection.best_address()
        self.addresses.setText(f"{best}:{red.HTTP_PORT}" if best else "Sin red local")
        others = [f"{ip} ({name})" for ip, name, _ in addresses[1:]]
        self.address_detail.setText("Otras direcciones: " + ", ".join(others) if others else "")
        self.apk_hint.setText(f"Para instalar la app, abrí en el navegador del teléfono  http://{best}:{red.HTTP_PORT}  "
                              "y tocá Descargar. Requiere Android 10 o posterior." if best else
                              "Conectá la PC a la red Wi‑Fi o por cable para usar el celular.")

    def regenerate(self):
        answer = QMessageBox.question(self, "Nuevo código", "Los teléfonos vinculados van a tener que escribir el código "
                                      "nuevo. ¿Continuar?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            self.connection.regenerate()

    def show_clients(self, state):
        phones = self.connection.connected()
        self.clients_dot.set_state("ok" if phones else "off")
        self.clients.setText("Teléfono conectado: " + ", ".join(phone["ip"] for phone in phones) if phones else
                             "Ningún teléfono conectado ahora")

    def show_diagnosis(self, result):
        if "error" in result:
            self.firewall_dot.set_state("off")
            self.firewall.setText(result["error"])
            self.fix_button.hide()
            QTimer.singleShot(30000, self.connection.diagnose)
            return
        public = result["publicas"]
        ok = result["firewall_ok"] and not public
        self.firewall_dot.set_state("ok" if ok else "warn")
        problems = []
        if not result["firewall_ok"]:
            problems.append("el firewall de Windows bloquearía al teléfono")
        if public:
            problems.append("la red " + ", ".join(public) + " está marcada como pública")
        self.firewall.setText("Red privada y firewall listos para el teléfono." if ok else
                              "Hay que reparar: " + " y ".join(problems) + ".")
        self.fix_button.setVisible(not ok)
        self.fix_button.setEnabled(True)

    def fix(self):
        self.fix_button.setEnabled(False)
        self.firewall.setText("Esperando el permiso de Windows…")
        self.connection.fix((self.connection.last or {}).get("publicas", []))

    def show_fixed(self, ok, message):
        if not ok:
            self.firewall.setText(message or "No se aplicaron los cambios.")
            self.fix_button.setEnabled(True)

    # Galería -----------------------------------------------------------------------
    def build_gallery(self):
        card = Card("Carpeta de imágenes", "ComfyUI guarda lo que generás en la subcarpeta AnimeStudioNuevo de su carpeta output.",
                    icon="galeria")
        self.folder_shown = str(self.gallery.folder)
        self.folder = QLineEdit(self.folder_shown)
        pick = button("Elegir…")
        pick.clicked.connect(self.pick_folder)
        comfy = button("Usar la de ComfyUI", "motor", "ghost")
        comfy.clicked.connect(self.use_comfy_folder)
        save = button("Guardar", "save", "accent")
        save.clicked.connect(self.save_folder)
        self.folder_status = label("", "faint")
        card.add(row(self.folder, pick))
        card.add(row(comfy, self.folder_status, None, save))
        # Lo generado desde el celular espera en «Sin guardar». Por defecto nunca se borra solo.
        from PySide6.QtWidgets import QComboBox
        from puente.biblioteca import LibraryError, set_unsaved_cleanup, unsaved_cleanup
        self.unsaved_cleanup = QComboBox()
        for hours, name in ((0, "Nunca (solo las borrás vos)"), (12, "A las 12 horas"), (24, "A las 24 horas"),
                            (72, "A los 3 días"), (168, "A los 7 días")):
            self.unsaved_cleanup.addItem(name, hours)
        self.unsaved_cleanup.setCurrentIndex(max(0, self.unsaved_cleanup.findData(unsaved_cleanup(self.data_dir))))

        def cleanup_changed():
            try:
                set_unsaved_cleanup(self.data_dir, self.unsaved_cleanup.currentData())
            except (LibraryError, OSError) as error:
                self.folder_status.setText(str(error))

        self.unsaved_cleanup.currentIndexChanged.connect(cleanup_changed)
        card.add(field("Borrar solas las imágenes sin guardar del celular", self.unsaved_cleanup))
        card.add(label("Lo que generás desde el celular queda en «Sin guardar» hasta que tocás Guardar. Apagado "
                       "(predeterminado), nunca se borra solo.", "hint", True))
        return card

    def pick_folder(self):
        chosen = QFileDialog.getExistingDirectory(self, "Carpeta de imágenes", self.folder.text())
        if chosen:
            self.folder.setText(str(Path(chosen)))
            self.save_folder()

    def use_comfy_folder(self):
        folder = output_folder(self.engine.paths()[1])
        if folder is None:
            self.folder_status.setText("Configurá primero el motor.")
            return
        folder.mkdir(parents=True, exist_ok=True)
        self.folder.setText(str(folder))
        self.save_folder()

    def save_folder(self):
        folder = Path(self.folder.text().strip().strip('"')).expanduser()
        if not self.folder.text().strip() or not folder.is_dir():
            self.folder_status.setText("Elegí una carpeta existente.")
            return
        try:
            save_folder(self.config, folder.resolve())
        except OSError as error:
            self.folder_status.setText(str(error))
            return
        self.gallery.set_folder(folder.resolve())
        self.folder_shown = str(self.gallery.folder)
        self.folder_status.setText("Carpeta guardada")

    # Inicio -------------------------------------------------------------------------
    def build_animation(self):
        card = Card("Animaciones", "Estilo de la animación mientras se genera, de la aparición de cada imagen y de "
                                   "las transiciones entre pestañas. El celular tiene su propio ajuste.", icon="spark")
        from PySide6.QtWidgets import QComboBox, QStackedLayout
        from PySide6.QtGui import QPixmap
        from windows.tema import ARTE
        self.animation_style = QComboBox()
        for key, name, description in ANIMATION_STYLES:
            self.animation_style.addItem(name, key)
            self.animation_style.setItemData(self.animation_style.count() - 1, description, Qt.ItemDataRole.ToolTipRole)
        self.animation_style.setCurrentIndex(max(0, self.animation_style.findData(ANIMATION["estilo"])))
        self.animation_note = label("", "hint", True)
        preview = QWidget()
        preview.setFixedHeight(240)
        stack = QStackedLayout(preview)
        stack.setStackingMode(QStackedLayout.StackingMode.StackAll)
        self.animation_view = ImageView("")
        self.animation_overlay = GeneratingOverlay()
        self.animation_overlay.set_progress("Generando…", "", None, 0.75)
        stack.addWidget(self.animation_view)
        stack.addWidget(self.animation_overlay)
        sample = QPixmap(str(ARTE / "setup_welcome.png"))
        play = button("Ver generación", "play", "ghost")
        reveal = button("Ver aparición", "image", "ghost")

        def show_generation():
            self.animation_view.set_pixmap(None)
            self.animation_overlay.start()

        def show_reveal():
            self.animation_overlay.finish()
            self.animation_view.set_pixmap(sample, animate=True)

        def changed():
            key = self.animation_style.currentData()
            set_animation_style(key)
            self.engine.preferences.setValue("apariencia/animacion", key)
            self.animation_note.setText(next(text for name, _, text in ANIMATION_STYLES if name == key))
            self.animation_overlay.update()

        play.clicked.connect(show_generation)
        reveal.clicked.connect(show_reveal)
        self.animation_style.currentIndexChanged.connect(changed)
        changed()
        card.add(field("Estilo", self.animation_style))
        card.add(self.animation_note)
        card.add(preview)
        card.add(row(play, reveal, None))
        show_generation()
        return card

    def build_startup(self):
        card = Card("Inicio y bandeja", "Al cerrar la ventana, Kizuna Image Forge sigue en el área de notificaciones para que "
                                         "el celular pueda conectarse. Salir desde el icono o apagar cierra el programa y el motor.",
                    icon="tray")
        self.windows_start = QCheckBox("Iniciar el programa con Windows, oculto en la bandeja")
        frozen = getattr(sys, "frozen", False)
        tasks = frozen and not rutas.portable()   # la portable no crea tareas de Windows
        self.windows_start.setEnabled(tasks)
        self.windows_start.setChecked(tasks and start_with_windows())
        if not tasks:
            self.windows_start.setToolTip("Disponible en la versión instalada.")
        self.start_error = label("", "error", True)
        self.start_error.hide()

        def windows_start_changed(on):
            self.engine.preferences.setValue("inicio/con_windows", on)   # desmarcado: no se vuelve a crear sola
            created = start_with_windows(on)
            self.start_error.setText("Windows no dejó crear la tarea de inicio. Se reintenta al abrir el programa.")
            self.start_error.setVisible(on and not created)
        self.windows_start.toggled.connect(windows_start_changed)
        self.auto_motor = QCheckBox("Iniciar ComfyUI al abrir Kizuna Image Forge")
        self.auto_motor.setChecked(self.engine.auto_start())
        self.auto_motor.toggled.connect(self.engine.remember)
        self.engine.auto_changed.connect(self.auto_motor.setChecked)
        self.start_hidden = QCheckBox("Iniciar siempre oculto en el área de notificaciones")
        self.start_hidden.setToolTip("Al abrir Kizuna Image Forge, queda solo el icono de la bandeja. "
                                     "Hacé clic en el icono para mostrar la ventana.")
        self.start_hidden.setChecked(self.engine.preferences.value("bandeja/iniciar_oculto", False, type=bool))
        self.start_hidden.toggled.connect(
            lambda checked: self.engine.preferences.setValue("bandeja/iniciar_oculto", checked))
        tray = button("Ocultar en la bandeja", "tray")
        tray.clicked.connect(self.hide_to_tray)
        # Interruptor general: decide si el puente móvil queda siempre activo (al cerrar y al iniciar Windows) o se va
        # con el programa.
        self.background = QCheckBox("Servicios en segundo plano")
        self.background.setChecked(self.engine.preferences.value("segundo_plano/activo", True, type=bool))
        self.background.setStyleSheet("font-weight:600")
        background_note = label(
            "Activado: con la PC encendida alcanza. El puente móvil queda siempre activo, al cerrar el programa y también en "
            "la pantalla de inicio de sesión de Windows, sin que nadie entre: desde el celular podés encender el motor y "
            "generar. Solo se apaga con el botón de encendido y «Apagar también el puente móvil» marcado.\n"
            "Desactivado: el puente se cierra junto con el programa y nada arranca con Windows.", "muted")
        background_note.setWordWrap(True)

        def set_background(checked):
            self.engine.preferences.setValue("segundo_plano/activo", checked)
            if not checked:
                if tasks and self.windows_start.isChecked():
                    self.windows_start.setChecked(False)
                self.start_hidden.setChecked(False)
            self.windows_start.setEnabled(tasks and checked)
            self.start_hidden.setEnabled(checked)
            tray.setEnabled(checked)

        def background_toggled(checked):
            set_background(checked)
            self.engine.preferences.sync()
            if tasks:
                ok = ensure_bridge_start(self.engine.preferences)
                self.start_error.setText("Windows no dejó cambiar el inicio del puente móvil. Se reintenta al abrir el "
                                         "programa.")
                self.start_error.setVisible(not ok)
            self.background_changed.emit(checked)

        self.background.toggled.connect(background_toggled)
        card.add(self.background)
        card.add(background_note)
        card.add(self.start_error)
        card.add(self.windows_start)
        card.add(self.start_hidden)
        card.add(self.auto_motor)
        card.add(row(tray, None))
        set_background(self.background.isChecked())
        return card

    def build_civitai(self):
        card = Card("Personaje express y descargas", "Usa tu clave de API de Civitai para los archivos que la piden. "
                                                    "Se guarda solo en esta PC.", icon="download")
        self.civitai_key = QLineEdit(self.engine.preferences.value("civitai/clave", "", type=str),
                                     placeholderText="Pegá tu clave de API de Civitai")
        self.civitai_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.civitai_key.editingFinished.connect(
            lambda: self.engine.preferences.setValue("civitai/clave", self.civitai_key.text().strip()))
        show = QCheckBox("Mostrar")
        show.toggled.connect(lambda checked: self.civitai_key.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password))
        get = button("Obtener clave", "open", "ghost")
        get.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://civitai.com/user/account")))
        card.add(field("Clave de API", row(self.civitai_key, show, get, grow=0)))
        return card

    def build_gemini(self):
        from puente import gemini
        card = Card("Gemini, asistente del entrenador", "Busca en Google al personaje exacto, completa sus etiquetas mirando "
                    "el diseño oficial y compara la muestra de cada LoRA con él para corregir la ficha. A Google van el "
                    "nombre, las imágenes de referencia del dataset y esa muestra; lo que generás, solo si prendés «Pulir "
                    "con Gemini» en Crear; tu galería, nunca. "
                    "Funciona sin clave por el servicio de Kizuna, con un tope por día; con tu clave (queda en esta PC) "
                    "va directo a Google, con tu propio cupo.",
                    icon="search")
        self.gemini_key = QLineEdit(gemini.clave(), placeholderText="Pegá tu clave de API de Gemini")
        self.gemini_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.gemini_key.editingFinished.connect(self.save_gemini)
        show = QCheckBox("Mostrar")
        show.toggled.connect(lambda checked: self.gemini_key.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password))
        get = button("Obtener clave", "open", "ghost")
        get.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://aistudio.google.com/apikey")))
        self.gemini_on = QCheckBox("Usar Gemini al crear personajes")
        self.gemini_on.clicked.connect(lambda checked: gemini.guardar(gemini.clave(), checked))
        card.add(field("Clave de API", row(self.gemini_key, show, get, grow=0)))
        self.gemini_images = QCheckBox("Mandarle las imágenes de referencia y la muestra")
        self.gemini_images.setToolTip("Sin esto, Gemini solo recibe el nombre: busca, pero no etiqueta ni compara.")
        self.gemini_images.clicked.connect(gemini.guardar_imagenes)
        self.gemini_on.clicked.connect(lambda _checked: self.show_gemini())
        card.add(self.gemini_on)
        card.add(self.gemini_images)
        self.vault = button("Recuperar mis claves guardadas", "refresh", "ghost")
        self.vault.setToolTip("Hay una copia cifrada de tus claves. Con la clave de recuperación, el programa la abre solo.")
        self.vault.clicked.connect(self.open_vault)
        card.add(self.vault)
        self.show_gemini()
        return card

    def open_vault(self):
        from puente import boveda, gemini
        text, ok = QInputDialog.getText(self, "Recuperar claves", "Pegá tu clave de recuperación. Se pide una sola vez en esta PC.",
                                        QLineEdit.EchoMode.Password)
        if not ok or not text.strip():
            return
        try:
            done = boveda.recuperar(gemini._carpeta(), text)
        except (boveda.BovedaError, OSError, ValueError) as error:
            QMessageBox.warning(self, "Recuperar claves", str(error))
            return
        self.gemini_key.setText(gemini.clave())
        self.show_gemini()
        QMessageBox.information(self, "Recuperar claves", "\n".join(done) or "La copia cifrada quedó habilitada en esta PC.")

    def save_gemini(self):
        from puente import gemini
        key = self.gemini_key.text().strip()
        if key != gemini.clave():
            gemini.guardar(key, bool(key))
        self.show_gemini()

    def show_gemini(self):
        from puente import gemini
        state = gemini.estado()
        self.gemini_on.setEnabled(state["disponible"])
        self.gemini_key.setPlaceholderText("Opcional: ya funciona con el servicio de Kizuna" if state["servidor"]
                                           else "Pegá tu clave de API de Gemini")
        self.gemini_on.setChecked(state["activo"])
        self.gemini_images.setEnabled(state["activo"])
        self.gemini_images.setChecked(state["imagenes"])
        from puente import boveda
        self.vault.setVisible(boveda.pide_clave(gemini._carpeta()))

    def build_updates(self):
        card = Card("Actualizaciones", "Cuando sale una versión nueva en GitHub, se descarga, se instala sola y el "
                                       "programa se vuelve a abrir. Si estás generando, espera a que termine.",
                    icon="download")
        self.auto_update = QCheckBox("Actualizar automáticamente")
        self.auto_update.setStyleSheet("font-weight:600")
        self.update_status = label(f"Versión instalada: {VERSION}.", "muted", True)
        self.update_check = button("Buscar ahora", "refresh", "ghost")
        self.update_install = button("Instalar ahora", "download", "accent")
        self.update_install.hide()
        notes = button("Novedades", "open", "ghost", "Abre las versiones publicadas en GitHub")
        notes.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(
            (self.updater.release or {}).get("page") if getattr(self, "updater", None) and self.updater.release
            else "https://github.com/marcoscd2203/kizuna-image-forge/releases")))
        card.add(self.auto_update)
        card.add(row(self.update_status, self.update_check, self.update_install, notes, grow=0))
        if not getattr(sys, "frozen", False):
            card.add(label("En esta copia de desarrollo solo se busca; se instala sola en la versión instalada.",
                           "hint", True))
        return card

    def set_updater(self, updater):
        self.updater = updater
        self.auto_update.setChecked(updater.auto())
        self.auto_update.toggled.connect(updater.set_auto)
        self.update_status.setText(updater.last_text)
        updater.status.connect(self.update_status.setText)
        updater.available.connect(lambda release: self.update_install.show())
        updater.installing.connect(lambda version: self.update_install.hide())
        self.update_check.clicked.connect(lambda: updater.check(manual=True))
        self.update_install.clicked.connect(lambda: updater.check(manual=True, install=True))

    # Limpieza ------------------------------------------------------------------------------------------------
    # Usa el mismo servicio que el celular: los dos ven el mismo análisis y nunca se limpia dos veces a la vez.
    def build_cleanup(self):
        card = Card("Limpieza", "Busca cachés y archivos que sobran y modelos sin comprimir. Lo marcado es seguro: el "
                                "programa lo vuelve a armar si hace falta, o solo se comprime; lo demás revisalo: va a "
                                "la Papelera de reciclaje.", icon="delete")
        preferences = self.engine.preferences
        self.cleanup_auto = QCheckBox("Revisar cada semana y avisarme si hay más de 500 MB para limpiar")
        self.cleanup_auto.setChecked(preferences.value("limpieza/avisar", True, type=bool))
        self.cleanup_auto.toggled.connect(lambda checked: preferences.setValue("limpieza/avisar", checked))
        self.cleanup_self = QCheckBox("Limpiar sola lo seguro en esa revisión, sin preguntarme")
        self.cleanup_self.setToolTip("Solo lo marcado como seguro (cachés, temporales, restos). Lo que va a la "
                                     "Papelera de reciclaje siempre espera a que lo revises.")
        self.cleanup_self.setChecked(preferences.value("limpieza/auto", False, type=bool))
        self.cleanup_self.toggled.connect(lambda checked: preferences.setValue("limpieza/auto", checked))
        self.cleanup_self.setEnabled(self.cleanup_auto.isChecked())
        self.cleanup_auto.toggled.connect(self.cleanup_self.setEnabled)
        self.cleanup_status = label("Todavía no se analizó.", "muted", True)
        self.cleanup_alert = label("", "error", True)
        self.cleanup_alert.hide()
        self.cleanup_disk = label("", "hint", True)
        self.cleanup_scan = button("Analizar", "refresh", "ghost")
        self.cleanup_scan.clicked.connect(lambda: self.analyze_cleanup(False))
        self.cleanup_run = button("Limpiar lo marcado", "delete", "accent")
        self.cleanup_run.clicked.connect(self.run_cleanup)
        self.cleanup_run.hide()
        self.cleanup_list = QVBoxLayout()
        self.cleanup_list.setSpacing(6)
        self.cleanup_checks = {}
        self.cleanup_found = []
        self._cleanup_shown = None
        self._cleanup_automatic = False
        card.add(self.cleanup_auto)
        card.add(self.cleanup_self)
        card.add(row(self.cleanup_status, self.cleanup_scan, self.cleanup_run, grow=0))
        card.add(self.cleanup_alert)
        card.add(self.cleanup_disk)
        card.body.addLayout(self.cleanup_list)
        self.cleanup_timer = QTimer(self, interval=700)   # mientras trabaja, muestra por dónde va
        self.cleanup_timer.timeout.connect(self.refresh_cleanup)
        limpieza.SERVICIO.oyentes.append(self.cleanup_event.emit)
        self.cleanup_event.connect(self.cleanup_changed)
        QTimer.singleShot(0, self.refresh_cleanup)
        return card

    def load_cleanup_settings(self):
        """El celular cambió los ajustes de limpieza: se muestran acá sin reabrir."""
        values = limpieza.ajustes(self.engine.preferences)
        for check, key in ((self.cleanup_auto, "avisar"), (self.cleanup_self, "auto")):
            check.blockSignals(True)
            check.setChecked(values[key])
            check.blockSignals(False)
        self.cleanup_self.setEnabled(values["avisar"])

    def cleanup_paths(self):
        return limpieza.rutas(self.engine, getattr(self.gallery, "folder", None))

    def analyze_cleanup(self, automatic=False):
        """Analiza en segundo plano; con `automatic` solo si toca (una vez por semana) y está activado. Si además
        está «Limpiar sola», borra lo seguro al terminar."""
        if limpieza.SERVICIO.ocupada():
            return
        preferences = self.engine.preferences
        if automatic:
            if not self.cleanup_auto.isChecked() or not limpieza.toca_analizar(preferences.value("limpieza/ultima", 0)):
                return
            preferences.setValue("limpieza/ultima", time.time())
        galeria, comfy, loras = self.cleanup_paths()
        keep = [limpieza.modelo_elegido(preferences)]
        self._cleanup_automatic = automatic
        if limpieza.SERVICIO.analizar(self.data_dir, galeria, comfy, loras, keep,
                                      auto=automatic and self.cleanup_self.isChecked()):
            self.refresh_cleanup()

    def cleanup_changed(self, event):
        self.refresh_cleanup()
        state = limpieza.SERVICIO.estado()
        if event == "auto":
            self._cleanup_automatic = False
            self.cleanup_cleaned.emit(state["texto"])
        elif event == "analizado" and self._cleanup_automatic:
            if self.cleanup_self.isChecked():
                return   # sigue la limpieza automática: avisa cuando termine
            self._cleanup_automatic = False
            recommended = sum(c["bytes"] for c in state["categorias"] if c["segura"])
            if recommended >= limpieza.AVISO:
                self.cleanup_suggested.emit(recommended)

    def refresh_cleanup(self):
        state = limpieza.SERVICIO.estado()
        busy = state["estado"] in ("analizando", "limpiando")
        if busy and not self.cleanup_timer.isActive():
            self.cleanup_timer.start()
        elif not busy:
            self.cleanup_timer.stop()
        self.cleanup_scan.setEnabled(not busy)
        self.cleanup_alert.setText(state["alerta"])
        self.cleanup_alert.setVisible(bool(state["alerta"]))
        if state["libre"]:
            self.cleanup_disk.setText(state["libre"])
        shown = (state["hora"], tuple(c["clave"] for c in state["categorias"]))
        if not busy and shown != self._cleanup_shown and state["estado"] != "nada":
            self._cleanup_shown = shown
            self.show_cleanup(state["categorias"])
        if busy:
            self.cleanup_run.setEnabled(False)
            self.cleanup_status.setText(state["texto"])
        elif state["texto"] and (not self.cleanup_found or state["texto"].startswith(("Listo", "Limpieza"))):
            self.cleanup_status.setText(state["texto"])
            self.cleanup_run.setEnabled(any(check.isChecked() for check in self.cleanup_checks.values()))
        else:
            self.update_cleanup_total()

    def show_cleanup(self, found):
        self.cleanup_found = found
        while self.cleanup_list.count():
            item = self.cleanup_list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.cleanup_checks = {}
        for c in found:
            check = QCheckBox(f"{c['nombre']} · {c['tamano']} ({c['cantidad']})")
            check.setChecked(c["segura"])
            check.setToolTip(c["detalle"])
            check.toggled.connect(self.update_cleanup_total)
            self.cleanup_checks[c["clave"]] = check
            self.cleanup_list.addWidget(check)
            text = c["detalle"]
            sample = [m["nombre"] + f" ({m['tamano']}" + (f", {m['motivo']}" if m.get("motivo") else "") + ")"
                      for m in c.get("muestra", []) if m["tamano"] != "0 MB" or m.get("motivo")]
            if sample and c["cantidad"] > 0:
                text += "\nLo más pesado: " + " · ".join(sample)
            hint = label(text, "hint", True)
            hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.cleanup_list.addWidget(hint)
        self.cleanup_run.setVisible(bool(found))

    def update_cleanup_total(self):
        chosen = sum(c["bytes"] for c in self.cleanup_found
                     if self.cleanup_checks.get(c["clave"]) and self.cleanup_checks[c["clave"]].isChecked())
        total = sum(c["bytes"] for c in self.cleanup_found)
        if self.cleanup_found:
            self.cleanup_status.setText(f"Se pueden liberar {limpieza.texto_mb(total)}; lo marcado son "
                                        f"{limpieza.texto_mb(chosen)}.")
        self.cleanup_run.setEnabled(chosen > 0 and not limpieza.SERVICIO.ocupada())

    def run_cleanup(self):
        keys = {k for k, check in self.cleanup_checks.items() if check.isChecked()}
        if not keys:
            return
        _, comfy, _ = self.cleanup_paths()
        self.cleanup_found = []
        if limpieza.SERVICIO.limpiar(keys, self.data_dir, comfy):
            self.refresh_cleanup()

    def build_backup(self):
        card = Card("Respaldo en GitHub", "Guarda tus LoRA, tus opciones de Escena y las claves cifradas en tu repositorio "
                    "privado, y las trae de vuelta si se pierden. Lo que ya está subido y es idéntico se saltea.", icon="download")
        self.backup_state = label("Tocá «Comparar» para ver qué falta subir o restaurar.", "muted", True)
        self.backup_civitai = QCheckBox("Subir también las LoRA descargadas de Civitai")
        self.backup_replace = QCheckBox("Al restaurar, reemplazar también lo que es distinto en esta PC")
        self.backup_replace.setToolTip("Sin esto solo vuelve lo que falta. Las LoRA reemplazadas van a la Papelera de reciclaje.")
        names = (("Comparar", "refresh", "ghost", lambda: self.backup_send("comparar")),
                 ("Subir todo", "check", "accent", lambda: self.backup_send("subir", civitai=self.backup_civitai.isChecked())),
                 ("Subir solo Escena y claves", "check", "ghost", lambda: self.backup_send("subir", loras=False)))
        self.backup_buttons = []

        def add(specs):
            made = []
            for text, icon, kind, action in specs:
                made.append(button(text, icon, kind))
                made[-1].clicked.connect(lambda _checked=False, action=action: action())
            self.backup_buttons += made
            return made
        card.add(self.backup_state)
        card.add(row(*add(names), None))
        card.add(self.backup_civitai)
        card.add(row(*add((
            ("Restaurar LoRA", "download", "ghost", lambda: self.backup_restore("restaurar", "las LoRA")),
            ("Restaurar Escena", "download", "ghost", lambda: self.backup_restore("restaurar_escena", "las opciones de Escena")),
            ("Restaurar claves", "download", "ghost", self.backup_keys))), None))
        card.add(self.backup_replace)
        self.backup_stop = button("Detener", "stop", "ghost")
        self.backup_stop.clicked.connect(lambda: self.backup_send("detener"))
        token = button("Clave de acceso de GitHub", "open", "ghost", "Solo hace falta si esta PC no tiene sesión de GitHub CLI")
        token.clicked.connect(self.backup_token)
        card.add(row(self.backup_stop, token, None))
        self.backup_stop.hide()
        self.backup_timer = QTimer(self, interval=1000)
        self.backup_timer.timeout.connect(self.show_backup)
        return card

    def backup_send(self, action, **body):
        def done(ok, data):
            if not ok:
                QMessageBox.warning(self, "Respaldo en GitHub", data.get("error") or "El programa no respondió: probá de nuevo.")
            self.show_backup()
        self.studio.request("/api/respaldo/" + action, done, body)

    def backup_restore(self, action, what):
        replace = self.backup_replace.isChecked()
        text = (f"Se traen de GitHub {what} que faltan" + (" y se reemplaza lo que es distinto en esta PC." if replace
                else ". Lo que ya está en esta PC no se toca."))
        if QMessageBox.question(self, "Restaurar", text + "\n\n¿Seguimos?") == QMessageBox.StandardButton.Yes:
            self.backup_send(action, reemplazar=replace)

    def backup_keys(self):
        from puente import boveda, respaldo
        text = ""
        if not boveda.secretos_posibles(self.data_dir):
            text, ok = QInputDialog.getText(self, "Restaurar claves", "Pegá tu clave de recuperación. Se pide una sola vez en "
                                            "esta PC.", QLineEdit.EchoMode.Password)
            if not ok or not text.strip():
                return
        elif QMessageBox.question(self, "Restaurar claves", "La clave de Gemini de la copia reemplaza a la de esta PC.\n\n"
                                  "¿Seguimos?") != QMessageBox.StandardButton.Yes:
            return
        respaldo.SERVICIO.restaurar_claves(self.data_dir, text)
        self.show_backup()

    def backup_token(self):
        from puente import boveda, respaldo
        text, ok = QInputDialog.getText(self, "Clave de acceso de GitHub", "Pegá un token de GitHub con permiso para tus "
                                        "repositorios privados.\nQueda cifrado en esta PC. Vacío: borra el guardado.",
                                        QLineEdit.EchoMode.Password)
        if ok:
            try:
                respaldo.guardar_token(self.data_dir, text)
            except (OSError, boveda.BovedaError):
                QMessageBox.warning(self, "Clave de acceso de GitHub", "No se pudo guardar la clave.")

    def show_backup(self):
        from puente import respaldo
        state = respaldo.SERVICIO.estado()
        working = state["estado"] == "trabajando"
        if state["estado"] == "nada":
            return
        for item in self.backup_buttons:
            item.setEnabled(not working)
        self.backup_stop.setVisible(working)
        self.backup_state.setText(respaldo.en_palabras(state))
        if working:
            self.backup_timer.start()
        elif self.backup_timer.isActive():
            self.backup_timer.stop()
            self.refresh_values()

    def build_repair(self):
        card = Card("Reparación automática", "El programa se revisa solo y arregla lo que falla: datos dañados, motor caído, LoRA "
                    "cortadas, firewall, inicio con Windows y poco espacio.", icon="check")
        self.repair_button = button("Reparar todo", "check", "accent", "Revisa todas las funciones ahora y repara lo que haga falta")
        self.repair_button.clicked.connect(self.repair_all)
        self.repair_report = label("", "muted", True)
        card.add(row(self.repair_button, None))
        card.add(self.repair_report)
        return card

    def repair_all(self):
        self.repair_button.setEnabled(False)
        self.repair_report.setText("Revisando todo…")

        def done(ok, data):
            self.repair_button.setEnabled(True)
            if not ok:
                self.repair_report.setText(data.get("error") or "El puente no respondió: cerrá y abrí el programa.")
                return
            lines = ["✓ " + t for t in data.get("reparado") or []] + ["• " + t for t in data.get("pendiente") or []]
            self.repair_report.setText("\n".join(lines) or "Todo está bien: no hizo falta reparar nada.")

        self.studio.request("/api/reparar", done, {"a_fondo": True}, timeout=120_000)

    def build_about(self):
        card = Card("Acerca de", icon="info")
        data = button("Carpeta de datos", "folder", "ghost")
        data.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.data_dir))))
        credits = button("Créditos", "info", "ghost", "Los proyectos, modelos y datos en los que se apoya la app")
        credits.clicked.connect(self.show_credits)
        card.add(row(label(f"Kizuna Image Forge {VERSION} · puente local en el puerto {red.HTTP_PORT}", "muted"), None,
                     credits, data))
        return card

    def show_credits(self):
        """Créditos (android/assets/creditos.json, el mismo de la APK y el setup). Los enlaces abren el navegador."""
        from PySide6.QtWidgets import QDialog, QHBoxLayout, QTextBrowser
        from windows import tema
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Créditos · Kizuna Image Forge {VERSION}")
        box = QVBoxLayout(dialog)
        box.setContentsMargins(20, 18, 20, 16)
        view = QTextBrowser()
        view.setOpenExternalLinks(True)
        view.setStyleSheet(f"QTextBrowser {{ background: {tema.CARD}; border: 1px solid {tema.BORDER}; "
                           "border-radius: 10px; padding: 10px; }")
        view.setHtml(creditos.como_html(acento=tema.ACCENT_HOVER, suave=tema.MUTED))
        box.addWidget(view, 1)
        buttons = QHBoxLayout()
        buttons.addStretch()
        close = button("Cerrar", None, "ghost")
        close.clicked.connect(dialog.accept)
        buttons.addWidget(close)
        box.addLayout(buttons)
        dialog.resize(560, 640)
        dialog.exec()

    def refresh_values(self):
        """Lo que también se cambia desde el asistente o el celular se vuelve a leer, para no mostrar (ni guardar
        encima) un valor viejo."""
        from puente.biblioteca import unsaved_cleanup
        self.auto_motor.setChecked(self.engine.auto_start())
        folder = str(self.gallery.folder)
        if folder != self.folder_shown:   # cambió afuera; si no, se respeta lo que se esté escribiendo
            self.folder_shown = folder
            self.folder.setText(folder)
        if not self.civitai_key.hasFocus():
            self.civitai_key.setText(self.engine.preferences.value("civitai/clave", "", type=str))
        if not self.gemini_key.hasFocus():   # también se carga desde el celular o la ventana de nombres
            from puente import gemini
            self.gemini_key.setText(gemini.clave())
            self.show_gemini()
        self.show_backup()   # también se maneja desde el celular
        self.unsaved_cleanup.blockSignals(True)
        self.unsaved_cleanup.setCurrentIndex(max(0, self.unsaved_cleanup.findData(unsaved_cleanup(self.data_dir))))
        self.unsaved_cleanup.blockSignals(False)

    def showEvent(self, event):
        super().showEvent(event)
        self.show_addresses()
        self.refresh_values()
        if not self.diagnosed_once:
            self.diagnosed_once = True
            self.connection.diagnose()
