"""Lo escrito a mano manda sobre la ficha, solo en esa imagen.

Pedido del 23-12-2026: «que siga la ficha del personaje o lo que dice el prompt escrito a mano». Con una ficha elegida,
«con ojos verdes» se borraba por contradecirla y «con un vestido rojo» dejaba también la camisa y la pollera de la ficha:
9 de 16 pedidos salían mal. Acá se arma una copia de la ficha para esa imagen, sin lo que se contradice y con los
rasgos pedidos; la escena, el autocontrol y la parte de WAI trabajan con esa copia. La ficha guardada no cambia.
"""
import re

from puente.danbooru import to_tag
from puente.etiquetas import split

CAMPOS = ("positivo", "ropa", "danbooru", "illustrious")
PESO = 1.2   # el rasgo pedido compite con lo que la LoRA aprendió
_COLOR = (r"(?:(?:light|dark|pale|platinum)_)?(?:black|white|blonde|brown|red|blue|green|pink|purple|orange|grey|gray|silver|"
          r"aqua|yellow|lavender|violet|teal|cyan|golden|gold|beige)")
COLOR_PRENDA = re.compile(rf"^({_COLOR})_(.+)$")
# Rasgos: lo pedido reemplaza a lo que la ficha tiene del mismo grupo
RASGOS = {
    "color de pelo": re.compile(rf"^(?:{_COLOR}_hair|(?:multicolored|two-tone|gradient|streaked|colored_inner|split-color(?:ed)?)_hair|"
                                rf"{_COLOR}_(?:inner_hair|streaks)|rainbow_hair)$"),
    "largo de pelo": re.compile(r"^(?:very_short|short|medium|long|very_long|absurdly_long)_hair$|^bald$"),
    "peinado": re.compile(r"^(?:(?:low_|short_|high_)?twintails|(?:side_|high_|low_|short_)?ponytail|(?:twin_|single_|side_|french_|low-tied_)?"
                          r"braids?|(?:double_|single_|hair_|cone_|braided_)?buns?|hair_bun|double_bun|hair_down|hair_up|two_side_up|"
                          r"one_side_up|twin_drills|drill_hair|hair_rings|half_updo|updo|low_twin_braids)$"),
    "color de ojos": re.compile(rf"^(?:{_COLOR}_eyes|heterochromia)$"),
    "busto": re.compile(r"^(?:flat_chest|(?:small|medium|large|huge|gigantic)_breasts)$"),
    "expresión": re.compile(r"^(?:(?:light_|gentle_|seductive_|evil_|wide_)?smile|grin|frown|expressionless|crying|angry|sad|pout|"
                            r"serious|scared|surprised|laughing|(?:open|closed)_mouth|:d|:o)$"),
}
# Prendas por el lugar que ocupan. La última palabra decide: «collared_shirt» es una camisa
LUGARES = {
    "entero": "dress sundress kimono yukata furisode bikini swimsuit leotard bodysuit plugsuit jumpsuit pajamas nightgown maid "
              "spacesuit cheongsam wedding_dress school_swimsuit armor hanbok tuxedo suit robe negligee serafuku towel "
              "maid_outfit maid_dress school_uniform sailor_uniform gym_uniform hospital_gown nude topless bunny_suit playboy_bunny",
    "arriba": "shirt blouse t-shirt sweater turtleneck tank_top crop_top camisole tube_top tunic polo_shirt sweatshirt jersey",
    "abajo": "skirt miniskirt microskirt shorts pants jeans hakama trousers bloomers buruma short_shorts denim_shorts",
    "abrigo": "jacket blazer coat cardigan hoodie parka capelet cape cloak vest trench_coat haori shawl",
    "piernas": "pantyhose thighhighs kneehighs socks legwear leggings stockings fishnets loose_socks bobby_socks bare_legs",
    "pies": "shoes boots loafers sneakers sandals heels footwear mary_janes slippers geta zouri barefoot high_heels",
    "manos": "gloves mittens gauntlets",
    "cabeza": "hat cap beret beanie hood headwear crown tiara helmet top_hat witch_hat straw_hat baseball_cap",
    "cuello": "necktie bowtie scarf neckerchief ascot neck_ribbon choker collar",
    "anteojos": "glasses sunglasses eyewear goggles",
}
_LUGAR = {prenda: lugar for lugar, lista in LUGARES.items() for prenda in lista.split()}
# lo que un traje entero se lleva puesto de la ficha; medias, zapatos y sombrero solo con los que van sin nada más
TAPA = {"entero": ("entero", "arriba", "abajo", "abrigo", "cuello", "detalle")}
SOLO = re.compile(r"(?:bikini|swimsuit|kimono|yukata|furisode|pajamas|nightgown|towel|nude|spacesuit|plugsuit|hanbok|bunny|negligee|"
                  r"hospital_gown|robe)")
DETALLE = re.compile(r"(?:^|_)(?:sleeves?|collar|frills?|belt|suspenders|buttons?|brooch|buckle|pocket|cuffs?|trim|print|plaid|"
                     r"pleated|emblem|sash|corset|apron|bow|ribbon|epaulettes|cleavage|cutout|midriff|navel|gem|lace|zipper|"
                     r"off_shoulder|bare_shoulders|strapless|sleeveless|double-breasted|o-ring|strap)(?:_|$)")
SIN = re.compile(r"^no_(.+)$")


