"""Que un personaje no aparezca dos veces en la misma imagen.

Con Anima Turbo (CFG 1) el negativo no actúa: la defensa va en el positivo. Se cuenta la gente pedida
(1girl, 2girls, 1girl + 1boy…): con una sola persona se refuerza «solo» y se quitan las etiquetas que
invitan a repetirla; con varias se fija la cantidad. El negativo suma lo mismo para los modelos con CFG > 1.
"""

import re
import unicodedata

from puente.etiquetas import split

COUNT = re.compile(r"^(\d+|multiple)\s*(girl|boy|other)s?$")
WEIGHTED = re.compile(r"^\((.+):\s*[\d.]+\)$")
# En el positivo repiten al personaje: afuera siempre que haya gente contada.
REPEATS = {"clone", "clones", "duplicate", "multiple persona", "multiple views", "split screen",
           "character sheet", "reference sheet", "variations", "turnaround", "multiple drawings"}
NEGATIVE_ALWAYS = ["clone", "duplicate", "multiple persona", "multiple views", "split screen"]
NEGATIVE_SINGLE = ["multiple girls", "multiple boys", "2girls", "2boys"]
SOLO = "(solo:1.3)"
# Dos o más personas: los cuerpos se mezclan (piernas de una saliendo de la otra). Con Anima (CFG 1) el negativo no
# actúa, así que el positivo dice que son cuerpos aparte y, sin contacto pedido, las pone una al lado de la otra.
NEGATIVE_GROUP = ["solo", "conjoined", "fused bodies", "extra arms", "extra legs", "anatomical nonsense", "bad anatomy"]
NUMBERS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}
TOUCHING = {"lying on person", "girl on top", "boy on top", "straddling", "lap pillow", "sitting on lap",
            "sitting on person", "carrying", "princess carry", "piggyback", "hug from behind"}
# Piden más gente de la que hay en las fichas (Escena «Pareja yuri», «Besándose», «Retrato grupal»…): la persona de
# más sale como copia del personaje. Con menos fichas se quitan y la pareja pasa a ser quien mira (pov).
GROUP = {"multiple people", "group", "group picture", "group photo", "group selfie", "yuri", "lesbian",
         "lesbian couple", "lesbian trio", "lesbian sex", "couple", "back-to-back", "back to back", "team",
         "spooning", "head on another's shoulder"}
GROUP_WORDS = re.compile(r"\b(yuri|lesbian|couple|trio|group|multiple people|partners?|each other|another person|"
                         r"sleeping together|shared bed|together in)\b")
CROWD_WORDS = re.compile(r"\b(trio|group|multiple people)\b")
# Gestos de pareja que con una sola persona se hacen hacia el espectador.
TOWARD_VIEWER = {"kiss": "kissing viewer", "kissing": "kissing viewer", "imminent kiss": "kissing viewer",
                 "hug": "hugging viewer", "hugging": "hugging viewer", "mutual hug": "hugging viewer",
                 "sleeping together": "sleeping", "shared bed": "on bed", "shared blanket": "under covers"}
PARTNERED = {"holding hands", "whispering", "high five", "arm in arm", "arm hug", "sex", "passionate sex",
             "dancing", "waltz", "kiss", "hug", "kissing", "hugging", "imminent kiss", "mutual hug", "cuddling",
             "spooning", "sleeping together", "shared bed", "shared blanket", "head on another's shoulder"}


def bare(part):
    """Etiqueta sin peso ni guiones bajos, en minúsculas: «(Multiple_Girls:1.2)» -> «multiple girls»."""
    match = WEIGHTED.match(part.strip())
    text = match.group(1) if match else part
    return re.sub(r"\s+", " ", text.replace("_", " ").replace("\\", "")).strip().lower()


def people(keys):
    """Cuántas personas pide el prompt: None si no hay etiquetas de cantidad."""
    if not any(COUNT.match(key) for key in keys):
        return None
    return sum(asked(keys).values())


def gender(entry):
    """girl / boy / other según la identidad de la ficha (el prompt Danbooru de Anima no trae 1girl)."""
    tags = {bare(part) for field in ("positivo", "danbooru") for part in split(str(entry.get(field, "")))}
    return "girl" if "1girl" in tags else "boy" if "1boy" in tags else "other"


def count_tags(genders):
    tags = []
    for kind in ("girl", "boy", "other"):
        n = genders.count(kind)
        if n:
            tags.append(f"1{kind}" if n == 1 else f"{n}{kind}s" if n <= 6 else f"multiple {kind}s")
    return tags


