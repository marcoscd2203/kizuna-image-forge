import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
from secrets import randbits, token_hex
from threading import RLock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from pathlib import Path
from uuid import UUID, uuid4

from puente.biblioteca import UNSAVED
from puente.danbooru import to_tag
from puente.anticlon import bare, chosen, gender, no_clones
from puente import a_mano, anima_orden, autocontrol, gemini, gemini_pulido
from puente.escena import (ALTERNATE_OUTFITS, ALTERNATE_RANDOM, es_gala, otra_chaqueta, FIGURE_TAG, FORMATS, ORIGINAL_OUTFITS, condition_scene, draw_outfit, resolve_alternate, routine_of, shared_expression,
                           respetar_figuras, sin_nombre_en_traje_oficial, valid_scene)
from puente.proporciones import actualizar as aplicar_proporciones
from puente.etiquetas import split
from puente import para_illustrious
from puente.loras import baked_outfit, compatible, family_of, fuerza_cambios, training_bias
from puente import personaje_web
from puente.reparar import motivo_de
from puente.refinador import character_prompt, needs_refining, refine
from puente.etiquetas import for_model
from puente.personalidad import apply as with_personality
from puente.perfiles import PROFILES, SAMPLERS, SCHEDULERS, profile_key
from puente.procesos import entrenamiento_activo

MAX_SEED = 2**48 - 1
MAX_BATCH = 15
RETOQUE_LIMITE = 330   # segundos: si el autocontrol o el retoque se cuelgan, la imagen queda como salió


def script_retoque():
    raiz = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return raiz / "entrenador" / "retocar_caras.py"


def script_autocontrol():
    return script_retoque().with_name("autocontrol.py")


class EngineError(Exception):
    def __init__(self, message, status=503):
        super().__init__(message)
        self.status = status


GALLERY = "AnimeStudioNuevo"
# Trajes tan armados como el propio: con más fuerza la LoRA los mezcla con el suyo si comparten colores (Tenka, Yuki).
TRAJE_ARMADO, TRAJE_ARMADO_STRENGTH = ("Idol · militar con minifalda", "Idol · estilo militar de gala", "Militar · "), 0.6
GALA_BLAZER = 0.5
BAKED_OUTFIT_STRENGTH = 0.7  # LoRA con el traje en el trigger cuando Escena pide otra vestimenta
SPRITE_STRENGTH = 0.85  # LoRA de sprites (de pie, cuerpo entero, fondo gris) con pose / cámara / lugar de Escena
SPRITE_KEYS = ("pose", "camara", "fondo", "contexto")


def limitar_ropa_escena(chain, names, folder, choice):
    """Solo en la copia de esta imagen. Los trajes de ficha mantienen su ajuste propio."""
    if not choice or choice in ORIGINAL_OUTFITS or choice in (*ALTERNATE_OUTFITS, ALTERNATE_RANDOM):
        return chain
    result = []
    for name, strength in chain:
        if name in names:
            limit = fuerza_cambios(folder, name, "ropa") or TRAJE_ARMADO_STRENGTH
            strength = min(strength, limit)
        result.append((name, strength))
    return result


def file_name(picked):
    """Nombre de archivo con los personajes elegidos, sin los caracteres que Windows no acepta ni el «%» de las
    variables de ComfyUI. Sin personaje (o con un nombre vacío) queda «imagen»."""
    names = []
    for entry in picked or []:
        name = str(entry.get("nombre", "")) if isinstance(entry, dict) else ""
        name = re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*%\x00-\x1f]', " ", name)).strip(" .")
        if name and name not in names:
            names.append(name)
    return " y ".join(names)[:80].strip(" .") or "imagen"


def slashed(image):
    """ComfyUI en Windows devuelve la subcarpeta con barras invertidas; el puente y la APK usan "/"."""
    if isinstance(image, dict) and image.get("subfolder"):
        image = dict(image, subfolder=str(image["subfolder"]).replace("\\", "/"))
    return image


