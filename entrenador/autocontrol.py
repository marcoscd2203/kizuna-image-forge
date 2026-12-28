"""Autocontrol de cada imagen generada: la compara con lo que pidió la ficha y, si salió mal, la rehace sola.

Con Anima Turbo (CFG 1) el negativo no actúa: las firmas, el pelo de dos colores o un fantasma del personaje en el
fondo no se evitan escribiendo negativos en la ficha. Acá se miran en la imagen ya hecha, con el etiquetador WD y el
detector de caras del entrenador, y se corrigen:
  · pelo / ojos de otro color que el de la ficha, o pelo de dos colores que la ficha no tiene → se repite reforzando
    el color de la ficha en el positivo (ahí sí actúa con Turbo);
  · firma, marca de agua, texto o paneles al costado → se repite con otra semilla;
  · más caras que personajes (clon, fantasma, «zoom layer») → otra semilla;
  · cuerpo entero pedido y salió cortada → otra semilla con «full_body» reforzado;
  · el lugar o la vestimenta pedidos no aparecen → otra semilla con eso mismo reforzado. Nunca se quita ni se cambia
    nada de lo pedido (conserva_lo_pedido), y las imágenes sexuales no pasan por este control (puente · pedido).
Las manos y extremidades deformes NO se ven: en 559 imágenes el etiquetador no marcó ninguna (28-12-2026).
Se queda con el intento con menos fallas. Además anota en --memoria qué le falla a cada personaje: el programa
(puente/autocontrol.py) refuerza de entrada lo que a esa ficha le falla seguido.

Corre con el Python de ComfyUI, como el retoque de caras, y al final hace el retoque si se pidió:
    python autocontrol.py --imagen <png> --herramientas <datos/herramientas> --esperado <json> [--retoque]
Imprime una línea JSON con el resultado.
"""
import argparse
import copy
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

INTENTOS = 2           # repeticiones como máximo, además de la imagen original
UMBRAL_COLOR = 0.35
UMBRAL_TEXTO = 0.3     # en una imagen generada una firma clara da 0,4+; 0,12 (el del dataset) marca ruido
UMBRAL_DOS_COLORES = 0.2   # puntas celestes bien visibles en Ichinose daban 0,23
UMBRAL_ENCUADRE = 0.5
REFUERZO = 0.25        # se suma al peso del rasgo que salió mal (tope 1,5)
TOPE_PESO = 1.5

PELO = re.compile(r"^(?:(?:light|dark)_)?(black|blonde|blue|brown|green|grey|orange|pink|purple|red|white|aqua|silver)_hair$"
                  r"|^strawberry_blonde$")
OJOS = re.compile(r"^(?:(?:light|dark)_)?(black|blue|brown|green|grey|orange|pink|purple|red|yellow|aqua|white|amber|gold)_eyes$")
# Colores que el etiquetador confunde entre sí en el anime: no cuentan como error.
CERCA_PELO = [{"pink_hair", "strawberry_blonde", "light_pink_hair"},
              {"blonde_hair", "strawberry_blonde", "light_brown_hair", "orange_hair"},
              {"grey_hair", "white_hair", "silver_hair", "light_purple_hair", "light_blue_hair"},
              {"black_hair", "dark_blue_hair", "dark_purple_hair"},
              {"brown_hair", "light_brown_hair", "dark_brown_hair"},
              {"red_hair", "dark_red_hair", "orange_hair"},
              {"purple_hair", "dark_purple_hair", "light_purple_hair"},
              {"blue_hair", "light_blue_hair", "dark_blue_hair", "aqua_hair"},
              {"aqua_hair", "green_hair"}]
CERCA_OJOS = [{"red_eyes", "pink_eyes", "purple_eyes"},
              {"purple_eyes", "light_purple_eyes", "violet_eyes", "pink_eyes"},
              {"blue_eyes", "light_blue_eyes", "aqua_eyes"},
              {"yellow_eyes", "orange_eyes", "amber_eyes", "brown_eyes", "gold_eyes"},
              {"green_eyes", "aqua_eyes"},
              {"black_eyes", "brown_eyes", "grey_eyes"}]
DOS_COLORES = {"gradient_hair", "multicolored_hair", "two-tone_hair", "colored_tips", "streaked_hair",
               "colored_inner_hair", "split-color_hair"}
VISTAS = {"multiple_views", "zoom_layer", "reference_sheet", "character_sheet", "split_screen", "variations"}
TEXTO = re.compile(r"^(signature|artist_name|(.+_)?username|watermark|web_address|dated|text|english_text|"
                   r"(.+_)?logo|copyright_name|copyright_notice|copyright|character_name|border|"
                   r"(white|black|outside|colored|rounded)_border|framed|pillarboxed|letterboxed|speech_bubble|"
                   r"autograph|patterned_background|texto_en_borde)$")
# Peinados que se excluyen: la ficha pide uno y la imagen muestra el otro (Horikita, una trenza al costado, salía con
# dos). Cada par se mira en los dos sentidos.
PEINADOS_OPUESTOS = (({"single_braid", "side_braid"}, {"twin_braids", "crown_braid"}),
                     ({"twintails", "two_side_up", "low_twintails"}, {"ponytail", "high_ponytail", "side_ponytail"}),
                     ({"short_hair", "very_short_hair"}, {"long_hair", "very_long_hair", "absurdly_long_hair"}))
UMBRAL_PROHIBIDA = 0.5
# Prendas que el etiquetador confunde entre sí: si la ficha pide una, ver la otra no es una prohibida (Yuki, con
# «kneehighs», daba «thighhighs» en la mitad de las imágenes y cada una se rehacía dos veces sin arreglarse).
CONFUNDIBLES = [{"thighhighs", "kneehighs", "over-kneehighs", "socks"},
                {"bowtie", "bow", "ribbon"},
                {"jacket", "blazer", "cardigan"}]
# Aprender qué no se arregla repitiendo: si una falla ya se intentó corregir varias veces y casi nunca desapareció,
# la imagen no se rehace por ella (cada repetición es una generación entera, ~10 s con Turbo).
SIN_ARREGLO_INTENTOS = 3
SIN_ARREGLO_PARTE = 0.25
CORTADA = ("cowboy_shot", "upper_body", "portrait", "close-up", "lower_body", "head_out_of_frame")
PIDE_CUERPO = re.compile(r"\b(full[ _]body)\b", re.IGNORECASE)


# Lugar y vestimenta pedidos. Con los umbrales a la vista en 66 imágenes propias (28-12-2026): «apartment» daba 0 con la
# habitación bien dibujada, por eso una sola etiqueta que no se ve no alcanza sin un fondo vacío a la vista.
FONDO_VACIO = ("simple_background", "white_background", "grey_background", "gradient_background")
SIN_ROPA = ("nude", "completely_nude")
OTRA_PERSONA = ("2girls", "multiple_girls", "3girls")
UMBRAL_OTRA = 0.6


def fallas_de_lo_pedido(generales, pedido):
    """El lugar o la ropa que se pidieron y no están: [{tipo, etiqueta, visto, peso}]."""
    fallas = []
    lugar = pedido.get("lugar") or []
    if lugar:
        visto = max(generales.get(t, 0) for t in lugar)
        vacio = max(FONDO_VACIO, key=lambda t: generales.get(t, 0))
        if visto < 0.25 and generales.get(vacio, 0) >= 0.5:
            fallas.append({"tipo": "fondo", "etiqueta": lugar[0], "visto": vacio, "peso": 2})
    ropa = pedido.get("ropa") or []
    if ropa:
        # por clase de prenda: «short_dress» casi nunca se reconoce aunque el vestido esté («dress» sí)
        clases = {t.rsplit("_", 1)[-1] for t in ropa}
        visto = max((p for t, p in generales.items() if t.rsplit("_", 1)[-1] in clases), default=0)
        desnuda = max(SIN_ROPA, key=lambda t: generales.get(t, 0))
        if generales.get(desnuda, 0) >= 0.5:
            fallas.append({"tipo": "vestuario", "etiqueta": ropa[0], "visto": desnuda, "peso": 3})
        elif visto < 0.12:
            fallas.append({"tipo": "vestuario", "etiqueta": ropa[0], "peso": 2})
    return fallas


def conserva_lo_pedido(antes, despues):
    """¿Sigue en el prompt corregido todo lo que estaba en el original? (el peso puede cambiar)"""
    def partes(texto):
        return {re.sub(r"[ _]+", " ", re.sub(r":[\d.]+\s*\)*$", "", p.strip(" ()"))).strip().lower() for p in texto.split(",")}
    return partes(antes) <= partes(despues)


