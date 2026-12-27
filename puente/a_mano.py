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
PESO = 1.4   # el rasgo o la prenda pedidos compiten con lo que la LoRA aprendió
# En Turbo (CFG 1) el negativo no actúa y una LoRA a 1,00 dibuja su diseño encima de lo escrito. Mirado en imágenes el
# 23-12-2026 con Laila y Suisei: pelo azul, vestido rojo y campera recién salen a 0,6; el bar de fondo, desde 0,8.
TOPE_DISENO, TOPE_ESCENA = 0.6, 0.8
CALIDAD = re.compile(r"quality|^score_|^(?:masterpiece|absurdres|highres|general|sensitive|very_aesthetic|aesthetic|newest|recent|"
                     r"\d?\+?(?:girl|boy|other)s?|solo|adult|mature_female|anime_coloring|anime_screencap|official_art|safe)$")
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
# Trajes de una sola pieza: con «jeans» o «remera» no quedan debajo (Tenka con el vestido armado, 23-12-2026)
PIEZA = re.compile(r"(?:^|_)(?:dress|sundress|kimono|yukata|furisode|leotard|bodysuit|plugsuit|jumpsuit|armor|swimsuit|bikini|pajamas|"
                   r"nightgown|cheongsam|robe|maid|hanbok|spacesuit)$")
OTRA_ROPA = {"casual_clothes", "casual", "casual_wear", "casual_outfit", "streetwear"}
PANTALON = re.compile(r"(?:^|_)(?:pants|jeans|trousers|shorts)$")
ABRIGA = re.compile(r"(?:^|_)(?:sweater|turtleneck)$")   # va encima de un vestido
RESTO = re.compile(r"(?:^|_)(?:pauldrons|armored|breastplate|gauntlets|greaves|see-through|navel|midriff|bare_shoulders|backless|"
                   r"sideboob|underboob)(?:_|$)")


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


def cambia_pieza(pedido, ficha):
    """¿Una prenda suelta pedida a mano reemplaza el traje de una pieza de la ficha? Las dos listas, normalizadas.
    «Ropa casual» reemplaza cualquier traje (Yuki seguía con el uniforme, 23-12-2026)."""
    if any(t in OTRA_ROPA and t not in ficha for t in pedido):
        return True
    if not any(lugar(t) == "entero" and PIEZA.search(_sin_color(t)) for t in ficha if t not in pedido):
        return False
    nuevas = [t for t in pedido if t not in ficha]
    if any(lugar(t) == "entero" for t in nuevas):
        return False
    tiene = {lugar(t) for t in ficha}   # con pollera o camisa propias, la pedida cambia esa y el vestido queda
    return any(PANTALON.search(t) or lugar(t) == "abajo" and "abajo" not in tiene
               or lugar(t) == "arriba" and "arriba" not in tiene and not ABRIGA.search(t) for t in nuevas)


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
    if cambia_pieza(pedido, ficha):   # se va el traje entero; quedan lo de la cabeza y los anteojos
        fuera |= {x for x, d in de_ropa.items() if d not in ("cabeza", "anteojos")} | {
            x for x in ficha if RESTO.search(x) and "hair" not in x}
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
    if any(CERRADO.search(t) and not t.startswith(("open_", "no_")) for t in nuevas):   # el buzo tapa lo de abajo (Kanata, 27-12-2026)
        fuera |= {x for x, d in de_ropa.items() if d in ("arriba", "abrigo", "cuello") and not x.endswith("choker")
                  or d == "detalle" and re.search(r"sleeves?|collar|cuffs?|buttons?|brooch|trim$|^(?:[a-z]+_)?plaid$", x)}
        fuera |= {x for x in ficha if re.search(r"(?:^|_)(?:armband|epaulettes|sash|capelet)$", x)}
        if any(x.endswith("bowtie") for x in ficha):   # el moño del cuello, dicho también como «blue_bow»
            fuera |= {x for x in ficha if re.fullmatch(r"(?:[a-z]+_)?bow", x)}
    if any(MANGA_LARGA.search(t) for t in nuevas):   # el buzo salía con las mangas cortas del uniforme (Ayumu, 26-12-2026)
        fuera |= {t for t in ficha if t in ("short_sleeves", "sleeveless", "bare_arms", "bare_shoulders", "puffy_short_sleeves", "detached_sleeves",
                                          "sleeveless_shirt", "sleeveless_dress")}
    if any(lugar(t) == "entero" for t in nuevas):   # la prenda nombrada junto al traje entero es de ese traje
        pass
    return fuera - set(pedido), entran


