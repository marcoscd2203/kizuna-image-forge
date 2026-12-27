"""Imágenes de internet para armar un dataset de LoRA desde cero (Danbooru, solo contenido general/sensible).

search_images("Romelia", 30, add) busca el personaje, baja las mejores imágenes de una sola persona y las guarda
con su descripción (etiquetas generales, sin las del personaje: el disparador las reemplaza al entrenar).
"""

import hashlib
import io
import json
import re
from collections import Counter
from pathlib import Path
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

from puente.danbooru import AGENT
from puente.refinador import DANBOORU, plain, same_character, web_character, year_of

MAX_IMAGES = 80
DEADLINE = 22          # segundos en total: el celular espera 30 s
MIN_SIDE = 640
MAX_BYTES = 4_000_000
SKIP = {"comic", "4koma", "monochrome", "greyscale", "sketch", "lineart", "multiple_views", "chibi", "cosplay",
        "photo_(medium)", "ai-generated", "ai-assisted", "text_focus", "character_sheet", "reference_sheet",
        "variations", "collage", "split_screen", "silhouette", "pixel_art", "3d", "faceless", "out_of_frame",
        "loli", "shota", "child", "aged_down", "foot_focus", "ass_focus", "thigh_focus", "leg_focus", "breast_focus",
        "ass", "feet", "soles", "pantyshot", "panties", "underwear", "cleavage", "censored", "nude", "bikini",
        # el diseño tiene que verse claro: nada de figuras diminutas, paletas limitadas, parodias ni cartas
        "parody", "meme", "very_wide_shot", "wide_shot", "scenery", "limited_palette", "partially_colored",
        "spot_color", "tarot", "upside-down", "blurry", "dark", "fisheye", "head_out_of_frame", "cropped_torso",
        "too_many", "mosaic_censoring", "western_comics_(style)"}
# Texto, firmas y marcos: si la imagen los trae, la LoRA los ata al disparador y los escribe en todas las escenas
# (Alina salía con «Congratulations» garabateado). Con Anima Turbo el negativo no influye: hay que dejarlos afuera.
SKIP |= {"signature", "artist_name", "twitter_username", "patreon_username", "pixiv_username", "watermark",
         "web_address", "dated", "text", "english_text", "japanese_text", "chinese_text", "korean_text",
         "speech_bubble", "thought_bubble", "spoken_heart", "character_name", "copyright_name", "copyright_notice",
         "logo", "company_name", "border", "white_border", "black_border", "outside_border", "framed",
         "letterboxed", "pillarboxed", "happy_birthday", "happy_new_year", "happy_valentine", "happy_halloween",
         "merry_christmas", "congratulations", "announcement_celebration", "milestone_celebration",
         "character_birthday", "thank_you", "countdown", "translated", "subtitled", "sound_effects", "title",
         "qr_code", "autograph", "song_name", "lyrics", "speech_bubble_tail"}
# Solo una firma o un usuario (van en un borde): la imagen entra al final de la lista y el entrenador le recorta ese
# borde (entrenar_lora.sin_texto); si el recorte no la limpia, la aparta.
SIGNED = {"signature", "artist_name", "twitter_username", "patreon_username", "pixiv_username", "watermark",
          "web_address", "dated"}
VARIANTS = {"alternate_costume", "alternate_hairstyle", "alternate_hair_color", "alternate_eye_color",
            "alternate_universe", "age_progression", "age_regression", "aged_up", "genderbend",
            "fusion", "costume_switch", "style_parody", "official_alternate_costume",
            "official_alternate_hairstyle", "official_alternate_hair_length"}
OFFICIAL = {"official_art", "anime_screencap", "anime_screenshot", "game_cg", "official_wallpaper", "promotional_art",
            "key_visual"}
# Búsquedas propias del diseño original, antes que la general: en un personaje popular las primeras páginas de
# «personaje solo» son fan art reciente y el arte oficial (Horikita tiene 94) no llegaba a entrar.
OFFICIAL_QUERIES = ("anime_screenshot", "official_art", "anime_coloring")
OFFICIAL_PAGES = 3
OFFICIAL_SHEET = 3   # con tantas imágenes del anime, la ficha (colores, rasgos y ropa) sale solo de ellas
ANIME_STYLE = {"anime_coloring"}   # dibujado como el anime (arte del estudio o fan art que lo imita)
ANIME = {"anime_screencap", "anime_screenshot", "key_visual"}
# El «official_art» de Danbooru junta todo lo oficial: en una obra con novela o manga, la mayoría son ilustraciones
# del libro, con otro diseño (Kei con ojos azules, medias negras y la chaqueta en la cintura).
PRINTED = {"novel_illustration", "novel_cover", "cover", "cover_page", "scan", "magazine_scan", "manga_cover",
           "light_novel", "official_comic"}


def tier(post):
    """0 del anime (capturas y arte del estudio), 1 oficial de otro medio (novela, manga, juego), 2 fan art con el
    coloreado del anime, 3 el resto del fan art. La búsqueda y la ficha van en ese orden."""
    tags = post_tags(post)
    if tags & ANIME or (tags & OFFICIAL and tags & ANIME_STYLE and not tags & PRINTED):
        return 0
    if tags & OFFICIAL:
        return 1
    return 2 if tags & ANIME_STYLE else 3
COVERAGE = ("full_body", "upper_body", "portrait", "from_behind", "from_side")
NOISE = {"solo", "highres", "absurdres", "commentary", "commentary_request", "english_commentary", "translated",
         "signature", "watermark", "artist_name", "web_address", "dated", "twitter_username"}
# «simple_background» se queda en la descripción: si se borra, la LoRA ata el fondo liso al disparador y después no
# obedece el fondo de Escena. Utilería del traje: solo se nombra en las imágenes que la muestran; pegada en todas, la
# LoRA la fija al personaje (la espada y la cuerda aparecían también en la playa).
PROP = re.compile(r"(^|_)(sword|katana|sheath|sheathed|scabbard|weapon|gun|rifle|staff|spear|polearm|shield|rope|"
                  r"shimenawa|mask|holding|bag|umbrella|instrument|microphone|book|fan|pocket_watch|magnifying_glass|stethoscope)($|_)")


class WebImagesError(Exception):
    pass


def _get(path, params, timeout=8):
    url = f"{DANBOORU}{path}?{urlencode(params)}"
    for attempt in (1, 2):
        try:
            with urlopen(Request(url, headers={"User-Agent": AGENT}), timeout=timeout) as response:
                return json.loads(response.read(8_000_000))
        except (TimeoutError, URLError) as error:
            # Danbooru a veces tarda en la primera página: un reintento evita perder toda la búsqueda
            if attempt == 2 or (isinstance(error, URLError) and not isinstance(error.reason, TimeoutError)):
                raise


def _download(url, timeout=12):
    with urlopen(Request(url, headers={"User-Agent": AGENT}), timeout=timeout) as response:
        return response.read(MAX_BYTES + 1)


def caption(post, character, series, sheet=None):
    """Etiquetas generales legibles, sin el personaje ni la serie (el entrenador antepone el disparador).

    Con la ficha del personaje, los rasgos corroborados y el cuerpo van iguales en todas las descripciones: así
    quedan atados al disparador y no varían de una imagen a otra (un fan art más voluptuoso no cambia el diseño).
    """
    own = set(character.split("_")) | {character, series}
    tags = []
    for tag in post.get("tag_string_general", "").split():
        if tag in NOISE or tag in own or (sheet and (tag in SIZE or tag in BODY_DRIFT)):
            continue
        tags.append(tag)
    subjects = [tag for tag in tags if tag in {"1girl", "1boy", "1other"}]
    present = set(post.get("tag_string_general", "").split())
    # La ropa del diseño solo se nombra en las imágenes que la muestran: pegada en todas (también en el fan art con
    # otra ropa o la chaqueta en la cintura), la LoRA ataba al disparador lo que el fan art repite y no el diseño.
    fixed = [*sheet["cuerpo"], *sheet["rasgos"], *(tag for tag in sheet["ropa"] if tag in present)] if sheet else []
    details = [tag for tag in tags if tag not in subjects and tag != "adult" and tag not in fixed]
    # Danbooru las da en orden alfabético: cortar así perdía «very_long_hair» o «white_shirt». Primero el aspecto
    # (pelo, ojos, ropa), después pose, encuadre y fondo; el entrenador las ordena y acorta para Anima.
    details.sort(key=lambda tag: not (LOOK.search(tag) and tag not in NOT_LOOK))
    return ", ".join(dict.fromkeys([*subjects, "adult", "solo", *fixed, *details][:40]))