def cerca(a, b, grupos):
    return a == b or any(a in g and b in g for g in grupos)


def evaluar(generales, caras, esperado, pelo=None, ojos=None):
    """Fallas de la imagen: [{tipo, etiqueta, peso}] (peso: cuánto importa al elegir el mejor intento). pelo: el
    color medido en los píxeles (color_pelo), que ve lo que el etiquetador no: lavanda contra violeta."""
    fallas = []
    fichas = esperado.get("fichas") or []
    if len(fichas) == 1:   # con varias en la imagen, el color de cada una no se puede atribuir a nadie
        ficha = fichas[0]
        for tipo, patron, grupos in (("pelo", PELO, CERCA_PELO), ("ojos", OJOS, CERCA_OJOS)):
            pedidos = [t for t in ficha.get(tipo, []) if patron.match(t)]
            if not pedidos:
                continue
            vistos = {t: p for t, p in generales.items() if patron.match(t) and p >= UMBRAL_COLOR}
            if not vistos:
                continue
            principal = max(vistos, key=vistos.get)
            mejor_pedido = max((generales.get(t, 0) for t in pedidos), default=0)
            if not any(cerca(principal, t, grupos) for t in pedidos) and vistos[principal] > mejor_pedido + 0.1:
                fallas.append({"tipo": tipo, "etiqueta": pedidos[0], "visto": principal, "peso": 3})
        if not any(f["tipo"] == "pelo" for f in fallas):
            tono = falla_de_tono(ficha, pelo)
            if tono:
                fallas.append(tono)
        if not any(f["tipo"] == "ojos" for f in fallas):
            tono = falla_de_ojos(ficha, ojos)
            if tono:
                fallas.append(tono)
        ya = {f["tipo"] for f in fallas}
        for falla in fallas_contra_retrato(ficha, pelo, ojos):
            if not ({"pelo", "tono"} & ya if falla["tipo"] == "retrato_pelo" else {"ojos", "tono_ojos"} & ya):
                fallas.append(falla)
        propios = {t for r in ficha.get("referencias") or [] for t in r.get("rasgos") or []}
        if not set(ficha.get("todo", [])) & DOS_COLORES and not propios:   # el retrato también lo tiene: es suyo
            dos = [t for t in DOS_COLORES if generales.get(t, 0) >= UMBRAL_DOS_COLORES]
            if dos:
                color = pelo_pedido(ficha)
                fallas.append({"tipo": "dos_colores", "etiqueta": color, "visto": dos[0], "peso": 2})
        todo = set(ficha.get("todo", []))
        for lado_a, lado_b in PEINADOS_OPUESTOS:
            for pedido, opuesto in ((lado_a, lado_b), (lado_b, lado_a)):
                if not todo & pedido:
                    continue
                visto = max(opuesto, key=lambda t: generales.get(t, 0))
                if generales.get(visto, 0) >= UMBRAL_PROHIBIDA and max(generales.get(t, 0) for t in pedido) < 0.3:
                    fallas.append({"tipo": "peinado", "etiqueta": next(t for t in ficha["todo"] if t in pedido),
                                   "visto": visto, "peso": 2})
        # lo que la ficha prohíbe (su negativo y, con el traje original, el de ropa) y la imagen muestra igual
        for prohibida in ficha.get("prohibidas", []):
            if generales.get(prohibida, 0) >= UMBRAL_PROHIBIDA and not confundible(prohibida, todo):
                fallas.append({"tipo": "prohibida", "visto": prohibida, "peso": 2})
    textos = sorted((t for t, p in generales.items() if p >= UMBRAL_TEXTO and TEXTO.match(t)),
                    key=lambda t: -generales[t])
    if textos:
        fallas.append({"tipo": "texto", "visto": textos[0], "peso": 2})
    personas = int(esperado.get("personas") or max(1, len(fichas)))
    vistas = [t for t in VISTAS if generales.get(t, 0) >= UMBRAL_COLOR]
    # una copia de espaldas o sin cara a la vista: la ve el etiquetador, no el detector de caras
    otras = [t for t in OTRA_PERSONA if personas == 1 and generales.get(t, 0) >= UMBRAL_OTRA]
    if caras is not None and len(caras) > personas or vistas or otras:
        fallas.append({"tipo": "clon", "visto": (vistas or otras or [f"{len(caras or [])} caras"])[0], "peso": 3})
    fallas += fallas_de_lo_pedido(generales, esperado.get("pedido") or {})
    # con 0,3 / 0,5 pasaba un bikini cortado por los muslos (cowboy_shot 0,49); las de cuerpo entero dan 0,75+
    if esperado.get("cuerpo_entero") and generales.get("full_body", 0) < 0.5 \
            and any(generales.get(t, 0) >= UMBRAL_ENCUADRE - 0.15 for t in CORTADA):
        fallas.append({"tipo": "encuadre", "etiqueta": "full_body",
                       "visto": max(CORTADA, key=lambda t: generales.get(t, 0)), "peso": 1})
    return fallas


def _prenda(etiqueta):
    """La prenda sin color ni largo: «black_thighhighs» → «thighhighs»."""
    return re.sub(r"^(?:(?:light|dark)_)?(?:black|white|grey|blue|red|pink|purple|green|brown|yellow|orange|"
                  r"striped|frilled|lace-trimmed|short|long|cropped|open)_", "", etiqueta)


def confundible(prohibida, todo):
    """True si lo visto es una prenda que el etiquetador confunde con otra que la ficha pide (de otra clase: el color
    sí cuenta, «white_thighhighs» con «black_thighhighs» pedidas sigue siendo una falla)."""
    base = _prenda(prohibida)
    pedidas = {_prenda(t) for t in todo}
    if base in pedidas:
        return False
    return any(base in grupo and pedidas & (grupo - {base}) for grupo in CONFUNDIBLES)


def clave_falla(falla):
    etiqueta = falla.get("visto") if falla["tipo"] == "prohibida" else falla.get("etiqueta")
    return f"{falla['tipo']}:{etiqueta or ''}"


def _leer_memoria(memoria):
    try:
        return json.loads(Path(memoria).read_text(encoding="utf-8")) if memoria else {}
    except (OSError, ValueError):
        return {}


def sin_arreglo(memoria, esperado, fallas):
    """True si todas las fallas (salvo la firma, que se borra sin repetir) son de las que repetir no arregla para este
    personaje: ya se intentaron SIN_ARREGLO_INTENTOS veces o más y se fueron en menos de SIN_ARREGLO_PARTE."""
    fichas = esperado.get("fichas") or []
    if len(fichas) != 1 or not memoria:
        return False
    datos = (_leer_memoria(memoria).get(fichas[0].get("nombre") or "?") or {}).get("reintentos") or {}
    claves = [clave_falla(f) for f in fallas if not (f["tipo"] == "texto" and f.get("cajas"))]
    if not claves:
        return False
    for clave in claves:
        intentos, arreglos = (datos.get(clave) or [0, 0])[:2]
        if intentos < SIN_ARREGLO_INTENTOS or arreglos / intentos >= SIN_ARREGLO_PARTE:
            return False
    return True


def anotar_reintentos(memoria, esperado, antes, despues):
    """Por cada falla de la imagen original: un intento más y, si en la elegida ya no está, un arreglo."""
    fichas = esperado.get("fichas") or []
    if len(fichas) != 1 or not memoria or not antes:
        return
    datos = _leer_memoria(memoria)
    ficha = datos.setdefault(fichas[0].get("nombre") or "?", {"imagenes": 0, "fallas": {}})
    quedan = {clave_falla(f) for f in despues}
    registro = ficha.setdefault("reintentos", {})
    for clave in dict.fromkeys(clave_falla(f) for f in antes):
        intentos, arreglos = (registro.get(clave) or [0, 0])[:2]
        registro[clave] = [intentos + 1, arreglos + (clave not in quedan)]
    ruta = Path(memoria)
    temporal = ruta.with_suffix(".tmp")
    try:
        temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temporal, ruta)
    except OSError:
        pass


def puntaje(fallas):
    return sum(f["peso"] for f in fallas)


# Corrección en el positivo -----------------------------------------------------------------------------------
def _patron_etiqueta(etiqueta):
    palabras = r"[ _]".join(map(re.escape, etiqueta.split("_")))
    return re.compile(r"\(\s*" + palabras + r"\s*:\s*([\d.]+)\s*\)|(?<![\w(])" + palabras + r"(?![\w:])", re.IGNORECASE)


