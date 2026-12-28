"""Autocontrol de las imágenes, del lado del programa: qué tiene que mostrar cada imagen y qué aprendió de cada ficha.

El control en sí (mirar la imagen terminada, rehacerla o borrar una firma) lo hace entrenador/autocontrol.py con el
Python de ComfyUI. Este módulo le arma lo «esperado» (colores de pelo y ojos de la ficha, cuántas personas, si se
pidió cuerpo entero) y, antes de generar, aplica lo aprendido: si a una ficha le falla seguido el mismo rasgo (el
violeta de Amasawa sale lavanda, la LoRA de Horikita dibuja firmas), la imagen ya sale con ese rasgo reforzado y, en
Turbo, a CFG 2 con la falla en el negativo, sin que nadie toque la ficha.
"""
import json
import re
from pathlib import Path

from puente.danbooru import to_tag
from puente.escena import OPTION_TAGS, OUTFIT_TAG, TIED_HAIR
from puente.etiquetas import split

PELO = re.compile(r"^(?:(?:light|dark)_)?(black|blonde|blue|brown|green|grey|orange|pink|purple|red|white|aqua|silver)_hair$"
                  r"|^strawberry_blonde$")
OJOS = re.compile(r"^(?:(?:light|dark)_)?(black|blue|brown|green|grey|orange|pink|purple|red|yellow|aqua|white|amber|gold)_eyes$")
CUERPO_ENTERO = re.compile(r"\bfull[ _]body\b", re.IGNORECASE)
VARIAS = re.compile(r"\b([2-6])(?:girls|boys)\b|\b1girl, 1boy\b", re.IGNORECASE)

# Lo aprendido se aplica cuando la falla se repite: al menos MINIMO imágenes de la ficha y la falla en PARTE de ellas.
MINIMO = 4
PARTE = 0.3
CFG_APRENDIDO = 2.0
NEGATIVO_FALLA = {   # el mismo de entrenador/autocontrol.py
    "texto": "signature, artist name, watermark, text, english text, copyright notice, username, logo",
    "clon": "multiple views, zoom layer, clone, split screen, reference sheet, multiple girls",
    "dos_colores": "gradient hair, multicolored hair, two-tone hair, colored tips, streaked hair",
    "encuadre": "cowboy shot, upper body, close-up, cropped legs, head out of frame",
}
ARCHIVO = "autocontrol.json"
# Del negativo de la ficha se controlan las prendas, peinados, colores y accesorios; el cuerpo no (el etiquetador
# confunde talles vecinos: «large_breasts» en un busto mediano) ni lo genérico de calidad.
NO_CONTROLAR = re.compile(r"breasts|chest|hips|thighs|waist|plump|curvy|muscular|petite|tall|short_stature|"
                          r"quality|score_|blurry|lowres|jpeg|artifacts|bad_|extra_|missing_|fewer_|deformed|"
                          r"signature|artist|watermark|text|username|logo|clone|duplicate|multiple|split|^\d|girls$|boys$")


def _etiquetas(texto):
    return [to_tag(re.sub(r"^\(+|:[\d.]+\)+$|\)+$", "", parte.strip())) for parte in split(texto or "") if parte.strip()]


def _peinado_cambiado(etiqueta, pedidas):
    """¿La Escena soltó el pelo («hair_down») y este peinado atado de la ficha ya no va? Sin esto el autocontrol lo
    contaba como falla y rehacía la imagen con las coletas."""
    return "hair_down" in pedidas and etiqueta not in pedidas and bool(TIED_HAIR.search(etiqueta))


