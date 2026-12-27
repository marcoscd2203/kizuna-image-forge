"""Que Anima cumpla la pose y la cara pedidas, vengan de Escena o escritas en Crear.

Medido el 26-12-2026 con Yuki: «(Dancing:1.15)» entre sesenta etiquetas del personaje salía parada. Subir el peso ayudaba
algo; bajar la LoRA, casi nada; adelantarla la empeoraba. Lo que la hace cumplir es decir cómo queda el cuerpo.
Acá está esa descripción para cada pedido. «~» marca lo que solo se ve con las piernas en cuadro.
"""
import re

from puente.danbooru import to_tag
from puente.etiquetas import split

PESO = 1.4
CUERPO = {
    "dancing": "dynamic pose, arms up, one arm extended, ~leg up, ~spinning, floating hair",
    "idol_dance": "dancing, dynamic pose, one arm raised, ~leg up",
    "running": "~leaning forward, ~one leg raised behind, ~running stride, bent arms, floating hair",
    "running_to_the_camera": "running, leaning forward, bent arms, floating hair, foreshortening, ~leg up",
    "jumping": "~midair, ~both feet off the ground, ~bent knees, arms up, floating hair",
    "jumping_from_joy": "jumping, ~midair, ~both feet off the ground, arms up, open mouth, smile",
    "walking": "~mid-stride, ~one foot forward, ~legs apart",
    "diving": "underwater, swimming, bubble, floating hair, ~legs together, outstretched arms",
    "swimming": "in water, partially submerged, outstretched arms, wet hair",
    "floating": "~midair, ~feet off the ground, floating hair, weightless",
    "standing_split": "~balancing on one foot, ~one leg extended vertically, flexible",
    "skating": "ice skates, ~gliding on one leg, arms outstretched for balance",
    "climbing": "both hands gripping, arms up, ~one knee raised",
    "stretching": "arms up, both arms stretched overhead, arched back",
    "sitting": "~seated with her weight on the seat, ~bent knees",
    "kneeling": "~on her knees, ~both knees on the ground, ~lower legs folded under her",
    "squatting": "~squatting low, ~knees bent deeply, ~feet flat on the ground",
    "crouching": "squatting, ~crouched low, ~knees bent deeply",
    "lying": "on back, ~whole body horizontal, back and head resting on the ground, hair spread out, ~legs stretched out",
    "lying_down": "lying, on back, ~whole body horizontal, back and head resting on the ground, hair spread out, ~legs stretched out",
    "sleeping": "closed eyes, head resting, relaxed face",
    "bowing": "bent forward at the waist, head lowered",
    "waving": "one hand raised with open palm, arm up",
    "pointing": "one arm extended, index finger pointing",
    "salute": "one hand raised to her forehead, straight fingers",
    "stand_still": "standing",
    "crossed_arms": "both arms folded across her chest",
    "arms_up": "both arms raised above her head",
    "hands_on_own_hips": "both hands on her hips, elbows out",
    "arms_behind_back": "both arms hidden behind her back",
    "hands_in_pockets": "both hands inside her pockets",
    "own_hands_clasped": "both hands clasped together in front of her chest",
    "own_hands_together": "palms pressed together in front of her chest",
    "heart_hands": "both hands forming a heart shape in front of her chest",
    "peace_sign": "v, one hand raised beside her face, two fingers up in a V, index and middle fingers extended",
    "v": "peace sign, one hand raised beside her face, index and middle fingers extended",
    "hugging_own_legs": "~knees drawn to her chest, ~arms wrapped around her knees",
    "against_wall": "back resting against the wall, ~one foot against the wall",
    "leaning": "body tilted, weight resting on one side",
    "holding_umbrella": "open umbrella above her head, one hand gripping the umbrella handle",
    "holding_book": "open book in both hands",
    "reading": "holding an open book, looking down at the book",
    "writing": "holding pen, open notebook in one hand, pen touching the paper, looking down",
    "typing_on_a_laptop": "both hands on the laptop keyboard, fingers pressing keys, looking at screen",
    "eating": "food near her mouth, holding food, open mouth",
    "drinking": "cup raised to her lips, holding cup",
    "drinking_straw": "straw between her lips",
    "singing": "open mouth, holding microphone close to her mouth",
    "cooking": "holding ladle, cooking pot, steam",
    "playing_guitar": "holding guitar, strumming the strings with one hand",
    "playing_piano": "both hands on the piano keys, sitting",
    "playing_violin": "violin under her chin, holding bow",
    "riding_bicycle": "~sitting on a bicycle, both hands on the handlebars, ~feet on the pedals",
    "horseback_riding": "~sitting astride a horse, holding reins",
    "motorcycle": "~sitting on a motorcycle",
    "talking_on_phone": "phone held against her ear",
    "fighting_stance": "fists raised, ~wide stance, ~bent knees, dynamic pose",
    "combat_posture": "fighting stance, fists raised, ~wide stance, ~bent knees",
    "flying_kick": "~midair, ~one leg fully extended, dynamic pose",
    "taking_a_picture": "holding camera, camera in front of her face",
    "blowing_kiss": "one hand near her puckered lips",
    "standing_on_one_leg": "~balancing on one foot, ~one knee raised high, both arms stretched out to the sides",
    "standing_on_wall": "~full body:1.4, ~top of a brick wall under her shoes:1.3, sky, ~wide shot:1.1",
    "throwing": "one arm swung forward, dynamic pose, ~wide stance",
    "pouring": "tilting a teapot over a cup, looking down",
    "hands_in_own_hair": "both hands raised to her head, fingers running through her hair, head tilt",
    "trying_on_clothes": "both hands on the brim of the hat on her head, wearing hat",
    "hands_on_own_head": "both hands gripping her head, elbows out",
    "wrapped_in_blanket": "blanket draped over her shoulders, blanket covering her body",
    "clenched_hands": "both fists clenched at chest height",
    "hiding": "~body half hidden behind the object, peeking out, only part of her visible",
    "peeking_out": "body half hidden behind the object, head tilted out",
    "looking_outside": "face turned toward the window, one hand on the window glass, looking away",
    "feeding": "one hand extended offering food, looking down",
    "hand_on_own_hip": "one hand resting on her hip, elbow out",
    "ice_cream": "holding ice cream cone in one hand",
    "petting": "one hand stroking the animal's head",
}
CARA = {
    "looking_away": "profile:1.1, averting eyes, sideways glance, face turned away from the viewer, pupils at the corner of her eyes",
    "looking_to_the_side": "profile:1.1, averting eyes, sideways glance, face turned to the side",
    "looking_up": "chin up, eyes looking upward",
    "looking_down": "head lowered, eyes looking downward",
    "looking_back": "head turned over her shoulder",
    "surprised": "shocked expression, wide-eyed, raised eyebrows, small round open mouth, constricted pupils, sweatdrop",
    "happy": "bright smile, open mouth",
    "smile": "smiling mouth, upturned lips",
    "laughing": "open mouth, closed eyes, wide laugh",
    "angry": "furrowed brow, v-shaped eyebrows, clenched teeth, glaring",
    "sad": "downturned mouth, frown, watery eyes, sad eyebrows",
    "teary_eyes": "tearing up, tears welling up in her eyes, watery eyes, sad eyebrows, wavy mouth",
    "tearing_up": "tears welling up in her eyes, watery eyes, sad eyebrows",
    "crying": "tears, streaming tears, watery eyes",
    "embarrassed": "blush, full-face blush, averted eyes, wavy mouth",
    "scared": "wide-eyed, trembling, open mouth, turned pale",
    "terror": "scared, wide-eyed, turned pale, open mouth",
    "bored": "half-closed eyes, expressionless, flat mouth",
    "sleepy": "half-closed eyes, drowsy, yawning",
    "serious": "closed mouth, firm gaze, straight eyebrows",
    "confused": "raised eyebrow, head tilt, parted lips",
    "pout": "puffed cheeks, pursed lips",
    "smirk": "crooked smile, one corner of her mouth raised",
    "determined": "v-shaped eyebrows, firm gaze, closed mouth",
    "tongue_out": "open mouth, tongue sticking out",
    "one_eye_closed": "wink, one eye shut",
    "disgust": "frown, narrowed eyes, wrinkled nose",
}
# Un abrigo pedido va encima de la ropa del personaje: sin decirlo, Miku se quedaba con sus mangas sueltas (27-12-2026)
ABRIGO = re.compile(r"(?:^|_)(jacket|coat|hoodie|cardigan|blazer|raincoat|sweatshirt)$")
# Escena dice muchas poses como frase («Writing in a notebook», «lying on the bed»): vale la primera palabra
DE_FRASE = {"dancing", "running", "jumping", "walking", "diving", "swimming", "floating", "skating", "climbing", "stretching", "sitting",
            "kneeling", "squatting", "crouching", "lying", "sleeping", "bowing", "waving", "pointing", "reading", "writing", "eating",
            "drinking", "singing", "cooking"}
