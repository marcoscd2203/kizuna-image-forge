"""Actualizador automático desde GitHub.

Busca la última release de marcoscd2203/kizuna-image-forge, descarga su setup, comprueba el SHA-256 que publica GitHub
y lo instala en silencio. Funciona de dos formas:

- Con el programa abierto (ventana o bandeja): revisa al rato de abrir y cada 4 horas. Espera a que no haya una
  generación ni un entrenamiento en curso, cierra el programa, el setup lo actualiza y lo vuelve a abrir igual que
  estaba (ventana, bandeja o solo el puente).
- Con el programa cerrado: la tarea programada «Kizuna Image Forge (actualizador)», que crea el setup, corre
  `KizunaImageForge.exe --actualizar` al iniciar sesión y cada 6 horas. Si el programa está abierto no hace nada
  (se encarga él).

El programa y el setup corren como administrador, así que la instalación no pide permiso.

Compilaciones locales (sin GitHub): `compilar.py instalar` deja el setup en «actualizaciones/locales» y avisa con
SIGNAL_LOCAL. El programa (administrador) lo instala sin el permiso de Windows (UAC) cuando no hay generación ni
entrenamiento, sin avisos. Solo acepta «KizunaImageForge-Setup-X.Y.Z.exe» de esa carpeta con una versión mayor a la
instalada; el mensaje no trae rutas. Si el aviso no llega, lo encuentra al abrirse y cada 5 minutos.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QTimer, Signal

from windows.version import VERSION

REPO = "marcoscd2203/kizuna-image-forge"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES = f"https://github.com/{REPO}/releases"
SETUP_NAME = re.compile(r"^(KizunaImageForge|AnimeStudioNuevo)-Setup-[\d.]+(-completo)?\.exe$", re.IGNORECASE)
PREF_AUTO = "actualizaciones/automaticas"
TASK_NAME = "Kizuna Image Forge (actualizador)"
OLD_TASK_NAME = "Anime Studio Nuevo (actualizador)"  # nombre hasta 1.6.40
FIRST_CHECK_MS = 30_000
# Con la actualización automática apagada: si nadie toca «Instalar ahora», se instala sola pasado este tiempo.
INSTALL_ANYWAY_MS = 5 * 60_000
# Cada 5 minutos: mira la redirección de la página web (latest_tag), que no gasta el límite de la API. Además
# compilar.py avisa al programa abierto apenas publica (ver SIGNAL_CHECK).
CHECK_EVERY_MS = 5 * 60 * 1000
SIGNAL_CHECK = b"buscar-actualizacion"
SIGNAL_LOCAL = b"instalar-local"
LOCAL_SETUP = re.compile(r"^KizunaImageForge-Setup-(\d+\.\d+\.\d+)\.exe$", re.IGNORECASE)
LOCAL_FIRST_MS = 15_000       # al abrirse, mira si quedó una compilación local esperando
BUSY_RETRY_MS = 3000          # mientras se genera o entrena, se mira cada 3 s si ya terminó
AFTER_BUSY_MS = 10_000        # al terminar, unos segundos de aviso antes de cerrar e instalar


class UpdateError(Exception):
    pass


def frozen():
    return bool(getattr(sys, "frozen", False))


def data_folder():
    from windows import rutas
    return rutas.datos()


def downloads_folder():
    return data_folder() / "actualizaciones"


def local_folder():
    return downloads_folder() / "locales"


def local_setup():
    """(versión, ruta) de la compilación local más nueva que la instalada, o None. Borra las que ya no sirven
    (versión igual o menor). Solo «KizunaImageForge-Setup-X.Y.Z.exe» de actualizaciones/locales."""
    folder = local_folder()
    if not folder.is_dir():
        return None
    candidates = []
    for path in folder.iterdir():
        match = LOCAL_SETUP.match(path.name)
        if not match or not path.is_file():
            continue
        if newer(match.group(1)) and path.stat().st_size > 1_000_000:
            candidates.append((parse_version(match.group(1)), match.group(1), path))
        else:
            try:
                path.unlink()
            except OSError:
                pass
    if not candidates:
        return None
    _, version, path = max(candidates)
    return version, path


def parse_version(text):
    numbers = re.findall(r"\d+", str(text or ""))
    return tuple(int(number) for number in numbers[:4])


def newer(version, current=VERSION):
    return bool(parse_version(version)) and parse_version(version) > parse_version(current)


LATEST_PAGE = f"https://github.com/{REPO}/releases/latest"
_cache = {"tag": "", "release": None}


def _open(url, timeout, method="GET"):
    request = urllib.request.Request(url, method=method, headers={"User-Agent": "KizunaImageForge-Actualizador",
                                                                  "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(request, timeout=timeout)


def latest_tag(timeout=20):
    """Etiqueta de la última release (sin borradores ni prereleases), o "" si no hay ninguna.
    Mira a dónde redirige la página web: no gasta el límite de 60 consultas por hora de la API."""
    try:
        with _open(LATEST_PAGE, timeout, method="HEAD") as response:
            final = response.geturl()
    except (OSError, ValueError) as error:
        raise UpdateError("No se pudo consultar GitHub (¿sin internet?).") from error
    match = re.search(r"/releases/tag/([^/?#]+)$", final)
    return urllib.parse.unquote(match.group(1)) if match else ""


def _from_tag(tag):
    """Datos armados solo con la etiqueta, para cuando la API no responde (límite de consultas)."""
    version = ".".join(map(str, parse_version(tag)))
    name = f"KizunaImageForge-Setup-{version}.exe"
    return dict(version=version, tag=tag, name=name, url=f"{RELEASES}/download/{tag}/{name}", size=0, sha256="",
                page=f"{RELEASES}/tag/{tag}", notes="")


def _from_api(timeout):
    try:
        with _open(API, timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise UpdateError(f"GitHub respondió {error.code}.") from error
    except (OSError, ValueError) as error:
        raise UpdateError("No se pudo consultar GitHub (¿sin internet?).") from error
    return _parse(data)


def latest_release(timeout=20):
    """Datos de la última release con setup, o None si no hay. UpdateError si no se pudo consultar.
    La API (tamaño, SHA-256 y novedades) se consulta una sola vez por versión nueva."""
    tag = latest_tag(timeout)
    if not tag:
        return None
    if _cache["tag"] == tag:
        return _cache["release"]
    if not newer(tag):
        release = _from_tag(tag)
    else:
        try:
            release = _from_api(timeout)
        except UpdateError:
            return _from_tag(tag)   # avisa igual; la próxima revisión vuelve a probar la API
        if not release or release["tag"] != tag:
            return _from_tag(tag)   # la API todavía no ve la release nueva
    _cache.update(tag=tag, release=release)
    return release


def _parse(data):
    if data.get("draft") or data.get("prerelease"):
        return None
    # El nombre nuevo primero; el de «AnimeStudioNuevo» es una copia idéntica para los programas viejos.
    for asset in sorted(data.get("assets") or [], key=lambda item: not str(item.get("name", "")).startswith("Kizuna")):
        # «starter»: el archivo todavía se está subiendo; bajarlo da un setup cortado.
        if SETUP_NAME.match(str(asset.get("name", ""))) and asset.get("state", "uploaded") == "uploaded":
            digest = str(asset.get("digest") or "")
            return dict(version=".".join(map(str, parse_version(data.get("tag_name")))), tag=data.get("tag_name", ""),
                        name=asset["name"], url=asset["browser_download_url"], size=int(asset.get("size") or 0),
                        sha256=digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else "",
                        page=data.get("html_url") or RELEASES, notes=str(data.get("body") or ""))
    return None


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _valid(path, release):
    if not path.is_file() or (release["size"] and path.stat().st_size != release["size"]):
        return False
    return not release["sha256"] or _sha256(path) == release["sha256"]


def download(release, progress=None, timeout=60, attempts=8):
    """Baja el setup (o reusa uno ya bajado y válido) y devuelve su ruta. Si la conexión se corta, sigue desde
    donde quedó (Range) en lugar de empezar de nuevo los ~180 MB."""
    folder = downloads_folder()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / release["name"]
    if _valid(target, release):
        return target
    partial = target.with_suffix(".parcial")
    total = release["size"] or 0
    for attempt in range(attempts):
        done = partial.stat().st_size if partial.is_file() else 0
        if total and done >= total:
            break
        request = urllib.request.Request(release["url"], headers={"User-Agent": "KizunaImageForge-Actualizador",
                                                                  **({"Range": f"bytes={done}-"} if done else {})})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                if done and response.status != 206:
                    done = 0  # el servidor no reanuda: se empieza de nuevo
                length = int(response.headers.get("Content-Length") or 0)
                total = total or (done + length if length else 0)
                with open(partial, "ab" if done else "wb") as file:
                    for chunk in iter(lambda: response.read(1 << 20), b""):
                        file.write(chunk)
                        done += len(chunk)
                        if progress:
                            progress(done, total)
            if not total or done >= total:
                break
        except urllib.error.HTTPError as error:
            if error.code == 416 and total and done >= total:
                break
            if error.code == 404:
                # la release recién publicada todavía está subiendo el setup: se reintenta en la próxima revisión
                partial.unlink(missing_ok=True)
                raise UpdateError("La versión nueva todavía se está publicando; se descarga en la próxima revisión.") from error
            if attempt == attempts - 1:
                raise UpdateError("Se cortó la descarga de la actualización.") from error
        except OSError as error:
            if attempt == attempts - 1:
                raise UpdateError("Se cortó la descarga de la actualización; se sigue desde ahí en la próxima revisión.") from error
        time.sleep(min(30, 2 ** attempt))
    if not _valid(partial, release):
        partial.unlink(missing_ok=True)
        raise UpdateError("El setup descargado no coincide con el publicado en GitHub; se descartó.")
    partial.replace(target)
    return target


def clean_downloads(keep=None):
    folder = downloads_folder()
    if not folder.is_dir():
        return
    for path in folder.iterdir():
        # solo los setups bajados: los registros (traspaso.log, setup.log) y las carpetas quedan
        if path.is_file() and path.suffix.lower() not in (".log", ".txt") and (keep is None or path.name != keep):
            try:
                path.unlink()
            except OSError:
                pass


def traspaso(texto):
    """Anota cada paso de la instalación en actualizaciones/traspaso.log (para saber dónde se cortó una)."""
    try:
        with open(downloads_folder() / "traspaso.log", "a", encoding="utf-8") as archivo:
            archivo.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} · {VERSION} · pid {os.getpid()} · {texto}\n")
    except OSError:
        pass


def _ps(texto):
    return "'" + str(texto).replace("'", "''") + "'"


def _vigilante(setup, arguments, pid):
    """La línea de PowerShell (oculta, codificada) que espera a que el programa (pid) termine de cerrarse del todo y
    recién ahí abre el setup. El 11-12-2026 el programa se cayó tres veces seguidas (access violation en el bucle de
    Qt) porque se cerraba a la vez que el setup intentaba cerrarlo a la fuerza, y el setup no llegaba a instalar."""
    import base64
    log = downloads_folder() / "traspaso.log"
    script = (f"$p={int(pid)}; $log={_ps(log)};"
              " try { Wait-Process -Id $p -Timeout 120 -ErrorAction Stop } catch {};"
              " if (Get-Process -Id $p -ErrorAction SilentlyContinue) { Stop-Process -Id $p -Force -ErrorAction SilentlyContinue;"
              " Start-Sleep -Seconds 3 };"
              " Start-Sleep -Seconds 2;"
              " Add-Content -LiteralPath $log -Encoding UTF8 -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') +"
              f" ' · vigilante · el programa ya cerró: abre el setup');"
              f" Start-Process -FilePath {_ps(setup)} -ArgumentList {_ps(' '.join(arguments))}"
              f" -WorkingDirectory {_ps(Path(setup).parent)} -WindowStyle Hidden")
    codificado = base64.b64encode(script.encode("utf-16-le")).decode()
    return f'powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -EncodedCommand {codificado}'


def run_setup(setup, open_as="", wait_pid=None):
    """Lanza el setup en silencio. open_as: ventana, bandeja, puente o "" (no abrir nada al terminar). Con wait_pid,
    el setup recién arranca cuando ese proceso (el programa) terminó de cerrarse: lo espera un vigilante aparte."""
    log = downloads_folder() / "setup.log"
    arguments = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/FORCECLOSEAPPLICATIONS",
                 f'/LOG="{log}"', "/ACTUALIZACION"] + ([f"/ABRIR={open_as}"] if open_as else [])
    if getattr(sys, "frozen", False):
        # Se instala sobre esta misma carpeta: una portable no queda registrada en Windows y el setup no la
        # encontraría solo; /PORTABLE=1 la mantiene portable (sin desinstalador, tareas ni menú Inicio).
        from windows import rutas
        arguments.append(f'/DIR="{rutas.programa()}"')
        if rutas.portable():
            arguments.append("/PORTABLE=1")
    if _admin():
        comando = _vigilante(setup, arguments, wait_pid) if wait_pid else f'"{setup}" ' + " ".join(arguments)
        if _launch_outside_job(comando, setup.parent):
            traspaso("setup encargado fuera del grupo de la tarea" + (" (vigilante)" if wait_pid else ""))
            return
        if _launch_with_wmi(comando, setup.parent):
            traspaso("setup encargado por WMI" + (" (vigilante)" if wait_pid else ""))
            return
        traspaso("no se pudo lanzar fuera del grupo: se pide permiso")
    # «runas»: si el programa no es administrador, Windows pide permiso.
    os.startfile(str(setup), "runas", " ".join(arguments), str(setup.parent), 0)


def _admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# Abierto por la tarea programada, el programa corre dentro del grupo de procesos (job) de la tarea: cuando el setup
# lo cierra, la tarea termina y Windows mata todo el grupo, setup incluido (el registro quedaba cortado en «Shutting
# down applications»). Por eso el setup se lanza fuera del grupo: primero saliéndose del job y, si el job no lo
# permite, creándolo con WMI (el proceso lo crea el servicio de WMI, fuera de cualquier job, con los mismos permisos).
def _launch_outside_job(command, folder):
    # BREAKAWAY_FROM_JOB con consola oculta: sin consola (DETACHED_PROCESS) el PowerShell del vigilante no corría
    flags = 0x01000000 | subprocess.CREATE_NO_WINDOW
    try:
        proceso = subprocess.Popen(command, cwd=str(folder), creationflags=flags,
                                   close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
        try:   # el apagado del programa cierra todo lo que abrió: esto no (si no, el setup nunca arranca)
            from puente.procesos import PROTEGIDOS
            PROTEGIDOS.add(proceso.pid)
        except ImportError:
            pass
        return True
    except OSError:
        return False


def _launch_with_wmi(command, folder, hidden=True):
    # hidden=False para el propio programa: con ShowWindow=0 Windows también escondería su primera ventana
    show = "@{ShowWindow=[uint16]0}" if hidden else "@{}"
    script = (f"$s = New-CimInstance -ClassName Win32_ProcessStartup -Property {show} -ClientOnly;"
              " $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=$env:KIF_SETUP;"
              " CurrentDirectory=$env:KIF_CARPETA; ProcessStartupInformation=$s}; exit $r.ReturnValue")
    try:
        result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                                env=dict(os.environ, KIF_SETUP=command, KIF_CARPETA=str(folder)),
                                capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def auto_enabled(preferences=None):
    if preferences is None:
        preferences = QSettings(str(data_folder() / "preferencias.ini"), QSettings.Format.IniFormat)
    return preferences.value(PREF_AUTO, True, type=bool)


# Tarea programada (la crea el setup con --registrar-actualizador) ------------------------------------------------
TASK_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Instala solo las versiones nuevas de Kizuna Image Forge publicadas en GitHub.</Description></RegistrationInfo>
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled><UserId>{user}</UserId><Delay>PT3M</Delay></LogonTrigger>
    <CalendarTrigger><StartBoundary>2026-01-01T12:00:00</StartBoundary><Enabled>true</Enabled>
      <Repetition><Interval>PT6H</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>
  </Triggers>
  <Principals><Principal id="Author"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType>
    <RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author"><Exec><Command>{exe}</Command><Arguments>--actualizar</Arguments></Exec></Actions>
</Task>
"""


