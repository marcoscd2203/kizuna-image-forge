"""Datos compartidos por el escritorio y el celular: fichas, retratos, galería, favoritos y prompts.

Todo se guarda en archivos JSON dentro de la carpeta de datos y se protege con un candado, porque
el puente atiende al celular desde otros hilos mientras el escritorio usa los mismos datos.
"""
import hashlib
import threading
import json
import sys
import os
import re
import shutil
import time
import uuid
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from threading import RLock

from puente import personaje_web
from puente.escena import use_custom_file
from puente.para_illustrious import armar, limpiar_ajuste
from puente.png import metadata, size

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
TRASH = "_papelera"
# Lo generado desde el celular espera acá hasta que se toca Guardar (no cuenta como galería).
UNSAVED = ".sin_guardar"
# Borrado automático opcional de «Sin guardar» (horas). 0 = nunca: es lo predeterminado.
UNSAVED_CLEANUP_CHOICES = (0, 12, 24, 72, 168)
MAX_PROMPTS = 200
MAX_SCENES = 100
MAX_PROMPT_IMPORT_BYTES = 262_144
PROMPT_HEADER = re.compile(r"^([^\n]+)\n\nPOSITIVO\n", re.MULTILINE)


class LibraryError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def legacy_prompts(source):
    """Lee el config.json anterior, su sección saved_prompts o el TXT exportado."""
    if isinstance(source, str):
        if len(source.encode("utf-8", errors="surrogatepass")) > MAX_PROMPT_IMPORT_BYTES:
            raise LibraryError("El archivo de prompts es demasiado grande.")
        source = source.removeprefix("\ufeff").replace("\r\n", "\n")
        if source.lstrip().startswith("{"):
            try:
                source = json.loads(source)
            except ValueError as error:
                raise LibraryError("El JSON de prompts es inválido.") from error
    if isinstance(source, str):
        headers = list(PROMPT_HEADER.finditer(source))
        saved = {}
        if not headers or headers[0].start() != 0:
            raise LibraryError("El TXT debe tener un nombre y los bloques POSITIVO y NEGATIVO.")
        for i, header in enumerate(headers):
            end = headers[i + 1].start() if i + 1 < len(headers) else len(source)
            block = source[header.end():end].removesuffix("\n\n" if i + 1 < len(headers) else "\n")
            positive, marker, negative = block.partition("\n\nNEGATIVO\n")
            name = header[1]
            if not marker or name in saved:
                raise LibraryError("El TXT contiene bloques incompletos o nombres duplicados.")
            saved[name] = {"prompt": positive, "negative": negative}
    else:
        saved = source.get("saved_prompts", source) if isinstance(source, dict) else None
    if not isinstance(saved, dict) or not saved or len(saved) > MAX_PROMPTS:
        raise LibraryError("El archivo debe contener entre 1 y 200 prompts guardados.")
    items = []
    for name, entry in saved.items():
        positive = entry.get("prompt") if isinstance(entry, dict) else None
        negative = entry.get("negative", "") if isinstance(entry, dict) else None
        if (not isinstance(name, str) or not name.strip() or len(name) > 80
                or not isinstance(positive, str) or not positive.strip() or len(positive) > 4000
                or not isinstance(negative, str) or len(negative) > 4000):
            raise LibraryError("Hay un prompt guardado con nombre o texto inválido.")
        try:
            (name + positive + negative).encode("utf-8")
        except UnicodeError as error:
            raise LibraryError("Hay un prompt guardado con caracteres inválidos.") from error
        items.append({"nombre": name, "positivo": positive, "negativo": negative})
    return items


def normalize(entry):
    """Ficha completa con todos los campos, también para las fichas viejas de solo nombre y prompts."""
    loras = []
    for item in entry.get("loras", []) or []:
        if isinstance(item, dict) and isinstance(item.get("nombre"), str) and item["nombre"]:
            try:
                strength = max(-3.0, min(3.0, float(item.get("fuerza", 1.0))))
            except (TypeError, ValueError):
                strength = 1.0
            loras.append({"nombre": item["nombre"], "fuerza": strength})
    try:   # fecha de alta: la ficha que llega sin id es nueva; las viejas sin fecha quedan en 0 (no «nuevas»)
        created = max(0, int(entry.get("creado") or 0))
    except (TypeError, ValueError):
        created = 0
    if not created and not entry.get("id"):
        created = int(time.time())
    return {"id": entry.get("id") or uuid.uuid4().hex[:12], "nombre": str(entry.get("nombre", "")).strip(),
            "creado": created, "medidas": dict(entry["medidas"]) if isinstance(entry.get("medidas"), dict) else {},
            "positivo": str(entry.get("positivo", "")), "ropa": str(entry.get("ropa", "")),
            "danbooru": str(entry.get("danbooru", "")),
            # «laila_(girumasu), serie»: quién es en Danbooru, elegido al entrenarlo; con el nombre solo hay homónimos
            "identidad": str(entry.get("identidad") or "").strip()[:200],
            "illustrious": str(entry.get("illustrious", "")).strip(),  # etiquetas para WAI / Illustrious; en el archivo, "" = automáticas
            "illustrious_ajuste": limpiar_ajuste(entry.get("illustrious_ajuste")),  # lo que solo WAI necesita distinto
            "negativo": str(entry.get("negativo", "")), "ropa_negativo": str(entry.get("ropa_negativo", "")),
            "trajes": str(entry.get("trajes", "")),  # trajes alternativos, uno por línea: «Nombre: etiquetas»
            "loras": loras, "notas": str(entry.get("notas", "")), "retrato": str(entry.get("retrato", ""))}