LOOK = re.compile(r"(^|_)(hair|bangs|ponytail|twintails|braids?|bun|sidelocks|ahoge|ears|horns|tail|wings|halo|eyes|"
                  r"pupils|heterochromia|skin|mole|freckles|scar|tattoo|fang|breasts|dress|shirt|skirt|shorts|pants|"
                  r"jacket|coat|cape|cloak|uniform|kimono|hoodie|sweater|vest|apron|armor|gloves|sleeves|thighhighs|"
                  r"pantyhose|socks|kneehighs|boots|shoes|hat|cap|beret|hood|ribbon|bow|bowtie|necktie|tie|choker|"
                  r"hairband|hairclip|headband|headwear|hairpin|scrunchie|earrings|necklace|glasses|eyepatch|scarf|"
                  r"collar|belt|leotard|bodysuit|serafuku|hakama|tiara|crown|veil)($|_)")
NOT_LOOK = {"looking_at_viewer", "hair_between_eyes", "closed_eyes", "half-closed_eyes", "one_eye_closed",
            "hand_in_own_hair", "hair_ornament", "hand_on_own_hip", "open_clothes", "long_sleeves", "short_sleeves",
            "wide_sleeves", "sleeves_past_wrists", "puffy_sleeves", "breasts", "medium_breasts", "covered_navel"}
ROPA_TAG = re.compile(r"(^|_)(dress|shirt|skirt|miniskirt|shorts|pants|jacket|coat|cape|cloak|uniform|kimono|"
                      r"hoodie|sweater|vest|apron|armor|gloves|sleeves|thighhighs|thighhigh|pantyhose|socks|"
                      r"kneehighs|kneehigh|strap|boots|shoes|sneakers|hats?|cap|beret|deerstalker|capelet|hood|ribbon|bow|bowtie|necktie|tie|choker|"
                      r"earrings|necklace|scarf|collar|belt|leotard|bodysuit|serafuku|hakama|tiara|crown|veil|ascot|"
                      r"wristband|cuffs|legwear|footwear|headwear|brooch|bracelet|jeans|leggings|trousers|cardigan|blouse|sandals|"
                      r"loafers|heels|slippers|camisole|overalls|"
                      r"double-breasted|plaid|waist|neckerchief|sailor)($|_)")
SIZE = {"small_breasts", "medium_breasts", "large_breasts", "huge_breasts", "flat_chest", "gigantic_breasts"}
BODY_DRIFT = {"curvy", "plump", "thick_thighs", "wide_hips", "mature_female", "breasts", "cleavage", "sideboob",
              "underboob", "skindentation", "muscular_female", "toned"}
COLORS = ("aqua|black|blonde|blue|brown|green|grey|orange|pink|purple|red|silver|white|yellow|light_blue|"
          "light_brown|dark_blue|light_purple|dark_green")
HAIR_COLOR = re.compile(rf"^({COLORS})_hair$")
EYE_COLOR = re.compile(rf"^({COLORS})_eyes$")


def post_tags(post):
    return set(post.get("tag_string_general", "").split()) | set(post.get("tag_string_meta", "").split())


def design_match(post, character, series, outfit="", costume=""):
    tags = post_tags(post)
    characters = set(post.get("tag_string_character", "").split())
    # las etiquetas implicadas (yuki_miku_(2027) → yuki_miku → hatsune_miku) y la mascota de la versión no son otro
    # personaje: sin esto, todas las imágenes de una versión con año quedaban afuera
    allowed = same_character(character)
    excluded = (SKIP - SIGNED) | VARIANTS
    if character == PEKORA_TAG:
        allowed.add("don-chan_(usada_pekora)")
        allowed.add(PEKORA_COSTUMES[outfit])
        if PEKORA_COSTUMES[outfit] not in characters:
            return False
        if outfit != "original":
            excluded = excluded - {"alternate_costume", "alternate_hairstyle", "official_alternate_costume",
                                   "official_alternate_hairstyle"}
    elif costume:
        # el traje oficial por defecto es una etiqueta de personaje en Danbooru: solo ese diseño
        allowed.add(costume)
        if costume not in characters:
            return False
    return (post.get("rating") in ("g", "s") and not post.get("is_deleted") and not post.get("is_banned")
            and character in characters and characters <= allowed and "solo" in tags and not tags.intersection(excluded)
            and (not series or series in post.get("tag_string_copyright", "").split()))


ROMELIA_SITE = "https://romelia-senki.com/character/"
ROMELIA_TAG = "romelia_von_graham"
ROMELIA_SERIES = "romelia_senki:_maou_wo_taoshita_ato_mo_jinrui_yabasou_dakara_guntai_soshiki_shita"


PEKORA_TAG = "usada_pekora"
PEKORA_COSTUMES = {
    "original": "usada_pekora_(1st_costume)",
    "ano-nuevo": "usada_pekora_(new_year)",
    "prisionera": "usada_pekora_(prisoner)",
}
PEKORA_SITE = "https://hololive.hololivepro.com/en/talents/usada-pekora/"
PEKORA_VISUAL = "https://hololive.hololivepro.com/wp-content/uploads/2020/06/Usada-Pekora_pr-img_01.webp"
OFFICIAL_PROFILES = {ROMELIA_TAG: ROMELIA_SITE, PEKORA_TAG: PEKORA_SITE}


def character_source(query):
    if plain(query) in {"romelia", "romelia von graham", "romelia graham"}:
        return ROMELIA_TAG, ROMELIA_SERIES, ()
    if plain(query) in {"pekora", "usada pekora", "usada pekota", "pekora usada"}:
        return PEKORA_TAG, "hololive", ()
    found = web_character(query)
    if not found and year_of(plain(query)):
        # «Hatsune Miku Snow 2027»: si Danbooru no tiene esa versión, nada; nunca hatsune_miku con todos sus diseños
        return None
    if not found:
        # escrito distinto que en Danbooru (orden japonés, apodo, nombre alternativo, otro idioma, con la serie):
        # los nombres de AniList, y solo si el personaje de Danbooru es de la misma obra
        from puente.fuentes_extra import guesses, resolve, series_words
        wanted = series_words(resolve(query)) if resolve(query)["serie"] else set()
        for name in guesses(query):
            found = web_character(name)
            have = set(re.split(r"[_():\s]+", " ".join(found[:2]))) if found else set()
            if found and (not wanted or wanted & have):
                break
            found = None
    return found


def reference_links(character, series):
    name = character.split("_(", 1)[0].replace("_", " ")
    title = series.replace("_", " ") if series else ""
    pinterest = "https://www.pinterest.com/search/pins/?" + urlencode({"q": f"{name} {title} character design"})
    search = "https://www.google.com/search?" + urlencode({"q": f"{name} {title} official character profile"})
    return {"ficha_oficial": OFFICIAL_PROFILES.get(character, ""),
            "buscar_ficha": search, "pinterest": pinterest}


def official_visual(character):
    if character == PEKORA_TAG:
        return PEKORA_VISUAL
    if character != ROMELIA_TAG:
        return None
    request = Request(urljoin(ROMELIA_SITE, "chara_data.php"), headers={"User-Agent": AGENT})
    with urlopen(request, timeout=4) as response:
        data = json.loads(response.read(512_000))
    for entry in data.get("charas", []):
        if plain(entry.get("name_en", "")) != "romelia von graham":
            continue
        for visual in entry.get("images", {}).get("visuals", []):
            url = urljoin(ROMELIA_SITE, visual.get("image", ""))
            if urlsplit(url).hostname == urlsplit(ROMELIA_SITE).hostname:
                return url
    return None