def name_tags(entry, tags):
    """Etiquetas que nombran al personaje («shirasagi chisato» para «Chisato Shirasagi», «kaname raana» para «Rāna Kaname»)."""
    def words(text):   # sin tildes ni la serie entre paréntesis, y una sola romanización: Rāna = raana = rana
        text = unicodedata.normalize("NFKD", re.sub(r"\(.*?\)", " ", text.lower()))
        text = "".join(ch for ch in text if not unicodedata.combining(ch))
        return {re.sub(r"([aeiou])\1+", r"\1", re.sub(r"o[uh]\b|ou", "o", word)) for word in re.findall(r"\w+", text)}
    name = words(str(entry.get("nombre", "")))
    # Nombra al personaje si al menos la mitad de sus palabras están en el nombre de la ficha
    # («louise francoise le blanc de la valliere» para «Louise de La Vallière»).
    return {tag for tag in tags if name and words(tag) and 2 * len(words(tag) & name) >= len(words(tag))}


def chosen(character_text, fichas, prompt_of):
    """Fichas cuyo prompt está (casi) entero en el texto de personajes que mandó Crear.

    Si la ficha tiene una etiqueta con su nombre, esa tiene que estar: dos chicas de la misma serie con el mismo
    pelo y ojos comparten casi todo el prompt, y sin esto una contaba como elegida y la imagen pedía «2girls».
    """
    have = {bare(part) for part in split(character_text)}
    found = []
    for entry in fichas or []:
        tags = {bare(part) for part in split(prompt_of(entry))} if isinstance(entry, dict) else set()
        if len(tags) >= 3 and len(tags & have) >= 0.8 * len(tags) and name_tags(entry, tags) <= have:
            found.append((entry, tags & have, name_tags(entry, tags)))
    # Una ficha cuenta solo si aporta algo propio: su nombre, o (sin etiqueta de nombre) dos rasgos que ninguna otra
    # elegida explica. Así la variante corta de Miku dentro de la larga, una ficha repetida o la de otra chica armada
    # con rasgos de las dos elegidas no suman gente a la imagen.
    kept, covered = [], set()
    for entry, tags, names in sorted(found, key=lambda item: -len(item[1])):
        own = {tag for tag in tags - covered if not COUNT.match(tag) and tag != "adult"}
        if (own & names) if names else len(own) >= 2:
            kept.append(entry)
            covered |= tags
    found = [(entry, tags) for entry, tags, _ in found]
    return [entry for entry, _ in found if any(entry is other for other in kept)]


# Composición global. Solo etiquetas completas para conservar, por ejemplo,
# «reading manga», «window frame», «grid pattern» y «acoustic panels».
LAYOUT = REPEATS | {
    "comic", "comic page", "comic strip", "comic panels", "manga", "manga page",
    "manga panels", "4koma", "4-koma", "yonkoma", "panels", "multiple panels",
    "panel layout", "panel borders", "split view", "split-screen", "split image",
    "collage", "montage", "grid", "image grid", "photo grid", "contact sheet",
    "diptych", "triptych", "inset", "inset panel", "zoom layer", "zoomed inset",
    "character turnaround", "model sheet", "expression chart", "multiple angles",
    "multiple shots", "multiple frames", "duplicate character", "same character twice",
}
LAYOUT_NEGATIVE = ("comic", "4koma", "multiple panels", "image grid", "collage",
                   "zoom layer", "inset", "reference sheet", "duplicate character")


def single_composition(positive, negative):
    """Último control en el grafo, después de los ajustes de estilo y de la ficha."""
    parts, keys = [], set()
    for part in split(positive):
        key = bare(part)
        if key in LAYOUT or (COUNT.fullmatch(key) or key == "solo") and key in keys:
            continue
        parts.append(part)
        keys.add(key)
    alone = people(keys) == 1 or ("solo" in keys and people(keys) is None)
    # Turbo con CFG 1 solo recibe la indicación positiva. Una escena de grupo
    # comparte el encuadre sin cambiar la cantidad ni la pose de cada persona.
    anchor = "one person in a single continuous scene" if alone else "one continuous scene"
    if anchor not in keys:
        at = max((i + 1 for i, part in enumerate(parts)
                  if COUNT.fullmatch(bare(part)) or bare(part) == "solo"), default=0)
        parts.insert(at, anchor)
    negatives = split(negative)
    have = {bare(part) for part in negatives}
    negatives.extend(tag for tag in (*NEGATIVE_ALWAYS, *LAYOUT_NEGATIVE) if tag not in have)
    return ", ".join(parts), ", ".join(negatives)