NEW_DAYS = 2   # días que una ficha recién creada lleva la marca «Nuevo» en su retrato


def is_new(entry):
    return time.time() - (entry.get("creado") or 0) < NEW_DAYS * 86400


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8", suffix=".tmp") as file:
        temp = Path(file.name)
        json.dump(data, file, ensure_ascii=False, indent=1)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def unsaved_cleanup(data_dir):
    """Horas tras las que «Sin guardar» se borra solo; 0 (predeterminado) = nunca, solo el usuario borra."""
    try:
        hours = json.loads((Path(data_dir) / "sin_guardar.json").read_text(encoding="utf-8")).get("horas", 0)
    except (OSError, ValueError, AttributeError):
        return 0
    return hours if hours in UNSAVED_CLEANUP_CHOICES else 0


def set_unsaved_cleanup(data_dir, hours):
    if type(hours) is not int or hours not in UNSAVED_CLEANUP_CHOICES:
        raise LibraryError("Opción de borrado inválida.")
    write_json(Path(data_dir) / "sin_guardar.json", {"horas": hours})
    return hours


def clean_create_session(data):
    """Sesión de Crear compartida entre la PC y el celular: solo campos conocidos, con tipos y largos acotados."""
    if not isinstance(data, dict):
        raise LibraryError("Sesión inválida.")

    def text(key, limit, default=""):
        value = data.get(key, default)
        if value is None:
            return None if default is None else ""
        if not isinstance(value, str):
            raise LibraryError(f"Sesión inválida: {key}.")
        return value[:limit]

    loras = []
    for item in data.get("loras") or []:
        if isinstance(item, dict) and isinstance(item.get("nombre"), str) and item["nombre"]:
            try:
                strength = max(-3.0, min(3.0, float(item.get("fuerza", 1.0))))
            except (TypeError, ValueError):
                strength = 1.0
            loras.append({"nombre": item["nombre"][:300], "fuerza": round(strength, 2)})
    scene = {}
    for key, value in (data.get("escena") or {}).items() if isinstance(data.get("escena"), dict) else ():
        if isinstance(key, str) and isinstance(value, str) and value and len(scene) < 40:
            scene[key[:60]] = value[:600]
    characters = [item[:80] for item in data.get("personajes") or [] if isinstance(item, str) and item][:10]
    seed = data.get("semilla", "")
    seed = seed if isinstance(seed, int) and not isinstance(seed, bool) and seed >= 0 else (
        int(seed) if isinstance(seed, str) and seed.isdigit() else "")
    image = data.get("ajustes_imagen")
    image = image if isinstance(image, dict) and len(json.dumps(image)) < 2000 else None
    return {"modelo": text("modelo", 500), "positivo": text("positivo", 8000),
            "negativo_ficha": text("negativo_ficha", 4000), "personajes": characters,
            "personaje_texto": text("personaje_texto", 8000, None), "tamano": text("tamano", 40),
            "loras": loras[:4], "escena": scene, "semilla_azar": data.get("semilla_azar") is not False,
            "semilla": seed, "ajustes_imagen": image,
            "cantidad": max(1, min(15, data["cantidad"])) if type(data.get("cantidad")) is int else 1,
            "reescalar": data["reescalar"] if data.get("reescalar") in ("1080", "2k", "4k") else "1080",
            # Los dos pasos que siguen a cada imagen; apagados, la imagen se muestra apenas sale de ComfyUI.
            "autocontrol": data.get("autocontrol") is not False, "retoque_cara": data.get("retoque_cara") is not False,
            "nitidez": data.get("nitidez") is True}