def reforzar(texto, etiqueta, extra=REFUERZO):
    """Sube el peso de la etiqueta en el positivo (o la agrega con peso si no estaba)."""
    patron = _patron_etiqueta(etiqueta)
    hallada = patron.search(texto)
    nombre = etiqueta.replace("_", " ")
    if not hallada:
        return f"({nombre}:{1 + extra:.2f}), " + texto
    actual = float(hallada.group(1)) if hallada.group(1) else 1.0
    nuevo = f"({nombre}:{min(TOPE_PESO, actual + extra):.2f})"
    return texto[:hallada.start()] + nuevo + texto[hallada.end():]


# Con Turbo (CFG 1) el negativo no actúa. En el reintento se sube a CFG 2 y el negativo lleva la falla vista: probado
# con Ichinose (puntas celestes en 2 de 4 semillas a CFG 1, en 0 de 4 a CFG 2, la misma calidad; 11-12-2026).
CFG_REINTENTO = 2.0
NEGATIVO_FALLA = {
    "texto": "signature, artist name, watermark, text, english text, copyright notice, username, logo",
    "clon": "multiple views, zoom layer, clone, split screen, reference sheet, multiple girls",
    "dos_colores": "gradient hair, multicolored hair, two-tone hair, colored tips, streaked hair",
    "encuadre": "cowboy shot, upper body, close-up, cropped legs, head out of frame",
    "fondo": "simple background, white background, blank background",
    "vestuario": "nude",
}
POSITIVO_FALLA = {"clon": ["solo"], "encuadre": ["full_body", "standing"]}


def ajustes(fallas):
    """(refuerzos del positivo, etiquetas del negativo) para corregir estas fallas."""
    refuerzos, negativo = [], []
    for falla in fallas:
        if falla.get("etiqueta"):
            refuerzos.append(falla["etiqueta"])
        refuerzos.extend(POSITIVO_FALLA.get(falla["tipo"], []))
        if falla["tipo"] in ("pelo", "ojos", "peinado", "prohibida", "tono", "tono_ojos", "retrato_pelo",
                             "retrato_ojos") and falla.get("visto"):
            negativo.append(falla["visto"].replace("_", " "))
        if falla["tipo"] in NEGATIVO_FALLA:
            negativo.append(NEGATIVO_FALLA[falla["tipo"]])
    return list(dict.fromkeys(refuerzos)), list(dict.fromkeys(negativo))


def con_negativo(texto, extra):
    tiene = {t.strip().lower() for t in texto.split(",")}
    nuevas = [t.strip() for parte in extra for t in parte.split(",") if t.strip().lower() not in tiene]
    return ", ".join([texto.strip().rstrip(",")] + nuevas) if texto.strip() else ", ".join(nuevas)


def corregir(grafo, fallas, intento):
    """El mismo grafo con otra semilla, el positivo reforzado y el negativo con lo que salió mal (a CFG 2 en Turbo)."""
    g = copy.deepcopy(grafo)
    muestreo = next((k for k, n in g.items() if n.get("class_type") == "KSampler" and not es_nitidez(n)), None)
    if not muestreo:
        return None
    ks = g[muestreo]["inputs"]
    ks["seed"] = (int(ks.get("seed", 0)) + 7919 * (intento + 1)) % 2 ** 48
    refuerzos, negativo = ajustes(fallas)
    nodo = ks.get("positive", [None])[0]
    if nodo is not None and g.get(nodo, {}).get("class_type") == "CLIPTextEncode":
        texto = g[nodo]["inputs"]["text"]
        for etiqueta in refuerzos:
            texto = reforzar(texto, etiqueta, REFUERZO * (intento + 1))
        if conserva_lo_pedido(g[nodo]["inputs"]["text"], texto):   # corregir nunca cambia lo que se pidió
            g[nodo]["inputs"]["text"] = texto
    nodo = ks.get("negative", [None])[0]
    if negativo and nodo is not None and g.get(nodo, {}).get("class_type") == "CLIPTextEncode":
        g[nodo]["inputs"]["text"] = con_negativo(g[nodo]["inputs"]["text"], negativo)
        if float(ks.get("cfg", 7)) < CFG_REINTENTO:
            ks["cfg"] = CFG_REINTENTO
    # la segunda pasada de nitidez (mismos textos) sigue a la primera: misma semilla y mismo CFG
    for n in g.values():
        if n.get("class_type") == "KSampler" and es_nitidez(n):
            n["inputs"].update(seed=ks["seed"], cfg=ks["cfg"])
    return g


def es_nitidez(n):
    """Los nodos de la segunda pasada de nitidez (puente/comfy.py · segunda_pasada) llevan esta marca."""
    return isinstance(n, dict) and (n.get("_meta") or {}).get("title") == "nitidez"


def borrar_texto(comfy, imagen, grafo, cajas, comfy_dir=None, aire=10):
    """Pinta encima de las cajas de texto con el mismo modelo (inpaint): el resto de la imagen no cambia."""
    from PIL import Image, ImageDraw, ImageFilter
    g = {k: v for k, v in copy.deepcopy(grafo).items() if not es_nitidez(v)}   # el inpaint no necesita la 2.ª pasada
    muestreo = next((k for k, n in g.items() if n.get("class_type") == "KSampler"), None)
    vae = next(([k, 0] for k, n in g.items() if n.get("class_type") == "VAELoader"), None) or \
        next(([k, 2] for k, n in g.items() if n.get("class_type") == "CheckpointLoaderSimple"), None)
    if not muestreo or vae is None:
        return None
    mascara = Image.new("L", imagen.size, 0)
    dibujo = ImageDraw.Draw(mascara)
    for x0, y0, x1, y1 in cajas:
        dibujo.rectangle((x0 - aire, y0 - aire, x1 + aire, y1 + aire), fill=255)
    con_alfa = imagen.convert("RGBA")
    con_alfa.putalpha(Image.eval(mascara, lambda v: 255 - v))   # LoadImage: la máscara es lo transparente
    subida = comfy.subir(con_alfa)
    try:
        ks = g[muestreo]["inputs"]
        for clave in [k for k, n in g.items() if n.get("class_type") in ("EmptyLatentImage", "SaveImage")]:
            del g[clave]
        g["95"] = {"class_type": "LoadImage", "inputs": {"image": subida}}
        g["96"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["95", 0], "vae": vae}}
        g["97"] = {"class_type": "SetLatentNoiseMask", "inputs": {"samples": ["96", 0], "mask": ["95", 1]}}
        ks["latent_image"] = ["97", 0]
        ks["denoise"] = 1.0
        ks["seed"] = (int(ks.get("seed", 0)) + 104729) % 2 ** 48
        nodo = ks.get("negative", [None])[0]
        if nodo is not None and g.get(nodo, {}).get("class_type") == "CLIPTextEncode":
            g[nodo]["inputs"]["text"] = con_negativo(g[nodo]["inputs"]["text"], [NEGATIVO_FALLA["texto"]])
            ks["cfg"] = max(float(ks.get("cfg", 1)), CFG_REINTENTO)
        decodificar = next(k for k, n in g.items() if n.get("class_type") == "VAEDecode")
        g["98"] = {"class_type": "PreviewImage", "inputs": {"images": [decodificar, 0]}}
        nueva = comfy.generar(g, limite=240)
    finally:
        if comfy_dir:
            (Path(comfy_dir) / "input" / subida).unlink(missing_ok=True)
    resultado = imagen.copy()
    resultado.paste(nueva.resize(imagen.size), (0, 0), mascara.filter(ImageFilter.GaussianBlur(3)))
    return resultado


# Memoria por personaje ---------------------------------------------------------------------------------------
def anotar(memoria, esperado, fallas_originales):
    """Cuenta, por ficha, las imágenes y las fallas de cada rasgo (solo con un personaje en la imagen)."""
    fichas = esperado.get("fichas") or []
    if len(fichas) != 1 or not memoria:
        return
    ruta = Path(memoria)
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        datos = {}
    nombre = fichas[0].get("nombre") or "?"
    ficha = datos.setdefault(nombre, {"imagenes": 0, "fallas": {}})
    ficha["imagenes"] += 1
    for falla in fallas_originales:
        clave = clave_falla(falla)
        ficha["fallas"][clave] = ficha["fallas"].get(clave, 0) + 1
        if falla["tipo"] in ("pelo", "ojos", "peinado", "tono", "tono_ojos", "retrato_pelo", "retrato_ojos") \
                and falla.get("visto"):
            ficha.setdefault("vistos", {})[clave] = falla["visto"]   # lo que sale en su lugar: va al negativo
    ficha["actualizado"] = int(time.time())
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporal, ruta)