def lugar(etiqueta):
    """En qué parte del cuerpo va la prenda («collared_shirt» → «arriba», «puffy_sleeves» → «detalle»); "" si no es ropa."""
    t = to_tag(etiqueta)
    if "hair" in t or t.startswith(("holding", "no_")):
        return ""
    color = COLOR_PRENDA.match(t)
    t = color.group(2) if color else t
    partes = t.split("_")
    for i in range(len(partes)):   # «white_school_swimsuit»: primero el nombre más largo
        if "_".join(partes[i:]) in _LUGAR:
            return _LUGAR["_".join(partes[i:])]
    return "detalle" if DETALLE.search(t) else ""


def _sin_color(t):
    color = COLOR_PRENDA.match(t)
    return color.group(2) if color else t


def choques(pedido, ficha):
    """(etiquetas de la ficha que salen, rasgos pedidos que entran a la ficha de esta imagen). Las dos listas, normalizadas."""
    pedido, ficha = [to_tag(t) for t in pedido], [to_tag(t) for t in ficha]
    nuevas = [t for t in pedido if t not in ficha]
    fuera, entran = set(), []
    for nombre, grupo in RASGOS.items():
        pedidas = [t for t in nuevas if grupo.match(t)]
        if not pedidas:
            continue
        if nombre != "expresión":
            entran += pedidas
        fuera |= {t for t in ficha if grupo.match(t) and t not in pedido}
        if nombre == "peinado":   # sin las coletas, lo que las ataba tampoco va
            fuera |= {t for t in ficha if t in {"hair_tie", "hair_scrunchie", "hair_intakes"} and "hair_down" in pedidas}
    de_ropa = {t: lugar(t) for t in ficha if lugar(t)}
    for t in nuevas:
        sin = SIN.match(t)
        donde = lugar(sin.group(1)) if sin else lugar(t)
        if not donde or donde == "detalle":
            if sin:   # «sin moño»: esa etiqueta y las que terminan igual
                fuera |= {x for x in ficha if x == sin.group(1) or x.endswith("_" + sin.group(1))}
            continue
        if sin or t in ("barefoot", "bare_legs"):
            fuera |= {x for x, d in de_ropa.items() if d == donde}
            continue
        if donde == "entero":
            solo = bool(SOLO.search(t))
            fuera |= {x for x, d in de_ropa.items() if solo and d != "anteojos" or d in TAPA["entero"]}
            continue
        prenda, tiene_color = _sin_color(t), bool(COLOR_PRENDA.match(t))
        for x, d in de_ropa.items():
            if d != donde:
                continue
            # «falda roja»: sale la negra y queda «pleated_skirt», que dice la forma. «pantalón»: sale toda la pollera
            misma = _sin_color(x).split("_")[-1] == prenda.split("_")[-1]
            if not misma or tiene_color and COLOR_PRENDA.match(x):
                fuera.add(x)
        if donde == "arriba":   # las mangas y el cuello eran de la camisa que salió
            if any(d == "arriba" and x in fuera for x, d in de_ropa.items()) and prenda != "shirt":
                fuera |= {x for x, d in de_ropa.items() if d == "detalle" and re.search(r"sleeves?|collar|cuffs?|frills?", x)}
    if any(lugar(t) == "entero" for t in nuevas):   # la prenda nombrada junto al traje entero es de ese traje
        pass
    return fuera - set(pedido), entran


def pedidas(positivo, texto_personaje):
    """Las etiquetas del prompt que no vienen de la ficha."""
    suyas = {to_tag(t) for t in split(texto_personaje)}
    return [t for t in split(positivo) if to_tag(t) not in suyas]


def _reforzada(t):
    return t if t.strip().startswith("(") else f"({t.strip()}:{PESO})"


def aplicar(entry, positivo, texto_personaje, negativo=""):
    """(ficha de esta imagen, positivo, texto del personaje, negativo, prendas y rasgos que salieron). Sin choques, todo igual."""
    propias = pedidas(positivo, texto_personaje)
    fuera, entran = choques(propias, split(texto_personaje) + [t for c in CAMPOS[:2] for t in split(str(entry.get(c) or ""))])
    niega = {to_tag(t) for t in propias if SIN.match(to_tag(t)) and (lugar(SIN.match(to_tag(t)).group(1)) or SIN.match(to_tag(t)).group(1)
                                                                in ("bow", "ribbon", "brooch", "belt"))}
    escritas = {to_tag(t) for t in propias}
    if not fuera and not entran and not niega:
        limpio = [t for t in split(negativo) if to_tag(t) not in escritas]   # lo pedido no puede ir también en el negativo
        return entry, positivo, texto_personaje, (negativo if len(limpio) == len(split(negativo)) else ", ".join(limpio)), []

    def sin(texto):
        return ", ".join(t for t in split(texto) if to_tag(t) not in fuera)
    copia = dict(entry)
    rasgos = [t for t in propias if to_tag(t) in entran]
    for campo in CAMPOS:
        if str(copia.get(campo) or "").strip():
            copia[campo] = ", ".join(t for t in [sin(copia[campo]), *(rasgos if campo != "ropa" else [])] if t)
    partes = []
    for t in split(positivo):
        k = to_tag(t)
        if k in fuera or k in niega:
            continue
        partes.append(_reforzada(t) if k in entran else t)
    texto = ", ".join(t for t in [sin(texto_personaje), *map(_reforzada, rasgos)] if t)
    # lo que salió va al negativo (los colores y las formas, no «hair»): empuja a la LoRA lejos de su diseño de siempre
    contra = [t.replace("_", " ") for t in sorted(fuera) if not RASGOS["expresión"].match(t)][:12]
    negativo = ", ".join(dict.fromkeys([t for t in split(negativo) if to_tag(t) not in escritas] + contra))
    return copia, ", ".join(partes), texto, negativo, sorted(fuera)