def image_kind(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def actualizar_medidas_instaladas(actual, paquete):
    """Completar huecos y renovar estimaciones propias sin reemplazar correcciones del usuario."""
    if not actual:
        return paquete
    if not isinstance(actual, dict) or not isinstance(paquete, dict):
        return actual
    cambios = {}
    origen = dict(actual.get("origen") or {})
    aprox = set(actual.get("estimadas") or [])
    for k in ("altura", "busto", "cintura", "cadera"):
        if not paquete.get(k):
            continue
        antes = origen.get(k) or actual.get("fuente", "ficha")
        fuente = (paquete.get("origen") or {}).get(k) or paquete.get("fuente", "ficha")
        estimada = k in (paquete.get("estimadas") or [])
        if actual.get(k):
            local = antes.startswith(("Estimación por proporciones", "Estimación de baja confianza",
                                       "Estimación local por altura", "Punto medio de la biblioteca"))
            if k not in aprox or not (local or fuente.startswith("Oficial · ")):
                continue
            if estimada and "http" not in fuente and not antes.startswith("Estimación por proporciones"):
                continue
        cambios[k] = paquete[k]
        origen[k] = fuente
        if estimada:
            aprox.add(k)
        else:
            aprox.discard(k)
    if not cambios:
        return actual
    for k in ("altura", "busto", "cintura", "cadera", "copa"):
        if actual.get(k) and k not in origen:
            origen[k] = actual.get("fuente") or "ficha"
    salida = dict(actual, **cambios, origen=origen, fuente=", ".join(dict.fromkeys(origen.values())))
    if aprox:
        salida["estimadas"] = sorted(aprox)
    else:
        salida.pop("estimadas", None)
    return salida


class Library:
    def __init__(self, data_dir, gallery=lambda: None, thumbnail=None):
        self.data_dir = Path(data_dir)
        personaje_web.usar_archivo(self.data_dir / "personajes_web.json")
        use_custom_file(self.data_dir / "escena_personal.json")  # opciones de Escena editadas por el usuario
        self.gallery_folder = gallery
        self.thumbnailer = thumbnail
        self.lock = RLock()
        self.listeners = []
        self.characters_file = self.data_dir / "personajes.json"
        self.mobile_file = self.data_dir / "movil.json"
        self.create_file = self.data_dir / "crear.json"
        self._create = None
        self.portraits = self.data_dir / "retratos"
        self.thumbs = self.data_dir / "miniaturas"
        self._characters = None
        self._illustrious_a_mano = set()   # ids con las etiquetas de WAI escritas por el usuario
        self.carpeta_loras = None          # la pone el escritorio: sirve para saber qué disparadores sobran
        self._mobile = None
        self.seed_characters()
        try:   # las reglas que se corrigieron a mano, pasadas a todas las fichas (una vez por versión)
            from puente.mejorar_fichas import mejorar_biblioteca
            mejorar_biblioteca(self)
        except Exception:  # noqa: BLE001 — una mejora que falla no frena la biblioteca
            pass

    def seed_characters(self):
        """Primera vez en una PC: copia las fichas y retratos que trae el instalador (carpeta «fichas» al lado
        del programa). En una PC que ya tiene fichas, suma las nuevas del instalador que falten (por id) una
        sola vez: nunca pisa fichas existentes ni revive las que el usuario borró."""
        if not getattr(sys, "frozen", False):
            return
        bundled = Path(sys.executable).resolve().parent / "fichas"
        source = bundled / "personajes.json"
        if not source.is_file():
            return
        seen_file = self.data_dir / "fichas_instalador.json"
        try:
            data = [normalize(entry) for entry in json.loads(source.read_text(encoding="utf-8"))
                    if isinstance(entry, dict)]
            if self.characters_file.exists():
                try:
                    seen = set(json.loads(seen_file.read_text(encoding="utf-8")))
                except (OSError, ValueError, TypeError):
                    seen = None   # primera vez con este registro: lo que ya hay cuenta como visto
                current = json.loads(self.characters_file.read_text(encoding="utf-8"))
                have = {entry.get("id") for entry in current if isinstance(entry, dict)}
                if seen is None:
                    seen = set(have)
                new = [entry for entry in data if entry["id"] not in have and entry["id"] not in seen]
                # Actualizar por campo, sin tocar las demás propiedades de la ficha.
                medidas = {e["id"]: e["medidas"] for e in data if e.get("medidas")}
                completadas = False
                for entrada in current:
                    if isinstance(entrada, dict) and entrada.get("id") in medidas:
                        previas = entrada.get("medidas")
                        nuevas = actualizar_medidas_instaladas(previas, medidas[entrada["id"]])
                        if nuevas != previas:
                            entrada["medidas"] = nuevas
                            completadas = True
                if new or completadas:
                    write_json(self.characters_file, current + new)
                ids = {entry["id"] for entry in new}
            else:
                new, ids = data, None
                write_json(self.characters_file, data)
                seen = set()
            self.portraits.mkdir(parents=True, exist_ok=True)
            for image in (bundled / "retratos").glob("*"):
                target = self.portraits / image.name
                if image.is_file() and (not target.exists() or (ids is not None and image.stem in ids)):
                    shutil.copy2(image, target)
            write_json(seen_file, sorted(seen | {entry["id"] for entry in data}))
        except (OSError, ValueError, KeyError):
            pass

    # Avisos ----------------------------------------------------------------------
    def notify(self, kind):
        for listener in list(self.listeners):
            try:
                listener(kind)
            except Exception:
                pass

    # Fichas ----------------------------------------------------------------------
    def _cambiado_afuera(self):
        """El archivo de fichas lo cambió otro proceso (otra sesión, un script, el celular por otra vía): la copia en
        memoria ya no vale. Sin esto, la próxima ficha guardada escribía la copia vieja encima de todo y se perdían
        los cambios de afuera (la ficha de Kei volvió a la versión anterior el 11-12-2026)."""
        try:
            marca = self.characters_file.stat().st_mtime_ns
        except OSError:
            return False
        return marca != getattr(self, "_marca_fichas", None)

    def _carpeta_loras(self):
        try:
            return self.carpeta_loras() if callable(self.carpeta_loras) else self.carpeta_loras
        except Exception:  # noqa: BLE001 — sin carpeta se arman igual, con el disparador adentro
            return None

    def _con_illustrious(self, entries):
        """Las fichas con su sección WAI / Illustrious a la vista: la escrita a mano o, si está vacía, la automática."""
        folder = self._carpeta_loras()
        self._illustrious_a_mano = {entry["id"] for entry in entries if entry["illustrious"]}
        return [entry if entry["illustrious"] else dict(entry, illustrious=armar(entry, folder)) for entry in entries]

    def _sin_automaticas(self, entries):
        """Lo que va al archivo: vacío cuando es la automática, así se rehace sola si después cambia la ficha."""
        folder, antes = self._carpeta_loras(), {entry["id"]: entry for entry in self._characters or []}
        listas = []
        for entry in entries:
            texto, previa = entry["illustrious"], antes.get(entry["id"])
            intacta = previa and entry["id"] not in self._illustrious_a_mano and texto == previa["illustrious"]
            if texto and (intacta or texto == armar(entry, folder)):
                entry = dict(entry, illustrious="")
            listas.append(entry)
        return listas

    def characters(self):
        with self.lock:
            if self._characters is not None and self._cambiado_afuera():
                self._characters = None
            if self._characters is None:
                try:
                    self._marca_fichas = self.characters_file.stat().st_mtime_ns
                except OSError:
                    self._marca_fichas = None
                try:
                    data = json.loads(self.characters_file.read_text(encoding="utf-8"))
                    self._characters = self._con_illustrious([normalize(entry) for entry in data if isinstance(entry, dict)])
                except (OSError, ValueError, TypeError):
                    self._characters = self._rescatadas()
            return [dict(entry, loras=[dict(item) for item in entry["loras"]]) for entry in self._characters]

    def _rescatadas(self):
        """personajes.json no se pudo leer: ocupado, se insiste; dañado, vuelve la última copia buena. Antes quedaba
        la biblioteca vacía y el próximo guardado la pisaba."""
        from puente.reparar import restaurar
        for _ in range(5):
            try:
                if self.characters_file.is_file():
                    restaurar(self.characters_file, self.data_dir)
                data = json.loads(self.characters_file.read_text(encoding="utf-8"))
                return self._con_illustrious([normalize(entry) for entry in data if isinstance(entry, dict)])
            except FileNotFoundError:
                return []   # PC nueva: todavía no hay fichas
            except (OSError, ValueError, TypeError):
                time.sleep(0.1)
        if self.characters_file.stat().st_size > 2:
            raise LibraryError("No se pueden leer las fichas ahora. Están guardadas: probá de nuevo en un momento.", 503)
        return []

    def has_characters_file(self):
        return self.characters_file.is_file()

    def save_characters(self, entries, notify=True):
        entries = [normalize(entry) for entry in entries]
        with self.lock:
            entries = self._sin_automaticas(entries)
            write_json(self.characters_file, entries)
            entries = self._characters = self._con_illustrious(entries)
            try:
                self._marca_fichas = self.characters_file.stat().st_mtime_ns
            except OSError:
                self._marca_fichas = None
        if notify:
            self.notify("personajes")
        return entries

    def character(self, identifier):
        return next((entry for entry in self.characters() if entry["id"] == identifier), None)

    def save_character(self, entry):
        if not isinstance(entry, dict):
            raise LibraryError("Ficha inválida.")
        sin_medidas = "medidas" not in entry
        sin_ajuste = "illustrious_ajuste" not in entry   # un celular viejo no lo conoce: no se pierde al guardar
        sin_identidad = "identidad" not in entry
        entry = normalize(entry)
        if not entry["nombre"]:
            raise LibraryError("La ficha necesita un nombre.")
        if len(json.dumps(entry)) > 60_000:
            raise LibraryError("La ficha es demasiado larga.")
        with self.lock:
            entries = self.characters()
            old = next((index for index, item in enumerate(entries) if item["id"] == entry["id"]), None)
            if old is None:
                entry["retrato"] = ""
                entries.append(entry)
            else:
                entry["retrato"] = entries[old]["retrato"]
                if sin_medidas:
                    entry["medidas"] = entries[old].get("medidas", {})
                if sin_ajuste:
                    entry["illustrious_ajuste"] = entries[old].get("illustrious_ajuste") or {}
                if sin_identidad and entry["nombre"] == entries[old]["nombre"]:
                    entry["identidad"] = entries[old].get("identidad") or ""
                entry["creado"] = entry["creado"] or entries[old].get("creado", 0)   # editar no la vuelve nueva
                entries[old] = entry
            if not all(entry["medidas"].get(k) for k in ("busto", "cintura", "cadera", "altura")):
                from completar_medidas import completar_ficha
                completar_ficha(entry, entries)
            entry = next(item for item in self.save_characters(entries) if item["id"] == entry["id"])
        return dict(entry)

    def delete_character(self, identifier):
        with self.lock:
            entries = self.characters()
            remaining = [entry for entry in entries if entry["id"] != identifier]
            if len(remaining) == len(entries):
                raise LibraryError("La ficha ya no existe.", 404)
            self.save_characters(remaining)

    def duplicate_character(self, identifier):
        with self.lock:
            source = self.character(identifier)
            if source is None:
                raise LibraryError("La ficha ya no existe.", 404)
            copy = normalize(dict(source, id=None, nombre=source["nombre"] + " (copia)", retrato="", creado=0))
            old = self.portrait_path(source)
            if old:
                name = copy["id"] + old.suffix
                self.portraits.mkdir(parents=True, exist_ok=True)
                shutil.copy2(old, self.portraits / name)
                copy["retrato"] = name
            self.save_characters(self.characters() + [copy])
            return copy

    def portrait_path(self, entry):
        if not entry or not entry.get("retrato"):
            return None
        path = self.portraits / Path(entry["retrato"]).name
        return path if path.is_file() else None

    def save_portrait(self, identifier, data):
        kind = image_kind(data)
        if kind is None:
            raise LibraryError("El retrato tiene que ser PNG, JPEG o WebP.")
        with self.lock:
            entries = self.characters()
            entry = next((item for item in entries if item["id"] == identifier), None)
            if entry is None:
                raise LibraryError("La ficha ya no existe.", 404)
            self.portraits.mkdir(parents=True, exist_ok=True)
            old = self.portrait_path(entry)
            name = f"{identifier}{kind}"
            (self.portraits / name).write_bytes(data)
            if old and old.name != name:
                old.unlink(missing_ok=True)
            entry["retrato"] = name
            self.save_characters(entries)
            return entry

    def portrait_from_gallery(self, identifier, relative):
        path = self.resolve(relative)
        data = self.thumbnail(path, 512, "png") if self.thumbnailer else path.read_bytes()
        return self.save_portrait(identifier, data)

    # Datos del celular: prompts y escenas guardadas, favoritos -------------------
    def mobile(self):
        with self.lock:
            if self._mobile is None:
                try:
                    data = json.loads(self.mobile_file.read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        raise ValueError
                except (OSError, ValueError):
                    data = {}
                data.setdefault("prompts", [])
                data.setdefault("escenas", [])
                data.setdefault("favoritos", [])
                self._mobile = data
            return json.loads(json.dumps(self._mobile))

    def save_mobile(self, data):
        with self.lock:
            write_json(self.mobile_file, data)
            self._mobile = data
        self.notify("movil")

    # Sesión de Crear ---------------------------------------------------------------
    def create_session(self):
        """Lo último que se usó en Crear (PC o celular); {"version": 0} si todavía no hay nada."""
        with self.lock:
            if self._create is None:
                try:
                    data = json.loads(self.create_file.read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        raise ValueError
                except (OSError, ValueError):
                    data = {"version": 0}
                self._create = data
            return json.loads(json.dumps(self._create))

    def save_create_session(self, data, author):
        with self.lock:
            session = clean_create_session(data)
            current = self.create_session()
            session.update(version=int(current.get("version", 0)) + 1, autor=str(author)[:40],
                           actualizado=round(time.time(), 3))
            write_json(self.create_file, session)
            self._create = session
        self.notify("crear")
        return json.loads(json.dumps(session))

    def save_prompt(self, item):
        if not isinstance(item, dict) or not str(item.get("nombre", "")).strip():
            raise LibraryError("El prompt guardado necesita un nombre.")
        record = {"id": item.get("id") or uuid.uuid4().hex[:10], "nombre": str(item["nombre"]).strip()[:80],
                  "positivo": str(item.get("positivo", ""))[:4000], "negativo": str(item.get("negativo", ""))[:4000],
                  "fecha": int(time.time())}
        for key in ("modelo", "tamano", "escena", "loras", "personaje"):
            if key in item:
                record[key] = item[key]
        if len(json.dumps(record)) > 20_000:
            raise LibraryError("El prompt es demasiado largo.")
        with self.lock:
            data = self.mobile()
            data["prompts"] = [record] + [old for old in data["prompts"] if old.get("id") != record["id"]]
            data["prompts"] = data["prompts"][:MAX_PROMPTS]
            self.save_mobile(data)
        return record

    def import_prompts(self, source):
        items = legacy_prompts(source)

        def signature(item):
            return (item.get("nombre", "").strip().casefold(), item.get("positivo"), item.get("negativo", ""))

        with self.lock:
            data = self.mobile()
            existing = {signature(item) for item in data["prompts"]}
            added = []
            for item in items:
                key = signature(item)
                if key not in existing:
                    added.append({**item, "id": uuid.uuid4().hex[:10], "fecha": int(time.time())})
                    existing.add(key)
            if len(data["prompts"]) + len(added) > MAX_PROMPTS:
                raise LibraryError("La importación supera el espacio disponible para prompts.")
            if added:
                data["prompts"] = added + data["prompts"]
                self.save_mobile(data)
        return {"importados": len(added), "repetidos": len(items) - len(added)}

    def delete_prompt(self, identifier):
        with self.lock:
            data = self.mobile()
            data["prompts"] = [item for item in data["prompts"] if item.get("id") != identifier]
            self.save_mobile(data)

    def save_scene(self, item, valid):
        if not isinstance(item, dict) or not isinstance(item.get("opciones"), dict):
            raise LibraryError("Combinación de escena inválida.")
        options = {key: value for key, value in item["opciones"].items() if value}
        if not options or not valid(options):
            raise LibraryError("Elegí al menos una opción de escena válida.")
        record = {"id": item.get("id") or uuid.uuid4().hex[:10],
                  "nombre": str(item.get("nombre") or " · ".join(options.values()))[:80], "opciones": options}
        with self.lock:
            data = self.mobile()
            data["escenas"] = [record] + [old for old in data["escenas"] if old.get("id") != record["id"]]
            data["escenas"] = data["escenas"][:MAX_SCENES]
            self.save_mobile(data)
        return record

    def delete_scene(self, identifier):
        with self.lock:
            data = self.mobile()
            data["escenas"] = [item for item in data["escenas"] if item.get("id") != identifier]
            self.save_mobile(data)

    # Galería ---------------------------------------------------------------------
    def root(self):
        folder = self.gallery_folder()
        if not folder:
            raise LibraryError("La carpeta de imágenes no está configurada en la PC.", 404)
        return Path(folder)

    def resolve(self, relative, trash=False):
        """Ruta dentro de la galería (o de su papelera); rechaza todo lo que salga de ella."""
        if not isinstance(relative, str) or not relative or "\\" in relative or len(relative) > 400:
            raise LibraryError("Ruta de imagen inválida.")
        parts = PurePosixPath(relative).parts
        if any(part in ("..", ".", "") or ":" in part for part in parts) or relative.startswith("/"):
            raise LibraryError("Ruta de imagen inválida.")
        if parts[0] == TRASH and not trash:
            raise LibraryError("Ruta de imagen inválida.")
        base = self.root() / TRASH if trash else self.root()
        path = base.joinpath(*parts)
        if path.suffix.lower() not in IMAGE_EXTENSIONS:
            raise LibraryError("Ruta de imagen inválida.")
        try:
            path.resolve().relative_to(base.resolve())
        except ValueError as error:
            raise LibraryError("Ruta de imagen inválida.") from error
        if not path.is_file():
            raise LibraryError("La imagen ya no existe.", 404)
        return path

    def relative(self, path, base=None):
        return Path(path).relative_to(base or self.root()).as_posix()

    def images(self, base=None, skip_trash=True):
        base = Path(base or self.root())
        if not base.is_dir():
            return []
        found = []
        for folder, dirs, files in os.walk(base):
            if skip_trash:
                dirs[:] = [name for name in dirs if name not in (TRASH, UNSAVED)]
            for name in files:
                if Path(name).suffix.lower() in IMAGE_EXTENSIONS:
                    path = Path(folder) / name
                    try:
                        found.append((path.stat().st_mtime, path))
                    except OSError:
                        pass
        found.sort(key=lambda item: item[0], reverse=True)
        return found

    def folders(self):
        root = self.root()
        names = set()
        for _, path in self.images(root):
            parent = path.parent.relative_to(root).as_posix()
            names.add("" if parent == "." else parent)
        return sorted(names)

    def unsaved(self):
        """Imágenes generadas desde el celular que todavía no se guardaron (las más nuevas primero)."""
        return self.images(self.root() / UNSAVED)

    def unsaved_cleanup(self):
        return unsaved_cleanup(self.data_dir)

    def set_unsaved_cleanup(self, hours):
        with self.lock:
            return set_unsaved_cleanup(self.data_dir, hours)

    def purge_unsaved(self):
        """Si el usuario activó el borrado automático, borra lo que quedó sin
        guardar hace más de las horas elegidas (borrado definitivo). Apagado (0) no toca nada."""
        hours = self.unsaved_cleanup()
        if not hours:
            return 0
        try:
            base = self.root() / UNSAVED
        except LibraryError:
            return 0
        limit = time.time() - hours * 3600
        removed = 0
        for stamp, path in self.images(base):
            if stamp < limit:
                try:
                    path.unlink()
                    removed += 1
                except OSError:
                    pass
        return removed

    def keep(self, paths):
        """Guardar: pasa imágenes de «Sin guardar» a la galería. Devuelve {ruta vieja: ruta nueva}."""
        pending = [item for item in paths if PurePosixPath(item).parts[:1] == (UNSAVED,)]
        moved = dict(zip(pending, self.move(pending, ""))) if pending else {}
        return {item: moved.get(item, item) for item in paths}

    def _listing(self, folder, unsaved=None):
        """Imágenes de una vista: «Sin guardar» sola, o la galería; «Todas las carpetas» suma las sin guardar."""
        unsaved = self.unsaved() if unsaved is None else unsaved
        if folder == UNSAVED:
            return unsaved
        found = self.images(self.root())
        if folder is None and unsaved:
            found = sorted(found + unsaved, key=lambda item: item[0], reverse=True)
        return found

    def gallery(self, folder=None, query="", favorites=False, start=0, count=60):
        root = self.root()
        favorite_set = set(self.mobile()["favoritos"])
        items = []
        query = (query or "").strip().casefold()
        unsaved = self.unsaved()
        for stamp, path in self._listing(folder, unsaved):
            relative = self.relative(path, root)
            parent = PurePosixPath(relative).parent.as_posix()
            parent = "" if parent == "." else parent
            if folder is not None and folder != UNSAVED and parent != folder:
                continue
            if query and query not in relative.casefold():
                continue
            favorite = relative in favorite_set
            if favorites and not favorite:
                continue
            items.append({"ruta": relative, "nombre": path.name, "carpeta": parent, "fecha": int(stamp),
                          "favorito": favorite})
        return {"total": len(items), "imagenes": items[start:start + count], "carpetas": self.folders(),
                "sin_guardar": len(unsaved)}

    def info(self, relative):
        path = self.resolve(relative)
        details = metadata(path) if path.suffix.lower() == ".png" else {}
        dimensions = size(path)
        if dimensions:
            details.update(ancho=dimensions[0], alto=dimensions[1])
        details.update(ruta=relative, nombre=path.name, fecha=int(path.stat().st_mtime),
                       bytes=path.stat().st_size, favorito=relative in self.mobile()["favoritos"])
        return details

    def set_favorite(self, relative, value):
        self.resolve(relative)
        with self.lock:
            data = self.mobile()
            favorites = [item for item in data["favoritos"] if item != relative]
            if value:
                favorites.insert(0, relative)
            data["favoritos"] = favorites[:5000]
            self.save_mobile(data)

    def thumbnail(self, path, side=320, kind="jpg"):
        path = Path(path)
        if self.thumbnailer is None:
            return path.read_bytes()
        if not getattr(self, "_thumbs_pruned", False):
            self._thumbs_pruned = True
            self.prune_thumbs()
        stamp = path.stat().st_mtime_ns
        # hashlib y no hash(): hash() cambia en cada arranque y regeneraba (y duplicaba) todas las miniaturas.
        key = f"{hashlib.sha1(str(path).lower().encode()).hexdigest()[:16]}-{stamp}-{side}.{kind}"
        cached = self.thumbs / key
        if cached.is_file():
            return cached.read_bytes()
        data = self.thumbnailer(path, side, kind)
        if data:
            self.thumbs.mkdir(parents=True, exist_ok=True)
            cached.write_bytes(data)
        return data or path.read_bytes()

    def portrait_thumb(self, entry, path, side=512, formato="jpg"):
        """Retrato del catálogo para el celular: cuadrado y con el marco de neón de los retratos del entrenador
        (JPEG con las esquinas negras). Si no se puede enmarcar, la miniatura de siempre."""
        from puente.marco_retrato import VERSION, color_de, retrato_catalogo
        path = Path(path)
        color = color_de(entry)
        stamp = path.stat().st_mtime_ns
        marca = f"{str(path).lower()}|marco{VERSION}|{color}"   # mismo formato de nombre que prune_thumbs respeta
        formato = "webp" if formato == "webp" else "jpg"
        key = f"{hashlib.sha1(marca.encode()).hexdigest()[:16]}-{stamp}-{side}.{formato}"
        cached = self.thumbs / key
        try:
            if cached.is_file():
                return cached.read_bytes()
            data = retrato_catalogo(path, color, side, "WEBP" if formato == "webp" else "JPEG")
            if data:
                self.thumbs.mkdir(parents=True, exist_ok=True)
                cached.write_bytes(data)
                return data
        except OSError:
            pass
        return self.thumbnail(path, side, "jpg")

    def preview(self, data, side=1600):
        """JPEG liviano de una imagen recién generada (bytes PNG), para verla en el celular; None si no se puede."""
        if self.thumbnailer is None or not data:
            return None
        key = f"{hashlib.sha1(data).hexdigest()[:16]}-0-{side}.jpg"
        cached = self.thumbs / key
        try:
            if cached.is_file():
                return cached.read_bytes()
            self.thumbs.mkdir(parents=True, exist_ok=True)
            source = self.thumbs / f"origen-{threading.get_ident()}.png"
            source.write_bytes(data)
            try:
                result = self.thumbnailer(source, side, "jpg")
            finally:
                source.unlink(missing_ok=True)
            if result and len(result) < len(data):
                cached.write_bytes(result)
                return result
        except OSError:
            pass
        return None

    def prune_thumbs(self):
        """Borra miniaturas con el formato de nombre viejo (cambiaba en cada arranque y se acumulaban)."""
        stable = re.compile(r"[0-9a-f]{16}-\d+-\d+\.\w+")
        try:
            for item in self.thumbs.iterdir():
                if item.is_file() and not stable.fullmatch(item.name):
                    item.unlink(missing_ok=True)
        except OSError:
            pass

    def trash(self, paths):
        """Mueve a la papelera; devuelve la ruta que quedó en la papelera de cada una (para deshacer)."""
        root = self.root()
        moved = []
        with self.lock:
            data = self.mobile()
            for relative in paths:
                path = self.resolve(relative)
                target = root / TRASH / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    target = target.with_name(f"{target.stem}-{int(time.time())}{target.suffix}")
                path.replace(target)
                moved.append(self.relative(target, root / TRASH))
                data["favoritos"] = [item for item in data["favoritos"] if item != relative]
            self.save_mobile(data)
        self.notify("galeria")
        return moved

    def trash_all(self, folder=None):
        """Mueve a la papelera todas las imágenes (o las de una carpeta). Devuelve cuántas movió."""
        root = self.root()
        paths = []
        for _, path in self._listing(folder):
            relative = self.relative(path, root)
            parent = PurePosixPath(relative).parent.as_posix()
            if folder is None or ("" if parent == "." else parent) == folder:
                paths.append(relative)
        return len(self.trash(paths)) if paths else 0

    def trash_items(self):
        base = self.root() / TRASH
        return [{"ruta": self.relative(path, base), "nombre": path.name, "fecha": int(stamp)}
                for stamp, path in self.images(base, skip_trash=False)]

    def restore(self, paths):
        root = self.root()
        restored = 0
        for relative in paths:
            path = self.resolve(relative, trash=True)
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                target = target.with_name(f"{target.stem}-restaurada{target.suffix}")
            path.replace(target)
            restored += 1
        self.notify("galeria")
        return restored

    def empty_trash(self, paths=None):
        base = self.root() / TRASH
        targets = [self.resolve(relative, trash=True) for relative in paths] if paths else [
            path for _, path in self.images(base, skip_trash=False)]
        for path in targets:
            path.unlink(missing_ok=True)
        return len(targets)

    def move(self, paths, folder):
        if not isinstance(folder, str) or len(folder) > 120 or any(
                char in folder for char in '\\:*?"<>|') or ".." in folder.split("/") or folder.startswith(
                (TRASH, UNSAVED, "/")):
            raise LibraryError("Nombre de carpeta inválido.")
        root = self.root()
        destination = root.joinpath(*[part for part in folder.split("/") if part])
        destination.mkdir(parents=True, exist_ok=True)
        moved = []
        with self.lock:
            data = self.mobile()
            for relative in paths:
                path = self.resolve(relative)
                target = destination / path.name
                if target.exists() and target != path:
                    target = target.with_name(f"{target.stem}-{int(time.time())}{target.suffix}")
                path.replace(target)
                new = self.relative(target, root)
                moved.append(new)
                data["favoritos"] = [new if item == relative else item for item in data["favoritos"]]
            self.save_mobile(data)
        self.notify("galeria")
        return moved

    def save_copy(self, relative, data):
        """Guarda una edición (por ejemplo, un reencuadre) como imagen nueva junto a la original."""
        kind = image_kind(data)
        if kind is None:
            raise LibraryError("La edición tiene que ser PNG, JPEG o WebP.")
        source = self.resolve(relative) if relative else None
        folder = source.parent if source else self.root()
        stem = f"{source.stem}-edicion" if source else "edicion"
        target = folder / f"{stem}{kind}"
        number = 2
        while target.exists():
            target = folder / f"{stem}-{number}{kind}"
            number += 1
        folder.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        self.notify("galeria")
        return self.relative(target)
