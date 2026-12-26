"""La personalidad de la ficha llega a la imagen: expresión y gesto propios del personaje.

La ficha guarda la personalidad en sus notas («Personalidad · Alegre, enérgica…») y, si se quiere afinar,
una línea «Expresiones · smug, one_eye_closed, v…» con etiquetas propias. Al generar con un solo personaje:

- Si ni Escena ni lo escrito eligieron expresión, la expresión fija de la ficha (la «light_smile,
  closed_mouth» que trae una LoRA) se cambia por una que encaja con su carácter.
- Si tampoco se eligió pose ni actividad, a veces suma un gesto suyo (mano en la cadera, «v», brazos cruzados…).

Cada imagen sortea de nuevo: la misma ficha sale con distintas caras que siempre son «de ella».
"""
import random
import re
import unicodedata

from puente.danbooru import to_tag
from puente.escena import DEFAULT_EXPRESSIONS, GAZE_TAG, HELD_PROP, OPTION_TAGS, props_allowed
from puente.etiquetas import split

# Rasgo (raíz sin tildes) → (expresiones, gestos). Solo etiquetas reales de Danbooru.
TRAITS = [
    (("alegre", "optimist", "expansiv", "entusiast", "efusiv", "energic", "inquiet", "expresiv", "extrovert",
      "espontane", "contagi", "sociable", "comunicativ", "cercana"),
     ("smile", ":d", "open_mouth", "grin", "happy"),
     ("v", "waving", "arms_up", "hand_up", "leaning_forward")),
    (("timid", "callad", "reservad", "delicad", "autocritic", "intimid", "insegur", "le cuesta hablar"),
     ("blush", "light_blush", "embarrassed", "looking_away", "shy"),
     ("own_hands_together", "hand_on_own_chest", "fidgeting", "looking_down", "playing_with_own_hair")),
    (("segura", "orgullos", "presumid", "ambicios", "competitiv", "carismatic", "confianza", "brillar"),
     ("smirk", "smug", "grin", "smile"),
     ("hand_on_own_hip", "hands_on_own_hips", "pointing_at_viewer", "crossed_arms")),
    (("seria", "serio", "disciplinad", "estrict", "metodic", "formal", "exigente", "pragmatic", "determinad",
      "firme", "frontal", "directa", "perfeccionist", "aplicad", "responsable", "diligente"),
     ("serious", "closed_mouth", "light_smile", "expressionless"),
     ("crossed_arms", "hand_on_own_hip", "arms_at_sides")),
    (("jueguet", "picar", "astut", "travies", "habladora", "ingenios", "humor"),
     ("one_eye_closed", ":p", "tongue_out", "smirk", "grin"),
     ("finger_to_mouth", "index_finger_raised", "v", "head_tilt")),
    (("tranquil", "seren", "calm", "amable", "considerad", "sensat", "bondados", "empatic", "compasiv",
      "modest", "atenta", "discret", "relajad", "carinos", "dulce", "leal", "protector"),
     ("light_smile", "smile", "closed_eyes", "head_tilt"),
     ("own_hands_together", "hand_on_own_chest", "head_tilt", "hands_on_own_cheeks")),
    (("teatral", "dramati", "imaginativ", "apasionad", "fantasia"),
     ("smug", ":d", "open_mouth", "v-shaped_eyebrows"),
     ("outstretched_arm", "arm_up", "hand_over_eye", "pointing")),
    (("sarcastic", "cortante", "mordaz", "humor seco", "temperamental", "impulsiv", "obstinad", "enfado",
      "burla"),
     ("smirk", "half-closed_eyes", "pout", "frown"),
     ("crossed_arms", "hand_on_own_hip", "looking_to_the_side")),
    (("perezos", "holgazan"),
     ("half-closed_eyes", "expressionless", "yawning", "closed_mouth"),
     ("head_rest", "stretching", "hand_on_own_cheek")),
    (("burlon", "sadic"),
     ("smirk", "smug", "half-closed_eyes", "grin"),
     ("hand_over_own_mouth", "finger_to_mouth", "looking_down")),
    (("elegant", "cool", "escenario", "idol"),
     ("light_smile", "half-closed_eyes", "closed_mouth", "smile"),
     ("hand_in_own_hair", "hand_on_own_hip", "looking_back")),
    (("excentric", "peculiar", "despreocupad", "desinhibid", "caotic", "inesperad"),
     ("expressionless", ":o", "grin", "half-closed_eyes"),
     ("head_tilt", "hand_on_own_chin", "v")),
]
EXPRESSIONS = {tag for _, faces, _ in TRAITS for tag in faces} | DEFAULT_EXPRESSIONS | OPTION_TAGS["expresion"] | {
    "confident", "excited", "singing", "wink", "fang", "fangs", "skin_fang", ":3", ";)", "sparkling_eyes",
    "looking_at_viewer"}
# Gestos dirigidos a quien mira la imagen: en Danbooru van con «looking at viewer». Si Escena o lo escrito ya
# eligieron adónde mira y no es a cámara («Desprevenida», cámara en el piso), no se suman ni los gestos de mirada.
VIEWER_GESTURES = {"v", "waving", "pointing_at_viewer", "pointing", "leaning_forward", "finger_to_mouth",
                   "index_finger_raised", "hand_over_eye", "paw_pose", "outstretched_arm"}