def no_clones(positive, negative, genders=(), natural=False):
    """genders: girl/boy/other de cada personaje elegido; completa la cantidad si el prompt no la trae.

    natural: el modelo entiende frases (Anima): con varias personas se aclara que cada una tiene su propio cuerpo.
    """
    # Una misma cuenta repetida por ficha y escena no significa otra persona.
    parts, seen_counts = [], set()
    for part in split(positive):
        key = bare(part)
        if COUNT.fullmatch(key):
            if key in seen_counts:
                continue
            seen_counts.add(key)
        parts.append(part)
    keys = [bare(part) for part in parts]
    count = people(keys)
    clamped = False
    if genders and count is not None and count > len(genders):
        parts, keys, count, clamped = fewer_people(parts, keys, list(genders))
    if genders and (count is None or count < len(genders)):
        # Menos gente que fichas elegidas: manda la cuenta de las fichas (una «1girl» suelta de una ficha vieja).
        kept = [(part, key) for part, key in zip(parts, keys) if not COUNT.match(key) and key != "solo"]
        parts, keys = [part for part, _ in kept], [key for _, key in kept]
        added = count_tags(list(genders))
        added = added if len(genders) == 1 else [f"({tag}:1.2)" for tag in added]
        parts, keys = added + parts, [bare(tag) for tag in added] + keys
        count = len(genders)
    if count is None:
        return positive, negative
    kept = [(part, key) for part, key in zip(parts, keys) if key not in REPEATS]
    if count == 1:
        kept = [(part, key) for part, key in kept if key != "solo"]
        if genders:
            kept = just_one(kept, clamped)
        anchor = next((i for i, (_, key) in enumerate(kept) if COUNT.match(key)), -1)
        kept.insert(anchor + 1, (SOLO, "solo"))
    else:
        kept = [(part, key) for part, key in kept if key not in ("solo", "solo focus")]
        anchor = max((i for i, (_, key) in enumerate(kept) if COUNT.match(key)), default=-1)
        keys = {key for _, key in kept}
        added = []
        if natural:
            added.append((f"{NUMBERS.get(count, 'several')} separate people, each with their own complete body, "
                          "two arms and two legs, bodies not merged", "separate"))
        if not keys & (PARTNERED | TOUCHING) and "side-by-side" not in keys:
            added.append(("side-by-side", "side-by-side"))
        kept[anchor + 1:anchor + 1] = added
    extra = NEGATIVE_ALWAYS + (NEGATIVE_SINGLE if count == 1 else NEGATIVE_GROUP)
    have = {bare(part) for part in split(negative)}
    negative = ", ".join(split(negative) + [tag for tag in extra if tag not in have])
    return ", ".join(part for part, _ in kept), negative


def asked(keys):
    """Cuántas personas de cada tipo pide el prompt: «multiple girls» es al menos 2 y no suma a «2girls»."""
    total, multiple = {"girl": 0, "boy": 0, "other": 0}, set()
    for key in keys:
        match = COUNT.match(key)
        if match and match.group(1) == "multiple":
            multiple.add(match.group(2))
        elif match:
            total[match.group(2)] += int(match.group(1))
    return {kind: max(n, 2) if kind in multiple else n for kind, n in total.items()}


def fewer_people(parts, keys, genders):
    """Ajusta a las fichas la gente de cada tipo que sobra: dos chicas pedidas con una sola ficha de chica dan una sola.

    Un tipo que ninguna ficha tiene queda como está (la ficha de una chica con «1boy» sigue siendo una pareja).
    Devuelve también si hubo que quitar gente.
    """
    total = asked(keys)
    limit = {kind: genders.count(kind) for kind in total}
    if not any(total[kind] for kind in total if limit[kind]):
        # La escena no cuenta a nadie del tipo de las fichas (Kagamine Len con «Pareja yuri» pedía «2girls»): la gente
        # que pide es el personaje mal contado y saldría copiando sus rasgos. Quedan solo las fichas.
        final = limit
    elif not any(limit[kind] and total[kind] > limit[kind] for kind in total):
        return parts, keys, people(keys), False
    else:
        final = {kind: min(total[kind], limit[kind]) if limit[kind] else total[kind] for kind in total}
    alone = sum(final.values()) == 1
    # Quedan varias: fuera lo que pide más gente (trío, grupo). Queda una: de la pareja se encarga just_one.
    kept = [(part, key) for part, key in zip(parts, keys)
            if not COUNT.match(key) and key != "solo focus" and (alone or not CROWD_WORDS.search(key))]
    added = count_tags([kind for kind in ("girl", "boy", "other") for _ in range(final[kind])])
    added = added if alone else [f"({tag}:1.2)" for tag in added]
    parts = added + [part for part, _ in kept]
    keys = [bare(tag) for tag in added] + [key for _, key in kept]
    return parts, keys, sum(final.values()), True


def just_one(kept, clamped):
    """Una sola persona en la imagen: la pareja o el grupo que pide la escena pasa a ser quien mira (pov).

    «Pareja yuri», «noche apasionada con su pareja» o «Durmiendo juntas» con una sola ficha dibujaban a la otra como
    copia del personaje. Besos y abrazos solo se vuelven hacia el espectador si la escena pedía a otra persona
    (con una sola chica «hug» puede ser abrazar un peluche).
    """
    result, partnered = [], False
    for part, key in kept:
        if clamped and key in TOWARD_VIEWER or key in ("sleeping together", "shared bed", "shared blanket"):
            part = key = TOWARD_VIEWER[key]
            partnered = True
        elif key in GROUP or GROUP_WORDS.search(key):
            partnered = True
            continue
        elif clamped and key in PARTNERED:
            partnered = True
        if key not in {other for _, other in result}:
            result.append((part, key))
    if partnered and "pov" not in {key for _, key in result}:
        result.append(("pov", "pov"))
    return result
