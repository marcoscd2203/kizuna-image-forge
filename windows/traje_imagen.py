"""«Agregar un traje»: de una imagen (un traje alternativo, uno oficial o el de un fan art que elige el usuario) a la lista
de trajes de una ficha, sin reentrenar (pedido del 26-12-2026). La PC lee las prendas con los etiquetadores WD y Camie y,
si Gemini está disponible, él la mira y completa lo que falte. La LoRA y el resto de la ficha no se tocan.
Con agregar_a_vestimenta el traje no va a una ficha sino a Vestimenta, dentro de Escena, para cualquier personaje."""
import base64
import io
import re

from puente import gemini, gemini_vision
from puente.imagenes_web import (COLORS, OUTFIT_ACTION, OUTFIT_BASICS, OUTFIT_EXTRA, ROPA_TAG, ZONAS, outfit_name,
                                 prendas_en_orden, traje_completo)

SEGURO = 0.35
PRENDAS, POR_ZONA = 24, 5   # es un solo traje, visto entero: con las 14 de los trajes del dataset se perdían los adornos
# Lo que hace reconocible a un traje y no es una prenda: el de Santa perdía los pompones y la hebilla (26-12-2026)
ADORNO = re.compile(r"(?:^|_)(?:costume|cosplay|pom_poms?|pom_pom_\(clothes\)|buckle|trim|lace|frills|ruffles?|buttons|tassel|gem|"
                    r"embroidery|epaulettes|aiguillette|garter|garters|corset|bodice|bell|chain|zipper|bobby_socks|wings|halo|"
                    r"polka_dot|striped|print|gold|petticoat|bandana|mittens|goggles|badge|emblem|armband|feathers?)(?:$|_)")
MAXIMO = 20          # trajes por ficha: la lista de Escena los muestra todos
PEDIDO = """Estas imágenes muestran a «{nombre}» con un traje que hay que copiar igual. Un etiquetador anotó estas prendas, con
errores y faltantes: {prendas}

Vestilo de la cabeza a los pies como si tuvieras que coserlo. Respondé SOLO un objeto JSON:
{{"titulo": "", "abrigo": [], "arriba": [], "abajo": [], "medias": [], "calzado": [], "cuello": [], "otros": [], "adornos": [], "colores": {{}}, "equivocadas": []}}
- "titulo": nombre corto del traje en castellano (Uniforme de verano, Vestido de gala…), sin el nombre del personaje.
- Cada lista: etiquetas de Danbooru de lo que SE VE, con su color y su forma (white_jacket, pleated_skirt además de black_skirt).
  Un vestido o una prenda entera va en "arriba". Si una zona no se ve, su lista va vacía: no inventes.
- "adornos": los detalles que lo hacen reconocible, uno por uno: moños y lazos con su color y dónde van (red_bow, neck_ribbon,
  wrist_bow), pompones (pom_pom_(clothes)), hebillas (belt_buckle), botones, ribetes, encaje, estampado. Mirá también las manos,
  la cintura y los bordes. Si es un disfraz, su etiqueta general (santa_costume, witch_costume).
- "colores": cada etiqueta sin color de la lista anotada o de la tuya (ribbon, bow, boots, skirt), con la misma prenda y su
  color: {{"ribbon": "red_ribbon", "bow": "red_bow"}}. Si hay un moño chico en cada guante o muñeca, va wrist_bow o wrist_ribbon
  en "adornos".
- "equivocadas": las anotadas que no se ven o son de otro color.
- El adorno del pelo, las uñas pintadas, los ojos y la pose son del personaje, no del traje. Un gorro sí es del traje.
Color y forma van en etiquetas separadas: brown_skirt y pleated_skirt, nunca brown_pleated_skirt. Solo etiquetas que existan en Danbooru, en minúsculas y con guiones bajos. Si dudás de una, no la pongas."""


def _es_prenda(tag):
    return bool((ROPA_TAG.search(tag) or tag in OUTFIT_EXTRA or ADORNO.search(tag)) and "hair" not in tag and not OUTFIT_ACTION.search(tag))


def _zona(tag):
    tag = tag.replace("sundress", "dress")
    return next((i for i, zona in enumerate(ZONAS) if zona.search(tag)), None)


