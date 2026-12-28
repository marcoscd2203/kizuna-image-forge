import json
import random
import re
import threading
import unicodedata
from pathlib import Path
from tempfile import NamedTemporaryFile

from puente.danbooru import AGE_ANCHORS, name_guesses, to_tag
from puente.escena_catalogo import CATALOG, MOVED_CAMERA, OPTION_NEGATIVE, VERBATIM, VERBATIM_ROLES
from puente.escena_danbooru import TAGS as DANBOORU
from puente.fondos import DETALLES as DETALLES_FONDO
from puente.frases import to_tags as to_phrase_tags
from puente.a_mano import lugar
from puente.anima_orden import cabe
from puente.etiquetas import EXPLICIT, split


LEGACY_OPTIONS = {
    "ropa": ("Vestimenta", {
        "Casual": "casual clothes", "Formal": "formal clothes", "Deportiva": "sportswear",
        "Uniforme escolar": "school uniform", "Kimono": "kimono", "Vestido": "dress",
        "Traje de baño": "swimsuit", "Idol": "idol clothes", "Maid": "maid",
        "Armadura": "armor", "Pijama": "pajamas", "Abrigo de invierno": "winter coat",
    }),
    "pose": ("Pose", {
        "De pie": "standing", "Sentada": "sitting", "Caminando": "walking",
        "Corriendo": "running", "Saltando": "jumping", "Acostada": "lying",
        "Brazos arriba": "arms up", "Signo de paz": "peace sign", "Mirando atrás": "looking back",
        "Manos en la cadera": "hands on hips",
    }),
    "expresion": ("Expresión", {
        "Sonrisa": "smile", "Riendo": "laughing, open mouth", "Guiño": "one eye closed, wink",
        "Seria": "serious", "Sonrojada": "blush", "Sorprendida": "surprised",
        "Triste": "sad", "Enojada": "angry", "Tímida": "shy, embarrassed",
    }),
    "camara": ("Cámara", {
        "Primer plano": "close-up", "Retrato": "portrait", "Plano medio": "upper body",
        "Vaquero": "cowboy shot", "Cuerpo entero": "full body", "Desde arriba": "from above",
        "Desde abajo": "from below", "De costado": "from side", "Plano dinámico": "dutch angle",
    }),
    "fondo": ("Fondo", {
        "Estudio": "studio background", "Fondo simple": "simple background, white background",
        "Ciudad": "cityscape", "Calle de noche": "street, night, city lights",
        "Bosque": "forest", "Playa": "beach, ocean", "Aula": "classroom",
        "Habitación": "bedroom, indoors", "Cafetería": "cafe, indoors",
        "Escenario": "stage, concert", "Cielo": "sky, clouds", "Sakura": "cherry blossoms",
    }),
    "luz": ("Iluminación", {
        "Suave": "soft lighting", "Contraluz": "backlighting", "Atardecer": "golden hour",
        "Noche": "night, moonlight", "Neón": "neon lights", "Cinemática": "cinematic lighting",
        "Luz de ventana": "window light, sunlight", "Dramática": "dramatic lighting",
    }),
}

REAR_BED_POSE = "En 4 sobre la cama"
BED_RANDOM = REAR_BED_POSE + " (ángulo aleatorio)"
BED_ANGLES = {
    "Tres cuartos desde la izquierda": ("rear three-quarter view from the left foot of the bed", "three-quarter view, from left"),
    "Tres cuartos desde la derecha": ("rear three-quarter view from the right foot of the bed", "three-quarter view, from right"),
    "Picado suave": ("slightly elevated rear view from the foot of the bed", "from above"),
    "Desde arriba": ("high overhead rear view along the bed", "from above, high angle"),
    "A nivel del colchón": ("low rear view level with the mattress", "from below, low angle"),
    "Plano general desde los pies": ("distant centered rear view showing the entire bed", "wide shot, full body"),
}
BED_VIEWS = {f"{REAR_BED_POSE} · {label}": view for label, view in BED_ANGLES.items()}
BED_OPTIONS = {REAR_BED_POSE, BED_RANDOM, *BED_VIEWS}
for _name, (_view, _tags) in BED_VIEWS.items():
    CATALOG["pose"][1][_name] = f"{CATALOG['pose'][1][REAR_BED_POSE]}, {_view}"
CATALOG["pose"][1][BED_RANDOM] = CATALOG["pose"][1][REAR_BED_POSE]

SCENE_OPTIONS = {
    key: (title, {**options, **{name: value for name, value in LEGACY_OPTIONS.get(key, ("", {}))[1].items()
                              if name not in options}})
    for key, (title, options) in CATALOG.items()
}

# Mantener el nombre y el texto original para los presets guardados y la traducción Danbooru.
for _nombre, _detalle in DETALLES_FONDO.items():
    SCENE_OPTIONS["fondo"][1][_nombre] += ", " + _detalle

FONDOS_CON_ENTORNO = frozenset(DETALLES_FONDO) | {"Cafetería"}

FORMATS = {
    "cuadrado": "Cuadrado",
    "vertical": "Vertical",
    "horizontal": "Horizontal",
}

CUSTOM_OUTFIT = "Vestimenta personalizada"
CUSTOM_KEY = "ropa_personalizada"
# Frases de un escenario que son pose, cámara o expresión (variantes de «Bañándose»): si eliges o escribes
# esa categoría en Escena, la frase entera sale y queda la tuya; el lugar, el desnudo y el agua siguen.
SCENE_PART_ROLES = {
    "eye-level upper body shot": "camara",
    "eye-level three-quarter view in a cowboy shot": "camara",
    "sitting upright against the back of the bathtub with one forearm on the rim": "pose",
    "sitting sideways in the bathtub with both forearms resting side by side on the rim": "pose",
    "reclining lengthwise in the bathtub with her head resting against the rolled rim": "pose",
    "sitting near the middle of the bathtub and trailing her fingertips across the water": "pose",
    "sitting sideways in the bathtub with one elbow propped on the rim and her temple resting lightly on her knuckles": "pose",
    "sitting upright in the bathtub with her knees together and one palm resting on each side of the rim": "pose",
    "sitting in the bathtub and sweeping wet hair off her cheek with one hand": "pose",
    "leaning one shoulder against the end of the bathtub and looking down at the ripples": "pose",
    "eye-level full body shot": "camara",
    "slightly low three-quarter view in a cowboy shot": "camara",
    "sitting on the shower floor hugging her knees": "pose",
    "seen from above in full body": "camara",
    "looking up at the viewer with parted lips": "expresion",
    "washing her hair with both arms up and her back to the viewer": "pose",
    "seen from behind in a cowboy shot": "camara",
    "looking back over her shoulder": "expresion",
    "standing with one leg up on the ledge while leaning against the wall": "pose",
    "seen from the side in full body": "camara",
    "blushing with a seductive smile at the viewer": "expresion",
    "close-up of her face and bare shoulders": "camara",
    "looking at the viewer with parted lips and a blush": "expresion",
    "squatting with her hands on the wet floor": "pose",
    "seen from below in full body": "camara",
    "looking up at the viewer with a seductive smile": "expresion",
    "lathering shampoo with one hand in her hair": "pose",
    "seen from the side in a cowboy shot": "camara",
    "relaxed with half-closed eyes and a soft smile": "expresion",
    "leaning back against the tiles with her head tilted back under the stream": "pose",
    "seen from below in a cowboy shot": "camara",
    "eyes closed with flushed cheeks": "expresion",
    "standing with her back turned and her hair over one shoulder": "pose",
    "one leg raised on the ledge while reaching for the soap": "pose",
    "looking at the viewer with flushed cheeks and a soft smile": "expresion",
    "running both hands through her wet hair as the water streams down": "pose",
    "seen from above in an upper body shot": "camara",
    "one hand on the wall with her hip cocked under the cascading water": "pose",
    "tilted dutch angle in full body": "camara",
    "leaning forward and wringing the water out of her hair": "pose",
    "standing sideways with a hand on her hip and one knee bent": "pose",
    "standing at a three-quarter angle with both palms resting against the shower screen at different heights": "pose",
    "standing with her ankles crossed and one shoulder resting against the tiles": "pose",
    "tilting her head and brushing a wet strand off her cheek with one hand while her other arm stays lowered": "pose",
    "standing upright facing the shower wall with her shoulders and hips aligned and one palm resting against the tiles": "pose",
    "standing sideways with one hand on the back of her neck and her other arm relaxed": "pose",
    "cupping her hands beneath the falling water with her elbows close to her sides": "pose",
    "standing on tiptoe with both palms pressed against the glass": "pose",
    "sweeping her wet hair back with one arm raised and her other hand on her waist": "pose",
    "leaning one forearm against the tiles with her head resting on it": "pose",
    "holding a lock of wet hair beside her cheek with her chin lowered": "pose",
    "standing with both hands behind her head and her elbows spread": "pose",
    "standing at a diagonal with one arm overhead and her palm flat against the tiles": "pose",
    "standing with one foot crossed in front of the other and both hands clasped behind her back": "pose",
    "standing upright with her shoulders over her hips and both open palms under the falling water": "pose",
    "standing with her feet apart and both hands resting on her hips": "pose",
    "standing with her back toward the viewer and one hand resting at the small of her back": "pose",
    "looking down as she rinses the soap from one forearm with her other hand": "pose",
    "rubbing water off the side of her neck with one hand and letting her other arm hang": "pose",
    "tucking wet hair behind one ear with her little finger": "pose",
    "shaking water from her hair with her head turned sharply to one side": "pose",
    "gathering her wet hair at the nape with both hands and her elbows drawn inward": "pose",
    "lifting her wet hair away from her neck with both hands and tipping her chin upward": "pose",
    "standing with her chin resting on her knuckles and her other arm supporting the elbow": "pose",
    "standing with her fingertips touching her temple and one elbow pointed sideways": "pose",
    "drawing one shoulder up toward her cheek with both arms at her sides": "pose",
    "turning her face into the water while keeping one hand flat against the tiles at shoulder height": "pose",
    "standing upright with both elbows out and one hand holding her other wrist behind her head": "pose",
    "standing with one foot forward and both wrists relaxed against the tiles behind her": "pose",
    "standing sideways with her front knee softly bent and her weight on the back foot": "pose",
    "standing upright with her feet flat and her fingers loosely interlaced above her head": "pose",
    "balancing on one leg with the other heel drawn back and one hand braced on the wall": "pose",
    "taking a long step across the shower with her arms softly extended for balance": "pose",
    "holding a bar of soap in one palm and tracing its edge with her other hand": "pose",
    "standing with her head turned toward her reflection and both hands on the edge of the shower glass": "pose",
    "resting the side of her head against her raised forearm with her other hand on her hip": "pose",
    "reaching sideways into the stream with one open hand while keeping her other elbow bent": "pose",
    "wiping a drop of water from her cheek with the back of her hand": "pose",
    "standing in profile and gathering her wet hair against the nearer shoulder": "pose",
    "resting her knuckles against the glass above shoulder height and bending her front knee": "pose",
    "standing on tiptoe with one arm stretched overhead and her head tilted to the side": "pose",
    "calm face looking away": "expresion",
    "looking down at her hands": "expresion",
    "in profile in full body": "camara",
    "warm bathroom light glowing through the steam": "luz",
    "lathering shampoo with one hand in her hair and the other hand on the wall": "pose",
    "worm's eye view from below in full body": "camara",
    "standing with her back turned as the water runs down her spine": "pose",
    "seen from behind in full body": "camara",
    "tilting her head back under the stream with water on her lips": "pose",
    "extreme close-up of her face": "camara",
    "waist-up portrait framed around her face and raised hand": "camara",
    "leaning forward into the stream squeezing the water out of her hair with droplets flying": "pose",
    "backlit volumetric steam with soft bokeh": "luz",
    "standing under the running water": "pose",
    "soft cinematic warm bathroom light with a rim light on her wet skin": "luz",
    "dynamic low angle from below with foreshortening in a cowboy shot": "camara",
    "relaxed with half-closed eyes and parted lips in a soft smile": "expresion",
    "leaning back against the tiles arching her back": "pose",
    "over-the-shoulder view from behind in a cowboy shot": "camara",
    "tilting her head back under the stream": "pose",
    "warm afternoon sunbeams through the venetian blinds": "luz",
    "sitting in the tub with her knees up and her arms resting on the bathtub edge": "pose",
    "serene expression looking at the viewer": "expresion",
    "lying back in the tub under the clear water": "pose",
    "sitting sideways with one knee raised out of the water": "pose",
    "in profile in a cowboy shot": "camara",
    "pouring water over her shoulders with her head tilted back": "pose",
    "leaning back with her arms spread on the bathtub edge": "pose",
    "tilted dutch angle in a cowboy shot": "camara",
    "smirking at the viewer": "expresion",
    "hugging her knees in the tub with her chin on them": "pose",
    "washing her hair with both hands in the tub": "pose",
    "one leg raised out of the water onto the bathtub edge": "pose",
    "kneeling in the tub with her back to the viewer": "pose",
    "resting her cheek on her folded arms over the bathtub edge": "pose",
}
# «Bañándose» (ducha) y «Bañándose en bañera» sortean por imagen UNA toma coherente (pose + ángulo + mirada): todas juntas se contradicen
# (from above + from below + back view + close-up). La Pose / Cámara / Expresión elegida reemplaza su parte.
SCENE_SHOTS = {"Bañándose": (
    "lathering shampoo with one hand in her hair and the other hand on the wall, eye-level full body shot, relaxed with half-closed eyes and parted lips in a soft smile",
    "lathering shampoo with one hand in her hair, slightly low three-quarter view in a cowboy shot, relaxed with half-closed eyes and parted lips in a soft smile",
    "leaning back against the tiles with her head tilted back under the stream, seen from below in a cowboy shot, eyes closed with flushed cheeks",
    "leaning back against the tiles arching her back, seen from below in full body, relaxed with half-closed eyes and a soft smile",
    "standing with her back turned and her hair over one shoulder, over-the-shoulder view from behind in a cowboy shot, looking back over her shoulder",
    "standing with her back turned as the water runs down her spine, seen from behind in full body, looking back over her shoulder",
    "one leg raised on the ledge while reaching for the soap, tilted dutch angle in full body, looking at the viewer with flushed cheeks and a soft smile",
    "tilting her head back under the stream with water on her lips, extreme close-up of her face, eyes closed with flushed cheeks",
    "running both hands through her wet hair as the water streams down, seen from above in an upper body shot, looking up at the viewer with parted lips",
    "one hand on the wall with her hip cocked under the cascading water, tilted dutch angle in full body, looking at the viewer with flushed cheeks and a soft smile",
    "leaning forward into the stream squeezing the water out of her hair with droplets flying, seen from the side in a cowboy shot, eyes closed with flushed cheeks",
    "leaning forward and wringing the water out of her hair, close-up of her face and bare shoulders, relaxed with half-closed eyes and parted lips in a soft smile",
    "standing sideways with a hand on her hip and one knee bent, in profile in full body, relaxed with half-closed eyes and a soft smile",
    "standing at a three-quarter angle with both palms resting against the shower screen at different heights, seen from the side in a cowboy shot, relaxed with half-closed eyes and a soft smile",
    "standing with her ankles crossed and one shoulder resting against the tiles, seen from the side in full body, calm face looking away",
    "tilting her head and brushing a wet strand off her cheek with one hand while her other arm stays lowered, waist-up portrait framed around her face and raised hand, serene expression looking at the viewer",
    "standing upright facing the shower wall with her shoulders and hips aligned and one palm resting against the tiles, seen from behind in full body, calm face looking away",
    "standing sideways with one hand on the back of her neck and her other arm relaxed, in profile in full body, calm face looking away",
    "cupping her hands beneath the falling water with her elbows close to her sides, seen from above in an upper body shot, looking down at her hands",
    "standing on tiptoe with both palms pressed against the glass, seen from behind in full body, looking back over her shoulder",
    "sweeping her wet hair back with one arm raised and her other hand on her waist, eye-level three-quarter view in a cowboy shot, serene expression looking at the viewer",
    "leaning one forearm against the tiles with her head resting on it, seen from the side in a cowboy shot, calm face looking away",
    "holding a lock of wet hair beside her cheek with her chin lowered, extreme close-up of her face, serene expression looking at the viewer",
    "standing with both hands behind her head and her elbows spread, eye-level three-quarter view in a cowboy shot, serene expression looking at the viewer",
    "standing at a diagonal with one arm overhead and her palm flat against the tiles, seen from the side in full body, calm face looking away",
    "standing with one foot crossed in front of the other and both hands clasped behind her back, seen from the side in full body, serene expression looking at the viewer",
    "standing upright with her shoulders over her hips and both open palms under the falling water, eye-level full body shot, relaxed with half-closed eyes and a soft smile",
    "standing with her feet apart and both hands resting on her hips, eye-level full body shot, serene expression looking at the viewer",
    "standing with her back toward the viewer and one hand resting at the small of her back, seen from behind in a cowboy shot, calm face looking away",
    "looking down as she rinses the soap from one forearm with her other hand, seen from above in an upper body shot, looking down at her hands",
    "rubbing water off the side of her neck with one hand and letting her other arm hang, close-up of her face and bare shoulders, calm face looking away",
    "tucking wet hair behind one ear with her little finger, close-up of her face and bare shoulders, serene expression looking at the viewer",
    "shaking water from her hair with her head turned sharply to one side, close-up of her face and bare shoulders, eyes closed with flushed cheeks",
    "gathering her wet hair at the nape with both hands and her elbows drawn inward, seen from behind in a cowboy shot, calm face looking away",
    "lifting her wet hair away from her neck with both hands and tipping her chin upward, seen from the side in a cowboy shot, eyes closed with flushed cheeks",
    "standing with her chin resting on her knuckles and her other arm supporting the elbow, seen from the side in a cowboy shot, calm face looking away",
    "standing with her fingertips touching her temple and one elbow pointed sideways, close-up of her face and bare shoulders, serene expression looking at the viewer",
    "drawing one shoulder up toward her cheek with both arms at her sides, eye-level upper body shot, relaxed with half-closed eyes and a soft smile",
    "turning her face into the water while keeping one hand flat against the tiles at shoulder height, seen from the side in a cowboy shot, eyes closed with flushed cheeks",
    "standing upright with both elbows out and one hand holding her other wrist behind her head, seen from the side in a cowboy shot, serene expression looking at the viewer",
    "standing with one foot forward and both wrists relaxed against the tiles behind her, seen from the side in full body, calm face looking away",
    "standing sideways with her front knee softly bent and her weight on the back foot, in profile in full body, serene expression looking at the viewer",
    "standing upright with her feet flat and her fingers loosely interlaced above her head, in profile in full body, eyes closed with flushed cheeks",
    "balancing on one leg with the other heel drawn back and one hand braced on the wall, seen from the side in full body, calm face looking away",
    "taking a long step across the shower with her arms softly extended for balance, seen from the side in full body, calm face looking away",
    "holding a bar of soap in one palm and tracing its edge with her other hand, seen from above in an upper body shot, looking down at her hands",
    "standing with her head turned toward her reflection and both hands on the edge of the shower glass, seen from behind in full body, calm face looking away",
    "resting the side of her head against her raised forearm with her other hand on her hip, seen from the side in a cowboy shot, eyes closed with flushed cheeks",
    "reaching sideways into the stream with one open hand while keeping her other elbow bent, seen from above in an upper body shot, looking down at her hands",
    "wiping a drop of water from her cheek with the back of her hand, extreme close-up of her face, serene expression looking at the viewer",
    "standing in profile and gathering her wet hair against the nearer shoulder, seen from the side in a cowboy shot, calm face looking away",
    "resting her knuckles against the glass above shoulder height and bending her front knee, seen from the side in full body, calm face looking away",
    "standing on tiptoe with one arm stretched overhead and her head tilted to the side, eye-level full body shot, serene expression looking at the viewer",
), "Bañándose en bañera": (
    "sitting in the tub with her knees up and her arms resting on the bathtub edge, slightly low three-quarter view in a cowboy shot, serene expression looking at the viewer",
    "lying back in the tub under the clear water, seen from above in full body, relaxed with half-closed eyes and parted lips in a soft smile",
    "sitting sideways with one knee raised out of the water, in profile in a cowboy shot, eyes closed with flushed cheeks",
    "pouring water over her shoulders with her head tilted back, close-up of her face and bare shoulders, eyes closed with flushed cheeks",
    "leaning back with her arms spread on the bathtub edge, tilted dutch angle in a cowboy shot, smirking at the viewer",
    "hugging her knees in the tub with her chin on them, seen from the side in full body, looking at the viewer with flushed cheeks and a soft smile",
    "washing her hair with both hands in the tub, seen from above in an upper body shot, looking up at the viewer with parted lips",
    "one leg raised out of the water onto the bathtub edge, seen from below in a cowboy shot, relaxed with half-closed eyes and parted lips in a soft smile",
    "kneeling in the tub with her back to the viewer, over-the-shoulder view from behind in a cowboy shot, looking back over her shoulder",
    "resting her cheek on her folded arms over the bathtub edge, close-up of her face and bare shoulders, relaxed with half-closed eyes and a soft smile",
    "leaning back with her arms spread on the bathtub edge, seen from above in full body, serene expression looking at the viewer",
    "sitting upright against the back of the bathtub with one forearm on the rim, seen from the side in a cowboy shot, calm face looking away",
    "sitting sideways in the bathtub with both forearms resting side by side on the rim, in profile in a cowboy shot, serene expression looking at the viewer",
    "reclining lengthwise in the bathtub with her head resting against the rolled rim, seen from the side in full body, eyes closed with flushed cheeks",
    "sitting near the middle of the bathtub and trailing her fingertips across the water, seen from above in an upper body shot, looking down at her hands",
    "sitting sideways in the bathtub with one elbow propped on the rim and her temple resting lightly on her knuckles, in profile in a cowboy shot, calm face looking away",
    "sitting upright in the bathtub with her knees together and one palm resting on each side of the rim, eye-level full body shot, serene expression looking at the viewer",
    "sitting in the bathtub and sweeping wet hair off her cheek with one hand, waist-up portrait framed around her face and raised hand, relaxed with half-closed eyes and a soft smile",
    "leaning one shoulder against the end of the bathtub and looking down at the ripples, seen from the side in a cowboy shot, looking down at her hands",
)}
# Con una Vestimenta en «Bañándose» o «Bañándose en bañera»: desnuda con esa prenda a medio sacar, una de estas por imagen.
HALF_OFF = ("clothes pull", "off shoulder", "clothes around waist")
ORIGINAL_OUTFITS = {"Diseño oficial", "Uniforme original"}
FULLY_NUDE = {"completely_nude", "no_towel", "no_covering", "nipples", "areolae", "pussy", "navel"}
# Desnudo completo en la ducha: la censura y la toalla van al negativo (el modelo las ponía solo).
# Ángulos de cámara que no pueden convivir con otro (from above + from below): si la Pose o la Vestimenta ya
# traen uno, el ángulo de la toma sorteada de «Bañándose» sale.
ANGLES = {"from_above", "from_below", "from_side", "from_behind", "dutch_angle", "pov", "profile",
          "worm's_eye_view", "high_angle", "low_angle", "close-up", "straight-on"}
# La altura de la toma elegida en Cámara manda: el «from above» de una pose («Con espada en alto») o de la ropa
# no pelea con un contrapicado elegido, ni el «from below» con un picado.
VERTICAL_ANGLES = {"from_above", "from_below", "worm's_eye_view", "high_angle", "low_angle", "straight-on"}
# Contrapicado de 90° (cámara apuntando hacia arriba): detrás del personaje se ve el techo del lugar elegido si es
# un interior, o el cielo si es al aire libre.
UPWARD_BACKDROP = ("ceiling", "sky")
STRIDE = {"walking", "running", "walking_towards_viewer", "mid-stride"}
STRIDE_LEGS = ("(mid-stride:1.2)",)
STRIDE_NEGATIVE = ("(standing:1.3)", "(legs together:1.2)")
# Con la cámara en el piso y sin Expresión el personaje no mira a cámara: «looking ahead» activa GAZE_AWAY
# (saca el «looking at viewer» de la ficha y lo pone en el negativo).
NADIR_GAZE = "(looking ahead:1.3)"
# Con la cámara justo debajo, «looking ahead» seguía mirando al lente: cabeza atrás, mirada hacia arriba y a un
# costado (probado con Lucky Orb en Anima Turbo, 3 de 3 semillas sin mirar a cámara).
NADIR_AWAY = ("(head back:1.3)", "(looking up:1.4)", "(chin up:1.2)", "(looking away:1.3)", "(looking to the side:1.2)")
NADIR_AWAY_TAGS = {"head_back", "looking_up", "chin_up", "looking_away", "looking_to_the_side"}
# La palabra «camera» en una frase de Anima dibujaba una cámara de fotos en la imagen.
CAMERA_OBJECT = {"camera", "holding_camera", "photo_shoot", "taking_picture", "video_camera", "tripod", "photographer",
                 "phone", "cellphone", "smartphone", "holding_phone", "selfie", "recording", "hidden_camera"}