def pedidas(positivo, texto_personaje):
    """Las etiquetas del prompt que no vienen de la ficha."""
    suyas = {to_tag(t) for t in split(texto_personaje)}
    return [t for t in split(positivo) if to_tag(t) not in suyas]


def _reforzada(t):
    """Con el peso que hace falta; el que alguien escribió a propósito queda (el 1,1 lo pone el refinador)."""
    t = t.strip()
    suave = re.fullmatch(r"\((.+):1\.1\)", t)
    return f"({suave.group(1)}:{PESO})" if suave else t if t.startswith("(") else f"({t}:{PESO})"


def _prenda(t):
    k = to_tag(t)
    return bool(lugar(k)) and lugar(k) != "detalle"


ADENTRO = re.compile(r"^(?:bar_\(place\)|bar|cafe|restaurant|classroom|library|kitchen|bathroom|bedroom|living_room|office|hallway|gym|"
                     r"shop|convenience_store|supermarket|hospital|infirmary|museum|theater|church|train_interior|bus_interior|"
                     r"car_interior|hotel_room|dressing_room|locker_room|dungeon|laboratory|arcade|nightclub|karaoke_box|bakery|"
                     r"bookstore|izakaya|art_studio|clubroom|storage_room|elevator|aquarium|ballroom)$")
AFUERA = re.compile(r"^(?:street|city|park|beach|forest|garden|festival|summer_festival|rooftop|alley|field|flower_field|mountain|"
                    r"river|lake|bridge|road|playground|shrine|desert|snow_field|market|courtyard|crosswalk|town|village|meadow)$")


def con_lugar(positivo, texto_personaje):
    """El lugar nombrado a mano, con su «indoors» u «outdoors»: sin eso «tomando café en un bar» salía sobre fondo blanco
    (Suisei, 23-12-2026) y con eso el bar se dibuja entero."""
    todas = {to_tag(t) for t in split(positivo)}
    propias = {to_tag(t) for t in pedidas(positivo, texto_personaje)}
    if todas & {"indoors", "outdoors", "white_background", "simple_background", "grey_background", "transparent_background"}:
        return positivo
    donde = ("indoors" if any(ADENTRO.match(t) for t in propias)
             else "outdoors" if any(AFUERA.match(t) for t in propias) else "")
    return f"{positivo.rstrip().rstrip(',')}, {donde}" if donde else positivo


# Encuadre escrito a mano → la opción de Escena que ya sabe dibujarlo: con «from behind» suelto entre 60 etiquetas del
# personaje, Anima lo hacía de frente (Yuki, 26-12-2026). De más a menos específico.
CAMARAS = (({"full_body", "from_behind"}, "Cuerpo completo de espaldas"), ({"full_body", "from_side"}, "Cuerpo completo de perfil"),
           ({"full_body", "from_below"}, "Cuerpo completo desde abajo"), ({"full_body", "from_above"}, "Cuerpo completo desde arriba"),
           ({"from_behind"}, "Toma desde atrás"), ({"from_side", "profile"}, "De perfil"), ({"from_side"}, "De costado"),
           ({"from_below"}, "Contrapicado"), ({"from_above"}, "Picado"), ({"wide_shot", "full_body"}, "Plano general"),
           ({"close-up"}, "Primer plano"), ({"upper_body"}, "Medio cuerpo"), ({"wide_shot"}, "Plano general"),
           ({"full_body"}, "Cuerpo completo"))
APARTA = {"looking_away": "(looking away:1.4)",
          "looking_back": "(looking back:1.4)", "looking_up": "(looking up:1.4)", "looking_down": "(looking down:1.4)"}


def a_escena(positivo, texto_personaje, escena):
    """(positivo, escena): la cámara escrita pasa a Escena si ahí no hay una elegida, y la mirada pedida pesa lo que hace falta."""
    propias = {to_tag(t) for t in pedidas(positivo, texto_personaje)}
    for etiquetas, opcion in CAMARAS if not escena.get("camara") else ():
        if etiquetas <= propias:
            fuera = etiquetas | ({"portrait"} if opcion == "Primer plano" else set())
            positivo = ", ".join(t for t in split(positivo) if to_tag(t) not in fuera or to_tag(t) not in propias)
            escena = {**escena, "camara": opcion}
            break
    if propias & APARTA.keys():
        positivo = ", ".join(APARTA.get(to_tag(t), t) if to_tag(t) in propias and not t.strip().startswith("(") else t
                             for t in split(positivo))
    return positivo, escena