def un_color(prendas, vistas):
    """«red_belt» y «black_belt» a la vez: queda el color que también vio el etiquetador."""
    def base(t):
        color = re.match(rf"(?:{COLORS})_", t)
        return t[color.end():] if color else ""
    vistos = {base(t) for t in prendas if t in vistas and base(t)}
    return [t for t in prendas if t in vistas or base(t) not in vistos]


def partes(tag):
    """Lo que se rescata de una etiqueta que no existe: «brown_pleated_skirt» → brown_skirt y pleated_skirt; «red_serafuku» →
    serafuku; «black_kneehighs» → kneehighs y black_socks."""
    color = re.match(rf"(?:{COLORS})_", tag)
    color, resto = (color.group(0), tag[color.end():]) if color else ("", tag)
    palabras = resto.split("_")
    base = palabras[-1]
    salida = [resto] + ([f"{color}{base}"] if color else []) + ([f"{palabras[0]}_{base}", base] if len(palabras) > 1 else [])
    if color and base in ("kneehighs", "kneehigh"):
        salida.append(color + "socks")
    return [t for t in dict.fromkeys(salida) if t != tag]


def descartada(tag, prob, suyas):
    """¿Se va una prenda que Gemini marcó como equivocada? Solo si puso otra en su lugar, o si el etiquetador dudaba: a veces
    marca la correcta y propone una etiqueta que no existe, y el uniforme de Nao quedaba sin falda ni chaqueta."""
    if tag in suyas:
        return False
    zona = _zona(tag)
    return prob < 0.6 or (zona is not None and any(_zona(t) == zona for t in suyas))


def _parte(datos):
    from PIL import Image
    with Image.open(io.BytesIO(datos)) as imagen:
        if imagen.mode in ("RGBA", "LA", "P"):
            imagen = imagen.convert("RGBA")
            fondo = Image.new("RGB", imagen.size, "white")
            fondo.paste(imagen, mask=imagen.getchannel("A"))
            imagen = fondo
        imagen = imagen.convert("RGB")
        imagen.thumbnail((1024, 1024))
        salida = io.BytesIO()
        imagen.save(salida, "JPEG", quality=90)
    return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(salida.getvalue()).decode("ascii")}}


def leer(datos, etiquetar, nombre=""):
    """{"titulo", "prendas", "gemini"} de la imagen. ValueError si no se ve ropa."""
    vistas = {str(e.get("etiqueta", "")): float(e.get("prob") or 0) for e in etiquetar(datos).get("etiquetas") or []
              if e.get("tipo") == "general" and float(e.get("prob") or 0) >= SEGURO}
    prendas, titulo, ayudo = [t for t in vistas if _es_prenda(t)], "", False
    if gemini.ve_imagenes():
        try:
            fila = gemini.ver(PEDIDO.format(nombre=nombre, prendas=", ".join(prendas) or "ninguna"), [_parte(datos)])
            colores = {gemini_vision.clave(k): v for k, v in (fila.get("colores") or {}).items() if isinstance(v, str)}
            pedidas = [gemini_vision.clave(t) for z in (*(fila.get(z) for z in (*gemini_vision.ZONAS_TRAJE, "adornos")),
                                                        list(colores.values())) if isinstance(z, list) for t in z]
            sirven = gemini_vision.validas([[x for t in pedidas for x in (t, *partes(t))]])
            suyas = [x for t in pedidas for x in ((t,) if t in sirven else partes(t)) if x in sirven
                     and "hair" not in x and not OUTFIT_ACTION.search(x)]   # la zona ya dice que es una prenda
            if len(suyas) >= 2:
                malas = {gemini_vision.clave(t) for t in fila.get("equivocadas") or [] if isinstance(t, str)}
                pintadas = {k for k, v in colores.items() if gemini_vision.clave(v) in sirven and gemini_vision.clave(v) != k}
                prendas = list(dict.fromkeys(t for t in [*suyas, *(t for t in prendas if t not in malas or not descartada(t, vistas[t], suyas))]
                                             if t not in pintadas))
                prendas, ayudo = un_color(prendas, vistas), True
                titulo = re.sub(r"[:\n\r]+", " ", str(fila.get("titulo") or "")).strip()[:40]
                titulo = titulo[:1].upper() + titulo[1:]
        except (gemini.GeminiError, OSError, ValueError, TypeError, AttributeError):
            pass   # con lo que vieron los etiquetadores de la PC alcanza
    prendas = sin_repetidas(prendas_en_orden(prendas, PRENDAS, POR_ZONA))
    if len(prendas) < 2:
        raise ValueError("No se reconoce la ropa en esta imagen: probá con una donde el traje se vea entero y de frente.")
    titulo = titulo or outfit_name(prendas) or next((t for k, t in OUTFIT_BASICS if any(k in p for p in prendas)), "Traje")
    return {"titulo": titulo, "prendas": prendas, "gemini": ayudo}


