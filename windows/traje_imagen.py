"""«Agregar un traje»: de una imagen (un traje alternativo, uno oficial o el de un fan art que elige el usuario) a la lista
de trajes de una ficha, sin reentrenar (pedido del 26-12-2026). La PC lee las prendas con los etiquetadores WD y Camie y,
si Gemini está disponible, él la mira y completa lo que falte. La LoRA y el resto de la ficha no se tocan.
Con agregar_a_vestimenta el traje no va a una ficha sino a Vestimenta, dentro de Escena, para cualquier personaje.
Todo queda contado: «pasos» (qué hizo y cuánto tardó) e «informe» (cada prenda, si se agregó o no y por qué), y lo que
dice «agregada» se leyó de vuelta de lo guardado (pedido del 27-12-2026)."""
import base64
import io
import re
import time

from puente import gemini, gemini_vision
from puente.imagenes_web import (COLORS, NOT_A_DRESS, OUTFIT_ACTION, OUTFIT_BASICS, OUTFIT_EXTRA, ROPA_TAG, ZONAS, outfit_name,
                                 prendas_en_orden, traje_completo)

SEGURO = 0.35
PRENDAS, POR_ZONA = 24, 5   # es un solo traje, visto entero: con las 14 de los trajes del dataset se perdían los adornos
# Lo que hace reconocible a un traje y no es una prenda: el de Santa perdía los pompones y la hebilla (26-12-2026)
ADORNO = re.compile(r"(?:^|_)(?:costume|cosplay|pom_poms?|pom_pom_\(clothes\)|buckle|trim|lace|frills|ruffles?|buttons|tassel|gem|"
                    r"embroidery|epaulettes|aiguillette|garter|garters|corset|bodice|bell|chain|zipper|bobby_socks|wings|halo|"
                    r"polka_dot|striped|print|gold|petticoat|bandana|mittens|goggles|badge|emblem|armband|feathers?)(?:$|_)")
MAXIMO = 20          # trajes por ficha: la lista de Escena los muestra todos
ZONA = ("Enteriza", "Abrigo", "Arriba", "Abajo", "Medias", "Calzado", "Cuello y cintura", "Adornos y accesorios")
# En qué recorte se ve cada zona. Una prenda enteriza no sale de un recorte: en el de la cintura, una camisa metida en la
# falda parece un vestido (Ayumu, 27-12-2026: «blue_dress» con 0,81)
CERCA = ((), ("torso",), ("torso",), ("cintura",), ("cintura", "piernas"), ("piernas",), ("torso", "cintura"),
         ("torso", "cintura", "piernas"))
EN_LA_CABEZA = re.compile(r"(^|_)(hats?|cap|beret|deerstalker|headwear|headdress|hood|crown|tiara|veil|earrings|goggles|halo)($|_)")
NO_ES_TRAJE = re.compile(r"_focus$|alternate_costume$|_braid$|^cosplay$")
CLASES = (("mangas", {"largas": r"^long_sleeves$", "cortas": r"(^|_)short_sleeves$", "sin mangas": r"^sleeveless$"}),
          ("lo de abajo", {"falda": r"(^|_)(mini)?skirt$", "pantalón": r"(^|_)(pants|jeans|trousers)$", "short": r"(^|_)shorts$"}),
          ("las medias", {"altas": r"(^|_)thighhighs$", "enterizas": r"(^|_)pantyhose$", "a la rodilla": r"(^|_)kneehighs$"}),
          ("el calzado", {"botas": r"(^|_)boots$", "zapatos": r"(^|_)(shoes|sneakers|loafers|slippers)$", "sandalias": r"(^|_)sandals$"}))
