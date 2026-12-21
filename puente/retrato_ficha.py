"""Creador de retratos: pinta el retrato de una ficha con su prompt y sus LoRA, con el diseño de los retratos que
pinta el entrenador (cara y torso de cerca, en cuadrado, fondo del mundo del personaje y marco de neón).

No pasa por el lote de Crear: cada retrato es un prompt propio en ComfyUI que se guarda como vista previa (carpeta
temp de ComfyUI), así los borradores no llenan la galería. El retrato queda en la ficha solo si se elige."""
import io
import json
import shutil
import threading
import random
import time
from urllib.parse import urlencode

from puente.comfy import EngineError, sampling, with_quality, workflow
from puente.etiquetas import for_model, split
from puente.loras import compatible, family_of
from puente.marco_retrato import color_de, enmarcar
from puente.perfiles import PROFILES
from puente.personalidad import EXPRESSIONS, norm, profile
from puente.procesos import entrenamiento_activo
from puente.refinador import character_prompt

LADO = 1024
SUJETOS = ("1girl", "1boy", "1other", "solo")
# Los mismos que el entrenador (entrenador/entrenar_lora.py): un retrato del creador y uno del entrenador combinan.
FONDOS = (
    (("armor", "pauldron", "gauntlet", "breastplate", "cape", "cloak"),
     "fantasy, medieval town, castle, banner, blue_sky, clouds"),
    (("school_uniform", "serafuku", "sailor_collar", "blazer", "gakuran"),
     "school, building, window, trees, blue_sky, day"),
    (("maid", "apron"), "mansion, indoors, window, sunlight"),
    (("kimono", "miko", "hakama", "yukata", "japanese_clothes"), "shrine, torii, cherry_blossoms, petals"),
    (("gothic", "lolita", "lace", "idol", "frills", "choker", "corset"),
     "stage, stage_lights, drum_set, concert, bokeh"),
)
FONDO = "cherry_blossoms, petals, falling_petals, building, outdoors, blue_sky"
POSES = (
    "smile, blush, closed_mouth, head_tilt, looking_at_viewer",
    "one_eye_closed, open_mouth, :d, blush, double_v, looking_at_viewer",
    "smile, open_mouth, blush, v, leaning_forward, looking_at_viewer",
    "one_eye_closed, smile, open_mouth, hand_on_own_cheek, blush, looking_at_viewer",
)
ESTILO = ("close-up, portrait, upper_body, face_focus, detailed_background, blurry_background, "
          "depth_of_field, vibrant_colors, shiny_hair, sparkling_eyes, detailed_eyes, anime_coloring")
NEGATIVO = ("border, frame, multiple_views, from_behind, full_body, lowres, blurry_face, bad_eyes, "
            "extra_fingers, simple_background, nsfw, explicit")
# Anima: las LoRA de esta PC se entrenan sobre Turbo 1.1 y con él salen más fieles.
ANIMA_PREFERIDO = "anima-turbo-v1.1.safetensors"


def fondo(entry):
    texto = f"{entry.get('ropa') or ''} {entry.get('positivo') or ''}".lower()
    return next((lugar for palabras, lugar in FONDOS if any(p in texto for p in palabras)), FONDO)


def pose(entry, variante):
    """Con personalidad en la ficha, una expresión y un gesto de su carácter (cada variante sortea otros); sin ella,
    las poses del entrenador: la misma base para la misma ficha y cada variante pasa a la siguiente."""
    clave = str(entry.get("id") or entry.get("nombre") or "")
    _, caras_propias, gestos_propios, caras, gestos = profile(entry)
    caras, gestos = caras_propias or caras, gestos_propios or gestos
    if caras:
        azar = random.Random(f"{clave}-{variante}")
        partes = [azar.choice(caras), azar.choice(gestos) if gestos else "", "blush", "looking_at_viewer"]
        return ", ".join(p for p in partes if p)
    return POSES[(sum(map(ord, clave)) + variante) % len(POSES)]


def cadena(entry, folder, disponibles):
    """Las LoRA de la ficha que están instaladas, con su fuerza y su familia."""
    salida = []
    for item in entry.get("loras") or []:
        nombre = str(item.get("nombre") or "") if isinstance(item, dict) else ""
        if nombre and nombre in disponibles and len(salida) < 6:
            salida.append((nombre, float(item.get("fuerza", 1.0)), family_of(folder, nombre)))
    return salida