def sin_repetidas(prendas):
    """Sin lo que otra etiqueta ya dice mejor: «red_headwear» con «red_hat», «fur_trim» con «fur-trimmed_dress»."""
    hay = set(prendas)
    sobra = {t for t in prendas if t.endswith("_headwear") and t.replace("_headwear", "_hat") in hay}
    if any(t.startswith("fur-trimmed_") for t in prendas):
        sobra.add("fur_trim")
    return [t for t in prendas if t not in sobra]


def sumar(trajes, titulo, prendas):
    """(lista nueva, título con que quedó). Lo que ya estaba no se toca; un nombre repetido se numera."""
    lineas = [x.strip() for x in str(trajes or "").splitlines() if x.strip()]
    if len(lineas) >= MAXIMO:
        raise ValueError(f"Esta ficha ya tiene {MAXIMO} trajes: borrá alguno desde Personajes.")
    usados = {x.partition(":")[0].strip().lower() for x in lineas}
    titulo = " ".join(re.sub(r"[:\n\r]+", " ", str(titulo or "")).split())[:40] or "Traje"
    libre, n = titulo, 2
    while libre.lower() in usados:
        libre, n = f"{titulo} {n}", n + 1
    return "\n".join([*lineas, f"{libre}: {', '.join(prendas)}"]), libre


def agregar(library, ident, datos, etiquetar, titulo=""):
    """Lee la imagen y suma el traje a la ficha. {"nombre", "traje", "prendas", "completo", "gemini"}."""
    entry = library.character(ident)
    if not entry:
        raise ValueError("Esa ficha ya no existe.")
    leido = leer(datos, etiquetar, entry["nombre"])
    entry = library.character(ident)   # leer tarda: si la ficha se editó mientras tanto, vale esa edición
    if not entry:
        raise ValueError("Esa ficha ya no existe.")
    entry["trajes"], puesto = sumar(entry.get("trajes"), titulo or leido["titulo"], leido["prendas"])
    library.save_character(entry)
    return {"nombre": entry["nombre"], "traje": puesto, "prendas": ", ".join(leido["prendas"]),
            "completo": traje_completo(leido["prendas"]), "gemini": leido["gemini"]}


def agregar_a_vestimenta(datos, etiquetar, titulo=""):
    """Lee la imagen y suma el traje a Vestimenta (Escena), para cualquier personaje. Lo mismo que «agregar», con
    «nombre» vacío. No pisa ninguna opción: un nombre repetido se numera."""
    from puente.escena import NAME_LIMIT, SCENE_OPTIONS, TEXT_LIMIT, refresh_custom, save_option
    leido = leer(datos, etiquetar, "un personaje cualquiera")
    prendas = leido["prendas"]
    while len(", ".join(prendas)) > TEXT_LIMIT:
        prendas = prendas[:-1]
    refresh_custom()
    usados = {n.casefold() for n in SCENE_OPTIONS["ropa"][1]}
    titulo = " ".join(str(titulo or leido["titulo"]).split())[:NAME_LIMIT - 4]
    libre, n = titulo, 2
    while libre.casefold() in usados:
        libre, n = f"{titulo} {n}", n + 1
    puesto = save_option("ropa", libre, ", ".join(prendas).replace("_", " "))
    return {"nombre": "", "traje": puesto, "prendas": ", ".join(prendas), "completo": traje_completo(prendas),
            "gemini": leido["gemini"]}