SINONIMOS = {"determination": "determined", "boredom": "bored", "sleepiness": "sleepy", "curtsying": "curtsy", "yawning": "sleepy",
             "pirouette": "dancing", "twirling": "dancing", "hands_on_hips": "hands_on_own_hips",
             "standing_still": "stand_still", "umbrella": "", "hand_up": "", "laughing_loudly": "laughing", "startled": "surprised",
             "praying": "own_hands_clasped", "hands_on_hip": "hands_on_own_hips", "military_salute": "salute", "holding_an_umbrella": "holding_umbrella"}
CERCA = {"portrait", "close-up", "upper_body", "bust_shot", "face", "extreme_close-up", "medium_close-up", "chest-up_framing"}
# Una pose sentada o acostada ya dice cómo están las piernas: caminar o estar parada no se suma
QUIETAS = {"sitting", "kneeling", "squatting", "lying", "lying_down", "sleeping", "on_back", "on_stomach", "on_side", "on_bed"}


def _pelada(parte):
    return to_tag(re.sub(r"^\(+|(?::[\d.]+)?\)+$", "", parte.strip()))


def _clave(tag):
    clave = SINONIMOS.get(tag, tag)
    if clave in CUERPO or clave in CARA:
        return clave
    primera = tag.split("_")[0]
    # El participio también puede describir un objeto del entorno.
    if tag.startswith(("reading_desk", "reading_room", "reading_table", "climbing_ivy", "climbing_vine",
                       "running_track", "swimming_pool", "cooking_pot", "drinking_glass")):
        return ""
    if primera == "floating" and not tag.startswith(("floating_in_", "floating_on_", "floating_above_", "floating_over_")):
        return ""
    return primera if primera in DE_FRASE and "_" in tag else ""