def official_caption(character):
    if character == PEKORA_TAG:
        return ("usada_pekora_(1st_costume), 1girl, adult, solo, orange_eyes, blue_hair, white_hair, "
                "two-tone_hair, twin_braids, rabbit_ears, carrot_hair_ornament, white_dress, "
                "fur-trimmed_dress, detached_sleeves, black_gloves, pantyhose, full_body, standing")
    return "1girl, adult, solo, full_body, standing"


def inspect_image(data, min_side=MIN_SIDE):
    from PIL import Image, ImageOps
    if len(data) > MAX_BYTES:
        raise ValueError("Imagen demasiado grande.")
    with Image.open(io.BytesIO(data)) as image:
        if (min(image.size) < min_side or image.width * image.height > 25_000_000
                or getattr(image, "is_animated", False)):
            raise ValueError("Dimensiones o formato de imagen inválidos.")
        image = ImageOps.exif_transpose(image)
        image.load()
        rgba = image.convert("RGBA")
        bounds = rgba.getchannel("A").getbbox()
        if bounds is None:
            raise ValueError("Imagen transparente.")
        rgba = rgba.crop(bounds)
        rgb = Image.new("RGB", rgba.size, "white")
        rgb.paste(rgba, mask=rgba.getchannel("A"))
        small = rgb.resize((9, 8), Image.Resampling.LANCZOS)
        gray = list(small.convert("L").getdata())
        if max(gray) - min(gray) < 12:
            raise ValueError("Imagen sin detalle visible.")
        visual = sum((gray[y * 9 + x] > gray[y * 9 + x + 1]) << (y * 8 + x)
                     for y in range(8) for x in range(8))
        color = small.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
        return visual, rgb.width / rgb.height, color


# ---------------------------------------------------------------------------------------------------------------
# Ficha del personaje: lo que dicen las fuentes, corroborado con las imágenes
SAFEBOORU = "https://safebooru.org/index.php"
WIKI_LINK = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")
WIKI_URL = re.compile(r'"[^"]+":(https?://[^\s\]]+)')
COSTUME_LINK = re.compile(r"\[\[([^\]|]*\((?:1st|first|original|default)[ _]costume\))", re.IGNORECASE)
CORROBORATION = 0.1    # un rasgo de la wiki tiene que verse en al menos el 10 % de las imágenes del diseño
CONSENSUS = 0.6        # sin wiki, solo entra lo que muestra la mayoría
BODY = {"small": ["small_breasts"], "medium": ["medium_breasts"], "large": ["large_breasts"]}
BODY_NEGATIVE = {"small": "large_breasts, huge_breasts, gigantic_breasts, curvy, wide_hips, thick_thighs",
                 "medium": "huge_breasts, gigantic_breasts",
                 "large": "flat_chest, small_breasts"}
_sheets = {}


def _wiki(tag):
    try:
        data = _get(f"/wiki_pages/{tag}.json", {}, timeout=6)
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        return ""
    return data.get("body", "") if isinstance(data, dict) else ""


def _intro(body):
    """La descripción del aspecto: lo que está antes de las listas de trajes y de las secciones."""
    lines = []
    for line in body.splitlines():
        if line.lstrip().startswith(("h4.", "h5.", "h6.", "* !", "* [[")):
            break
        lines.append(line)
    return "\n".join(lines)


def _wiki_tags(text):
    """Etiquetas generales que la wiki enlaza al describir el diseño (pelo, ojos, ropa...)."""
    names = list(dict.fromkeys(m.strip().lower().replace(" ", "_") for m in WIKI_LINK.findall(text)))[:90]
    if not names:
        return []
    rows = _get("/tags.json", {"search[name_comma]": ",".join(names), "limit": 100,
                               "only": "name,category,post_count"}, timeout=6)
    general = {row["name"] for row in rows if isinstance(row, dict) and row.get("category") == 0
               and (row.get("post_count") or 0) >= 50}
    blocked = NOISE | SKIP | NOT_LOOK | SIZE | BODY_DRIFT | VARIANTS | OFFICIAL | {"virtual_youtuber"}
    return [name for name in names if name in general and name not in blocked]


def _costume(character, body):
    """Etiqueta del traje oficial por defecto (p. ej. hoshimachi_suisei_(1st_costume)), si Danbooru la tiene."""
    if character == PEKORA_TAG:
        return PEKORA_COSTUMES["original"]
    match = COSTUME_LINK.search(body)
    name = match.group(1).strip().lower().replace(" ", "_") if match else f"{character}_(1st_costume)"
    try:
        rows = _get("/tags.json", {"search[name]": name, "only": "name,category,post_count"}, timeout=6)
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        return ""
    return name if rows and rows[0].get("category") == 4 and (rows[0].get("post_count") or 0) >= 30 else ""


def _safebooru(character):
    """Frecuencia de etiquetas en Safebooru: segunda fuente para corroborar colores de pelo y ojos."""
    url = SAFEBOORU + "?" + urlencode({"page": "dapi", "s": "post", "q": "index", "json": 1, "limit": 200,
                                       "tags": f"{character} solo -multiple_views -alternate_costume"})
    with urlopen(Request(url, headers={"User-Agent": AGENT}), timeout=6) as response:
        rows = json.loads(response.read(4_000_000) or b"[]")
    counts = {}
    for row in rows if isinstance(rows, list) else []:
        for tag in set(str(row.get("tags", "")).split()):
            counts[tag] = counts.get(tag, 0) + 1
    total = max(1, len(rows) if isinstance(rows, list) else 0)
    return {tag: n / total for tag, n in counts.items()}, len(rows) if isinstance(rows, list) else 0


def _top(freq, pattern):
    found = sorted(((n, tag) for tag, n in freq.items() if pattern.match(tag)), reverse=True)
    return found[0][1] if found else ""


def _body(posts):
    """Proporciones del diseño por votación, con el arte oficial pesando el triple."""
    votes = {"small": 0, "medium": 0, "large": 0}
    for post in posts:
        tags = post_tags(post)
        weight = 3 if tags & OFFICIAL else 1
        if tags & {"flat_chest", "small_breasts"}:
            votes["small"] += weight
        elif "medium_breasts" in tags:
            votes["medium"] += weight
        elif tags & {"large_breasts", "huge_breasts", "gigantic_breasts"}:
            votes["large"] += weight
    if sum(votes.values()) < 3:
        return ""
    return max(votes, key=lambda key: (votes[key], key == "medium"))