CERRADO = re.compile(r"(?:^|_)(?:hoodie|sweater|turtleneck|sweatshirt)$")
MANGA_LARGA = re.compile(r"(?:^|_)(?:hoodie|sweater|turtleneck|coat|jacket|cardigan|blazer|sweatshirt|raincoat)$")


def tope_lora(entry, positivo, texto_personaje):
    """Hasta qué fuerza puede ir la LoRA del personaje para que se vea lo escrito a mano, o None si no pide nada propio."""
    propias = [t for t in pedidas(positivo, texto_personaje) if not CALIDAD.search(to_tag(t))]
    if not propias:
        return None
    ficha = split(texto_personaje) + [t for c in CAMPOS[:2] for t in split(str(entry.get(c) or ""))]
    fuera, entran = choques(propias, ficha)
    suyas = {to_tag(t) for t in ficha}
    if entran or any(_prenda(t) and to_tag(t) not in suyas for t in propias) or any(
            not RASGOS["expresión"].match(t) for t in fuera):
        return TOPE_DISENO
    return TOPE_ESCENA


def tapa_el_traje(positivo, texto_personaje):
    """¿Se pidió una prenda cerrada (buzo, pulóver) que la LoRA dibuja mezclada con el torso de su traje?"""
    return any(CERRADO.search(to_tag(t)) and not to_tag(t).startswith(("open_", "no_")) for t in pedidas(positivo, texto_personaje))


def otro_aspecto(entry, positivo, texto_personaje):
    """¿Lo escrito a mano pide un pelo o unos ojos que no son los de la ficha?"""
    suyas = {to_tag(t) for t in split(texto_personaje) + [t for c in CAMPOS[:2] for t in split(str(entry.get(c) or ""))]}
    return any(re.search(r"[ _](?:hair|eyes)$", to_tag(t)) and to_tag(t) not in suyas and not CALIDAD.search(to_tag(t))
               for t in pedidas(positivo, texto_personaje))


def aplicar(entry, positivo, texto_personaje, negativo="", vestida=False):
    """(ficha de esta imagen, positivo, texto del personaje, negativo, prendas y rasgos que salieron). Sin choques, todo igual.
    vestida: Escena ya eligió la vestimenta."""
    propias = pedidas(positivo, texto_personaje)
    fuera, entran = choques(propias, split(texto_personaje) + [t for c in CAMPOS[:2] for t in split(str(entry.get(c) or ""))])
    niega = {to_tag(t) for t in propias if SIN.match(to_tag(t)) and (lugar(SIN.match(to_tag(t)).group(1)) or SIN.match(to_tag(t)).group(1)
                                                                in ("bow", "ribbon", "brooch", "belt"))}
    escritas = {to_tag(t) for t in propias}
    suyas = {to_tag(t) for c in CAMPOS[:2] for t in split(str(entry.get(c) or ""))}
    nuevas = {to_tag(t) for t in propias if _prenda(t) and to_tag(t) not in suyas}
    positivo = ", ".join(_reforzada(t) if to_tag(t) in nuevas else t for t in split(positivo)) if nuevas else positivo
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
    ficha = [to_tag(t) for t in split(texto_personaje)] + [to_tag(t) for t in split(str(entry.get("ropa") or ""))]
    puestos = {lugar(t) for t in escritas}
    if cambia_pieza([to_tag(t) for t in propias], ficha) and not vestida and not {"arriba", "abajo"} <= puestos and not escritas & OTRA_ROPA:
        partes.append("casual clothes")   # solo «jeans»: el resto de la ropa lo elige el modelo, sin volver al traje
    texto = ", ".join(t for t in [sin(texto_personaje), *map(_reforzada, rasgos)] if t)
    # lo que salió va al negativo (los colores y las formas, no «hair»): empuja a la LoRA lejos de su diseño de siempre
    contra = [t.replace("_", " ") for t in sorted(fuera) if not RASGOS["expresión"].match(t)][:12]
    negativo = ", ".join(dict.fromkeys([t for t in split(negativo) if to_tag(t) not in escritas] + contra))
    return copia, ", ".join(partes), texto, negativo, sorted(fuera)
