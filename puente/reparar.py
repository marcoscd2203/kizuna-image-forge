"""Reparación automática (pedido del 26-12-2026): encuentra las fallas conocidas de cada función y las arregla sola.

Cada revisión mira una cosa, la arregla si hace falta y cuenta qué hizo. Corren al abrir, cada cinco minutos, apenas algo
falla y con el botón «Reparar todo» de la PC o de la app. Reglas: nada del usuario se borra (lo dañado se aparta en
«respaldo-auto/dañados»), nada se toca mientras se entrena y un arreglo que no sirve no se repite sin fin. Un error del
propio código no lo puede reescribir: el puente contesta igual, queda anotado en errores.log y se ve en el informe."""
import json
import os
import re
import shutil
import struct
import time
import traceback
from pathlib import Path
from threading import Lock, Thread

CARPETA = "respaldo-auto"
CADA = 300             # segundos entre revisiones
SEGUIDO = 20           # tras una falla, no se revisa de nuevo antes de esto
ENTRENO_TRABADO = 2700   # un entrenamiento sin usar el procesador ni escribir nada
MOTOR_TRABADO = 300    # motor abierto que no contesta
INTENTOS, VENTANA = 3, 900
DISCO_MINIMO = 3 * 1024 ** 3
RESOLVEDORES = ("https://1.1.1.1/dns-query", "https://8.8.8.8/resolve")   # por IP: no pasan por el DNS de Windows
AJENOS = ("entrenando.json", "relevo.json")   # marcas de otros procesos: no se copian ni se restauran


def _buenos(datos):
    return Path(datos) / CARPETA / "buenos"


def _sano(ruta, copia=None):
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
    if copia is not None and copia.is_file():   # se lee, pero ya no es lo que era: una lista donde iba un objeto
        try:
            if type(json.loads(copia.read_bytes().decode("utf-8-sig"))) is not type(leido):
                return None
        except (OSError, ValueError):
            pass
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
    copias = [_buenos(datos) / _nombre(ruta, datos)]
    if falta and ruta.name != "personajes.json" or not falta and _sano(ruta, copias[0]) is not None:
        return ""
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
    try:
        from puente import boveda
        hecho += boveda.revisar(datos)   # claves que faltan: vuelven solas de la copia cifrada
    except Exception:  # noqa: BLE001 — sin la bóveda, todo lo demás sigue
        pass
    return hecho


REGENERABLES = ("crear.json", "lotes.json", "consulta-medidas.json", "entrenamientos/actual.json")


def arranque_fallido(datos, ahora=None):
    """La ventana no se pudo armar. Aparta lo que se rehace solo y pudo causarlo, y dice cuántas veces seguidas pasó
    (en 15 minutos). El 9-12-2026 un dato que faltaba dejó el programa sin abrir 411 veces."""
    datos, ahora = Path(datos), ahora or time.time()
    marca = datos / CARPETA / "arranques.txt"
    try:
        veces = [float(v) for v in marca.read_text(encoding="utf-8").split() if ahora - float(v) < VENTANA]
    except (OSError, ValueError):
        veces = []
    veces.append(ahora)
    try:
        _escribir(marca, " ".join(map(str, veces)).encode())
        for nombre in REGENERABLES:
            if (datos / nombre).is_file():
                _apartar(datos / nombre, datos)
                (datos / nombre).unlink()
        ini = datos / "preferencias.ini"
        if ini.is_file():   # la disposición de la ventana vuelve a la original; lo demás queda
            _apartar(ini, datos)
            texto = ini.read_bytes().decode("utf-8", "surrogateescape")
            _escribir(ini, re.sub(r"(?ms)^\[disposicion\]\r?\n.*?(?=^\[|\Z)", "", texto).encode("utf-8", "surrogateescape"))
    except OSError:
        pass
    return len(veces)


class Repetidos:
    """Un error que se repite sin parar (un temporizador, una lista que se redibuja) se anota una vez cada diez minutos,
    con la cuenta."""
    def __init__(self, cada=600):
        self.cada, self.vistos, self.lock = cada, {}, Lock()

    def anotar(self, clave):
        """None si ya está anotado hace poco; si no, cuántas veces se calló desde la última vez."""
        with self.lock:
            ahora = time.monotonic()
            ultima, calladas = self.vistos.get(clave, (None, 0))
            if ultima is not None and ahora - ultima < self.cada:
                self.vistos[clave] = (ultima, calladas + 1)
                return None
            if len(self.vistos) > 200:
                self.vistos.clear()
            self.vistos[clave] = (ahora, 0)
            return calladas