VIEWPOINT_WORDS = (
    (re.compile(r"\b(the|to) camera\b", re.I), lambda m: f"{m.group(1)} viewer"),
    (re.compile(r"\bcamera angle\b", re.I), "angle"),
    (re.compile(r"\bcamera\b", re.I), "view"),
)
# Con una opción de Cámara el punto de vista no es un objeto: «upskirt» / «crotch focus» traen en Danbooru
# cámaras y celulares escondidos, así que los dispositivos van al negativo con peso.
CAMERA_NEGATIVE = ("(camera:1.5)", "(holding camera:1.3)", "(hidden camera:1.3)", "(phone:1.3)", "(cellphone:1.2)",
                   "(recording:1.2)", "(viewfinder:1.2)")
# Acostada: una cámara desde abajo es imposible (está bajo el piso). Con «Nadir» o «Contrapicado extremo» el modelo
# levantaba la cadera y hundía la cara («top-down bottom-up») o doblaba el cuerpo: la toma pasa a ras del piso, de
# costado y de cuerpo entero, y el negativo rechaza las poses dobladas.
LYING = {"lying", "on_stomach", "on_back", "on_side"}
LYING_VIEW = "(from side:1.2), low angle, full body"
# En Anima «from side» con la cámara baja giraba el cuerpo: piernas cruzadas de costado, rodillas arriba o sentada en el
# borde de la cama. Sin él la toma queda a ras de la cama desde los pies y la pose se respeta.
LYING_VIEW_ANIMA = "low angle, full body"
# «90° · Contrapicado extremo» (centrada en la entrepierna) con la chica boca arriba: la cámara va sobre la cama entre
# sus piernas y bajo la falda, pegada a la entrepierna, mirando el cuerpo hacia la cara; los pies quedan fuera de cuadro.
# Sin «full body» ni «camera» (dibujaba una cámara de fotos sobre la cama) ni la frase «view up between her legs» (la
# ponía sentada al borde de la cama).
LYING_CROTCH_VIEW_ANIMA = ("(upskirt:1.3), (crotch focus:1.4), (between legs:1.2), from below, (foreshortening:1.2), "
                           "legs apart, close-up, feet out of frame")
# La misma toma boca abajo: desde atrás entre las piernas y bajo la falda, hacia la cola y la espalda.
LYING_STOMACH_CROTCH_VIEW_ANIMA = ("from behind, (upskirt:1.3), (between legs:1.2), (ass focus:1.3), from below, "
                                   "(foreshortening:1.2), legs apart, thighs, feet out of frame")
# Boca abajo con una cámara de piso: en Anima la toma baja desde los pies la ponía de costado o sentada en la cama.
# Desde arriba la espalda queda a la vista y la pose se respeta (la cámara «desde abajo» estaría bajo la cama).
LYING_STOMACH_VIEW_ANIMA = "from above, full body"
# En cuatro («En 4 sobre la cama») con «Nadir» o «Contrapicado extremo»: la cámara justo debajo quedaba bajo su
# vientre y el modelo la ponía de cabeza (pino, puente) con la cara entre las manos. La toma pasa desde atrás y
# abajo, hacia la cola, con la mirada sobre el hombro: la pose en cuatro de perfil trasero.
ALL_FOURS = {"all_fours", "on_hands_and_knees", "on_all_fours", "hands_and_knees"}
ALL_FOURS_VIEW = "(from behind:1.3), from below, low angle, (ass focus:1.2), (looking back:1.2), thighs"
ALL_FOURS_CROTCH_VIEW = ("(from behind:1.3), from below, low angle, (upskirt:1.2), (ass focus:1.3), "
                         "(looking back:1.2), thighs")
ALL_FOURS_TAGS = {"ass_focus", "looking_back"}
# Anima Turbo genera con cfg 1: el negativo no actúa y la pose acostada (boca abajo, de costado bajo la manta, la
# rodilla arriba) se perdía. Sus etiquetas van reforzadas en el positivo.
TURBO_POSE = {"lying", "on_back", "on_stomach", "on_side", "supine", "prone", "lying_on_back", "lying_on_stomach",
              "fetal_position", "under_covers", "blanket", "knee_up", "curled_up"}
TURBO_POSE_WEIGHT = 1.3
LYING_NEGATIVE = ("(top-down bottom-up:1.4)", "(bent over:1.3)", "(all fours:1.2)", "(ass up:1.2)", "standing",
                  "upside-down", "(face down:1.2)")
# «worm's eye view» (vista de gusano) Anima lo leía al pie de la letra y dibujaba un gusano con un ojo en el fondo:
# en Anima pasa a «extreme low angle», y con cualquier toma desde el piso las criaturas y ojos sueltos van al
# negativo (también en Illustrious, que conoce la etiqueta pero igual puede colar bichos).
# Boca arriba / boca abajo: un LoRA entrenado de pie (sprites) daba vuelta la pose pedida; la contraria va al negativo.
ON_BACK = {"on_back", "supine", "lying_on_back"}
ON_STOMACH = {"on_stomach", "prone", "lying_on_stomach"}
ON_BACK_NEGATIVE = ("(on stomach:1.3)", "(lying on stomach:1.3)", "(prone:1.2)", "(on side:1.1)")
ON_STOMACH_NEGATIVE = ("(on back:1.3)", "(lying on back:1.2)", "(supine:1.2)")
# Fondo o lugar de Escena con un LoRA de sprites: su fondo liso y su estilo de ficha van al negativo con peso.
SPRITE_WEIGHT = 1.3
WORMS_EYE = re.compile(r"worm'?s[ _-]+eye[ _-]+view", re.I)
WORMS_EYE_ANIMA = "extreme low angle"
WORMS_EYE_NEGATIVE = ("(worm:1.4)", "(eyeball:1.4)", "(extra eyes:1.3)", "(creature:1.3)", "(monster:1.2)",
                      "(tentacles:1.2)")
# Desde el piso, «looking down» es mirar a la cámara: el de una Expresión o Pose pasa a «looking away».
NADIR_LOOK_DOWN = "looking away"
MIRROR = re.compile(r"mirror|reflect", re.I)
MIRROR_NEGATIVE = ("(multiple views:1.4)", "(clone:1.3)", "reflection", "mirror")
NADIR_NEGATIVE = ("(looking at viewer:1.5)", "(eye contact:1.4)", "(looking down:1.3)")
GAZE_TAG = re.compile(r"^(?:looking_|eye_contact$|closed_eyes$|staring$)")
# La falda sale solo si la vestimenta la lleva: con una ropa sin falda (pantalón, ropa interior, pijama, abrigo,
# armadura…) las tomas «bajo la falda» y la pose «falda al vuelo» pierden «upskirt» / «skirt» (agregaban una falda
# encima de la ropa elegida) y la falda va al negativo; con shorts queda «upshorts». Un traje sin prendas
# nombradas (aleatorio, alternativo, personalizado, «… inspired outfit») no se sabe: se deja.
SKIRTED = re.compile(r"skirt|dress|kimono|yukata|gown|hakama|serafuku|sailor|school_uniform|tutu|cheerleader|robe|"
                     r"miko|maid|qipao|cheongsam|hanbok|leotard_with_skirt|dirndl|sari$|lehenga|pollera|sarafan|"
                     r"sarong|kilt|holoku|china_poblana|hanfu|toga|kaftan|thai_clothes|idol|magical_girl|"
                     r"tennis_uniform|santa_costume|witch|lolita|nightgown|negligee|chemise|nun|nurse|waitress|kebaya|"
                     r"portuguese_clothes|swiss_clothes|vyshyvanka|gakti|classic_v2_outfit", re.I)
UNKNOWN_OUTFIT = re.compile(r"^(?:official_character_outfit|alternate_outfit|custom_outfit|uniform|random_.*|"
                            r".*-inspired_outfit|.*stage_(?:costume|outfit)|.*_costume_designed_by_.*|"
                            r"classic_.*(?:outfit|costume)|black_and_gold_vocaloid_costume|aria_on_the_planetes_outfit)$")
SHORTS = re.compile(r"shorts|bloomers|buruma", re.I)
# Solo cuando la ropa nombra lo que lleva abajo: un traje sin prendas nombradas («red stage outfit») se deja.
NO_SKIRT = re.compile(r"pants|trousers|jeans|shorts|bermuda|bloomers|buruma|bikini|swimsuit|leotard|bodysuit|"
                      r"jumpsuit|overalls|leggings|tights|nude|naked|palazzo|cargo|sweatpants|track_suit|tracksuit|"
                      r"underwear|lingerie|panties|bra$|_bra|thong|briefs|no_pants|oversized_shirt|spacesuit|wetsuit|"
                      r"rash_guard|fencing_suit|racing_suit|plugsuit|(?:^|_)suit$|ninja", re.I)
UNDERWEAR_SHOWN = re.compile(r"pant(?:y|ies)|underwear|lingerie|thong|g-string|bloomers|briefs|nude|naked|"
                             r"pussy|leotard|swimsuit|bikini|shorts", re.I)
PANTYSHOT = ("(pantyshot:1.2)", "(panties:1.2)")
SKIRT_NEGATIVE = ("(skirt:1.3)", "(miniskirt:1.2)")  # toma desde abajo con ropa sin falda: que no aparezca una
# Los escenarios de desnudo traen solo el ancla «adult»: el cuerpo (pecho, caderas, altura) es el de la ficha.
# El negativo aleja el cuerpo aniñado.
ADULT_NEGATIVE = ("loli", "child", "aged down")
UNCENSORED_NEGATIVE = ("censored", "mosaic censoring", "bar censor", "steam censor", "convenient censoring",
                       "censored nipples", "heart censor", "light censor", "blur censor", "novelty censor", "soap censor",
                       "pointless censoring", "covering privates", "covering breasts", "covering nipples", "covering crotch")
# Sin ropa elegida, tampoco toalla. Y en el positivo, «explicit» además de «uncensored»: con CFG 1 (modelos
# destilados) el negativo no pesa y el vapor, el agua o el pelo terminaban tapando como censura.
NUDE_NEGATIVE = ("towel",)
UNCENSORED_POSITIVE = ("uncensored", "explicit")
# Vestimenta elegida para una ficha sin «Ropa» (el traje viene del nombre o del trigger del LoRA, «mkmm25»): con
# CFG 1 el negativo no actúa y el traje del trigger le ganaba a «(nude:1.15)». La ropa pedida va con más peso y el
# desnudo completo nombra el cuerpo descubierto; el negativo de prendas sirve en los modelos con CFG > 1.
OUTFIT_OVERRIDE_WEIGHT = 1.4
# Uniforme de gala (chaqueta militar con cordones) que no dice qué va en el cuello: con CFG 1 el modelo y la LoRA
# ponían ahí el moño del traje de siempre (Alisa). El negativo, menos fuerza o «high collar» no lo sacan; nombrar la
# corbata, sí. Los de cuello cerrado de verdad (marina, combate, futurista) salen bien y no la llevan.
NECK_PIECE = re.compile(r"(^|_)(bow_?tie|necktie|tie|neckerchief|neck_ribbon|neck_bow|ascot|cravat|jabot|scarf)($|_)")
OWN_NECK = re.compile(NECK_PIECE.pattern + r"|^((red|blue|black|white|green|yellow|pink|purple|orange|brown|grey)_)?(bow|ribbon)$")
GALA_NECK = "black necktie"
# Eventos que son un traje: con otra ropa elegida, el modelo le sumaba el del evento (capa amarilla en la falda de tul).
EVENT_OUTFIT = re.compile(r"^magical_mirai(_|$)")


def es_gala(name):
    """Uniforme militar de gala: chaqueta militar con cordones."""
    text = SCENE_OPTIONS["ropa"][1].get(name, "") if name else ""
    return "military jacket" in text and "aiguillette" in text


NUDE_BODY = ("nipples", "navel", "collarbone", "bare shoulders", "bare arms", "bare legs")
NUDE_CLOTHES_NEGATIVE = ("(clothes:1.3)", "(dress:1.2)", "(skirt:1.2)", "(shirt:1.2)", "(detached sleeves:1.2)",
                         "(thighhighs:1.1)", "(gloves:1.1)", "(boots:1.1)", "(costume:1.2)")
# Desnudo de «Bañándose»: el cuerpo de la ficha (pecho, caderas, altura, piel, orejas, cola, marcas) va reforzado,
# porque las ~40 etiquetas de la escena con peso lo tapaban y el modelo dibujaba su cuerpo genérico.
BODY_TAG = re.compile(r"(^|_)(breasts?|flat_chest|chest|hips|thighs|waist|abs|skin|tan|tanlines|curvy|plump|petite|slim|"
                      r"tall|short|muscular(_female|_male)?|toned|legs|slender|skinny|fangs?|ears|tail|wings|horns|freckles|mole|moles|scar|scars|"
                      r"tattoos?|piercing|navel_piercing|body_markings|birthmarks?|stomach|ass|shoulders|torso|build|frame|"
                      r"arms|hands|calves|neck|scales|claws|hooves|digitigrade|fins?|limbs)($|_)")
BODY_WEIGHT = 1.2
BATH_BODY_WEIGHT = 1.4
# Figura de la ficha (tamaño de pecho, menuda, curvas, músculos): con otra vestimenta el LoRA baja de fuerza y el
# modelo dibujaba el cuerpo que sugiere la ropa nueva (bikini → pecho grande). Va reforzada y los tamaños de pecho
# lejanos al de la ficha van al negativo.
FIGURE_TAG = re.compile(r"^(?:flat_chest|(?:small|medium|large|huge|gigantic)_breasts|petite|curvy|wide_hips|thick_thighs|"
                        r"muscular(?:_female)?|toned|abs|slender|skinny|slim|plump|tall|tall_female|short|narrow_waist|"
                        r"slim_waist)$")
BREAST_SIZES = ("flat_chest", "small_breasts", "medium_breasts", "large_breasts", "huge_breasts", "gigantic_breasts")
FIGURE_WEIGHT = 1.15
SMALL_FIGURE = {"flat_chest", "small_breasts", "petite", "short"}
ADULT_WEIGHT = 1.3
ANATOMY_NEGATIVE = ("bad anatomy", "bad proportions", "deformed", "extra breasts", "extra nipples", "missing nipples",
                    "malformed limbs", "extra limbs", "fused fingers", "long torso")
# Peinados atados: con «hair down» en la escena (pelo mojado y suelto al bañarse) el de la ficha sale.
TIED_HAIR = re.compile(r"(?:^|_)(?:ponytails?|twintails|braids?|buns?|drills?|updo|topknot|odango|hair_rings|quad_tails)$"
                       r"|^(?:hair_up|two_side_up|one_side_up|tied_hair|half_updo|hair_tie|hair_bobbles|scrunchie|hair_scrunchie)$")
# Mirada fuera de cámara («Distraída»…): el «looking at viewer» de la ficha sale y va al negativo.
WRITTEN_ROLE_ORDER = ("camara", "expresion", "pose", "luz", "fondo")  # ver VERBATIM_ROLES en condition_scene
GAZE_AWAY = {"looking_away", "looking_to_the_side", "looking_afar", "looking_ahead"}
GAZE_NEGATIVE = ("(looking at viewer:1.3)", "(eye contact:1.3)")
TIED_NEGATIVE = ("hair up", "ponytail", "hair bun", "twintails", "braid", "hair ribbon", "hair bow", "hair ornament")
# Lo que ata el pelo (los moños de Miku son su «hair ornament»): con el pelo suelto también sale de la ficha.
HAIR_TIES = {"hair_ornament", "hair_ribbon", "hair_bow", "hair_tie", "hair_bobbles", "scrunchie", "hair_scrunchie",
             "hair_rings", "hair_ornaments", "hairclip", "hair_tubes", "hair_bell", "hair_beads"}
HAIR_ADORNS = HAIR_TIES | {"hair_flower", "bun_cover", "star_hair_ornament", "crescent_hair_ornament"}
SHORT_HAIR = {"short_hair", "very_short_hair", "bob_cut", "pixie_cut"}
# Pelo mojado y suelto al bañarse: va pegado al pelo de la ficha y pesa más que el peinado que trae
# el nombre del personaje o su LoRA (Miku sin coletas).
LOOSE_HAIR = {"hair_down": 1.4, "wet_hair": 1.3}
NUDE_OUTFIT = re.compile(r"\b(?:nude|naked|nudity)\b", re.I)  # vestimentas que ya son desnudo
# Trajes alternativos de la ficha («Nombre: etiquetas», uno por línea): se resuelven al generar con la ficha elegida.
# Diez trajes de la ficha elegibles uno por uno (Mutsumi tiene nueve); si la ficha tiene menos, queda el último.
ALTERNATE_OUTFITS = tuple(name for name in CATALOG["ropa"][1] if re.fullmatch(r"Traje alternativo \d+", name))
OUTFIT_PROMPT_LIMIT = 4000
ALTERNATE_RANDOM = "Traje alternativo (aleatorio)"
RANDOM_RANGES = {
    "Outfit de moda (aleatorio)": ("Balletcore", "Estilo costero"),
    "Traje del mundo (aleatorio)": ("Del mundo · Hanbok (Corea)", "Del mundo · Hanfu de la dinastía Tang (China)"),
    "Vestido de idol (aleatorio)": ("Idol · vestido de debut con volados", "Idol · vestido de boda de escenario"),
    "Love Live · traje idol (aleatorio)": ("Love Live · Start:Dash!!", "Love Live · Tiny Stars"),
    "BanG Dream · traje de banda (aleatorio)": ("BanG Dream · Poppin'Party", "BanG Dream · Ikka Dumb Rock!"),
    "Love Live · casual (aleatorio)": ("Love Live · uniforme de Otonokizaka", "Love Live · yukata de festival"),
    "Idolmaster · traje idol (aleatorio)": ("Idolmaster · vestido de princesa de Cinderella Girls", "Idolmaster · Navidad de escenario"),
    "Idolmaster · uniforme y casual (aleatorio)": ("Idolmaster · uniforme de Hatsuboshi Gakuen", "Idolmaster · yukata de festival"),
    "Clase extracurricular · actividad aleatoria": ("Aula de dibujo extracurricular", "Clase extracurricular de robótica"),
    "Club escolar · actividad aleatoria": ("Club escolar de música", "Club escolar de caligrafía"),
    "En casa · casual (aleatoria)": ("Oversized hoodie y bragas", "Ropa de casa de punto"),
    "En casa · loungewear (aleatoria)": ("Sujetador deportivo y shorts", "Camisa de dormir de botones"),
    "Relajada (aleatoria)": ("Relajada · boca abajo con el mentón en las manos", "Relajada · sentada al borde de la cama inclinada"),
}
RANDOM_CHOICES = {
    "Expresión relajada (aleatoria)": ("Relajada", "Sonrisa suave al espectador", "Ojos entrecerrados al espectador",
                             "Somnolienta al espectador", "Somnolienta mirando a otro lado", "Bostezando",
                             "Contenta", "Mirando a otro lado relajada", "Serenidad", "Serena", "Ensoñación",
                             "Relajada con ojos cerrados", "Sonrisa cálida", "Ternura", "Mirada serena con párpados bajos",
                             "Satisfacción con los ojos cerrados", "Tarareando con labios cerrados",
                             "Sonrisa de alivio con ojos cerrados", "Alivio exhalando",
                             "Mirada hacia abajo con una leve sonrisa", "Sonrisa leve de labios cerrados",
                             "Somnolencia bostezando", "Calma con mirada lateral", "Somnolienta", "Sonrisa cansada"),
    "En casa · lencería (aleatoria)": ("Sujetador y bragas a juego", "Lencería de encaje con ligas", "Lencería sensual"),
    "Ropa interior (aleatoria)": ("Ropa interior", "Lencería sensual", "Sujetador y bragas a juego",
                                "Lencería de encaje con ligas"),
    "Escuela · lugar aleatorio": ("Aula escolar", "Patio de escuela", "Gimnasio de escuela", "Azotea de escuela",
                                 "Pasillo de escuela", "Biblioteca de escuela", "Comedor escolar",
                                 "Laboratorio de ciencias escolar", "Entrada con casilleros escolares",
                                 "Escenario de auditorio escolar"),
}
# «Sobre el mar», «Ciudad» y «Pueblo»: su «lugar aleatorio» sortea entre todos los de su grupo (cada lugar viene en
# tres versiones: hora, clima o estación)
SCENE_GROUPS = ("Sobre el mar", "Ciudad", "Pueblo", "Gremio", "Castillo", "Mazmorra", "Cueva", "Casa de campo", "Bosque",
                "Ciudad medieval", "Fantasía", "Anime")
for _group in SCENE_GROUPS:
    RANDOM_CHOICES[f"{_group} · lugar aleatorio"] = tuple(
        name for name in CATALOG["fondo"][1] if name.startswith(f"{_group} · ") and name != f"{_group} · lugar aleatorio")
# Todos los bosques, también los sueltos; en la lista va al lado de «Bosque» (el del grupo quedaba perdido en el medio)
RANDOM_CHOICES["Bosque (aleatorio)"] = RANDOM_CHOICES["Bosque · lugar aleatorio"] = RANDOM_CHOICES["Bosque · lugar aleatorio"] + (
    "Bosque", "Bosque de bambú", "Bosque de hongos gigantes", "Bosque encantado", "Bosque nevado", "Bosque otoñal")
RANDOM_CHOICES["Selva (aleatorio)"] = tuple(n for n in CATALOG["fondo"][1] if n.startswith(("Selva · ", "Bosque · Selva"))) + (
    "Selva tropical", "Templo maya")
RANDOM_CHOICES["Playa (aleatorio)"] = tuple(n for n in CATALOG["fondo"][1] if n.startswith("Playa · ")) + (
    "Playa", "Playa al atardecer", "Playa caribeña de arena blanca", "Playa con sombrillas", "Playa con torre de guardavidas",
    "Playa de arena negra volcánica", "Playa de noche", "Playa de surfistas", "Playa nevada en invierno", "Playa tropical",
    "Bar de playa con techo de paja", "Cala rocosa de agua turquesa", "Fogata en la playa de noche", "Hamaca entre palmeras",
    "Isla con palmeras", "Orilla con caracolas")
MILITARY_RANDOM = "Militar con minifalda (aleatorio)"   # los de idol y los sobrios
RANDOM_CHOICES[MILITARY_RANDOM] = tuple(
    name for name in CATALOG["ropa"][1] if name.startswith(("Militar · ", "Idol · militar con minifalda")))
CASUAL_RANDOM = "Casual con minifalda (aleatorio)"
RANDOM_CHOICES[CASUAL_RANDOM] = tuple(name for name in CATALOG["ropa"][1] if name.startswith("Casual · "))
ROCKER_RANDOM = "Casual rockera con minifalda (aleatorio)"
RANDOM_CHOICES[ROCKER_RANDOM] = tuple(name for name in CATALOG["ropa"][1] if name.startswith("Casual · Rockera: "))
INFORMAL_RANDOM = "Informal sensual con minifalda (aleatorio)"
MINIFALDA_RANDOM = "Casual e informal con minifalda (aleatorio)"
RANDOM_CHOICES[INFORMAL_RANDOM] = tuple(name for name in CATALOG["ropa"][1] if name.startswith("Informal sensual · "))
RANDOM_CHOICES[MINIFALDA_RANDOM] = RANDOM_CHOICES[CASUAL_RANDOM] + RANDOM_CHOICES[INFORMAL_RANDOM]
# Grupos de Pose: «De pie (aleatoria)» sortea entre las «De pie · …», y así cada uno
POSE_GROUPS = ("De pie", "Sentada", "En movimiento", "Tierna", "Viaje y aire libre", "Posando para la foto")
for _group in POSE_GROUPS:
    RANDOM_CHOICES[f"{_group} (aleatoria)"] = tuple(name for name in CATALOG["pose"][1] if name.startswith(f"{_group} · "))