def character_sheet(character, series):
    """Ficha armada desde varias fuentes: wiki del personaje y de su traje oficial (Danbooru), arte oficial y
    referencias del traje, y Safebooru para corroborar los colores. Cada rasgo de la wiki tiene que verse en las
    imágenes del diseño; las proporciones salen de una votación. Se guarda en memoria mientras el puente corre."""
    if character in _sheets:
        return _sheets[character]
    body_text = _wiki(character)
    costume = _costume(character, body_text)
    costume_text = _wiki(costume) if costume and character != PEKORA_TAG else ""
    query = {"outfit": "original"} if character == PEKORA_TAG else {"costume": costume}
    posts = candidates(character, 60, series, pages=2, **query)
    if len(posts) < 10 and costume and character != PEKORA_TAG:
        costume, costume_text = "", ""
        posts = candidates(character, 60, series, pages=2)
    main, others = ("", set()) if costume or character == PEKORA_TAG else traje_habitual(posts)
    alternates = [post for post in posts if post["id"] in others]
    posts = [post for post in posts if post["id"] not in others] or posts
    # Con arte oficial suficiente, la ficha sale solo de él: el fan art tiñe ojos y medias a gusto y repite variantes
    # (la chaqueta de Kei atada a la cintura) que por mayoría pasaban a ser el diseño. Si no alcanza, pesa ×3.
    del_anime = [post for post in posts if tier(post) == 0]
    oficiales = [post for post in posts if tier(post) <= 1]
    base = (del_anime if len(del_anime) >= OFFICIAL_SHEET else oficiales if len(oficiales) >= OFFICIAL_SHEET + 1
            else posts)
    peso = (3, 2, 1, 1)   # el anime pesa más que lo oficial de otro medio y eso más que el fan art
    weight = sum(peso[tier(post)] for post in base) or 1
    freq = {}
    for post in base:
        for tag in post_tags(post):
            freq[tag] = freq.get(tag, 0) + peso[tier(post)] / weight
    sources = ([f"Danbooru: {len(del_anime)} imágenes del anime"] if base is del_anime
               else [f"Danbooru: {len(oficiales)} imágenes oficiales"] if base is oficiales
               else ["Danbooru: imágenes del diseño original"])
    try:
        traits = [tag for tag in _wiki_tags(_intro(body_text)) if freq.get(tag, 0) >= CORROBORATION]
        outfit = [tag for tag in _wiki_tags(_intro(costume_text)) if freq.get(tag, 0) >= CORROBORATION]
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        traits, outfit = [], []
    if body_text:
        sources.append("Danbooru: wiki del personaje")
    if costume_text:
        sources.append(f"Danbooru: wiki del traje oficial ({costume})")
    own = set(character.split("_")) | {character, series}
    for tag, n in sorted(freq.items(), key=lambda item: -item[1]):
        if (n >= CONSENSUS and LOOK.search(tag) and tag not in own and tag not in NOT_LOOK and tag not in SIZE
                and tag not in traits and tag not in outfit and tag not in NOISE):
            traits.append(tag)
    hair, eyes = _top(freq, HAIR_COLOR), _top(freq, EYE_COLOR)
    agreement = None
    try:
        other, count = _safebooru(character)
        if count >= 10:
            sources.append(f"Safebooru: {count} imágenes")
            agreement = all(not tag or other.get(tag, 0) >= 0.3 for tag in (hair, eyes))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        pass
    for tag in (hair, eyes):
        if tag and tag not in traits:
            traits.insert(0, tag)
    if eyes and freq.get("heterochromia", 0) < CORROBORATION:
        # un solo color de ojos, el más visto: Mariya salía con «brown_eyes» y «yellow_eyes» a la vez
        traits = [t for t in traits if t == eyes or not EYE_COLOR.search(t)]
    if main:
        # la ropa del traje habitual: lo que lleva la mayoría de las imágenes con ese traje (la wiki rara vez la nombra)
        dressed = [post for post in base if outfit_title(post_tags(post)) == main] or \
                  [post for post in posts if outfit_title(post_tags(post)) == main]
        worn_count = Counter(tag for post in dressed for tag in post_tags(post))
        for tag, n in worn_count.most_common():
            if (n * 100 >= len(dressed) * 35 and (ROPA_TAG.search(tag) or tag in OUTFIT_EXTRA) and "hair" not in tag
                    and tag not in NOISE and tag not in outfit and tag not in traits and not OUTFIT_ACTION.search(tag)):
                outfit.append(tag)
    size = _body(posts)
    links = WIKI_URL.findall(body_text)
    profile = re.search(r"!post #(\d+)", costume_text or body_text)
    # lo que va en el pelo (moños, broches) es del personaje; la ropa es lo que cambian las opciones de escena
    # (la utilería del traje también: espada, cuerda, máscara; si queda en rasgos, se pega en todas las imágenes)
    worn = [t for t in [*outfit, *traits]
            if (ROPA_TAG.search(t) or PROP.search(t) or outfit_title({t}) or t in OUTFIT_EXTRA
                or t.startswith(("zettai", "japanese_clothes", "pom_pom"))) and "hair" not in t]
    # un traje alternativo nunca queda en la ficha (ni como rasgo ni como ropa): va a la lista de trajes
    off = {t for post in alternates for t in post_tags(post) if outfit_title({t})}
    traits = [t for t in traits if t not in off and not t.startswith("pom_pom")]
    worn = [t for t in worn if t not in off and not t.startswith("pom_pom")]
    sheet = {"traje": costume, "rasgos": [t for t in [*traits, *outfit] if t not in worn][:18],
             "ropa": list(dict.fromkeys(worn))[:20],
             "cuerpo": BODY.get(size, []), "negativo": BODY_NEGATIVE.get(size, ""), "pelo": hair, "ojos": eyes,
             "coinciden": agreement, "fuentes": sources, "referencias": len(posts),
             "oficiales": sum(1 for post in posts if post_tags(post) & OFFICIAL),
             "habitual": main, "alternativas": sorted(others),
             "perfil": int(profile.group(1)) if profile else 0,
             "enlaces": [url for url in links if "danbooru" not in url][:3]}
    _sheets[character] = sheet
    return sheet


def color_conflict(post, sheet):
    """Imagen con otro color de pelo u ojos que la ficha (versión alternativa mal etiquetada): no sirve."""
    tags = post_tags(post)
    for wanted, pattern in ((sheet["pelo"], HAIR_COLOR), (sheet["ojos"], EYE_COLOR)):
        colors = {tag for tag in tags if pattern.match(tag)}
        if wanted and colors and wanted not in colors:
            return True
    return False


def profile_image(post_id):
    """Imagen oficial de perfil del traje que enlaza la wiki (la «ficha» del diseño), si es apta."""
    post = _get(f"/posts/{post_id}.json", {"only": "id,rating,file_ext,file_url,large_file_url,file_size,"
                                                   "tag_string_general,tag_string_meta"}, timeout=6)
    if (post.get("rating") not in ("g", "s") or post.get("file_ext") not in ("jpg", "jpeg", "png", "webp")
            or post_tags(post) & (SKIP - {"character_sheet", "reference_sheet"})):
        return None
    return post.get("large_file_url") if (post.get("file_size") or 0) > MAX_BYTES else post.get("file_url")