class Comfy:
    def __init__(self, port=8188):
        self.port = port
        self.base = f"http://127.0.0.1:{port}"
        self.lock = RLock()
        self.job = None
        self.recent = {}  # id -> lote anterior: el celular sigue pidiendo sus imágenes por id
        self.fichas = None  # función que da las fichas de la biblioteca (la pone el puente)
        self.loras_folder = None  # función que da la carpeta de LoRA (la pone el puente)
        self.salida = None  # función que da la carpeta output de ComfyUI (la pone el puente)
        self.store = None  # archivo donde sobreviven los lotes a un reinicio de la PC
        self.fallas_seguidas = 0   # imágenes que fallaron también al repetirlas
        self.motor_paths = None  # función que da (python, main.py) de ComfyUI (la pone el puente)
        self.herramientas = None  # función que da la carpeta de herramientas (detector de caras, OpenCV)
        self.retoques = {}  # prompt_id -> (proceso, inicio): retoque de caras chicas en curso

    def keep(self, path):
        """Carga y desde ahora guarda los lotes en «path»: sin esto, al reiniciar el programa
        las imágenes de la sesión de Crear daban «ya no está en la PC» aunque siguieran ahí."""
        self.store = path
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            for job in saved.get("lotes", []):
                if isinstance(job, dict) and isinstance(job.get("id"), str) and isinstance(job.get("ids"), list):
                    job["imagenes"] = [slashed(image) for image in job.get("imagenes") or []]
                    self.recent[job["id"]] = job
        except (OSError, ValueError, AttributeError, TypeError):
            pass   # dañado o con otra forma: empieza sin lotes, en vez de no abrir el puente

    def gallery_path(self, job_id=None, index=None):
        """Ruta en la galería (relativa a output/AnimeStudioNuevo) de una imagen de un lote."""
        with self.lock:
            job = self.job if not job_id or (self.job and self.job["id"] == job_id) else self.recent.get(job_id)
            if not job:
                raise EngineError("Esa imagen ya no está en la PC.", 404)
            images = job.get("imagenes") or []
            if index is None:
                index = job.get("indice")
            image = images[index] if index is not None and 0 <= index < len(images) else None
            if not image:
                raise EngineError("Todavía no hay una imagen disponible.", 404)
            folder = str(image.get("subfolder") or "").replace("\\", "/")
            if folder != GALLERY and not folder.startswith(GALLERY + "/"):
                raise EngineError("Esa imagen no está en la galería.", 404)
            return "/".join(part for part in (folder[len(GALLERY) + 1:], str(image["filename"])) if part)

    def relocate(self, moved):
        """Después de Guardar: los lotes siguen encontrando las imágenes que pasaron a la galería."""
        changed = False
        with self.lock:
            for job in list(self.recent.values()) + ([self.job] if self.job else []):
                for image in job.get("imagenes") or []:
                    if not isinstance(image, dict):
                        continue
                    folder = str(image.get("subfolder") or "").replace("\\", "/")
                    if not folder.startswith(GALLERY + "/" + UNSAVED):
                        continue
                    old = folder[len(GALLERY) + 1:] + "/" + str(image.get("filename"))
                    new = moved.get(old)
                    if new and new != old:
                        parent, _, name = new.rpartition("/")
                        image["subfolder"] = GALLERY + ("/" + parent if parent else "")
                        image["filename"] = name
                        changed = True
            if changed:
                self.save()

    def save(self):
        if not self.store:
            return
        jobs = list(self.recent.values()) + ([self.job] if self.job else [])
        try:
            temporary = self.store.with_suffix(".tmp")
            temporary.write_text(json.dumps({"lotes": jobs[-60:]}), encoding="utf-8")
            temporary.replace(self.store)
        except (OSError, TypeError, ValueError):
            pass

    def request(self, route, body=None, image=False, timeout=5):
        data = None if body is None else json.dumps(body).encode()
        request = Request(self.base + route, data, {"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=timeout) as response:
                limit = 20_000_000 if image else 4_000_000
                payload = response.read(limit + 1)
                if len(payload) > limit:
                    raise EngineError("La respuesta de ComfyUI supera el tamaño admitido.")
                return payload if image else json.loads(payload or b"{}")
        except HTTPError as error:
            if image and error.code == 404:
                raise EngineError("La imagen ya no está en la PC: se borró o se movió.", 404) from error
            raise EngineError(f"ComfyUI devolvió HTTP {error.code}.", 502) from error
        except (URLError, OSError, ValueError) as error:
            raise EngineError("ComfyUI no responde en la PC.") from error

    def from_disk(self, image):
        """PNG de la carpeta output de ComfyUI sin pasar por ComfyUI, o None. Nunca sale de esa carpeta."""
        try:
            if not callable(self.salida) or image.get("type") != "output":
                return None
            base = Path(self.salida()).resolve()
            path = (base / str(image.get("subfolder") or "") / str(image["filename"])).resolve()
            if not path.is_relative_to(base) or path.suffix.lower() != ".png" or path.stat().st_size > 20_000_000:
                return None
            return path.read_bytes()
        except Exception:  # sin galería configurada (LibraryError), ruta rara, archivo borrado
            return None

    def controlnets(self):
        return self.request("/models/controlnet")

    def upload(self, data, kind=".png"):
        """Sube una imagen de referencia a la carpeta input de ComfyUI y devuelve su nombre."""
        name = f"asn_control_{hashlib.sha256(data).hexdigest()[:20]}{kind}"
        boundary = "----KizunaImageForge" + token_hex(12)
        crlf = "\r\n"
        parts = []
        for field, value in (("type", "input"), ("overwrite", "true")):
            parts.append(f'--{boundary}{crlf}Content-Disposition: form-data; name="{field}"{crlf}{crlf}{value}{crlf}'.encode())
        content = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}.get(kind, "application/octet-stream")
        parts.append((f'--{boundary}{crlf}Content-Disposition: form-data; name="image"; filename="{name}"{crlf}'
                      f"Content-Type: {content}{crlf}{crlf}").encode() + data + crlf.encode())
        parts.append(f"--{boundary}--{crlf}".encode())
        request = Request(self.base + "/upload/image", b"".join(parts),
                          {"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            with urlopen(request, timeout=30) as response:
                answer = json.loads(response.read(100_000) or b"{}")
        except HTTPError as error:
            raise EngineError(f"ComfyUI rechazó la imagen (HTTP {error.code}).", 502) from error
        except (URLError, OSError, ValueError) as error:
            raise EngineError("ComfyUI no responde en la PC.") from error
        uploaded = answer.get("name") or name
        if answer.get("subfolder"):
            uploaded = f'{answer["subfolder"]}/{uploaded}'
        return uploaded

    def models(self):
        diffusion = self.request("/models/diffusion_models")
        checkpoints = self.request("/models/checkpoints")
        encoders = self.request("/models/text_encoders")
        vaes = self.request("/models/vae")
        anima = []
        if "qwen_3_06b_base.safetensors" in encoders and "qwen_image_vae.safetensors" in vaes:
            anima = sorted((name for name in diffusion if name.rsplit("/", 1)[-1].lower().startswith("anima")),
                           key=lambda name: ("turbo" not in name.lower(), name.lower()))
        models = [dict(nombre=name, familia="anima") for name in anima] + [
            dict(nombre=name, familia="checkpoint") for name in checkpoints]
        for model in models:
            model["perfil"] = profile_key(model["familia"], model["nombre"])
        return models

    def state(self):
        """Estado del lote: cada imagen es un prompt propio en la cola de ComfyUI y se informa apenas termina."""
        with self.lock:
            if not self.job:
                return {"estado": "libre"}
            job = self.job
            if job["estado"] in ("completada", "cancelada", "error"):
                return self.public(job)
            queue = self.request("/queue")
            running = {item[1] for item in queue.get("queue_running", [])}
            pending = {item[1] for item in queue.get("queue_pending", [])}
            for index, identifier in enumerate(job["ids"]):
                if job["fin"][index] or identifier in running or identifier in pending:
                    continue
                record = self.request("/history/" + identifier).get(identifier)
                if record:
                    images = [image for output in record.get("outputs", {}).values()
                              for image in output.get("images", []) if image.get("type") == "output"]
                    messages = record.get("status", {}).get("messages", [])
                    interrupted = any(message[0] == "execution_interrupted" for message in messages)
                    if not images and not interrupted and not job["cancelado"] and self.otra_vez(job, index, record, messages):
                        continue
                    if images and not interrupted and (job.get("retoque") or job.get("autocontrol")
                                                       or job.get("reescalar")) \
                            and not job["cancelado"] and not self.retoque_listo(identifier, images[0], job, index):
                        continue   # controlando la imagen y retocando las caras chicas: se muestra cuando termina
                    job["imagenes"][index] = slashed(images[0]) if images and not interrupted else None
                    job["fin"][index] = "cancelada" if interrupted else "completada" if images else "error"
                    if images:
                        self.fallas_seguidas = 0
                    if images and not interrupted:
                        job["indice"] = index
                        self.pulir(job, index, images[0])
                elif identifier in job["quitados"]:
                    job["fin"][index] = "cancelada"
            if all(job["fin"]):
                self.save()
                done = any(item == "completada" for item in job["fin"])
                job["estado"] = ("cancelada" if job["cancelado"] else "completada") if done else (
                    "cancelada" if job["cancelado"] or "cancelada" in job["fin"] else "error")
            elif job["estado"] != "cancelando":
                job["estado"] = "generando" if running & set(job["ids"]) or set(self.retoques) & set(job["ids"]) \
                    else "en_cola"
            return self.public(job)

    def otra_vez(self, job, index, record, messages):
        """La imagen falló en el motor: se libera la memoria de la placa y se pide una vez más, igual. Si vuelve a
        fallar, el lote dice por qué."""
        error = next((m[1] for m in messages if m[0] == "execution_error" and len(m) > 1 and isinstance(m[1], dict)), {})
        texto = f"{error.get('exception_type', '')} {error.get('exception_message', '')}".strip()
        motivo = motivo_de(texto)
        graph = record.get("prompt")
        if index in job.setdefault("reintentadas", []) or motivo in ("disco", "modelo") or not error \
                or not isinstance(graph, list) or len(graph) < 3:
            if error and motivo not in ("disco", "modelo"):
                self.fallas_seguidas += 1   # ni liberando la memoria: la reparación reinicia el motor
            job["motivo"] = {"memoria": "La placa se quedó sin memoria: probá con un tamaño menor.",
                             "disco": "No queda espacio en el disco de la PC.",
                             "modelo": "Falta un modelo o una LoRA, o está dañada: tocá «Reparar todo» en Ajustes."}.get(
                                 motivo, f"El motor falló: {texto[:200]}" if texto else "El motor no devolvió la imagen.")
            return False
        try:
            self.request("/free", {"unload_models": True, "free_memory": True})
        except EngineError:
            pass   # contesta sin cuerpo: igual libera
        try:
            nuevo = self.request("/prompt", {"prompt": graph[2], "client_id": str(uuid4())}, timeout=20)["prompt_id"]
        except (EngineError, KeyError, TypeError):
            return False
        job["reintentadas"].append(index)
        job["ids"][index] = str(UUID(nuevo))
        self.save()
        return True

    def pulir(self, job, index, image):
        """Gemini revisa una imagen de la tanda en segundo plano; la imagen ya se mostró y nadie lo espera."""
        datos = (job.get("pulido") or [None] * (index + 1))[index]
        if not datos or job.get("pulida") or not self.store or not callable(self.salida):
            return
        try:
            base = Path(self.salida()).resolve()
            path = (base / str(image.get("subfolder") or "") / str(image["filename"])).resolve()
            if path.is_relative_to(base) and gemini_pulido.lanzar(Path(self.store).parent, path, datos):
                job["pulida"] = True
        except Exception:  # noqa: BLE001 — es una ayuda: nunca corta la generación
            pass

    def retoque_listo(self, identifier, image, job=None, index=0):
        """Lanza (una vez) el autocontrol y el retoque de caras chicas de la imagen recién generada y dice si ya
        terminó. El autocontrol (entrenador/autocontrol.py) la compara con la ficha y la rehace o le borra la firma
        si salió mal; después, el retoque de caras. Corren aparte, con el Python de ComfyUI y las herramientas del
        entrenador; si algo falta o falla, la imagen queda tal como salió."""
        running = self.retoques.get(identifier)
        if running == "listo":
            return True
        if running:
            process, started = running
            if process.poll() is None and time.time() - started < RETOQUE_LIMITE:
                return False
            if process.poll() is None:
                process.kill()
            self.retoques[identifier] = "listo"
            return True
        try:
            python, main = self.motor_paths() if callable(self.motor_paths) else (None, None)
            tools = Path(self.herramientas()) if callable(self.herramientas) else None
            base = Path(self.salida()).resolve() if callable(self.salida) else None
            path = (base / str(image.get("subfolder") or "") / str(image["filename"])).resolve() if base else None
            ready = (python and main and Path(python).is_file() and tools and path and path.is_relative_to(base)
                     and path.is_file())
            retoque = bool(ready and (job or {}).get("retoque", True) and (tools / "modelos" / "animeface.xml").is_file()
                           and script_retoque().is_file())
            esperados = (job or {}).get("autocontrol") or []
            control = bool(ready and index < len(esperados) and esperados[index]
                           and (tools / "modelos" / "wd-vit-tagger-v3.onnx").is_file() and script_autocontrol().is_file())
        except Exception:  # noqa: BLE001 — sin galería, rutas raras: sin retoque
            ready = retoque = control = False
        lado = str((job or {}).get("reescalar") or "")
        reescalar = bool(ready and lado and script_reescalar().is_file()
                         and (Path(main).parent / "models" / "upscale_models" / MODELO_REESCALADO).is_file())
        if not (retoque or control or reescalar):
            self.retoques[identifier] = "listo"
            return True
        if control:
            comando = [python, "-s", "-X", "utf8", str(script_autocontrol()), "--imagen", str(path),
                       "--herramientas", str(tools), "--esperado", json.dumps(esperados[index], ensure_ascii=False),
                       "--puerto", str(self.port), "--comfy", str(Path(main).parent)]
            memoria = autocontrol.memoria(self.store.parent if self.store else None, (job or {}).get("familia", "anima"))
            if memoria:
                comando += ["--memoria", str(memoria)]
            if retoque:
                comando.append("--retoque")
        elif retoque:
            comando = [python, "-s", "-X", "utf8", str(script_retoque()), "--imagen", str(path), "--herramientas",
                       str(tools), "--puerto", str(self.port), "--comfy", str(Path(main).parent)]
        else:
            comando = [python, "-s", "-X", "utf8", str(script_reescalar()), "--imagen", str(path), "--lado", lado,
                       "--puerto", str(self.port), "--comfy", str(Path(main).parent)]
        if reescalar and (control or retoque):
            comando += ["--reescalar", lado]   # al final, después del control y el retoque
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        try:
            process = subprocess.Popen(
                comando,
                cwd=str(Path(main).parent), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            self.retoques[identifier] = "listo"
            return True
        self.retoques[identifier] = (process, time.time())
        while len(self.retoques) > 200:
            self.retoques.pop(next(iter(self.retoques)))
        return False

    @staticmethod
    def public(job):
        """Lo que ven los clientes: el lote completo y, arriba, los datos de la última imagen lista."""
        data = {key: value for key, value in job.items() if key not in ("fin", "quitados", "cancelado", "autocontrol",
                                                                   "pulido", "pulida")}
        index = job.get("indice")
        data["imagen"] = job["imagenes"][index] if index is not None else None
        data["semilla"] = job["semillas"][index if index is not None else 0]
        data["lote"] = {"total": len(job["ids"]), "listas": sum(item == "completada" for item in job["fin"]),
                        "terminadas": sum(bool(item) for item in job["fin"]), "indice": index}
        data["imagenes"] = list(job["imagenes"])
        data["semillas"] = list(job["semillas"])
        return json.loads(json.dumps(data))

    def start(self, parameters):
        training = entrenamiento_activo()
        if training:
            raise EngineError(f"La PC está entrenando la LoRA «{training.get('nombre', '')}». "
                              "Esperá a que termine para crear imágenes: la placa de video no alcanza para las dos cosas.", 409)
        positive = parameters.get("positivo")
        negative = parameters.get("negativo", "")
        name = parameters.get("modelo")
        lora = parameters.get("lora", "")
        loras = parameters.get("loras", [])
        count = parameters.get("cantidad", 1)
        if (not isinstance(positive, str) or not positive.strip() or len(positive) > 4000
                or not isinstance(negative, str) or len(negative) > 4000
                or not isinstance(name, str) or not isinstance(lora, str) or not isinstance(loras, list)
                or type(count) is not int or not 1 <= count <= MAX_BATCH
                or len(loras) > 6 or any(not isinstance(item, dict) or not isinstance(item.get("nombre"), str)
                                         or type(item.get("fuerza", 1.0)) not in (int, float)
                                         or not -3 <= item.get("fuerza", 1.0) <= 3 for item in loras)):
            raise EngineError(f"Revisá el prompt, el modelo, el tamaño y la cantidad (1 a {MAX_BATCH}).", 400)
        width, height = dimensions(parameters)
        reescalar = reescalado(parameters)   # se valida antes de encolar nada
        scene = parameters.get("escena", {})
        original_outfit = parameters.get("ropa_original", "")
        character_text = parameters.get("personajes_prompt", "")
        outfit_negative = parameters.get("ropa_negativo_original", "")
        if (not valid_scene(scene) or not isinstance(original_outfit, str) or len(original_outfit) > 4000
                or not isinstance(outfit_negative, str) or len(outfit_negative) > 4000
                or not isinstance(character_text, str) or len(character_text) > 4000):
            raise EngineError("Opción de escena inválida.", 400)
        try:
            fichas = self.fichas() if callable(self.fichas) else None
        except Exception:
            fichas = None
        with self.lock:
            if self.state()["estado"] in ("en_cola", "generando", "cancelando"):
                raise EngineError("Ya hay una generación de Kizuna Image Forge en curso.", 409)
            model = next((model for model in self.models() if model["nombre"] == name), None)
            if not model:
                raise EngineError("El modelo seleccionado no está disponible.", 400)
            chain = [(item["nombre"], float(item.get("fuerza", 1.0))) for item in loras if item["nombre"]]
            if lora and lora not in (name for name, _ in chain):
                chain.insert(0, (lora, float(parameters.get("lora_fuerza", 1.0))))
            available = self.request("/models/loras")
            # Las fichas compartidas traen LoRA que en otra PC todavía no se descargaron: se genera sin ellas
            # (el prompt de la ficha ya describe al personaje) en lugar de cortar la generación.
            chain = [(lora_name, strength) for lora_name, strength in chain if lora_name in available]
            options = sampling(parameters, PROFILES[model["perfil"]])
            control = self.control(parameters.get("control"), model)
            family = PROFILES[model["perfil"]]["familia"]
            # Refinador automático: lo escrito en lenguaje natural («Romelia comiendo un helado en la playa») pasa
            # a etiquetas para este motor; un personaje nombrado que no estaba elegido entra con su ficha y sus LoRA.
            # Crear (PC y celular) guarda una copia del texto del personaje al elegirlo: lo que se corrige después en
            # la ficha viva (Yuki con menos busto, 12-12-2026) no llegaba hasta volver a elegirla. Se pone al día acá.
            positive, character_text, negative = ficha_al_dia(
                positive, character_text, negative, fichas, lambda e: character_prompt(e, family))
            if parameters.get("refinar", True) is not False:
                positive, character_text, negative, chain = self.refine_prompt(
                    positive, character_text, negative, chain, family, fichas, available)
            if family == "anima":
                positive, scene = a_mano.a_escena(positive, character_text, scene)
            # Lo escrito a mano le gana a la ficha en esta imagen: «con ojos verdes», «con un vestido rojo» (puente/a_mano).
            hand_outfit, hand_limit, hand_look, hand_closed = False, None, False, False
            hand_body = [t for t in a_mano.pedidas(positive, character_text) if FIGURE_TAG.fullmatch(to_tag(t))]
            alone = chosen(character_text, fichas, lambda e: character_prompt(e, family))
            if len(alone) == 1:
                if not scene.get("fondo"):
                    positive = a_mano.con_lugar(positive, character_text)
                hand_limit = a_mano.tope_lora(alone[0], positive, character_text)
                hand_look = a_mano.otro_aspecto(alone[0], positive, character_text)
                hand_closed = family == "anima" and a_mano.tapa_el_traje(positive, character_text)
                altered, positive, character_text, negative, dropped = a_mano.aplicar(
                    alone[0], positive, character_text, negative,
                    vestida=bool(scene.get("ropa")) and scene.get("ropa") not in ORIGINAL_OUTFITS)
                if dropped:
                    fichas = [altered if entry is alone[0] else entry for entry in fichas]
                    worn = {to_tag(part) for part in split(original_outfit)}
                    original_outfit = ", ".join(part for part in split(original_outfit) if to_tag(part) not in dropped)
                    hand_outfit = bool(worn) and len(worn & set(dropped)) * 2 > len(worn)
            # Un personaje sin ficha que Crear armó desde Danbooru cuenta como uno elegido: Escena le cambia la ropa,
            # suma a la cantidad de personas y el autocontrol lo compara con su diseño.
            for hallado in personaje_web.en_prompt(positive, character_text, fichas):
                virtual = personaje_web.ficha(hallado)
                have = {to_tag(part) for part in split(positive)}
                own = [part for part in split(character_prompt(virtual, family)) if to_tag(part) in have]
                character_text = ", ".join(part for part in [character_text.strip().rstrip(","), *own] if part)
                worn = [part for part in split(virtual["ropa"]) if to_tag(part) in have]
                original_outfit = ", ".join(part for part in [original_outfit.strip().rstrip(","), *worn] if part)
                fichas = [*(fichas or []), {**virtual, "positivo": ", ".join([hallado["persona"], *own]), "danbooru": ", ".join(own),
                                            "illustrious": ", ".join(own), "ropa": ", ".join(worn)}]
            picked = chosen(character_text, fichas, lambda e: character_prompt(e, family))
            # LoRA entrenados con sprites (fondo gris liso, «character sprite»): con fondo de Escena eso va al negativo.
            folder = self.loras_folder() if callable(getattr(self, "loras_folder", None)) else None
            if folder:   # una LoRA de otra familia no hace nada y confunde las reglas de vestimenta de abajo
                chain = [(lora_name, strength) for lora_name, strength in chain
                         if compatible(family_of(folder, lora_name), family)]
            if family == "checkpoint":
                positive, named = para_illustrious.adaptar(positive, character_text, picked, folder,
                                                           [lora_name for lora_name, _ in chain])
                # Con «hatsune miku» sumado, una versión de Miku se confundía con la ficha de la común: ahí queda el de antes.
                if [e.get("id") for e in chosen(named, fichas, lambda e: character_prompt(e, family))] == [
                        e.get("id") for e in picked]:
                    character_text = named
            bias = tuple(dict.fromkeys(tag for lora_name, _ in chain for tag in training_bias(folder, lora_name)))
            # LoRA con el traje dentro del trigger (ninguna prenda en sus etiquetas): con otra vestimenta de Escena
            # va con menos fuerza, si no dibuja su traje encima de lo pedido (Miku Magical Mirai 2025 desnuda).
            baked = {lora_name for lora_name, _ in chain if baked_outfit(folder, lora_name)}
            sprites = {lora_name for lora_name, _ in chain if training_bias(folder, lora_name)}
            character_loras = {lora["nombre"] for entry in picked for lora in entry.get("loras") or []
                               if isinstance(lora, dict) and lora.get("nombre")} & {lora_name for lora_name, _ in chain}
            genders = [gender(entry) for entry in picked]
            fixed = parameters.get("semilla") is not None
            # Desde el celular: queda en «Sin guardar» hasta que se toca Guardar (visor, galería o Crear).
            # El archivo lleva el nombre del personaje («Hatsune Miku (PPPP)_00001_.png»); sin ficha, «imagen».
            base = file_name(picked)
            prefix = (f"{GALLERY}/{UNSAVED}/{base}_{time.strftime('%Y%m%d-%H%M%S')}"
                      if parameters.get("temporal") is True else f"{GALLERY}/{base}")
            ids, seeds, expected, polish = [], [], [], []
            client = str(uuid4())
            # Autocontrol: cada imagen se compara con su ficha al terminar; lo que a una ficha le falla seguido se
            # corrige de entrada (refuerzo en el positivo y, en Turbo, CFG 2 con la falla en el negativo).
            control_on = parameters.get("autocontrol", True) is not False and not control
            learned = autocontrol.memoria(self.store.parent if self.store else None, family)
            for index in range(count):
                # Semilla fija: la elegida y las siguientes. Al azar: una nueva por imagen (y un sorteo de escena nuevo).
                seed = (options["semilla"] + index) % (MAX_SEED + 1) if fixed else (
                    options["semilla"] if index == 0 else randbits(31))
                each = dict(options, semilla=seed, nitidez=parameters.get("nitidez") is True)
                # Lo «Aleatorio» de Escena se sortea siempre de nuevo: con semilla fija (p. ej. tras «Usar ajustes»)
                # cada tanda repetía la misma escena. Para repetir una imagen exacta, su prompt ya trae la escena.
                # «Traje alternativo» de Escena: la vestimenta cargada en la ficha (cada imagen sortea de nuevo).
                drawn = draw_outfit(scene, random.Random(randbits(31)))
                each_scene = resolve_alternate(drawn, picked, random.Random(randbits(31)))
                swapped = bool(each_scene.get("ropa")) and each_scene.get("ropa") not in ORIGINAL_OUTFITS
                staged = any(each_scene.get(key) for key in SPRITE_KEYS)
                # Turbo (CFG 1): el negativo no actúa y el LoRA del personaje dibuja su traje de siempre encima de la
                # vestimenta de Escena (Hitori con la campera rosa sobre el uniforme). Va como un LoRA con traje.
                outfit_locked = baked | (character_loras if (swapped or hand_outfit) and each["cfg"] <= 1 else set())
                each_chain = [(lora_name, round(strength * (BAKED_OUTFIT_STRENGTH if (swapped or hand_outfit) and lora_name in outfit_locked
                                                            else SPRITE_STRENGTH if staged and lora_name in sprites else 1), 2))
                              for lora_name, strength in chain]
                # Lo pedido se tiene que ver: la LoRA del personaje no lo tapa. Manda lo medido al entrenarla; sin medir, el tope.
                if (hand_limit or swapped) and each["cfg"] <= 1:
                    own = dict(chain)
                    dressed = swapped or hand_outfit
                    # otro pelo u otros ojos, o una prenda encima de su traje: cada pedido con su medida
                    restyled = hand_limit == a_mano.TOPE_DISENO and (hand_look or not dressed)
                    limited = []
                    for lora_name, strength in each_chain:
                        mine = lora_name in character_loras
                        limits = ([fuerza_cambios(folder, lora_name, "ropa")] if mine and dressed else []) + (
                            [fuerza_cambios(folder, lora_name, "diseno") or hand_limit] if mine and restyled else [])
                        measured = min(limits) if limits and all(limits) else None
                        if measured:   # reemplaza la rebaja general por traje, no la de los sprites
                            strength = min(strength if staged and lora_name in sprites else own[lora_name], measured)
                        elif hand_limit and mine:
                            strength = min(strength, hand_limit)
                        if mine and hand_closed:   # el buzo de Kanata salía con el cuello y las mangas de su uniforme
                            strength = min(strength, a_mano.TOPE_DISENO)
                        if mine and swapped and str(each_scene["ropa"]).startswith(TRAJE_ARMADO):
                            strength = min(strength, TRAJE_ARMADO_STRENGTH)
                            # Uniforme de gala sobre una LoRA con blazer: dibujaba la solapa del suyo (marrón en Alisa
                            # y Yuki). Nombrar el color no alcanza; a la mitad sale la del traje y la cara se mantiene.
                            if es_gala(each_scene["ropa"]) and "blazer" in original_outfit:
                                strength = round(strength * GALA_BLAZER, 2)
                        elif mine and swapped and otra_chaqueta(each_scene, original_outfit):
                            strength = round(strength * GALA_BLAZER, 2)
                        limited.append((lora_name, strength))
                    each_chain = limited
                if swapped:
                    each_chain = limitar_ropa_escena(each_chain, character_loras, folder, drawn.get("ropa"))
                asked_tags = set()
                pos, neg = condition_scene(positive, negative, each_scene, randbits(31) if fixed else seed, original_outfit, character_text, fichas,
                                           family, outfit_negative, bias, each["cfg"], baked_outfit=swapped and bool(outfit_locked),
                                           routine=routine_of(picked[0]) if len(picked) == 1 else (), asked_tags=asked_tags,
                                           hand_solved=len(alone) == 1, figura_a_mano=hand_body)
                pos = shared_expression(pos, each_scene, len(picked), family, randbits(31) if fixed else seed + 11)  # para todos
                # La personalidad de la ficha: expresión y gesto propios si Escena / lo escrito no los eligieron.
                if len(picked) == 1 and parameters.get("personalidad", True) is not False:
                    pos = with_personality(pos, picked[0], randbits(31) if fixed else seed + 7, scene=each_scene,
                                           asked=asked_tags)
                pos, neg = no_clones(pos, neg, genders, family == "anima")   # nunca el mismo personaje dos veces en la imagen
                pos, neg = autocontrol.ojos_vivos(pos, neg, family)   # ojos con vida: revisados antes de generar
                if family == "checkpoint" and len(picked) == 1:   # lo que esta ficha dibuja de más en WAI
                    asked = {to_tag(part) for part in split(pos)}
                    pesky = [tag for tag in para_illustrious.negativo_wai(picked[0], not swapped)
                             if to_tag(tag) not in asked and to_tag(tag) not in {to_tag(part) for part in split(neg)}]
                    neg = ", ".join(part for part in [neg.strip().rstrip(","), *pesky] if part)
                boosts, each_polish = [], None
                if control_on and len(picked) == 1:
                    boosts, extra_negative = autocontrol.aprendido(learned, str(picked[0].get("nombre", "")))
                    if boosts or extra_negative:
                        pos, neg = autocontrol.aplicar(pos, neg, boosts, extra_negative)
                        if extra_negative and each["cfg"] < autocontrol.CFG_APRENDIDO:
                            each = dict(each, cfg=autocontrol.CFG_APRENDIDO)
                # «Pulir con Gemini», con o sin autocontrol: lo que le falló a esta ficha en las últimas va con más peso.
                if len(picked) == 1 and self.store and gemini.pule():
                    each_polish = gemini_pulido.preparar(picked[0], pos, family)
                    wrong, spare = gemini_pulido.aprendido(Path(self.store).parent, picked[0], family)
                    if wrong or spare:
                        pos, neg = gemini_pulido.aplicar(pos, neg, wrong, spare, boosts)
                if len(picked) == 1 and family == "anima":
                    de_ficha = {to_tag(part) for part in split(character_text)}
                    a_mano_puesto = [part for part in split(positive) if to_tag(part) not in de_ficha]
                    # algo escrito a mano puede ser un lugar: ahí no se agrega ninguno
                    pos = autocontrol.cuerpo_entero(pos, a_mano_puesto, lugar=bool(a_mano_puesto) or any(
                        each_scene.get(key) for key in ("fondo", "contexto", "clima", "luz", "efectos")))
                if picked:
                    identidades = []
                    for ficha in picked:
                        copia = dict(ficha)
                        aplicar_proporciones(copia, ficha.get("medidas"))
                        identidades.append(copia.get("positivo") or character_prompt(ficha, family))
                    pos, neg = respetar_figuras(pos, neg, identidades, hand_body)
                each_expected = autocontrol.esperado(
                    picked, pos, traje_original=not swapped,
                    retratos=Path(self.store).parent / "retratos" if self.store else None) if control_on else None
                if len(picked) == 1 and family == "anima":
                    pos = sin_nombre_en_traje_oficial(pos, picked[0])
                if family == "checkpoint" and len(picked) == 1 and not os.environ.get("KIF_WAI_VIEJO"):
                    de_ficha = {to_tag(part) for part in split(character_text)}
                    pos, neg = para_illustrious.ordenar(pos, neg, picked[0], asked_tags,
                                                        [part for part in split(positive) if to_tag(part) not in de_ficha])
                if family == "anima" and not os.environ.get("KIF_ANIMA_VIEJO"):   # la pose y la cara pedidas, al pie de la letra
                    pos = anima_orden.cumplir(pos, character_text)
                if parameters.get("calidad", False) is True:
                    pos = with_quality(pos, PROFILES[model["perfil"]])
                pos = for_model(pos, family, rating=parameters.get("clasificacion", True) is not False)
                neg = for_model(neg, family, order=False)
                graph = workflow(model, pos, neg, width, height, each_chain, each, control, prefix)
                # ComfyUI a veces tarda en aceptar el siguiente prompt (terminando o cargando el modelo): se reintenta
                # antes de dar el lote por cortado, para no quedarse en silencio con una sola imagen.
                identifier = None
                for attempt in range(3):
                    try:
                        identifier = self.request("/prompt", {"prompt": graph, "client_id": client}, timeout=20)["prompt_id"]
                        break
                    except EngineError:
                        if attempt == 2 and not ids:
                            raise
                        time.sleep(0.8)
                if identifier is None:
                    break
                ids.append(str(UUID(identifier)))
                seeds.append(seed)
                expected.append(each_expected)
                polish.append(each_polish)
            if self.job:
                self.recent[self.job["id"]] = self.job
                while len(self.recent) > 60:
                    self.recent.pop(next(iter(self.recent)))
            self.job = {"id": ids[0], "ids": ids, "estado": "en_cola", "imagenes": [None] * len(ids),
                        "fin": [None] * len(ids), "quitados": [], "cancelado": False, "indice": None,
                        "semillas": seeds, "modelo": name, "familia": family, "ancho": width, "alto": height,
                        "pasos": options["pasos"], "cfg": options["cfg"], "loras": [
                            {"nombre": name, "fuerza": strength} for name, strength in chain],
                        "control": control,
                        # Caras chicas (cuerpo entero, varios personajes): se retocan de cerca con la misma LoRA.
                        "retoque": parameters.get("retoque_cara", True) is not False and not control,
                        "autocontrol": expected if control_on else [],
                        "pulido": polish,
                        # 1080 (como sale), 2k o 4k: el reescalado con Real-ESRGAN anime va al final de todo
                        "reescalar": reescalar}
            self.save()
            return self.public(self.job)

    def refine_prompt(self, positive, character_text, negative, chain, family, fichas, available):
        selected = {to_tag(part) for part in split(character_text)}
        extras = ", ".join(part for part in split(positive) if to_tag(part) not in selected)
        if not extras or not needs_refining(extras):
            return positive, character_text, negative, chain
        try:
            result = refine(extras, family, fichas or [], character_text)
        except Exception:
            return positive, character_text, negative, chain
        added = [entry for entry in fichas or [] if str(entry.get("id", "")) in result["personajes"]]
        if added:
            texts = [character_text] if character_text.strip() else []
            texts += [character_prompt(entry, family) for entry in added]
            character_text = ", ".join(text for text in texts if text.strip())
            extra_negative = [tag for entry in added for tag in split(entry.get("negativo", ""))]
            negative = ", ".join(dict.fromkeys(split(negative) + extra_negative))
            folder = self.loras_folder() if callable(getattr(self, "loras_folder", None)) else None
            names = {name for name, _ in chain}
            for entry in added:
                for item in entry.get("loras") or []:
                    name = str(item.get("nombre", "")) if isinstance(item, dict) else ""
                    if (name and name not in names and name in available and len(chain) < 6
                            and compatible(family_of(folder, name), family)):
                        chain.append((name, float(item.get("fuerza", 1.0))))
                        names.add(name)
        return result["positivo"], character_text, negative, chain

    def control(self, value, model):
        """Valida el ControlNet Canny pedido; solo existe para checkpoints Illustrious/NoobAI."""
        if value in (None, False, {}):
            return None
        if not isinstance(value, dict):
            raise EngineError("Revisá los datos de ControlNet.", 400)
        if model["familia"] == "anima":
            raise EngineError("ControlNet Canny no funciona con modelos Anima. Elegí un modelo Illustrious o NoobAI.", 400)
        image, name = value.get("imagen"), value.get("modelo")
        numbers = {key: value.get(key, default) for key, default in
                   (("fuerza", 0.7), ("inicio", 0.0), ("fin", 0.8), ("bajo", 0.4), ("alto", 0.8))}
        if (not isinstance(image, str) or not image.startswith(("asn_control_", "AnimeStudioNuevo/"))
                or len(image) > 200 or ".." in image or "\\" in image or not isinstance(name, str)
                or any(type(number) not in (int, float) for number in numbers.values())
                or not 0 <= numbers["fuerza"] <= 2 or not 0 <= numbers["inicio"] < numbers["fin"] <= 1
                or not 0.01 <= numbers["bajo"] <= 0.99 or not 0.01 <= numbers["alto"] <= 0.99
                or numbers["bajo"] > numbers["alto"]):
            raise EngineError("Revisá la imagen, la fuerza, el rango y los umbrales de ControlNet.", 400)
        if name not in self.controlnets():
            raise EngineError("El modelo de ControlNet elegido no está instalado.", 400)
        return dict(imagen=image, modelo=name, **{key: float(number) for key, number in numbers.items()})

    def stop(self):
        """Saca de la cola las imágenes que faltan e interrumpe la que se está generando."""
        with self.lock:
            job = self.state()
            if job["estado"] not in ("en_cola", "generando"):
                return job
            queue = self.request("/queue")
            running = {item[1] for item in queue.get("queue_running", [])}
            waiting = [identifier for index, identifier in enumerate(self.job["ids"])
                       if not self.job["fin"][index] and identifier not in running]
            if waiting:
                self.request("/queue", {"delete": waiting})
                self.job["quitados"].extend(waiting)
            current = [identifier for identifier in self.job["ids"] if identifier in running]
            for identifier in current:
                self.request("/interrupt", {"prompt_id": identifier})
            for identifier in self.job["ids"]:
                running = self.retoques.get(identifier)
                if isinstance(running, tuple) and running[0].poll() is None:
                    running[0].kill()
            self.job["cancelado"] = True
            self.job["estado"] = "cancelando"
            return self.state()

    def image(self, index=None, job_id=None):
        with self.lock:
            if job_id and not (self.job and self.job["id"] == job_id):
                # Lote anterior: nunca devolver la imagen del lote actual con el id de otro (el celular la guarda un año).
                old = self.recent.get(job_id)
                if not old:
                    raise EngineError("Esa imagen ya no está en la PC.", 404)
                if index is None:
                    index = old.get("indice")
                image = None
                if index is not None and 0 <= index < len(old["ids"]):
                    image = old["imagenes"][index]
                    if not image:
                        record = self.request("/history/" + old["ids"][index]).get(old["ids"][index]) or {}
                        found = [item for output in record.get("outputs", {}).values()
                                 for item in output.get("images", []) if item.get("type") == "output"]
                        image = old["imagenes"][index] = slashed(found[0]) if found else None
            else:
                job = self.state()
                images = job.get("imagenes") or []
                image = job.get("imagen") if index is None else (images[index] if 0 <= index < len(images) else None)
            if not image:
                raise EngineError("Todavía no hay una imagen disponible.", 404)
            try:
                payload = self.request("/view?" + urlencode(image), image=True)
            except EngineError as error:
                # ComfyUI reiniciando o apagado: la imagen ya está guardada en disco, se lee de ahí.
                payload = self.from_disk(image)
                if payload is None:
                    raise error
            if not payload.startswith(b"\x89PNG\r\n\x1a\n"):
                raise EngineError("ComfyUI no devolvió una imagen PNG.", 502)
            return payload

REESCALADOS = ("1080", "2k", "4k")
MODELO_REESCALADO = "RealESRGAN_x4plus_anime_6B.pth"


def reescalado(parameters):
    """«2k» / «4k» si se pidió reescalar; «» para 1080 (la imagen tal como sale, lo de siempre)."""
    valor = str(parameters.get("reescalar") or "1080").strip().lower()
    if valor not in REESCALADOS:
        raise EngineError("El reescalado puede ser 1080, 2k o 4k.", 400)
    return "" if valor == "1080" else valor


def script_reescalar():
    return script_retoque().with_name("reescalar.py")


def dimensions(parameters):
    if "ancho" in parameters or "alto" in parameters:
        width, height = parameters.get("ancho"), parameters.get("alto")
        if (type(width) is not int or type(height) is not int or not 256 <= width <= 2048
                or not 256 <= height <= 2048 or width % 8 or height % 8):
            raise EngineError("El ancho y el alto deben ser múltiplos de 8 entre 256 y 2048.", 400)
        return width, height
    size = parameters.get("tamano", 768)
    orientation = parameters.get("formato", "cuadrado")
    if (type(size) is not int or size not in (512, 768, 1024)
            or not isinstance(orientation, str) or orientation not in FORMATS):
        raise EngineError("Revisá el prompt, el modelo y el tamaño.", 400)
    short_side = size * 3 // 4
    width = short_side if orientation == "vertical" else size
    height = short_side if orientation == "horizontal" else size
    return width, height


def sampling(parameters, profile):
    steps = parameters.get("pasos", profile["pasos"])
    cfg = parameters.get("cfg", profile["cfg"])
    sampler = parameters.get("sampler", profile["sampler"])
    scheduler = parameters.get("scheduler", profile["scheduler"])
    seed = parameters.get("semilla")
    strength = parameters.get("lora_fuerza", 1.0)
    if (type(steps) is not int or not 1 <= steps <= 150
            or type(cfg) not in (int, float) or not 0 <= cfg <= 30
            or sampler not in SAMPLERS or scheduler not in SCHEDULERS
            or type(strength) not in (int, float) or not -3 <= strength <= 3
            or (seed is not None and (type(seed) is not int or not 0 <= seed <= MAX_SEED))):
        raise EngineError("Revisá pasos, CFG, sampler, scheduler, semilla y fuerza de LoRA.", 400)
    return dict(pasos=steps, cfg=float(cfg), sampler=sampler, scheduler=scheduler,
                semilla=randbits(31) if seed is None else seed, lora_fuerza=float(strength),
                vpred=profile["vpred"])


def with_quality(positive, profile):
    tags = profile["calidad"]
    if tags.split(",")[0].strip() in positive:
        return positive
    return f"{tags}, {positive}" if profile["calidad_primero"] else f"{positive}, {tags}"


# Varias LoRA a la vez en un modelo destilado (Anima Turbo, CFG ≤ 1,5) se suman y queman la imagen: dos personajes a
# 0,6 + 0,45 salían con blancos reventados y halos; solas o con la suma en 0,75 salen limpias (10-12-2026, misma
# semilla). Si la suma pasa el tope, todas bajan en la misma proporción y cada personaje conserva su balance.
TOPE_LORAS_TURBO = 0.75


def repartir_loras(loras, model, options):
    loras = list(loras)
    if len(loras) < 2 or model.get("familia") != "anima" or options.get("cfg", 1) > 1.5:
        return loras
    total = sum(max(0.0, float(strength)) for _, strength in loras)
    if total <= TOPE_LORAS_TURBO:
        return loras
    factor = TOPE_LORAS_TURBO / total
    return [(lora, round(float(strength) * factor, 3) if strength > 0 else strength) for lora, strength in loras]


def workflow(model, positive, negative, width, height, loras=(), options=None, control=None,
             prefix="AnimeStudioNuevo/imagen"):
    def node(kind, **inputs):
        return {"class_type": kind, "inputs": inputs}

    options = options or sampling({}, PROFILES[model.get("perfil") or profile_key(model["familia"], model["nombre"])])
    name = model["nombre"]
    if model["familia"] == "anima":
        nodes = {
            "1": node("UNETLoader", unet_name=name, weight_dtype="default"),
            "8": node("CLIPLoader", clip_name="qwen_3_06b_base.safetensors", type="stable_diffusion"),
            "9": node("VAELoader", vae_name="qwen_image_vae.safetensors"),
        }
        clip, vae = ["8", 0], ["9", 0]
    else:
        nodes = {"1": node("CheckpointLoaderSimple", ckpt_name=name)}
        clip, vae = ["1", 1], ["1", 2]
    model_link = ["1", 0]
    if isinstance(loras, str):
        loras = [(loras, options["lora_fuerza"])] if loras else []
    loras = repartir_loras(loras, model, options)
    for index, (lora, strength) in enumerate(loras):
        key = str(20 + index)
        # Anima también pasa por el clip: las LoRA entrenadas con train_llm_adapter traen
        # capas del codificador de texto (lora_te_*) y sin ellas la palabra de activación no significa nada.
        nodes[key] = node("LoraLoader", model=model_link, clip=clip, lora_name=lora,
                          strength_model=strength, strength_clip=strength)
        clip = [key, 1]
        model_link = [key, 0]
    if options["vpred"] and model["familia"] != "anima":
        nodes["11"] = node("ModelSamplingDiscrete", model=model_link, sampling="v_prediction", zsnr=True)
        model_link = ["11", 0]
    nodes.update({
        "2": node("CLIPTextEncode", text=positive, clip=clip),
        "3": node("CLIPTextEncode", text=negative, clip=clip),
    })
    conditioning = (["2", 0], ["3", 0])
    if control:
        if model["familia"] == "anima":
            raise EngineError("ControlNet Canny no funciona con modelos Anima.", 400)
        nodes.update({
            "30": node("LoadImage", image=control["imagen"]),
            "31": node("Canny", image=["30", 0], low_threshold=control["bajo"], high_threshold=control["alto"]),
            "32": node("ControlNetLoader", control_net_name=control["modelo"]),
            "33": node("ControlNetApplyAdvanced", positive=["2", 0], negative=["3", 0], control_net=["32", 0],
                       image=["31", 0], strength=control["fuerza"], start_percent=control["inicio"],
                       end_percent=control["fin"], vae=vae),
        })
        conditioning = (["33", 0], ["33", 1])
    nodes.update({
        "4": node("EmptyLatentImage", width=width, height=height, batch_size=1),
        "5": node("KSampler", model=model_link, positive=conditioning[0], negative=conditioning[1],
                  latent_image=["4", 0], seed=options["semilla"], steps=options["pasos"],
                  cfg=options["cfg"], sampler_name=options["sampler"],
                  scheduler=options["scheduler"], denoise=1),
        "6": node("VAEDecode", samples=["5", 0], vae=vae),
        "7": node("SaveImage", images=["6", 0], filename_prefix=prefix),
    })
    if options.get("nitidez"):
        segunda_pasada(nodes, model_link, loras, vae, width, height)
    return nodes


# Nitidez: una segunda pasada al estilo hires-fix. La imagen se agranda ×1,5 (lanczos), se vuelve a muestrear con la
# misma semilla a denoise 0,35 y vuelve al tamaño pedido: ojos, iris y líneas finas salen definidos en vez de borrosos.
# Con una sola LoRA, en esa pasada va reforzada (×1,5, tope 0,9; nunca menos): las caras se parecen más al personaje.
# Medido el 11-12-2026 en la 3070 Ti con Anima Turbo: suma ~26 s a cada imagen (10 s → 36 s), por eso va apagada.
# Sus nodos llevan la marca NITIDEZ: el autocontrol, el retoque de caras, borrar texto y la lectura de los PNG la
# reconocen (el muestreo base sigue siendo el «5»; la LoRA reforzada no es una LoRA más de la imagen).
NITIDEZ = "nitidez"
NITIDEZ_ESCALA, NITIDEZ_DENOISE, NITIDEZ_LORA, NITIDEZ_TOPE = 1.5, 0.35, 1.5, 0.9


def segunda_pasada(nodes, model_link, loras, vae, width, height):
    def node(kind, **inputs):
        return {"class_type": kind, "inputs": inputs, "_meta": {"title": NITIDEZ}}

    base = nodes["5"]["inputs"]
    if len(loras) == 1:
        strength = loras[0][1]
        extra = round(max(0.0, min(NITIDEZ_TOPE, strength * NITIDEZ_LORA) - strength), 3)
        if extra > 0:   # sobre el modelo que ya trae la LoRA: suma la diferencia hasta la fuerza reforzada
            nodes["60"] = node("LoraLoaderModelOnly", model=model_link, lora_name=loras[0][0], strength_model=extra)
            model_link = ["60", 0]
    nodes.update({
        "61": node("ImageScaleBy", image=["6", 0], upscale_method="lanczos", scale_by=NITIDEZ_ESCALA),
        "62": node("VAEEncode", pixels=["61", 0], vae=vae),
        "63": node("KSampler", **dict(base, model=model_link, latent_image=["62", 0], denoise=NITIDEZ_DENOISE)),
        "64": node("VAEDecode", samples=["63", 0], vae=vae),
        "65": node("ImageScale", image=["64", 0], upscale_method="lanczos", width=width, height=height, crop="disabled"),
    })
    nodes["7"]["inputs"]["images"] = ["65", 0]


def ficha_al_dia(positive, character_text, negative, fichas, prompt_of):
    """El positivo, el texto de personajes y el negativo con las fichas vivas de los personajes elegidos.

    Lo que la copia guardada en Crear tiene y la ficha ya no (o ahora rechaza en su negativo) sale del positivo; lo
    nuevo de la ficha entra junto a su vecino, un peso cambiado se actualiza y su negativo se completa. Si la copia difiere
    en más de un tercio, no se toca nada: no es una edición de la ficha sino otro personaje que no se reconoció."""
    if not character_text.strip() or not fichas:
        return positive, character_text, negative
    picked = chosen(character_text, fichas, prompt_of)
    if not picked:
        return positive, character_text, negative
    old = {bare(part) for part in split(character_text)}
    new_parts = list(dict.fromkeys(part for entry in picked for part in split(prompt_of(entry))))
    new = {bare(part) for part in new_parts}
    rejected = {bare(part) for entry in picked for part in split(str(entry.get("negativo", "")))}
    gone = (old - new) | (old & rejected)
    if len(old - new) > len(old) / 3:
        return positive, character_text, negative
    removed = [part for part in split(positive) if bare(part) in gone]
    parts = [part for part in split(positive) if bare(part) not in gone]
    # Mismo rasgo con otro peso en la ficha («(small breasts:1.2)» -> 1.3): si el positivo lo trae igual que la
    # copia, va el de la ficha; si el usuario lo reescribió a mano, queda el suyo.
    copy_of = {bare(part): part.strip() for part in split(character_text)}
    live = {bare(part): part for part in new_parts}
    changed = [(part, live[bare(part)]) for part in parts if bare(part) in live
               and part.strip() == copy_of.get(bare(part)) and part.strip() != live[bare(part)].strip()]
    parts = [dict(changed).get(part, part) for part in parts]
    # Solo entra lo nuevo de la ficha: lo de la copia que el usuario sacó del positivo (el uniforme, al pedir
    # bikini) no vuelve. Cada rasgo nuevo va al lado del que lo precede en la ficha.
    have = {bare(part) for part in parts}
    added = []
    for index, part in enumerate(new_parts):
        if bare(part) in old or bare(part) in have:
            continue
        before = [bare(x) for x in new_parts[:index]]
        spot = max((i for i, x in enumerate(parts) if bare(x) in before), default=None)
        if spot is None:
            spot = max((i for i, x in enumerate(parts) if bare(x) in old | new), default=len(parts) - 1)
        parts.insert(spot + 1, part)
        have.add(bare(part))
        added.append(part)
    negative_parts = split(negative)
    seen = {bare(part) for part in negative_parts}
    for entry in picked:
        for part in split(str(entry.get("negativo", ""))):
            if bare(part) not in seen:
                negative_parts.append(part)
                seen.add(bare(part))
    if removed or added or changed:
        print(f"[ficha al día] fuera: {removed}; nuevas: {added}; peso: {changed}", flush=True)
    return ", ".join(parts), ", ".join(new_parts), ", ".join(negative_parts)


def sin_nitidez(graph):
    """El grafo sin la segunda pasada (para img2img sobre recortes, que no la necesitan)."""
    graph = {k: n for k, n in graph.items() if not es_nitidez(n)}
    for n in graph.values():
        if n.get("class_type") in ("SaveImage", "PreviewImage"):
            imagen = n.get("inputs", {}).get("images")
            if isinstance(imagen, list) and imagen and imagen[0] not in graph:
                n["inputs"]["images"] = [next(k for k, m in graph.items() if m.get("class_type") == "VAEDecode"), 0]
    return graph


def es_nitidez(n):
    return isinstance(n, dict) and (n.get("_meta") or {}).get("title") == NITIDEZ
