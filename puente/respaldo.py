"""Copia de las LoRA, las opciones de Escena y las claves cifradas en el repositorio privado de GitHub, para la PC y el celular.

Sube solo lo nuevo o lo que cambió (compara tamaño y SHA-256) y baja lo que falta. Las LoRA son archivos de la release
«loras» de «<tu usuario>/kizuna-image-forge-privado»; el nombre original va en la etiqueta, porque GitHub cambia los
símbolos. Antes de subir comprueba que el repositorio siga privado. Entra con la sesión de GitHub CLI o con un token
guardado en Ajustes, cifrado con la cuenta de Windows: nunca se muestra ni se escribe en un registro.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from puente import boveda, escena
from puente.reparar import lora_sana

REPO, RELEASE, BOVEDA = "kizuna-image-forge-privado", "loras", "datos/secretos.kif"
ESCENA = ("escena_personal.json", "vestimenta_agregada.json")   # opciones propias y trajes agregados
API, SUBIDAS = "https://api.github.com", "https://uploads.github.com"
LLAVE, HUELLAS = "github.llave", "respaldo_loras.json"
TEMPORAL = "subiendo-"
A_LA_VEZ = 3


class RespaldoError(Exception):
    pass


class Cancelado(Exception):
    pass


def texto_mb(n):
    return f"{n / 1e9:.1f} GB".replace(".", ",") if n >= 1e9 else f"{max(1, round(n / 1e6))} MB" if n else "0 MB"


def token(datos):
    """El token guardado en Ajustes o el de GitHub CLI. "" si no hay."""
    try:
        return boveda._dpapi((Path(datos) / LLAVE).read_bytes(), False).decode()
    except (OSError, ValueError, boveda.BovedaError):
        pass
    gh = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
    try:
        r = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def guardar_token(datos, texto):
    ruta = Path(datos) / LLAVE
    if texto.strip():
        ruta.write_bytes(boveda._dpapi(texto.strip().encode(), True))
    else:
        ruta.unlink(missing_ok=True)


def nombre_en_github(nombre):
    """GitHub cambia espacios y símbolos: se manda un nombre que no toca, sin que dos LoRA terminen en el mismo."""
    limpio = re.sub(r"[^A-Za-z0-9._-]+", ".", nombre)
    if limpio == nombre:
        return nombre
    tronco, punto, fin = limpio.rpartition(".")
    return f"{tronco}-{hashlib.sha256(nombre.encode()).hexdigest()[:8]}{punto}{fin}"


def nombre_valido(nombre):
    """Lo que viene de GitHub nunca escribe fuera de la carpeta de LoRA."""
    return bool(nombre) and nombre.endswith(".safetensors") and not re.search(r'[\\/:*?"<>|\x00-\x1f]', nombre) \
        and not nombre.startswith(".")


class GitHub:
    def __init__(self, clave):
        self.clave = clave
        self.repo = f"{self.json('GET', '/user')['login']}/{REPO}"
        try:
            info = self.json("GET", f"/repos/{self.repo}")
        except RespaldoError as error:
            if getattr(error, "estado", 0) == 404:
                raise RespaldoError(f"No encontré el repositorio privado «{REPO}» en tu cuenta de GitHub, o la clave no "
                                    "tiene permiso para verlo.") from error
            raise
        if info.get("private") is not True:
            raise RespaldoError("El repositorio del respaldo no es privado: no se sube ni se baja nada hasta que lo sea.")

    def abrir(self, metodo, url, cuerpo=None, tipo="application/json", acepta="application/vnd.github+json", largo=None,
              espera=60):
        pedido = urllib.request.Request(url if "://" in url else API + url, data=cuerpo, method=metodo)
        # sin redirigir: la descarga sigue en otro servidor, que no tiene que recibir la clave
        pedido.add_unredirected_header("Authorization", "Bearer " + self.clave)
        pedido.add_header("Accept", acepta)
        pedido.add_header("User-Agent", "respaldo")
        if cuerpo is not None:
            pedido.add_header("Content-Type", tipo)
        if largo is not None:
            pedido.add_header("Content-Length", str(largo))
        try:
            return urllib.request.urlopen(pedido, timeout=espera)
        except urllib.error.HTTPError as error:
            textos = {401: "GitHub no aceptó la clave de acceso: volvé a iniciar sesión.",
                      403: "GitHub rechazó el pedido: falta permiso o hubo demasiados pedidos.",
                      404: "GitHub no encontró lo pedido."}
            nuevo = RespaldoError(textos.get(error.code, f"GitHub respondió con el error {error.code}."))
            nuevo.estado = error.code
            raise nuevo from None
        except (urllib.error.URLError, OSError) as error:
            raise RespaldoError("No pude conectar con GitHub: revisá internet.") from error

    def json(self, metodo, url, datos=None):
        with self.abrir(metodo, url, None if datos is None else json.dumps(datos).encode()) as r:
            crudo = r.read()
        return json.loads(crudo) if crudo else {}

    def archivo(self, ruta):
        """(contenido, sha) de un archivo del repositorio, o (None, None)."""
        try:
            d = self.json("GET", f"/repos/{self.repo}/contents/{ruta}")
        except RespaldoError as error:
            if getattr(error, "estado", 0) == 404:
                return None, None
            raise
        if d.get("content"):
            return base64.b64decode(d["content"]), d["sha"]
        d = {**self.json("GET", f"/repos/{self.repo}/git/blobs/{d['sha']}"), "sha": d["sha"]}   # más de 1 MB
        return base64.b64decode(d["content"]), d["sha"]

    def release(self, crear=False):
        try:
            return self.json("GET", f"/repos/{self.repo}/releases/tags/{RELEASE}")["id"]
        except RespaldoError as error:
            if getattr(error, "estado", 0) != 404:
                raise
        if not crear:
            return None
        return self.json("POST", f"/repos/{self.repo}/releases", {"tag_name": RELEASE, "name": "LoRA"})["id"]

    def loras(self, release):
        """{nombre original: {id, tamano, sha, nombre}} y los restos de subidas viejas o cortadas."""
        crudos, pagina = [], 1
        while release:
            tanda = self.json("GET", f"/repos/{self.repo}/releases/{release}/assets?per_page=100&page={pagina}")
            crudos += tanda
            pagina += 1
            if len(tanda) < 100:
                break
        por_huella = {}
        if any(not a.get("label") for a in crudos):   # las primeras se subieron sin etiqueta: el índice tiene su nombre
            try:
                por_huella = {x["sha256"]: x["archivo"] for x in json.loads(self.archivo("loras.json")[0] or b"[]")}
            except (ValueError, KeyError, TypeError):
                por_huella = {}
        hay, restos = {}, []
        for a in sorted(crudos, key=lambda a: a["id"]):
            huella = (a.get("digest") or "").removeprefix("sha256:")
            nombre = a.get("label") or por_huella.get(huella) or a["name"]
            if a.get("state") != "uploaded":
                restos.append(a["id"])
            elif nombre_valido(nombre):
                if nombre in hay:   # quedó la anterior de un reemplazo cortado: vale la última
                    restos.append(hay[nombre]["id"])
                hay[nombre] = {"id": a["id"], "tamano": a["size"], "sha": huella, "nombre": a["name"]}
        return hay, restos


class _Lector:
    """El archivo que se sube, contando lo que ya salió, sacándole la huella y atento a «Detener»."""

    def __init__(self, archivo, avance):
        self.archivo, self.avance, self.huella = archivo, avance, hashlib.sha256()

    def read(self, n=-1):
        trozo = self.archivo.read(min(n, 1 << 20) if n and n > 0 else 1 << 20)
        self.huella.update(trozo)
        self.avance(len(trozo))
        return trozo


class Respaldo:
    """Compara, sube y restaura en segundo plano; la PC y el celular consultan el mismo `estado`."""

    def __init__(self):
        self.lock = threading.Lock()
        self.fase, self.texto, self.error, self.plan, self.avisos = "nada", "", "", None, []
        self.hecho = self.total = 0
        self.frenar = threading.Event()

    def ocupado(self):
        with self.lock:
            return self.fase == "trabajando"

    def estado(self):
        with self.lock:
            datos = {"estado": self.fase, "texto": self.texto, "error": self.error, "avisos": self.avisos[:30],
                    "porcentaje": min(100, int(100 * self.hecho / self.total)) if self.total else 0,
                    "plan": self._resumen(self.plan) if self.plan else None}
        return {**datos, "resumen": en_palabras(datos)}

    @staticmethod
    def _resumen(plan):
        def grupo(clave):
            lista = plan[clave]
            peso = sum(x["tamano"] for x in lista)
            return {"cantidad": len(lista), "tamano": texto_mb(peso), "nombres": [x["nombre"] for x in lista[:60]]}
        return {k: grupo(k) for k in ("iguales", "nuevas", "cambiadas", "civitai", "faltan", "danadas")}

    def _avance(self, n):
        if self.frenar.is_set():
            raise Cancelado
        with self.lock:
            self.hecho += n

    def _decir(self, texto):
        with self.lock:
            self.texto = texto

    def _correr(self, texto, trabajo):
        with self.lock:
            if self.fase == "trabajando":
                return False
            self.fase, self.texto, self.error, self.avisos, self.hecho, self.total = "trabajando", texto, "", [], 0, 0
            self.frenar.clear()

        def hilo():
            fase, final, falla = "listo", "", ""
            try:
                final = trabajo()
            except Cancelado:
                final = "Detenido. Lo que ya terminó quedó hecho; la próxima vez sigue con lo que falta."
            except (RespaldoError, boveda.BovedaError) as error:
                fase, falla = "error", str(error)
            except OSError as error:
                fase, falla = "error", ("No hay lugar en el disco." if getattr(error, "winerror", 0) == 112 or error.errno == 28
                                        else "No se pudo leer o escribir un archivo de la PC.")
            except Exception:  # noqa: BLE001 — el hilo siempre deja un estado final
                fase, falla = "error", "Algo falló en el respaldo. Probá de nuevo."
            with self.lock:
                self.fase, self.texto, self.error, self.hecho, self.total = fase, final, falla, 0, 0
        threading.Thread(target=hilo, name="respaldo", daemon=True).start()
        return True

    def detener(self):
        self.frenar.set()

    # Comparar ---------------------------------------------------------------------------------------------------
    def _entrar(self, datos):
        clave = token(datos)
        if not clave:
            raise RespaldoError("Esta PC no tiene sesión de GitHub: pegá una clave de acceso en Ajustes del programa de PC.")
        return GitHub(clave)

    def _huella(self, ruta, guardadas):
        e = ruta.stat()
        marca = [e.st_size, e.st_mtime_ns]
        previa = guardadas.get(ruta.name)
        if previa and previa[:2] == marca:
            return previa[2]
        suma = hashlib.sha256()
        with ruta.open("rb") as f:
            while trozo := f.read(1 << 20):
                if self.frenar.is_set():
                    raise Cancelado
                suma.update(trozo)
        guardadas[ruta.name] = [*marca, suma.hexdigest()]
        return suma.hexdigest()

    def _comparar(self, gh, release, datos, carpeta):
        remotas, restos = gh.loras(release)
        indice = Path(datos) / HUELLAS
        try:
            guardadas = json.loads(indice.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            guardadas = {}
        plan = {k: [] for k in ("iguales", "nuevas", "cambiadas", "civitai", "faltan", "danadas")}
        locales = {p.name: p for p in sorted(Path(carpeta).glob("*.safetensors")) if p.is_file()}

        def mirar(p):
            otra = remotas.get(p.name)
            tamano = p.stat().st_size
            dato = {"nombre": p.name, "tamano": tamano, "remota": otra}
            if otra and otra["tamano"] == tamano and self._huella(p, guardadas) == otra["sha"]:
                return "iguales", dato
            if not lora_sana(p):   # cortada o a medio escribir: nunca pisa la copia buena
                return "danadas", dato
            if otra:
                return "cambiadas", dato
            return ("civitai" if p.with_name(p.name + ".civitai.json").is_file() else "nuevas"), dato
        with ThreadPoolExecutor(A_LA_VEZ) as grupo:
            for clase, dato in grupo.map(mirar, locales.values()):
                plan[clase].append(dato)
        plan["faltan"] = [{"nombre": n, "tamano": r["tamano"], "remota": r} for n, r in sorted(remotas.items()) if n not in locales]
        boveda._escribir(indice, json.dumps(guardadas, ensure_ascii=False))
        with self.lock:
            self.plan = plan
        return plan, restos

    def comparar(self, datos, carpeta):
        def trabajo():
            gh = self._entrar(datos)
            self._comparar(gh, gh.release(), datos, carpeta)
            return "Comparado con la copia de GitHub."
        return self._correr("Comparando con la copia de GitHub…", trabajo)

    # Subir ------------------------------------------------------------------------------------------------------
    def _subir_una(self, gh, release, carpeta, dato):
        ruta, final = Path(carpeta) / dato["nombre"], nombre_en_github(dato["nombre"])
        provisorio = TEMPORAL + hashlib.sha256(f"{final}{time.time_ns()}".encode()).hexdigest()[:8] + "-" + final
        partes = urllib.parse.urlencode({"name": provisorio, "label": dato["nombre"]})
        with ruta.open("rb") as f:
            lector = _Lector(f, self._avance)
            with gh.abrir("POST", f"{SUBIDAS}/repos/{gh.repo}/releases/{release}/assets?{partes}", lector,
                          "application/octet-stream", largo=dato["tamano"], espera=300) as r:
                nuevo = json.loads(r.read())
        if nuevo.get("state") != "uploaded" or nuevo.get("digest") != "sha256:" + lector.huella.hexdigest():
            gh.json("DELETE", f"/repos/{gh.repo}/releases/assets/{nuevo['id']}")
            raise RespaldoError("La copia no llegó igual a la de la PC.")
        # recién con la nueva entera y verificada se saca la anterior: nunca queda sin copia
        if dato["remota"]:
            gh.json("DELETE", f"/repos/{gh.repo}/releases/assets/{dato['remota']['id']}")
        gh.json("PATCH", f"/repos/{gh.repo}/releases/assets/{nuevo['id']}", {"name": final, "label": dato["nombre"]})

    def _varias(self, lista, hacer, verbo):
        """Hace varias a la vez; una que falla no frena a las demás. Devuelve cuántas salieron."""
        with self.lock:
            self.hecho, self.total = 0, sum(x["tamano"] for x in lista)
        salieron, mal = [], []

        def una(dato):
            if self.frenar.is_set():
                return
            self._decir(f"{verbo} {len(salieron) + 1} de {len(lista)}: {dato['nombre']}")
            try:
                hacer(dato)
                salieron.append(dato["nombre"])
            except Cancelado:
                pass
            except (RespaldoError, OSError, ValueError, KeyError) as error:
                mal.append(f"{dato['nombre']}: {error if isinstance(error, RespaldoError) else 'no se pudo leer o escribir.'}")
        with ThreadPoolExecutor(A_LA_VEZ) as grupo:
            list(grupo.map(una, lista))
        with self.lock:
            self.avisos += mal
        if self.frenar.is_set():
            raise Cancelado
        return len(salieron), len(mal)

    def subir(self, datos, carpeta, con_civitai=False, loras=True):
        def trabajo():
            gh = self._entrar(datos)
            chicos = f"{self._subir_escena(gh, datos)} {self._subir_claves(gh, datos)}"   # primero: son un segundo
            if not loras:
                return chicos
            release = gh.release(crear=True)
            plan, restos = self._comparar(gh, release, datos, carpeta)
            for resto in restos:
                gh.json("DELETE", f"/repos/{gh.repo}/releases/assets/{resto}")
            lista = plan["nuevas"] + plan["cambiadas"] + (plan["civitai"] if con_civitai else [])
            bien, mal = self._varias(lista, lambda d: self._subir_una(gh, release, carpeta, d), "Subiendo") if lista else (0, 0)
            self._comparar(gh, release, datos, carpeta)
            partes = [f"Se subieron {bien} LoRA." if bien else "" if mal else "Las LoRA ya estaban al día: no se subió ninguna.",
                      f"{len(plan['iguales'])} idénticas se saltearon." if plan["iguales"] and bien else "",
                      f"{mal} no se pudieron subir." if mal else "",
                      f"{len(plan['danadas'])} están dañadas en la PC y no se subieron." if plan["danadas"] else "", chicos]
            return " ".join(p for p in partes if p)
        return self._correr("Comparando con la copia de GitHub…", trabajo)

    @staticmethod
    def _json(crudo):
        try:
            d = json.loads((crudo or b"").decode("utf-8-sig"))
            return d if isinstance(d, dict) else None
        except ValueError:
            return None

    def _subir_escena(self, gh, datos):
        """Las opciones de Escena del usuario, si cambiaron. Las versiones anteriores quedan en el historial."""
        subidas = salteadas = 0
        for nombre in ESCENA:
            try:
                local = (Path(datos) / nombre).read_bytes()
            except OSError:
                continue
            previa, sha = gh.archivo("datos/" + nombre)
            hoy, copia = self._json(local), self._json(previa)
            if hoy is None or (not hoy and copia):   # dañado o vaciado: no pisa la copia buena
                salteadas += 1
            elif hoy != copia:
                gh.json("PUT", f"/repos/{gh.repo}/contents/datos/{nombre}",
                        {"message": "Opciones de Escena al día", "content": base64.b64encode(local).decode(),
                         **({"sha": sha} if sha else {})})
                subidas += 1
        if salteadas:
            return "Las opciones de Escena de esta PC están vacías o dañadas: se conservó la copia de GitHub."
        return "Se subieron tus opciones de Escena." if subidas else "Tus opciones de Escena ya estaban al día."

    def _subir_claves(self, gh, datos):
        """La copia cifrada de las claves, si cambió. Nunca pisa una que tiene más claves que la de esta PC."""
        boveda.revisar(datos)
        try:
            local = (Path(datos) / boveda.ARCHIVO).read_bytes()
        except OSError:
            return "Esta PC no tiene copia cifrada de las claves para subir."
        previa, sha = gh.archivo(BOVEDA)
        if previa is not None:
            if previa.replace(b"\r\n", b"\n") == local.replace(b"\r\n", b"\n"):
                return "Las claves ya estaban al día."
            abiertas = [self._abrir_boveda(datos, x) for x in (previa, local)]
            if abiertas[0] is None or abiertas[1] is None:
                return "Las claves no se subieron: esta PC no puede abrir la copia de GitHub para compararla."
            if set(abiertas[0]) - set(abiertas[1]):
                return "Las claves no se subieron: la copia de GitHub tiene una que falta en esta PC."
            if abiertas[0] == abiertas[1]:
                return "Las claves ya estaban al día."
        gh.json("PUT", f"/repos/{gh.repo}/contents/{BOVEDA}",
                {"message": "Claves cifradas al día", "content": base64.b64encode(local).decode(), **({"sha": sha} if sha else {})})
        return "Se subió la copia cifrada de las claves."

    @staticmethod
    def _abrir_boveda(datos, crudo, secretos=None):
        for secreto in secretos or boveda.secretos_posibles(datos):
            try:
                return boveda.abrir(crudo.decode("utf-8"), secreto)
            except (boveda.BovedaError, ValueError):
                continue
        return None

    # Restaurar --------------------------------------------------------------------------------------------------
    def _bajar_una(self, gh, carpeta, dato):
        destino = Path(carpeta) / dato["nombre"]
        temporal = destino.with_name(destino.name + ".bajando")
        suma = hashlib.sha256()
        try:
            with gh.abrir("GET", f"/repos/{gh.repo}/releases/assets/{dato['remota']['id']}", acepta="application/octet-stream",
                          espera=120) as r, temporal.open("wb") as f:
                while trozo := r.read(1 << 20):
                    suma.update(trozo)
                    f.write(trozo)
                    self._avance(len(trozo))
            if suma.hexdigest() != dato["remota"]["sha"]:
                raise RespaldoError("La descarga llegó cortada o distinta: probá de nuevo.")
            if destino.exists():   # la que se reemplaza se puede recuperar
                from windows.limpieza import a_papelera
                if not a_papelera(destino):
                    raise RespaldoError("La de la PC está en uso: probá cuando no se esté generando.")
            temporal.replace(destino)
        finally:
            temporal.unlink(missing_ok=True)

    def restaurar(self, datos, carpeta, reemplazar=False):
        def trabajo():
            gh = self._entrar(datos)
            release = gh.release()
            Path(carpeta).mkdir(parents=True, exist_ok=True)
            plan, _ = self._comparar(gh, release, datos, carpeta)
            danadas = [d for d in plan["danadas"] if d["remota"]]
            lista = [{**d, "tamano": d["remota"]["tamano"]} for d in
                     plan["faltan"] + danadas + (plan["cambiadas"] if reemplazar else [])]
            if not lista:
                return "No falta ninguna LoRA de la copia de GitHub."
            peso = sum(d["tamano"] for d in lista)
            if shutil.disk_usage(carpeta).free < peso + 1_000_000_000:
                raise RespaldoError(f"No hay lugar: hacen falta {texto_mb(peso)} y queda poco espacio en el disco.")
            bien, mal = self._varias(lista, lambda d: self._bajar_una(gh, carpeta, d), "Bajando")
            self._comparar(gh, release, datos, carpeta)
            return f"Se restauraron {bien} LoRA." + (f" {mal} no se pudieron restaurar." if mal else "")
        return self._correr("Mirando qué falta en esta PC…", trabajo)

    def restaurar_escena(self, datos, reemplazar=False):
        def trabajo():
            gh = self._entrar(datos)
            propias, trajes = (self._json(gh.archivo("datos/" + n)[0]) for n in ESCENA)
            if propias is None and trajes is None:
                raise RespaldoError("En GitHub no hay copia de las opciones de Escena.")
            volvieron, distintas = escena.merge_backup(propias or {}, trajes or {}, reemplazar)
            return (f"Volvieron {volvieron} opciones de Escena." if volvieron else "No faltaba ninguna opción de Escena.") + (
                f" {distintas} tienen otro texto en la copia: se dejó el de esta PC." if distintas else "")
        return self._correr("Buscando la copia de Escena…", trabajo)

    def restaurar_claves(self, datos, secreto=""):
        def trabajo():
            crudo, _ = self._entrar(datos).archivo(BOVEDA)
            if crudo is None:
                raise RespaldoError("En GitHub no hay copia cifrada de las claves.")
            claves = self._abrir_boveda(datos, crudo, [secreto.strip()] if secreto.strip() else None)
            if claves is None:
                raise RespaldoError("Esa clave de recuperación no abre la copia." if secreto.strip() else
                                    "Falta la clave de recuperación: escribila en Ajustes del programa de PC.")
            hecho = boveda.reponer(datos, crudo.decode("utf-8"), claves, secreto.strip())
            return " ".join(hecho) or "Las claves de esta PC ya eran las de la copia."
        return self._correr("Buscando la copia de las claves…", trabajo)


def en_palabras(estado):
    """Lo que muestran igual la PC y el celular."""
    lineas = [estado["error"] or estado["texto"]]
    if estado["estado"] == "trabajando" and estado["porcentaje"]:
        lineas[0] += f" · {estado['porcentaje']} %"
    plan = estado["plan"]
    if plan and estado["estado"] != "trabajando":
        for clave, texto in (("iguales", "idénticas, ya respaldadas"), ("nuevas", "nuevas para subir"),
                             ("cambiadas", "distintas a la copia (reentrenadas o modificadas)"),
                             ("civitai", "descargadas de Civitai, sin subir"), ("faltan", "en GitHub que no están en esta PC"),
                             ("danadas", "dañadas en esta PC")):
            grupo = plan[clave]
            if grupo["cantidad"]:
                nombres = ", ".join(n.removesuffix(".safetensors") for n in grupo["nombres"][:6])
                de_mas = f" y {grupo['cantidad'] - 6} más" if grupo["cantidad"] > 6 else ""
                lineas.append(f"• {grupo['cantidad']} {texto} ({grupo['tamano']})" + (
                    "" if clave in ("iguales", "civitai") else f": {nombres}{de_mas}"))
    return "\n".join([*lineas, *("⚠ " + a for a in estado["avisos"])])


SERVICIO = Respaldo()
