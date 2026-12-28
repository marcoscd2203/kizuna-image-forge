"""Formato de prompts por familia de modelo.

Anima: etiquetas en minúscula con espacios (no guiones bajos, salvo score_N), orden
calidad/meta → cantidad (1girl, solo…) → personaje → serie → artista (@) → resto.
Illustrious/NoobAI acepta el mismo formato, así que el formato Anima sirve para ambos.
En las dos familias los paréntesis de Danbooru, como «rem (re:zero)», se escapan para
que ComfyUI no los lea como peso.
"""
import re

QUALITY = re.compile(r"^(masterpiece|best quality|good quality|normal quality|low quality|worst quality|"
                     r"amazing quality|very aesthetic|aesthetic|absurdres|highres|newest|recent|mid|early|old|"
                     r"oldest|score_\d+(_up)?|year \d{4}|safe|general|sensitive|questionable|nsfw|explicit)$")
RATINGS = {"safe", "general", "sensitive", "questionable", "nsfw", "explicit"}
DEFAULT_RATING = "general"
# «bra» solo como palabra: «braid» y «bracelet» le sacaban «general» a todo personaje con trenza o pulsera
EXPLICIT = re.compile(r"nude|naked|topless|bottomless|lingerie|underwear|panties|pantsu|(?<![a-z])bras?(?![a-z])|nsfw|masturbat|sex|"
                      r"nipple|pussy|penis|cum|see-through|up[ _-]?skirt|pantyshot|groping|erection")
COUNT = re.compile(r"^(\d\+?(girl|boy|other)s?|solo|solo focus|multiple (girls|boys|others)|no humans)$")
KEEP_UNDERSCORE = re.compile(r"^score_\d+(_up)?$")
WEIGHT = re.compile(r":\s*-?[\d.]+\s*$")


def split(text):
    """Separa por comas sin partir lo que está entre paréntesis: «(frase, con coma:1.3)» es una sola etiqueta
    (partida, el paréntesis quedaba abierto y todo lo que venía detrás salía con otro peso)."""
    parts, current, depth = [], [], 0
    for char in (text or "").replace("\n", ","):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)   # un cierre suelto no tapa el resto
        elif char == "," and depth == 0:
            parts.append("".join(current))
            current = []
            continue
        current.append(char)
    # Un paréntesis que nunca se cierra no se traga lo que viene detrás: ese tramo se parte como siempre.
    parts.extend("".join(current).split(",") if depth else ["".join(current)])
    return [part.strip() for part in parts if part.strip()]


def is_sentence(part):
    """Lenguaje natural: Anima lo acepta tal cual."""
    return len(part.split()) > 6 or part.endswith(".")


def escape_parens(part):
    if part.startswith("(") or part.startswith("["):
        return part  # sintaxis de peso: (etiqueta:1.2)

    def replace(match):
        inner = match.group(1)
        return match.group(0) if WEIGHT.search(inner) else f"\\({inner}\\)"

    return re.sub(r"(?<!\\)\(([^()]*?)(?<!\\)\)", replace, part)


def tag(part):
    if is_sentence(part) or part.startswith(("(", "[", "<")):
        return part
    if not KEEP_UNDERSCORE.match(part) and re.search(r"[a-z0-9]_[a-z0-9]", part, re.I):
        part = part.replace("_", " ")
    return re.sub(r"\s+", " ", part).lower() if part.isascii() else part


def anima_tags(text, order=True):
    """Lista de etiquetas en formato Anima, sin duplicados."""
    seen, quality, count, rest = set(), [], [], []
    for part in split(text):
        part = tag(part)
        plain = part.replace("\\", "")
        if plain.casefold() in seen:
            continue
        seen.add(plain.casefold())
        if order and QUALITY.match(plain):
            quality.append(part)
        elif order and COUNT.match(plain):
            count.append(part)
        else:
            rest.append(part)
    ratings = [part for part in quality if part in RATINGS]
    return [part for part in quality if part not in RATINGS] + ratings + count + rest


def storage(text):
    """Formato con el que se guardan las fichas: legible, sin escapes."""
    return ", ".join(part.replace("\\(", "(").replace("\\)", ")") for part in anima_tags(text, order=False))


def with_rating(parts):
    """Sin clasificación ni etiquetas explícitas, agrega «general» al positivo.

    Va en el positivo porque los modelos destilados corren con CFG 1 y ahí el negativo no influye.
    """
    plain = [part.replace("\\", "").casefold() for part in parts]
    if any(part in RATINGS for part in plain) or any(EXPLICIT.search(part) for part in plain):
        return parts
    lead = 0
    while lead < len(plain) and QUALITY.match(plain[lead]):
        lead += 1
    return parts[:lead] + [DEFAULT_RATING] + parts[lead:]


def for_model(text, family, order=True, rating=False):
    """Prompt final que se envía a ComfyUI. rating=True solo para el positivo."""
    parts = anima_tags(text, order=order and family == "anima")
    if rating:
        parts = with_rating(parts)
    return ", ".join(escape_parens(part) for part in parts)