# Texto en los bordes, por su forma -----------------------------------------------------------------------------
# El etiquetador WD no ve las firmas en letras japonesas («© 竜蒼むウクマ…» abajo a la derecha da < 0,01) y el OCR
# de Windows en español tampoco las lee. Una firma, en cualquier idioma, es una hilera de trazos oscuros chicos de la
# misma altura (o, con letras que se tocan por el contorno, una tira baja, muy ancha y poco rellena) en la franja de
# abajo o de arriba. Banco de 27 imágenes de COTE (11-12-2026): las 3 firmas encontradas, ninguna falsa alarma.
def letras_con_borde(rgb):
    """El «© 2016 COVER Corp.» de las láminas oficiales: letras oscuras con un borde claro (o claras con borde oscuro),
    en un renglón pegado abajo. Se lee sobre cualquier piso, y «texto_en_bordes» lo dejaba pasar porque exige fondo
    claro (Ayame, Shion y Chloe, 26-12-2026)."""
    import cv2
    import numpy as np
    alto, ancho = rgb.shape[:2]
    y0 = int(alto * 0.93)
    gris = cv2.cvtColor(np.ascontiguousarray(rgb[y0:]), cv2.COLOR_RGB2GRAY)
    cajas = []
    for letra, borde in ((gris < 100, gris > 165), (gris > 190, gris < 90)):
        n, etiquetas, st, _ = cv2.connectedComponentsWithStats(letra.astype(np.uint8), 8)
        piezas = []
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in st[i])
            if not (6 <= h <= 34 and 2 <= w <= 60 and area >= 8):
                continue
            a, b, c, d = max(0, x - 4), max(0, y - 4), x + w + 4, y + h + 4
            pieza = (etiquetas[b:d, a:c] == i).astype(np.uint8)
            anillo = (cv2.dilate(pieza, np.ones((7, 7), np.uint8)) > 0) & (cv2.dilate(pieza, np.ones((3, 3), np.uint8)) == 0)
            if anillo.any() and borde[b:d, a:c][anillo].mean() >= 0.5:
                piezas.append((x, y, w, h))
        piezas.sort()
        while piezas:
            fila, resto = [piezas[0]], []
            for q in piezas[1:]:
                u = fila[-1]
                if abs((q[1] + q[3]) - (u[1] + u[3])) <= 6 and q[0] - (u[0] + u[2]) <= 22:
                    fila.append(q)
                else:
                    resto.append(q)
            piezas = resto
            x0, x1 = min(q[0] for q in fila), max(q[0] + q[2] for q in fila)
            if len(fila) >= 5 and 60 <= x1 - x0 <= ancho * 0.5 and (x1 >= ancho * 0.9 or x0 <= ancho * 0.1):
                cajas.append((x0, y0 + min(q[1] for q in fila), x1, y0 + max(q[1] + q[3] for q in fila)))
    # las dos lecturas del mismo renglón (letra y borde) son una sola caja, con el «©» que haya quedado al costado
    if not cajas:
        return []
    x0, y1, x1, y2 = min(c[0] for c in cajas), min(c[1] for c in cajas), max(c[2] for c in cajas), max(c[3] for c in cajas)
    return [(max(0, x0 - 2 * (y2 - y1)) if x1 >= ancho * 0.9 else x0, y1, min(ancho, x1 + 12), y2)]


def texto_en_bordes(rgb):
    """Cajas (x0, y0, x1, y1) de las hileras de letras en la franja de abajo (14 %) o de arriba (8 %)."""
    import cv2
    import numpy as np
    alto = rgb.shape[0]
    cajas = []
    for y0, y1 in ((int(alto * 0.86), alto), (0, int(alto * 0.08))):
        oscuro = (cv2.cvtColor(np.ascontiguousarray(rgb[y0:y1]), cv2.COLOR_RGB2GRAY) < 90).astype(np.uint8)
        n, _, st, _ = cv2.connectedComponentsWithStats(oscuro, 8)
        piezas = [tuple(int(v) for v in st[i]) for i in range(1, n)]
        for x, y, w, h, area in piezas:
            if 10 <= h <= 32 and w >= 4 * h and 0.12 <= area / (w * h) <= 0.5:
                cajas.append((x, y0 + y, x + w, y0 + y + h))
        letras = sorted((x, y, w, h) for x, y, w, h, area in piezas if 4 <= h <= 28 and 2 <= w <= 30 and area >= 6)
        usadas = set()
        for i, (x, y, w, h) in enumerate(letras):
            if i in usadas:
                continue
            fila = [i]
            for j in range(i + 1, len(letras)):
                x2, y2, w2, h2 = letras[j]
                ultimo = letras[fila[-1]]
                if abs(y2 + h2 / 2 - (y + h / 2)) <= 6 and x2 - (ultimo[0] + ultimo[2]) <= 18:
                    fila.append(j)
            alturas = [letras[k][3] for k in fila]
            if len(fila) >= 6 and max(alturas) <= 2.2 * min(alturas) + 4:
                usadas.update(fila)
                cajas.append((min(letras[k][0] for k in fila), y0 + min(letras[k][1] for k in fila),
                              max(letras[k][0] + letras[k][2] for k in fila),
                              y0 + max(letras[k][1] + letras[k][3] for k in fila)))
    # La caja crece hasta tomar el renglón entero: con letras sueltas al lado de una tira, el borrado dejaba la mitad
    # de la firma (Horikita: «…な最匠ゆア» quedaba a la derecha de la parte borrada).
    gris_bajo = cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2GRAY) < 90
    n, _, st, _ = cv2.connectedComponentsWithStats(gris_bajo.astype(np.uint8), 8)
    trazos = [tuple(int(v) for v in st[i][:4]) for i in range(1, n) if st[i][3] <= 34 and st[i][4] >= 3]
    crecidas = []
    for x0, y0, x1, y1 in cajas:
        cambio = True
        while cambio:
            cambio = False
            for x, y, w, h in trazos:
                medio = y + h / 2
                if y0 - 6 <= medio <= y1 + 6 and x < x1 + 24 and x + w > x0 - 24 \
                        and (x < x0 or x + w > x1 or y < y0 or y + h > y1):
                    x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x + w), max(y1, y + h)
                    cambio = True
        crecidas.append((x0, y0, x1, y1))
    cajas = crecidas

    # Una firma está sola sobre el fondo: claro arriba y abajo. La coronilla del pelo o el borde de un zapato forman
    # tiras parecidas, pero pegadas a una zona oscura grande (la coronilla de Horikita daba una «tira» de 84×15 px).
    gris = cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2GRAY)

    def aislada(x0, y0, x1, y1, aire=8):
        arriba = gris[max(0, y0 - aire):y0, x0:x1]
        abajo = gris[y1:min(alto, y1 + aire), x0:x1]
        borde = np.concatenate([arriba.ravel(), abajo.ravel()])
        return borde.size == 0 or (borde > 170).mean() >= 0.8

    cajas = [c for c in cajas if aislada(*c)]
    return cajas + [c for c in letras_con_borde(rgb) if not any(c[0] < o[2] and o[0] < c[2] and c[1] < o[3] and o[1] < c[3] for o in cajas)]