for _label in ("Editorial", "Casual"):
    RANDOM_CHOICES[f"Posando para la foto ({_label.lower()} aleatoria)"] = tuple(
        name for name in CATALOG["pose"][1] if name.startswith(f"Posando para la foto · {_label}: "))


# Una opción que cambia de prenda en cada imagen: el catálogo trae la versión genérica (vista previa) y al generar
# se sortea una de estas. La ropa de práctica de baile de μ's: una por chica, en el color de cada una (la de Nico
# es una opción aparte, sin nombre de personaje, para usarla con cualquier ficha). Solo etiquetas de ropa: el nombre
# de la serie y «dance practice clothes» deformaban el cuerpo y escribían texto en la remera.
MUSE = "sportswear, "
# la de Nico: remera roja anudada con musculosa negra, o bolero rojo sobre remera rosa de manga larga; pollera rosa con volados
NICO = ("sportswear, red shirt, t-shirt, oversized shirt, tied shirt, short sleeves, black tank top, layered clothes, smiley face, button badge, pink skirt, layered skirt, frilled skirt, white thighhighs, red shoes",
        "sportswear, cropped jacket, red jacket, front-tie top, pink shirt, long sleeves, smiley face, button badge, pink skirt, layered skirt, frilled skirt, grey thighhighs, red shoes")
# «Bikini (aleatorio)»: cada imagen sortea un diseño que le queda a la figura de la ficha. Ningún diseño nombra el
# tamaño del pecho (eso lo pone la ficha, reforzado): «micro», «skindentation» o «underboob» agrandaban el pecho de
# las menudas. Pecho chico o figura menuda: además volados, bandeau, deportivo y tankini; pecho grande: además tiras,
# triángulo y aros; pecho mediano o ficha sin figura: todos.
BIKINI_RANDOM = "Bikini (aleatorio)"
BIKINI_COLLECTION = "Bikini de colección (aleatorio)"
RANDOM_CHOICES[BIKINI_COLLECTION] = tuple(n for n in CATALOG["ropa"][1] if n.startswith("Bikini · "))
BIKINI_DESIGNS = {
    "todas": (
        *(CATALOG["ropa"][1][n] for n in RANDOM_CHOICES[BIKINI_COLLECTION]),
        "white bikini, frilled bikini, bow",
        "polka dot bikini, red bikini, frilled bikini",
        "striped bikini, blue bikini, side-tie bikini bottom",
        "floral print, print bikini, sarong, hair flower",
        "black bikini, halterneck, side-tie bikini bottom",
        "yellow bikini, frilled bikini, bikini skirt",
        "pink bikini, bow bikini, ribbon",
        "plaid bikini, green bikini",
        "white bikini, open shirt, see-through shirt",
        "navy bikini, sailor bikini, sailor collar",
        "lace-trimmed bikini, white bikini",
        "gingham, red bikini, frilled bikini",
        "orange bikini, layered bikini",
        "purple bikini, criss-cross halter, side-tie bikini bottom",
        "light blue bikini, off-shoulder bikini, frills",
        "black bikini, white trim, bikini skirt",
        "green bikini, leaf print, sarong",
        "red bikini, halterneck, front-tie top",
    ),
    "chico": (
        "bandeau, strapless bikini, frilled bikini",
        "sports bikini, blue bikini, white trim",
        "tankini, frilled swimsuit",
        "high-waist bikini, frilled bikini, bow",
        "frilled bikini, pastel colors, bikini skirt",
        "white bikini, frilled bikini, see-through cover-up",
        "pink bikini, frilled bikini, off-shoulder bikini, polka dot",
        "sports bikini, crop top, swim shorts",
    ),
    "grande": (
        "string bikini, side-tie bikini bottom, triangle bikini",
        "black bikini, o-ring bikini, o-ring top",
        "white bikini, front-tie bikini top, side-tie bikini bottom",
        "multi-strap bikini, black bikini",
        "red bikini, criss-cross halter, string bikini",
        "high-waist bikini, retro, polka dot",
    ),
}


def bikini_designs(figure=()):
    """Diseños de bikini que le quedan a la figura de la ficha (sus etiquetas de cuerpo)."""
    figure = set(figure)
    sizes = [BREAST_SIZES.index(tag) for tag in figure if tag in BREAST_SIZES]
    small = bool(figure & SMALL_FIGURE) or bool(sizes) and max(sizes) <= 1
    large = not small and bool(sizes) and min(sizes) >= 3
    return (*BIKINI_DESIGNS["todas"], *(() if large else BIKINI_DESIGNS["chico"]),
            *(() if small else BIKINI_DESIGNS["grande"]))


VARIANTS = {
    # En cuatro y acostada en el suelo: una variante por imagen (siempre en cuatro / boca arriba / boca abajo; el suelo se adapta
    # al fondo y la cámara a la pose). Sin variantes salía siempre la misma postura.
    "En cuatro en el suelo": (
        "on hands and knees on the floor, looking at viewer, head tilt",
        "on hands and knees on the floor, crawling toward the viewer",
        "on hands and knees on the floor, arched back, looking back over shoulder",
        "on hands and knees on the floor, one hand reaching forward",
        "on hands and knees on the floor, looking down, hair hanging down",
        "on hands and knees on the floor, feet up, looking at viewer",
        "on hands and knees on the floor, hips raised, back arched",
        "on hands and knees on the floor, hands flat on the floor, looking up at the viewer",
    ),
    "Acostada de espalda en el suelo": (
        "lying on back on the floor, supine, arms above head",
        "lying on back on the floor, supine, arms spread",
        "lying on back on the floor, supine, one knee up",
        "lying on back on the floor, supine, hands on own stomach",
        "lying on back on the floor, supine, hair spread out",
        "lying on back on the floor, supine, legs crossed at the ankles, looking at viewer",
        "lying on back on the floor, supine, one hand resting on her forehead",
    ),
    "Acostada boca abajo en el suelo": (
        "lying on stomach on the floor, head rest, feet up, looking at viewer",
        "lying on stomach on the floor, elbow rest, head rest, crossed ankles",
        "lying on stomach on the floor, head on arm, crossed arms, looking at viewer",
        "lying on stomach on the floor, legs up, kicking, looking back",
        "lying on stomach on the floor, arm support, looking at viewer",
        "lying on stomach on the floor, hair spread out, closed eyes, head on arm",
        "lying on stomach on the floor, one hand reaching forward, looking at viewer",
    ),
    "Love Live · práctica de baile de μ's (cambia por imagen)": (
        MUSE + "orange shirt, t-shirt, short sleeves, black shorts, white socks, sneakers",
        MUSE + "blue shirt, t-shirt, track pants, blue pants, sneakers, towel around neck",
        MUSE + "white shirt, off-shoulder shirt, grey tank top, layered clothes, pink shorts, sneakers",
        MUSE + "red shirt, t-shirt, sweatpants, black pants, wristband, sneakers",
        MUSE + "yellow tank top, orange shorts, short shorts, wristband, sneakers",
        MUSE + "green shirt, t-shirt, white shorts, white socks, sneakers",
        MUSE + "blue tank top, white shirt, layered clothes, black shorts, black leggings, sneakers",
        MUSE + "purple shirt, off-shoulder shirt, black tank top, layered clothes, purple shorts, sneakers",
        NICO[0],
    ),
    "Ropa de práctica de baile de Nico Yazawa": NICO,
}

# «Desprevenida»: un momento cualquiera de su día, sin saber que la miran. Cada imagen sortea una cara y algo que
# está haciendo de su rutina: la de la ficha (línea «Rutina · guitar case, walking | holding bread, apron | …» en las
# notas) o, si la ficha no tiene, una de todos los días. Era siempre la misma cara seria mirando al frente.
CANDID = "Desprevenida"
CANDID_FACES = ("light smile, closed mouth", "serious, closed mouth", "expressionless, parted lips",
                "smile, closed mouth", "light smile, half-closed eyes")
CANDID_GAZES = ("looking ahead", "looking afar", "looking to the side")
DAILY_ROUTINE = ("holding book, book stack", "earphones, listening to music", "holding cup, drinking",
                 "shoulder bag", "school bag", "eating, holding food", "yawning, covering own mouth",
                 "tucking hair", "drinking straw, bubble tea", "paper bag, shopping")
CANDID_FACE_WORDS = re.compile(r"(^|_)(?:smile|grin|serious|expressionless|yawning|humming|singing|open_mouth|"
                               r"closed_mouth|parted_lips|closed_eyes|half-closed_eyes|frown|pout|blush)($|_)")
# «Rutina» (Contexto): algo de su día, como «Desprevenida», pero sin fijar cara ni mirada: la expresión la eligen
# Escena o la personalidad de la ficha, y puede mirar a cámara. Con varias fichas, una de todos los días.
ROUTINE = "Rutina"
ROUTINE_LINE = re.compile(r"^\s*rutina\s*[·—:\-–]\s*(.+)$", re.I | re.M)
# Los objetos que el personaje lleva en la mano o encima (el martillo de Alina, la katana de Ayame, la varita de
# Miku Retry now, el bastón de Sakayanagi, la bolsa o el peluche de un traje alternativo) solo van con «Desprevenida»
# o «Rutina» (pedido del 12-12-2026): en cualquier otra escena salen del prompt y van al negativo, porque la LoRA
# entrenada con ellos los dibuja igual. Lo que pidió Escena (una pose con espada) o lo que escribiste se queda; los
# accesorios puestos (moños, auriculares, anteojos) no son objetos y tampoco salen.
HELD_PROP = re.compile(r"(^|_)(?:holding|sword|katana|blade|sheath|sheathed|scabbard|weapon|gun|rifle|pistol|staff|"
                       r"wand|spear|polearm|lance|shield|hammer|axe|scythe|knife|dagger|bow_\(weapon\)|arrow|quiver|"
                       r"cane|microphone|guitar|drumsticks|instrument|instrument_case|guitar_case|violin|book|grimoire|"
                       r"smartphone|phone|cup|teacup|bottle|umbrella|bag|broom|tray|lollipop|stuffed_toy|"
                       r"stuffed_animal|controller|clipboard|basket|folding_fan|paper_fan)(_|$)")


def props_allowed(choices):
    """¿Esta escena lleva los objetos de la ficha? Solo «Desprevenida» (Expresión) y «Rutina» (Contexto)."""
    choices = choices or {}
    return choices.get("expresion") == CANDID or choices.get("contexto") == ROUTINE


def without_props(text):
    """El texto sin los objetos en la mano (lo demás, tal cual)."""
    return ", ".join(part for part in split(text) if not HELD_PROP.search(to_tag(part)))


# La rutina escrita en prosa (la de las hojas de personaje y la web: «Estudia sola en su cuarto o en la biblioteca;
# cocina bien…») iba entera al prompt como si fuera una actividad. Se pasa a actividades con esta tabla; el
# refinador general traducía «estudia» como «studio background» y «grupo» como «group».
ROUTINE_WORDS = (
    (r"\bestudi|\bdeberes|\btarea", "studying, holding pencil, notebook"),
    (r"biblioteca", "library, bookshelf, holding book"),
    (r"\blee\b|\bleer|\blibro|novela|manga", "reading, holding book"),
    (r"cocin", "cooking, apron, kitchen"),
    (r"ajedrez", "chess, playing chess, chess piece"),
    (r"\bt[eé]\b|tetera", "holding cup, drinking, teacup"),
    (r"caf[eé]", "holding cup, coffee"),
    (r"camin|pase|bast[oó]n", "walking"),
    (r"deport|entren|corre|gimnas|atletis", "sportswear, running"),
    (r"nad[ao]|pileta|piscina", "swimming, swimsuit"),
    (r"canta|karaoke", "singing, microphone"),
    (r"guitarra", "playing guitar, holding instrument"),
    (r"piano", "playing piano"),
    (r"m[uú]sica|auricular", "earphones, listening to music"),
    (r"dibuj|pinta|ilustr", "drawing, holding pencil, sketchbook"),
    (r"videojuego|juega.*(consola|juegos)|gamer", "playing games, holding controller"),
    (r"compras|tienda", "shopping, shopping bag"),
    (r"consejo estudiantil|organiza|reuni[oó]n|lider", "holding clipboard, holding paper"),
    (r"cuarto|habitaci[oó]n|residencia|dormitorio", "bedroom, sitting on bed"),
    (r"durm|siesta", "sleeping, lying"),
    (r"come|almuerz|desayun|bento|comida", "eating, holding food"),
    (r"tel[eé]fono|celular|m[oó]vil", "holding phone, looking at phone"),
    (r"jard[ií]n|flores|plantas", "garden, watering can, flowers"),
    (r"\bclase\b|aula|escuela", "classroom, sitting, desk"),
)


def _routine_tags(text):
    """Las actividades de una rutina en prosa, en el orden en que aparecen."""
    import unicodedata
    plain = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    found = []
    for pattern, tags in ROUTINE_WORDS:
        hit = re.search(unicodedata.normalize("NFKD", pattern).encode("ascii", "ignore").decode(), plain)
        if hit and tags not in (t for _, t in found):
            found.append((hit.start(), tags))
    return tuple(tags for _, tags in sorted(found))


def _is_activity(item):
    """«holding bread, apron» sí; «Lidera la Clase A desde su asiento» no (prosa: no va al prompt)."""
    parts = [part.strip() for part in item.split(",") if part.strip()]
    return bool(parts) and item.isascii() and all(len(part.split()) <= 4 for part in parts)


def routine_of(entry):
    """Rutina de una ficha: las actividades de su día, separadas por «|» en la línea «Rutina · …» de sus notas. Lo
    escrito en prosa (después de «;» o sin «|») se pasa a actividades; nunca entra al prompt como texto."""
    found = ROUTINE_LINE.search(str((entry or {}).get("notas", "")))
    if not found:
        return ()
    items = [item.strip(" ,.") for chunk in found.group(1).split("|") for item in chunk.split(";") if item.strip(" ,.")]
    activities = [item for item in items if _is_activity(item)]
    prose = " ".join(item for item in items if not _is_activity(item))
    return tuple(dict.fromkeys(activities + list(_routine_tags(prose) if prose else ())))


def routine_moment(rng, routine=()):
    """Una actividad de la rutina de la ficha (o de todos los días), sin cara ni mirada fijas."""
    return rng.choice(tuple(routine) or DAILY_ROUTINE)


def candid_moment(rng, routine=()):
    """Cara + mirada fuera de cámara + algo de su rutina (o de todos los días)."""
    activity = rng.choice(tuple(routine) or DAILY_ROUTINE)
    parts = [activity]
    if not any(CANDID_FACE_WORDS.search(to_tag(part)) for part in split(activity)):
        parts.insert(0, rng.choice(CANDID_FACES))
    parts.append(f"{rng.choice(CANDID_GAZES)}, looking away")
    return ", ".join(parts)


RANDOM_CHOICES[BED_RANDOM] = tuple(BED_VIEWS)

# Los rangos se toman del orden del catálogo (las prendas de un nivel van seguidas) y quedan como listas: después
# las opciones se muestran en orden alfabético y el rango ya no depende de dónde cae cada una.
for _choice, (_first, _last) in RANDOM_RANGES.items():
    for _key, (_, _options) in SCENE_OPTIONS.items():
        if _choice in _options:
            _names = list(_options)
            RANDOM_CHOICES[_choice] = tuple(_names[_names.index(_first):_names.index(_last) + 1])
            break
    else:
        raise ValueError(f"Rango sin categoría: {_choice}")
SCENE_OPTIONS["ropa"][1].update({
    "Lencería sensual · Encaje blanco, lazos y ligas": "white lingerie, white lace bra, white lace panties, floral lace, scalloped trim, thin straps, white bows, side ties, white garter belt, white garter straps, white fishnet thighhighs, lace trim",
    "Lencería sensual · Satén negro y champán": "black lingerie, black satin bra, black satin panties, champagne trim, gold embroidery, gold clasps, satin bows",
    "Lencería sensual · Bordado de rosas burdeos": "burgundy lingerie, burgundy bra, burgundy panties, rose embroidery, black lace trim, burgundy garter belt, black thighhighs",
    "Lencería sensual · Azul noche y estrellas": "navy blue lingerie, navy blue bra, navy blue panties, silver trim, embroidered stars, crescent moon charm, satin straps",
    "Lencería sensual · Marfil con perlas": "ivory lingerie, ivory lace bodysuit, floral embroidery, pearl embellishments, satin shoulder straps, scalloped trim",
    "Lencería sensual · Verde esmeralda y oro": "emerald green lingerie, green satin bustier, matching panties, gold piping, gold clasps, leaf embroidery",
    "Lencería sensual · Lavanda con volados": "lavender lingerie, lavender bralette, lavender shorts, ruffled hem, lace edging, lilac ribbon",
    "Lencería sensual · Rosa antiguo y encaje": "dusty pink lingerie, pink satin camisole, matching tap shorts, ivory lace trim, rose appliqué, ribbon bow",
    "Lencería sensual · Negro de encaje geométrico": "black lingerie, black longline bra, high-waisted black panties, geometric lace, satin piping, black garter belt, black stockings",
    "Navidad · Vestido rojo con capita y gorro": "santa costume, santa hat, fur-trimmed headwear, (red capelet:1.2), fur-trimmed capelet, white fur trim, red ribbon, neck ribbon, pom pom (clothes), red dress, short dress, fur-trimmed dress, black belt, belt buckle, gold buckle, white gloves, wrist bow, white socks, black footwear, ankle boots"
})

SHORT_DRESS_RANDOM = "Vestido corto de una pieza (aleatorio)"
LINGERIE_RANDOM = "Lencería sensual (aleatoria)"
SHORT_DRESSES = {
    "Rojo cruzado con lazo lateral": "red dress, wrap dress, v-neck, side bow, flutter sleeves",
    "Azul marino de lunares": "navy blue dress, white polka dots, halter neck, flared skirt",
    "Blanco de verano con margaritas": "white sundress, spaghetti straps, daisy print, gathered waist",
    "Negro de terciopelo": "black velvet dress, off shoulder, fitted dress, long sleeves",
    "Verde salvia con nido de abeja": "sage green dress, smocked bodice, puff sleeves, square neckline",
    "Lavanda con volados": "lavender dress, tiered skirt, ruffled hem, short sleeves",
    "Celeste camisero con cinturón": "light blue shirt dress, button front, rolled sleeves, brown belt",
    "Rosa de cuadros vichy": "pink gingham dress, sweetheart neckline, shoulder bows",
    "Marfil de punto trenzado": "ivory sweater dress, cable knit, turtleneck, long sleeves",
    "Turquesa asimétrico": "turquoise dress, one shoulder, draped fabric, fitted waist",
    "Bordó con tablas": "burgundy dress, pleated skirt, peter pan collar, short sleeves",
    "Champán de satén": "champagne satin slip dress, thin straps, cowl neck, glossy fabric",
}
LOW_CUT_DRESSES = {
    "Cereza de satén cruzado": "cherry red satin dress, deep v-neck, wrap bodice, tulip skirt",
    "Negro de encaje veneciano": "black lace dress, plunging sweetheart neckline, scalloped hem, cap sleeves",
    "Azul noche con cristales": "midnight blue dress, plunging v-neck, rhinestone trim, fitted skirt",
    "Marfil de seda drapeada": "ivory silk dress, deep cowl neck, spaghetti straps, bias cut skirt",
    "Esmeralda con hebilla dorada": "emerald green dress, deep halter neckline, gold waist buckle, flared skirt",
    "Rosa té con rosetas": "dusty pink dress, low sweetheart neckline, rosette straps, gathered skirt",
    "Violeta de terciopelo": "violet velvet dress, deep square neckline, long bell sleeves, a-line skirt",
    "Cobre de lentejuelas": "copper sequin dress, plunging v-neck, thin straps, fringe hem",
    "Blanco de lino con botones": "white linen dress, low scoop neck, wooden buttons, circle skirt",
    "Limón con flores blancas": "lemon yellow sundress, deep v-neck, white floral print, ruffle hem",
    "Coral de gasa en capas": "coral chiffon dress, plunging wrap neckline, flutter sleeves, tiered skirt",
    "Azul de jean con pespuntes": "blue denim dress, low square neckline, white topstitching, flared skirt",
    "Menta con lazos de hombro": "mint green dress, low sweetheart neckline, shoulder bows, pleated skirt",
    "Mandarina con aro central": "orange dress, deep halter neckline, gold center ring, gathered skirt",
    "Celeste con bordado inglés": "sky blue eyelet dress, low scoop neck, puff sleeves, scalloped skirt",
    "Arena de crochet": "sand beige crochet dress, plunging v-neck, lined bodice, tassel hem",
    "Bordó con corsé de brocado": "burgundy brocade dress, low sweetheart neckline, lace-up bodice, box pleats",
    "Negro con ribetes blancos": "black dress, deep square neckline, white piping, knife pleated skirt",
    "Malva con mangas de tul": "mauve dress, plunging sweetheart neckline, tulle sleeves, layered skirt",
    "Azul cobalto con cierre": "cobalt blue dress, deep v-neck, silver front zipper, fitted skirt",
    "Chocolate de punto acanalado": "chocolate brown ribbed knit dress, low scoop neck, long sleeves, fluted hem",
    "Frambuesa con volado diagonal": "raspberry dress, plunging wrap neckline, diagonal ruffle, asymmetric hem",
    "Perla con cadenas plateadas": "pearl white satin dress, deep cowl neck, silver chain straps, straight skirt",
    "Verde botella con mangas globo": "dark green dress, deep square neckline, balloon sleeves, full skirt",
    "Rojo de lunares retro": "red dress, low halter neckline, white polka dots, swing skirt",
    "Lavanda con mariposas": "lavender dress, low sweetheart neckline, butterfly embroidery, tulle skirt",
    "Turquesa de estampado tropical": "turquoise dress, plunging v-neck, palm leaf print, wrap skirt",
    "Rosa y negro de cuadros": "pink plaid dress, low square neckline, black ribbon trim, pleated skirt",
    "Azul con flores de porcelana": "white sundress, deep v-neck, cobalt floral print, gathered skirt",
    "Mostaza con estampado geométrico": "mustard yellow dress, low scoop neck, geometric print, a-line skirt",
    "Gris de raya diplomática": "charcoal pinstripe dress, plunging v-neck, double breasted buttons, fitted skirt",
    "Fucsia con plumas en el ruedo": "fuchsia dress, deep cowl neck, thin straps, feather hem",
    "Plata de lamé plisado": "silver lame dress, deep halter neckline, sunray pleated skirt",
    "Verde oliva con cordones": "olive green dress, deep v-neck, lace-up front, cargo pockets, straight skirt",
    "Durazno con pétalos de organza": "peach organza dress, low sweetheart neckline, petal skirt, floral applique",
    "Azul petróleo con nudo frontal": "teal dress, plunging neckline, twisted bodice, draped skirt",
    "Rojo carmín con escote ojo de cerradura": "crimson dress, plunging keyhole neckline, mock neck collar, fitted skirt",
    "Negro con tiras cruzadas al frente": "black dress, plunging neckline, crisscross straps, bandage dress, tight skirt",
    "Blanco griego con broches dorados": "white grecian dress, plunging v-neck, gold shoulder clasps, draped pleats",
    "Dorado de malla metálica": "gold chainmail dress, deep cowl neck, halter straps, metallic fabric, fitted skirt",
    "Azul zafiro con hombros caídos": "sapphire blue dress, off shoulder, deep sweetheart neckline, ruched bodice, tulip skirt",
    "Leopardo con lazo al cuello": "leopard print dress, deep halter neckline, black neck ribbon, fitted skirt",
    "Rosa chicle de vinilo": "bubblegum pink latex dress, low scoop neck, front zipper, flared skirt",
    "Negro de cuero con hebillas": "black leather dress, deep v-neck, silver buckles, wide belt, a-line skirt",
    "Verde jade estilo cheongsam": "jade green china dress, cleavage cutout, mandarin collar, gold trim, side slit",
    "Lila degradé con brillos": "lilac gradient dress, plunging v-neck, glitter, layered tulle skirt",
    "Crema campesino con cordón": "cream peasant dress, low neckline, drawstring neckline, off shoulder, bell sleeves",
    "Rojo y negro de tartán": "red tartan dress, deep square neckline, black corset belt, box pleats",
    "Celeste marinero": "light blue sailor dress, deep v-neck, white sailor collar, red neckerchief, pleated skirt",
    "Negro gótico con encaje bordó": "black gothic dress, low square neckline, burgundy lace trim, corset lacing, ruffled skirt",
    "Blanco y negro bicolor": "two-tone dress, black and white dress, plunging v-neck, color blocking, straight skirt",
    "Naranja quemado de gamuza": "burnt orange suede dress, deep v-neck, lace-up neckline, fringe trim",
    "Turquesa con conchas y perlas": "aqua dress, low sweetheart neckline, seashell ornaments, pearl trim, scalloped hem",
    "Violeta con estrellas plateadas": "deep purple dress, plunging v-neck, silver star print, sheer long sleeves, circle skirt",
    "Rosa palo tipo blazer": "blush pink blazer dress, plunging lapel neckline, single button, long sleeves",
    "Verde lima deportivo": "lime green dress, deep scoop neckline, white side stripes, ribbed fabric, bodycon",
    "Bordó de pana con tiradores": "wine red corduroy dress, low scoop neck, overall straps, brass buttons, a-line skirt",
    "Azul hielo con plumas en el escote": "ice blue dress, low sweetheart neckline, feather-trimmed neckline, strapless, satin fabric",
    "Negro strapless con moño gigante": "black strapless dress, low straight neckline, large front bow, bubble skirt",
    "Caqui safari con cinturón": "khaki safari dress, deep v-neck, rolled sleeves, chest pockets, leather belt",
    "Multicolor de patchwork": "multicolored patchwork dress, low square neckline, short puff sleeves, tiered skirt",
    "Coral con aberturas en la cintura": "coral pink dress, plunging halter neckline, waist cutouts, wrap skirt",
    "Azul marino con botones dorados": "navy dress, deep v-neck, double-breasted, gold buttons, epaulettes, pleated skirt",
    "Blanco de broderie con corsé": "white broderie dress, low sweetheart neckline, corset bodice, ribbon lacing, ruffled hem",
    "Rojo flamenco con volados": "scarlet ruffled dress, off shoulder, deep neckline, tiered ruffles, black waist sash",
    "Bronce drapeado con tiras finas": "bronze silk dress, deep draped neckline, thin double straps, side ruching",
    "Rosa pastel de muñeca": "pastel pink babydoll dress, low scoop neck, empire waist, lace trim, puffy short sleeves",
    "Negro con mangas de red": "black dress, plunging v-neck, fishnet sleeves, grommet trim, asymmetric skirt",
    "Verde musgo con hojas bordadas": "moss green dress, deep v-neck, gold leaf embroidery, flutter sleeves, handkerchief hem",
    "Cebra con ribete rojo": "zebra print dress, low scoop neck, red trim, spaghetti straps, skater skirt",
    "Azul eléctrico holográfico": "electric blue holographic dress, plunging v-neck, iridescent fabric, spaghetti straps, fitted skirt",
    "Vainilla con cerezas": "pale yellow dress, low sweetheart neckline, cherry print, red ribbon belt, flared skirt",
}
SHORT_DRESSES.update({name: "low-cut dress, short skirt, " + detail for name, detail in LOW_CUT_DRESSES.items()})
LINGERIE_DESIGNS = {
    "Azul petróleo con tul": "teal balconette bra, matching briefs, tulle panels, scalloped trim",
    "Coral con flores de hibisco": "coral bra, matching panties, hibiscus embroidery, side bows",
    "Negro y cobre con tiras": "black strappy bra, high waist black panties, copper rings, cross straps",
    "Blanco con bordado azul": "white bralette, white briefs, blue floral embroidery, picot trim",
    "Violeta de terciopelo": "purple velvet bustier, matching panties, silver clasps, lace trim",
    "Rojo cereza con lunares": "red satin bra, red panties, white polka dots, black bows",
    "Menta de encaje": "mint green lace bodysuit, halter neck, leaf pattern, scalloped edges",
    "Melocotón con cintas": "peach silk camisole, matching shorts, ribbon straps, lace hem",
    "Gris perla y plata": "pearl gray longline bra, matching briefs, silver embroidery, garter belt",
    "Azul cobalto con guipur": "cobalt blue bra, matching panties, guipure lace, satin straps",
}
for _label, _details in SHORT_DRESSES.items():
    SCENE_OPTIONS["ropa"][1]["Vestido corto de una pieza · " + _label] = (
        "one-piece dress, short dress, above-knee hemline, " + _details)
