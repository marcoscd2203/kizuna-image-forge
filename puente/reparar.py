"""Reparación automática (pedido del 26-12-2026): encuentra las fallas conocidas de cada función y las arregla sola.

Cada revisión mira una cosa, la arregla si hace falta y cuenta qué hizo. Corren al abrir, cada cinco minutos, apenas algo
falla y con el botón «Reparar todo» de la PC o de la app. Reglas: nada del usuario se borra (lo dañado se aparta en
«respaldo-auto/dañados»), nada se toca mientras se entrena y un arreglo que no sirve no se repite sin fin. Un error del
propio código no lo puede reescribir: el puente contesta igual, queda anotado en errores.log y se ve en el informe."""
import json
import os
import shutil
import struct
import time
import traceback
from pathlib import Path
from threading import Lock, Thread

CARPETA = "respaldo-auto"
CADA = 300             # segundos entre revisiones
SEGUIDO = 20           # tras una falla, no se revisa de nuevo antes de esto
MOTOR_TRABADO = 300    # motor abierto que no contesta
INTENTOS, VENTANA = 3, 900
DISCO_MINIMO = 3 * 1024 ** 3
AJENOS = ("entrenando.json", "relevo.json")   # marcas de otros procesos: no se copian ni se restauran


def _buenos(datos):
    return Path(datos) / CARPETA / "buenos"


def _sano(ruta):
    """El contenido si el archivo se puede leer; None si está dañado. OSError si no se deja abrir (ocupado)."""
    crudo = Path(ruta).read_bytes()
    if ruta.suffix == ".ini":
        return crudo if b"[" in crudo and b"\0" not in crudo else None
    try:
        leido = json.loads(crudo.decode("utf-8-sig"))
    except ValueError:
        return None
    if ruta.name == "personajes.json" and not isinstance(leido, list):
        return None
    return crudo


def _escribir(ruta, crudo):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_name(ruta.name + ".reparar.tmp")
    temporal.write_bytes(crudo)
    temporal.replace(ruta)


def _apartar(ruta, datos):
    destino = Path(datos) / CARPETA / "dañados" / f"{time.strftime('%Y%m%d-%H%M%S')}-{ruta.name}"
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ruta, destino)


def _nombre(ruta, datos):
    return "__".join(ruta.relative_to(datos).parts)


def restaurar(ruta, datos):
    """Vuelve un archivo dañado a su última copia buena. Devuelve qué hizo, o "" si estaba bien."""
    ruta, datos = Path(ruta), Path(datos)
    falta = not ruta.is_file()
    if falta and ruta.name != "personajes.json" or not falta and _sano(ruta) is not None:
        return ""
    copias = [_buenos(datos) / _nombre(ruta, datos)]
    if ruta.name == "personajes.json":
        copias += sorted(datos.glob("personajes.json.antes-*"), key=lambda p: p.stat().st_mtime, reverse=True)
    for copia in copias:
        try:
            # las «.antes-…» no terminan en .json: se leen con el criterio de personajes.json
            crudo = copia.read_bytes()
            if ruta.suffix == ".json":
                leido = json.loads(crudo.decode("utf-8-sig"))
                if ruta.name == "personajes.json" and not (isinstance(leido, list) and leido):
                    continue
            elif _sano(copia) is None:
                continue
        except (OSError, ValueError):
            continue
        if not falta:
            _apartar(ruta, datos)
        _escribir(ruta, crudo)
        return f"«{ruta.name}» {'faltaba' if falta else 'estaba dañado'}: vuelve la última copia buena"
    if falta or ruta.name == "personajes.json" or ruta.suffix == ".ini":
        return ""   # sin copia no se inventa nada; el original queda donde está
    _apartar(ruta, datos)
    ruta.unlink()
    return f"«{ruta.name}» estaba dañado y no había copia: se apartó y empieza de nuevo"


def archivos(datos):
    datos = Path(datos)
    lista = [p for p in datos.glob("*.json") if p.name not in AJENOS and "antes" not in p.name]
    if datos / "personajes.json" not in lista:
        lista.append(datos / "personajes.json")
    return [*lista, datos / "preferencias.ini", *(datos / "entrenamientos" / n for n in ("cola.json", "ajustes.json"))]