def _detalle(clave, hay):
    """La descripción de la variante concreta manda también sobre su etiqueta genérica."""
    if clave == "kneeling":
        if "on_one_knee" in hay or any(t.startswith("kneeling_on_one_knee") for t in hay):
            return "~one knee down, ~other foot planted, ~opposite knee raised"
        if "on_bed" in hay or any(t.startswith("kneeling_on_a_paddleboard") for t in hay):
            return "~on her knees, ~lower legs folded under her"
    if clave in {"lying", "lying_down"} and hay & {"on_bed", "bed", "pillow", "bedsheet"}:
        return "on back, ~whole body horizontal, hair spread out, ~legs stretched out"
    if clave == "floating" and ("in_water" in hay or "floating_in_the_water" in hay):
        return "on back, ~lying afloat on the water surface, partially submerged, ripples around the body, floating hair"
    if clave == "waving" and any("waving" in t and "both_hands" in t for t in hay):
        return "both hands raised, both palms facing the viewer"
    if clave == "writing" and hay & {"laptop", "writing_on_a_laptop"}:
        return "typing, fingers on laptop keyboard, looking at screen"
    if clave == "stretching":
        if "side_stretching_with_one_arm_up" in hay:
            return "standing upright, torso bent to the side, one arm raised over head, other arm down at her side"   # la mano en la cadera sumaba un tercer brazo
        if hay & {"leg_up", "legs_up", "holding_own_foot", "stretching_one_leg_straight_forward_at_hip_height"}:
            return "leg stretch"
    if clave == "standing_on_one_leg" and hay & {"standing_split", "leg_lift", "holding_own_leg",
                                                 "stretching_one_leg_straight_forward_at_hip_height"}:
        return "~balancing on one foot"
    return CUERPO[clave] if clave in CUERPO else CARA[clave]