for _label, _details in LINGERIE_DESIGNS.items():
    SCENE_OPTIONS["ropa"][1]["Lencería sensual · " + _label] = "lingerie, " + _details

for _choice, _prefix, _preview in (
    (SHORT_DRESS_RANDOM, "Vestido corto de una pieza · ", "one-piece dress, short dress, above-knee hemline"),
    (LINGERIE_RANDOM, "Lencería sensual · ", "lingerie"),
):
    SCENE_OPTIONS["ropa"][1][_choice] = _preview
    RANDOM_CHOICES[_choice] = tuple(n for n in SCENE_OPTIONS["ropa"][1] if n.startswith(_prefix))

missing = [(choice, name) for choice, names in RANDOM_CHOICES.items() for name in names
           if not any(choice in options and name in options for _, options in SCENE_OPTIONS.values())]
if missing:
    raise ValueError(f"Opciones aleatorias con nombres que no existen: {missing}")
# Al principio quedan las de la ficha (Diseño oficial, trajes alternativos, personalizada); el resto, de la A a la Z
# sin mirar tildes ni mayúsculas, para encontrar cada opción en listas de cientos.
PINNED = ("Diseño oficial", "Uniforme original", "Traje alternativo (aleatorio)", *ALTERNATE_OUTFITS,
          "Vestimenta personalizada")


def _alphabetical(name):
    plain = unicodedata.normalize("NFKD", name.casefold())
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch))
    # Los números se comparan como números: «15°» va antes que «135°» en la lista de cámara.
    words = tuple((0, int(part), "") if part.isdigit() else (1, 0, part)
                  for part in re.split(r"(\d+)", plain.lstrip("¿¡«\"' ")) if part)
    return (PINNED.index(name) if name in PINNED else len(PINNED), words, name)


# Opciones incorporadas al catálogo en 1.6.273.
SCENE_OPTIONS["pose"][1].update({
    "Boca arriba · Una rodilla flexionada": "lying on back, supine, one knee bent, panties",
    "En 4 sobre la cama": "on hands and knees on the bed, from behind, full body, looking back over her shoulder, ass, barefoot, soles, up skirt",
    "Acostada en la cama con rodillas en V y pies apoyados en el colchón": "lying, on back, on bed, head on pillow, (legs apart:1.35), thighs angled symmetrically outward, (knees up:1.35), (both knees bent equally at right angles:1.4), knees aligned at the same height, (knees apart:1.35), (spread legs:1.25), knees pointing outward to opposite sides, both knees raised equally and widely separated, each foot directly beneath its knee, both feet planted flat on the mattress, (arms at sides:1.4), both hands resting flat on the mattress beside the body, palms down, bedsheet, showed panties, up skirt",
    "Acostada...": "1girl, solo, lying, lying on back, on back, spread legs, legs apart, knees up, thighs spread, pussy visible,\n\npanty pull, panties pulled aside, panties to the side, she hand pulling panties, underwear aside, pinch, exposed pussy, pussy, bare pussy, uncensored, visible labia, clitoris, skirt lifted,\n\nlooking at viewer, open mouth, blush, indoors, bed, soft lighting,\n\nmasterpiece, best quality, highres, detailed, sharp focus, vibrant colors, depth of field, anime style"
})
SCENE_OPTIONS["fondo"][1].update({
    "Bañándose": "Steamy bathroom shower, adult, nude, completely nude, no towel, no covering, uncensored, nipples, areolae, pussy, navel, wet hair, hair down, standing under the running water, wet glistening skin covered in water droplets, water cascading over her body, wet hair clinging to her face and neck, steam rising behind a glass shower screen with condensation, soft cinematic warm bathroom light with a rim light on her wet skin, backlit volumetric steam with soft bokeh, uncensored"
})
# Conservar las indicaciones de piernas y pies completas: «planted», «v» o «height» pierden la postura.
DANBOORU.update({
    "head_resting_on_a_pillow": "pillow",
    "panties_to_the_side": "panties",
    "she_hand_pulling_panties": "pulling, panties",
})

SCENE_OPTIONS = {key: (title, dict(sorted(options.items(), key=lambda item: _alphabetical(item[0]))))
                 for key, (title, options) in SCENE_OPTIONS.items()}

ICONS = {"ropa": "👗", "expresion": "😊", "pose": "🤸", "fondo": "🏞️", "contexto": "📖", "camara": "📷",
         "luz": "💡", "paleta": "🎨", "efectos": "✨", "clima": "🌦️"}

# Por el nombre, solo palabras inconfundibles: «cum» descartaría «Cumpleaños».
EXPLICIT_NAME = re.compile(r"masturb|\bsex(?:o|ual|y)?\b", re.I)


def _explicita(name, value):
    return bool(EXPLICIT.search(value.lower()) or EXPLICIT_NAME.search(name))


# «Aleatorio» en una categoría: cada generación sortea una opción nueva (con la semilla de la imagen).
# El sorteo deja afuera las opciones explícitas; esas se eligen a mano.
RANDOM_ANY = "🎲 Aleatorio"
RANDOM_POOL = {
    key: [name for name, value in options.items()
          if name not in (CUSTOM_OUTFIT, *RANDOM_RANGES, *RANDOM_CHOICES, *ALTERNATE_OUTFITS, ALTERNATE_RANDOM)
          and not _explicita(name, value)]
    for key, (_, options) in SCENE_OPTIONS.items()
}


# Trajes de la ficha sacados de un dataset: a veces nombran la chaqueta o la camisa y nada abajo.
TOP_PIECE = re.compile(r"(^|_)(jacket|coat|shirt|t-shirt|blouse|sweater|hoodie|cardigan|vest|camisole|tank_top|spaghetti_strap)$")
LOWER_PIECE = re.compile(r"skirt|miniskirt|dress|pants|jeans|shorts|trousers|leggings|kimono|yukata|hakama|robe|gown|bodysuit|"
                         r"leotard|swimsuit|bikini|uniform|overalls|jumpsuit|costume|armor|pajamas|serafuku|suit|buruma|"
                         r"underwear|panties|lingerie|nude|naked|bottomless|no_pants|towel|cheongsam|china|hanfu|hanbok|maid")
MALE = re.compile(r"(^|[\s,(])(1boy|male_focus|male focus)\b")


def complete_outfit(tags, entry=None):
    """Un traje con prenda de arriba y nada abajo se completa: falda, o pantalón si la ficha es de un varón."""
    names = [to_tag(part) for part in split(tags)]
    if not any(TOP_PIECE.search(name) for name in names) or any(LOWER_PIECE.search(name) for name in names):
        return tags
    male = MALE.search(str((entry or {}).get("positivo", "")))
    return tags + (", black_pants" if male else ", black_skirt, pleated_skirt")


OUTER_JACKET = re.compile(r"(^|_)(jacket|coat|hoodie)$")


def otra_chaqueta(choices, original):
    """El traje pedido lleva otra chaqueta y el de siempre es un blazer: la LoRA le dibujaba el corte y los puños del suyo."""
    opcion = (choices or {}).get("ropa")
    if (opcion != CUSTOM_OUTFIT and opcion not in ADDED_OUTFITS) or "blazer" not in str(original):
        return False
    texto = choices.get(CUSTOM_KEY, "") if opcion == CUSTOM_OUTFIT else ADDED_OUTFITS[opcion]
    names = [to_tag(part) for part in split(str(texto))]
    return any(OUTER_JACKET.search(name) for name in names) and not any("blazer" in name or "uniform" in name for name in names)


def outfit_list(entry):
    """Trajes alternativos de una ficha: [(nombre, etiquetas)], en el orden en que se escribieron."""
    out = []
    for line in str((entry or {}).get("trajes", "")).splitlines():
        name, sep, tags = line.partition(":")
        if not sep:
            name, tags = "", name
        tags = ", ".join(part for part in split(tags) if part)
        if tags:
            out.append((name.strip() or f"Traje {len(out) + 1}", tags))
    return out


# La expresión de Escena con dos o más personajes le llegaba a uno solo (el otro quedaba con su cara de siempre, p. ej.
# Kokoro sonriendo con «Excitada»): con varias personas sus etiquetas suben de peso y Anima recibe además la frase en
# plural. «Excitada» además no es una sola cara: cada imagen sortea expresiones de placer, una distinta por personaje.
GROUP_EXPRESSION_WEIGHT = 1.2
AROUSED_BASE = ("aroused", "blush", "heavy_breathing", "sweat", "naughty_face")
AROUSED_WEIGHT = 1.3
PLEASURE = (  # (etiquetas, frase para Anima)
    ("moaning, closed eyes, open mouth", "moaning with her eyes closed and her mouth open"),
    ("biting own lip, half-closed eyes", "biting her lower lip with half-closed eyes"),
    ("rolling eyes, tongue out, drooling", "rolling her eyes back with her tongue out, drooling"),
    ("trembling, teary eyes, open mouth", "trembling with teary eyes and an open mouth"),
    ("head back, closed eyes, parted lips", "throwing her head back in ecstasy with her eyes closed"),
    ("torogao, half-closed eyes, drooling", "melting with a dazed, blissful face and half-closed eyes"),
    ("half-closed eyes, parted lips, looking at viewer", "gazing at the viewer with half-closed eyes and parted lips"),
)
ORDINAL = ("one of them is", "the other is", "the third is", "the fourth is", "the fifth is")


def _expression_name(choices):
    name = (choices or {}).get("expresion")
    return name if name in SCENE_OPTIONS["expresion"][1] and name not in RANDOM_CHOICES else None


def shared_expression(positive, choices, count, family="anima", seed=None):
    """La expresión de Escena para todos los personajes de la imagen (count = cantidad de fichas elegidas)."""
    name = _expression_name(choices)
    if not name or (count < 2 and name != "Excitada"):
        return positive
    text = to_danbooru(SCENE_OPTIONS["expresion"][1][name], family)
    if name == "Excitada":
        faces = random.Random(seed).sample(PLEASURE, min(max(count, 1), len(PLEASURE)))
        drop = tag_set_of(text) - set(AROUSED_BASE)  # los ojos y la boca los pone cada expresión de placer
        parts = [f"({to_tag(part).replace('_', ' ')}:{AROUSED_WEIGHT})" if to_tag(part) in AROUSED_BASE else part
                 for part in split(positive) if to_tag(part) not in drop]
        have = {to_tag(part) for part in parts}
        # La cámara / pose ya fijó la mirada (de espaldas, mirando a un lado): la cara de placer no mira a cámara.
        if "from_behind" in have or any(GAZE_TAG.match(tag) and tag not in {"looking_at_viewer", "eye_contact"}
                                        and tag != "closed_eyes" for tag in have):
            have |= {"looking_at_viewer", "eye_contact"}
        parts += [tag for tags, _ in faces for tag in split(tags) if to_tag(tag) not in have and not have.add(to_tag(tag))]
        if family == "anima" and count >= 2:
            each = "; ".join(f"{ORDINAL[min(i, len(ORDINAL) - 1)]} {phrase}" for i, (_, phrase) in enumerate(faces))
            parts.append(f"{'both' if count == 2 else 'all'} of them are aroused, blushing, sweating and breathing heavily, "
                         f"each with a different expression of pleasure: {each}")
        return ", ".join(parts)
    wanted = tag_set_of(text)
    parts = [f"({to_tag(part).replace('_', ' ')}:{GROUP_EXPRESSION_WEIGHT})" if to_tag(part) in wanted else part
             for part in split(positive)]
    if family == "anima":
        parts.append(f"{'both' if count == 2 else 'all'} of them have the same expression: "
                     f"{text.replace('_', ' ').lower()}")
    return ", ".join(parts)


# Otonokizaka: el moño va por año (1.º celeste, 2.º rojo, 3.º verde) y lo elige la ficha, no una opción por año.
SCHOOL_BOWS = ("Love Live · uniforme de Otonokizaka", "Love Live · uniforme de verano de Otonokizaka")
FIRST_YEAR_BOW = "blue bowtie, light blue bow with diagonal dark navy stripes"
YEAR_BOWS = (
    (re.compile(r"\b(?:honoka|kousaka|umi|sonoda|kotori|minami)\b", re.I), "red bowtie, red bow with diagonal dark red stripes"),
    (re.compile(r"\b(?:eli|ayase|nozomi|toujou|tojo|nico|yazawa)\b", re.I), "green bowtie, green bow with diagonal dark green stripes"),
)


def school_bow(choices, entries):
    """Uniforme de Otonokizaka con el moño del año de las fichas elegidas (si todas comparten año)."""
    bows = set()
    for entry in entries or []:
        text = " ".join(str((entry or {}).get(key, "")) for key in ("nombre", "danbooru", "personaje"))
        bows.add(next((bow for pattern, bow in YEAR_BOWS if pattern.search(text)), FIRST_YEAR_BOW))
    if len(bows) != 1 or FIRST_YEAR_BOW in bows:
        return choices
    text = SCENE_OPTIONS["ropa"][1][choices["ropa"]].replace(FIRST_YEAR_BOW, bows.pop())
    return {**{k: v for k, v in choices.items() if k != CUSTOM_KEY}, "ropa": CUSTOM_OUTFIT, CUSTOM_KEY: text}


_RECENT_OUTFITS = {}   # lo último que salió de cada sorteo de ropa


def _pool_grupo(choice, options):
    names = [n for n in RANDOM_CHOICES.get(choice, ()) if n in options]
    if choice in (LINGERIE_RANDOM, "En casa · lencería (aleatoria)", "Ropa interior (aleatoria)"):
        names.extend(n for n in options if n.startswith("Lencería sensual · ") and n not in names)
    return names