AT_VIEWER = {"looking_at_viewer", "eye_contact"}
# Gestos/acciones que ya cuentan como «pose elegida» si vienen de Escena o de lo escrito.
POSE_KEYS = ("pose", "contexto")
LINE = r"^\s*{}\s*[·—:\-–]\s*(.+)$"
EMOTICON = re.compile(r"[:;][a-z0-9()<>]{1,2}")


def norm(part):
    """to_tag sin perder los emoticonos («:3», «;d»), que to_tag confunde con un peso."""
    raw = part.strip().lower()
    weighted = re.fullmatch(r"\((.+):\s*\d+(?:\.\d+)?\)", raw)
    bare = weighted.group(1).strip() if weighted else raw
    return bare if EMOTICON.fullmatch(bare) else to_tag(part)


def plain(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


def _line(notes, name):
    found = re.search(LINE.format(name), notes, re.IGNORECASE | re.MULTILINE)
    return found.group(1).strip() if found else ""


def profile(entry):
    """(texto de personalidad, expresiones propias, gestos propios, expresiones por rasgo, gestos por rasgo)."""
    notes = str(entry.get("notas", ""))
    text = str(entry.get("personalidad", "")).strip() or _line(notes, "personalidad")
    own = [norm(part) for part in split(str(entry.get("expresiones", "")) or _line(notes, "expresiones"))]
    own = [tag for tag in own if tag]
    own_faces = [tag for tag in own if tag in EXPRESSIONS and tag != "looking_at_viewer"]
    own_gestures = [tag for tag in own if tag not in EXPRESSIONS]
    words = plain(text)
    faces, gestures = [], []
    for stems, trait_faces, trait_gestures in TRAITS:
        if any(stem in words for stem in stems):
            faces += [tag for tag in trait_faces if tag not in faces]
            gestures += [tag for tag in trait_gestures if tag not in gestures]
    return text, own_faces, own_gestures, faces, gestures


def has_personality(entry):
    _, own_faces, own_gestures, faces, gestures = profile(entry)
    return bool(own_faces or own_gestures or faces or gestures)


def apply(positive, entry, seed, chance_face=0.85, chance_gesture=0.5, scene=None, asked=()):
    """Positivo con la expresión y, a veces, el gesto del carácter del personaje. Lo elegido manda.

    asked: etiquetas que pidió la Escena. Las que la ficha también tiene («blush» de «Momento romántico») no salen."""
    _, own_faces, own_gestures, faces, gestures = profile(entry)
    if not (own_faces or own_gestures or faces or gestures):
        return positive
    rng = random.Random(seed)
    ficha = {norm(part) for key in ("positivo", "danbooru", "ropa") for part in split(str(entry.get(key, "")))}
    parts = split(positive)
    tags = [norm(part) for part in parts]
    chosen = {tag for tag in tags if tag not in ficha}  # lo que vino de Escena o de lo escrito
    face_chosen = bool(chosen & OPTION_TAGS["expresion"])
    gaze_chosen = any(GAZE_TAG.match(tag) for tag in chosen) and not chosen & AT_VIEWER
    pose_chosen = any(chosen & OPTION_TAGS[key] for key in POSE_KEYS)
    # Lo elegido en Escena manda aunque sus tags no estén en la lista (poses escritas como frase, «Excitada»).
    scene = scene or {}
    face_chosen = face_chosen or bool(scene.get("expresion"))
    pose_chosen = pose_chosen or any(scene.get(key) for key in POSE_KEYS)
    added = []
    # Lo escrito en «Expresiones ·» manda casi siempre; lo deducido del texto completa la variedad.
    face_pool = own_faces if own_faces and (not faces or rng.random() < 0.8) else faces or own_faces
    if gaze_chosen:
        face_pool = [tag for tag in face_pool if not GAZE_TAG.match(tag)]
    if face_pool and not face_chosen and rng.random() < chance_face:
        face = rng.choice(face_pool)
        drop = DEFAULT_EXPRESSIONS - {face} - set(asked)
        parts = [part for part, tag in zip(parts, tags) if tag not in drop or tag not in ficha]
        tags = [norm(part) for part in parts]
        if face not in tags:
            added.append(f"({face}:1.15)")
    gesture_pool = own_gestures if own_gestures and (not gestures or rng.random() < 0.7) else gestures or own_gestures
    if gaze_chosen:
        gesture_pool = [tag for tag in gesture_pool if tag not in VIEWER_GESTURES and not GAZE_TAG.match(tag)]
    if not props_allowed(scene):  # «holding_bottle» de Kikuri: un objeto, solo con «Desprevenida» o «Rutina»
        gesture_pool = [tag for tag in gesture_pool if not HELD_PROP.search(tag)]
    if gesture_pool and not pose_chosen and rng.random() < chance_gesture:
        gesture = rng.choice(gesture_pool)
        if gesture not in tags:
            added.append(gesture)
    return ", ".join(parts + added)