REPETIDOS = Repetidos()
ACTIVO = None   # el Reparador del programa abierto: los errores de cualquier hilo le avisan


def clave_de(error):
    """La misma falla: mismo tipo y mismo lugar del código."""
    pila = traceback.extract_tb(getattr(error, "__traceback__", None))
    return f"{type(error).__name__}:{pila[-1].filename}:{pila[-1].lineno}" if pila else repr(error)[:200]


def avisar(donde):
    """Un error sin atrapar en cualquier hilo del programa: se revisa todo aparte, sin frenar la ventana."""
    reparador = ACTIVO
    if reparador is not None and time.monotonic() - reparador._ultima > SEGUIDO:
        Thread(target=reparador.reparar, args=(donde,), daemon=True).start()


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


# Por qué no arrancó el motor, según lo último que escribió. (qué buscar, qué decir)
CAUSAS_MOTOR = (
    (r"CUDA (?:driver|is not available)|Found no NVIDIA|nvidia driver.*too old", "el controlador de la placa de video falló: actualizalo desde NVIDIA y reiniciá la PC"),
    (r"out of memory|not enough memory|WinError 1455", "la PC se quedó sin memoria: cerrá otros programas"),
    (r"No space left|Errno 28|WinError 112", "no queda espacio en el disco"),
    (r"address already in use|10048", "otro programa usa su puerto"),
    (r"ModuleNotFoundError|ImportError|DLL load failed", "le falta un componente: reinstalalo desde «Motor y modelos»"),
)


def diagnosticar_motor(texto):
    """(causa en palabras, nodo adicional culpable) leyendo el final del registro del motor. El nodo cuenta solo si la traza
    del cierre pasa por su carpeta."""
    corte = texto.rfind("Traceback (most recent call last)")
    traza = texto[corte:] if corte >= 0 else ""
    nodos = re.findall(r"custom_nodes[\\/]+([^\\/\"'\s]+)", traza)
    causa = next((dicho for patron, dicho in CAUSAS_MOTOR if re.search(patron, traza or texto[-4000:], re.I)), "")
    return causa, nodos[-1] if nodos else ""