# Ejecución ---------------------------------------------------------------------------------------------------
# Color del pelo medido en los píxeles ----------------------------------------------------------------------------
# El etiquetador llama «purple_hair» tanto al violeta de Amasawa como a un lavanda pálido, y no ve el tono: se mide.
# Zona: la coronilla y el flequillo (arriba de la cara y su cuarto superior) y los costados de la cara. Se descarta
# el fondo (los colores del borde de la imagen) y la piel; del resto, el grupo de color más grande es el pelo.
def color_pelo(rgb, caras):
    """{"hsv": [h°, s, v], "rgb", "parte": fracción de la coronilla} del pelo de la cara más grande; None si no hay
    cara o la zona no alcanza."""
    import cv2
    import numpy as np
    if not caras:
        return None
    x, y, w, h = max(caras, key=lambda c: c[2] * c[3])
    alto, ancho = rgb.shape[:2]
    zonas = ((x - 0.2 * w, y - 0.22 * h, x + 1.2 * w, y + 0.2 * h),     # flequillo y arranque: casi todo pelo (más
             # arriba entran la boina o el sombrero)
             (x - 0.5 * w, y + 0.1 * h, x + 0.02 * w, y + 1.0 * h),     # costado izquierdo
             (x + 0.98 * w, y + 0.1 * h, x + 1.5 * w, y + 1.0 * h))     # costado derecho
    partes = []
    for x0, y0, x1, y1 in zonas:
        x0, y0, x1, y1 = (int(max(0, min(v, lim))) for v, lim in ((x0, ancho), (y0, alto), (x1, ancho), (y1, alto)))
        partes.append(rgb[y0:y1, x0:x1].reshape(-1, 3) if x1 - x0 > 2 and y1 - y0 > 2 else np.zeros((0, 3), np.uint8))
    if not len(partes[0]):
        return None
    zona = np.concatenate(partes)
    es_coronilla = np.arange(len(zona)) < len(partes[0])
    lab = cv2.cvtColor(zona[None].astype(np.uint8), cv2.COLOR_RGB2LAB)[0].astype(np.float32)
    borde = np.concatenate([rgb[:6].reshape(-1, 3), rgb[-6:].reshape(-1, 3), rgb[:, :6].reshape(-1, 3),
                            rgb[:, -6:].reshape(-1, 3)])
    borde_lab = cv2.cvtColor(borde[None].astype(np.uint8), cv2.COLOR_RGB2LAB)[0].astype(np.float32)
    criterio = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, _, fondos = cv2.kmeans(borde_lab, 3, None, criterio, 2, cv2.KMEANS_PP_CENTERS)
    lejos_fondo = np.min(np.linalg.norm(lab[:, None] - fondos[None], axis=2), axis=1) > 14
    hsv = cv2.cvtColor(zona[None].astype(np.uint8), cv2.COLOR_RGB2HSV_FULL)[0].astype(np.float32)
    tono, sat, val = hsv[:, 0] * 360 / 256, hsv[:, 1] / 255, hsv[:, 2] / 255
    piel = (tono >= 8) & (tono < 42) & (sat > 0.08) & (sat < 0.45) & (val > 0.7)
    brillo = (sat < 0.06) & (val > 0.97)   # reflejos blancos sobre el pelo
    sirve = lejos_fondo & ~piel & ~brillo
    if sirve[es_coronilla].sum() < 150:
        return None
    quedan, coronilla = lab[sirve], es_coronilla[sirve]
    k = 4
    _, grupos, _ = cv2.kmeans(quedan, k, None, criterio, 3, cv2.KMEANS_PP_CENTERS)
    grupos = grupos.flatten()
    # el pelo es el grupo que más ocupa la coronilla (en los costados entran el saco o los hombros)
    cuenta = np.bincount(grupos[coronilla], minlength=k)
    mayor = int(np.argmax(cuenta))
    centro = np.median(quedan[grupos == mayor], axis=0)
    pixel = cv2.cvtColor(centro.reshape(1, 1, 3).astype(np.uint8), cv2.COLOR_LAB2RGB)
    h_, s_, v_ = (float(v) for v in cv2.cvtColor(pixel, cv2.COLOR_RGB2HSV_FULL)[0, 0])
    return {"hsv": [round(h_ * 360 / 256), round(s_ / 255, 2), round(v_ / 255, 2)],
            "rgb": [int(v) for v in pixel[0, 0]], "parte": round(float(cuenta[mayor]) / max(1, coronilla.sum()), 2)}