def elegir_modelo(modelos, familias, preferido=""):
    """El modelo de la familia de las LoRA de la ficha; sin LoRA, el elegido en Crear."""
    if not modelos:
        raise EngineError("ComfyUI no tiene modelos instalados.")
    elegido = next((m for m in modelos if m["nombre"] == preferido), None)
    conocidas = [f for f in familias if f in ("anima", "checkpoint")]
    if not conocidas:
        return elegido or modelos[0]
    # LoRA de las dos familias: la del modelo de Crear si coincide; si no, la que más LoRA tiene
    familia = (elegido["familia"] if elegido and elegido["familia"] in conocidas
               else max(conocidas, key=conocidas.count))
    del_tipo = [m for m in modelos if m["familia"] == familia]
    if not del_tipo:
        nombres = {"anima": "Anima", "checkpoint": "WAI / Illustrious"}
        raise EngineError(f"La LoRA de la ficha es de {nombres[familia]} y no hay un modelo de ese tipo instalado.")
    if familia == "anima":
        return next((m for m in del_tipo if m["nombre"].lower().endswith(ANIMA_PREFERIDO)), del_tipo[0])
    return next((m for m in del_tipo if m["nombre"] == preferido), del_tipo[0])


def prompts(entry, modelo, variante):
    """(positivo, negativo) listos para ComfyUI."""
    familia = modelo["familia"]
    perfil = PROFILES[modelo["perfil"]]
    # sin la expresión fija de la ficha («light_smile, closed_mouth» de la LoRA): la pone la pose del retrato
    personaje = ", ".join(t for t in split(character_prompt(entry, familia)) if norm(t) not in EXPRESSIONS)
    propios = [t for t in split(entry.get("positivo") or "") if t.strip().lower() in SUJETOS]
    sujeto = [t for t in propios if t.lower() != "solo"] or ["1girl"]
    partes = [*sujeto, "solo", "adult", personaje, pose(entry, variante), ESTILO, fondo(entry)]
    positivo = ", ".join(dict.fromkeys(t.strip() for p in partes for t in split(p) if t.strip()))
    positivo = with_quality(positivo, perfil)
    negativo = ", ".join(dict.fromkeys(t for p in (perfil.get("negativo") or "", NEGATIVO, entry.get("negativo") or "")
                                       for t in split(p) if t.strip()))
    return for_model(positivo, familia, rating=True), for_model(negativo, familia, order=False)


class Pintor:
    """Pinta retratos de fichas en el ComfyUI del motor. Se usa desde un hilo: pintar() bloquea hasta terminar."""

    def __init__(self, comfy, loras_folder=None, preferido=""):
        self.comfy = comfy
        self.loras_folder = loras_folder
        self.preferido = preferido
        self.actual = None
        self.cancelado = False
        self._modelos = None
        self._disponibles = None

    def preparar(self):
        activo = entrenamiento_activo()
        if activo:
            raise EngineError(f"La PC está entrenando la LoRA «{activo.get('nombre', '')}». "
                              "Esperá a que termine: la placa de video no alcanza para las dos cosas.", 409)
        self.comfy.request("/system_stats")
        self._modelos = self.comfy.models()
        self._disponibles = set(self.comfy.request("/models/loras"))

    def pintar(self, entry, variante=0, semilla=None):
        """PNG (bytes) del retrato enmarcado. EngineError si el motor falla o se cancela."""
        if self._modelos is None:
            self.preparar()
        folder = self.loras_folder() if callable(self.loras_folder) else self.loras_folder
        loras = cadena(entry, folder, self._disponibles)
        modelo = elegir_modelo(self._modelos, [f for _, _, f in loras], self.preferido)
        loras = [(n, s) for n, s, f in loras if compatible(f, modelo["familia"])]
        positivo, negativo = prompts(entry, modelo, variante)
        semilla = random.randrange(2**31) if semilla is None else semilla
        opciones = sampling({"semilla": semilla}, PROFILES[modelo["perfil"]])
        grafo = workflow(modelo, positivo, negativo, LADO, LADO, loras, opciones)
        grafo["7"] = {"class_type": "PreviewImage", "inputs": {"images": ["6", 0]}}
        self.actual = self.comfy.request("/prompt", {"prompt": grafo}, timeout=20)["prompt_id"]
        try:
            imagen = self.esperar(self.actual)
        finally:
            self.actual = None
        datos = self.comfy.request("/view?" + urlencode(imagen), image=True)
        from PIL import Image
        with Image.open(io.BytesIO(datos)) as original:
            marco = enmarcar(original, color_de(entry), LADO)
        salida = io.BytesIO()
        marco.save(salida, "PNG", optimize=True)
        return salida.getvalue()

    def esperar(self, identificador, limite=600):
        inicio = time.time()
        while time.time() - inicio < limite:
            if self.cancelado:
                raise EngineError("Cancelado.", 499)
            registro = self.comfy.request("/history/" + identificador).get(identificador)
            if registro:
                imagenes = [i for o in registro.get("outputs", {}).values() for i in o.get("images", [])]
                if imagenes:
                    return imagenes[0]
                estado = registro.get("status", {})
                if estado.get("completed") or estado.get("status_str") == "error":
                    mensajes = [m for m in estado.get("messages", []) if m[0] == "execution_error"]
                    detalle = mensajes[0][1].get("exception_message", "").strip() if mensajes else ""
                    raise EngineError("ComfyUI no pudo pintar el retrato" + (f": {detalle}" if detalle else "."))
            time.sleep(1)
        raise EngineError("El retrato tardó demasiado.")

    def cancelar(self):
        self.cancelado = True
        identificador = self.actual
        if identificador:
            try:
                cola = self.comfy.request("/queue")
                if any(item[1] == identificador for item in cola.get("queue_running", [])):
                    self.comfy.request("/interrupt", {})
                else:
                    self.comfy.request("/queue", {"delete": [identificador]})
            except EngineError:
                pass