def _schtasks(*args):
    return subprocess.run(["schtasks", *args], capture_output=True, text=True, errors="replace",
                          creationflags=subprocess.CREATE_NO_WINDOW)


def register_task(exe=None):
    exe = str(exe or Path(sys.executable))
    user = f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".lstrip("\\")
    escape = lambda text: text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    xml = Path(os.environ.get("TEMP", ".")) / "anime_studio_actualizador.xml"
    xml.write_text(TASK_XML.format(user=escape(user), exe=escape(exe)), encoding="utf-16")
    try:
        ok = _schtasks("/Create", "/TN", TASK_NAME, "/XML", str(xml), "/F").returncode == 0
    finally:
        xml.unlink(missing_ok=True)
    if ok:
        _schtasks("/Delete", "/TN", OLD_TASK_NAME, "/F")
    return ok


def task_registered():
    return _schtasks("/Query", "/TN", TASK_NAME).returncode == 0


def unregister_task():
    _schtasks("/Delete", "/TN", TASK_NAME, "/F")


# Sin ventana: la tarea programada ------------------------------------------------------------------------------
def _en_transicion():
    """True si hay otra copia del programa o un setup corriendo: arrancando, cerrándose o instalando."""
    from puente.procesos import con_nombre
    return bool(con_nombre(Path(sys.executable).name, "KizunaImageForge-Setup", "AnimeStudioNuevo-Setup"))