class Reparador:
    def __init__(self, library, engine=None, motor=None, desktop=None):
        self.library, self.engine, self.motor, self.desktop = library, engine, motor, desktop
        self.datos = Path(library.data_dir)
        self.lock = Lock()
        self.informe = {"hora": 0, "reparado": [], "pendiente": [], "revisiones": 0}
        self.historial = []
        self._loras = {}
        self._reinicios, self._mudo_desde, self._ultima = [], None, 0.0
        self.conector = None    # la conexión por internet propia: la pone quien abre el puente
        self._puente, self._sin_respuesta = None, 0
        self._conector_mal, self._url_vista = None, 0.0
        self._verificar = []    # lo recién reparado, para confirmar que se sostuvo
        self._entreno = None    # (pid, procesador, último archivo, desde cuándo está igual)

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
            cola = self.engine.request("/queue")
            self._mudo_desde = None
            if getattr(self.engine, "fallas_seguidas", 0) < 2 or not motor.owns_process() \
                    or isinstance(cola, dict) and (cola.get("queue_running") or cola.get("queue_pending")):
                return [], []
            ultimo, self.engine.fallas_seguidas = motor.ultimo, 0
            motor.stop()
            motor.start(*ultimo)
            return ["Varias imágenes seguidas fallaron aun repitiéndolas: el motor se reinició limpio"], []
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
        causa, nodo = self._por_que_cayo() if estado == "fallo" else ("", "")
        if len(self._reinicios) >= INTENTOS:
            return [], [f"El motor se cierra una y otra vez: {causa or 'mirá su registro en «Motor y modelos»'}."]
        apartado = ""
        if self._reinicios and nodo and self._apartar_nodo(ultimo_main=motor.ultimo[1], nodo=nodo):
            apartado = f", sin el complemento «{nodo}», que lo hacía caer"   # reiniciar no alcanzó: se escala
        self._reinicios.append(ahora)
        self._mudo_desde = None
        ultimo = motor.ultimo
        if estado == "iniciando":
            motor.stop()
        self._liberar_puerto(ultimo)
        try:
            motor.start(*ultimo)
        except Exception as error:  # noqa: BLE001
            motor.ultimo = ultimo   # la próxima vuelta insiste, hasta INTENTOS
            self.anotar("reparación · encender el motor", error)
            return [], [f"El motor {motivo} y no se pudo encender: {error}"]
        return [f"El motor {motivo}: se volvió a encender{apartado}" + (f" (causa: {causa})" if causa and not apartado else "")], []

    def _por_que_cayo(self):
        try:
            with Path(self.motor.log_path).open("rb") as f:
                f.seek(max(0, f.seek(0, 2) - 40_000))
                return diagnosticar_motor(f.read().decode("utf-8", "replace"))
        except (OSError, AttributeError, TypeError):
            return "", ""

    @staticmethod
    def _apartar_nodo(ultimo_main, nodo):
        """ComfyUI no carga lo que termina en «.disabled»: el complemento queda en su lugar, apagado."""
        ruta = Path(ultimo_main).parent / "custom_nodes" / nodo
        try:
            if nodo.endswith(".disabled") or not ruta.exists():
                return False
            ruta.rename(ruta.with_name(nodo + ".disabled"))
            return True
        except OSError:
            return False

    def _liberar_puerto(self, ultimo):
        """Un motor nuestro que quedó colgado ocupa el puerto y el nuevo no puede abrir. Solo se cierra si es de esta carpeta."""
        from puente.procesos import pid_en_puerto, ruta, terminar
        try:
            raiz = Path(ultimo[1]).resolve().parent.parent
            pid = pid_en_puerto(self.engine.port)
            if pid and Path(ruta(pid)).resolve().is_relative_to(raiz):
                terminar(pid)
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    def entrenamiento(self):
        """Un entrenamiento trabado: 45 minutos sin usar el procesador ni escribir nada. Se corta y el entrenador lo retoma
        solo, con las imágenes que ya tenía."""
        from puente.procesos import entrenamiento_activo, terminar, tiempo_cpu
        datos = entrenamiento_activo()
        if not datos or not datos.get("log"):
            self._entreno = None
            return [], []
        pid, carpeta = int(datos["pid"]), Path(datos["log"]).parent
        cpu = tiempo_cpu(pid)
        try:
            escrito = max(p.stat().st_mtime for p in carpeta.iterdir())
        except (OSError, ValueError):
            return [], []
        antes, ahora = self._entreno, time.monotonic()
        if cpu < 0 or antes is None or antes[0] != pid or cpu - antes[1] > 2 or escrito != antes[2]:
            self._entreno = (pid, cpu, escrito, ahora)
            return [], []
        if ahora - antes[3] < ENTRENO_TRABADO:
            return [], []
        self._entreno = None
        if not terminar(pid):
            return [], [f"El entrenamiento de «{datos.get('nombre')}» está trabado: detenelo desde Entrenar."]
        return [f"El entrenamiento de «{datos.get('nombre')}» estaba trabado: se cortó y se retoma solo"], []

    def modelos(self):
        """Los modelos del motor: una descarga cortada falla recién al generar. No se borra: se avisa cuál es."""
        comfy, falta = self._comfy(), []
        for carpeta in ("diffusion_models", "text_encoders", "vae"):
            base = comfy / "models" / carpeta if comfy else None
            for p in (base.rglob("*.safetensors") if base and base.is_dir() else ()):
                if not lora_sana(p):
                    falta.append(f"El modelo «{p.name}» está incompleto: descargalo de nuevo desde «Motor y modelos».")
        return [], falta

    # El puente móvil: por ahí entra el celular ---------------------------------------------------------------
    def vigilar_puente(self, server, partes, hilos, detenido):
        self._puente = (server, partes, hilos, detenido)

    def puente_vivo(self):
        """Servidor y detección en la red. Si un hilo murió se levanta; si el servidor no contesta, se abre de nuevo su puerto."""
        if not self._puente or self._puente[3]():
            return [], []
        server, partes, hilos, detenido = self._puente
        hecho, textos = [], {"servidor": "El puente móvil se había detenido: volvió a atender",
                             "deteccion": "La detección de la PC en la red se había detenido: volvió"}
        for nombre, crear in partes.items():
            if not hilos[nombre].is_alive() and not detenido():
                hilos[nombre] = crear()
                hilos[nombre].start()
                hecho.append(textos[nombre])
        if self._contesta(server):
            self._sin_respuesta = 0
            return hecho, []
        self._sin_respuesta += 1
        if self._sin_respuesta < 2:   # una vez puede ser la PC muy ocupada
            time.sleep(2)
            return hecho + self.puente_vivo()[0], []
        self._sin_respuesta = 0
        if detenido():
            return hecho, []
        cierre = Thread(target=server.shutdown, daemon=True)
        cierre.start()
        cierre.join(5)
        server.socket.close()
        import socket
        server.socket = socket.socket(server.address_family, server.socket_type)
        for _ in range(10):
            try:
                server.server_bind()
                server.server_activate()
                break
            except OSError:
                time.sleep(0.5)
        else:
            return hecho, ["El puente móvil no puede abrir su puerto: cerrá y abrí el programa."]
        hilos["servidor"] = partes["servidor"]()
        hilos["servidor"].start()
        return [*hecho, "El puente móvil no contestaba: se reinició"], []

    @staticmethod
    def _contesta(server):
        import http.client
        conexion = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        try:
            conexion.request("GET", "/", headers={"User-Agent": "reparador"})
            return conexion.getresponse().status > 0
        except (OSError, http.client.HTTPException):
            return False
        finally:
            conexion.close()

    def conexion_internet(self):
        """La conexión propia para usar la app fuera de casa: si quedó en error, conectando sin fin o su dirección no
        responde, se reinicia. Si espera que el usuario inicie sesión, no se toca."""
        conector = self.conector
        if conector is None or not getattr(conector, "querido", False):
            return [], []
        estado, ahora = conector.estado, time.monotonic()
        tipo = estado.get("estado")
        if estado.get("enlace") and tipo != "activo":
            return [], ["La conexión por internet espera un paso tuyo: abrila en Ajustes, Celular."]
        if tipo == "activo":
            url = str(estado.get("url") or "")
            if not url or ahora - self._url_vista < 900 and self._conector_mal is None:
                return [], []
            self._url_vista = ahora
            if self._abre(url):
                self._conector_mal = None
                return [], []
        if self._conector_mal is None:
            self._conector_mal = ahora
            return [], []
        if ahora - self._conector_mal < CADA - 30 or not self._hay_internet():
            return [], []   # recién empieza, o la que falta es la conexión de la casa
        self._conector_mal = None
        conector.detener()
        conector.iniciar()
        return ["La conexión por internet del celular no respondía: se reinició"], []

    @classmethod
    def _abre(cls, url):
        """Si la dirección responde desde internet. En una PC con Tailscale el DNS de Windows da la dirección interna del
        equipo, que no atiende: se pregunta afuera y se entra por la pública. Sin respuesta de afuera no hay con qué
        probar, y no se da por caída."""
        from urllib.parse import urlsplit
        partes = urlsplit(url)
        ips = cls._publicas(partes.hostname or "")
        return ips is None or any(cls._entra(partes.hostname, ip, partes.port or 443) for ip in ips)

    @staticmethod
    def _publicas(host):
        """Las direcciones públicas del nombre, según resolvedores de afuera. None si ninguno contestó."""
        import urllib.parse
        import urllib.request
        ips = None
        for resolvedor in RESOLVEDORES:
            pedido = urllib.request.Request(f"{resolvedor}?type=A&name={urllib.parse.quote(host)}",
                                            headers={"Accept": "application/dns-json"})
            try:
                with urllib.request.urlopen(pedido, timeout=8) as r:
                    dato = json.loads(r.read(1 << 16))
                if dato.get("Status") not in (0, 3):   # 3: el nombre no existe; otro: falló el resolvedor
                    continue
                nuevas = [a["data"] for a in dato.get("Answer") or [] if a.get("type") == 1]
            except (OSError, ValueError, KeyError, AttributeError):
                continue
            ips = [*(ips or []), *(ip for ip in nuevas if ip not in (ips or []))]
        return ips

    @staticmethod
    def _entra(host, ip, puerto=443):
        """Pide la portada a esa IP con el nombre del equipo, verificando su certificado."""
        import http.client
        import socket
        import ssl
        conexion = http.client.HTTPSConnection(host, puerto, timeout=12)
        try:
            crudo = socket.create_connection((ip, puerto), timeout=12)
            try:
                conexion.sock = ssl.create_default_context().wrap_socket(crudo, server_hostname=host)
            except BaseException:
                crudo.close()
                raise
            conexion.request("GET", "/", headers={"User-Agent": "reparador"})
            return conexion.getresponse().status < 500
        except (OSError, ValueError, http.client.HTTPException):
            return False
        finally:
            conexion.close()

    @staticmethod
    def _hay_internet():
        import socket
        for destino in (("1.1.1.1", 443), ("8.8.8.8", 53)):
            try:
                socket.create_connection(destino, timeout=4).close()
                return True
            except OSError:
                continue
        return False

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

    def miniaturas(self):
        """Una miniatura a medio escribir se ve en blanco para siempre: se borra y se vuelve a hacer sola."""
        n, carpeta = 0, getattr(self.library, "thumbs", None)
        for p in (Path(carpeta).glob("*.*") if carpeta and Path(carpeta).is_dir() else ()):
            try:
                if p.stat().st_size < 64 and time.time() - p.stat().st_mtime > 60:
                    p.unlink()
                    n += 1
            except OSError:
                continue
        return ([f"{n} miniaturas dañadas: se vuelven a hacer solas"] if n else []), []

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
            for paso in (self.datos_sanos, self.puente_vivo, self.conexion_internet, self.motor_vivo, self.entrenamiento, self.disco, *((self.ruta_del_motor, self.modelos, self.loras, self.retratos, self.miniaturas,
                                                                                  self.windows)
                                                                                 if a_fondo else ())):
                try:
                    bien, mal = paso()
                    hecho += bien
                    falta += mal
                except Exception as error:  # noqa: BLE001 — una revisión que falla no frena a las demás
                    self.anotar(f"reparación · {paso.__name__}", error)
            falta = list(dict.fromkeys(falta + self._aprender(hecho)))
            self.historial = ([{"hora": time.time(), "motivo": motivo, "texto": t} for t in hecho] + self.historial)[:30]
            self.informe = {"hora": time.time(), "motivo": motivo, "reparado": hecho, "pendiente": falta,
                            "revisiones": self.informe["revisiones"] + 1, "historial": self.historial, "a_fondo": a_fondo}
            if hecho:
                self._registro("reparado: " + "; ".join(hecho))
            return dict(self.informe)

    def _aprender(self, hecho):
        """Recuerda qué reparó y cuándo, también entre reinicios. Lo que vuelve tres veces en un día no está resuelto: lo dice,
        en vez de arreglarlo en silencio para siempre."""
        archivo, ahora = self.datos / CARPETA / "memoria.txt", time.time()
        try:
            memoria = json.loads(archivo.read_text(encoding="utf-8"))
            memoria = {k: [t for t in v if ahora - t < 86_400] for k, v in memoria.items()}
        except (OSError, ValueError, AttributeError, TypeError):
            memoria = {}
        clases = {re.sub(r"\d+|\(causa.*", "", t).strip(): t for t in hecho}
        for clase in clases:
            memoria.setdefault(clase, []).append(ahora)
        memoria = {k: v[-20:] for k, v in memoria.items() if v}
        if hecho:
            try:
                _escribir(archivo, json.dumps(memoria, ensure_ascii=False).encode())
            except OSError:
                pass
        self._verificar = list(clases)
        return [f"Pasó {len(v)} veces en un día: {k}." for k, v in memoria.items() if len(v) >= 3]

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
        calladas = REPETIDOS.anotar(f"{donde}|{clave_de(error)}")
        if calladas is None:
            return
        donde += f" (se repitió {calladas} veces más)" if calladas else ""
        traza = "".join(traceback.format_exception(type(error), error, error.__traceback__)) if isinstance(error, BaseException) else str(error)
        self._registro(f"{donde}\n{traza.rstrip()}")

    def _registro(self, texto):
        try:
            with (self.datos / "errores.log").open("a", encoding="utf-8") as f:
                f.write(f"\n{time.strftime('%Y-%m-%d %H:%M:%S')} · {texto}\n")
        except OSError:
            pass

    def vigilar(self, detenido):
        global ACTIVO
        ACTIVO = self
        def vuelta():
            espera, fondo = 20, True
            while True:
                for _ in range(espera):
                    if detenido():
                        return
                    time.sleep(1)
                verificar = self._verificar
                informe = self.reparar("al abrir" if fondo else "verificación" if verificar else "revisión", a_fondo=fondo)
                if verificar and not informe["reparado"] and not fondo:
                    self._registro("verificado, se sostuvo: " + "; ".join(verificar))
                # tras un arreglo se vuelve a mirar al minuto: si no se sostuvo, se escala enseguida
                espera, fondo = 60 if informe["reparado"] else CADA, False
        Thread(target=vuelta, daemon=True, name="reparar").start()