def draw_outfit(choices, rng):
    """La vestimenta al azar se sortea antes que nada: la fuerza de la LoRA depende de cuál salió. No repite las
    últimas (tres de cada cuatro de la lista), ni en una tanda ni generando de a una; tampoco sale el traje oficial."""
    choice = choices.get("ropa")
    if choice in CUSTOM_STATE["data"].get("ropa", {}):
        return choices
    if choice == RANDOM_ANY:
        pool = [name for name in RANDOM_POOL["ropa"]
                if name not in ORIGINAL_OUTFITS and not GROUP_SHOT.search(_scene_text("ropa", name))]
    else:
        pool = _pool_grupo(choice, SCENE_OPTIONS["ropa"][1])
    if not pool:
        return choices
    recent = _RECENT_OUTFITS.setdefault(choice, [])
    name = rng.choice([name for name in pool if name not in recent] or pool)
    recent.append(name)
    del recent[:-max(1, len(pool) * 3 // 4)]
    return {**choices, "ropa": name}


def resolve_alternate(choices, entries, rng):
    """«Traje alternativo N» → la vestimenta N de cada ficha elegida (como vestimenta personalizada).
    Sin trajes cargados en la ficha queda el diseño oficial: nunca una etiqueta vacía que borre la ropa."""
    choice = choices.get("ropa")
    if choice in SCHOOL_BOWS:
        return school_bow(choices, entries)
    if choice not in (*ALTERNATE_OUTFITS, ALTERNATE_RANDOM):
        return choices
    picked = []
    for entry in entries or []:
        outfits = outfit_list(entry)
        if not outfits:
            continue
        if choice == ALTERNATE_RANDOM:
            outfit = rng.choice(outfits)[1]
        else:
            index = ALTERNATE_OUTFITS.index(choice)
            outfit = outfits[min(index, len(outfits) - 1)][1]
        outfit = complete_outfit(outfit, entry)
        picked.append(outfit if props_allowed(choices) else without_props(outfit))
    out = dict(choices)
    out.pop(CUSTOM_KEY, None)
    if picked:
        text = ", ".join(dict.fromkeys(picked))
        if len(text) > OUTFIT_PROMPT_LIMIT:
            text = text[:OUTFIT_PROMPT_LIMIT + 1].rsplit(",", 1)[0][:OUTFIT_PROMPT_LIMIT]
        out.update({"ropa": CUSTOM_OUTFIT, CUSTOM_KEY: text})
    else:
        out["ropa"] = "Diseño oficial"
    return out


TRAJE_OFICIAL = "official_alternate_costume"


def sin_nombre_en_traje_oficial(positive, entry):
    """Con un traje alternativo oficial que la LoRA aprendió, el nombre de Danbooru sobra y estorba: el modelo base lo
    completa con el traje de siempre (los kimonos de Ayame salían con el negro, el uniforme de Kanata con su chaqueta;
    26-12-2026). La cara y el pelo los pone la LoRA con su disparador, que queda."""
    if not entry.get("loras"):
        return positive
    partes = split(positive)
    if TRAJE_OFICIAL not in {to_tag(p) for p in partes}:
        return positive
    nombre = to_tag((split(str(entry.get("identidad") or "")) or [""])[0])
    if not nombre:
        return positive
    # la etiqueta ya cumplió: dejarla traía el «© COVER» de las láminas a casi todas las imágenes (con ella 7 de 8; sin ella 4)
    return ", ".join(p for p in partes if to_tag(p) not in (nombre, TRAJE_OFICIAL) and not to_tag(p).startswith(nombre + "_("))


INDOOR = re.compile(
    r"\b(?:indoors?|interior|inside|room|bedroom|studio|classroom|class|library|caf[eé]|kitchen|bathroom|office|"
    r"hallway|corridor|lockers?|cafeteria|dressing|backstage|attic|museum|theat(?:er|re)|opera|cinema|club|"
    r"restaurant|bakery|shop|store|supermarket|laborator(?:y|ies)|lab|workshop|gym|gymnasium|ballroom|"
    r"cathedral|hotel|cabin|carriage|wagon|train car|bus|subway|metro|airport|hangar|indoor pool|fireplace|"
    r"projection|reading|rehearsal|greenhouse|aquarium|arcade|game center|infirmary|convention|laundromat|mall|karaoke|gondola)\b", re.I)
OUTDOOR = re.compile(
    r"\b(?:outdoors?|sky|skies|clouds?|cloudy|overcast|sun|sunlight|sunrise|sunset|sunshower|dawn|twilight|"
    r"moon|moonlight|crescent|stars?|starry|starlight|comet|eclipse|aurora|rainbow|lightning|storm|thunderstorm|"
    r"rain|drizzle|hail|snow|snowfall|snowy|blizzard|frost|fog|mist|haze|breeze|sandstorm|fireworks?|"
    r"lanterns?|streetlights?|pavement|street|path|trees|leaves|branches|beach|ocean|sea|shore|field|meadow|"
    r"mountain|landscape|fountain|puddle|footprints|meteor|shooting stars|fireflies|pigeons|terrace|rooftop|"
    r"garden|balcony|courtyard|yard|plaza|park)\b", re.I)
# Tomas de grupo: al azar sacaban «1girl» y ponían «multiple girls» con un solo personaje (clones). Se eligen a mano.
GROUP_SHOT = re.compile(r"\b(?:group|multiple (?:girls|boys|people)|[2-9](?:girls|boys)|couple|crowd of friends)\b", re.I)
# Cámara al azar: encuadres que meten un objeto o un lugar propio (el piano de «detrás de un instrumento», la puerta,
# el pasillo, el auto, un arma o los pies delante) o que cortan a la persona (detalle de manos u ojos, entre las piernas).
# Elegidos a mano funcionan; sorteados aparecían en cualquier escena (el piano salía con «Posando para la foto»).
PROP_SHOT = re.compile(r"\b(?:instrument|partly open door|hallway|inside a vehicle|in the foreground|detail of|"
                       r"close-up of eyes|reaction shot|crotch|between her legs)\b", re.I)
# De espaldas: con una pose de foto (mira a cámara) el sorteo no elige planos desde atrás, salvo que la pose mire atrás.
BEHIND_SHOT = re.compile(r"\b(?:from behind|rear|three quarters from behind)\b", re.I)
# «En el suelo» (en cuatro, acostada, sentada) con un fondo al aire libre: no hay piso, la pose va sobre lo que haya
# en ese lugar (pasto, arena, nieve o el suelo). En un interior o sin fondo queda el piso.
SURFACES = ((re.compile(r"\b(?:beach|sand|sandy|desert|dunes?|shore)s?\b", re.I), "sand"),
            (re.compile(r"\b(?:snow|snowy|snowfield|blizzard|glacier)s?\b", re.I), "snow"),
            (re.compile(r"\b(?:grass|grassy|meadow|field|park|garden|forest|lawn|hill|flowers?|picnic|tulips?|woods|orchard|countryside)s?\b", re.I), "grass"))
# Lugares abiertos que OUTDOOR no nombra (cascada, puerto, ruinas, aldea, lago): el suelo de afuera.
OPEN_GROUND = re.compile(r"\b(?:waterfall|schoolyard|port|harbou?r|ruins|city|town|village|lake|pond|festival|roof|"
                         r"canals?|cliff|market|vineyard|mount|volcano|wall of china|islands?|planet|chinatown|"
                         r"hot springs?|onsen|riverside|river|bridge|pier|dock|ship|deck|camp|campsite|farm|running track|stadium)s?\b", re.I)
ON_FLOOR = re.compile(r"\bon (the )?floor\b", re.I)


# Restos de Escena en el positivo: al reusar el prompt de una imagen anterior quedaban escritas la pose, el efecto o
# el lugar de entonces («touching her neck lightly… photoshoot, hand on own neck» con «En cuatro en el suelo»): como
# texto del usuario iban reforzados y le ganaban a lo elegido ahora. Una frase del catálogo (3 palabras o más) que
# no es parte de la escena actual sale, con sus etiquetas de Danbooru, salvo las que la escena actual también trae.
_STALE = {}


def stale_scene_phrases():
    if not _STALE:
        for key, (_, options) in SCENE_OPTIONS.items():
            texts = list(options.values()) + [v for name in options for v in VARIANTS.get(name, ())]
            for text in texts:
                for part in split(text or ""):
                    if len(part.split()) >= 3:
                        _STALE[to_tag(part)] = key
    return _STALE


def drop_stale_scene(positive, current_text, character_text="", choices=None):
    """Quita del positivo las frases de Escena que la escena elegida ahora reemplaza (ver _STALE).

    Solo las del mismo grupo (una pose vieja con otra pose elegida) y, con una pose elegida, el contexto y los efectos de
    entonces. Lo demás lo escribió alguien: «leyendo un libro» o «comiendo un helado» se borraban sin nada elegido en
    Escena, porque el refinador los traduce con las mismas palabras del catálogo (23-12-2026)."""
    elegidos = None if choices is None else {k for k, v in choices.items() if v}
    if elegidos is not None and "pose" in elegidos:
        elegidos |= {"contexto", "efectos", "efecto"}
    stale = stale_scene_phrases()
    keep = {to_tag(part) for part in split(current_text)} | {to_tag(part) for part in split(character_text)}
    keep |= {to_tag(t) for part in split(current_text) for t in split(DANBOORU.get(to_tag(part), "") or "")}
    parts = split(positive)
    old = {to_tag(part) for part in parts if to_tag(part) in stale and to_tag(part) not in keep
           and (elegidos is None or stale[to_tag(part)] in elegidos)}
    if not old:
        return positive
    gone = old | {to_tag(t) for tag in old for t in split(DANBOORU.get(tag, "") or "")} - keep
    return ", ".join(part for part in parts if to_tag(part) not in gone)


def floor_surface(place, tags=()):
    """El suelo de un lugar al aire libre («grass», «sand», «snow», «ground»); vacío si es un interior.

    Las etiquetas del fondo mandan: «indoors» (un salón iluminado con faroles) es piso, «outdoors» es afuera."""
    if not place or "indoors" in tags or (INDOOR.search(place) and "outdoors" not in tags):
        return ""   # «Aula al atardecer» es un interior aunque diga «sunset»
    found = next((surface for pattern, surface in SURFACES if pattern.search(place)), "")
    return found or ("ground" if "outdoors" in tags or OUTDOOR.search(place) or OPEN_GROUND.search(place) else "")


# Lo que sale de la ventana: con un fondo de interior, el clima elegido a mano se ve afuera, no encima de ella.
THROUGH_WINDOW = "seen through a window, window"


def _scene_text(key, name):
    return (SCENE_OPTIONS.get(key, ("", {}))[1].get(name) or "") if name else ""


def indoor_scene(choices):
    """¿El fondo elegido es un interior? (estudio, aula, habitación, cafetería…)."""
    text = _scene_text("fondo", choices.get("fondo"))
    # La puesta de sol o la nieve tras la ventana no convierten un interior en exterior.
    if choices.get("fondo") in FONDOS_CON_ENTORNO and choices["fondo"] not in CUSTOM_STATE["data"].get("fondo", {}):
        if re.search(r"\b(?:indoors|interior)\b", text, re.I):
            return True
    return bool(text and INDOOR.search(text) and not OUTDOOR.search(text))


ESTIRAMIENTOS_CAMA = {
    "Acostada en la cama con las piernas abiertas hacia arriba",
    "Acostada en la cama sosteniendo las piernas elevadas en V",
    "Acostada en la cama con rodillas en V y pies apoyados en el colchón",
}
CAMARAS_CAMA = {"Cuerpo completo desde arriba", "Cuerpo completo en tres cuartos"}
CONTEXTOS_CAMA = {"Descansando", "Día de lluvia en casa", "Mañana tranquila con desayuno", "Navidad en casa"}


def estiramiento_cama(nombre):
    return nombre in ESTIRAMIENTOS_CAMA and _scene_text("pose", nombre) == BASE_OPTIONS["pose"].get(nombre)


def shuffle_once(rng=None):
    """Una selección concreta por categoría, sin opciones que vuelven a sortear."""
    refresh_custom()
    dynamic = set(VARIANTS) | {BIKINI_RANDOM, CANDID, ROUTINE} | set(SCENE_SHOTS)
    pools = {key: [name for name in names if name not in dynamic]
             for key, names in RANDOM_POOL.items()}
    return resolve_random({k: RANDOM_ANY for k, names in pools.items() if names},
                          rng or random, pools=pools)


def resolve_random(choices, rng, *, pools=None):
    """Reemplaza cada «Aleatorio» por una opción concreta, coherente con el fondo.

    El fondo se sortea primero. Si es un interior, lo aleatorio de luz, pose, cámara, clima, efectos y contexto
    deja afuera lo que solo existe al aire libre (cielo, fuegos artificiales, calle, farolitos): con el «Estudio de
    grabación» elegido, «luz de fuegos artificiales» o «iluminar el camino con un farol» arrastraban la imagen a un
    festival nocturno y el estudio no aparecía.
    """
    pools = RANDOM_POOL if pools is None else pools
    choices = moved_camera(choices)
    out = dict(choices)
    if out.get("fondo") == RANDOM_ANY and pools.get("fondo"):
        fondos = pools["fondo"]
        if estiramiento_cama(out.get("pose")):
            fondos = [n for n in fondos if cabe("on bed", _scene_text("fondo", n))] or fondos
        out["fondo"] = rng.choice(fondos)
    # Resolver el grupo antes del clima y la luz para evaluar el lugar concreto una sola vez.
    grupo = out.get("fondo")
    disponibles = SCENE_OPTIONS["fondo"][1]
    if grupo in disponibles and grupo not in CUSTOM_STATE["data"].get("fondo", {}):
        lugares = [n for n in RANDOM_CHOICES.get(grupo, ()) if n in disponibles]
        if lugares:
            if estiramiento_cama(out.get("pose")):
                lugares = [n for n in lugares if cabe("on bed", _scene_text("fondo", n))] or lugares
            out["fondo"] = rng.choice(lugares)
    indoor = indoor_scene(out) or estiramiento_cama(out.get("pose"))
    # La cámara va al final: depende de la pose y el contexto ya sorteados
    for key in sorted(choices, key=lambda k: k == "camara"):
        if key == "fondo" or choices[key] != RANDOM_ANY or not pools.get(key):
            continue
        pool = [name for name in pools[key] if not GROUP_SHOT.search(_scene_text(key, name))] or pools[key]
        if indoor and key != "ropa":
            pool = [name for name in pool if not OUTDOOR.search(_scene_text(key, name))] or pool
        if key == "pose":   # sin «al borde de la cama» en una cafetería
            pool = [name for name in pool if cabe(_scene_text(key, name), _scene_text("fondo", out.get("fondo")))] or pool
        if estiramiento_cama(out.get("pose")) and key in ("camara", "contexto"):
            compatibles = CAMARAS_CAMA if key == "camara" else CONTEXTOS_CAMA
            pool = [n for n in pool if n in compatibles] or pool
        if key == "camara":
            pool = [name for name in pool if not PROP_SHOT.search(_scene_text(key, name))] or pool
            if _faces_camera(out):
                pool = [name for name in pool if not BEHIND_SHOT.search(_scene_text(key, name))] or pool
        out[key] = rng.choice(pool)
    return out


def _faces_camera(choices):
    """¿La pose o el contexto es una pose de foto mirando a cámara (y no «mirando sobre el hombro»)?"""
    for key in ("pose", "contexto"):
        name = str(choices.get(key) or "")
        if name.startswith(PHOTO_POSE) and "looking back" not in _scene_text(key, name):
            return True
    return False


OUTFIT_TAG = re.compile(
    r"(^|_)(?:outfit|costume|dress|skirt|uniform|shirt|blouse|jacket|coat|hoodie|"
    r"sweater|cardigan|vest|cape|cloak|kimono|yukata|hanfu|pants|trousers|jeans|shorts|"
    r"leggings|tights|pantyhose|stockings|socks|shoes|boots|sandals|heels|gloves|hat|beret|"
    r"scarf|necktie|bowtie|bikini|swimsuit|leotard|bra|panties|underwear|lingerie|"
    r"pajamas|nude|topless|bottomless|armor)(_|$)"
)

MAIN_GARMENT = re.compile(
    r"(^|_)(?:outfit|costume|clothes|dress|skirt|uniform|shirt|blouse|jacket|coat|hoodie|sweater|cardigan|"
    r"kimono|yukata|hanfu|pants|trousers|jeans|shorts|bikini|swimsuit|leotard|bra|panties|underwear|lingerie|"
    r"pajamas|nude|naked|topless|bottomless|armor|bodysuit|apron|maid|sportswear|gym_uniform)(_|$)"
)
ACCESSORY = re.compile(r"(^|_)(?:ribbon|bow|belt|chain|headphones|choker|necklace|earrings|bracelet|"
                       r"thighhighs|kneehighs|detached_sleeves|sleeves|headdress|headband|hairband|"
                       r"collar|tie|zettai_ryouiki)(_|$)")
# Utilería y prendas sueltas del traje que una ficha vieja (o una LoRA entrenada antes de 1.6.56) dejó en el
# positivo: con otra vestimenta de Escena se van con la ropa (Ayame seguía con la espada y la cuerda en la playa).
# Calzado: con la cámara pegada a la entrepierna los pies quedan fuera de cuadro.
FOOTWEAR = re.compile(r"(^|_)(?:shoes|footwear|boots|heels|high_heels|sandals|sneakers|loafers|slippers|pumps|"
                      r"geta|zouri|okobo|mary_janes)$")
# Medias que no llegan al muslo: con el encuadre cortado arriba de la rodilla no se ven.
LOWER_LEGWEAR = re.compile(r"(^|_)(?:leg_warmers|socks|kneehighs|loose_socks|ankle_socks|tabi)$")
# Cualquier media o calza que cubra el pie: con ella «barefoot» y las plantas desnudas no van.
LEGWEAR = re.compile(r"(^|_)(?:leg_warmers|socks|kneehighs|loose_socks|ankle_socks|tabi|thighhighs|pantyhose|"
                     r"stockings|tights|legwear|over-kneehighs|fishnets)$")
# Lugares con cama: «En 4 sobre la cama» queda en la cama; en cualquier otro va sobre el suelo del lugar.
BED_PLACE = re.compile(r"bed|futon|hotel_room|love_hotel")
# Posturas escritas en Crear que no son «en cuatro»: lo escrito manda y la pose en la cama sale.
REAR_BED_CLASH = {"standing", "sitting", "walking", "running", "jumping", "kneeling", "squatting", "on_back",
                  "on_stomach", "lying", "seiza", "wariza", "indian_style", "bent_over", "leaning_forward"}
# Encuadres que cortan antes de los pies y los que muestran el cuerpo entero.
CROPPED_SHOT = re.compile(r"close-up|portrait|upper_body|bust|chest-up|waist-up|shoulders-up|medium_shot|"
                          r"cowboy_shot|mid-thigh|knee-up|eye_focus|face_focus|headshot")
WHOLE_SHOT = re.compile(r"full_body|full_length|wide|long_shot|panoramic|establishing")
OUTFIT_PROP = re.compile(r"(^|_)(?:sword|katana|sheath|sheathed|scabbard|weapon|gun|rifle|staff|spear|polearm|shield|"
                         r"rope|shimenawa|mask|zettai_ryouiki|thighhighs|kneehighs|geta|tabi|zouri|okobo|"
                         r"sleeves|obi|sash|japanese_clothes|clothes)(_|$)")
# Restos de traje que no nombran una prenda («fur trim», «asymmetrical legwear», «sleeveless», «white headwear»): con
# otra vestimenta de Escena también se van. En una ficha sin el campo Ropa (Miku Winter Aniversary) el traje entero
# está en el positivo, así que ahí salen además sus moños, cintas y cinturones; los del pelo quedan.
OUTFIT_REMNANT = re.compile(r"(^|_)(?:fur_trim|fur-trimmed|legwear|footwear|headwear|beanie|leg_warmers|miniskirt|"
                            r"thighhigh|off_shoulder|bare_shoulders|sleeveless|graffiti|pom_pom_\(clothes\))(_|$)")
LOOSE_TRIM = re.compile(r"(^|_)(?:bow|ribbon|belt|chain|collar|tie)$")
HAIRSTYLE = re.compile(r"^(?:ponytail|high_ponytail|low_ponytail|side_ponytail|twintails|low_twintails|"
                       r"short_twintails|braid|single_braid|twin_braids|french_braid|hair_bun|double_bun|"
                       r"single_hair_bun|bob_cut|hime_cut|drill_hair|twin_drills|short_hair|medium_hair|"
                       r"long_hair|very_long_hair|absurdly_long_hair|bald|buzz_cut|pixie_cut|messy_hair|"
                       r"straight_hair|wavy_hair|curly_hair|hair_down|hair_up)$")
HAIR_LENGTH = {"short_hair", "medium_hair", "long_hair", "very_long_hair", "absurdly_long_hair"}
HAIR_COLOR = re.compile(r"^(?!multicolored|streaked|gradient|two-tone)[a-z]+_hair$")
EYE_COLOR = re.compile(r"^[a-z]+_eyes$")
EYE_COLORS = {"red", "blue", "green", "yellow", "purple", "pink", "brown", "black", "grey", "white", "orange",
              "aqua", "golden", "amber", "silver"}
HAIR_COLORS = EYE_COLORS | {"blonde", "light_brown", "light_blue", "dark_blue", "light_purple"}
# Lo que la gente escribe y no es una etiqueta → la etiqueta de Danbooru que quería decir.
CORRECTIONS = {
    "pony_tail": "ponytail", "pony_tails": "ponytail", "twin_tails": "twintails", "twintail": "twintails",
    "pig_tails": "twintails", "pigtails": "twintails", "showed_panty": "pantyshot", "showing_panty": "pantyshot",
    "showing_panties": "pantyshot", "panty_shot": "pantyshot", "panty": "panties", "pantie": "panties",
    "without_pantyhose": "bare_legs", "no_pantyhose": "bare_legs", "no_stockings": "bare_legs",
    "without_stockings": "bare_legs", "no_shoes": "barefoot", "without_shoes": "barefoot",
    "no_bra": "no_bra", "without_bra": "no_bra", "naked": "nude", "big_breast": "large_breasts",
    "big_breasts": "large_breasts", "huge_breast": "huge_breasts", "small_breast": "small_breasts",
    "blond_hair": "blonde_hair", "golden_hair": "blonde_hair", "gray_hair": "grey_hair", "gray_eyes": "grey_eyes",
    "smiling": "smile", "blushing": "blush", "crying": "crying", "sit": "sitting", "stand": "standing",
    "legs_extended": "outstretched_legs", "skirt_hitched_up": "skirt_lift", "lifting_skirt": "skirt_lift",
    "hand_on_hips": "hands_on_own_hips", "hands_on_hips": "hands_on_own_hips", "school_girl": "school_uniform",
    "swim_suit": "swimsuit", "bunny_girl": "playboy_bunny", "thigh_highs": "thighhighs", "thigh_high": "thighhighs",
    "knee_highs": "kneehighs", "pantyhoses": "pantyhose", "bikini_swimsuit": "bikini", "eye_closed": "closed_eyes",
    "eyes_close": "closed_eyes", "close_eyes": "closed_eyes", "open_mouth_smile": "open_mouth, smile",
}


def correct(text):
    """Corrige las etiquetas mal escritas del prompt (respeta pesos y mayúsculas de las demás)."""
    out = []
    for part in split(text):
        key = to_tag(part)
        fixed = CORRECTIONS.get(key)
        if fixed and fixed != key and "(" not in part:
            out.append(fixed.replace("_", " "))
        else:
            out.append(part)
    return ", ".join(out)


def _hair_kind(tag):
    if tag in HAIR_LENGTH:
        return "largo"
    if HAIRSTYLE.match(tag):
        return "peinado"
    if HAIR_COLOR.match(tag) and tag[:-5] in HAIR_COLORS:
        return "color_pelo"
    if EYE_COLOR.match(tag) and tag[:-5] in EYE_COLORS:
        return "color_ojos"
    return None


CHARACTER_COUNT = re.compile(r"(?:\d\+?(?:girls?|boys?|others?)|multiple_(?:girls|boys|others)|solo|solo_focus)")
GROUP_POSES = {
    "Vals en pareja", "Espalda con espalda", "Besándose", "Abrazadas", "Caminando de la mano con su pareja",
    "Chocando los cinco", "Selfie en grupo", "Brindando con vasos", "Susurrándose al oído",
    "Tomadas del brazo caminando", "Apoyadas hombro con hombro", "Formación de equipo heroica", "Cariñosas",
}


def moved_camera(choices):
    """Un pedido guardado con un encuadre que pasó de Cámara a Contexto: va a Contexto (si estaba libre)."""
    if not isinstance(choices, dict) or not isinstance(choices.get("camara"), str) or choices.get("camara") not in MOVED_CAMERA \
            or choices["camara"] in CUSTOM_STATE["data"].get("camara", {}):
        return choices
    out = dict(choices, camara="")
    if not out.get("contexto"):
        out["contexto"] = choices["camara"]
    return out


def valid_scene(choices):
    refresh_custom()
    choices = moved_camera(choices)
    if not isinstance(choices, dict) or choices.keys() - (SCENE_OPTIONS.keys() | {CUSTOM_KEY}):
        return False
    custom = choices.get(CUSTOM_KEY, "")
    return (isinstance(custom, str) and len(custom) <= OUTFIT_PROMPT_LIMIT
            and (not custom or choices.get("ropa") == CUSTOM_OUTFIT)
            and all(isinstance(value, str) and (not value or value == RANDOM_ANY or value in SCENE_OPTIONS[key][1])
                    for key, value in choices.items() if key != CUSTOM_KEY))


PHOTO_POSE = "Posando para la foto"


def scene_tags(choices, rng=None, routine=(), figure=(), *, outfit_rng=None):
    if not valid_scene(choices):
        raise ValueError("Opción de escena inválida.")
    choices = moved_camera(choices)
    tags = {}
    # Con la misma semilla, sortear otra prenda no debe cambiar la pose ni la cámara.
    scene_rng = rng
    for key, (_, options) in SCENE_OPTIONS.items():
        rng = outfit_rng if key == "ropa" and outfit_rng is not None else scene_rng
        mine = CUSTOM_STATE["data"].get(key, {})  # lo editado o agregado por el usuario se usa tal cual
        choice = choices.get(key)
        if not choice:
            continue
        if key == "contexto" and str(choice).startswith(PHOTO_POSE):
            if str(choices.get("pose") or "").startswith(PHOTO_POSE) or choices.get("pose") in BED_OPTIONS:
                continue  # la pose elegida ya define la postura de la toma
        if choice == RANDOM_ANY:
            if rng is None or not RANDOM_POOL[key]:
                continue        # vista previa: se sortea al generar
            choice = rng.choice(RANDOM_POOL[key])
        if key == "ropa" and (choice in ORIGINAL_OUTFITS or choice in (*ALTERNATE_OUTFITS, ALTERNATE_RANDOM)):
            continue  # la ropa de la ficha queda tal cual: no hay etiqueta que la nombre
        if choice == CUSTOM_OUTFIT:
            tags[key] = choices.get(CUSTOM_KEY, "").strip() or options[choice]
        else:
            pool = _pool_grupo(choice, options) if choice not in mine else []
            name = rng.choice(pool) if rng is not None and pool else choice
            tags[key] = (rng.choice(bikini_designs(figure)) if rng is not None and name == BIKINI_RANDOM and name not in mine
                         else rng.choice(VARIANTS[name]) if rng is not None and name in VARIANTS and name not in mine
                         else candid_moment(rng, routine) if rng is not None and name == CANDID and name not in mine
                         else routine_moment(rng, routine) if rng is not None and name == ROUTINE and name not in mine
                         else options[name])
        # Las escenas de baño conservan su prompt personalizado como base para la toma sorteada.
        if rng is not None and key == "fondo" and choice in SCENE_SHOTS:
            tags[key] = f"{tags[key]}, {rng.choice(SCENE_SHOTS[choice])}"
    return tags


def scene_prompt(positive, choices):
    return ", ".join(part for part in (positive.strip(), *scene_tags(choices).values()) if part)


ORDER_WEIGHT = 1.15
TURBO_SCENE_WEIGHT = 1.3  # Turbo (CFG 1): el negativo no actúa, la Cámara y la Expresión elegidas van más fuertes
SEASON_WORD = re.compile(r"\b(spring|summer|autumn|fall|winter)\b")


# Luz y contraste: reforzadas o apiladas queman la imagen (saturación y blancos reventados), sobre todo en Anima
# Turbo, donde el negativo no actúa. No reciben el refuerzo del orden; en Turbo, el contraste extremo se saca.
LIGHT_TAGS = {"dynamic_lighting", "dramatic_lighting", "rim_lighting", "backlighting", "light_rays", "sidelighting",
              "high_contrast", "chiaroscuro", "sunbeam", "god_rays", "lens_flare", "bloom", "glowing", "spotlight"}
TURBO_BURN = {"high_contrast", "chiaroscuro", "lens_flare", "bloom"}


def weighted(part, weight=ORDER_WEIGHT):
    """Refuerza una etiqueta (no toca las que ya tienen peso, las frases largas ni la luz)."""
    text = part.strip()
    if not text or text.startswith(("(", "[", "<")) or len(text.split()) > 6 or to_tag(text) in LIGHT_TAGS:
        return text
    return f"({text}:{weight})"


# La traducción de un traje puede agregar una acción (p. ej. flamenca → dancing).
# Son etiquetas completas: «standing collar» y «running shoes» siguen siendo prendas.
OUTFIT_ACTIONS = REAR_BED_CLASH | LYING | ALL_FOURS | {
    "dancing", "belly_dancing", "posing", "lying_down", "crouching", "spinning", "twirling", "sprinting",
    "arms_up", "arms_crossed", "hands_on_hips", "hand_on_hip", "legs_crossed", "crossed_legs",
    "legs_together", "legs_apart", "arms_at_sides", "arms_behind_back", "dynamic_pose",
}


SWIMWEAR = re.compile(r"(?:^|_)(?:bikini|swimsuit|swimwear|swim_suit|monokini|tankini)(?:_|$)")


def scene_parts_in_order(selected, *, prioritize_pose=False):
    """Adelanta la postura sin relegar la ropa al final de una pose larga."""
    if prioritize_pose and (selected.get("pose") or selected.get("camara")):
        # El ángulo quedaba detrás de todos los detalles del traje y del fondo.
        pose = split(selected.get("pose", ""))
        first = [weighted(part, OUTFIT_OVERRIDE_WEIGHT) for part in pose[:4]]
        details = [weighted(p, TURBO_SCENE_WEIGHT) if to_tag(p) in OUTFIT_ACTIONS else p for p in pose[4:8]]
        rest = [p for k, v in selected.items() if k not in ("pose", "camara", "ropa") for p in split(v)]
        return list(dict.fromkeys(first + split(selected.get("camara", "")) + details
                                  + split(selected.get("ropa", "")) + pose[8:] + rest))
    if not selected.get("pose"):
        return [part for value in selected.values() for part in split(value)]
    pose = split(selected["pose"])
    first = [weighted(part, OUTFIT_OVERRIDE_WEIGHT) for part in pose[:4]]
    rest = [part for key, value in selected.items() if key not in ("pose", "ropa") for part in split(value)]
    return list(dict.fromkeys(first + split(selected.get("ropa", "")) + pose[4:] + rest))


def arrange(parts, character_text, scene_parts):
    """Orden final, como lo esperan los modelos entrenados con Danbooru:
    cantidad y edad → quién es (nombre, serie, pelo, ojos de la ficha) → escena (reforzada) →
    lo que escribió el usuario (reforzado) → ropa y accesorios de la ficha.

    El nombre del personaje al final (después de 30 o 40 etiquetas) casi no pesa: salía cualquiera.
    """
    character = {to_tag(part) for part in split(character_text)} if character_text else set()
    count, identity, user, outfit = [], [], [], []
    seen = {to_tag(part) for part in scene_parts}
    for part in parts:
        key = to_tag(part)
        if key in seen:
            continue  # repetida (dos fichas con el mismo tag, o el usuario la escribió de nuevo)
        seen.add(key)
        if CHARACTER_COUNT.fullmatch(key) or key in AGE_ANCHORS:
            count.append(part)   # cantidad y ancla de edad: zona de sujeto, al principio
        elif character and key not in character:
            user.append(weighted(part, 1.1))
        elif OUTFIT_TAG.search(key) or MAIN_GARMENT.search(key) or ACCESSORY.search(key):
            outfit.append(part)
        else:
            identity.append(part)
    # el ancla de edad que trae la escena («adult» de «Bañándose») va con la del sujeto, al principio
    anchors = [weighted(part) for part in scene_parts if to_tag(part) in AGE_ANCHORS]
    scene = [weighted(part) for part in scene_parts if to_tag(part) not in AGE_ANCHORS]
    return [*count, *anchors, *identity, *scene, *user, *outfit]


def phrases_to_tags(positive, character_text=""):
    """A cada frase escrita en Crear (4 palabras o más) se le suman sus etiquetas de Danbooru justo detrás.
    Illustrious/NoobAI no entienden frases; Anima sí, y la frase queda."""
    character = {to_tag(part) for part in split(character_text)}
    out = []
    for part in split(positive):
        out.append(part)
        if to_tag(part) not in character and len(part.split()) >= 4 and not part.startswith(("(", "[", "<")):
            out.extend(tag.replace("_", " ") for tag in to_phrase_tags(part))
    return ", ".join(dict.fromkeys(out))


def _viewpoint(phrase, tags):
    """«camera» como punto de vista («camera centered on the crotch») hacía que Anima dibujara una cámara de fotos:
    pasa a «view» / «viewer». Si la opción pide una cámara de verdad («holding camera») la frase queda igual."""
    if tag_set_of(tags) & CAMERA_OBJECT:
        return phrase
    for pattern, repl in VIEWPOINT_WORDS:
        phrase = pattern.sub(repl, phrase)
    return phrase


def tag_set_of(text):
    return {to_tag(part) for part in split(text or "")}


def to_danbooru(value, family="anima"):
    """Frase del catálogo → etiquetas reales de Danbooru.

    Anima entiende frases: recibe la frase y además las etiquetas. Illustrious/NoobAI no entienden frases:
    reciben solo las etiquetas (la frase queda únicamente si no hay ninguna traducción)."""
    out = []
    for part in split(value):
        tags = DANBOORU.get(to_tag(part))
        if tags is None:
            out.append(part)  # ya es una etiqueta de Danbooru
            continue
        if family == "anima" or not tags:
            out.append(_viewpoint(part, tags))
        out.extend(split(tags))
    return ", ".join({to_tag(part): part for part in reversed(out)}[key] for key in dict.fromkeys(map(to_tag, out)))


# Lo que se contradice entre sí: con «alta» escrita a mano sale el «petite» de la ficha
FIGURAS_OPUESTAS = (({"petite", "short"}, {"tall", "tall_female"}),
                    ({"slender", "skinny", "slim"}, {"plump", "curvy"}))


def respetar_figuras(positive, negative, identidades, a_mano=()):
    """Restituye las proporciones junto al identificador propio, sin vetar las de otro personaje.
    a_mano: las etiquetas de cuerpo que escribió el usuario; quedan donde y con el peso que estaban y, con un solo
    personaje, le ganan a las de la ficha que las contradicen."""
    if not identidades:
        return positive, negative
    originales = [split(texto) for texto in identidades]
    etiquetas = [{to_tag(t) for t in grupo} for grupo in originales]
    a_mano = {to_tag(t) for t in a_mano if FIGURE_TAG.fullmatch(to_tag(t))}
    vencidas = set()
    if len(identidades) == 1:
        if a_mano & set(BREAST_SIZES):
            vencidas |= set(BREAST_SIZES)
        for unas, otras in FIGURAS_OPUESTAS:
            vencidas |= (otras if a_mano & unas else set()) | (unas if a_mano & otras else set())
    partes = [t for t in split(positive) if not FIGURE_TAG.fullmatch(to_tag(t)) or to_tag(t) in a_mano]
    escritas = {to_tag(t) for t in partes} & a_mano
    permitidas = set(a_mano)
    for i, grupo in enumerate(originales):
        figura = {to_tag(t): t for t in grupo if FIGURE_TAG.fullmatch(to_tag(t))
                  and to_tag(t) not in escritas and to_tag(t) not in vencidas - a_mano}
        if not figura:
            continue
        permitidas.update(figura)
        propias = etiquetas[i].difference(*(otras for j, otras in enumerate(etiquetas) if j != i))
        ancla = next((to_tag(t) for t in grupo if to_tag(t) in propias and to_tag(t) not in figura
                      and any(to_tag(x) == to_tag(t) for x in partes)), None)
        donde = next((j + 1 for j, t in enumerate(partes) if to_tag(t) == ancla), len(partes))
        partes[donde:donde] = figura.values()
    negativos = [t for t in split(negative) if to_tag(t) not in permitidas]
    return ", ".join(partes), ", ".join(negativos)


def condition_scene(positive, negative, choices, seed, original_outfit="", character_text="", fichas=None,
                    family="anima", original_outfit_negative="", lora_bias=(), guidance=None, baked_outfit=False, hand_solved=False,
                    routine=(), asked_tags=None, figura_a_mano=()):
    """Escena y lo escrito en Crear mandan sobre la ficha, al pie de la letra.

    - Lo que el usuario escribió (todo lo que no viene de la ficha) nunca se quita y va reforzado.
    - Si escribió ropa, la ropa de la ficha sale; si escribió una pose, expresión, lugar, etc. de las
      categorías de Escena, salen las de la ficha de esa misma categoría.
    - Ningún tag pedido (escena o texto) queda anulado por el negativo de la ficha.

    asked_tags: un set que se llena con las etiquetas que pidió la Escena ya sorteada, para los pasos que siguen.
    figura_a_mano: las etiquetas de cuerpo escritas en Crear, que le ganan a las de la ficha.
    """
    positive = correct(positive)
    positive = phrases_to_tags(positive, character_text)  # Anima entiende frases, pero las etiquetas además
    # sirven para sacar lo de la ficha que contradice lo pedido («standing» si pediste «sitting on a bench»).
    foreign = foreign_character_tags(positive, fichas, character_text)
    if foreign:  # un personaje anterior pegado no puede pasar como «escrito por el usuario»
        positive = ", ".join(part for part in split(positive) if to_tag(part) not in foreign)
    rng = random.Random(seed)
    choices = resolve_random(choices, rng)
    # «Bikini (aleatorio)» sortea según la figura de la ficha (pecho, menuda): lo que le queda a cada personaje
    figure = {to_tag(part) for part in split(character_text) if FIGURE_TAG.match(to_tag(part))}
    outfit_rng = random.Random(seed) if choices.get("pose") and choices.get("ropa") else None
    raw = scene_tags(choices, rng, routine, figure, outfit_rng=outfit_rng)
    if character_text:
        raw = {k: ", ".join(t for t in split(v) if not FIGURE_TAG.fullmatch(to_tag(t)))
               for k, v in raw.items()}
    current = ", ".join(raw.values())
    positive = drop_stale_scene(positive, f"{current}, {to_danbooru(current, family)}", character_text, choices)
    pose_name = choices.get("pose")
    rear_bed_barefoot = False
    rear_bed = pose_name in BED_OPTIONS and pose_name not in CUSTOM_STATE["data"].get("pose", {})
    bed_angle = None
    if rear_bed:
        for view, tags in BED_VIEWS.values():
            if raw["pose"].endswith(", " + view):
                raw["pose"] = raw["pose"].removesuffix(", " + view)
                bed_angle = (view, tags)
                break
    selected = {key: value if (key, choices.get(key)) in VERBATIM else to_danbooru(value, family) for key, value in raw.items()}
    # En las tomas fotográficas la frase mezcla postura, gesto y expresión.
    # Si otro selector define uno de ellos, conservar los demás como etiquetas.
    for key in ("pose", "contexto"):
        if key not in selected:
            continue
        photo = str(choices.get(key, "")).startswith(PHOTO_POSE)
        if not photo and not (key == "pose" and pose_name == "Acostada..."):
            continue
        if choices.get(key) in CUSTOM_STATE["data"].get(key, {}):
            continue
        omit = set()
        if selected.get("expresion"):
            omit.update(DEFAULT_EXPRESSIONS)
            if any(GAZE_TAG.match(t) for t in tag_set_of(selected["expresion"])):
                omit.update(t for t in tag_set_of(selected[key]) if GAZE_TAG.match(t))
        if key == "contexto" and selected.get("pose"):
            omit.update(REAR_BED_CLASH | ALL_FOURS | LYING)
        if selected.get("luz"):
            omit.add("soft_lighting")
        if omit & tag_set_of(selected[key]):
            parts = split(selected[key])
            for phrase in split(raw[key]):
                translated = DANBOORU.get(to_tag(phrase), "")
                if tag_set_of(translated) & omit:
                    omit.add(to_tag(_viewpoint(phrase, translated)))
            selected[key] = ", ".join(t for t in parts if to_tag(t) not in omit)
    en_cama = estiramiento_cama(pose_name)
    if en_cama and "fondo" in selected and choices.get("fondo") not in CUSTOM_STATE["data"].get("fondo", {}):
        lugar_cama = raw.get("fondo", "")
        if not cabe("on bed", lugar_cama) and floor_surface(lugar_cama) and not indoor_scene(choices):
            selected["fondo"] = "bedroom, view through a panoramic window of " + selected["fondo"]
    if "clima" in selected and (indoor_scene(choices) or en_cama) and OUTDOOR.search(_scene_text("clima", choices.get("clima"))):
        selected["clima"] = f"{selected['clima']}, {THROUGH_WINDOW}"
    if "clima" in selected and "ropa" in selected:
        # La estación del Clima manda sobre la de la vestimenta: «winter» del uniforme de invierno con «Verano»
        # dibujaba nieve por la ventana. La prenda queda («school uniform, long sleeves»), la estación sale.
        wanted = SEASON_WORD.findall(_scene_text("clima", choices.get("clima")).lower())
        if wanted:
            def off_season(part):  # «winter coat» con «Verano» → «coat»: sale la palabra, la prenda queda
                if not set(SEASON_WORD.findall(part.lower())) - set(wanted):
                    return part
                return re.sub(r"\s{2,}", " ", SEASON_WORD.sub("", part)).replace("( ", "(").strip()
            selected["ropa"] = ", ".join(kept for kept in map(off_season, split(selected["ropa"]))
                                         if kept and to_tag(kept) not in {"", "uniform"})

    def tag_set(text):
        return {to_tag(part) for part in split(text)}

    # el fondo ya sorteado (grupo, variante o editado por el usuario), con sus etiquetas de Danbooru
    surface = floor_surface(raw.get("fondo", ""), tag_set(to_danbooru(raw.get("fondo", ""), "illustrious")))
    if surface:
        for key in ("pose", "contexto"):
            if key in selected and (key, choices.get(key)) not in VERBATIM:
                selected[key] = ON_FLOOR.sub(lambda m: f"on {m.group(1) or ''}{surface}", selected[key])
    character = tag_set(character_text) if character_text else set()
    written = {tag for tag in tag_set(positive) if character and tag not in character}
    user = {tag for tag in written if tag not in AGE_ANCHORS and not CHARACTER_COUNT.fullmatch(tag)}
    for (key, name), roles in VERBATIM_ROLES.items():  # «Masturbing»: la Pose, Cámara, etc. elegida le gana
        if choices.get(key) != name or key not in selected:
            continue
        gone = set()
        for role, phrases in roles.items():
            if role == "personas":
                beaten = choices.get("pose") in GROUP_POSES or any(CHARACTER_COUNT.fullmatch(tag) and tag != "1girl"
                                                                     for tag in written)
            else:
                # lo escrito cuenta para una sola categoría: un ángulo es de Cámara, «sitting» de Pose, «smile» de
                # Expresión, aunque algún lugar o pose los traiga (prioridad: cámara, expresión, pose, luz, fondo)
                first = WRITTEN_ROLE_ORDER[:WRITTEN_ROLE_ORDER.index(role)] if role in WRITTEN_ROLE_ORDER else ()
                others = set().union(*(OPTION_TAGS.get(other, set()) for other in first))
                own = (OPTION_TAGS.get(role, set()) | (ANGLES if role == "camara" else set())) - others
                if role != "camara":
                    own -= ANGLES | VERTICAL_ANGLES
                beaten = role in selected or bool(own & user)
            if beaten:
                gone |= {to_tag(phrase) for phrase in phrases}
        selected[key] = ", ".join(part for part in split(selected[key]) if to_tag(part) not in gone)
    # En el estiramiento la postura de manos es un valor por defecto, no una orden contra lo escrito.
    if en_cama and "pose" in selected:
        gesto = re.compile(r"(?:^|_)(?:hands?|arms?|palms?|holding|waving|reaching|manos?|brazos?)(?:_|$)")
        if any(gesto.search(t) for t in user | tag_set(selected.get("contexto", ""))):
            defaults = {"arms_at_sides", "both_hands_resting_flat_on_the_mattress_beside_the_body", "palms_down",
                        "hands_on_own_thighs", "hands_on_own_knees", "elbows_bent", "holding",
                        "each_hand_supporting_the_same_side_thigh_just_above_the_knee",
                        "each_hand_holding_the_same_side_knee"}
            selected["pose"] = ", ".join(t for t in split(selected["pose"]) if to_tag(t) not in defaults)
    if rear_bed and user & REAR_BED_CLASH:
        # Escribiste otra postura en Crear («sitting», «standing»…): manda lo escrito y la pose en cuatro sale.
        rear_bed = False
        selected.pop("pose", None)
    if rear_bed and "contexto" in selected:
        incompatible = LYING | {"standing", "sitting", "walking", "running", "jumping", "twisted_torso",
                                "arched_back", "on_back", "on_stomach", "straight-on", "from_side"}
        if tag_set(selected["contexto"]) & incompatible:
            del selected["contexto"]
    camera = tag_set(selected["camara"]) if "camara" in selected else set()
    lying = bool(LYING & ({tag for key in ("pose", "contexto") for tag in tag_set(selected.get(key, ""))} | user))
    # «Cámara a ras del suelo» sí va con alguien acostado: la toma ya es a la altura del cuerpo.
    if (lying and "worm's_eye_view" in camera and not camera & user
            and "ras del suelo" not in str(choices.get("camara", ""))):
        posed = {tag for key in ("pose", "contexto") for tag in tag_set(selected.get(key, ""))} | user
        face_up = not posed & (ON_STOMACH | {"on_side", "fetal_position"})
        view = (LYING_VIEW if family != "anima"
                else (LYING_STOMACH_CROTCH_VIEW_ANIMA if "crotch_focus" in camera else LYING_STOMACH_VIEW_ANIMA)
                if posed & ON_STOMACH and not posed & ON_BACK
                else LYING_CROTCH_VIEW_ANIMA if face_up and "crotch_focus" in camera
                else LYING_VIEW_ANIMA)
        selected["camara"] = view
        camera = tag_set(view)
    posed = {tag for key in ("pose", "contexto") for tag in tag_set(selected.get(key, ""))} | user
    if (not lying and posed & ALL_FOURS and "worm's_eye_view" in camera and not camera & user
            and "ras del suelo" not in str(choices.get("camara", ""))):
        view = ALL_FOURS_CROTCH_VIEW if "crotch_focus" in camera else ALL_FOURS_VIEW
        selected["camara"] = view
        camera = tag_set(view)
    if rear_bed:
        # La cámara manual sustituye a la variante. La orientación trasera define esta pose.
        frame = ["(from behind:1.55)"]
        if family == "anima":
            frame.append("rear view from the foot of the bed showing her back and the soles of her feet")
        if "worm's_eye_view" in camera or "extremo" in str(choices.get("camara", "")).lower():
            selected["camara"] = "from above" if "from_above" in camera else "low angle"
        if camera:
            compatible = {"from_above", "from_below", "high_angle", "low_angle", "dutch_angle",
                          "wide_shot", "upper_body", "full_body", "cowboy_shot", "close-up", "portrait"}
            frame.extend(part for part in split(selected["camara"]) if to_tag(part) in compatible)
        elif bed_angle:
            view, tags = bed_angle
            if family == "anima":
                frame.append(view)
            frame.extend(split(tags))
        framing = tag_set(", ".join(frame))
        fixed_size = framing & {"close-up", "portrait", "upper_body", "cowboy_shot", "full_body", "wide_shot"}
        if not framing & VERTICAL_ANGLES and not fixed_size:
            frame.append("(from below:1.15)")
            if family == "anima":
                frame.append("viewpoint just above the mattress looking gently upward")
        if not fixed_size:
            # La toma pedida (21-12-2026): baja desde los pies de la cama, las plantas descalzas grandes en primer
            # plano y el cuerpo entero hasta la cabeza. El «cowboy shot» cortaba en las rodillas y perdía los pies.
            if family == "anima":
                low = "" if framing & VERTICAL_ANGLES else "low "
                frame.append(f"{low}viewpoint close behind her feet with the soles of her bare feet large in the "
                             "foreground and her whole body visible up to her head")
            frame.extend(("full body", "(soles:1.2)", "(foreshortening:1.1)", "(ass focus:1.1)"))
        gaze = tag_set(selected.get("expresion", "")) | user
        if not any(GAZE_TAG.match(t) for t in gaze):
            frame.append("(looking back:1.2)")
        selected["camara"] = ", ".join(frame)
        camera = tag_set(selected["camara"])
        pose_parts = []
        if family == "anima":
            pose_parts.append("facing away from the viewer on hands and knees toward the pillows")
        for part in split(selected["pose"]):
            tag = to_tag(part)
            if tag in {"full_body", "looking_slightly_sideways_with_her_head_and_eyes", "looking_to_the_side", "soles"}:
                continue
            pose_parts.append("(all fours:1.4)" if tag == "all_fours" else part)
        selected["pose"] = ", ".join(pose_parts)
        # La toma de los pies (21-12-2026) se adapta a la Escena y a lo escrito en Crear: con calzado elegido no hay
        # plantas a la vista, con medias no está descalza y fuera de un lugar con cama va sobre el suelo del lugar.
        chosen = tag_set(selected.get("ropa", "")) | user
        outfit = chosen if "ropa" in selected else chosen | tag_set(character_text) | tag_set(original_outfit)
        shod = any(FOOTWEAR.search(tag) for tag in chosen)
        covered = shod or any(LEGWEAR.search(tag) for tag in outfit)
        place = tag_set(to_danbooru(raw.get("fondo", ""), "illustrious")) if "fondo" in selected else set()
        off_bed = bool(place) and not any(BED_PLACE.search(tag) for tag in place | {to_tag(raw.get("fondo", ""))})
        ground = surface or "the floor"

        def adapt(text):
            out = []
            for part in split(text):
                tag = to_tag(part)
                if (covered and tag == "barefoot") or (shod and tag == "soles") or (off_bed and tag == "on_bed"):
                    continue
                if covered:
                    part = part.replace("soles of her bare feet", "soles of her feet")
                if shod:
                    part = (part.replace("with the soles of her feet large in the foreground and", "with her feet in "
                                         "the foreground and").replace("the soles of her feet", "her feet"))
                if off_bed:
                    part = (part.replace("on hands and knees on the bed", f"on hands and knees on {ground}")
                            .replace(" toward the pillows", "").replace("from the foot of the bed", "from behind her feet")
                            .replace("level with the mattress", "level with the ground")
                            .replace("just above the mattress", "just above the ground")
                            .replace("showing the entire bed", "showing the whole place")
                            .replace("along the bed", "along her body"))
                out.append(part)
            return ", ".join(out)
        selected["pose"] = adapt(selected["pose"])
        selected["camara"] = adapt(selected["camara"])
        if any(GAZE_TAG.match(tag) for tag in gaze):  # la mirada de Expresión o de Crear manda sobre la de la pose
            selected["pose"] = ", ".join(part for part in split(selected["pose"])
                                         if not GAZE_TAG.match(to_tag(part)) and "looking" not in to_tag(part))
        camera = tag_set(selected["camara"])
        if not shod:  # descalza en la cama: el calzado de la ficha que no escribiste sale
            rear_bed_barefoot = True
    if camera & ({"from_side", "profile", "from_behind", "pov", "straight-on"} | ALL_FOURS_TAGS):
        # La toma de lado / de frente elegida en Cámara manda sobre el «from behind» de la pose («En 4 sobre la
        # cama»), y lo que la cámara ya trae no se repite en la pose.
        for key in [key for key in selected if key not in ("camara", "fondo")]:
            selected[key] = ", ".join(part for part in split(selected[key])
                                      if to_tag(part) not in camera and to_tag(part) != "from_behind")
    if camera & VERTICAL_ANGLES:
        for key in [key for key in selected if key not in ("camara", "fondo")]:  # el fondo cede por sus roles
            selected[key] = ", ".join(part for part in split(selected[key]) if to_tag(part) not in VERTICAL_ANGLES)
    if "worm's_eye_view" in camera:
        # cámara en el piso mirando hacia arriba: el personaje no mira a cámara. Sin mirada en la Expresión /
        # Pose mira al frente; si la Expresión mira hacia abajo (que desde el piso es mirar a la cámara) pasa a
        # mirar a un costado. Solo mira a cámara si la Expresión lo dice («… al espectador») o lo escribiste.
        # La Expresión elegida con mirada baja («Sonrisa nostálgica con mirada baja») se respeta tal cual.
        if not any(to_tag(tag).startswith("looking_down") for tag in user):
            for key in [key for key in selected if key not in ("camara", "expresion")]:
                parts = [NADIR_LOOK_DOWN if to_tag(part).startswith("looking_down") else part for part in split(selected[key])]
                selected[key] = ", ".join(dict.fromkeys(parts))
        gazes = {tag for key, value in selected.items() if key != "camara" for tag in tag_set(value)} | user
        if not any(GAZE_TAG.match(tag) for tag in gazes):
            selected["camara"] = f"{selected['camara']}, {NADIR_GAZE}"
            gazes.add(to_tag(NADIR_GAZE))
        # Mirada baja elegida en la Expresión: se dibuja tal cual, sin la cabeza atrás ni el negativo que la tapan.
        nadir_away = not gazes & {"looking_at_viewer", "eye_contact"} and not any(
            tag.startswith("looking_down") for tag in tag_set(selected.get("expresion", "")))
    mirror_shot = False
    if "worm's_eye_view" in camera and choices.get("fondo"):
        # Cámara en el piso mirando hacia arriba: el espejo del fondo («Salón de prácticas de baile», que pide que
        # el reflejo repita la pose) no entra en la toma, y el modelo lo resolvía dibujando una segunda chica
        # entera mientras la de adelante quedaba en piernas cortadas. Sale todo lo que habla de espejo o reflejo.
        mirrored = [part for part in split(selected.get("fondo", "")) if MIRROR.search(part)]
        if mirrored:
            selected["fondo"] = ", ".join(part for part in split(selected["fondo"]) if part not in mirrored)
            mirror_shot = True
        place = _scene_text("fondo", choices.get("fondo"))
        backdrop = UPWARD_BACKDROP[0] if indoor_scene(choices) else UPWARD_BACKDROP[1] if OUTDOOR.search(place) else ""
        if backdrop and backdrop not in tag_set(selected.get("fondo", "")):
            selected["camara"] = f"{selected['camara']}, {backdrop}"
    if "worm's_eye_view" not in camera:
        nadir_away = False
    if "sin espejos" in str(choices.get("fondo", "")):
        mirror_shot = True  # el salón de baile sin espejos: espejo y reflejo al negativo
    if lying and guidance is not None and guidance <= 1:
        for key in [key for key in ("pose", "contexto") if key in selected]:
            selected[key] = ", ".join(f"({part.replace('_', ' ')}:{TURBO_POSE_WEIGHT})"
                                      if "(" not in part and to_tag(part) in TURBO_POSE else part
                                      for part in split(selected[key]))
    skirtless_shot = False
    skirt_keys = [key for key, value in selected.items() if key != "ropa" and {"upskirt", "skirt"} & tag_set(value)]
    if skirt_keys:
        # La ropa interior escrita («panties» para la toma bajo la falda) va debajo del traje: no dice que no haya
        # falda. Antes contaba como la prenda de abajo, la falda iba al negativo y salía partida (Setsuna).
        garments = {tag for tag in user if _garment(tag) and not UNDERWEAR_SHOWN.search(tag)}
        if garments:
            outfit = garments
        elif "ropa" in selected and choices.get("ropa") not in ORIGINAL_OUTFITS:
            outfit = tag_set(selected["ropa"])
        else:
            outfit = tag_set(original_outfit)
        # Solo una prenda de abajo sin falda (pantalón, short, bodysuit…) dice que no hay falda: una «Ropa» con
        # accesorios sueltos («headset, headphones») o solo la parte de arriba no la quitaba de la toma y la falda
        # iba al negativo, así que el modelo inventaba otro traje.
        known = {tag for tag in outfit if not UNKNOWN_OUTFIT.match(tag) and NO_SKIRT.search(tag)}
        if known and not any(SKIRTED.search(tag) for tag in outfit):
            skirtless_shot = True
            for key in skirt_keys:
                kept = [part for part in split(selected[key]) if "skirt" not in to_tag(part)]
                if key == "camara" and "upskirt" in camera and any(SHORTS.search(tag) for tag in outfit):
                    kept.insert(0, "upshorts")
                if kept:
                    selected[key] = ", ".join(kept)
                elif key == "camara":
                    selected[key] = "from below"
                else:
                    del selected[key]
    if "upskirt" in camera and not skirtless_shot and not lying and "camara" in selected:
        # Bajo la falda, «upskirt» solo dejaba la entrepierna en sombra (Yuki): sin nombrar la ropa interior el
        # modelo no la dibuja. Salvo que la ropa interior ya venga escrita o elegida (o «no panties» / desnudo).
        chosen = user | {tag for key, value in selected.items() for tag in tag_set(value)} | tag_set(original_outfit)
        if not any(UNDERWEAR_SHOWN.search(tag) for tag in chosen):
            selected["camara"] = f"{selected['camara']}, {', '.join(PANTYSHOT)}"
    if "from_directly_below" in camera and "luz" in selected:
        # «dynamic lighting» con la toma extrema dibuja líneas de velocidad y de impacto (Setsuna); la luz
        # cinematográfica da el mismo contraste sin ese efecto de manga.
        selected["luz"] = re.sub(r"dynamic lighting", "cinematic lighting", selected["luz"], flags=re.I)
    if "fondo" in raw:  # la pose / expresión elegida o escrita le gana a la acción del fondo («posando», «cantando»)
        posed = "pose" in selected or bool(OPTION_TAGS["pose"] & user)
        faced = "expresion" in selected or bool(OPTION_TAGS["expresion"] & user)
        # una pose que ya trae su ángulo («Con espada en alto» → from above) también manda sobre el de la toma
        angled = bool(ANGLES & {tag for key, value in selected.items() if key != "fondo" for tag in tag_set(value)})
        chosen = {"pose": posed, "expresion": faced,
                  "camara": "camara" in selected or angled or bool(OPTION_TAGS["camara"] & user),
                  "luz": "luz" in selected or bool(OPTION_TAGS["luz"] & user)}
        # Turbo recortaba la pose acostada sorteando un plano de pie para la ducha.
        shower_floor_pose = (choices.get("fondo") == "Bañándose" and lying and posed
                             and family == "anima" and guidance is not None and guidance <= 1)
        default_floor_view = shower_floor_pose and not chosen["camara"]
        drop, kept = set(), set()
        for phrase in split(raw["fondo"]):
            role = SCENE_PART_ROLES.get(phrase)
            phrase_tags = {to_tag(t) for t in split(DANBOORU.get(to_tag(phrase), ""))}
            if role:  # la frase entera es pose / cámara / expresión: cede completa ante la elegida
                if chosen[role] or (role == "camara" and default_floor_view):
                    drop |= phrase_tags | {to_tag(phrase)}
                continue
            action = SCENE_ACTIONS.get(phrase, set())
            gone = action if posed else action & OPTION_TAGS["expresion"] if faced else set()
            if gone:  # sale la acción (y su frase en Anima); los objetos —micrófono, headset— se quedan
                drop |= gone | {to_tag(phrase)}
            kept |= phrase_tags - gone
        drop -= kept  # lo que también trae el lugar («in bathtub», «partially submerged») no se va con la toma
        if drop:
            selected["fondo"] = ", ".join(part for part in split(selected["fondo"]) if to_tag(part) not in drop)
        if shower_floor_pose:
            floor_pose = "(lying fully horizontal on the tiled shower floor:1.6)"
            selected["pose"] = ", ".join(filter(None, (selected.get("pose"), floor_pose)))
        if default_floor_view:
            floor_view = "(full body:1.45), (from directly above:1.45)"
            selected["camara"] = floor_view
    # Una prenda escrita cambia el traje (un accesorio suelto no). Pero si ya es del traje de la ficha («skirt» con
    # su falda de dos tonos) o Escena pide «Diseño oficial» / «Uniforme original», se suma al traje y no lo quita.
    user_garments = {_garment(tag) for tag in user} - {None}
    official = choices.get("ropa") in ORIGINAL_OUTFITS and not user_garments & UNDRESSED
    user_outfit = bool(user_garments) and not official and not user_garments <= {_garment(tag) for tag in tag_set(original_outfit)}
    if user_outfit and hand_solved:
        # puente/a_mano ya sacó de la ficha lo que la prenda reemplaza: «una campera» o «pantalones» no se llevan el resto
        worn = {lugar(tag) for tag in user}
        user_outfit = "entero" in worn or {"arriba", "abajo"} <= worn or bool(user_garments & UNDRESSED)
    undress = "fondo" in selected and "nude" in tag_set(selected["fondo"])  # «Bañándose»: sin ropa por defecto
    undress_scene = undress
    if undress and (choices.get("ropa") or user_outfit):
        # «completely nude, no towel, no covering» es para la ducha sin ropa elegida: con una toalla, una sábana o
        # una prenda a medio sacar se contradicen con lo que pediste
        selected["fondo"] = ", ".join(part for part in split(selected["fondo"]) if to_tag(part) not in FULLY_NUDE)
    if undress and (choices.get("ropa") or user_outfit) and not NUDE_OUTFIT.search(_scene_text("ropa", choices.get("ropa"))):
        # con una vestimenta elegida o escrita (o «Diseño oficial»): desnuda con esa prenda mojada a medio sacar
        selected["fondo"] = f"{selected['fondo']}, partially undressed, wet clothes, {rng.choice(HALF_OFF)}"
        undress = False
    if selected.get("pose") and selected.get("ropa"):
        # Antes de calcular lo pedido: la acción del traje tampoco debe quedar protegida
        # frente al negativo ni reaparecer en las etapas posteriores.
        garments = [part for part in split(selected["ropa"]) if to_tag(part) not in OUTFIT_ACTIONS]
        if garments:
            selected["ropa"] = ", ".join(garments)
        else:
            del selected["ropa"]
    required = {tag for value in selected.values() for tag in tag_set(value)}
    asked = required | written
    # Desnudo elegido en «Vestimenta» («Desnuda totalmente») sin «Bañándose»: la misma anti-censura. Con CFG 1 y
    # «shy» el modelo se tapaba la entrepierna con la mano o le ponía encima una cinta del traje (Miku MM2025).
    if "ropa" in selected and NUDE_OUTFIT.search(selected["ropa"]):
        undress_scene = True
    keys = {key for key in selected if key != "ropa"}
    keys |= {key for key, tags in OPTION_TAGS.items() if key != "ropa" and tags & user}
    replaced = set().union(*(OPTION_TAGS[key] for key in keys)) - asked - AGE_ANCHORS
    replace_outfit = ("ropa" in selected and choices["ropa"] not in ORIGINAL_OUTFITS) or user_outfit or undress
    original = tag_set(original_outfit) - asked if replace_outfit else set()
    user_hair = {_hair_kind(tag) for tag in user} - {None}
    restyled = readorned = False
    if choices.get("ropa") == CUSTOM_OUTFIT or choices.get("ropa") in ADDED_OUTFITS:
        # el traje que trae su peinado (Moona, pelo corto con el blazer) le gana al largo y al peinado de la ficha
        outfit_hair = tag_set(selected.get("ropa", ""))
        user_hair |= {_hair_kind(tag) for tag in outfit_hair} & {"largo", "peinado"}
        # con el pelo corto del traje, las coletas de la ficha lo volvían a alargar (Nene de jiangshi, 24-12-2026)
        restyled = bool(outfit_hair & SHORT_HAIR) or any(TIED_HAIR.search(tag) for tag in outfit_hair)
        # y si trae sus propios adornos de pelo, los del peinado de siempre no van encima
        readorned = restyled and bool(outfit_hair & HAIR_ADORNS)
    user_tied = any(TIED_HAIR.search(tag) for tag in user)
    if user_tied and "hair_down" in required:  # escribiste un peinado atado: le gana al pelo suelto de la escena
        for key in selected:
            selected[key] = ", ".join(part for part in split(selected[key]) if to_tag(part) != "hair_down")
        required.discard("hair_down")
    hair_down = "hair_down" in required
    gaze_away = (bool(required & GAZE_AWAY) or nadir_away) and not {to_tag(tag) for tag in GAZE_NEGATIVE} & asked
    has_count = any(CHARACTER_COUNT.fullmatch(tag) for tag in asked)
    group_pose = choices.get("pose") in GROUP_POSES
    props = props_allowed(choices)
    dropped_props = []
    base = []
    bath_body = {}
    if choices.get("fondo", "").split(":", 1)[0] in SCENE_SHOTS:
        # Las proporciones y marcas de la ficha tienen prioridad sobre el recorte por vestimenta.
        for part in (*split(character_text), *split(positive)):
            tag = to_tag(part)
            if bath_body_trait(tag):
                bath_body.setdefault(tag, part)
    for part in split(positive):
        tag = to_tag(part)
        if tag in bath_body:
            bath_body[tag] = part
            continue
        if tag in required:
            continue  # va con la escena, reforzado
        if tag not in written:  # solo se recorta lo que vino de la ficha
            if tag in original or (tag in replaced and not CHARACTER_COUNT.fullmatch(tag)):
                continue
            if replace_outfit and EVENT_OUTFIT.search(tag):
                continue
            if replace_outfit and (OUTFIT_TAG.search(tag) or (OUTFIT_PROP.search(tag) and "hair" not in tag))                     and "(" not in tag:
                continue
            if replace_outfit and "hair" not in tag and (
                    OUTFIT_REMNANT.search(tag) or (not original_outfit.strip() and LOOSE_TRIM.search(tag))):
                continue
            if _hair_kind(tag) in user_hair or (restyled and TIED_HAIR.search(tag)) or (
                    readorned and tag in HAIR_ADORNS):
                continue  # el usuario pidió otro peinado / color: el de la ficha sale
            if gaze_away and tag in {"looking_at_viewer", "eye_contact"}:
                continue  # mira hacia otro lado: nada de mirar a cámara
            if hair_down and (TIED_HAIR.search(tag) or tag in HAIR_TIES):
                continue  # bañándose: pelo mojado y suelto, sin la coleta / moño / trenzas de la ficha
            if (has_count and CHARACTER_COUNT.fullmatch(tag) and tag not in asked) or (group_pose and tag in {"solo", "solo_focus"}):
                continue
            if not props and character and HELD_PROP.search(tag):
                dropped_props.append(tag)
                continue  # su martillo / katana / varita: solo con «Desprevenida» o «Rutina»
        base.append(part)
    # «pony tail» pedido tiene que ganarle a «ponytail» del negativo de la ficha: se compara sin _ ni espacios.
    loose = {tag.replace("_", "") for tag in asked}
    if "nude" in asked:  # desnudo pedido: el «nsfw» / «nude» del negativo de la ficha lo anulaba
        loose |= {"nsfw", "explicit", "nudity", "naked", "completelynude"}
    # Con otra vestimenta, el negativo de la ropa de la ficha («school uniform», «sneakers»…) peleaba con lo pedido.
    if replace_outfit:
        loose |= {to_tag(part).replace("_", "") for part in split(original_outfit_negative)}
    negative_tags = [part for part in split(negative) if to_tag(part).replace("_", "") not in loose]
    # No imponer un entorno al estudio, los fondos planos ni las ediciones locales.
    fondo = choices.get("fondo")
    if fondo in FONDOS_CON_ENTORNO and fondo not in CUSTOM_STATE["data"].get("fondo", {}):
        have = {to_tag(tag) for tag in negative_tags} | asked
        negative_tags += [tag for tag in ("patterned background", "simple background", "abstract background")
                          if to_tag(tag) not in have]
    if dropped_props and not any(HELD_PROP.search(tag) for tag in asked):  # con una espada pedida, «weapon» no va
        have = {to_tag(tag) for tag in negative_tags}
        negative_tags += [tag.replace("_", " ") for tag in dict.fromkeys(dropped_props) if tag not in have]
    if undress_scene:  # «Bañándose»: nada de censura, también con la prenda a medio sacar
        wanted = UNCENSORED_NEGATIVE + (NUDE_NEGATIVE if "completely_nude" in asked else ())
        negative_tags = [tag for tag in negative_tags if to_tag(tag) not in {"uncensored", "explicit", "nipples", "pussy"}]
        negative_tags += [tag for tag in wanted if to_tag(tag) not in {*map(to_tag, negative_tags), *asked}]
    if nadir_away:  # va antes que GAZE_NEGATIVE: desde el piso la mirada a cámara se rechaza con más peso
        negative_tags += [tag for tag in NADIR_NEGATIVE if to_tag(tag) not in {*map(to_tag, negative_tags), *asked}]
    if mirror_shot:
        negative_tags += [tag for tag in MIRROR_NEGATIVE if to_tag(tag) not in {*map(to_tag, negative_tags), *asked}]
    if gaze_away:
        negative_tags += [tag for tag in GAZE_NEGATIVE if to_tag(tag) not in {*map(to_tag, negative_tags), *asked}]
    if rear_bed:
        mismatches = ("arched back", "twisted torso", "front view", "facing viewer", "straight-on")
        have = asked | {to_tag(part) for part in negative_tags}
        negative_tags += [part for part in mismatches if to_tag(part) not in have]
    if "camara" in selected and not asked & CAMERA_OBJECT:
        negative_tags += [tag for tag in CAMERA_NEGATIVE if to_tag(tag) not in map(to_tag, negative_tags)]
    if lying:
        negative_tags += [tag for tag in LYING_NEGATIVE if to_tag(tag) not in {*map(to_tag, negative_tags), *asked}]
        facing = (ON_BACK_NEGATIVE if asked & ON_BACK and not asked & ON_STOMACH
                  else ON_STOMACH_NEGATIVE if asked & ON_STOMACH and not asked & ON_BACK else ())
        negative_tags += [tag for tag in facing if to_tag(tag) not in {*map(to_tag, negative_tags), *asked}]
    if lora_bias and ("fondo" in selected or "contexto" in selected):
        negative_tags += [f"({tag}:{SPRITE_WEIGHT})" for tag in lora_bias
                          if to_tag(tag) not in {*map(to_tag, negative_tags), *asked}]
    if en_cama and "each foot directly beneath its knee" in selected.get("pose", ""):
        have = {to_tag(tag) for tag in negative_tags} | asked
        negative_tags += [tag for tag in ("legs up", "raised feet", "knees together", "feet together", "crossed legs", "crossed ankles", "knees drawn to chest", "straight legs", "one knee up", "uneven knees")
                          if to_tag(tag) not in have]
    if en_cama and tag_set(selected.get("pose", "")) & {"hands_on_own_thighs", "arms_at_sides"}:
        have = {to_tag(tag) for tag in negative_tags} | asked
        avoid = ["holding feet", "grabbing ankles", "hands on shins"]
        if "arms_at_sides" in tag_set(selected["pose"]):
            avoid.extend(["hands on knees", "hands on thighs"])
            if "each foot directly beneath its knee" in selected["pose"]:
                avoid.extend(["peace sign", "victory sign", "double v", "v fingers"])
        negative_tags += [tag for tag in avoid
                          if to_tag(tag) not in have]
    for key, name in choices.items():  # negativo propio de la opción elegida («Masturbing»), tal cual
        if (key, name) in OPTION_NEGATIVE:
            have = {to_tag(tag) for tag in negative_tags}
            negative_tags += [tag for tag in split(OPTION_NEGATIVE[key, name]) if to_tag(tag) not in have]
    if skirtless_shot:
        negative_tags += [tag for tag in SKIRT_NEGATIVE if to_tag(tag) not in {*map(to_tag, negative_tags), *asked}]
    if hair_down:
        negative_tags += [tag for tag in TIED_NEGATIVE if to_tag(tag) not in {*map(to_tag, negative_tags), *asked}]
    if bath_body:
        for tag, part in bath_body.items():
            explicit_weight = re.fullmatch(r"\(.*:\s*(-?\d+(?:\.\d+)?)\)", part)
            base.append(part if explicit_weight and float(explicit_weight[1]) >= BATH_BODY_WEIGHT
                        else f"({tag.replace('_', ' ')}:{BATH_BODY_WEIGHT})")
    if undress_scene:  # desnudo de «Bañándose»: cuerpo adulto y anatomía correcta, también con la prenda a medio sacar
        negative_tags += [tag for tag in ADULT_NEGATIVE + ANATOMY_NEGATIVE if to_tag(tag) not in {*map(to_tag, negative_tags), *asked}]
        base = [f"({to_tag(part).replace('_', ' ')}:{BODY_WEIGHT})"
                if "(" not in part and BODY_TAG.search(to_tag(part)) and not to_tag(part).endswith("_hair") else part
                for part in base]
    if bath_body:
        negative_tags = [part for part in negative_tags if to_tag(part) not in bath_body]
        sizes = bath_body.keys() & set(BREAST_SIZES)
        if len(sizes) == 1:
            have = {to_tag(part) for part in negative_tags} | asked | sizes
            negative_tags += [tag.replace("_", " ") for tag in BREAST_SIZES if tag not in have]
    if replace_outfit and character_text:
        figure = {to_tag(part) for part in base if FIGURE_TAG.match(to_tag(part))}
        base = [f"({to_tag(part).replace('_', ' ')}:{FIGURE_WEIGHT})"
                if "(" not in part and to_tag(part) in figure and to_tag(part) not in written else part for part in base]
        if figure & SMALL_FIGURE and "adult" in {to_tag(part) for part in base}:
            # Reforzar la figura menuda aniñaba la cara: el ancla de edad va más fuerte que la figura.
            base = [f"(adult:{ADULT_WEIGHT}), (mature female:{FIGURE_WEIGHT})" if to_tag(part) == "adult" else part
                    for part in base]
            negative_tags += [tag for tag in ("child", "loli") if tag not in {to_tag(t) for t in negative_tags}]
        sizes = [BREAST_SIZES.index(tag) for tag in figure if tag in BREAST_SIZES]
        if sizes:
            have = {to_tag(tag) for tag in negative_tags} | asked
            negative_tags += [tag.replace("_", " ") for i, tag in enumerate(BREAST_SIZES)
                              if all(abs(i - size) >= 2 for size in sizes) and tag not in have]
    if "ropa" in selected and replace_outfit and character_text and (baked_outfit or not original_outfit.strip()):
        outfit_tags = tag_set(selected["ropa"])
        boosted = [f"({to_tag(part).replace('_', ' ')}:{OUTFIT_OVERRIDE_WEIGHT})"
                   if not part.startswith(("(", "[", "<")) and len(part.split()) <= 6 else part
                   for part in split(selected["ropa"])]
        if (guidance is not None and guidance <= 1 and es_gala(choices.get("ropa"))
                and any(OWN_NECK.search(to_tag(part)) for part in split(original_outfit))
                and not any(NECK_PIECE.search(tag) for tag in asked | outfit_tags)):
            boosted.append(f"({GALA_NECK}:{OUTFIT_OVERRIDE_WEIGHT})")
        if "completely_nude" in outfit_tags:
            boosted += [f"({tag}:{BODY_WEIGHT})" for tag in NUDE_BODY if to_tag(tag) not in asked]
            have = {to_tag(tag) for tag in negative_tags} | asked
            negative_tags += [tag for tag in NUDE_CLOTHES_NEGATIVE if to_tag(tag) not in have]
        selected["ropa"] = ", ".join(boosted)
    if guidance is not None and guidance <= 1:
        # Sin negativo que la sostenga, la mirada a cámara de la ficha / LoRA le ganaba a «Mirando hacia adelante»
        # y el ángulo del LoRA a «0° · Frontal».
        for key in [key for key in ("camara", "expresion") if key in selected]:
            selected[key] = ", ".join(weighted(part, TURBO_SCENE_WEIGHT) for part in split(selected[key]))
    swim = family == "anima" and any(SWIMWEAR.search(t) for t in tag_set(selected.get("ropa", "")))
    short_dress = family == "anima" and "short_dress" in tag_set(selected.get("ropa", ""))
    acostada = (family == "anima" and pose_name == "Acostada..."
                and pose_name not in CUSTOM_STATE["data"].get("pose", {}))
    prioritize_pose = swim or short_dress or acostada
    if (acostada
            and {"on_back", "knees_up", "legs_apart"} <= tag_set(selected.get("pose", ""))):
        posture = split(selected["pose"])
        if "ropa" in selected and guidance is not None and guidance <= 1:
            selected["ropa"] = selected["ropa"].replace(f":{OUTFIT_OVERRIDE_WEIGHT})", ":1.15)")
        surface = "mattress" if not choices.get("fondo") or "bed" in selected.get("fondo", "") else "surface"
        posture[4:4] = ["lying flat on her back with both knees bent equally and spaced apart",
                        "(knees apart:1.4)", "(spread legs:1.35)", "(thighs angled symmetrically outward:1.35)",
                        "knees pointing outward to opposite sides",
                        "each foot directly beneath its knee", f"both feet planted flat on the {surface}"]
        if not selected.get("camara") and not user & OPTION_TAGS["camara"]:
            selected["camara"] = ("(full body:1.35), wide shot, from above, entire figure visible from head to toes, "
                                  "head at top of frame and feet at bottom of frame")
        selected["pose"] = ", ".join(posture)
    scene_parts = scene_parts_in_order(selected, prioritize_pose=prioritize_pose)
    if guidance is not None and guidance <= 1:
        # Turbo: sin contraste extremo y la luz sin pesos (con dos LoRA juntas la imagen salía quemada). Si la opción
        # elegida es solo eso («Destellos de lente»), queda: sacarla dejaba la elección sin ningún efecto.
        whole = set().union(*(tags for value in selected.values() if (tags := tag_set(value)) <= TURBO_BURN))
        scene_parts = [to_tag(part).replace("_", " ") if to_tag(part) in LIGHT_TAGS else part
                       for part in scene_parts if to_tag(part) not in TURBO_BURN - whole]
    if undress_scene:
        have = {to_tag(part) for part in scene_parts}
        scene_parts += [tag for tag in UNCENSORED_POSITIVE if tag not in have]
    if any(WORMS_EYE.search(part) for part in scene_parts):
        negative_tags += [tag for tag in WORMS_EYE_NEGATIVE if to_tag(tag) not in {*map(to_tag, negative_tags), *asked}]
        if family == "anima":
            scene_parts = list(dict.fromkeys(WORMS_EYE.sub(WORMS_EYE_ANIMA, part) for part in scene_parts))
    if (stride := STRIDE & {to_tag(part) for part in scene_parts}) and not lying and (
            "crotch_focus" in camera or "from_directly_below" in camera
            or any(WORMS_EYE.search(part) for part in scene_parts)):
        # «Caminando» con la cámara pegada al piso o a la entrepierna: el modelo dibujaba las piernas quietas y
        # rectas, parada. Las piernas van en un paso normal (una adelante, sin levantarla) y «standing» al negativo.
        scene_parts = [f"({to_tag(part).replace('_', ' ')}:1.4)" if to_tag(part) in stride else part
                       for part in scene_parts]
        have = {to_tag(part) for part in scene_parts}
        scene_parts += [tag for tag in STRIDE_LEGS if to_tag(tag) not in have]
        negative_tags += [tag for tag in STRIDE_NEGATIVE if to_tag(tag) not in {*map(to_tag, negative_tags), *asked}]
    if "crotch_focus" in camera and not lying:
        # «90° · Contrapicado extremo» de pie: la cámara va pegada a la entrepierna y los pies quedan fuera de cuadro.
        # Con el calzado de la ficha («blue shoes, high heels» de Lucky Orb) el modelo metía los pies en la toma y
        # estiraba las piernas hasta deformarlas. Sale el calzado que no escribiste.
        base = [part for part in base if to_tag(part) in written or not FOOTWEAR.search(to_tag(part))]
        scene_parts = [part for part in scene_parts if to_tag(part) in written or not FOOTWEAR.search(to_tag(part))]
        if "feet_out_of_frame" not in {to_tag(part) for part in scene_parts}:
            scene_parts.append("feet out of frame")
    elif any(CROPPED_SHOT.search(tag) for tag in camera) and not any(WHOLE_SHOT.search(tag) for tag in camera):
        # Primer plano, retrato, busto, plano medio o americano: los pies quedan fuera de cuadro. El calzado y las
        # polainas de la ficha («mary janes, white leg warmers» de Miku Lucky Bon Bon) obligaban al cuerpo entero y
        # «Primer plano de ojos» salía de pies a cabeza. Sale lo que no escribiste.
        def kept(part):
            tag = to_tag(part)
            return tag in written or not (FOOTWEAR.search(tag) or LOWER_LEGWEAR.search(tag))
        base = [part for part in base if kept(part)]
        scene_parts = [part for part in scene_parts if kept(part)]
    if rear_bed_barefoot:
        base = [part for part in base if to_tag(part) in written or not FOOTWEAR.search(to_tag(part))]
        scene_parts = [part for part in scene_parts if to_tag(part) in written or not FOOTWEAR.search(to_tag(part))]
    if nadir_away and not lying:
        # Cámara justo debajo: «looking ahead» / «gazing ahead» ponían la cara de frente al lente (Anima Turbo, con
        # cfg 1, no usa el negativo). Mirar al frente a lo lejos, visto desde abajo, es la cabeza atrás y la mirada
        # hacia arriba y a un costado.
        kept = []
        for part in scene_parts:
            tag = to_tag(part)
            if tag in {"looking_ahead", "looking_straight_ahead"} or tag in NADIR_AWAY_TAGS:
                continue
            if "gazing" in tag and "ahead" in tag:
                # Sin tocar el peso: «(caught off guard gazing …:1.3)» quedaba con el paréntesis abierto.
                part = re.sub(r"\s*gazing\b[^:()]*", "", part).strip(" ,")
                if not to_tag(part):
                    part = "caught off guard"
            kept.append(part)
        scene_parts = list(dict.fromkeys(kept + list(NADIR_AWAY)))
    if asked_tags is not None:
        asked_tags |= {to_tag(part) for part in scene_parts}
    if not selected and not character_text:
        return positive, ", ".join(negative_tags)
    parts = arrange(base, character_text, scene_parts)
    if hair_down:
        parts = _loose_hair(parts)
    return respetar_figuras(", ".join(parts), ", ".join(negative_tags),
                            [character_text] if character_text else [], figura_a_mano)


def _loose_hair(parts):
    """«hair down» y «wet hair» de la escena van justo detrás del pelo de la ficha, con más peso."""
    loose = [f"({to_tag(part).replace('_', ' ')}:{LOOSE_HAIR[to_tag(part)]})" for part in parts
             if to_tag(part) in LOOSE_HAIR]
    rest = [part for part in parts if to_tag(part) not in LOOSE_HAIR]
    hair = [index for index, part in enumerate(rest) if to_tag(part).endswith("_hair") or HAIRSTYLE.match(to_tag(part))]
    at = hair[0] + 1 if hair else next((i for i, part in enumerate(rest) if to_tag(part) not in AGE_ANCHORS
                                        and not CHARACTER_COUNT.fullmatch(to_tag(part))), len(rest))
    while at < len(rest) and (to_tag(rest[at]).endswith("_hair") or HAIRSTYLE.match(to_tag(rest[at]))):
        at += 1
    return rest[:at] + loose + rest[at:]


UNDRESSED = {"nude", "naked", "topless", "bottomless"}


def _garment(tag):
    """Qué prenda principal nombra la etiqueta («two-tone_skirt» → «skirt»), o None."""
    found = MAIN_GARMENT.search(tag)
    return found.group(0).strip("_") if found else None


def _clothing(tag):
    return bool(OUTFIT_TAG.search(tag) or MAIN_GARMENT.search(tag) or ACCESSORY.search(tag))


# Por categoría: qué etiquetas de la ficha reemplaza una elección de Escena. Una pose o cámara que
# nombra una prenda («skirt flaring out») no le quita la falda a la ficha: eso solo lo hace «ropa».
def bath_body_trait(tag):
    return bool((BODY_TAG.search(tag) or FIGURE_TAG.fullmatch(tag))
                and not _clothing(tag)
                and not TIED_HAIR.search(tag) and tag not in HAIR_TIES
                and tag not in OPTION_TAGS["pose"]
                and not re.search(r"(?:^|_)(?:hair|ornament|fake)(?:_|$)", tag))


def _option_tags(key, options):
    tags = {tag for value in options.values() for part in split(to_danbooru(value))
            if (tag := to_tag(part)) and (key == "ropa" or not _clothing(tag))}
    if key == "expresion":
        tags |= DEFAULT_EXPRESSIONS
    if key == "pose":
        tags.add("posing")  # «posando» de la ficha o del estudio de fotografía es pose
    return tags


# La expresión por defecto de la ficha (la que trae una LoRA entrenada: «light_smile, closed_mouth») también la
# reemplaza la expresión elegida en Escena; si no, la «Riendo» o la «Enojada» peleaban con la boca cerrada fija.
DEFAULT_EXPRESSIONS = {
    "light_smile", "closed_mouth", "smile", "grin", "smirk", "smug", "teeth", "upper_teeth_only", "parted_lips",
    "open_mouth", ":d", ":3", ":o", ";d", "happy", "expressionless", "light_blush", "blush", "fang_out", ":p",
}
OPTION_TAGS = {key: _option_tags(key, options) for key, (_, options) in SCENE_OPTIONS.items()}

# La acción de un fondo (lo que ella hace en el lugar: «sitting», «posing», «singing»): una pose elegida la
# reemplaza, y una expresión también cuando la acción ocupa la cara («singing»). El lugar y los objetos quedan.
SCENE_ACTIONS = {part: {tag for tag in (to_tag(t) for t in split(DANBOORU.get(to_tag(part), "")))
                        if re.match(r"[a-z]+ing(?:_|$)", tag)}  # verbos: sitting, singing, holding_tray…
                 for value in CATALOG["fondo"][1].values() for part in split(value)[1:]
                 if re.match(r"[a-z]+ing\b", part)}


def _ficha_tags(entry):
    return {to_tag(part) for key in ("positivo", "ropa", "danbooru") for part in split(entry.get(key, ""))} - {""}


def _ficha_names(entry, shared):
    """Lo que nombra al personaje: los tags del principio de su ficha (antes del ancla de edad) que no
    comparte con otras fichas — «hatsune_miku», «udagawa_ako», el disparador de su LoRA."""
    title = entry.get("nombre", "")
    called = {to_tag(title), *name_guesses(title)} - {""}
    names = []
    for index, part in enumerate(split(entry.get("positivo", ""))):
        tag = to_tag(part)
        if tag in AGE_ANCHORS or index >= 5:
            break
        if tag and not CHARACTER_COUNT.fullmatch(tag) and (shared.get(tag, 0) == 1 or tag in called):
            names.append(tag)
    return set(names)


# Rasgos de identidad (pelo, ojos, pupilas, cuerpo): al cambiar de personaje no pasan al nuevo.
TRAIT = re.compile(r"\b(hair|hairs|eyes|eye|pupils|ahoge|bangs|sidelocks|intakes|twintails|ponytail|braid|braids"
                   r"|drills|hair bun|double bun|skin|ears|tail|horns|halo|freckles|mole|eyelashes|eyebrows|fang|fangs"
                   r"|heterochromia|breasts)\b")
NOT_TRAIT = re.compile(r"\b(closed|open|contact|covering|rolling|hand|hands|playing|adjusting|floating|blowing|flowing"
                       r"|holding|grabbing|pulling|tucking|looking|wet|wiping|rubbing|glowing|tears|touching|own|grab"
                       r"|wink|shading|focus|lift|lifted|out|press|pressed|squeeze|rest|resting|between|on)\b")
TRAIT_COLOR = re.compile(r"^(?:(?:light|dark|platinum|pale)\s)?(black|white|blonde|brown|red|blue|green|pink|purple|orange"
                         r"|grey|gray|silver|aqua|yellow|lavender|violet|teal|cyan|golden|gold)\s(hair|eyes)$")


def is_trait(tag):
    """Pelo, ojos, pupilas o cuerpo del personaje («star-shaped pupils», «blue hair», «hair intakes»).
    No cuenta lo que es gesto o expresión («closed eyes», «hand in own hair»)."""
    tag = to_tag(tag).replace("_", " ")
    return bool(TRAIT.search(tag)) and not NOT_TRAIT.search(tag)


def clashing_colors(positive, character_text):
    """Color de pelo u ojos que contradice a la ficha elegida: un resto de otro personaje («blue hair» con
    una ficha de pelo rosa). La ficha manda en la identidad; si la ficha no tiene color de pelo, no se toca."""
    keep = {to_tag(part) for part in split(character_text)}
    has = {match.group(2) for tag in keep if (match := TRAIT_COLOR.match(tag.replace("_", " ")))}
    out = set()
    for part in split(positive):
        tag = to_tag(part)
        match = TRAIT_COLOR.match(tag.replace("_", " "))
        if match and match.group(2) in has and tag not in keep:
            out.add(tag)
    return out


def foreign_character_tags(positive, fichas, character_text):
    """Tags de un personaje NO elegido que quedaron pegados en el prompt (de una ficha anterior,
    de «usar ajustes» de otra imagen o de un prompt guardado).

    Una ficha cuenta como «pegada» si su nombre está en el prompt o si está más de la mitad de su texto.
    De esa ficha se sacan nombre, serie, pelo, ojos y ropa; nunca lo que también tiene la ficha elegida
    ni lo general (poses, expresiones, lugares, luz, cantidad, edad).
    """
    if not fichas or not character_text:
        return set()
    present = {to_tag(part) for part in split(positive)}
    keep = {to_tag(part) for part in split(character_text)}
    generic = set().union(*(tags for key, tags in OPTION_TAGS.items() if key != "ropa")) | AGE_ANCHORS
    sets = [(entry, _ficha_tags(entry)) for entry in fichas]
    shared = {}
    for _, tags in sets:
        for tag in tags:
            shared[tag] = shared.get(tag, 0) + 1
    foreign = set()
    for entry, tags in sets:
        own = tags - keep
        if not own or not (own & present):
            continue
        specific = {tag for tag in own if tag not in generic and not CHARACTER_COUNT.fullmatch(tag)}
        names = _ficha_names(entry, shared) - keep
        stuck = names & present or (len(specific) >= 4 and len(specific & present) * 2 > len(specific))
        if stuck:
            foreign |= specific & present
    # Rasgo que es sello de otra ficha (está en una o dos fichas, ninguna elegida): «star in eye» de Suisei.
    signature = {tag for tag in present - keep if is_trait(tag) and 0 < shared.get(tag, 0) <= 2}
    return foreign | signature | clashing_colors(positive, character_text)


# Opciones de Escena del usuario: editar, agregar y eliminar. Se guardan en la carpeta de datos
# (escena_personal.json), no en el código, así una actualización no las pisa.
# Formato: {categoría: {nombre: texto en inglés | None}}; None = opción del catálogo eliminada.
BASE_OPTIONS = {key: dict(options) for key, (_, options) in SCENE_OPTIONS.items()}
LOCKED_OPTIONS = {CUSTOM_OUTFIT, *ORIGINAL_OUTFITS, *ALTERNATE_OUTFITS, ALTERNATE_RANDOM}
RESERVED_NAMES = {"sin seleccion", "sin selección", "aleatorio", RANDOM_ANY.casefold()}
NAME_LIMIT = 80
TEXT_LIMIT = 600
CUSTOM_STATE = {"path": None, "stamp": None, "data": {}, "phrases": set()}
_custom_lock = threading.RLock()
# Trajes sumados con «Agregar un traje»: quedan fijos en Vestimenta, como los del catálogo (sin ✎; si se eliminan,
# «Restaurar» los devuelve). Van en su archivo, al lado de escena_personal.json: {nombre: texto en inglés}.
CATALOG_OUTFITS = dict(BASE_OPTIONS["ropa"])
ADDED_OUTFITS = {}
ADDED_FILE = "vestimenta_agregada.json"


def _set_added(outfits):
    kept = {name.strip(): text.strip()[:TEXT_LIMIT] for name, text in outfits.items()
            if isinstance(name, str) and name.strip() and name not in LOCKED_OPTIONS
            and isinstance(text, str) and text.strip()}
    ADDED_OUTFITS.clear()
    ADDED_OUTFITS.update(kept)
    BASE_OPTIONS["ropa"] = {**CATALOG_OUTFITS, **kept}


def _read_added(path):
    """Si el archivo falta no hay ninguno; si no se puede leer quedan los que ya estaban."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        return
    if isinstance(data, dict):
        _set_added(data)


def _clean_custom(data):
    out = {}
    if not isinstance(data, dict):
        return out
    for key, changes in data.items():
        if key not in BASE_OPTIONS or not isinstance(changes, dict):
            continue
        kept = {}
        for name, text in changes.items():
            if not isinstance(name, str) or not name.strip() or name in LOCKED_OPTIONS:
                continue
            if text is None and name in BASE_OPTIONS[key]:
                kept[name] = None
            elif isinstance(text, str) and text.strip():
                value = text.strip()[:TEXT_LIMIT]
                if value != BASE_OPTIONS[key].get(name):
                    kept[name] = value
        if kept:
            out[key] = kept
    return out


def _random_pool(options):
    return [name for name, value in options.items()
            if name not in (CUSTOM_OUTFIT, *RANDOM_RANGES, *RANDOM_CHOICES, *ALTERNATE_OUTFITS, ALTERNATE_RANDOM)
            and not _explicita(name, value)]


def _apply_custom(data):
    """Rearma las opciones con los cambios del usuario. Cada categoría se reemplaza entera (nunca se modifica
    un diccionario en uso): una generación que corre en otro hilo sigue con la lista que ya tenía."""
    for phrase in CUSTOM_STATE["phrases"]:
        DANBOORU.pop(phrase, None)
    CUSTOM_STATE["phrases"] = set()
    # Frases propias (4 palabras o más) sin traducción: se les buscan etiquetas, como a lo escrito en Crear,
    # para que Illustrious/NoobAI también las entienda.
    for changes in data.values():
        for text in changes.values():
            for part in split(text or ""):
                key = to_tag(part)
                if key in DANBOORU or len(part.split()) < 4 or part.startswith(("(", "[", "<")):
                    continue
                found = [tag.replace("_", " ") for tag in to_phrase_tags(part)]
                if found:
                    DANBOORU[key] = ", ".join(dict.fromkeys(found))
                    CUSTOM_STATE["phrases"].add(key)
    CUSTOM_STATE["data"] = data
    for key, (title, _) in list(SCENE_OPTIONS.items()):
        changes = data.get(key, {})
        merged = {name: changes.get(name, value) for name, value in BASE_OPTIONS[key].items()}
        merged.update({name: text for name, text in changes.items() if name not in merged})
        options = dict(sorted(((name, text) for name, text in merged.items() if text),
                              key=lambda item: _alphabetical(item[0])))
        SCENE_OPTIONS[key] = (title, options)
        RANDOM_POOL[key] = _random_pool(options)
        OPTION_TAGS[key] = _option_tags(key, options)


def _stamp(path):
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _stamps(path):
    return _stamp(path), _stamp(path.with_name(ADDED_FILE))


def refresh_custom():
    """Vuelve a leer escena_personal.json si cambió (otro proceso, o la PC mientras el celular edita)."""
    path = CUSTOM_STATE["path"]
    if path is None:
        return
    with _custom_lock:
        stamp = _stamps(path)
        if stamp == CUSTOM_STATE["stamp"]:
            return
        CUSTOM_STATE["stamp"] = stamp
        _read_added(path.with_name(ADDED_FILE))
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if stamp[0] is not None else {}
        except (OSError, ValueError):
            data = {}
        _apply_custom(_clean_custom(data))


def use_custom_file(path):
    with _custom_lock:
        CUSTOM_STATE["path"] = Path(path)
        CUSTOM_STATE["stamp"] = object()  # fuerza la lectura
        _set_added({})
        refresh_custom()
        if not Path(path).with_name(ADDED_FILE).exists():
            # Una sola vez: los trajes que se guardaban como opciones propias pasan a fijos.
            own = {name: text for name, text in CUSTOM_STATE["data"].get("ropa", {}).items()
                   if text and name not in CATALOG_OUTFITS}
            try:
                _write_added(own)
            except OSError:
                pass   # siguen como opciones propias; se intenta de nuevo al abrir


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8", suffix=".tmp") as file:
        temp = Path(file.name)
        json.dump(data, file, ensure_ascii=False, indent=1)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _write_custom(data):
    path = CUSTOM_STATE["path"]
    if path is None:
        raise ValueError("No hay carpeta de datos para guardar las opciones de Escena.")
    data = _clean_custom(data)
    _write_json(path, data)
    CUSTOM_STATE["stamp"] = _stamps(path)
    _apply_custom(data)


def _write_added(outfits):
    """Guarda los trajes fijos y saca de las opciones propias lo que había con esos nombres (nada queda dos veces)."""
    path = CUSTOM_STATE["path"]
    if path is None:
        raise ValueError("No hay carpeta de datos para guardar las opciones de Escena.")
    changed = {name for name, text in outfits.items() if ADDED_OUTFITS.get(name) != text}
    _write_json(path.with_name(ADDED_FILE), outfits)   # primero el fijo: si algo falla después, el traje está
    _set_added(outfits)
    data = _changes_copy()
    if changed & set(data.get("ropa", {})):
        data["ropa"] = {name: text for name, text in data["ropa"].items() if name not in changed}
        _write_custom(data)
    else:
        CUSTOM_STATE["stamp"] = _stamps(path)
        _apply_custom(_clean_custom(data))


def save_outfit(name, text):
    """Deja un traje fijo en Vestimenta (nuevo o mejorado). Los del catálogo del programa no se tocan."""
    with _custom_lock:
        refresh_custom()
        name, text = str(name or "").strip(), str(text or "").strip()
        if not name or len(name) > NAME_LIMIT or name.casefold() in RESERVED_NAMES or name.startswith("🎲"):
            raise ValueError("Ese nombre no se puede usar.")
        if name in LOCKED_OPTIONS or name in CATALOG_OUTFITS:
            raise ValueError("Ese traje es del catálogo del programa.")
        if not text or len(text) > TEXT_LIMIT:
            raise ValueError(f"El prompt debe tener entre 1 y {TEXT_LIMIT} caracteres.")
        _write_added({**ADDED_OUTFITS, name: text})
        return name


def _changes_copy():
    return {key: dict(changes) for key, changes in CUSTOM_STATE["data"].items()}


def _category(key):
    if key not in SCENE_OPTIONS:
        raise ValueError("Esa categoría de Escena no existe.")
    return SCENE_OPTIONS[key][1]


def save_option(key, name, text, previous=""):
    """Agrega una opción (sin «previous») o edita una existente: cambia su nombre, su texto o ambos."""
    with _custom_lock:
        refresh_custom()
        options = _category(key)
        name, text, previous = str(name or "").strip(), str(text or "").strip(), str(previous or "").strip()
        if not name or len(name) > NAME_LIMIT:
            raise ValueError(f"El nombre debe tener entre 1 y {NAME_LIMIT} caracteres.")
        if name.casefold() in RESERVED_NAMES or name.startswith("🎲"):
            raise ValueError("Ese nombre está reservado.")
        if not text or len(text) > TEXT_LIMIT:
            raise ValueError(f"El prompt debe tener entre 1 y {TEXT_LIMIT} caracteres.")
        if previous and previous not in options:
            raise ValueError("Esa opción ya no existe.")
        if name in LOCKED_OPTIONS or previous in LOCKED_OPTIONS:
            raise ValueError("Esa opción la arma el programa con la ficha: no se puede editar.")
        if name != previous and any(other.casefold() == name.casefold() for other in options if other != previous):
            raise ValueError("Ya hay una opción con ese nombre en esta categoría.")
        if key == "ropa" and previous in ADDED_OUTFITS and name not in CATALOG_OUTFITS:
            # corregir un traje agregado (nombre o prendas) lo cambia a él: sigue fijo, sin ✎
            _write_added({**{n: t for n, t in ADDED_OUTFITS.items() if n != previous}, name: text})
            return name
        data = _changes_copy()
        changes = data.setdefault(key, {})
        base = BASE_OPTIONS[key]
        if previous and previous != name:
            if previous in base:
                changes[previous] = None
            else:
                changes.pop(previous, None)
        if base.get(name) == text:
            changes.pop(name, None)  # quedó igual que el original
        else:
            changes[name] = text
        _write_custom(data)
        return name


def delete_option(key, name):
    with _custom_lock:
        refresh_custom()
        options = _category(key)
        if name not in options:
            raise ValueError("Esa opción ya no existe.")
        if name in LOCKED_OPTIONS:
            raise ValueError("Esa opción la arma el programa con la ficha: no se puede eliminar.")
        data = _changes_copy()
        changes = data.setdefault(key, {})
        if name in BASE_OPTIONS[key]:
            changes[name] = None
        else:
            changes.pop(name, None)
        _write_custom(data)


def restore_options(key):
    """Devuelve las opciones originales de la categoría (las eliminadas vuelven y las editadas quedan como
    venían). Las que agregó el usuario se quedan."""
    with _custom_lock:
        refresh_custom()
        _category(key)
        data = _changes_copy()
        changes = {name: text for name, text in data.get(key, {}).items() if name not in BASE_OPTIONS[key]}
        if changes:
            data[key] = changes
        else:
            data.pop(key, None)
        _write_custom(data)


def merge_backup(own, added, replace=False):
    """Suma las opciones de una copia: vuelve lo que falta y lo de esta PC se queda. Si un nombre tiene otro texto en
    la copia, vale el de la PC, salvo con «replace». Devuelve (cuántas volvieron, cuántas distintas se dejaron)."""
    with _custom_lock:
        refresh_custom()
        back = kept = 0
        outfits = dict(ADDED_OUTFITS)
        for name, text in (added.items() if isinstance(added, dict) else ()):
            if not isinstance(name, str) or not isinstance(text, str) or not name.strip() or not text.strip() \
                    or name in LOCKED_OPTIONS or name in CATALOG_OUTFITS or outfits.get(name) == text:
                continue
            if name in outfits and not replace:
                kept += 1
                continue
            outfits[name], back = text, back + 1
        if outfits != ADDED_OUTFITS:
            _write_added(outfits)
        data, before = _changes_copy(), back
        for key, changes in _clean_custom(own).items():
            mine = data.setdefault(key, {})
            for name, text in changes.items():
                if name in mine and mine[name] == text or key == "ropa" and name in outfits:
                    continue
                if name in mine and not replace:
                    kept += 1
                    continue
                mine[name], back = text, back + 1
        if back != before:
            _write_custom(data)
        return back, kept


def custom_summary():
    """Por categoría: opciones propias (agregadas o editadas) y cuántas del catálogo se eliminaron o editaron."""
    refresh_custom()
    out = {}
    for key, changes in CUSTOM_STATE["data"].items():
        out[key] = {"propias": sorted((name for name, text in changes.items() if text), key=_alphabetical),
                    "eliminadas": sum(text is None for text in changes.values()),
                    "cambiadas": sum(name in BASE_OPTIONS[key] for name in changes)}
    return out


def option_kind(key, name):
    """«agregada», «editada» o «" (del catálogo, sin tocar)."""
    text = CUSTOM_STATE["data"].get(key, {}).get(name)
    if not text:
        return ""
    return "editada" if name in BASE_OPTIONS.get(key, {}) else "agregada"
