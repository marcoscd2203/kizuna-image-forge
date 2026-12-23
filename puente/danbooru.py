"""Prompt Danbooru de una ficha: solo etiquetas que existen en Danbooru, para modelos Anima.

Las palabras de activación de LoRA (que no son etiquetas de Danbooru) quedan afuera.
"""
import itertools
import json
import re
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://danbooru.donmai.us/tags.json"
AGENT = "KizunaImageForge"
BATCH = 80
CHARACTER, COPYRIGHT = 4, 3
# Composición: la decide Crear o la escena, no la ficha.
COMPOSITION = {"1girl", "1boy", "1other", "solo", "2girls", "2boys", "multiple_girls", "multiple_boys"}
AGE_ANCHORS = {"adult", "mature_female", "mature_male", "old", "old_woman", "old_man", "teenager", "child"}
ANCHOR = "adult"

_cache = {}


class DanbooruError(Exception):
    pass


def to_tag(text):
    """Etiqueta de prompt → nombre de Danbooru: sin peso, sin escapes, minúsculas y guiones bajos."""
    text = text.strip().replace("\\(", "\x00").replace("\\)", "\x01")
    weighted = re.fullmatch(r"\((.*):\s*-?\d+(?:\.\d+)?\s*\)", text)
    if weighted:
        text = weighted.group(1)
    text = re.sub(r":\s*-?\d+(\.\d+)?$", "", text).strip(" []{}")
    # Paréntesis sueltos de agrupación, sin tocar los de etiquetas como «ia (vocaloid)».
    if text.startswith("(") and text.count("(") > text.count(")"):
        text = text[1:]
    if text.endswith(")") and text.count(")") > text.count("("):
        text = text[:-1]
    text = text.replace("\x00", "(").replace("\x01", ")")
    return re.sub(r"\s+", "_", text.strip().lower())


def to_prompt(tag):
    return tag.replace("_", " ")


def split(text):
    return [part for part in (to_tag(item) for item in re.split(r",(?![^()]*\))", text or "")) if part]


def weights(*texts):
    """{etiqueta: peso} de las que la ficha trae reforzadas, «(blue_eyes:1.3)»: el prompt Danbooru las conserva así
    (sin el peso, los ojos de una LoRA de pelo claro salían celeste grisáceo)."""
    found = {}
    for text in texts:
        for item in re.split(r",(?![^()]*\))", text or ""):
            weighted = re.fullmatch(r"\((.*):\s*(-?\d+(?:\.\d+)?)\s*\)", item.strip())
            if weighted and to_tag(item):
                found[to_tag(item)] = weighted.group(2)
    return found


def _prompt(tag, weight):
    return f"({to_prompt(tag)}:{weight[tag]})" if tag in weight else to_prompt(tag)


def lookup(tags, timeout=20):
    """{etiqueta: (categoría, publicaciones)} de las que existen en Danbooru."""
    missing = [tag for tag in dict.fromkeys(tags) if tag not in _cache]
    for start in range(0, len(missing), BATCH):
        chunk = missing[start:start + BATCH]
        query = urlencode({"search[name_comma]": ",".join(chunk), "only": "name,post_count,category",
                           "limit": BATCH})
        try:
            for espera in (0.8, 2.0, None):
                try:
                    with urlopen(Request(f"{API}?{query}", headers={"User-Agent": AGENT}), timeout=timeout) as response:
                        data = json.loads(response.read(4_000_000))
                    break
                except HTTPError as error:   # un rechazo pasajero («demasiadas consultas»): se reintenta
                    if espera is None or error.code not in (429, 500, 502, 503):
                        raise
                    time.sleep(espera)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
            raise DanbooruError("No se pudo consultar Danbooru.") from error
        found = {item["name"]: (int(item.get("category", 0)), int(item.get("post_count") or 0))
                 for item in data if isinstance(item, dict) and isinstance(item.get("name"), str)}
        for tag in chunk:
            _cache[tag] = found.get(tag)
    return {tag: _cache[tag] for tag in tags if _cache.get(tag) and _cache[tag][1] > 0}


LONG_VOWELS = {"ā": ("aa", "a"), "ē": ("ee", "e"), "ī": ("ii", "i"), "ō": ("ou", "o", "oo"), "ū": ("uu", "u")}


def _romaji(word):
    """Variantes de una palabra con vocales largas: Satō → satou, sato, satoo."""
    variants = [""]
    for char in word:
        options = LONG_VOWELS.get(char, (unicodedata.normalize("NFKD", char).encode("ascii", "ignore").decode() or char,))
        variants = [prefix + option for prefix in variants for option in options][:6]
    return variants