# Color de los ojos medido en los píxeles: la franja de los ojos dentro de la caja de la cara (entre 27 % y 52 % de
# su alto: la caja del detector arranca en la coronilla).
# Se descarta la piel, el blanco del ojo, los contornos negros y el flequillo (lo cercano al color del pelo); el iris es
# el grupo más saturado y luminoso con un mínimo de píxeles (el rubor de las mejillas queda más abajo).
def color_ojos(rgb, caras, pelo=None):
    """{"hsv": [h°, s, v], "rgb", "pixeles"} del iris de la cara más grande; None si no se puede medir."""
    import cv2
    import numpy as np
    if not caras:
        return None
    x, y, w, h = max(caras, key=lambda c: c[2] * c[3])
    alto, ancho = rgb.shape[:2]
    x0, x1 = int(max(0, x + 0.08 * w)), int(min(ancho, x + 0.92 * w))
    y0, y1 = int(max(0, y + 0.27 * h)), int(min(alto, y + 0.52 * h))
    if x1 - x0 < 8 or y1 - y0 < 6:
        return None
    zona = rgb[y0:y1, x0:x1].reshape(-1, 3)
    hsv = cv2.cvtColor(zona[None].astype(np.uint8), cv2.COLOR_RGB2HSV_FULL)[0].astype(np.float32)
    tono, sat, val = hsv[:, 0] * 360 / 256, hsv[:, 1] / 255, hsv[:, 2] / 255
    lab = cv2.cvtColor(zona[None].astype(np.uint8), cv2.COLOR_RGB2LAB)[0].astype(np.float32)
    piel = (tono >= 5) & (tono < 45) & (sat < 0.42) & (val > 0.62)
    blanco = (sat < 0.12) & (val > 0.75)
    contorno = val < 0.32   # pestañas, delineado y pupila: oscuros y a veces saturados (magenta, bordó)
    rubor = ((tono >= 330) | (tono < 12)) & (sat < 0.42) & (val > 0.78)
    sirve = ~piel & ~rubor & ~blanco & ~contorno & (sat >= 0.18)
    if pelo:   # mechones del flequillo sobre los ojos: el color del pelo y, si tiene color, su tono
        pelo_lab = cv2.cvtColor(np.array([[pelo["rgb"]]], np.uint8), cv2.COLOR_RGB2LAB)[0, 0].astype(np.float32)
        sirve &= np.linalg.norm(lab - pelo_lab, axis=1) > 22
        if pelo["hsv"][1] >= 0.2:
            distancia = np.abs(tono - pelo["hsv"][0])
            sirve &= np.minimum(distancia, 360 - distancia) > 22
    minimo = max(12, int(len(zona) * 0.012))
    if sirve.sum() < minimo:
        return None
    quedan, sat_q = lab[sirve], sat[sirve]
    k = min(4, max(1, len(quedan) // minimo))
    criterio = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, grupos, _ = cv2.kmeans(quedan, k, None, criterio, 3, cv2.KMEANS_PP_CENTERS)
    grupos = grupos.flatten()
    candidatos = [g for g in range(k) if (grupos == g).sum() >= minimo]
    if not candidatos:
        return None
    val_q = val[sirve]
    iris = max(candidatos, key=lambda g: float(np.median(sat_q[grupos == g]) * np.median(val_q[grupos == g]))
               * np.sqrt((grupos == g).sum()))
    centro = np.median(quedan[grupos == iris], axis=0)
    pixel = cv2.cvtColor(centro.reshape(1, 1, 3).astype(np.uint8), cv2.COLOR_LAB2RGB)
    h_, s_, v_ = (float(v) for v in cv2.cvtColor(pixel, cv2.COLOR_RGB2HSV_FULL)[0, 0])
    return {"hsv": [round(h_ * 360 / 256), round(s_ / 255, 2), round(v_ / 255, 2)],
            "rgb": [int(v) for v in pixel[0, 0]], "pixeles": int((grupos == iris).sum())}


# Lo que la ficha pide del pelo, comparado con lo medido. Centro del tono (°) de cada color; los acromáticos no
# tienen. Un color pedido sin «light_» (el violeta de Amasawa) no puede salir pálido; uno claro o plateado (Sakayanagi)
# no puede salir oscuro; el negro no puede salir claro.
TONO_COLOR = {"red": 0, "orange": 28, "brown": 25, "blonde": 48, "green": 120, "aqua": 180, "blue": 220,
              "purple": 275, "pink": 335}
CLAROS = {"white_hair", "silver_hair", "grey_hair", "platinum_blonde_hair"}
PALABRAS_CLARO = re.compile(r"(^|_)(light|pale|pastel|lavender|platinum|silver|white)(_|$)")
SATURACION_MINIMA = {"blonde": 0.18, "brown": 0.15}   # el resto: 0,24 (lo que separa el lavanda del violeta)
PARTE_MINIMA = 0.35   # si el grupo del pelo no domina el flequillo, la medición no es confiable


def pelo_pedido(ficha):
    """La primera etiqueta de pelo de la ficha que nombra un color («pink_hair»; «strawberry_blonde», sin color
    separable, se saltea si hay otra)."""
    pedidos = [t for t in ficha.get("pelo", []) if PELO.match(t)]
    return next((t for t in pedidos if PELO.match(t).group(1)), pedidos[0] if pedidos else None)


def nombre_de_color(hsv):
    """Etiqueta de pelo para lo medido («light_purple_hair», «black_hair»…): va al negativo de la corrección."""
    tono, sat, val = hsv
    if val < 0.25:
        return "black_hair"
    if sat < 0.12:
        return "white_hair" if val > 0.85 else "grey_hair"
    color = min(TONO_COLOR, key=lambda c: min(abs(tono - TONO_COLOR[c]), 360 - abs(tono - TONO_COLOR[c]))
                if c != "brown" else 999)
    if color in ("orange", "blonde", "red") and val < 0.55:
        color = "brown"
    return f"light_{color}_hair" if val > 0.75 and sat < 0.35 and color not in ("blonde", "brown") else f"{color}_hair"


def falla_de_tono(ficha, pelo):
    """La falla de color del pelo medida en los píxeles, o None."""
    if not pelo or pelo.get("parte", 0) < PARTE_MINIMA:
        return None
    pedido = pelo_pedido(ficha)
    if not pedido:
        return None
    tono, sat, val = pelo["hsv"]
    todo = set(ficha.get("todo", []))
    base = PELO.match(pedido).group(1)
    if not base:
        return None
    claro = pedido.startswith("light_") or pedido in CLAROS or bool(todo & CLAROS) \
        or any(PALABRAS_CLARO.search(t) for t in todo if t.endswith("_hair"))
    visto = nombre_de_color(pelo["hsv"])
    if base == "black" or pedido.startswith("dark_"):
        if val > 0.6:
            return {"tipo": "tono", "etiqueta": pedido, "visto": visto, "medido": pelo["hsv"], "peso": 2}
        return None
    if claro:
        if val < 0.5:
            return {"tipo": "tono", "etiqueta": pedido, "visto": visto, "medido": pelo["hsv"], "peso": 2}
        return None
    if base in ("white", "grey", "silver"):
        return None
    if val > 0.7 and sat < SATURACION_MINIMA.get(base, 0.24):
        return {"tipo": "tono", "etiqueta": pedido, "visto": f"light_{base}_hair, pale hair, pastel hair",
                "medido": pelo["hsv"], "peso": 2}
    if base in TONO_COLOR and base != "brown" and sat >= 0.3 and val >= 0.35:
        distancia = abs(tono - TONO_COLOR[base])
        if min(distancia, 360 - distancia) > 55 and visto != pedido:
            return {"tipo": "tono", "etiqueta": pedido, "visto": visto, "medido": pelo["hsv"], "peso": 3}
    return None


# Ojos: el tono medido del iris tiene que caer cerca de alguno de los colores que pide la ficha (etiqueta o
# descripción: «red_eyes» y «reddish purple eyes» de Horikita, «yellow_eyes» y «amber eyes» de Amasawa).
TONO_OJOS = {"red": 355, "crimson": 350, "scarlet": 355, "orange": 25, "amber": 35, "brown": 25, "gold": 45,
             "golden": 45, "yellow": 50, "green": 120, "emerald": 140, "teal": 175, "aqua": 180, "cyan": 185,
             "blue": 220, "sapphire": 225, "indigo": 245, "purple": 265, "violet": 265, "lavender": 270,
             "magenta": 310, "pink": 330, "reddish_purple": 330, "rose": 340}
NOMBRE_OJOS = {"red": 355, "orange": 25, "yellow": 50, "green": 120, "aqua": 180, "blue": 220, "purple": 265,
               "pink": 330}
TOLERANCIA_OJOS = 50


def _distancia_tono(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def centros_ojos(ficha):
    """Los tonos de ojos que pide la ficha, de sus etiquetas y descripciones."""
    centros = []
    for t in ficha.get("todo", []):
        if t.endswith("_eyes"):
            color = t[:-5]
            centros += [TONO_OJOS[c] for c in (color, color.split("_")[-1]) if c in TONO_OJOS][:1]
    return centros


def falla_de_ojos(ficha, ojos):
    """La falla de color de ojos medida en el iris, o None."""
    if not ojos or ojos.get("pixeles", 0) < 50:
        return None
    tono, sat, val = ojos["hsv"]
    if sat < 0.35 or val < 0.4:
        return None
    centros = centros_ojos(ficha)
    pedido = next((t for t in ficha.get("ojos", []) if OJOS.match(t)), None)
    if not centros or not pedido or min(_distancia_tono(tono, c) for c in centros) <= TOLERANCIA_OJOS:
        return None
    visto = min(NOMBRE_OJOS, key=lambda c: _distancia_tono(tono, NOMBRE_OJOS[c])) + "_eyes"
    if visto == pedido:
        return None
    return {"tipo": "tono_ojos", "etiqueta": pedido, "visto": visto, "medido": ojos["hsv"], "peso": 3}


# Contra el retrato y las hojas del personaje: el color de su retrato (el que se eligió como cara de la ficha) y el de
# su hoja de personaje son la referencia fina; la ficha solo dice «purple_hair». El retrato vale solo si él mismo cumple la ficha (el de Ichinose tiene el pelo
# casi blanco por la luz: no sirve de referencia del pelo). La medida se guarda en la memoria y se renueva si cambia.
TOLERANCIA_TONO_RETRATO = 40       # grados, pelo con color
TOLERANCIA_OJOS_RETRATO = 45
TOLERANCIA_VALOR_RETRATO = 0.32    # más claro u oscuro que el retrato (el negro con brillo de Horikita llega a +0,29)
TOLERANCIA_SATURACION_RETRATO = 0.22
# Un tono que la ficha nombra tal cual también vale: el retrato de Horikita tiene un rojo anaranjado (10°) y la ficha
# pide además «reddish purple» (330°); un ojo de 320° es lo que pide la ficha, no un error.
CERCA_DE_LA_FICHA = 20


def medir_referencia(mirada, ruta, hoja=False):
    """(pelo, ojos, rasgos) medidos en un retrato o en una hoja de personaje. rasgos: las etiquetas de pelo de dos
    colores que el retrato muestra (el mechón rojo de Ran Mitake), que entonces no son una falla. En la hoja (varias vistas y paneles oscuros) se
    mide la cara más grande de la parte de arriba (la ilustración principal), recortada con su panel: el «fondo» que
    se descarta es el de ese panel."""
    import numpy as np
    from PIL import Image
    with Image.open(ruta) as imagen:
        imagen = imagen.convert("RGB")
    if not hoja:
        generales, _ = mirada(imagen)
        rasgos = sorted(t for t in DOS_COLORES if generales.get(t, 0) >= UMBRAL_DOS_COLORES + 0.1)
        return getattr(mirada, "pelo", None), getattr(mirada, "ojos", None), rasgos
    if not mirada.caras:
        return None, None, []
    rgb = np.array(imagen)
    # la ilustración principal va arriba (a la izquierda); más abajo, el primer plano del ojo y las referencias
    caras = [c for c in mirada.caras.caras(rgb) if c[2] >= 24 and c[1] + c[3] / 2 < rgb.shape[0] * 0.4]
    if not caras:
        return None, None, []
    x, y, w, h = max(caras, key=lambda c: c[2] * c[3])
    x0, y0 = max(0, int(x - 1.2 * w)), max(0, int(y - 0.8 * h))
    x1, y1 = min(rgb.shape[1], int(x + 2.2 * w)), min(rgb.shape[0], int(y + 2.4 * h))
    recorte = np.ascontiguousarray(rgb[y0:y1, x0:x1])
    caja = [(x - x0, y - y0, w, h)]
    pelo = color_pelo(recorte, caja)
    return pelo, color_ojos(recorte, caja, pelo), []


def _pelo_como_pide_la_ficha(ficha, pelo):
    """Más estricto que el control de cada imagen: una referencia con color tiene que estar en el tono que pide la
    ficha (la hoja de Ichinose da 69°, amarillento, con «pink_hair» en la ficha)."""
    if not pelo or pelo.get("parte", 0) < PARTE_MINIMA or falla_de_tono(ficha, pelo):
        return False
    pedido = pelo_pedido(ficha)
    base = PELO.match(pedido).group(1) if pedido else None
    if base in TONO_COLOR and pelo["hsv"][1] >= 0.15 and pelo["hsv"][2] >= 0.3:
        return _distancia_tono(pelo["hsv"][0], TONO_COLOR[base]) <= 45
    return True


def _referencia_valida(ficha, pelo, ojos):
    """Solo sirve de referencia lo que cumple la ficha (un retrato con el pelo lavado por la luz no, ni una hoja con
    el pelo de otro color que el que eligió el usuario)."""
    return (pelo if _pelo_como_pide_la_ficha(ficha, pelo) else None,
            ojos if ojos and ojos.get("pixeles", 0) >= 30 and ojos["hsv"][1] >= 0.35 and ojos["hsv"][2] >= 0.4
            and not falla_de_ojos(ficha, dict(ojos, pixeles=max(50, ojos["pixeles"]))) else None)


def referencias_de_color(mirada, ficha, memoria=None):
    """[{origen, pelo, ojos}] del retrato y de las hojas de personaje de la ficha (las válidas). Se miden una vez y
    quedan en la memoria del autocontrol; se vuelven a medir si cambia algún archivo."""
    fuentes = []
    if ficha.get("retrato") and Path(ficha["retrato"]).is_file():
        fuentes.append(("retrato", Path(ficha["retrato"]), False))
    for hoja in (ficha.get("hojas") or [])[:3]:
        if Path(hoja).is_file():
            fuentes.append((f"hoja {Path(hoja).name}", Path(hoja), True))
    if not fuentes:
        return []
    marca = "v2|" + "|".join(f"{ruta.name}:{int(ruta.stat().st_mtime)}" for _, ruta, _ in fuentes)
    datos = {}
    if memoria and Path(memoria).is_file():
        try:
            datos = json.loads(Path(memoria).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            datos = {}
    guardada = (datos.get(ficha.get("nombre", "")) or {}).get("referencias")
    if isinstance(guardada, dict) and guardada.get("marca") == marca:
        return guardada.get("fuentes") or []
    medidas = []
    for origen, ruta, es_hoja in fuentes:
        try:
            pelo, ojos, rasgos = medir_referencia(mirada, ruta, es_hoja)
            pelo, ojos = _referencia_valida(ficha, pelo, ojos)
        except Exception:  # noqa: BLE001 — una hoja que no se puede medir no frena el control
            continue
        if pelo or ojos or rasgos:
            medidas.append({"origen": origen, "pelo": pelo, "ojos": ojos, "rasgos": rasgos})
    if memoria:
        try:
            ficha_memoria = datos.setdefault(ficha.get("nombre", ""), {"imagenes": 0, "fallas": {}})
            ficha_memoria.pop("retrato", None)
            ficha_memoria["referencias"] = {"marca": marca, "fuentes": medidas}
            temporal = Path(memoria).with_suffix(".tmp")
            temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
            temporal.replace(memoria)
        except OSError:
            pass
    return medidas


def _aparta_pelo(ref, pelo, base):
    """El tono de pelo visto si «pelo» se aparta de la referencia; None si se parece."""
    (t0, s0, v0), (t1, s1, v1) = ref["hsv"], pelo["hsv"]
    acromatico = base in ("black", "white", "grey", "silver")
    if v1 - v0 > TOLERANCIA_VALOR_RETRATO:
        return f"light_{base}_hair" if not acromatico else nombre_de_color(pelo["hsv"])
    if v0 - v1 > TOLERANCIA_VALOR_RETRATO:
        return f"dark_{base}_hair" if not acromatico else nombre_de_color(pelo["hsv"])
    if base != "black" and s0 - s1 > TOLERANCIA_SATURACION_RETRATO and v1 > 0.6:
        return f"light_{base}_hair, pale hair"
    if base != "black" and s0 >= 0.2 and s1 >= 0.2 and _distancia_tono(t0, t1) > TOLERANCIA_TONO_RETRATO \
            and _distancia_tono(t1, TONO_COLOR.get(base, t0)) > CERCA_DE_LA_FICHA:
        return nombre_de_color(pelo["hsv"])
    return None


def fallas_contra_retrato(ficha, pelo, ojos):
    """Lo que se aparta del color de TODAS las referencias (retrato y hojas): [{tipo: retrato_pelo | retrato_ojos}].
    Basta con parecerse a una: el retrato y la hoja pueden diferir un poco por la luz y los dos son el personaje."""
    fallas, refs = [], ficha.get("referencias") or []
    pedido = pelo_pedido(ficha)
    con_pelo = [r for r in refs if r.get("pelo")]
    base = PELO.match(pedido).group(1) if pedido else None
    if con_pelo and (base == "black" or (pedido or "").startswith("dark_")):
        # el negro, contra la referencia más oscura: una hoja que lo dibuja más claro (Horikita: 0,31 contra 0,18 del
        # retrato) dejaba pasar un gris de 0,51
        con_pelo = [min(con_pelo, key=lambda r: r["pelo"]["hsv"][2])]
    if base and con_pelo and pelo and pelo.get("parte", 0) >= PARTE_MINIMA:
        vistos = [_aparta_pelo(r["pelo"], pelo, base) for r in con_pelo]
        if all(vistos):
            fallas.append({"tipo": "retrato_pelo", "etiqueta": pedido, "visto": vistos[0] if vistos[0] != pedido else None,
                           "medido": pelo["hsv"], "referencias": [r["origen"] for r in con_pelo], "peso": 2})
    pedido = next((t for t in ficha.get("ojos", []) if OJOS.match(t)), None)
    con_ojos = [r for r in refs if r.get("ojos")]
    if pedido and con_ojos and ojos and ojos.get("pixeles", 0) >= 50 and ojos["hsv"][1] >= 0.35 \
            and ojos["hsv"][2] >= 0.4 \
            and all(_distancia_tono(r["ojos"]["hsv"][0], ojos["hsv"][0]) > TOLERANCIA_OJOS_RETRATO for r in con_ojos) \
            and all(_distancia_tono(ojos["hsv"][0], c) > CERCA_DE_LA_FICHA for c in centros_ojos(ficha)):
        visto = min(NOMBRE_OJOS, key=lambda c: _distancia_tono(ojos["hsv"][0], NOMBRE_OJOS[c])) + "_eyes"
        fallas.append({"tipo": "retrato_ojos", "etiqueta": pedido, "visto": visto if visto != pedido else None,
                       "medido": ojos["hsv"], "referencias": [r["origen"] for r in con_ojos], "peso": 2})
    return fallas


_miradas = {}


def mirada_de(herramientas):
    """La Mirada de estas herramientas, cargada una sola vez por proceso."""
    clave = str(herramientas)
    if clave not in _miradas:
        _miradas[clave] = Mirada(herramientas)
    return _miradas[clave]


class Mirada:
    """El etiquetador WD y el detector de caras YOLO, cargados una vez."""

    def __init__(self, herramientas):
        sys.path.append(str(Path(herramientas) / "lib"))
        import video_dataset as vd
        modelos = Path(herramientas) / "modelos"
        self.etiquetador = vd.Etiquetador(modelos / "wd-vit-tagger-v3.onnx", modelos / "wd-vit-tagger-v3.csv")
        try:
            from identificar_imagen import CarasYolo
            self.caras = CarasYolo(modelos / "caras_yolo") if (modelos / "caras_yolo" / "model.onnx").is_file() else None
        except Exception:  # noqa: BLE001 — sin detector de caras: no se cuentan clones por caras
            self.caras = None

    def __call__(self, imagen):
        import numpy as np
        rgb = np.array(imagen.convert("RGB"))
        probs = self.etiquetador.probabilidades(rgb)
        generales = {n: float(p) for n, c, p in zip(self.etiquetador.nombres, self.etiquetador.categorias, probs)
                     if c == 0 and p >= 0.1}
        # Las firmas van chicas en un borde: agrandada, la franja de abajo deja ver lo que en la imagen entera no
        # llega al umbral (la firma de la esquina de un uniforme de Horikita daba < 0,1 entera y 0,4+ en la franja).
        alto = rgb.shape[0]
        for franja in (rgb[int(alto * 0.8):], rgb[:int(alto * 0.12)]):
            extra = self.etiquetador.probabilidades(franja)
            for i in self.etiquetador.de_texto:
                nombre = self.etiquetador.nombres[i]
                if extra[i] > generales.get(nombre, 0):
                    generales[nombre] = float(extra[i])
        self.cajas_texto = texto_en_bordes(rgb)
        if self.cajas_texto:
            generales["texto_en_borde"] = 1.0
        caras = self.caras.caras(rgb) if self.caras else None
        if caras is not None:   # caras diminutas (un llavero, un póster) no cuentan como otra persona
            lado = max(rgb.shape[:2])
            caras = [c for c in caras if c[2] >= lado * 0.035]
        try:
            self.pelo = color_pelo(rgb, caras)
        except Exception:  # noqa: BLE001 — sin medición de color queda el etiquetador
            self.pelo = None
        try:
            self.ojos = color_ojos(rgb, caras, self.pelo)
        except Exception:  # noqa: BLE001
            self.ojos = None
        return generales, caras


def puntaje_final(fallas):
    """Como puntaje, pero el texto con caja vale poco: se borra después sin repetir la imagen."""
    return sum(0.5 if f["tipo"] == "texto" and f.get("cajas") else f["peso"] for f in fallas)


def controlar(ruta, herramientas, esperado, puerto=8188, comfy_dir=None, memoria=None, intentos=INTENTOS):
    from PIL import Image, PngImagePlugin
    from retocar_caras import Comfy
    with Image.open(ruta) as archivo:
        info = dict(archivo.info)
        imagen = archivo.convert("RGB")
    if info.get("autocontrol"):
        return {"motivo": "ya controlada"}
    mirada = mirada_de(herramientas)
    fichas = esperado.get("fichas") or []
    if len(fichas) == 1 and (fichas[0].get("retrato") or fichas[0].get("hojas")):
        try:
            fichas[0]["referencias"] = referencias_de_color(mirada, fichas[0], memoria)
        except Exception:  # noqa: BLE001 — sin referencia queda la comparación con la ficha
            pass

    def mirar(img):
        generales, caras = mirada(img)
        fallas = evaluar(generales, caras, esperado, getattr(mirada, "pelo", None), getattr(mirada, "ojos", None))
        for falla in fallas:
            if falla["tipo"] == "texto" and mirada.cajas_texto:
                falla["cajas"] = mirada.cajas_texto
        return fallas

    fallas = mirar(imagen)
    anotar(memoria, esperado, fallas)
    resultado = {"fallas": fallas, "intentos": 0, "borrado": False}
    try:
        grafo = json.loads(info.get("prompt") or "")
    except ValueError:
        grafo = None
    mejor = (puntaje_final(fallas), imagen, grafo, fallas)
    comfy = Comfy(puerto)
    if grafo and mejor[0] > 0.5 and sin_arreglo(memoria, esperado, fallas):
        resultado["sin_arreglo"] = True   # ya se sabe que repetir no lo arregla: no se gasta otra generación
        intentos = 0
    for intento in range(intentos if grafo else 0):
        if mejor[0] <= 0.5:   # nada, o solo una firma que se borra
            break
        nuevo = corregir(grafo, mejor[3], intento)
        if nuevo is None:
            break
        for clave in [k for k, n in nuevo.items() if n.get("class_type") == "SaveImage"]:
            nuevo[clave] = {"class_type": "PreviewImage", "inputs": {"images": nuevo[clave]["inputs"]["images"]}}
        try:
            otra = comfy.generar(nuevo, limite=240)
        except Exception as error:  # noqa: BLE001 — ComfyUI ocupado o caído: queda la mejor que hay
            resultado["error"] = f"{type(error).__name__}: {error}"
            break
        resultado["intentos"] = intento + 1
        f2 = mirar(otra)
        if puntaje_final(f2) < mejor[0]:
            mejor = (puntaje_final(f2), otra, nuevo, f2)
        else:
            break   # la repetición no mejoró: otra más casi nunca lo logra y cuesta una generación entera
    if resultado["intentos"]:
        anotar_reintentos(memoria, esperado, fallas, mejor[3])
    cajas = [c for f in mejor[3] if f["tipo"] == "texto" for c in f.get("cajas", [])]
    if cajas and mejor[2]:
        try:
            limpia = borrar_texto(comfy, mejor[1], mejor[2], cajas, comfy_dir)
            if limpia is not None:
                f3 = mirar(limpia)
                if puntaje(f3) < puntaje(mejor[3]):
                    mejor = (puntaje_final(f3), limpia, mejor[2], f3)
                    resultado["borrado"] = True
        except Exception as error:  # noqa: BLE001
            resultado["error"] = f"{type(error).__name__}: {error}"
    resultado["quedan"] = mejor[3]
    if mejor[1] is imagen:
        return resultado   # sin cambios: la imagen queda como salió (y se puede volver a controlar)
    datos = PngImagePlugin.PngInfo()
    for clave, valor in info.items():
        if isinstance(valor, str) and clave != "prompt":
            datos.add_text(clave, valor)
    datos.add_text("prompt", json.dumps(mejor[2] if mejor[2] is not None else grafo))
    datos.add_text("autocontrol", json.dumps({"fallas": [f["tipo"] for f in fallas],
                                              "quedan": [f["tipo"] for f in mejor[3]],
                                              "intentos": resultado["intentos"], "borrado": resultado["borrado"]}))
    temporal = Path(ruta).with_suffix(".control.tmp")
    mejor[1].save(temporal, "PNG", pnginfo=datos)
    os.replace(temporal, ruta)
    resultado["reemplazada"] = True
    return resultado


OCIO = 90   # segundos sin trabajo: se cierra y devuelve la memoria


def _hay_pedido():
    """True si llegó un pedido, False si todavía no, None si el programa se cerró. Consulta sin quedarse esperando: en
    Windows un hilo trabado leyendo la entrada cuelga la carga de numpy y OpenCV y también el cierre (28-12-2026)."""
    import ctypes
    import msvcrt
    espera = ctypes.c_ulong(0)
    peek = ctypes.windll.kernel32.PeekNamedPipe
    peek.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    if not peek(msvcrt.get_osfhandle(0), None, 0, None, ctypes.byref(espera), None):
        return None
    return espera.value > 0


def servir(herramientas):
    """Atiende una imagen tras otra con los modelos ya cargados (puente/ayudante.py). Se cierra solo si pasa OCIO sin
    trabajo, si empieza un entrenamiento (la placa es suya) o si el programa se cierra."""
    marca = Path(herramientas).parent / "entrenando.json"
    try:
        import numpy as np
        mirada = mirada_de(herramientas)
        for modelo in (mirada.etiquetador, mirada.caras):   # la primera pasada es la lenta: se hace ahora, sin imagen
            if modelo is not None:
                entrada = modelo.sesion.get_inputs()[0]
                forma = [n if isinstance(n, int) else 640 if i > 1 else 1 for i, n in enumerate(entrada.shape)]
                modelo.sesion._calcular(entrada.name, np.zeros(forma, np.float32))
    except Exception:  # noqa: BLE001 — se carga con la primera imagen
        pass
    ultimo, resto = time.time(), b""
    while True:
        if b"\n" not in resto:
            hay = _hay_pedido()
            if hay is None:
                return
            if hay:
                resto += os.read(0, 65536)
            elif marca.exists() or time.time() - ultimo > OCIO:
                return
            else:
                time.sleep(0.05)
            continue
        linea, resto = resto.split(b"\n", 1)
        pedido = {}
        try:
            pedido = json.loads(linea)
            resultado = atender(pedido["argumentos"])
        except (Exception, SystemExit) as error:  # noqa: BLE001 — la imagen queda como estaba
            resultado = {"error": f"{type(error).__name__}: {error}"}
        print(json.dumps({"listo": pedido.get("id"), "resultado": resultado}, ensure_ascii=False, default=float), flush=True)
        ultimo = time.time()


def atender(argumentos=None):
    a = argparse.ArgumentParser()
    a.add_argument("--imagen", required=True)
    a.add_argument("--herramientas", required=True)
    a.add_argument("--esperado", required=True,
                   help="JSON: {fichas: [{nombre, pelo, ojos, todo, prohibidas}], personas, cuerpo_entero}")
    a.add_argument("--memoria", help="archivo donde se cuentan las fallas por personaje")
    a.add_argument("--puerto", type=int, default=8188)
    a.add_argument("--comfy")
    a.add_argument("--intentos", type=int, default=INTENTOS)
    a.add_argument("--retoque", action="store_true", help="después, el retoque de caras chicas")
    a.add_argument("--reescalar", default="", help="al final, 2k o 4k (lado largo 2560 / 3840)")
    o = a.parse_args(argumentos)
    try:
        esperado = json.loads(Path(o.esperado).read_text(encoding="utf-8")) if Path(o.esperado).is_file() \
            else json.loads(o.esperado)
        resultado = controlar(o.imagen, o.herramientas, esperado, o.puerto, o.comfy, o.memoria, o.intentos)
    except Exception as error:  # noqa: BLE001 — la imagen queda como estaba
        resultado = {"error": f"{type(error).__name__}: {error}"}
    if o.retoque:
        try:
            from retocar_caras import retocar
            resultado["retoque"] = retocar(o.imagen, o.herramientas, o.puerto, o.comfy)
        except Exception as error:  # noqa: BLE001
            resultado["retoque"] = {"error": f"{type(error).__name__}: {error}"}
    if o.reescalar:
        try:
            from reescalar import lado_de, reescalar
            if lado_de(o.reescalar):
                resultado["reescalado"] = reescalar(o.imagen, lado_de(o.reescalar), o.puerto, o.comfy)
        except Exception as error:  # noqa: BLE001 — la imagen queda en 1080
            resultado["reescalado"] = {"error": f"{type(error).__name__}: {error}"}
    return resultado


def main():
    if "--servir" in sys.argv:
        servir(sys.argv[sys.argv.index("--herramientas") + 1])
        sys.stdout.flush()
        os._exit(0)   # sin esperar a las librerías: la placa queda libre ya
    print(json.dumps(atender(), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