def palette(data):
    """Paleta del dibujo: colores (12 tonos × 3 brillos) más grises, sin sombras. Sirve para comparar cada
    imagen con el diseño oficial: un fan art con otros colores, en gris o casi a oscuras no representa al personaje."""
    from PIL import Image
    with Image.open(io.BytesIO(data)) as image:
        image = image.convert("RGB")
        image.thumbnail((128, 128))
        raw = image.convert("HSV").tobytes()
    bins, total = [0] * 39, 0
    for i in range(0, len(raw), 3):
        hue, sat, val = raw[i], raw[i + 1], raw[i + 2]
        if val < 40:
            continue
        bins[36 + min(2, val // 86) if sat < 40 else (hue * 12 // 256) * 3 + min(2, val // 86)] += 1
        total += 1
    return [n / max(1, total) for n in bins]


def resemblance(a, b):
    return sum(min(x, y) for x, y in zip(a, b))


def base_description(query):
    """Descripción base del personaje: 1girl/1boy, solo, cuerpo, rasgos fijos y ropa del diseño original.

    Sale de la ficha corroborada (wiki del personaje y del traje, arte oficial, Safebooru). Devuelve
    {'personaje', 'serie', 'descripcion', 'negativo', 'fuentes', ...}; el nombre no va (lo reemplaza el disparador).
    """
    query = " ".join(str(query or "").split())[:100]
    if not query:
        raise WebImagesError("Escribí el nombre del personaje.")
    found = character_source(query)
    if not found:
        raise WebImagesError(f"No encontré a «{query}» en Danbooru (o no hay conexión a internet).")
    character, series, traits = found
    links = reference_links(character, series)
    try:
        sheet = character_sheet(character, series)
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
        raise WebImagesError(f"No se pudieron verificar las referencias de «{query}».") from error
    if sheet["enlaces"] and not links["ficha_oficial"]:
        links["ficha_oficial"] = sheet["enlaces"][0]
    info = {"personaje": character, "serie": series, "traje": sheet["traje"], "referencias": sheet["referencias"],
            "solo_oficiales": False, "oficiales": sheet["oficiales"], "fuentes": sheet["fuentes"],
            "coinciden": sheet["coinciden"], "negativo": sheet["negativo"], **links}
    if sheet["referencias"] < 3:
        return {**info, "descripcion": ""}
    subject = "1boy" if "1boy" in traits else "1girl"
    tags = [subject, "adult", "solo", *sheet["cuerpo"], *sheet["rasgos"], *sheet["ropa"]]
    return {**info, "descripcion": ", ".join(dict.fromkeys(tags))}


def candidates(character, wanted, series="", outfit="original", pages=5, costume=""):
    """Posts de Danbooru del personaje solo, aptos (g/s), grandes, sin cómics ni bocetos, mejor puntaje primero."""
    found, seen = [], set()
    query_tag = PEKORA_COSTUMES[outfit] if character == PEKORA_TAG else (costume or character)
    # Primero el arte oficial y las capturas del anime (Danbooru deja dos etiquetas por búsqueda: «solo» se mira
    # en cada post); después la búsqueda general completa lo que falte con fan art.
    queries = [(f"{query_tag} {tag}", OFFICIAL_PAGES) for tag in OFFICIAL_QUERIES] + [(f"{query_tag} solo", pages)]
    for tags, limit in queries:
        for page in range(1, limit + 1):
            rows = _get("/posts.json", {"tags": tags, "limit": 200, "page": page,
                                    "only": "id,rating,score,image_width,image_height,file_ext,file_size,file_url,"
                                                "large_file_url,tag_string_general,tag_string_meta,tag_string_character,tag_string_copyright,is_deleted,is_banned"})
            if not isinstance(rows, list) or not rows:
                break
            for post in rows:
                if not isinstance(post, dict) or post.get("id") in seen:
                    continue
                seen.add(post.get("id"))
                if (not design_match(post, character, series, outfit, costume)
                        or post.get("file_ext") not in ("jpg", "jpeg", "png", "webp")
                        or min(post.get("image_width") or 0, post.get("image_height") or 0) < MIN_SIDE
                        or not (post.get("file_url") or post.get("large_file_url"))):
                    continue
                found.append({**post, "outfit": outfit})
            if len(rows) < 200 or len(found) >= wanted * 3:
                break
        if len(found) >= wanted * 3:
            break
    found.sort(key=lambda post: (tier(post), bool(post_tags(post) & SIGNED), post.get("rating") != "g",
                                 -(post.get("score") or 0), post["id"]))
    # Adelanta encuadres distintos dentro de cada grupo de procedencia.
    ordered = []
    for level in range(4):
        group = [post for post in found if tier(post) == level]
        selected = set()
        for angle in COVERAGE:
            post = next((post for post in group if post["id"] not in selected and angle in post_tags(post)), None)
            if post:
                ordered.append(post)
                selected.add(post["id"])
        ordered.extend(post for post in group if post["id"] not in selected)
    return ordered


FORMS = re.compile(r"_\((?:dog|cat|fox|bird|animal|mascot|chibi|plush|creature|monster)\)$")


def alternate_candidates(character, series, costume, wanted, pages=2):
    """El personaje solo con OTRO traje (uniforme, casual, traje de evento…), para que la LoRA aprenda la cara y el
    pelo separados del diseño oficial: así responde a las opciones de vestimenta de Escena en lugar de volver al traje
    original. La ropa de estas imágenes se describe con sus propias etiquetas, nunca con la del diseño oficial."""
    found, seen = [], set()
    for page in range(1, pages + 1):
        rows = _get("/posts.json", {"tags": f"{character} alternate_costume", "limit": 200, "page": page,
                                    "only": "id,rating,score,image_width,image_height,file_ext,file_size,file_url,"
                                            "large_file_url,tag_string_general,tag_string_meta,tag_string_character,"
                                            "tag_string_copyright,is_deleted,is_banned"})
        if not isinstance(rows, list) or not rows:
            break
        for post in rows:
            if not isinstance(post, dict) or post.get("id") in seen:
                continue
            seen.add(post.get("id"))
            tags = post_tags(post)
            characters = set(post.get("tag_string_character", "").split())
            # solo este personaje (sus etiquetas de traje «personaje_(…)» también valen), pero no el traje oficial
            own = all(name == character or (name.startswith(character + "_(") and not FORMS.search(name))
                      for name in characters)
            if (post.get("rating") not in ("g", "s") or post.get("is_deleted") or post.get("is_banned")
                    or character not in characters or not own or (costume and costume in characters)
                    or "solo" not in tags or tags & (SKIP | (VARIANTS - {"alternate_costume", "official_alternate_costume"}))
                    or any(tag.startswith(("alternate_hair", "colored_inner_hair", "streaked_hair")) for tag in tags)
                    or (series and series not in post.get("tag_string_copyright", "").split())
                    or post.get("file_ext") not in ("jpg", "jpeg", "png", "webp")
                    or min(post.get("image_width") or 0, post.get("image_height") or 0) < MIN_SIDE
                    or not (post.get("file_url") or post.get("large_file_url"))):
                continue
            found.append({**post, "outfit": "alternativo"})
        if len(found) >= wanted * 3:
            break
    found.sort(key=lambda post: (post.get("rating") != "g", -(post.get("score") or 0), post["id"]))
    # trajes variados: primero uno de cada etiqueta de traje distinta
    first, rest, kinds = [], [], set()
    for post in found:
        kind = frozenset(post.get("tag_string_character", "").split())
        (rest if kind in kinds else first).append(post)
        kinds.add(kind)
    return (first + rest)[:wanted]


GENERIC_GARMENTS = {"long_sleeves", "short_sleeves", "sleeveless", "black_thighhighs", "white_thighhighs", "thighhighs",
                    "pleated_skirt", "skirt", "shirt", "white_shirt", "boots", "gloves", "jacket", "dress", "bow",
                    "ribbon", "frills", "black_footwear", "socks", "miniskirt"}
OUTFIT_NAMES = (("school_uniform", "Uniforme escolar"), ("serafuku", "Uniforme escolar"), ("kimono", "Kimono"),
                ("yukata", "Yukata"), ("bikini", "Verano"), ("swimsuit", "Verano"), ("maid", "Mucama"),
                ("santa", "Navidad"), ("pajamas", "Pijama"), ("hoodie", "Casual"), ("sweater", "Invierno casual"),
                ("coat", "Invierno"), ("dress", "Vestido"), ("suit", "Traje"), ("armor", "Armadura"),
                ("idol", "Idol"), ("china_dress", "Vestido chino"), ("gym_uniform", "Deportivo"),
                ("wedding_dress", "Vestido de novia"), ("plaid_dress", "Vestido a cuadros"), ("sundress", "Vestido de verano"),
                ("casual", "Casual"), ("apron", "Delantal"), ("bunny", "Conejita"), ("nurse", "Enfermera"),
                ("cheerleader", "Porrista"), ("witch", "Bruja"), ("halloween", "Halloween"), ("cardigan", "Casual"),
                ("jacket", "Casual con chaqueta"), ("shorts", "Casual con shorts"))
OUTFIT_NAMES = tuple(sorted(OUTFIT_NAMES, key=lambda item: -len(item[0])))   # «wedding_dress» antes que «dress»


# Trajes que son un diseño completo distinto (no una prenda suelta): si el personaje no tiene etiqueta de traje
# oficial, el más usado en sus imágenes es el original y los demás son alternativos. Nibutani Shinka (Chuunibyou)
# salía de porrista porque un cuarto de su fan art la dibuja así y «cheerleader» quedaba como rasgo.
DISTINCT_OUTFITS = {"Uniforme escolar", "Porrista", "Mucama", "Kimono", "Yukata", "Verano", "Navidad", "Pijama",
                    "Enfermera", "Conejita", "Bruja", "Halloween", "Vestido de novia", "Vestido chino", "Deportivo",
                    "Idol", "Armadura"}


# «dress_shirt» es una camisa: con ella el uniforme de Louise quedaba como «Vestido».
NOT_A_DRESS = re.compile(r"dress_shirt|headdress")
# Sin nombre propio, el traje se llama por su prenda principal; con accesorios solos («Earrings») no es un traje.
OUTFIT_BASICS = (("skirt", "Conjunto con falda"), ("pants", "Conjunto con pantalón"), ("jeans", "Conjunto con pantalón"),
                 ("hoodie", "Conjunto con buzo"), ("sweater", "Conjunto con suéter"), ("shirt", "Conjunto con camisa"))


def outfit_name(tags, titles=None):
    """Nombre del traje que llevan estas etiquetas («» si ninguno). titles: solo entre esos nombres."""
    tags = [NOT_A_DRESS.sub("", tag) for tag in tags]
    if "maid" in tags:   # con «maid» el delantal es parte del uniforme de mucama, no otro traje
        return "Mucama"
    return next((title for key, title in OUTFIT_NAMES
                 if (titles is None or title in titles) and any(key in tag for tag in tags)), "")


def outfit_title(tags):
    """Nombre del traje que llevan estas etiquetas, solo si es uno de los trajes completos de DISTINCT_OUTFITS."""
    # solo entre los trajes completos: un uniforme de mucama con «apron» o «dress» es «Mucama», no «Delantal»
    return outfit_name(tags, DISTINCT_OUTFITS)


def traje_habitual(posts):
    """El traje original: el que más usa en el anime. El fan art cuenta solo si no hay imágenes oficiales que lo digan
    (repite el disfraz de moda, no el de siempre)."""
    for grupo in ([p for p in posts if tier(p) == 0], [p for p in posts if tier(p) <= 1]):
        if len(grupo) > OFFICIAL_SHEET:
            main, _ = main_outfit(grupo)
            if main:
                return main, {p["id"] for p in posts if outfit_title(post_tags(p)) not in ("", main)}
    return main_outfit(posts)


def main_outfit(posts):
    """El traje de uso habitual (el más visto, en al menos un cuarto de las imágenes que llevan uno con nombre y
    en el 20 % del total) y el conjunto de imágenes con otro traje completo, que son alternativas."""
    titles = {post["id"]: outfit_title(post_tags(post)) for post in posts}
    counts = Counter(title for title in titles.values() if title)
    if not counts:
        return "", set()
    main, n = counts.most_common(1)[0]
    if n * 4 < sum(counts.values()) or n * 5 < len(posts):
        return "", set()   # sin un traje habitual claro no se descarta nada (el diseño puede no tener nombre)
    return main, {key for key, title in titles.items() if title and title != main}


OUTFIT_EXTRA = {"obi", "sash", "floral_print", "midriff", "fur_trim", "frills", "apron", "bikini", "swimsuit",
                "yukata", "pajamas", "maid", "maid_headdress", "suit", "crop_top", "tank_top", "overalls"}


# acciones sobre la ropa, no prendas: con otra escena quedarían fijas (la falda levantada en cada imagen)
OUTFIT_ACTION = re.compile(r"_(?:lift|pull|aside|grab|tug|removed)$|^(?:unworn|untied|unbuttoned|undressing|asymmetrical|holding|naked|no)_|_under_|\(meme\)")


# Las prendas de un traje, de la que más lo define a la que menos. Antes quedaban las 10 primeras por orden alfabético:
# se perdían la falda, las medias y el calzado («Casual con chaqueta» de Alisa) y sobraban «jacket» y «open_jacket».
ENTERA = re.compile(r"(^|_)(dress|kimono|yukata|uniform|serafuku|leotard|bodysuit|swimsuit|bikini|armor|hakama|robe|overalls|maid|pajamas|suit)($|_)")
ABAJO = re.compile(r"(^|_)(skirt|miniskirt|shorts|pants|jeans|leggings|trousers)($|_)")
ZONAS = (ENTERA, re.compile(r"(^|_)(jacket|coat|cardigan|hoodie|blazer|cape|cloak|capelet|vest)($|_)"),
         re.compile(r"(^|_)(shirt|sweater|blouse|camisole|top|t-shirt)($|_)"), ABAJO,
         re.compile(r"(^|_)(thighhighs?|pantyhose|socks|kneehighs?|legwear)($|_)"),
         re.compile(r"(^|_)(footwear|boots|shoes|sneakers|sandals|loafers|heels|slippers)($|_)"),
         re.compile(r"(^|_)(apron|obi|sash|belt|necktie|bowtie|neckerchief|ascot|choker|scarf)($|_)"))
MAX_PRENDAS = 14


def prendas_en_orden(tags, maximum=MAX_PRENDAS, por_zona=3):
    """Las prendas de un traje de afuera hacia adentro y de arriba abajo, hasta «por_zona» por zona; «jacket» a secas se va
    si está «white_jacket»."""
    tags = list(dict.fromkeys(tags))
    tags = [tag for tag in tags if "_" in tag or not any(other.endswith("_" + tag) and not other.startswith("open_") for other in tags)]
    zones = [[] for _ in range(len(ZONAS) + 1)]
    for tag in tags:
        plain = NOT_A_DRESS.sub("shirt" if "shirt" in tag else "", tag)
        zones[next((i for i, zone in enumerate(ZONAS) if zone.search(plain)), len(ZONAS))].append(tag)
    first = [tag for zone in zones[:-1] for tag in zone[:por_zona]]
    return (first + zones[-1])[:maximum]


def traje_completo(tags):
    """¿Dice qué lleva abajo (o es de una pieza)?"""
    return any(ABAJO.search(tag) or ENTERA.search(NOT_A_DRESS.sub("", tag)) for tag in tags)


def traje_recortado(line):
    """Una línea armada por una versión vieja del entrenador: justo diez prendas en orden alfabético."""
    tags = [tag.strip() for tag in line.partition(":")[2].split(",") if tag.strip()]
    return len(tags) == 10 and tags == sorted(tags)


def outfit_line(post, character):
    """«Nombre: etiquetas» con la ropa de una imagen de traje alternativo, para la lista de trajes de la ficha."""
    garments = [tag for tag in post.get("tag_string_general", "").split()
                if (ROPA_TAG.search(tag) or tag in OUTFIT_EXTRA) and "hair" not in tag and tag not in NOISE
                and not OUTFIT_ACTION.search(tag)]
    if not garments:
        return ""
    garments = prendas_en_orden(garments)
    name = next((tag[len(character) + 2:-1].replace("_", " ").strip().capitalize()
                 for tag in post.get("tag_string_character", "").split()
                 if tag.startswith(character + "_(") and tag.endswith(")")), "")
    name = name or outfit_name(garments) or next((title for key, title in OUTFIT_BASICS if any(key in tag for tag in garments)), "")
    return f"{name}: {', '.join(garments)}" if name else ""


# Disfraces de fan art: con una campera encima quedaban como «Casual con chaqueta» (Alisa y Mariya de conejita).
DISFRAZ = re.compile(r"playboy_bunny|leotard|fishnet|lingerie|babydoll|underwear|virgin_|_bra$|^bra$|panties|detached_collar|wrist_cuffs|cosplay")


def traje_del_anime(post):
    """¿El traje es de la obra? Capturas, arte del estudio, ilustraciones oficiales y los trajes que Danbooru marca como
    oficiales. Los que inventa el fan art no van a la ficha (pedido del 26-12-2026): esos los pasa el usuario."""
    return tier(post) <= 1 or "official_alternate_costume" in post_tags(post)


OUTFIT_QUERIES = ("anime_screenshot", "official_art", "official_alternate_costume")


def outfit_catalog(character, series, official=(), wanted=8, pages=1, laminas=None):
    """Los trajes con nombre (uniforme, yukata, vestido…) que el personaje usa en el anime y en su arte oficial, para la
    lista de Escena. La ropa de cada uno sale de la imagen que lo muestra completo: la del anime antes que la de otro
    medio y, a la par, la mejor puntuada. Visto en una sola imagen, entra si se ve entero.
    laminas: si se pasa un diccionario, queda {nombre del traje: dirección de esa imagen}, para compararlo al terminar."""
    official, counts, best = set(official or ()), {}, {}
    vistos = set()
    for origen, page in ((o, p) for o in OUTFIT_QUERIES for p in range(1, pages + 1)):
        rows = _get("/posts.json", {"tags": f"{character} {origen}", "limit": 200, "page": page,
                                    "only": "id,rating,score,tag_string_general,tag_string_character,"
                                            "tag_string_copyright,tag_string_meta,large_file_url,file_url,file_ext"})
        if not isinstance(rows, list) or not rows:
            continue
        for post in rows:
            if not isinstance(post, dict) or post.get("rating") not in ("g", "s") or post.get("id") in vistos:
                continue
            vistos.add(post.get("id"))
            if not traje_del_anime(post) or "solo" not in post_tags(post):   # con otro al lado, la ropa puede ser de ese
                continue
            if series and series not in post.get("tag_string_copyright", "").split():
                continue
            tags = post_tags(post)
            if sum(tag.endswith("_school_uniform") for tag in tags) > 1:
                continue   # el uniforme de otra serie encima (crossover): no es un traje suyo
            if any(DISFRAZ.search(tag) for tag in tags) and not any(DISFRAZ.search(tag) for tag in official):
                continue
            title = outfit_name(tags)
            if not title or (official and len(official & tags) >= max(2, len(official) // 2)):
                continue
            line = outfit_line(post, character)
            if not line or not line.startswith(title + ":"):
                continue
            counts[title] = counts.get(title, 0) + 1
            shown = set(post.get("tag_string_general", "").split())
            rank = (traje_completo(shown), -tier(post), "full_body" in shown, post.get("score") or 0)
            if title not in best or rank > best[title][0]:
                best[title] = (rank, line, (post.get("large_file_url") or post.get("file_url") or "")
                               if post.get("file_ext") in ("jpg", "jpeg", "png", "webp") else "")
    ranked = sorted((title for title, n in counts.items() if n >= 2 or best[title][0][0]), key=lambda title: -counts[title])
    if laminas is not None:
        laminas.update({title: best[title][2] for title in ranked[:wanted] if best[title][2]})
    return [best[title][1] for title in ranked[:wanted]]


def merge_outfits(current, new):
    """Suma trajes a una lista «Nombre: etiquetas» sin repetir nombres ni la misma ropa con otro nombre (lo que ya
    estaba se respeta)."""
    def garments(line):
        return {tag.strip().lower().replace(" ", "_") for tag in line.partition(":")[2].split(",") if tag.strip()}
    lines = [line.strip() for line in str(current or "").splitlines() if line.strip()]
    names = {line.split(":", 1)[0].strip().lower() for line in lines}
    for line in new or ():
        name = line.split(":", 1)[0].strip().lower()
        mine = garments(line)
        old = next((i for i, other in enumerate(lines) if other.split(":", 1)[0].strip().lower() == name), None)
        if line and old is not None and traje_recortado(lines[old]) and traje_completo(mine):
            lines[old] = line   # lo recortó una versión vieja; lo que escribió el usuario no se toca
            continue
        if line and name not in names and not any(
                len(mine & garments(other)) >= 0.7 * max(1, min(len(mine), len(garments(other)))) for other in lines):
            names.add(name)
            lines.append(line)
    return "\n".join(lines)


def renombrar_viejos(current):
    """Los trajes que versiones viejas del entrenador nombraron con una etiqueta suelta («Apron», «Baseball cap») pasan a
    su nombre de ahora; si ya hay uno con ese nombre o no llega a ser un traje, se van. Los demás nombres no se tocan."""
    lines = [line.strip() for line in str(current or "").splitlines() if line.strip()]
    titles = {title for _, title in OUTFIT_NAMES} | {title for _, title in OUTFIT_BASICS}
    def viejo(line):
        name, _, tags = line.partition(":")
        return name.strip() not in titles and name.strip().lower().replace(" ", "_") in {
            t.strip().lower().replace(" ", "_") for t in tags.split(",")}
    names = {line.split(":", 1)[0].strip() for line in lines if not viejo(line)}
    result = []
    for line in lines:
        if viejo(line):
            tags = line.partition(":")[2].strip()
            name = outfit_line({"tag_string_general": " ".join(t.strip().replace(" ", "_") for t in tags.split(","))},
                               "").partition(":")[0]
            if not name or name in names:
                continue
            names.add(name)
            line = f"{name}: {tags}"
        result.append(line)
    return "\n".join(result)


def read_outfits(folder):
    """Trajes alternativos hallados al buscar las imágenes de un dataset (su «trajes.txt»)."""
    path = Path(folder or "") / "trajes.txt"
    return path.read_text(encoding="utf-8").strip() if folder and path.is_file() else ""


def outfits_in_dataset(folder, ignore=("Verano", "Conejita", "Pijama")):
    """Los trajes completos (uniforme, kimono, vestido, armadura…) distintos del oficial que ya se ven en las imágenes
    del dataset, en las capturas del anime. Completa lo que Danbooru no tiene de un personaje nuevo."""
    main, found = set(), {}
    files = sorted(Path(folder or ".").glob("*.txt"))
    texts = {}
    for file in files:
        if file.name != "trajes.txt" and any(file.with_suffix(ext).is_file() for ext in (".png", ".jpg", ".jpeg", ".webp")):
            texts[file.stem.lower()] = [t.strip().lower().replace(" ", "_") for t in
                                        file.read_text(encoding="utf-8-sig").replace("\n", ",").split(",") if t.strip()]
    for stem, tags in texts.items():
        if stem.startswith(("oficial-", "referencia-")):
            main |= {t for t in tags if ROPA_TAG.search(t)}
    if len(main) < 3:
        return []   # sin conocer el traje oficial no se puede decir cuál es alternativo
    for stem, tags in texts.items():
        if stem.startswith(("oficial-", "referencia-")):
            continue
        title = outfit_title(tags)
        garments = [t for t in tags if ROPA_TAG.search(t)]
        if not title or title in ignore or len(garments) < 2 or len(main & set(garments)) * 2 >= len(garments):
            continue
        found.setdefault(title, []).append((stem, tags))
    lines = []
    for title, rows in found.items():
        rows = [row for row in rows if row[0].startswith("captura")]   # lo que viste en el fan art no es del anime
        if not rows:
            continue
        counts = Counter(t for _, tags in rows for t in set(tags))
        shared = [t for t, n in counts.most_common() if n * 2 >= len(rows)]
        line = outfit_line({"tag_string_general": " ".join(shared)}, "")
        if line:
            lines.append(f"{title}: {line.split(': ', 1)[1]}")
    return lines


def save_outfits(folder, lines, laminas=None):
    text = merge_outfits(read_outfits(folder), lines) if lines else ""
    if text:
        (Path(folder) / "trajes.txt").write_text(text + "\n", encoding="utf-8")
        guardar_laminas(folder, {n: u for n, u in (laminas or {}).items() if f"\n{n}:" in "\n" + text})


def guardar_laminas(folder, laminas):
    """La ilustración oficial de cada traje alternativo, en «trajes-laminas» del dataset: con ella el entrenador completa sus
    prendas y mira si sale igual (entrenador/trajes_fieles.py)."""
    if not laminas:
        return
    carpeta = Path(folder) / "trajes-laminas"
    try:
        indice = json.loads((carpeta / "indice.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        indice = {}

    def bajar(par):
        nombre, url = par
        try:
            datos = _download(url)
            if len(datos) > MAX_BYTES:
                return None
            archivo = hashlib.sha1(url.encode()).hexdigest()[:12] + (Path(urlsplit(url).path).suffix or ".jpg")
            (carpeta / archivo).write_bytes(datos)
            return nombre, archivo
        except (OSError, ValueError):   # sin su lámina, ese traje queda con la lista de prendas, como antes
            return None
    carpeta.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as grupo:
        indice.update(par for par in grupo.map(bajar, [(n, u) for n, u in laminas.items() if n not in indice]) if par)
    (carpeta / "indice.json").write_text(json.dumps(indice, ensure_ascii=False, indent=1), encoding="utf-8")


def search_images(query, count, add, existing=(), outfit="original"):
    """Busca y guarda hasta `count` imágenes. add(nombre, bytes, descripcion) -> nombre guardado.

    Devuelve {'personaje', 'serie', 'agregadas', 'omitidas', 'disponibles'}.
    """
    start = time.monotonic()
    count = max(1, min(MAX_IMAGES, int(count or 30)))
    query = " ".join(str(query or "").split())[:100]
    if not query:
        raise WebImagesError("Escribí el nombre del personaje a buscar.")
    found = character_source(query)
    if not found:
        raise WebImagesError(f"No encontré a «{query}» en Danbooru (o no hay conexión a internet). "
                             "Probá con el nombre completo o en inglés.")
    character, series, _traits = found
    try:
        sheet = character_sheet(character, series) if outfit == "original" else None
        costume = sheet["traje"] if sheet and character != PEKORA_TAG else ""
        posts = candidates(character, count, series, outfit, costume=costume)
        if sheet:
            posts = [post for post in posts if not color_conflict(post, sheet)]
        # con otro traje completo (la porrista de Nibutani): fuera del diseño original; entran como alternativas
        others = set(sheet.get("alternativas") or ()) if sheet else set()
        if sheet and sheet.get("habitual"):   # también las que la ficha no vio (más páginas que la ficha)
            others |= {post["id"] for post in posts
                       if outfit_title(post_tags(post)) not in ("", sheet["habitual"])}
        own_alternates = [{**post, "outfit": "alternativo"} for post in posts if post["id"] in others]
        posts = [post for post in posts if post["id"] not in others]
        if character == PEKORA_TAG and outfit == "original" and count >= 8:
            # Reserva una minoría de referencias para outfits alternativos identificables.
            quota = max(1, count // 8)
            alternate = []
            for variant in ("ano-nuevo", "prisionera"):
                try:
                    alternate.extend(candidates(character, quota, series, variant, pages=1)[:quota])
                except (OSError, ValueError):
                    continue
            split_at = max(1, count - 1 - len(alternate))
            posts = posts[:split_at] + alternate + posts[split_at:]
        elif sheet and count >= 8:
            # Una de cada seis con otro traje: la LoRA no ata el diseño oficial al disparador (Escena lo cambia).
            quota = max(1, count // 6)
            try:
                # fuera las que en realidad llevan el traje oficial (mal etiquetadas): enseñarían a mezclarlo
                official = {tag for tag in sheet["ropa"] if tag not in GENERIC_GARMENTS}
                alternate = [post for post in own_alternates + alternate_candidates(character, series, costume, quota * 2)
                             if not color_conflict(post, sheet)
                             and len(official & post_tags(post)) < max(2, len(official) // 3)]
                alternate.sort(key=lambda post: not traje_del_anime(post))   # los del anime, primero
                alternate = list({post["id"]: post for post in alternate}.values())[:quota]
            except (HTTPError, URLError, TimeoutError, OSError, ValueError):
                alternate = []
            split_at = max(1, count - 1 - len(alternate))
            posts = posts[:split_at] + alternate + posts[split_at:]
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
        raise WebImagesError(f"No se pudo consultar Danbooru: {error}") from error
    existing = {str(name).rsplit(".", 1)[0] for name in existing}
    posts = [post for post in posts if not {f"{prefix}danbooru-{post['id']}"
                                             for prefix in ("", "oficial-", "oficial-anime-", "obra-")} & existing]
    added, skipped, outfits, laminas = [], 0, [], {}
    if sheet and character != PEKORA_TAG:
        try:   # la lista de trajes de la ficha no depende de cuántas imágenes alternativas entren al dataset
            outfits.extend(outfit_catalog(character, series, {t for t in sheet["ropa"] if t not in GENERIC_GARMENTS},
                                          laminas=laminas))
        except (HTTPError, URLError, TimeoutError, OSError, ValueError):
            pass
    verified = {}
    fingerprints = []
    official_name = "oficial-" + character.replace("_", "-")
    official_palette = None
    if outfit == "original" and official_name not in existing:
        try:
            url = official_visual(character) or (sheet and sheet["perfil"] and profile_image(sheet["perfil"]))
            if url:
                data = _download(url, timeout=6)
                fingerprints.append(inspect_image(data, min_side=192))
                official_palette = palette(data)
                text = official_caption(character)
                if sheet and character != PEKORA_TAG:
                    text = ", ".join(dict.fromkeys(["1girl", "adult", "solo", *sheet["cuerpo"], *sheet["rasgos"],
                                                    *sheet["ropa"], "official_art"]))
                added.append(add(official_name, data, text))
        except (OSError, ValueError, TypeError, KeyError):
            skipped += 1

    def fetch(post):
        url = post.get("file_url") if (post.get("file_size") or 0) <= MAX_BYTES else post.get("large_file_url")
        data = _download(url or post.get("large_file_url"))
        if len(data) > MAX_BYTES:
            data = _download(post.get("large_file_url"))
        return post, data, inspect_image(data), palette(data)

    pool = ThreadPoolExecutor(6)
    futures = [pool.submit(fetch, post) for post in posts[:count + max(10, count // 2)]]
    try:
        for future in as_completed(futures, timeout=max(10.0, DEADLINE - (time.monotonic() - start))):
            try:
                post, data, fingerprint, colors = future.result()
                verified[post["id"]] = (data, fingerprint, colors)
            except (HTTPError, URLError, TimeoutError, OSError, ValueError, TypeError):
                skipped += 1
    except TimeoutError:
        pass   # lo que llegó a tiempo queda; se puede volver a buscar para sumar más
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    # Escaneo visual: cada imagen se compara con la imagen oficial (o con la paleta promedio si no hay) y se
    # descartan las que quedan muy por debajo del resto (otra paleta, gris, oscuras, el personaje diminuto).
    if len(verified) >= 6:
        reference = official_palette or [sum(v[2][i] for v in verified.values()) / len(verified) for i in range(39)]
        scores = {key: resemblance(reference, value[2]) for key, value in verified.items()}
        median = sorted(scores.values())[len(scores) // 2]
        colored = sum(reference[:36])     # un boceto en gris de un diseño colorido tampoco sirve
        others = {post["id"] for post in posts if post.get("outfit") == "alternativo"}
        for key, score in scores.items():
            if key in others:
                continue
            if score < median * 0.7 or (colored >= 0.1 and sum(verified[key][2][:36]) < colored * 0.25):
                del verified[key]
                skipped += 1
    hashes = set()
    con_anime = sum(1 for post in posts if tier(post) == 0 and post["id"] in verified) >= OFFICIAL_SHEET
    for post in posts:
        if len(added) >= count:
            break
        result = verified.get(post["id"])
        if result is None:
            continue
        data, (visual, ratio, color), _colors = result
        digest = hashlib.sha256(data).digest()
        duplicate = any((visual ^ previous).bit_count() <= 4 and abs(ratio - shape) < 0.08
                        and max(abs(a - b) for a, b in zip(color, palette)) < 16
                        for previous, shape, palette in fingerprints)
        if digest in hashes or duplicate:
            skipped += 1
            continue
        hashes.add(digest)
        fingerprints.append((visual, ratio, color))
        own_sheet = sheet if character != PEKORA_TAG else None
        if own_sheet and post.get("outfit") == "alternativo":
            own_sheet = {**own_sheet, "ropa": []}   # su propia ropa, descrita por sus etiquetas
            if traje_del_anime(post):
                outfits.append(outfit_line(post, character))
        description = caption(post, character, series, own_sheet)
        if character == PEKORA_TAG:
            description = f"{PEKORA_COSTUMES[post['outfit']]}, {description}"
        # El arte oficial (no el fan art) entra como referencia: el entrenador lo pesa ×3 y toma de él
        # los detalles finos del diseño para la ficha, aunque el resto del dataset no los muestre.
        # Con arte del anime, lo oficial de la novela o el manga entra como «obra-» (sin el peso ×3 y antes que el
        # fan art); sin anime, es la referencia del diseño.
        level = tier(post) if post.get("outfit") != "alternativo" else 3
        prefix = ("oficial-anime-" if level == 0 else "oficial-" if level == 1 and not con_anime
                  else "obra-" if level == 1 else "")
        added.append(add(f"{prefix}danbooru-{post['id']}", data, description))
    return {"personaje": character, "serie": series, "agregadas": len(added), "archivos": added,
            "omitidas": skipped, "disponibles": len(posts), "traje": sheet["traje"] if sheet else "",
            "fuentes": sheet["fuentes"] if sheet else [], "trajes": merge_outfits("", outfits).splitlines(), "laminas": laminas,
            **reference_links(character, series)}