def revisar_datos(datos):
    """Repara los archivos dañados y guarda copia de los sanos que cambiaron."""
    hecho, datos = [], Path(datos)
    for ruta in archivos(datos):
        try:
            arreglo = restaurar(ruta, datos)
            if arreglo:
                hecho.append(arreglo)
            crudo = _sano(ruta) if ruta.is_file() else None
            copia = _buenos(datos) / _nombre(ruta, datos)
            anterior = copia.read_bytes() if copia.is_file() else None
            if crudo is None or crudo == anterior:
                continue
            if ruta.name == "personajes.json" and anterior:
                antes, ahora = len(json.loads(anterior.decode("utf-8-sig"))), len(json.loads(crudo.decode("utf-8-sig")))
                if ahora * 2 < antes:   # de golpe faltan más de la mitad: la copia grande se guarda aparte
                    _escribir(copia.with_name(f"personajes-{antes}-fichas.json"), anterior)
            _escribir(copia, crudo)
        except (OSError, ValueError):
            continue   # en uso: la próxima vuelta
    return hecho


def antes_de_abrir(datos):
    """Antes de leer nada: tras un corte de luz los archivos pueden quedar en cero (y con ellos el código del celular)."""
    try:
        return revisar_datos(datos)
    except Exception:  # noqa: BLE001 — reparar nunca impide abrir
        return []


def lora_sana(ruta):
    """El encabezado se lee y el archivo tiene el largo que dice: una descarga o copia cortada no pasa."""
    try:
        ruta = Path(ruta)
        with ruta.open("rb") as f:
            largo = struct.unpack("<Q", f.read(8))[0]
            if not 2 <= largo <= 100_000_000:
                return False
            cabeza = json.loads(f.read(largo))
        fin = max((v["data_offsets"][1] for k, v in cabeza.items() if k != "__metadata__"), default=0)
        return ruta.stat().st_size == 8 + largo + fin
    except (struct.error, ValueError, KeyError, TypeError, AttributeError):
        return False


def motivo_de(error):
    """Qué falló, en palabras, a partir del mensaje. («memoria», «disco», «modelo», «motor», «red», «archivo», "")."""
    t = str(error).lower()
    for clave, partes in (
            ("memoria", ("out of memory", "outofmemory", "allocation on device", "memoryerror", "not enough memory")),
            ("disco", ("no space left", "errno 28", "winerror 112", "espacio en disco")),
            ("modelo", ("safetensor", "header", "value not in list", "value_not_in_list", "no such file", "filenotfound")),
            ("motor", ("comfyui no responde", "comfyui devolvió", "10061", "connection refused")),
            ("red", ("getaddrinfo", "timed out", "urlopen", "name resolution")),
            ("archivo", ("winerror 32", "permission denied", "jsondecode", "expecting value"))):
        if any(p in t for p in partes):
            return clave
    return ""