def cumplir(positivo, texto_personaje, tope=3):
    """El prompt con cada pose y cada cara pedidas a peso 1,4 y su descripción al lado. Lo que ya es de la ficha no se toca."""
    suyas = {to_tag(t) for t in split(texto_personaje)}
    partes = split(positivo)
    hay = {_pelada(p) for p in partes}
    cerca = bool(hay & CERCA)
    quieta = bool({_clave(p) for p in hay} & QUIETAS or hay & QUIETAS)
    doblada = {"knees_up", "legs_up", "bent_legs", "bent_knees", "crossed_legs", "fetal_position", "legs_apart", "feet_up"}
    contrarias = {"profile": {"from_behind", "straight-on", "from_side", "profile", "looking_back",
                              "from_above", "from_below", "from_directly_below", "from_directly_above",
                              "low_angle", "high_angle", "extreme_low_angle", "bird's_eye_view", "worm's_eye_view"},
                  # una pose que ya dice cómo van las piernas o los brazos no recibe las de «acostada» o «estirándose»
                  "legs_stretched_out": doblada, "whole_body_horizontal": doblada, "legs_together": doblada,
                  "both_arms_stretched_overhead": {"arms_at_sides", "hands_on_own_thighs", "holding_legs", "waving"},
                  "arched_back": {"on_back"}, "full_body": {"wide_shot"},
                  "on_back": {"on_stomach", "on_side", "lying_on_stomach", "lying_on_side"}, "back_and_head_resting_on_the_ground": {
                      "on_stomach", "on_side", "lying_on_stomach", "lying_on_side"}, "open_mouth": {"closed_mouth"}, "closed_eyes": {"looking_at_viewer", "one_eye_closed"},
                  "closed_mouth": {"open_mouth"}, "averted_eyes": {"looking_at_viewer"}, "arms_up": {"holding_umbrella", "arms_behind_back", "arms_at_sides", "hands_on_own_thighs", "waving"}}
    salida, vistas = [], {"cuerpo": 0, "cara": 0}
    for parte in partes:
        tag = _pelada(parte)
        if tag == "writing_on_a_laptop" and tag not in suyas:
            parte, tag = "typing on a laptop", "typing_on_a_laptop"
        clave = _clave(tag)
        donde = "cuerpo" if clave in CUERPO else "cara" if clave in CARA else ""
        abrigo = ABRIGO.search(tag)
        if abrigo and tag not in suyas and not tag.startswith("no_") and "encima" not in hay:
            hay.add("encima")
            nombre = tag.replace("_", " ")
            salida.append(parte if re.search(r":1\.[4-9]\)$", parte.strip()) else f"({nombre}:{PESO})")
            salida += [f"({x}:1.2)" for x in (f"wearing a {nombre}" + ("" if re.search(r"hoodie|sweatshirt", tag) and "open_" not in tag
                                                                      else " over her clothes"), "long sleeves") if to_tag(x) not in hay]
            hay.add("long_sleeves")
            continue
        if not donde or tag in suyas or vistas[donde] >= tope:
            salida.append(parte)
            continue
        vistas[donde] += 1
        peso = re.search(r":([\d.]+)\)$", parte.strip())
        salida.append(parte if peso and float(peso[1]) >= PESO else f"({re.sub(r'^[(]+|(?::[0-9.]+)?[)]+$', '', parte.strip())}:{PESO})")
        for trozo in _detalle(clave, hay).split(", "):
            piernas, trozo = trozo.startswith("~"), trozo.lstrip("~")
            trozo, _, propio = trozo.partition(":")   # «profile:1.1»: con su propio peso
            k = to_tag(trozo)
            if k in hay or piernas and (cerca or quieta and clave not in QUIETAS and clave not in ("hugging_own_legs", "motorcycle",
                                        "riding_bicycle", "horseback_riding", "crouching")) or contrarias.get(k, set()) & hay:
                continue
            if cerca and k in ("dynamic_pose", "arms_up") and clave != "arms_up":
                continue
            hay.add(k)
            salida.append(f"({trozo}:{propio or 1.2})" if len(trozo.split()) < 7 else trozo)
    return ", ".join(salida)


# Lo que una pose sorteada necesita alrededor: «al borde de la cama» no va en una cafetería
NECESITA = (
    (r"\b(?:bed|headboard|mattress|duvet)\b", r"\b(?:bed|bedroom|hotel|cabin with bedroom|ryokan|infirmary)\b"),
    (r"\b(?:diving|swimming|in the water|underwater|surf)", r"\b(?:sea|ocean|beach|pool|lake|underwater|river|lagoon|reef|water)\b"),
    (r"\b(?:bath|bathtub|shower|tiles)\b", r"\b(?:bath|bathroom|shower|onsen|hot spring)\b"),
    (r"\bstairs?|staircase\b", r"\b(?:stairs?|staircase|steps|school|castle|temple|shrine|street|station)\b"),
    (r"\b(?:snow|snowball|snowman)\b", r"\b(?:snow|winter|frozen|ice)\b"),
    (r"\b(?:horse|horseback)\b", r"\b(?:field|farm|stable|meadow|forest|desert|beach|castle|village)\b"),
    (r"\b(?:bicycle|suitcase|lamppost|skates?|skating)\b", r"\b(?:street|city|park|town|road|station|village|plaza|ice|rink|path)\b"),
    (r"\b(?:moon|falling from the sky|roofs|rope|flying)\b", r"\b(?:sky|moon|space|roof|rooftop|clouds?|fantasy)\b"),
    (r"\b(?:grass|branch|leaves|leaf|petals|butterfl)", r"\b(?:forest|garden|park|field|meadow|tree|trees|jungle|cherry|wisteria|grass)\b"),
    (r"\bpier\b", r"\b(?:pier|lake|sea|ocean|dock|beach)\b"), (r"\bthrone\b", r"\b(?:castle|throne|palace)\b"),
    (r"\b(?:puddle|umbrella)\b", r"\b(?:street|city|park|rain|town|forest|garden|path|road|shrine|beach|village)\b"),
    (r"\b(?:swing|slide)\b", r"\b(?:park|playground|garden)\b"),
)


def cabe(pose, lugar):
    """¿Esta pose se puede hacer en este lugar? Las dos en inglés, como están en el catálogo."""
    return not lugar or all(not re.search(pide, pose, re.I) or re.search(hay, lugar, re.I) for pide, hay in NECESITA)