def esperado(fichas, positivo, traje_original=True, retratos=None):
    """Lo que la imagen tiene que mostrar, para el control: {fichas: [{nombre, pelo, ojos, todo, prohibidas}],
    personas, cuerpo_entero}. Prohibidas: el negativo de la ficha y, con su traje original, el de ropa (con otro
    traje, «white_shirt» puede ser justo lo que se pidió); nada de lo que el positivo de esta imagen pide.
    retratos: la carpeta de los retratos; el de cada ficha y sus hojas de personaje (datasets/<nombre>/hojas) sirven
    de referencia del color de pelo y ojos."""
    pedidas = set(_etiquetas(positivo))
    lista = []
    for ficha in fichas or []:
        todo = [t for t in _etiquetas(ficha.get("positivo", "")) if not _peinado_cambiado(t, pedidas)]
        fuentes = [ficha.get("negativo", "")] + ([ficha.get("ropa_negativo", "")] if traje_original else [])
        prohibidas = [t for t in dict.fromkeys(_etiquetas(", ".join(fuentes)))
                      if t and t not in pedidas and t not in todo and not NO_CONTROLAR.search(t)]
        lista.append({"nombre": str(ficha.get("nombre", "")), "pelo": [t for t in todo if PELO.match(t)],
                      "ojos": [t for t in todo if OJOS.match(t)], "todo": todo, "prohibidas": prohibidas})
        retrato = Path(retratos) / str(ficha.get("retrato") or "") if retratos and ficha.get("retrato") else None
        if retrato and retrato.is_file():
            lista[-1]["retrato"] = str(retrato)
        carpeta = Path(retratos).parent / "datasets" / str(ficha.get("nombre", "")) / "hojas" if retratos else None
        if carpeta and ficha.get("nombre") and carpeta.is_dir():
            hojas = sorted((p for p in carpeta.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")),
                           key=lambda p: (p.name.startswith("web-"), p.name.lower()))   # las del usuario primero
            if hojas:
                lista[-1]["hojas"] = [str(p) for p in hojas[:3]]
    varias = VARIAS.search(positivo or "")
    personas = max(len(lista), int(varias.group(1)) if varias and varias.group(1) else 2 if varias else 1)
    return {"fichas": lista, "personas": personas, "cuerpo_entero": bool(CUERPO_ENTERO.search(positivo or "")),
            "pedido": pedido(positivo)}


# Lo sexual no se controla ni se corrige: ni el lugar ni la ropa de esas imágenes pasan por acá.
SEXUAL = re.compile(r"\b(nude|naked|topless|bottomless|nipples?|areola\w*|pussy|penis|anus|sex|cum|nsfw|explicit|questionable|"
                    r"panties|underwear|lingerie|bra|see[ -]through|undress\w*|no (?:bra|panties|shirt)|ass|cameltoe|bondage|"
                    r"hentai|ecchi|micro\w*|uncensored|masturbat\w*|spread legs|crotch\w*|aroused|orgasm\w*|bed ?sheets?)\b", re.IGNORECASE)
# Del lugar, lo que se reconoce como lugar; los objetos sueltos, la luz y lo que ella hace no dicen si el fondo salió.
LUGAR = re.compile(r"(?:^|_)(alley|park|balcony|forest|bathroom|beach|bedroom|bridge|building|bus_stop|castle|cave|church|city|"
                   r"cityscape|classroom|cliff|convenience_store|desert|festival|field|garden|graveyard|hallway|jungle|kitchen|"
                   r"lake|library|meadow|mountain|ocean|office|onsen|playground|pond|pool|restaurant|river|road|ruins|shrine|"
                   r"space|stadium|stage|storefront|street|temple|town|train_interior|train_station|village|waterfall)$")
CERCA = re.compile(r"\b(close-?up|portrait|upper body|face focus|eye focus|blurry background|(?:simple|white|black|grey|gradient) "
                   r"background)\b", re.IGNORECASE)


def pedido(positivo):
    """El lugar y la ropa que esta imagen tiene que mostrar: {lugar: [...], ropa: [...]}. {} si es una imagen sexual."""
    texto = re.sub(r"[_]", " ", positivo or "")
    if SEXUAL.search(texto):
        return {}
    pedidas = list(dict.fromkeys(_etiquetas(positivo)))
    lejos = not CERCA.search(texto)   # de cerca, el fondo y casi toda la ropa quedan fuera de cuadro
    return {"lugar": [t for t in pedidas if lejos and t in OPTION_TAGS["fondo"] and LUGAR.search(t)],
            "ropa": [t for t in pedidas if lejos and re.fullmatch(r"[\w-]+", t) and OUTFIT_TAG.search(t)
                     and t.count("_") <= 3]}


def memoria(carpeta_datos):
    """Lo que le falla a cada ficha."""
    return Path(carpeta_datos) / ARCHIVO if carpeta_datos else None


def aprendido(ruta, nombre):
    """(etiquetas a reforzar, negativo extra) de las fallas que esta ficha repite. ([], []) si no hay nada."""
    try:
        datos = json.loads(Path(ruta).read_text(encoding="utf-8")).get(nombre) if ruta else None
    except (OSError, ValueError, AttributeError):
        datos = None
    if not datos or datos.get("imagenes", 0) < MINIMO:
        return [], []
    refuerzos, negativo = [], []
    for clave, veces in (datos.get("fallas") or {}).items():
        if veces / datos["imagenes"] < PARTE:
            continue
        tipo, _, etiqueta = clave.partition(":")
        if tipo in ("fondo", "vestuario"):   # eran de aquella escena, no del personaje: no se arrastran a la próxima
            continue
        if tipo == "prohibida":
            negativo.append(etiqueta.replace("_", " "))
            continue
        if etiqueta:
            refuerzos.append(etiqueta)
        if tipo == "encuadre":
            refuerzos.extend(["full_body", "standing"])
        if tipo in NEGATIVO_FALLA:
            negativo.append(NEGATIVO_FALLA[tipo])
        if tipo in ("peinado", "pelo", "ojos", "tono", "tono_ojos", "retrato_pelo", "retrato_ojos") \
                and datos.get("vistos", {}).get(clave):
            negativo.append(datos["vistos"][clave].replace("_", " "))
    return list(dict.fromkeys(refuerzos)), list(dict.fromkeys(negativo))


def reforzar(texto, etiqueta, extra=0.2, tope=1.5):
    """Sube el peso de la etiqueta en el positivo (o la agrega con peso si no estaba)."""
    palabras = r"[ _]".join(map(re.escape, etiqueta.split("_")))
    patron = re.compile(r"\(\s*" + palabras + r"\s*:\s*([\d.]+)\s*\)|(?<![\w(])" + palabras + r"(?![\w:])", re.IGNORECASE)
    hallada = patron.search(texto)
    nombre = etiqueta.replace("_", " ")
    if not hallada:
        return f"({nombre}:{1 + extra:.2f}), " + texto
    actual = float(hallada.group(1)) if hallada.group(1) else 1.0
    return texto[:hallada.start()] + f"({nombre}:{min(tope, actual + extra):.2f})" + texto[hallada.end():]


# Ojos con vida (pedido del 11-12: «sus ojos salen muy apagados»). Se revisa antes de generar cada imagen: si el
# prompt pide un color de ojos, un «light_X_eyes» al lado del color fuerte lo lava (Yuki: purple + light_purple),
# así que se saca; se suman pestañas y el reflejo del ojo, y «empty_eyes» (mirada sin vida) va al negativo.
OJOS_COLOR = re.compile(r"\(?\s*((?:light|dark)[ _])?(black|blue|brown|green|grey|orange|pink|purple|red|yellow|aqua|"
                        r"amber|gold)[ _]eyes\b", re.IGNORECASE)
OJOS_VIVOS = ("eyelashes", "eye_reflection")
SIN_OJOS = re.compile(r"\b(closed[ _]eyes|covered[ _]eyes|blindfold|eyes[ _]closed|empty[ _]eyes|hypnosis|"
                      r"mind[ _]control)\b", re.IGNORECASE)


def ojos_vivos(positivo, negativo):
    """El positivo y el negativo con los ojos revisados antes de generar (ver arriba). Sin color de ojos en el
    prompt, u ojos cerrados o vacíos pedidos a propósito, no toca nada."""
    colores = OJOS_COLOR.findall(positivo)
    if not colores or SIN_OJOS.search(positivo):
        return positivo, negativo
    fuertes = {color.lower() for claro, color in colores if not claro}
    partes = [p.strip() for p in positivo.split(",")]
    limpias = []
    for parte in partes:
        m = re.fullmatch(r"\(?\s*light[ _](\w+)[ _]eyes(?:\s*:\s*[\d.]+)?\s*\)?", parte, re.IGNORECASE)
        if m and m.group(1).lower() in fuertes:
            continue   # «light_purple_eyes» junto a «purple_eyes»: lava el color
        limpias.append(parte)
    positivo = ", ".join(p for p in limpias if p)
    tiene = {re.sub(r"[ _]+", "_", t.strip(" ()").split(":")[0].lower()) for t in positivo.split(",")}
    nuevas = [t for t in OJOS_VIVOS if t not in tiene]
    if nuevas:
        positivo = positivo.rstrip(", ") + ", " + ", ".join(t.replace("_", " ") for t in nuevas)
    if "empty eyes" not in negativo.lower().replace("_", " "):
        negativo = (negativo.strip().rstrip(",") + ", empty eyes") if negativo.strip() else "empty eyes"
    return positivo, negativo


# De cuerpo entero los detalles finos del ojo no se ven y piden un primer plano: Suisei salía parada delante de su
# propia cara gigante. Medido el 23-12-2026: sin ellos y con un lugar cualquiera, desaparece.
DETALLE_OJO = re.compile(r"^(?:eyelashes|long_eyelashes|thick_eyelashes|eye_reflection|sparkling_eyes|"
                         r"(?:star|heart|symbol|flower)s?_in_eyes?|(?:star|heart|symbol)-shaped_pupils|deep_[a-z]+_eyes)$")
CON_LUGAR = re.compile(r"background|\b(?:indoors|outdoors)\b", re.IGNORECASE)


def cuerpo_entero(positivo, escritas=(), lugar=True):
    """Una toma de cuerpo entero, sin lo que la vuelve primer plano. escritas: lo que el usuario puso a mano, que queda.
    lugar: la escena ya dice dónde está; sin eso, «indoors»."""
    partes = [p.strip() for p in positivo.split(",") if p.strip()]
    nombre = lambda t: to_tag(t.strip(" ()").split(":")[0])  # noqa: E731
    etiquetas = {nombre(p) for p in partes}
    if "full_body" not in etiquetas:
        return positivo
    escritas = {nombre(t) for t in escritas}
    partes = [p for p in partes if nombre(p) in escritas or not DETALLE_OJO.match(nombre(p))]
    if not lugar and not CON_LUGAR.search(positivo):
        partes.append("indoors")
    return ", ".join(partes)


def aplicar(positivo, negativo, refuerzos, extra_negativo):
    """Lo aprendido, sin ir contra lo que pide esta imagen: una prenda de Escena no va al negativo porque a la ficha le
    sobre en su traje, y el cuerpo entero se refuerza solo si esta imagen lo pide (no con «Primer plano» o sentada)."""
    pedidas = set(_etiquetas(positivo))
    if "full_body" not in pedidas:
        extra_negativo = [parte for parte in extra_negativo if parte != NEGATIVO_FALLA["encuadre"]]
    refuerzos = [t for t in refuerzos if t not in ("full_body", "standing") or t in pedidas]
    extra_negativo = [", ".join(t.strip() for t in parte.split(",") if to_tag(t) not in pedidas) for parte in extra_negativo]
    extra_negativo = [parte for parte in extra_negativo if parte]
    for etiqueta in refuerzos:
        positivo = reforzar(positivo, etiqueta)
    if extra_negativo:
        tiene = {t.strip().lower() for t in negativo.split(",")}
        nuevas = [t.strip() for parte in extra_negativo for t in parte.split(",") if t.strip().lower() not in tiene]
        negativo = ", ".join([negativo.strip().rstrip(",")] + nuevas) if negativo.strip() else ", ".join(nuevas)
    return positivo, negativo
