"""Personaje express para el celular: la PC busca, descarga y arma la ficha; el teléfono solo elige.

El teléfono nunca manda direcciones de descarga: elige un resultado por su id entre los que la PC
encontró en la última búsqueda, y las vistas previas solo salen del CDN de imágenes de Civitai.
"""
from pathlib import Path
from threading import Event, Lock, Thread

from puente import danbooru, express

MAX_CACHE = 300
FAMILIES = ("", "anima")


class ExpressMovil:
    def __init__(self, library, loras_folder, key):
        self.library = library
        self.loras_folder = loras_folder   # función → carpeta models/loras o None
        self.key = key                     # función → clave de Civitai ("" si no hay)
        self.lock = Lock()
        self.results = {}
        self.cancel = Event()
        self.job = {"fase": "inactivo"}

    # Datos ---------------------------------------------------------------------------
    def models_dir(self):
        try:
            folder = self.loras_folder()
        except Exception:
            folder = None
        return Path(folder).parent if folder else None

    def installed(self, result):
        folder = self.models_dir()
        try:
            return bool(folder and express.installed(result, folder))
        except express.ExpressError:
            return False

    @staticmethod
    def public(result, installed):
        """Lo que ve el teléfono: sin la dirección de descarga."""
        data = {key: result.get(key) for key in ("id", "fuente", "nombre", "autor", "version", "base", "familia",
                                                  "archivo", "tamano", "pagina", "imagenes", "descargas")}
        data["fuente_nombre"] = express.SOURCES.get(result["fuente"], result["fuente"])
        data["activacion"] = express._text(" ".join(result.get("activacion") or []), 600)
        data["instalada"] = installed
        data["recomendada"] = bool(result.get("recomendada"))
        data["motivo"] = result.get("motivo", "")
        if data["recomendada"]:
            data["nombre"] = f"★ Recomendada · {data['nombre']}"   # la APK muestra el nombre tal cual
        return data

    # Búsqueda ------------------------------------------------------------------------
    def search(self, body):
        query = express._text(body.get("consulta", ""), 120)
        if not query:
            raise express.ExpressError("Escribí el nombre del personaje.")
        family = body.get("familia", "")
        family = family if family in FAMILIES else ""
        sources = [item for item in body.get("fuentes") or ["civitai", "huggingface", "loraai"]
                   if item in ("civitai", "huggingface", "loraai")]
        found, errors = express.search(query, sources or ["civitai"], "LORA", family, self.key())
        with self.lock:
            for item in found:
                self.results[item["id"]] = item
            while len(self.results) > MAX_CACHE:
                self.results.pop(next(iter(self.results)))
        return {"resultados": [self.public(item, self.installed(item)) for item in found],
                "errores": {express.SOURCES.get(source, source): text for source, text in errors.items()},
                "clave": bool(self.key()),
                "paginas": {name: express.search_page(source, query) for source, name in express.SOURCES.items()
                            if source in express.SEARCH_PAGES}}

    # Ficha ---------------------------------------------------------------------------
    def start(self, body):
        with self.lock:
            if self.job.get("fase") in ("descargando", "armando"):
                raise express.ExpressError("Ya hay una ficha express en curso.")
            result = self.results.get(str(body.get("id", "")))
            if result is None:
                raise express.ExpressError("El resultado ya no está disponible. Buscá de nuevo.")
            portrait = str(body.get("retrato", ""))
            if portrait and portrait not in result.get("imagenes", []):
                portrait = ""
            self.cancel = Event()
            self.job = {"fase": "armando", "avance": 0, "total": int(result.get("tamano") or 0),
                        "nombre": result["nombre"]}
        Thread(target=self.work, args=(result, express._text(body.get("consulta", ""), 120), portrait, self.cancel),
               daemon=True).start()
        return self.state()

    def update(self, **values):
        with self.lock:
            self.job.update(values)

    def work(self, result, query, portrait, cancel):
        try:
            if not self.installed(result):
                folder = self.models_dir()
                if not folder:
                    raise express.ExpressError("La PC no sabe dónde está ComfyUI. Configurá el motor en la PC.")
                self.update(fase="descargando")
                express.download(result, folder, self.key(), cancel=cancel,
                                 progress=lambda done, total: self.update(avance=done, total=total))
            if cancel.is_set():
                raise express.ExpressError("Descarga cancelada.")
            self.update(fase="armando")
            entry = express.draft(result, query=query)
            try:
                entry["danbooru"], _dropped = danbooru.build(entry["nombre"], entry["positivo"], entry["ropa"],
                                                             keep_unknown=result["familia"] == "anima")
            except danbooru.DanbooruError:
                entry["danbooru"] = ""
            self.update(fase="listo", ficha=entry, retrato=portrait)
        except express.ExpressError as error:
            self.update(fase="error", error=str(error))
        except Exception:
            self.update(fase="error", error="No se pudo armar la ficha.")

    def stop(self):
        self.cancel.set()
        with self.lock:
            if self.job.get("fase") not in ("descargando", "armando"):
                self.job = {"fase": "inactivo"}
        return self.state()

    def state(self):
        with self.lock:
            return dict(self.job)

    def portrait(self, identifier, url):
        """Retrato de una ficha desde una vista previa de Civitai, ya reducida por el CDN."""
        data = express.image(str(url), 768)
        return self.library.save_portrait(str(identifier), data)