def _esperar_transicion(program_running, bridge_running, limite=120, quieto=8, pausa=1.0):
    """Espera a que el programa que está arrancando, cerrándose o instalándose termine. Devuelve "programa" si quedó
    abierto, "puente" si atiende el puente, "colgado" si sigue ahí sin contestar y "" si no hay nada.
    El 24-12-2026 la 1.6.238 llegó en el mismo segundo en que el setup de la 1.6.236 reabría el programa: como todavía
    no contestaba, se lo dio por cerrado, el setup lo cortó y no lo volvió a abrir (el celular quedó sin puente)."""
    visto, ultimo, fin = False, time.monotonic(), time.monotonic() + limite
    while True:
        if program_running():
            return "programa"
        if bridge_running():
            return "puente"
        ahora = time.monotonic()
        if _en_transicion():
            visto, ultimo = True, ahora
        elif not visto or ahora - ultimo >= quieto:   # entre el cierre y el setup pasan unos segundos sin nadie
            return ""
        if ahora >= fin:
            return "colgado"
        time.sleep(pausa)


def headless(program_running, bridge_running, bridge_busy=lambda: False):
    """Modo --actualizar. Devuelve el código de salida. program_running/bridge_running/bridge_busy: funciones sin
    argumentos. Si el puente está generando para el celular, no instala: la tarea vuelve a probar en la próxima vuelta."""
    if not frozen():
        return 0
    estado = _esperar_transicion(program_running, bridge_running)
    if estado == "programa":
        return 0          # abierto, él mismo encuentra la versión nueva y vuelve a abrirse como estaba
    # Colgado: el setup lo cierra, pero algo tiene que quedar abierto para el celular.
    abrir = lambda: "puente" if estado == "colgado" or bridge_running() else ""
    if estado == "colgado":
        traspaso("el programa está abierto pero no contesta: se reabre el puente al terminar")
    local = local_setup()
    if local and not (bridge_running() and bridge_busy()):
        try:
            run_setup(local[1], abrir())
        except OSError:
            return 1
        return 0
    if not auto_enabled():
        return 0
    try:
        release = latest_release()
        if not release or not newer(release["version"]):
            clean_downloads()
            return 0
        setup = download(release)
        clean_downloads(keep=setup.name)
        if program_running() or (bridge_running() and bridge_busy()):
            return 0
        run_setup(setup, abrir())
    except (UpdateError, OSError):
        return 1
    return 0