class Reparador:
    def __init__(self, library, engine=None, motor=None, desktop=None):
        self.library, self.engine, self.motor, self.desktop = library, engine, motor, desktop
        self.datos = Path(library.data_dir)
        self.lock = Lock()
        self.informe = {"hora": 0, "reparado": [], "pendiente": [], "revisiones": 0}
        self.historial = []
        self._loras = {}
        self._reinicios, self._mudo_desde, self._ultima = [], None, 0.0

    # Revisiones: cada una devuelve (lo reparado, lo que necesita al usuario) --------------------------------
    def datos_sanos(self):
        return revisar_datos(self.datos), []

    def entrenando(self):
        from puente.procesos import entrenamiento_activo, relevo_activo
        return bool(entrenamiento_activo() or relevo_activo())   # de paso borra la marca de un entrenamiento que murió

    def motor_vivo(self):
        """Un motor que se cerró solo o no contesta se vuelve a abrir. El que apagó el usuario queda apagado."""
        motor = self.motor
        if motor is None or self.entrenando() or getattr(motor, "closed", False) or not getattr(motor, "ultimo", None):
            return [], []
        try:
            self.engine.request("/queue")
            self._mudo_desde = None
            return [], []
        except Exception:  # noqa: BLE001
            pass
        estado = motor.status(False)
        if estado == "iniciando":
            self._mudo_desde = self._mudo_desde or time.monotonic()
            if time.monotonic() - self._mudo_desde < MOTOR_TRABADO:
                return [], []
            motivo = "no contestaba"
        elif estado == "fallo":
            motivo = "se había cerrado"
        else:
            return [], []
        ahora = time.monotonic()
        self._reinicios = [t for t in self._reinicios if ahora - t < VENTANA]
        if len(self._reinicios) >= INTENTOS:
            return [], ["El motor se cierra una y otra vez: mirá el registro del motor en «Motor y modelos»."]
        self._reinicios.append(ahora)
        self._mudo_desde = None
        ultimo = motor.ultimo
        if estado == "iniciando":
            motor.stop()
        motor.start(*ultimo)
        return [f"El motor {motivo}: se volvió a encender"], []

    def disco(self):
        hecho, falta = [], []
        libre = shutil.disk_usage(self.datos).free
        if libre >= DISCO_MINIMO:
            return hecho, falta
        temporal = self._comfy()
        if temporal and not self.entrenando():
            borrados, viejo = 0, time.time() - 86_400
            for p in (temporal / "temp").glob("**/*"):   # vistas previas del motor: se rehacen solas
                try:
                    if p.is_file() and p.stat().st_mtime < viejo:
                        borrados += p.stat().st_size
                        p.unlink()
                except OSError:
                    continue
            if borrados > 1_000_000:
                hecho.append(f"Quedaba poco disco: se liberaron {borrados // 1_000_000} MB de temporales del motor")
        if shutil.disk_usage(self.datos).free < DISCO_MINIMO:
            falta.append(f"Quedan {libre / 1024 ** 3:.1f} GB libres en el disco: usá «Limpieza» en Ajustes.")
        return hecho, falta

    def _comfy(self):
        try:
            main = self.engine.motor_paths()[1]
            return Path(main).parent if main and Path(main).is_file() else None
        except Exception:  # noqa: BLE001
            return None

    def loras(self):
        """Las LoRA de las fichas: una cortada hace fallar la generación. Si hay una copia sana, vuelve."""
        carpeta = self.library._carpeta_loras()
        hecho, falta = [], []
        if not carpeta or not Path(carpeta).is_dir() or self.entrenando():
            return hecho, falta
        for ficha in self.library.characters():
            for lora in ficha.get("loras") or []:
                nombre = str(lora.get("nombre") or "").replace("\\", "/")
                ruta = Path(carpeta) / nombre
                if not nombre or ".." in nombre:
                    continue
                try:
                    marca = (ruta.stat().st_size, ruta.stat().st_mtime_ns) if ruta.is_file() else None
                    if marca and self._loras.get(nombre) == marca:
                        continue
                    if marca and lora_sana(ruta):
                        self._loras[nombre] = marca
                        continue
                    copia = self._copia_lora(ruta.stem)
                    if not copia:
                        falta.append(f"La LoRA de «{ficha['nombre']}» {'está dañada' if marca else 'no está'}: "
                                     "descargala desde Personajes o reentrenala.")
                        continue
                    if marca:
                        ruta.replace(ruta.with_name(ruta.name + ".dañada"))
                    ruta.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(copia, ruta)
                    hecho.append(f"La LoRA de «{ficha['nombre']}» {'estaba dañada' if marca else 'faltaba'}: vuelve la copia del entrenador")
                except OSError:
                    continue
        return hecho, list(dict.fromkeys(falta))

    def _copia_lora(self, nombre):
        entrenos = self.datos / "entrenamientos"
        candidatas = [*entrenos.glob(f"2*/{nombre}.safetensors"), *(entrenos / "respaldos").glob(f"{nombre}-*.safetensors")]
        return next((p for p in sorted(candidatas, key=lambda p: p.stat().st_mtime, reverse=True) if lora_sana(p)), None)

    def retratos(self):
        """El retrato de cada ficha: guarda copia de los sanos y repone el que falte o esté dañado."""
        from puente.biblioteca import image_kind
        hecho, copias = [], self.datos / CARPETA / "retratos"
        hay_lugar = shutil.disk_usage(self.datos).free > DISCO_MINIMO
        for ficha in self.library.characters():
            nombre = Path(str(ficha.get("retrato") or "")).name
            if not nombre:
                continue
            ruta, copia = self.library.portraits / nombre, copias / nombre
            try:
                if ruta.is_file():
                    with ruta.open("rb") as f:
                        if image_kind(f.read(16)):
                            if hay_lugar and (not copia.is_file() or copia.stat().st_mtime < ruta.stat().st_mtime):
                                copias.mkdir(parents=True, exist_ok=True)
                                shutil.copy2(ruta, copia)
                            continue
                    if copia.is_file():
                        _apartar(ruta, self.datos)
                if copia.is_file():
                    ruta.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(copia, ruta)
                    hecho.append(f"El retrato de «{ficha['nombre']}» se había perdido: vuelve su copia")
            except OSError:
                continue
        return hecho, []

    def ruta_del_motor(self):
        """El motor cambió de lugar (otra letra de disco, carpeta movida): se busca el que trae el programa."""
        preferencias = getattr(self.desktop, "preferences", None)
        guardado = str(preferencias.value("motor/main", "") or "") if preferencias is not None else ""
        if not guardado or Path(guardado).is_file():
            return [], []
        from windows.deteccion import bundled_installs
        hallados = bundled_installs()
        if not hallados:
            return [], ["El motor no está donde estaba: elegí su carpeta en «Motor y modelos»."]
        preferencias.setValue("motor/python", str(hallados[0][0]))
        preferencias.setValue("motor/main", str(hallados[0][1]))
        return ["El motor había cambiado de carpeta: se encontró y quedó configurado"], []

    def windows(self):
        """Firewall y tareas de inicio. Solo en el programa instalado y con permiso de administrador: nunca pide UAC."""
        import sys
        if os.name != "nt" or not getattr(sys, "frozen", False):
            return [], []
        from PySide6.QtCore import QSettings
        from windows import red, rutas
        from windows.ajustes import ensure_start_with_windows
        hecho, falta = [], []
        estado = red.diagnose()
        if not estado.get("error") and not estado.get("firewall_ok"):
            if red.is_admin() and red.fix_firewall()[0]:
                hecho.append("Faltaban reglas del firewall para el celular: se crearon")
            else:
                falta.append("El firewall no deja entrar al celular: abrí el programa y tocá «Reparar» en Ajustes, Celular.")
        if not rutas.portable() and not ensure_start_with_windows(
                QSettings(str(self.datos / "preferencias.ini"), QSettings.Format.IniFormat)):
            falta.append("Windows no dejó crear la tarea que abre el puente al encender la PC.")
        return hecho, falta

    # Correr -----------------------------------------------------------------------------------------------
    def reparar(self, motivo="revisión", a_fondo=False):
        with self.lock:
            hecho, falta = [], []
            self._ultima = time.monotonic()
            for paso in (self.datos_sanos, self.motor_vivo, self.disco, *((self.ruta_del_motor, self.loras, self.retratos, self.windows)
                                                                                 if a_fondo else ())):
                try:
                    bien, mal = paso()
                    hecho += bien
                    falta += mal
                except Exception as error:  # noqa: BLE001 — una revisión que falla no frena a las demás
                    self.anotar(f"reparación · {paso.__name__}", error)
            self.historial = ([{"hora": time.time(), "motivo": motivo, "texto": t} for t in hecho] + self.historial)[:30]
            self.informe = {"hora": time.time(), "motivo": motivo, "reparado": hecho, "pendiente": falta,
                            "revisiones": self.informe["revisiones"] + 1, "historial": self.historial, "a_fondo": a_fondo}
            if hecho:
                self._registro("reparado: " + "; ".join(hecho))
            return dict(self.informe)

    def fallo(self, donde, error):
        """Algo falló: queda anotado y se revisa enseguida (sin repetir la revisión por cada error de una cadena)."""
        self.anotar(donde, error)
        if time.monotonic() - self._ultima < SEGUIDO and self._ultima or self.lock.locked():
            return
        try:
            self.reparar(f"falló {donde}" + (f" ({m})" if (m := motivo_de(error)) else ""))
        except Exception:  # noqa: BLE001
            pass

    def generar(self, parametros):
        """Generar con el motor caído: se enciende, se espera un momento y se pide otra vez."""
        try:
            return self.engine.start(parametros)
        except Exception as error:
            if getattr(error, "status", 0) != 503 or motivo_de(error) != "motor":
                raise
            if not self.reparar("generar con el motor caído")["reparado"]:
                raise
            fin = time.monotonic() + 24   # la app espera 30 s
            while time.monotonic() < fin:
                time.sleep(1)
                try:
                    self.engine.request("/queue")
                    break
                except Exception:  # noqa: BLE001
                    continue
            else:
                raise type(error)("El motor se había cerrado y se está encendiendo de nuevo. Probá en unos segundos.") from error
            return self.engine.start(parametros)

    def anotar(self, donde, error):
        traza = "".join(traceback.format_exception(type(error), error, error.__traceback__)) if isinstance(error, BaseException) else str(error)
        self._registro(f"{donde}\n{traza.rstrip()}")

    def _registro(self, texto):
        try:
            with (self.datos / "errores.log").open("a", encoding="utf-8") as f:
                f.write(f"\n{time.strftime('%Y-%m-%d %H:%M:%S')} · {texto}\n")
        except OSError:
            pass

    def vigilar(self, detenido):
        def vuelta():
            espera, fondo = 20, True
            while True:
                for _ in range(espera):
                    if detenido():
                        return
                    time.sleep(1)
                self.reparar("al abrir" if fondo else "revisión", a_fondo=fondo)
                espera, fondo = CADA, False
        Thread(target=vuelta, daemon=True, name="reparar").start()