def guardar(library, entry, datos):
    """Cambia el retrato de la ficha; el anterior queda en retratos/anteriores con fecha."""
    actual = library.portrait_path(entry)
    if actual:
        anteriores = actual.parent / "anteriores"
        anteriores.mkdir(parents=True, exist_ok=True)
        shutil.copy2(actual, anteriores / f"{actual.stem}-{time.strftime('%Y%m%d-%H%M%S')}{actual.suffix}")
    return library.save_portrait(entry["id"], datos)


class TrabajoRetratos:
    """Creador de retratos para el celular: pinta en segundo plano y guarda las opciones hasta que se elija una.
    Un solo trabajo a la vez; uno nuevo reemplaza las opciones del anterior."""

    def __init__(self, library, comfy_factory, loras_folder=lambda: None):
        self.library = library
        self.comfy_factory = comfy_factory
        self.loras_folder = loras_folder
        self.lock = threading.Lock()
        self.pintor = None
        self.hilo = None
        self.numero = 0
        self.estado_ = {"activo": False, "trabajo": 0, "texto": "", "total": 0, "hechas": 0, "fichas": [],
                        "errores": []}
        self.opciones = {}   # id de ficha → [PNG]

    def estado(self):
        with self.lock:
            return json_copia(self.estado_)

    def empezar(self, ids, cantidad=2, preferido=""):
        if self.hilo and self.hilo.is_alive():
            raise EngineError("Ya se están pintando retratos: esperá a que terminen o cancelalos.", 409)
        fichas = [self.library.character(str(i)) for i in ids][:12]
        fichas = [f for f in fichas if f]
        if not fichas:
            raise EngineError("Elegí al menos una ficha.", 400)
        cantidad = max(1, min(4, int(cantidad)))
        self.numero += 1
        self.opciones = {}
        self.pintor = Pintor(self.comfy_factory(), self.loras_folder(), preferido or "")
        with self.lock:
            self.estado_ = {"activo": True, "trabajo": self.numero, "texto": "Preparando el motor…",
                            "total": len(fichas) * cantidad, "hechas": 0, "errores": [],
                            "fichas": [{"id": f["id"], "nombre": f.get("nombre", ""), "opciones": 0} for f in fichas]}
        self.hilo = threading.Thread(target=self._trabajo, args=(fichas, cantidad, self.pintor), daemon=True)
        self.hilo.start()
        return self.estado()

    def _poner(self, **cambios):
        with self.lock:
            self.estado_.update(cambios)

    def _trabajo(self, fichas, cantidad, pintor):
        try:
            pintor.preparar()
        except EngineError as error:
            texto = str(error)
            self._poner(activo=False, texto=("El motor está apagado: encendelo y volvé a intentar."
                                             if "ComfyUI no responde" in texto else texto))
            return
        for indice, entry in enumerate(fichas):
            for opcion in range(cantidad):
                if pintor.cancelado:
                    self._poner(activo=False, texto="Cancelado.")
                    return
                self._poner(texto=f"Pintando a {entry.get('nombre', '')} ({opcion + 1} de {cantidad})…")
                try:
                    datos = pintor.pintar(entry, opcion)
                except Exception as error:  # noqa: BLE001 — una ficha rara no corta a las demás
                    if pintor.cancelado:
                        self._poner(activo=False, texto="Cancelado.")
                        return
                    with self.lock:
                        self.estado_["errores"].append(f"{entry.get('nombre', '')}: {error}")
                        self.estado_["hechas"] += cantidad - opcion
                    break
                self.opciones.setdefault(entry["id"], []).append(datos)
                with self.lock:
                    self.estado_["hechas"] += 1
                    self.estado_["fichas"][indice]["opciones"] = len(self.opciones[entry["id"]])
        self._poner(activo=False, texto="Listo.")

    def cancelar(self):
        if self.pintor and self.hilo and self.hilo.is_alive():
            self.pintor.cancelar()
        return self.estado()

    def imagen(self, ficha, numero):
        try:
            return self.opciones[ficha][int(numero)]
        except (KeyError, IndexError, ValueError):
            raise EngineError("Esa opción de retrato ya no está.", 404)

    def guardar(self, ficha, numero):
        entry = self.library.character(str(ficha))
        if not entry:
            raise EngineError("La ficha ya no existe.", 404)
        return guardar(self.library, entry, self.imagen(ficha, numero))


def json_copia(valor):
    return json.loads(json.dumps(valor))