DETALLE = 0.17
DEL_PELO = "es el moño del pelo: va con el personaje, no con el traje"
DUDA = 0.2           # desde acá una prenda descartada se cuenta en el informe
MAXIMO_DUDAS = 12
ESPERA_GEMINI = 5
IGUAL, MEJORABLE = 0.85, 4   # parecido para ser el mismo traje; con menos prendas que estas podría ser cualquiera
PEDIDO = """Estas imágenes muestran a «{nombre}» con un traje que hay que copiar igual. Un etiquetador anotó estas prendas, con
errores y faltantes: {prendas}
De estas otras duda: {dudas}. Ponelas en su lista solo si se ven.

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
    tag = NOT_A_DRESS.sub("shirt" if "shirt" in tag else "", tag.replace("sundress", "dress"))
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


class TrajeError(ValueError):
    """No se agregó nada: lleva lo que se hizo y lo que se vio, para mostrarlo igual."""

    def __init__(self, mensaje, pasos=(), informe=()):
        super().__init__(mensaje)
        self.pasos, self.informe = list(pasos), list(informe)


class Proceso:
    """Los pasos, con los segundos desde el principio. avisar(paso) los manda a la pantalla a medida que pasan."""

    def __init__(self, avisar=None):
        self.inicio, self.avisar, self.pasos = time.time(), avisar, []

    def __call__(self, texto, estado="ok"):
        paso = {"s": round(time.time() - self.inicio, 1), "texto": str(texto), "estado": estado}
        self.pasos.append(paso)
        if self.avisar:
            try:
                self.avisar(paso)
            except Exception:  # noqa: BLE001 — mostrar el avance nunca corta la lectura
                pass


def _votos(respuesta):
    """Lo que vio cada etiquetador en cada vista. Con una lista simple de etiquetas, todo es de la imagen entera."""
    if isinstance(respuesta.get("votos"), dict):
        return respuesta["votos"]
    return {str(e.get("etiqueta", "")): {"imagen": {"wd": float(e.get("prob") or 0)}} for e in respuesta.get("etiquetas") or []
            if e.get("tipo") == "general"}


def pesar(tag, vistas):
    """(seguridad de 0 a 1, ¿alcanza?, dónde se vio). Camie da 0,4 a cualquier cosa: su número se baja a la escala de WD."""
    def puntos(nombres):
        wd = max((float(vistas[n].get("wd") or 0) for n in nombres if n in vistas), default=0)
        camie = max((float(vistas[n].get("camie") or 0) for n in nombres if n in vistas), default=0)
        return wd, max(0.0, (camie - 0.4) / 0.57)
    zona = _zona(tag)
    entera = puntos(("imagen", "personaje"))
    # los recortes empiezan en el mentón: un gorro visto ahí es inventado
    cerca = puntos(() if EN_LA_CABEZA.search(tag) else CERCA[len(ZONAS) if zona is None else zona])
    lejos, de_cerca = max(entera), max(cerca)
    # sola, una vista de cerca tiene que estar más segura: sin ver el resto, el etiquetador imagina
    alcanza = lejos >= SEGURO or de_cerca >= 0.5 or min(cerca) >= 0.3 or (lejos >= 0.2 and de_cerca >= SEGURO)
    donde = "en la imagen entera y de cerca" if lejos >= SEGURO and de_cerca >= SEGURO else \
        "en la imagen entera" if lejos >= de_cerca else "de cerca"
    return min(1.0, max(lejos, de_cerca)), alcanza, donde


def _color(tag):
    """(color, prenda) de «red_belt»; ("", tag) si no nombra un color."""
    color = re.match(rf"({COLORS})_", tag)
    return (color.group(1), tag[color.end():]) if color else ("", tag)


def decidir(votos):
    """Lo que ve la PC sola: (prendas que van, {etiqueta: seguridad}, {etiqueta: motivo}). El motivo de una descartada dice
    por qué no va; el de una agregada, dónde se vio."""
    peso, van, motivos = {}, [], {}
    for tag, vistas in votos.items():
        if not _es_prenda(tag) or NO_ES_TRAJE.search(tag):
            continue
        peso[tag], alcanza, donde = pesar(tag, vistas)
        if alcanza:
            van.append(tag)
            motivos[tag] = f"la PC la vio {donde}"
        else:
            motivos[tag] = "poca seguridad: apenas se distingue"
    # el moño del pelo es del personaje, no del traje: si se ve tan seguro como el moño a secas y en el cuerpo no hay otro
    # (al cuello, en la cintura), es ese
    for adorno in ("ribbon", "bow"):
        pelo = max((pesar(t, v)[0] for t, v in votos.items() if t.endswith(f"hair_{adorno}")), default=0)
        solo = pesar(adorno, votos[adorno])[0] if adorno in votos else 0
        en_cuerpo = any(re.search(rf"^(neck|waist|wrist|back|chest|sleeve|leg|dress|skirt)_{adorno}$", t) for t in van) or \
            adorno == "bow" and any(t.endswith("bowtie") for t in van)
        if pelo >= SEGURO and pelo >= solo * 0.75 and not en_cuerpo:
            for tag in [t for t in peso if _color(t)[1] == adorno]:
                motivos[tag] = DEL_PELO
                if tag in van:
                    van.remove(tag)
    # un detalle de una prenda segura («frilled_skirt» con «skirt») alcanza con que lo repitan la vista entera y la de cerca
    for tag in peso:
        base = tag.rpartition("_")[2]
        if tag not in van and not _color(tag)[0] and base != tag and base in van and _zona(tag) not in (None, 0) \
                and any(v in votos[tag] for v in ("imagen", "personaje")) and any(v in votos[tag] for v in CERCA[_zona(tag)]) \
                and peso[tag] >= DETALLE:
            van.append(tag)
            motivos[tag] = f"detalle de «{base}»: se repite en la imagen entera y de cerca"
    # una prenda segura sin color: vale el color más probable, si se despega del segundo
    for tag in list(van):
        if _color(tag)[0] or any(_color(t) != ("", t) and _color(t)[1] == tag for t in van):
            continue
        colores = sorted((t for t in peso if _color(t)[0] and _color(t)[1] == tag), key=lambda t: -peso[t])
        if colores and peso[colores[0]] >= DUDA and (len(colores) == 1 or peso[colores[0]] >= peso[colores[1]] * 1.25):
            van.append(colores[0])
            motivos[colores[0]] = f"es el color más probable de «{tag.replace('_', ' ')}»"
    # dos colores de la misma prenda: el más seguro, salvo que los dos se vean casi igual de bien (una prenda de dos colores)
    for tag in list(van):
        color, base = _color(tag)
        rivales = [t for t in van if color and t != tag and _color(t)[0] and _color(t)[1] == base]
        mejor = max(rivales, key=peso.get, default=None)
        if mejor and peso[tag] < peso[mejor] * 0.8:
            van.remove(tag)
            motivos[tag] = f"se ve mejor en otro color: {mejor.replace('_', ' ')}"
    # lo que no se lleva a la vez: mangas largas y cortas, falda y pantalón
    for que, clases in CLASES:
        halladas = {n: [t for t in van if re.search(patron, t)] for n, patron in clases.items()}
        fuerza = {n: max(peso[t] for t in tags) for n, tags in halladas.items() if tags}
        if len(fuerza) < 2:
            continue
        gana = max(fuerza, key=fuerza.get)
        for n in fuerza:
            if fuerza[n] < fuerza[gana] * 0.8:
                for t in halladas[n]:
                    van.remove(t)
                    motivos[t] = f"contradice {que}: se ve más seguro «{gana}»"
    # unas botas hasta el muslo también le parecen medias (Himari); si las medias se ven bastante más, son medias
    botas = max((peso[t] for t in van if t.endswith("thigh_boots")), default=0)
    for t in [t for t in van if t.endswith("thighhighs") and botas >= peso[t] * 0.8]:
        van.remove(t)
        motivos[t] = "son las botas altas, no medias"
    return sorted(van, key=lambda t: -peso[t]), peso, motivos


def sin_gemini():
    """Por qué Gemini no mira esta imagen, o "" si la mira."""
    if gemini.ve_imagenes():
        return ""
    if not gemini.disponible():
        return "no hay clave cargada"
    if not gemini.activo():
        return "está apagado en Ajustes"
    if not gemini.manda_imagenes():
        return "en Ajustes está apagado mandarle imágenes"
    return "no respondió hace un rato y está en pausa unos minutos"


def leer(datos, etiquetar, nombre="", proceso=None):
    """{"titulo", "prendas", "gemini", "gemini_estado", "informe", "faltan"} de la imagen. TrajeError si no se ve ropa."""
    paso = proceso or Proceso()
    paso(f"La PC recibió la imagen ({max(1, len(datos) // 1024)} KB)")
    try:
        visto = etiquetar(datos)
    except ValueError as error:
        paso(str(error), "error")
        raise TrajeError(str(error), paso.pasos) from None
    prendas, vistas, motivos = decidir(_votos(visto))
    dentro = {}   # etiqueta → la que ya la dice mejor: no falta, está incluida
    origen = {t: "PC" for t in prendas}
    dudas = sorted((t for t in vistas if t not in prendas and vistas[t] >= DUDA), key=lambda t: -vistas[t])[:MAXIMO_DUDAS]
    if (visto.get("personajes") or 0) > 1:
        paso(f"Hay {visto['personajes']} personajes: se lee la ropa del más grande", "aviso")
    paso(f"El entrenador reconoció {len(prendas)} etiquetas de ropa y duda de {len(dudas)}")
    if not gemini.ve_imagenes() and gemini.manda_imagenes():
        gemini.reintentar()   # estaba en pausa por una falla anterior
    titulo, ayudo, estado_gemini = "", False, sin_gemini()
    if estado_gemini:
        paso(f"Sin Gemini: {estado_gemini}. Decide el entrenador solo", "aviso")
    else:
        paso("Gemini está mirando la imagen y revisando la lista…")
        try:
            pedido = PEDIDO.format(nombre=nombre, prendas=", ".join(prendas) or "ninguna", dudas=", ".join(dudas) or "ninguna")
            try:
                fila = gemini.ver(pedido, [_parte(datos)])
            except gemini.GeminiError as error:
                if getattr(error, "codigo", 0) not in (500, 503):
                    raise
                paso("Gemini está saturado: lo intento otra vez", "aviso")
                time.sleep(ESPERA_GEMINI)
                gemini.reintentar()
                fila = gemini.ver(pedido, [_parte(datos)])
            colores = {gemini_vision.clave(k): v for k, v in (fila.get("colores") or {}).items() if isinstance(v, str)}
            pedidas = [gemini_vision.clave(t) for z in (*(fila.get(z) for z in (*gemini_vision.ZONAS_TRAJE, "adornos")),
                                                        list(colores.values())) if isinstance(z, list) for t in z]
            sirven = gemini_vision.validas([[x for t in pedidas for x in (t, *partes(t))]])
            suyas = [x for t in pedidas for x in ((t,) if t in sirven else partes(t)) if x in sirven
                     and "hair" not in x and not OUTFIT_ACTION.search(x)
                     and motivos.get(_color(x)[1]) != DEL_PELO]   # la zona ya dice que es una prenda
            if len(suyas) >= 2:
                malas = {gemini_vision.clave(t) for t in fila.get("equivocadas") or [] if isinstance(t, str)}
                pintadas = {k: gemini_vision.clave(v) for k, v in colores.items()
                            if gemini_vision.clave(v) in sirven and gemini_vision.clave(v) != k}
                antes = list(prendas)
                prendas = list(dict.fromkeys(t for t in [*suyas, *(t for t in antes if t not in malas or not descartada(t, vistas[t], suyas))]
                                             if t not in pintadas))
                # sacó «pink_hat» y quedaba «hat»: si no la nombró de otra forma, se va también la prenda sola
                prendas = [t for t in prendas if t in suyas or not any(
                    _color(o)[1] == t and _color(o)[0] and o not in prendas and o in malas for o in antes)
                    or any(_color(o)[0] and _color(o)[1] == t for o in prendas)]
                todas, prendas = prendas, un_color(prendas, set(antes))
                for t in antes:
                    if t in pintadas:
                        motivos[t], dentro[t] = "Gemini le puso el color", pintadas[t]
                    elif t not in todas:
                        motivos[t] = "Gemini dice que no se ve o que es otra prenda"
                for t in dict.fromkeys(suyas):
                    origen[t] = "Gemini y PC" if t in antes else "Gemini"
                    motivos[t] = "la vieron la PC y Gemini" if t in antes else "la vio Gemini"
                    if t in todas and t not in prendas:
                        motivos[t] = "la PC la ve en otro color"
                for t in pedidas:   # lo que nombró y no existe en Danbooru: el modelo de imagen no lo entendería
                    if t not in sirven and t not in vistas:
                        origen[t], motivos[t] = "Gemini", "no es una etiqueta de Danbooru de uso común"
                        if set(partes(t)) & sirven:
                            motivos[t] += ": se anotó por partes"
                ayudo = True
                titulo = re.sub(r"[:\n\r]+", " ", str(fila.get("titulo") or "")).strip()[:40]
                titulo = titulo[:1].upper() + titulo[1:]
                paso(f"Gemini sumó {len([t for t in prendas if t not in antes])} etiquetas y sacó {len([t for t in antes if t not in prendas])}")
            else:
                estado_gemini = "contestó, pero sin etiquetas que sirvan"
        except gemini.GeminiError as error:
            estado_gemini = str(error)
        except (OSError, ValueError, TypeError, AttributeError):
            estado_gemini = "contestó algo que no se pudo usar"
        if not ayudo:   # con lo que vio la PC alcanza
            paso(f"Gemini no ayudó: {estado_gemini.rstrip('.')}. Decide el entrenador solo", "aviso")
    candidatas, ordenadas = prendas, prendas_en_orden(prendas, PRENDAS, POR_ZONA)
    prendas = sin_repetidas(ordenadas)
    for t in candidatas:
        if t not in prendas:
            mejor = next((o for o in prendas if o.endswith("_" + t)), "")
            if not mejor and t in ordenadas:   # sin_repetidas: «red_headwear» con «red_hat», «fur_trim» con «fur-trimmed_dress»
                mejor = t.replace("_headwear", "_hat") if t.endswith("_headwear") else next(o for o in prendas if o.startswith("fur-trimmed_"))
            if mejor:
                dentro[t], motivos[t] = mejor, "ya lo dice mejor otra etiqueta"
            else:
                motivos[t] = "sobra: ya hay bastantes de esa zona"
    fuera = [t for t in dict.fromkeys([*candidatas, *(t for t in origen if t in motivos), *dudas]) if t not in prendas]
    dentro = {t: mejor for t, mejor in dentro.items() if mejor in prendas}
    fuera.sort(key=lambda t: t not in dentro)
    informe = [_fila(t, True, motivos, vistas, origen) for t in prendas] + \
        [_fila(t, False, motivos, vistas, origen, dentro.get(t, "")) for t in fuera]
    if len(prendas) < 2:
        paso("No se agregó nada: casi no se reconoce ropa", "error")
        for f in informe:
            if f["agregada"]:
                f.update(agregada=False, motivo="no alcanza para armar un traje")
            f["dentro"] = ""
        raise TrajeError("No se reconoce la ropa en esta imagen: probá con una donde el traje se vea entero y de frente.", paso.pasos, informe)
    titulo = titulo or outfit_name(prendas) or describir(prendas) or next((t for k, t in OUTFIT_BASICS if any(k in p for p in prendas)), "Traje")
    return {"titulo": titulo, "prendas": prendas, "gemini": ayudo, "gemini_estado": "" if ayudo else estado_gemini,
            "informe": informe, "faltan": faltantes(prendas, visto.get("vistas"))}


TONOS = {"aqua": "celeste", "black": "negr", "blonde": "amarill", "blue": "azul", "brown": "marrón", "green": "verde", "grey": "gris",
         "orange": "naranja", "pink": "rosa", "purple": "violeta", "red": "roj", "silver": "platead", "white": "blanc",
         "yellow": "amarill", "light_blue": "celeste", "light_brown": "beige", "dark_blue": "azul oscuro",
         "light_purple": "lila", "dark_green": "verde oscuro"}
NOMBRES = {"dress": ("Vestido", "o"), "skirt": ("Falda", "a"), "pants": ("Pantalón", "o"), "jeans": ("Jean", "o"),
           "shorts": ("Short", "o"), "leggings": ("Calza", "a"), "jacket": ("Chaqueta", "a"), "coat": ("Abrigo", "o"),
           "cardigan": ("Cárdigan", "o"), "hoodie": ("Buzo", "o"), "sweater": ("Suéter", "o"), "blouse": ("Blusa", "a"),
           "shirt": ("Camisa", "a"), "camisole": ("Musculosa", "a"), "vest": ("Chaleco", "o")}


def describir(prendas):
    """«Falda blanca y camisa rosa»: el nombre de un conjunto común. «Conjunto con falda 2» no decía cuál era."""
    def nombrar(bases):
        for base in bases:
            for tag in prendas:
                color, resto = _color(tag)
                if color and resto == base:
                    tono, (nombre, genero) = TONOS.get(color, ""), NOMBRES[base]
                    return f"{nombre} {tono + genero if tono.endswith(('gr', 'ill', 'j', 'ad', 'nc')) else tono}".strip()
        return ""
    abajo = nombrar(("dress", "skirt", "pants", "jeans", "shorts", "leggings"))
    arriba = nombrar(("jacket", "coat", "cardigan", "hoodie", "sweater", "blouse", "shirt", "camisole", "vest"))
    if abajo and arriba:
        return f"{abajo} y {arriba[:1].lower()}{arriba[1:]}"[:40]
    return abajo


def _fila(tag, agregada, motivos, vistas, origen, dentro=""):
    """«dentro»: no va suelta porque otra etiqueta agregada ya la incluye («skirt» en «black_skirt»)."""
    zona = _zona(tag)
    return {"etiqueta": tag, "zona": ZONA[len(ZONAS) if zona is None else zona], "agregada": agregada, "dentro": dentro,
            "motivo": motivos.get(tag, ""), "seguridad": round(vistas[tag], 2) if tag in vistas else None,
            "origen": origen.get(tag, "PC")}


def faltantes(prendas, vistas=None):
    """Las zonas del cuerpo que quedaron sin ninguna prenda, con el porqué: para saber qué completar a mano."""
    hay = {_zona(t) for t in prendas}
    salida = []
    for nombre, zonas, recorte in (("Arriba", {0, 1, 2}, "torso"), ("Abajo", {0, 3}, "cintura"), ("Medias", {4}, "piernas"),
                                   ("Calzado", {5}, "piernas")):
        if not hay & zonas:
            cortada = vistas and recorte not in vistas
            salida.append(f"{nombre}: " + ("la imagen no llega a mostrarlo" if cortada else "no lleva o no se reconoció"))
    return salida


def _dice(tag, otras):
    """¿Alguna de `otras` ya dice esta prenda, igual o con más detalle? («skirt» en «white_skirt»; «ribbon» no en «red_bow»)."""
    return tag in otras or any(o.endswith("_" + tag) for o in otras)


def parecido(prendas, trajes):
    """(qué, nombre, etiquetas) del traje ya guardado que es este mismo; ("", "", []) si es nuevo. «igual»: no le falta nada.
    «mejorable»: es una lectura más pobre del mismo; las etiquetas son las suyas más lo que le faltaba, sin perder ninguna.
    trajes: {nombre: etiquetas}."""
    mejor = ("", "", [])
    for nombre, texto in trajes.items():
        suyas = [gemini_vision.clave(t) for t in str(texto).split(",") if t.strip()]
        if len(suyas) < 2:
            continue
        nuevas = sum(_dice(t, suyas) for t in prendas) / len(prendas)
        viejas = sum(_dice(t, prendas) for t in suyas) / len(suyas)
        if nuevas >= IGUAL and viejas >= IGUAL:
            return "igual", nombre, suyas
        # dos colores distintos de la misma prenda no son el mismo traje
        colores = {_color(t)[1]: _color(t)[0] for t in prendas if _color(t)[0]}
        choca = any(_color(t)[0] and colores.get(_color(t)[1], _color(t)[0]) != _color(t)[0] for t in suyas)
        con_color = any(_color(t)[0] and t in prendas for t in suyas)   # «shirt, skirt, shoes» sin color sería cualquiera
        if not mejor[0] and viejas >= IGUAL and len(suyas) >= MEJORABLE and con_color and not choca:
            suma = [*prendas, *(t for t in suyas if not _dice(t, prendas))]
            mejor = ("mejorable", nombre, prendas_en_orden(suma, len(suma), len(suma)))
    return mejor


def _ya_estaba(leido, nombre, paso, donde):
    for f in leido["informe"]:
        if f["agregada"]:
            f.update(agregada=False, dentro=nombre, motivo="ya estaba")
    paso(f"No se repite: es el mismo traje que «{nombre}», que ya está en {donde}", "aviso")


def _mejora(leido, antes, paso, nombre):
    """Anota qué prendas nuevas recibe el traje que ya estaba."""
    faltaban = [t for t in leido["prendas"] if t not in antes]
    paso(f"«{nombre}» ya estaba, pero incompleto: se le suman {len(faltaban)} etiquetas y no se le saca ninguna")
    for f in leido["informe"]:
        if f["agregada"] and f["etiqueta"] in antes:
            f["motivo"] = "ya la tenía"


def _comprobar(leido, guardadas, donde, paso):
    """Lo «agregado» es lo que se lee de vuelta de lo guardado, no lo que se quiso guardar."""
    guardadas = {gemini_vision.clave(t) for t in guardadas}
    for f in leido["informe"]:
        if f["agregada"] and gemini_vision.clave(f["etiqueta"]) not in guardadas:
            f["agregada"] = False
            f["motivo"] = "no entró: el texto llegó al largo máximo" if f["etiqueta"] in leido.get("recortadas", ()) else \
                "no quedó guardada"
    van = sum(f["agregada"] for f in leido["informe"])
    no = sum(not f["agregada"] and not f["dentro"] for f in leido["informe"])
    paso(f"Guardado y comprobado en {donde}: {van} agregadas, {no} no",
         "ok" if van >= len(leido["prendas"]) else "aviso")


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


def opcion_en_escena(entry, puesto):
    """(opción de Vestimenta, dónde está) de un traje de la ficha: ahí no figura con su nombre sino con su número."""
    from puente.escena import ALTERNATE_OUTFITS, ALTERNATE_RANDOM, outfit_list
    n = next((i for i, (nombre, _) in enumerate(outfit_list(entry)) if nombre == puesto), len(ALTERNATE_OUTFITS))
    donde = f"Escena → Vestimenta, con {entry['nombre']} elegido como personaje. En su ficha se llama «{puesto}»"
    if n < len(ALTERNATE_OUTFITS):
        return ALTERNATE_OUTFITS[n], donde
    return ALTERNATE_RANDOM, donde + f". Escena elige por número hasta el {len(ALTERNATE_OUTFITS)}: este sale solo por sorteo"


def _respuesta(nombre, puesto, prendas, leido, paso, resultado="nuevo", opcion=None):
    """resultado: «nuevo», «mejorado» (completó uno que ya estaba) o «existe» (no se tocó nada). «opcion» es cómo se llama en
    Escena y «donde», cómo llegar."""
    opcion, donde = opcion or (puesto, "Escena → Vestimenta, para cualquier personaje")
    paso(f"Listo. En Vestimenta la opción se llama «{opcion}»")
    return {"nombre": nombre, "resultado": resultado, "opcion": opcion, "donde": donde, "traje": puesto, "prendas": ", ".join(prendas), "completo": traje_completo(prendas),
            "gemini": leido["gemini"], "gemini_estado": leido["gemini_estado"], "informe": leido["informe"],
            "faltan": leido["faltan"], "pasos": paso.pasos}


def agregar(library, ident, datos, etiquetar, titulo="", avisar=None):
    """Lee la imagen y suma el traje a la ficha. {"nombre", "traje", "prendas", "completo", "gemini", "gemini_estado",
    "informe", "faltan", "pasos"}. avisar(paso) recibe cada paso cuando pasa."""
    paso = Proceso(avisar)
    entry = library.character(ident)
    if not entry:
        raise ValueError("Esa ficha ya no existe.")
    leido = leer(datos, etiquetar, entry["nombre"], paso)
    entry = library.character(ident)   # leer tarda: si la ficha se editó mientras tanto, vale esa edición
    if not entry:
        raise ValueError("Esa ficha ya no existe.")
    donde = f"la ficha de {entry['nombre']}"
    guardados = {x.partition(":")[0].strip(): x.partition(":")[2] for x in str(entry.get("trajes") or "").splitlines() if ":" in x}
    que, puesto, juntas = parecido(leido["prendas"], guardados)
    if que == "igual":
        _ya_estaba(leido, puesto, paso, donde)
        return _respuesta(entry["nombre"], puesto, juntas, leido, paso, "existe", opcion_en_escena(entry, puesto))
    try:
        if que == "mejorable":
            _mejora(leido, {gemini_vision.clave(t) for t in guardados[puesto].split(",")}, paso, puesto)
            entry["trajes"] = "\n".join(f"{puesto}: {', '.join(juntas)}" if x.partition(":")[0].strip() == puesto else x
                                        for x in str(entry["trajes"]).splitlines())
        else:
            paso(f"Es un traje nuevo para {donde}")
            entry["trajes"], puesto = sumar(entry.get("trajes"), titulo or leido["titulo"], leido["prendas"])
    except ValueError as error:
        for f in leido["informe"]:
            f.update(agregada=False, dentro="", motivo="la ficha está llena" if f["agregada"] else f["motivo"])
        paso(str(error), "error")
        raise TrajeError(str(error), paso.pasos, leido["informe"]) from None
    library.save_character(entry)
    lineas = str((library.character(ident) or {}).get("trajes") or "").splitlines()
    guardadas = next((x.partition(":")[2].split(",") for x in lineas if x.partition(":")[0].strip() == puesto), [])
    _comprobar(leido, guardadas, donde, paso)
    return _respuesta(entry["nombre"], puesto, juntas or leido["prendas"], leido, paso, "mejorado" if que else "nuevo",
                      opcion_en_escena(library.character(ident) or entry, puesto))


def agregar_a_vestimenta(datos, etiquetar, titulo="", avisar=None):
    """Lee la imagen y suma el traje a Vestimenta (Escena), para cualquier personaje. Lo mismo que «agregar», con
    «nombre» vacío. Queda fijo, como los del catálogo. No pisa ninguna opción: un nombre repetido se numera."""
    from puente.escena import BASE_OPTIONS, CATALOG_OUTFITS, NAME_LIMIT, SCENE_OPTIONS, TEXT_LIMIT, refresh_custom, save_outfit
    paso = Proceso(avisar)
    leido = leer(datos, etiquetar, "un personaje cualquiera", paso)
    prendas = leido["prendas"]
    refresh_custom()
    opciones = SCENE_OPTIONS["ropa"][1]
    que, puesto, juntas = parecido(prendas, opciones)
    if que == "igual":
        _ya_estaba(leido, puesto, paso, "Vestimenta")
        return _respuesta("", puesto, juntas, leido, paso, "existe")
    if que == "mejorable" and (puesto in CATALOG_OUTFITS or len(", ".join(juntas)) > TEXT_LIMIT):
        # los del programa no se tocan: se mejora solo uno agregado por el usuario
        propias = {n: x for n, x in opciones.items() if n not in CATALOG_OUTFITS}
        que, puesto, juntas = parecido(prendas, propias)
        if que and len(", ".join(juntas)) > TEXT_LIMIT:
            que = ""
    if que:
        _mejora(leido, {gemini_vision.clave(t) for t in opciones[puesto].split(",")}, paso, puesto)
        save_outfit(puesto, ", ".join(juntas).replace("_", " "))
        refresh_custom()
        _comprobar(leido, str(SCENE_OPTIONS["ropa"][1].get(puesto) or "").split(","), "Vestimenta", paso)
        return _respuesta("", puesto, juntas, leido, paso, "mejorado")
    paso("Es un traje nuevo para Vestimenta")
    while len(", ".join(prendas)) > TEXT_LIMIT:
        leido.setdefault("recortadas", []).append(prendas[-1])
        prendas = prendas[:-1]
    usados = {n.casefold() for n in (*SCENE_OPTIONS["ropa"][1], *BASE_OPTIONS["ropa"])}   # también los eliminados
    titulo = " ".join(str(titulo or leido["titulo"]).split())[:NAME_LIMIT - 4]
    libre, n = titulo, 2
    while libre.casefold() in usados:
        libre, n = f"{titulo} {n}", n + 1
    puesto = save_outfit(libre, ", ".join(prendas).replace("_", " "))
    refresh_custom()
    _comprobar(leido, str(SCENE_OPTIONS["ropa"][1].get(puesto) or "").split(","), "Vestimenta", paso)
    return _respuesta("", puesto, prendas, leido, paso)