def name_guesses(name):
    """«Ako Udagawa» → udagawa_ako y ako_udagawa (Danbooru usa apellido primero en personajes japoneses)."""
    words = re.findall(r"[^\W_]+", re.sub(r"\(.*?\)", "", name).lower())
    if not words or len(words) > 4:
        return []
    guesses = []
    for combo in itertools.islice(itertools.product(*(_romaji(word) for word in words)), 12):
        guesses += ["_".join(combo), "_".join(reversed(combo))]
    return list(dict.fromkeys(guesses))


def build(name, *texts, keep_unknown=False):
    """Prompt Danbooru con personaje y serie primero, el ancla de edad y después el resto.

    keep_unknown conserva lo que no es etiqueta de Danbooru: sirve cuando todas las LoRA de la ficha
    son de Anima y esas palabras son sus disparadores.
    """
    tags = [tag for text in texts for tag in split(text)]
    tags = [tag for tag in dict.fromkeys(tags) if tag not in COMPOSITION]
    known = lookup(tags + name_guesses(name))
    triggers = set()
    if keep_unknown:
        triggers = {tag for tag in tags if tag not in known}
        known.update({tag: (0, 1) for tag in triggers})
    # Las anclas de edad se conservan aunque Danbooru no las tenga como etiqueta propia.
    known.update({tag: (0, 1) for tag in tags if tag in AGE_ANCHORS and tag not in known})
    kept = [tag for tag in tags if tag in known]
    characters = [tag for tag in kept if known[tag][0] == CHARACTER]
    if not characters:
        guess = next((tag for tag in name_guesses(name) if tag in known and known[tag][0] == CHARACTER), None)
        if guess:
            characters = [guess]
    copyrights = [tag for tag in kept if known[tag][0] == COPYRIGHT]
    rest = [tag for tag in kept if tag not in characters and tag not in copyrights]
    anchors = [tag for tag in rest if tag in AGE_ANCHORS]
    ordered = characters + copyrights + (anchors or [ANCHOR]) + [tag for tag in rest if tag not in AGE_ANCHORS]
    dropped = [tag for tag in tags if tag not in known]
    weight = weights(*texts)
    # Un disparador escrito con guion bajo («sysdeep_marin») es la palabra entrenada tal cual: con espacio la LoRA
    # no lo reconoce. Las etiquetas de Danbooru sí van con espacios.
    written = {to_tag(item): item for text in texts for item in re.split(r",(?![^()]*\))", text or "")}
    literal = {tag for tag in triggers if "_" in written.get(tag, "")}
    return ", ".join(tag if tag in literal and tag not in weight else _prompt(tag, weight)
                     for tag in dict.fromkeys(ordered)), dropped


def offline(*texts):
    """Sin conexión a Danbooru: mismas etiquetas en orden, sin composición y con el ancla de edad primero."""
    tags = [tag for tag in dict.fromkeys(tag for text in texts for tag in split(text)) if tag not in COMPOSITION]
    anchors = [tag for tag in tags if tag in AGE_ANCHORS] or [ANCHOR]
    weight = weights(*texts)
    return ", ".join(_prompt(tag, weight) for tag in dict.fromkeys(anchors + tags))


def auto(entry, previous=None, families=()):
    """Prompt Danbooru automático de una ficha al guardarla.

    Se rearma cuando cambian nombre, identidad o ropa (o está vacío). Si la persona lo editó a mano sin tocar
    la identidad, se respeta. families: familias de las LoRA de la ficha; si todas son Anima se conservan los
    disparadores (no son etiquetas de Danbooru). Devuelve (prompt, descartadas).
    """
    texts = (entry.get("identidad") or "", entry.get("positivo", ""), entry.get("ropa", ""))
    current = str(entry.get("danbooru", "")).strip()
    if previous:
        same = all(str(previous.get(k) or "").strip() == str(entry.get(k) or "").strip()
                   for k in ("nombre", "positivo", "ropa", "identidad"))
        hand_edited = current != str(previous.get("danbooru", "")).strip()
        if current and (same or hand_edited):
            return current, []
    elif current:
        return current, []
    families = set(families)
    try:
        return build(entry.get("nombre", ""), *texts, keep_unknown=bool(families) and families <= {"anima"})
    except DanbooruError:
        return offline(*texts), []