# Con el programa abierto ---------------------------------------------------------------------------------------
class Updater(QObject):
    """Revisa, baja e instala. Las señales llegan al hilo de la ventana."""
    status = Signal(str)                 # texto para Ajustes
    available = Signal(dict)             # hay versión nueva (con la actualización automática apagada)
    found = Signal(dict, bool)           # versión nueva detectada (release, se instala sola): una vez por versión
    failed = Signal(str)                 # no se pudo buscar, bajar o abrir el setup
    installing = Signal(str)             # versión que se va a instalar: el programa se cierra
    waiting = Signal(str)                # versión lista, pero se está generando: se instala al terminar
    ready = Signal(str, int)             # terminó lo que se generaba: se instala en estos segundos
    _checked = Signal(object, str)       # release o None, error
    _downloaded = Signal(object, str)    # ruta o None, error

    def __init__(self, preferences, busy, open_as, quit_program, parent=None):
        super().__init__(parent)
        self.preferences = preferences
        self.busy = busy                  # () -> bool: generación o entrenamiento en curso
        self.open_as = open_as            # () -> "ventana" | "bandeja"
        self.quit_program = quit_program
        self.release = None
        self.setup = None
        self.working = False
        self.install_after = False
        self.announced = ""
        self.waited = False
        self.quiet = False                # compilación local: sin avisos (se instala igual, cuando no hay trabajo)
        self.last_text = f"Versión instalada: {VERSION}."
        self._checked.connect(self._on_checked)
        self._downloaded.connect(self._on_downloaded)
        self.anyway = QTimer(self, singleShot=True, interval=INSTALL_ANYWAY_MS)
        self.anyway.timeout.connect(lambda: self.check(manual=False, install=True))
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.check(manual=False))
        self.timer.timeout.connect(self.install_local)
        if frozen():
            QTimer.singleShot(LOCAL_FIRST_MS, self.install_local)
            QTimer.singleShot(FIRST_CHECK_MS, lambda: self.check(manual=False))
            self.timer.start(CHECK_EVERY_MS)

    def install_local(self):
        """Instala la compilación local que dejó «compilar.py instalar» (sin UAC: el programa ya es administrador).
        Espera igual que las de GitHub a que no haya generación ni entrenamiento. True si hay una para instalar."""
        if self.working or not frozen():
            return False
        local = local_setup()
        if not local:
            return False
        version, setup = local
        self.working, self.quiet, self.waited = True, True, False
        self.release = dict(version=version, tag=f"v{version}", name=setup.name, url="", size=0, sha256="",
                            page="", notes="")
        self.setup = setup
        self._say(f"Compilación local {version} lista: se instala cuando no haya nada generándose.")
        traspaso(f"aviso de compilación local {version}")
        self._install_when_idle()
        return True

    def auto(self):
        return auto_enabled(self.preferences)

    def set_auto(self, enabled):
        self.preferences.setValue(PREF_AUTO, bool(enabled))
        if enabled and self.release and newer(self.release["version"]):
            self.check(manual=False)

    def _say(self, text):
        self.last_text = text
        self.status.emit(text)

    def check(self, manual=True, install=False):
        """manual: lo pidió el usuario (avisa aunque no haya nada). install: instala aunque esté apagado lo automático."""
        if self.working:
            return
        self.working = True
        self.install_after = install or self.auto()
        if self.install_after:
            self.anyway.stop()
        self._say("Buscando actualizaciones en GitHub…")

        def work():
            try:
                self._checked.emit(latest_release(), "")
            except UpdateError as error:
                self._checked.emit(None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _on_checked(self, release, error):
        if error:
            self.working = False
            self._say(error)
            self.failed.emit(error)
            return
        if not release or not newer(release["version"]):
            self.working = False
            self.release = release
            clean_downloads()
            self._say(f"Tenés la última versión ({VERSION}).")
            return
        self.release = release
        will_install = self.install_after and frozen()
        if self.announced != release["version"]:
            self.announced = release["version"]
            self.found.emit(release, will_install)
        if not self.install_after:
            self.working = False
            if frozen() and not self.anyway.isActive():
                self.anyway.start()   # si en unos minutos nadie la instaló, se instala sola
            self._say(f"Hay una versión nueva: {release['version']}. Se instala sola en "
                      f"{INSTALL_ANYWAY_MS // 60_000} minutos si no la instalás antes.")
            self.available.emit(release)
            return
        if not frozen():
            self.working = False
            self._say(f"Hay una versión nueva ({release['version']}); se instala sola en la versión instalada.")
            return
        self._say(f"Descargando la versión {release['version']}…")

        def progress(done, total):
            if total:
                self.status.emit(f"Descargando la versión {release['version']}… {done * 100 // total} %")

        def work():
            try:
                self._downloaded.emit(download(release, progress), "")
            except (UpdateError, OSError) as error:
                self._downloaded.emit(None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def _on_downloaded(self, setup, error):
        if setup is None:
            self.working = False
            self._say(error or "No se pudo descargar la actualización.")
            self.failed.emit(self.last_text)
            return
        clean_downloads(keep=Path(setup).name)
        self.setup = Path(setup)
        self._install_when_idle()

    def _install_when_idle(self):
        """Nunca corta una generación ni un entrenamiento: espera a que termine, avisa y recién ahí instala."""
        version = self.release["version"]
        if self.busy():
            if not self.waited:
                self.waited = True
                self._say(f"La versión {version} ya está descargada: se instala cuando termine lo que se está "
                          "generando.")
                if not self.quiet:
                    self.waiting.emit(version)
            QTimer.singleShot(BUSY_RETRY_MS, self._install_when_idle)
            return
        if self.waited:
            self.waited = False
            seconds = AFTER_BUSY_MS // 1000
            self._say(f"Terminó la generación: el programa se actualiza a la {version} en {seconds} segundos.")
            if not self.quiet:
                self.ready.emit(version, seconds)
            QTimer.singleShot(AFTER_BUSY_MS, self._install_when_idle)
            return
        version = self.release["version"]
        self._say(f"Instalando la versión {version}…")
        traspaso(f"instala la {version} desde {self.setup}")
        try:
            # el setup espera a que el programa se cierre del todo (antes se pisaban y el programa se caía)
            run_setup(self.setup, self.open_as(), wait_pid=os.getpid())
        except OSError as error:
            self.working = False
            self._say(f"No se pudo abrir el setup: {error}")
            if not self.quiet:
                self.failed.emit(self.last_text)
            self.quiet = False
            return
        if not self.quiet:
            self.installing.emit(version)
        traspaso("el programa se cierra para que instale el setup")
        QTimer.singleShot(300, self.quit_program)
