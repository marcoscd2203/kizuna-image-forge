import json
import os
from pathlib import Path
import subprocess

from puente.comfy import EngineError
from puente.marca import motor_con_marca
from puente.procesos import pid_en_puerto, ruta, terminar


class ManagedMotor:
    def __init__(self, engine, log_path, brand=None):
        self.engine = engine
        self.brand = brand  # (icono .ico, versión): ComfyUI corre como KizunaImageForgeMotor.exe con ese icono
        self.log_path = log_path
        self.process = None
        self.closed = False
        self.ultimo = None   # con qué se encendió: la reparación lo vuelve a abrir si se cae (puente/reparar.py)

    def owns_process(self):
        return self.process is not None and self.process.poll() is None

    def start(self, interpreter, script):
        with self.engine.lock:
            if self.closed:
                raise EngineError("Kizuna Image Forge se está cerrando.", 409)
            if self.owns_process():
                return
            try:
                self.engine.request("/queue")
            except EngineError:
                pass
            else:
                raise EngineError(f"Ya hay un ComfyUI externo en el puerto {self.engine.port}.", 409)
            python = Path(interpreter).expanduser()
            main = Path(script).expanduser()
            if (not python.is_file() or python.name.lower() not in
                    ("python.exe", "pythonw.exe", "python", "python3")
                    or not main.is_file() or main.name.lower() != "main.py"):
                raise EngineError("Seleccioná el ejecutable de Python y el main.py de ComfyUI.", 400)
            executable = python.resolve()
            if self.brand:
                executable = motor_con_marca(executable, *self.brand)
            try:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("ab") as log:
                    self.process = subprocess.Popen(
                        [str(executable), "-u", str(main.resolve()), "--listen", "127.0.0.1",
                         "--port", str(self.engine.port), "--disable-auto-launch", *opciones_placa(python, main)],
                        cwd=main.resolve().parent, stdin=subprocess.DEVNULL, stdout=log,
                        stderr=subprocess.STDOUT,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                    )
            except OSError as error:
                raise EngineError(f"No se pudo iniciar ComfyUI. {error}") from error
            self.ultimo = (interpreter, script)
            self.resolve_lost_job()

    def stop(self):
        with self.engine.lock:
            self.ultimo = None
            if self.owns_process():
                try:
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        self.process.wait(timeout=3)
                except (OSError, subprocess.TimeoutExpired) as error:
                    raise EngineError("No se pudo apagar el proceso de ComfyUI.") from error
            elif self.process is None:
                self.stop_external()
            if self.process is not None:
                self.resolve_lost_job()
                self.process = None

    def stop_external(self):
        """Apaga un ComfyUI que no abrió este programa (quedó huérfano o se abrió con su .bat).

        Antes «Apagar» no hacía nada con él y respondía que sí: el motor seguía ocupando la GPU.
        """
        pid = pid_en_puerto(self.engine.port)
        if not pid:
            return  # no hay nada escuchando: ya está apagado
        name = Path(ruta(pid)).name.lower()
        if name not in ("python.exe", "pythonw.exe", "animestudiomotor.exe", "kizunaimageforgemotor.exe"):
            raise EngineError(f"El puerto {self.engine.port} lo usa otro programa ({name or 'desconocido'}). "
                              "Cerralo desde ahí.", 409)
        if not terminar(pid):
            raise EngineError("No se pudo apagar el ComfyUI que estaba abierto por fuera.")
        self.resolve_lost_job()

    def close(self):
        with self.engine.lock:
            self.closed = True
            self.stop()

    def resolve_lost_job(self):
        job = self.engine.job
        if job and job["estado"] in ("en_cola", "generando", "cancelando"):
            job["estado"] = "cancelada"

    def status(self, online):
        with self.engine.lock:
            if self.owns_process():
                return "administrado" if online else "iniciando"
            if self.process is not None:
                self.resolve_lost_job()
                if not online:
                    return "fallo"
                self.process = None
            return "externo" if online else "apagado"


def tiene_rtx():
    """True si hay una NVIDIA RTX, leída del registro: sin ventanas y sin arrancar nada."""
    try:
        import winreg
        clase = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, clase) as raiz:
            for i in range(winreg.QueryInfoKey(raiz)[0]):
                nombre = winreg.EnumKey(raiz, i)
                if not nombre.isdigit():
                    continue
                try:
                    with winreg.OpenKey(raiz, nombre) as placa:
                        if "RTX" in str(winreg.QueryValueEx(placa, "DriverDesc")[0]).upper():
                            return True
                except OSError:
                    continue
    except (ImportError, OSError):
        pass
    return False


def opciones_placa(python, main=None):
    """Banderas de ComfyUI según la placa: el perfil con que se instaló el motor (kizuna_motor.json) y, en las RTX, el
    cálculo en fp16. Medido el 23-12-2026 en una RTX 3070 Ti con Anima Turbo: de 2,05 a 2,71 pasos por segundo con la
    misma calidad. Las GTX quedan como siempre: en las 16xx, fp16 da imágenes negras."""
    try:
        perfil = json.loads((Path(python).resolve().parent.parent / "kizuna_motor.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        perfil = {}
    if isinstance(perfil, dict) and perfil.get("perfil") == "procesador":
        return ["--cpu"]
    try:   # un ComfyUI viejo no conoce la opción y no arrancaría
        conoce = main and "fp16_accumulation" in (Path(main).parent / "comfy" / "cli_args.py").read_text(encoding="utf-8")
    except (OSError, ValueError):
        conoce = False
    return ["--fast", "fp16_accumulation"] if conoce and tiene_rtx() else []
