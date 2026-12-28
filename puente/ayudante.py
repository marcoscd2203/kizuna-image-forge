"""El autocontrol ya abierto: un solo proceso revisa todas las imágenes en vez de abrir uno por cada una.

Cada imagen abría otro Python que volvía a cargar el etiquetador y el detector de caras (3 a 5 s antes de mirar nada).
Ahora se prepara mientras el motor dibuja la primera, atiende de a una y se cierra solo al quedar sin trabajo o si
empieza un entrenamiento (entrenador/autocontrol.py · servir). Si no arranca, puente/comfy.py abre uno por imagen.
"""
import json
import os
import subprocess
from threading import Lock, Thread


class Tarea:
    """Una imagen pedida al ayudante. Se usa como un proceso: poll() y kill()."""

    def __init__(self, ayudante, numero):
        self.ayudante, self.numero, self.hecha = ayudante, numero, False

    def poll(self):
        return 0 if self.hecha or not self.ayudante.vivo() else None

    def kill(self):
        self.ayudante.cerrar()


class Ayudante:
    def __init__(self):
        self.lock = Lock()
        self.process = None
        self.tareas = {}
        self.cuenta = 0

    def vivo(self):
        return self.process is not None and self.process.poll() is None

    def _escribir(self, dato):
        self.process.stdin.write((json.dumps(dato, ensure_ascii=False) + "\n").encode("utf-8"))
        self.process.stdin.flush()

    def _leer(self, process, tareas):
        for linea in process.stdout:
            try:
                numero = json.loads(linea).get("listo")
            except (ValueError, AttributeError):
                continue
            tarea = tareas.pop(numero, None)
            if tarea:
                tarea.hecha = True

    def preparar(self, python, script, herramientas, carpeta):
        """Lo abre si no está abierto y le pide que cargue los modelos. False si no se pudo."""
        with self.lock:
            try:
                if not self.vivo():
                    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
                    self.tareas = {}
                    self.process = subprocess.Popen(
                        [str(python), "-s", "-X", "utf8", str(script), "--servir", "--herramientas", str(herramientas)],
                        cwd=str(carpeta), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    Thread(target=self._leer, args=(self.process, self.tareas), daemon=True, name="ayudante").start()
                return True
            except OSError:
                self.process = None
                return False

    def pedir(self, argumentos):
        """La Tarea, o None si el ayudante no está: entonces se abre un proceso como siempre."""
        with self.lock:
            if not self.vivo():
                return None
            self.cuenta += 1
            tarea = self.tareas[self.cuenta] = Tarea(self, self.cuenta)
            try:
                self._escribir({"id": self.cuenta, "argumentos": argumentos})
            except (OSError, ValueError):
                self.tareas.pop(tarea.numero, None)
                return None
            return tarea

    def cerrar(self):
        with self.lock:
            if self.vivo():
                try:
                    self.process.kill()
                except OSError:
                    pass
            self.process = None
