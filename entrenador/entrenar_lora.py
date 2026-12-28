"""Entrenador de LoRA para Anima y WAI / Illustrious que usa el ComfyUI instalado (corre con su python_embeded).

Lo lanza la página «Entrenar LoRA» del programa de PC. No importa nada del programa: solo ComfyUI.
Mientras corre deja la marca entrenando.json, que el puente usa para no mandar a generar a la GPU.
"""

import argparse
import contextlib
import copy
from collections import Counter
from functools import lru_cache
import gc
import hashlib
import json
import logging
import os
import re
from pathlib import Path
import subprocess
import sys
import time
import math
import urllib.request
from unittest.mock import patch

# El python_embeded de ComfyUI no suma la carpeta del script a sys.path: sin esto no encuentra video_dataset.
sys.path.insert(0, str(Path(__file__).resolve().parent))

EXTENSIONES = (".png", ".jpg", ".jpeg", ".webp")
MINIMO = 4
PESO_REFERENCIA = 3  # las imágenes «referencia-*» u «oficial-*» (diseño oficial) cuentan este número de veces
# Lo fiel al anime manda sobre el fan art: con fan art de sobra, la LoRA aprende «su propio diseño» (Azuma Himari
# salía con otra cara). Las capturas del anime y los recortes de cara de las imágenes fieles pesan el doble.
PESO_CAPTURA = 2  # fotogramas «video-*» / «captura-*» o descripciones con anime_screencap
PESO_CARA = 2  # recortes de cara («cara-*») de las imágenes fieles, para que la cara salga calcada
# Recorte de busto («busto-*»): la cara a media distancia. Con solo la imagen entera (cara de 40-60 px a 640 px) y el
# recorte de cara, la LoRA aprendía la cara de cerca y de lejos pero no en el medio, y en cuerpos enteros y planos
# medios el modelo base ponía la suya (Azuma Himari de cuerpo entero, 10-12-2026).
PESO_BUSTO = 2
ANCHOS_BUSTO = 3.2  # lado del recorte de busto, en anchos de la caja del detector: cabeza, hombros y pecho
PARTE_BUSTO = 0.7  # solo si el busto ocupa menos que esto del lado mayor (si no, la imagen ya es un plano medio)
# Plano americano («medio-*»: de la cabeza a los muslos): la distancia entre el busto y el cuerpo entero. Con los tres
# recortes más la imagen entera, la LoRA ve la cara a cuatro distancias.
PESO_MEDIO = 1
# Recortes de detalle del traje («detalle-*»: adornos, cinturón, ruedo, calzado). Pedido del 22-12-2026: «que el peso de
# los trajes también sea mayor». A ×1 la LoRA los veía menos que el fan art y los cambiaba (el broche de Lululee).
PESO_DETALLE = 2
ANCHOS_MEDIO = 5.5
PARTE_MEDIO = 0.85
FIELES_SUFICIENTES = 10  # con tantas imágenes fieles (oficiales + capturas), el fan art se limita
PARTE_FAN_ART = 0.3  # ... a esta parte de las fieles (mínimo 4): manda el anime
# los oficiales de otro medio (novela, manga) primero, después los boorus y al final la web y Pinterest
ORDEN_FAN_ART = ("oficial-", "obra-", "danbooru-", "safebooru-", "konachan-", "yandere-")
# Referencias del anime: la web oficial, las imágenes del usuario, las capturas y el arte del estudio de Danbooru.
# Si hay alguna, el resto de lo «oficial-» (ilustraciones de la novela o el manga, con otro diseño: Kei con ojos
# azules y la chaqueta en la cintura) deja de ser referencia y entra como fan art de primera.
DEL_ANIME = ("oficial-web-", "oficial-anime", "referencia-", "captura-", "video-")
PESO_REFERENCIA_MAXIMO = 6
PRINCIPAL = "oficial-web-principal-"   # el traje principal según la página oficial (puente/sitio_oficial.py)
# Fan art: solo entra el casi igual al diseño original. Distancia CCIP (la del reconocedor de personajes) a la
# referencia más cercana; el umbral del modelo para «mismo personaje» es 0,178. Medido con Horikita y Amasawa
# (11-12-2026): hasta ~0,11 son capturas del anime e ilustraciones fieles; arriba, otro estilo, otro cuerpo, bikinis.
PARECIDO_FAN_ART = 0.11
# Autocontrol: al terminar, la muestra y el retrato se comparan con CCIP contra las referencias. Medido el 11-12-2026:
# Kei v3 (buena) 0,09-0,11, Kei v2 (peor) 0,12-0,15, Horikita con el dataset lleno de fan art 0,26, otro personaje 0,4.
FIDELIDAD = 0.12
PASOS_SEGUNDO_INTENTO = 400   # el segundo intento suma estos pasos (hasta PASOS_TOPE) y aprieta referencias y fan art
PASOS_TOPE = 1400
AJUSTE = {"peso_maximo": PESO_REFERENCIA_MAXIMO, "parecido": PARECIDO_FAN_ART}
PARTE_REFERENCIAS = 0.4  # con pocas referencias, su peso sube hasta que sean ~40 % de lo que ve el entrenamiento
REFERENCIAS_DETALLE = 6  # de cuántas imágenes del diseño salen recortes de detalle
PARTE_DISENO = 0.6  # con imágenes del usuario, el diseño original y sus recortes son esta parte de lo que ve la LoRA
PARTE_DISENO_OFICIAL = 0.5  # sin imágenes del usuario, con arte oficial: el traje lo decide el diseño, no el fan art
LADO_CARA = 160  # recortes de cara más chicos que esto no enseñan nada
LADO_CARA_GUARDADO = 512  # los más chicos se agrandan a esto (las oficiales de cuerpo entero suelen ser chicas)
ANCHOS_CARA = 2.0  # lado del recorte, en anchos de cara: el detector marca ojos y nariz, esto suma pelo y cuello
PARTE_CARA = 0.75  # solo si el recorte ocupa menos que esto del lado mayor: en un retrato la cara ya se ve
VRAM_ALTA_RESOLUCION = 12  # GiB: a 640 px, por debajo, «Ahorrar VRAM» se activa solo (con 8 GB se caía al entrenar)
LADO_MINIMO = 192
LADO_MINIMO_USUARIO = 128
RESOLUCIONES = (384, 448, 512, 640, 768)
VRAM_JUSTA = 7.5  # GiB: por debajo, «Ahorrar VRAM» se activa solo
FUERZA_MINIMA = 0.4  # la calibración no baja de acá
TRAZO_ACEPTABLE = 0.75  # con menos trazo que TRAZO_MINIMO se acepta igual si se parece claramente más al diseño oficial
MEJORA_PARECIDO = 0.85  # «claramente»: la distancia CCIP baja al menos un 15 % respecto de la fuerza más baja
TRAZO_MINIMO = 0.9  # nitidez mínima respecto de la fuerza más baja para aceptar una fuerza
SATURACION_MAXIMA = 1.3  # una LoRA quemada de verdad pasa de 1,6 y además pierde trazo; con 1,12 se descartaban
# fuerzas nítidas y más fieles. Es la saturación de la figura que se tolera por encima de la fuerza más baja (colores quemados)
VISTAS_POR_IMAGEN, PASOS_DISENO_TOPE = 9.5, 1000
QUEMADA = 0.6  # por debajo de esto, ya un escalón sobre la mínima, la LoRA está sobreentrenada
FONDO_CLARO = 0.97  # gris por encima de esto se toma como fondo y no cuenta para la nitidez
LISO = 0.45  # parte del borde con su color más común para tomar el fondo como liso (la figura tapa el resto)
FONDO_IMPUESTO = 0.25  # cuánto más liso que sin LoRA puede salir el fondo de un aula o una calle
TURBO = "anima-turbo-v1.1.safetensors"  # modelo para el que se entrenan las LoRA
# WAI / Illustrious (SDXL, pedido del 21-12-2026: «que pueda crear fichas para Anima con sus LoRAs, tanto como para WAI»).
# Se entrena y se prueba con el mismo checkpoint, con el muestreo que usa el programa (puente/perfiles.py, sdxl_eps).
CALIDAD_WAI = "masterpiece, best quality, newest, absurdres, highres"
MUESTREO_WAI = dict(pasos=24, cfg=5.5, sampler="euler_ancestral", scheduler="normal")
NO_VAN_EN_WAI = {"masterpiece", "best quality", "score_7", "safe", "newest", "round eyes"}
GAMMA_SNR = 5.0
FIEL_DE_SOBRA = 0.025   # la misma LoRA con 20 pasos daba 0,038 y con 500, 0,015
LR_WAI = 0.0005
RESOLUCION_WAI = 768
# Fases del entrenamiento con su peso en la barra de PC y celular. El registro recibe líneas
# «FASE {json}» con el tramo (desde-hasta %) y la fracción hecha; los pasos los da la barra de ComfyUI.
FASES = (("preparar", "Revisando el dataset", 2), ("imagenes", "Preparando las imágenes", 4),
         ("codificar", "Codificando imágenes y descripciones", 4), ("cargar", "Cargando el modelo", 3),
         ("entrenar", "Entrenando la LoRA", 72), ("guardar", "Guardando la LoRA", 2),
         ("calibrar", "Calibrando la fuerza", 12), ("muestra", "Guardando la muestra", 1),
         ("retrato", "Pintando el retrato", 2))
SIN_MUESTRA = ("calibrar", "muestra", "retrato")
_fases = {"lista": [], "ultima": 0.0, "vuelta": 0, "vueltas": 1, "prefijo": "",
          "clave": "", "desde": 0.0, "tiempos": {}}



def comprimir(archivo):
    """Comprime la LoRA con la compresión de NTFS (LZX): ocupa ~25 % menos y ComfyUI la lee igual. Sin ventana;
    si el disco no la admite (FAT, red) queda como está."""
    if os.name != "nt":
        return
    try:
        antes = Path(archivo).stat().st_size
        subprocess.run(["compact", "/c", "/q", "/i", "/exe:lzx", str(archivo)], capture_output=True, timeout=600,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        import ctypes
        alto = ctypes.c_ulong(0)
        bajo = ctypes.windll.kernel32.GetCompressedFileSizeW(str(archivo), ctypes.byref(alto))
        en_disco = (alto.value << 32) + bajo
        if 0 < en_disco < antes:
            print(f"Comprimida {Path(archivo).name}: {antes / 2**20:.0f} MB -> {en_disco / 2**20:.0f} MB en disco.",
                  flush=True)
    except (OSError, subprocess.SubprocessError, AttributeError):
        pass

def tramos(sin_muestra=False):
    """Las fases que van a correr y su tramo de la barra (0-100)."""
    lista = [f for f in FASES if not (sin_muestra and f[0] in SIN_MUESTRA)]
    total, hecho = sum(f[2] for f in lista), 0
    salida = []
    for clave, texto, peso in lista:
        salida.append((clave, texto, round(hecho * 100 / total, 1), round((hecho + peso) * 100 / total, 1)))
        hecho += peso
    return salida


_fases["lista"] = tramos()


def contar_tiempo(ahora):
    """Suma a «tiempos» lo que duró la fase que termina: muestra dónde se va el tiempo de cada entrenamiento."""
    if _fases["clave"]:
        _fases["tiempos"][_fases["clave"]] = round(_fases["tiempos"].get(_fases["clave"], 0) + ahora - _fases["desde"], 1)


def fase(clave, fraccion=0.0, texto=""):
    """Anota en el registro en qué fase va y cuánto lleva (cada segundo como mucho, salvo inicio y fin)."""
    ahora = time.time()
    if clave != _fases["clave"]:
        contar_tiempo(ahora)
        _fases.update(clave=clave, desde=ahora)
    if 0 < fraccion < 1 and ahora - _fases["ultima"] < 1.0:
        return
    _fases["ultima"] = ahora
    lista = _fases["lista"]
    n = next(i for i, f in enumerate(lista) if f[0] == clave)
    _, nombre, desde, hasta = lista[n]
    # dos modelos en el mismo trabajo: cada uno es una vuelta entera y le toca su parte de la barra
    vuelta, vueltas = _fases["vuelta"], _fases["vueltas"]
    desde, hasta = (round((vuelta * 100 + x) / vueltas, 1) for x in (desde, hasta))
    if clave == "entrenar" and not fraccion:
        _fases["inicio"] = round(ahora, 1)
    # en ASCII (sin ensure_ascii=False): se lee bien con cualquier codificación del registro
    print("FASE " + json.dumps({"clave": clave, "n": vuelta * len(lista) + n + 1, "de": vueltas * len(lista),
                                "texto": _fases["prefijo"] + (texto or nombre), "desde": desde, "hasta": hasta,
                                "fraccion": round(min(1.0, fraccion), 4),
                                **({"inicio": _fases["inicio"]} if vuelta and clave == "entrenar" else {})}),
          flush=True)


NEGATIVO = "worst quality, low quality, bad anatomy, bad hands, text, watermark, logo, signature, nsfw, explicit"
# Encuadre, pose y fondo: no describen al personaje, no van al retrato ni a la ficha.
CIRCUNSTANCIALES = {
    "1girl", "1boy", "solo", "full body", "upper body", "cowboy shot", "portrait", "close-up", "standing", "sitting",
    "front view", "from side", "from behind", "three-quarter view", "looking at viewer", "looking back", "smile",
    "facing away", "facing viewer", "facing to the side", "back",   # la vista trasera de una hoja no es un rasgo
    "light smile", "open mouth", "closed mouth", "white background", "simple background", "outdoors", "indoors",
    "blurry background", "dark background", "arms at sides", "walking", "serious", "smirk", "blue sky", "sky",
}
# Expresiones y metadatos: cambian de imagen en imagen o describen la ilustración, no al personaje. Si quedan entre los
# rasgos se fijan en el positivo de la ficha (la chica sonrojada o con :3 en todas las escenas).
EXPRESIONES = {
    "blush", ":3", ":d", ":o", ":p", ";d", ";)", "^_^", "xd", "d:", "smile", "grin", "laughing", "happy", "sad", "angry",
    "crying", "tears", "pout", "frown", "surprised", "embarrassed", "nervous", "sweat", "sweatdrop", "wink",
    "one eye closed", "closed eyes", "half-closed eyes", "tongue", "tongue out", "teeth", "upper teeth only",
    "parted lips", "open mouth", "closed mouth", "nose blush", "fang out", "skin fang", "v", "peace sign",
    "hand up", "arm up", "arms up", "hands up", "salute", "virtual youtuber", "official art", "alternate costume",
    "alternate hairstyle", "alternate hair color", "commentary", "commentary request", "highres", "absurdres",
    "translated", "english text", "japanese text", "artist name", "signature", "watermark", "dated", "twitter username",
    "copyright name", "character name", "logo", "simple background", "transparent background", "white background",
    "fire", "flame", "flames", "embers", "smoke",   # efectos de una imagen (Kiara quedó con «fire» como rasgo fijo)
    "multiple views", "reference sheet", "chibi", "cropped legs", "cropped torso", "looking at viewer",
    # estilo de la ilustración, no del personaje: fijado en la ficha pelea con el estilo elegido en Crear
    "anime coloring", "anime screenshot", "official style", "game cg", "sketch", "lineart", "cel shading",
    "flat color", "realistic", "photorealistic", "3d", "pixel art", "monochrome", "greyscale", "traditional media",
}
META = re.compile(r"^(holding|looking|hand|hands|arm|arms|finger|fingers|own|paw pose|pointing|waving|text|speech|"
                  r"motion|sound|cowboy|from|out of frame|crossed legs|leg up|legs up|head tilt|light rays|"
                  # gesto o giro de una imagen (Himari quedó con «turning_head, split_mouth» fijos en la ficha)
                  r"turning|turned|leaning|bending|bent over|split mouth|wavy mouth|head rest|tilted head)\b")
# Gestos y efectos que se llaman como un rasgo o una prenda: «skirt_hold» salió como ropa con peso 1,2 y «floating_hair» y
# «v-shaped_eyebrows» como rasgos fijos (Suou Yuki, 23-12-2026)
GESTO = re.compile(r"^(floating|wet|messy|blowing|tucking) hair$|^hair tucking$|^(v-shaped|raised|furrowed) eyebrows?$|"
                   r"^\S.* (hold|lift|grab|tug|pull|tip|adjust)$|^(adjusting|lifting|removing|tying|pulling) ")


# Expresión por defecto de la ficha: la de la mayoría del arte oficial, o una sonrisa leve con la boca cerrada. Sin
# ninguna, el modelo elige solo y suele salir la sonrisa enorme con los dientes. Escena la reemplaza al elegir otra.
CARAS = {"light smile", "smile", "closed mouth", "open mouth", "parted lips", ":3", ":d", "grin", "smirk", "smug",
         "happy", "expressionless", "light blush", "blush", "fang out"}
BOCAS = {"closed mouth", "open mouth", "parted lips", ":3", ":d", "grin", "smirk"}
EXPRESION_POR_DEFECTO = ["light_smile", "closed_mouth"]


def expresion_oficial(oficiales):
    if not oficiales:
        return list(EXPRESION_POR_DEFECTO)
    cuenta = Counter(t for texto in oficiales for t in dict.fromkeys(x.strip().lower() for x in texto.split(",")) if t)
    caras = [t for t, n in cuenta.most_common() if n * 2 >= len(oficiales) and t.replace("_", " ") in CARAS]
    if not any(t.replace("_", " ") in BOCAS for t in caras):
        caras.append("closed_mouth")  # sin boca definida, cerrada: los dientes aparecen solo si se piden
    if not any("smile" in t or t in (":3", ":d", "happy", "expressionless", "grin", "smirk", "smug") for t in caras):
        caras.insert(0, "light_smile")
    return caras


def circunstancial(etiqueta):
    """Encuadre, pose, fondo, expresión o metadato: nada de eso es rasgo fijo del personaje."""
    t = etiqueta.strip().lower().replace("_", " ")
    if t in ("arm ribbon", "leg ribbon", "thigh ribbon"):   # cintas del traje, no un gesto del brazo
        return False
    return (t in CIRCUNSTANCIALES or t in EXPRESIONES or bool(META.match(t)) or bool(GESTO.search(t)) or t.endswith("background")
            or bool(ESTILO.search(t)) or es_texto(etiqueta) or bool(FONDO.search(t)) or bool(ESCENA.search(t)))


# Objetos, encuadre y lugar de una imagen: si el fan art repite una escena (Horikita con una botella de agua, un día
# de sol y árboles) no son rasgos del personaje. Antes llegaban a la ficha («bottle, day, cloud, tree»).
ESCENA = re.compile(r"(^| )(holding|bottle|cup|can|phone|smartphone|bag|book|umbrella|food|drink|glass|"
                    r"dutch angle|from above|from below|from behind|from side|pov|angle|lens flare|"
                    r"light rays|sunlight|shadow|depth of field|blurry|bokeh|motion blur|wind|"
                    r"railing|fence|wall|floor|ground|bench|chair|desk|table|bed|pillow|door|stairs|"
                    r"hallway|rooftop|pool|park|school|train|car|bus|leaf|leaves|bush|plant|vase|"
                    r"v|peace sign|one eye closed|wink|hand up|arm up|hands up|arms up|leaning)( |$)")


def es_texto(etiqueta):
    """Texto, firma, marco o tarjeta de festejo: nunca va a la ficha (Alina salía con «Congratulations» y un borde
    porque su única referencia oficial era una tarjeta de festejo)."""
    from video_dataset import TEXTO
    return bool(TEXTO.match(etiqueta.strip().lower().replace(" ", "_")))


# Estilo de la ilustración («anime_screencap», «1990s_(style)», «retro_artstyle»): atado al disparador, la LoRA
# arrastra ese estilo a todas las imágenes y pelea con el que se elige en Crear.
ESTILO = re.compile(r"(\(style\)$|artstyle|screencap|tachi-e|official art|key visual|character sheet|^\d{4}s$|"
                    r"(^| )(style|medium|coloring|shading)$)")


# Etiquetas que ya dicen algo del fondo. Si una descripción no tiene ninguna, el entrenador mira la imagen.
FONDO = re.compile(r"(^|[_ ])(background|indoors|outdoors|scenery|sky|clouds?|room|bedroom|classroom|street|city|"
                   r"forest|beach|ocean|water|night|day|sunset|grass|tree|trees|field|building|window|stage|"
                   r"shrine|garden|flower field|snow|rain|cherry blossoms|petals|starry)($|[_ ])")


def plano(pixeles):
    """Parte del borde de la imagen pintada con su color más común (1 = fondo liso sin nada encima; un lugar con
    detalle queda por debajo de 0.35). La figura suele tapar parte del borde: un fondo liso da 0.45 o más."""
    import numpy as np
    rgb = pixeles.astype(np.float32) / 255
    alto, ancho = rgb.shape[:2]
    b = max(2, min(alto, ancho) // 25)
    borde = np.concatenate([rgb[:b].reshape(-1, 3), rgb[-b:].reshape(-1, 3),
                            rgb[:, :b].reshape(-1, 3), rgb[:, -b:].reshape(-1, 3)])
    q = (borde * 15.99).astype(np.int32)
    clave = q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]
    valores, cuentas = np.unique(clave, return_counts=True)
    centro = borde[clave == valores[cuentas.argmax()]].mean(0)
    return float((np.abs(borde - centro).max(1) < 0.1).mean()), centro


@lru_cache(maxsize=None)
def fondo_de(imagen):
    """Etiquetas de fondo para una imagen cuya descripción no nombra ninguno: el fondo liso tiene que estar escrito.
    Sin escribirlo, la LoRA lo ata al disparador y después ignora el fondo que pide Escena."""
    try:
        import numpy as np
        from PIL import Image, ImageOps
        with Image.open(imagen) as archivo:
            img = ImageOps.exif_transpose(archivo).convert("RGB")
        img.thumbnail((256, 256))
        pixeles = np.asarray(img)
    except Exception:  # noqa: BLE001 — sin poder leerla, no se agrega nada
        return ()
    parte, color = plano(pixeles)
    if parte < LISO:
        return ()
    claro = float(color.min()) > 0.9
    return ("simple_background", "white_background") if claro else ("simple_background",)


def imagenes(carpeta):
    return sorted(p for p in Path(carpeta).iterdir() if p.suffix.lower() in EXTENSIONES and p.is_file())


def descripcion(imagen, disparador, base):
    archivo = imagen.with_suffix(".txt")
    texto = archivo.read_text(encoding="utf-8-sig").strip() if archivo.is_file() else ""
    texto = " ".join(texto.replace("\n", ", ").split()) or base
    etiquetas = [t.strip() for t in texto.split(",") if t.strip()
                 and re.sub(r":[\d.]+$", "", clave(t).strip("()")) not in RASGOS_FALSOS]
    if COLOR_OJOS["valor"]:
        # el fan art tiñe los ojos a gusto: con el color del anime en todas, la LoRA lo ata al disparador
        etiquetas = [COLOR_OJOS["valor"] if clave(t).endswith("_eyes") and color_de(clave(t))
                     and not clave(t).startswith(("closed", "half", "one_")) else t for t in etiquetas]
    tiene = {clave(t) for t in etiquetas}
    etiquetas = [t for t in etiquetas if COLOR_SOBRA.get(clave(t)) not in tiene]
    if ADORNO_PELO and any(t.startswith("hair_") for t in tiene):
        etiquetas = list(dict.fromkeys(ADORNO_PELO.get(clave(t), t) for t in etiquetas))
    etiquetas += [t for t in COLOR_ROPA.get(imagen, ()) if t not in tiene]
    if COLOR_INTERIOR["valor"] and "colored_inner_hair" in tiene and COLOR_INTERIOR["valor"] not in etiquetas:
        etiquetas.insert([clave(t) for t in etiquetas].index("colored_inner_hair") + 1, COLOR_INTERIOR["valor"])
    if not any(FONDO.search(t.lower()) for t in etiquetas):
        etiquetas += fondo_de(imagen)
    # la que quedó con texto lo nombra al final, sin recortar: así el texto no se ata al disparador
    return ", ".join([*ordenar(etiquetas, disparador), *CON_TEXTO.get(imagen, ())])


# Rasgos no humanos que el etiquetador vio y el personaje no tiene (puente/anatomia.py): fuera de toda descripción, así
# no llegan a la LoRA, a sus recortes, a la muestra ni a la ficha.
RASGOS_FALSOS = set()
COLOR_INTERIOR = {"valor": ""}  # «blue inner hair»: el color interior del pelo medido en el diseño (color_interior)
ADORNO_PELO = {}  # «red_bow» -> «red hair bow»: el moño de color que va en el pelo y no en la ropa (ver adornos_pelo)
COLOR_SOBRA = {}  # «grey_pantyhose» -> «white_pantyhose»: la misma prenda vista de dos colores (ver un_color_por_prenda)
COLOR_ROPA = {}  # imagen del diseño -> prendas con el color medido (ver colores_prendas)
CON_TEXTO = {}  # imagen -> etiquetas de texto o marco que se le dejaron nombradas (ver sin_texto)
PISO_TEXTO = 8  # sin_texto no deja el dataset por debajo de esto: antes nombra el texto en las que quedan


# Lo que el etiquetador pone y no enseña nada del personaje ni de la escena: solo alarga la descripción.
RUIDO = {"heart", "shadow", "zipper_pull_tab", "straight-on", "blush_stickers", "sparkle", "light_particles",
         "highres", "absurdres", "commentary", "commentary_request", "english_commentary", "translated",
         "artist_name", "signature", "watermark", "dated", "twitter_username", "web_address", "jpeg_artifacts",
         "simple_background_(not_white)", "non-web_source", "bad_id", "bad_pixiv_id"}
CUENTAS = ("1girl", "1boy", "1other")
# Pelo, ojos y cuerpo: lo que la LoRA tiene que atar al disparador.
RASGO = re.compile(r"(^|[_ ])(hair|bangs|ponytail|twintails|braids?|bun|sidelocks|ahoge|ears|horns|tail|wings|halo|"
                   r"eyes|pupils|heterochromia|skin|mole|freckles|scar|tattoo|fang|breasts|chest|eyebrows|eyelashes|"
                   r"hairband|hairclip|headband|hairpin|scrunchie|antenna|two_side_up|one_side_up|quad_tails|short_twintails)($|[_ ])")
MAXIMO_ETIQUETAS = 30


def clave(etiqueta):
    return etiqueta.strip().lower().replace(" ", "_")


def ordenar(etiquetas, disparador=""):
    """Descripción corta y ordenada como la lee Anima: cantidad, disparador, rasgos, ropa, lo demás (expresión, pose,
    encuadre) y el fondo. Sin repetidas, sin ruido del etiquetador, sin la genérica cuando está la precisa
    («shirt» con «white_shirt», «long_hair» con «very_long_hair») y sin otra cantidad si es una sola chica.
    Si sobra largo se recorta lo demás, nunca los rasgos, la ropa ni el fondo."""
    vistas, limpias = set(), []
    for t in etiquetas:
        k = clave(t)
        if not k or k in vistas or k in RUIDO or (disparador and k == clave(disparador)):
            continue
        vistas.add(k)
        limpias.append(t.strip())
    if "1girl" in vistas and "solo" in vistas:
        limpias = [t for t in limpias if clave(t) not in ("1boy", "1other")]
    limpias = sin_ojos_repetidos(sin_colores_repetidos(sin_genericas(limpias)))
    cuentas, fijos, rasgos, ropa, resto, fondo = [], [], [], [], [], []
    for t in limpias:
        k = clave(t)
        if k in CUENTAS:
            cuentas.append(t)
        elif k in ("adult", "solo"):
            fijos.append(t)
        elif FONDO.search(k) or k.endswith("background"):
            fondo.append(t)
        elif circunstancial(t):
            resto.append(t)
        elif ROPA.search(k) and "hair" not in k:
            ropa.append(t)
        elif RASGO.search(k):
            rasgos.append(t)
        else:
            resto.append(t)
    cabeza = [*cuentas, *(t for t in fijos if clave(t) == "adult"), *([disparador] if disparador else []),
              *(t for t in fijos if clave(t) == "solo")]
    lugar = max(4, MAXIMO_ETIQUETAS - len(cabeza) - len(rasgos) - len(ropa) - len(fondo))
    return [*cabeza, *rasgos, *ropa, *resto[:lugar], *fondo]


def para_anima(texto):
    """Como escribe el puente el prompt de Anima: espacios en vez de guiones bajos (menos «score_7») y los
    paréntesis de la etiqueta escapados («fairy \\(sao\\)»); sin escapar, ComfyUI los toma como peso."""
    salida = []
    for t in (x.strip() for x in texto.split(",")):
        if not t:
            continue
        peso = re.fullmatch(r"\((.+):\s*(-?[\d.]+)\)", t)
        interior = peso.group(1) if peso else t
        if not re.fullmatch(r"score_\d+(_up)?", interior) and re.search(r"[a-z0-9]_[a-z0-9(]", interior, re.I):
            interior = interior.replace("_", " ")
        interior = re.sub(r"(?<!\\)([()])", r"\\\1", interior)
        salida.append(f"({interior}:{peso.group(2)})" if peso else interior)
    return ", ".join(salida)


def es_wai(o):
    return getattr(o, "familia", "anima") == "checkpoint"


def identidad(o):
    """Personaje y serie en Danbooru: WAI los conoce («itsuka kotori, date a live») y la LoRA se apoya en eso."""
    return [t.strip() for t in getattr(o, "identidad", "").split(",") if t.strip()]


def para_modelo(o, texto, calidad=False):
    """El texto como lo escribe el puente para el modelo que se entrena. En WAI la calidad va al final y al
    disparador lo sigue la etiqueta del personaje; las de Anima («score_7, safe») ahí no significan nada."""
    if not es_wai(o):
        return para_anima(texto)
    partes = [t.strip() for t in texto.split(",") if t.strip()]
    partes = [t for t in partes if t.lower().replace("_", " ") not in NO_VAN_EN_WAI and t.lower() != "score_7"]
    lugar = next((i + 1 for i, t in enumerate(partes) if t.lower() == o.disparador.lower()), min(1, len(partes)))
    presentes = {clave(t) for t in partes}
    partes[lugar:lugar] = [t for t in identidad(o) if clave(t) not in presentes]
    if calidad:
        partes += CALIDAD_WAI.split(", ")
    return para_anima(", ".join(partes))


def depurar(muestras):
    """Saca las imágenes rotas, repetidas o demasiado chicas, avisando cuáles."""
    from PIL import Image
    vistas, buenas = set(), []
    for imagen in muestras:
        try:
            datos = imagen.read_bytes()
            huella = hashlib.sha1(datos).hexdigest()
            with Image.open(imagen) as archivo:
                archivo.verify()
            with Image.open(imagen) as archivo:
                lado = min(archivo.size)
        except Exception:  # noqa: BLE001 — cualquier archivo ilegible se salta
            print(f"Salteada {imagen.name}: no se puede leer.", flush=True)
            continue
        if huella in vistas:
            print(f"Salteada {imagen.name}: repetida.", flush=True)
            continue
        # el diseño que pasó el usuario queda aunque sea angosto: una figura entera recortada (Sajuna, 170 × 588) se descartaba
        if lado < (LADO_MINIMO_USUARIO if del_usuario(imagen) else LADO_MINIMO):
            print(f"Salteada {imagen.name}: muy chica ({lado} px).", flush=True)
            continue
        vistas.add(huella)
        buenas.append(imagen)
    return buenas


def herramientas(o):
    """La carpeta de herramientas que armó el armado de datasets (etiquetador WD, detector de caras y sus
    librerías), con sus librerías al final de sys.path: el entrenador no instala nada."""
    candidatas = [Path(o.trabajo).resolve().parent.parent / "herramientas"]
    if os.environ.get("KIF_DATOS"):
        candidatas.append(Path(os.environ["KIF_DATOS"]) / "herramientas")
    if os.environ.get("LOCALAPPDATA"):
        candidatas.append(Path(os.environ["LOCALAPPDATA"]) / "Anime Studio Nuevo" / "herramientas")
    for carpeta in candidatas:
        modelo, tags = carpeta / "modelos" / "wd-vit-tagger-v3.onnx", carpeta / "modelos" / "wd-vit-tagger-v3.csv"
        if modelo.is_file() and tags.is_file():
            if str(carpeta / "lib") not in sys.path:
                sys.path.append(str(carpeta / "lib"))  # al final: nunca reemplaza una librería del motor
            return carpeta
    raise FileNotFoundError("falta el etiquetador WD")


def etiquetador_wd(o):
    """El etiquetador WD que bajó el armado de datasets, si ya está."""
    carpeta = herramientas(o)
    from video_dataset import Etiquetador
    return Etiquetador(carpeta / "modelos" / "wd-vit-tagger-v3.onnx", carpeta / "modelos" / "wd-vit-tagger-v3.csv")


def guardar_recorte(ruta, rgb):
    from PIL import Image
    imagen = Image.fromarray(rgb)
    if ruta.suffix.lower() in (".jpg", ".jpeg"):
        imagen.save(ruta, quality=95)
    else:
        imagen.save(ruta)


def abrir_segmentador(o):
    """El segmentador de personajes, o None si no está instalado."""
    try:
        import segmentar
        return segmentar.Segmentador(segmentar.carpeta_de(herramientas(o)))
    except Exception:  # noqa: BLE001 — sin él se trabaja con las imágenes enteras
        return None


def elector(o, muestras):
    """Función recortes → el índice del que es el personaje (CCIP contra lo oficial), o None si ninguno lo parece."""
    refs = [m for m in muestras if referencia(m) or del_anime(m)][:24]
    if not refs:
        return None
    try:
        import galeria_ccip
        import numpy as np
        from PIL import Image
        ccip = galeria_ccip.Ccip(galeria_ccip.carpeta_de(herramientas(o)))
        vr = np.concatenate([ccip.vectores([imagen_rgb(m) for m in refs[i:i + 12]]) for i in range(0, len(refs), 12)])

        def elegir(recortes):
            distancias = np.median((1 - ccip.vectores([Image.fromarray(r) for r in recortes]) @ vr.T) / 2, axis=1)
            mejor = int(np.argmin(distancias))
            return mejor if distancias[mejor] <= ccip.umbral else None
        return elegir
    except Exception:  # noqa: BLE001 — sin CCIP solo se separan las imágenes de una sola figura
        return None


def sobre_blanco(rgb, segmentador, elegir=None):
    """El personaje solo, sobre blanco y recortado a su figura, tenga el fondo que tenga (escenario, letras, marco). Con
    varias figuras, la que `elegir` reconoce como él. None si no se lo pudo separar."""
    import numpy as np
    import segmentar
    mascara = segmentador.mascara(rgb)
    datos = segmentar.analizar(mascara)
    if not datos["figuras"] or datos["figuras"] > 1 and elegir is None or not 0.02 <= datos["parte"] <= 0.9:
        return None
    firme = np.clip((mascara - 0.15) / 0.7, 0, 1)[..., None]   # el borde suave, sin arrastrar el velo del fondo
    limpia = (rgb * firme + 255 * (1 - firme)).round().astype(np.uint8)
    recortes = [segmentar.recortar(limpia, caja) for caja in datos["cajas"]]
    recortes = [r for r in recortes if min(r.shape[:2]) >= LADO_MINIMO // 2]
    if len(recortes) > 1:
        cual = elegir(recortes) if elegir else None
        return None if cual is None else recortes[cual]
    return recortes[0] if recortes else None


PARTE_SOMBRA = 0.18   # parte del contorno pintada con el mismo color plano y claro para tomarlo como sombra
LINEA_SOMBRA = 0.15   # con línea de contorno en más de esta parte de su borde ya es piel o ropa, no una sombra


def sin_sombra(rgb):
    """El arte oficial sobre blanco sin la sombra plana corrida detrás de la figura (lila en Alina Clover: la LoRA la
    dibujaba en cualquier fondo). Se reconoce porque toca el fondo sin línea de contorno: buena parte del borde de la
    figura es de un mismo color claro y parejo. Devuelve la imagen limpia, o None si no hay sombra."""
    import cv2
    import numpy as np
    parte, centro = plano(rgb)
    if parte < 0.9 or float(centro.min()) < 0.93:
        return None
    claro = (np.abs(rgb.astype(np.int16) - (centro * 255).round().astype(np.int16)).max(2) < 14).astype(np.uint8)
    _, zonas = cv2.connectedComponents(claro)
    orilla = np.unique(np.concatenate([zonas[0], zonas[-1], zonas[:, 0], zonas[:, -1]]))
    fondo = np.isin(zonas, orilla[orilla > 0])
    # el anillo a 3-4 píxeles del fondo: pasado el suavizado del borde
    lejos = cv2.distanceTransform((~fondo).astype(np.uint8), cv2.DIST_L2, 5)
    anillo = rgb[(lejos >= 3) & (lejos < 5)].astype(np.int16)
    if len(anillo) < 400:
        return None
    # lo más oscuro del borde al lado de cada píxel: la piel y la ropa clara tienen línea de contorno, la sombra no (sin
    # esto borraba las piernas de Alina Clover; medido: la sombra tiene línea en 0-1 % del borde, lo demás en 55 % o más)
    oscuro = cv2.erode(np.where((lejos > 0) & (lejos < 3), rgb.min(2), 255).astype(np.uint8), np.ones((5, 5), np.uint8))
    oscuro = oscuro[(lejos >= 3) & (lejos < 5)].astype(np.int16)
    q = anillo // 12
    codigo = q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2]
    valores, cuentas = np.unique(codigo, return_counts=True)
    for i in cuentas.argsort()[::-1][:8]:
        color = np.median(anillo[codigo == valores[i]], axis=0)
        cerca = np.abs(anillo - color).max(1) < 14
        if cerca.mean() >= PARTE_SOMBRA and color.min() >= 120 and np.abs(color - centro * 255).max() >= 20 \
                and (oscuro[cerca] < color.min() - 25).mean() < LINEA_SOMBRA:
            break
    else:
        return None
    igual = (np.abs(rgb.astype(np.int16) - color).max(2) < 22).astype(np.uint8)
    _, zonas = cv2.connectedComponents(igual)
    tocan = np.unique(zonas[(lejos > 0) & (lejos < 5) & (igual > 0)])
    sombra = np.isin(zonas, tocan[tocan > 0])
    # la que quedó encerrada (entre el brazo y el torso): el mismo color y pegada al blanco de un hueco, sin línea
    exacta = (np.abs(rgb.astype(np.int16) - color).max(2) < 12).astype(np.uint8)
    cantidad, zonas, datos, _ = cv2.connectedComponentsWithStats(exacta)
    hueco = cv2.dilate(claro, np.ones((5, 5), np.uint8)) > 0
    for z in range(1, cantidad):
        x, y, w, h, area = datos[z]
        if area < 30:
            continue
        zona = zonas[y:y + h, x:x + w] == z
        orilla = zona & (cv2.erode(np.pad(zona, 1).astype(np.uint8), np.ones((3, 3), np.uint8))[1:-1, 1:-1] == 0)
        if hueco[y:y + h, x:x + w][orilla].mean() > 0.2:
            sombra[y:y + h, x:x + w] |= zona
    # el borde suavizado entre la sombra y el fondo, sin comerse la línea de la figura
    borde = cv2.dilate(sombra.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool) & (rgb.min(2) > color.min() - 12)
    limpia = rgb.copy()
    cerca_blanco = cv2.distanceTransform((claro == 0).astype(np.uint8), cv2.DIST_L2, 5) < 4
    limpia[sombra | borde & ~fondo & ((lejos < 4) | cerca_blanco & cv2.dilate(sombra.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool))] = (centro * 255).round().astype(np.uint8)
    return limpia


SOBRA_FONDO = 0.3   # lo pintado fuera de la figura, en partes de la figura, para separarla en la imagen del usuario


def diseno_limpio(m, o, segmentador, caras):
    """La imagen del diseño sin lo que no es del personaje: letras, franjas o escenario de la que pasó el usuario (con
    una sola cara: las hojas ya vienen separadas en vistas) y la sombra plana del arte oficial. Pesan varias veces en el
    entrenamiento y la LoRA dibujaba esos restos sobre el blanco (Alina Clover, 22-12-2026). None si ya estaba limpia."""
    import numpy as np
    from PIL import Image
    rgb = np.array(imagen_rgb(m))
    nueva = None
    if del_usuario(m) and segmentador and len(caras.caras(rgb)) == 1:
        mascara = segmentador.mascara(rgb)
        dentro = max(1, int((mascara > 0.5).sum()))
        if (figura_de(rgb) & (mascara < 0.3)).sum() / dentro > SOBRA_FONDO:
            nueva = sobre_blanco(rgb, segmentador)
    sin = sin_sombra(rgb if nueva is None else nueva)
    nueva = nueva if sin is None else sin
    if nueva is None or min(nueva.shape[:2]) < LADO_MINIMO // 2:
        return None
    destino = Path(o.trabajo) / "figuras"
    destino.mkdir(parents=True, exist_ok=True)
    archivo = destino / f"{m.stem}-limpia.png"
    Image.fromarray(nueva).save(archivo)
    texto = m.with_suffix(".txt")
    if texto.is_file():
        etiquetas = [t.strip() for t in texto.read_text(encoding="utf-8-sig").replace(chr(10), ",").split(",")
                     if t.strip() and not es_texto(t) and not FONDO.search(t.strip().lower())]
        archivo.with_suffix(".txt").write_text(", ".join([*etiquetas, "simple_background", "white_background"]),
                                               encoding="utf-8")
    return archivo


def disenos_limpios(muestras, o):
    """Las muestras con las imágenes del diseño ya limpias (ver diseno_limpio)."""
    cambiadas = {}
    try:
        from identificar_imagen import CarasYolo
        segmentador, caras = abrir_segmentador(o), CarasYolo(herramientas(o) / "modelos" / "caras_yolo")
        for m in muestras:
            if m.stem.lower().startswith(("referencia-", "oficial-", "captura-oficial-")):
                nueva = diseno_limpio(m, o, segmentador, caras)
                if nueva:
                    cambiadas[m] = nueva
        del segmentador, caras
        gc.collect()
    except Exception as error:  # noqa: BLE001 — sin las herramientas quedan como están
        print(f"Sin limpiar el fondo de las imágenes del diseño: {error}", flush=True)
    if cambiadas:
        print(f"{len(cambiadas)} imágenes del diseño sin las letras, el fondo o la sombra de atrás: "
              f"{', '.join(m.name for m in cambiadas)}.", flush=True)
    return [cambiadas.get(m, m) for m in muestras]


def sin_texto(muestras, o):
    """Aparta las imágenes con texto, firma, marco o globo de diálogo. La LoRA aprende todo lo que se repite y la
    descripción no nombra: atado al disparador, el texto sale garabateado en todas las escenas y con Anima Turbo
    (CFG 1) el negativo no lo saca. Mira el .txt y la imagen con el etiquetador WD; si apartarlas deja el dataset
    por debajo de PISO_TEXTO, se quedan las de menos texto y su descripción lo nombra."""
    from video_dataset import TEXTO, UMBRAL_TEXTO, recortar_texto
    from capturas_oficiales import es_foto
    puntaje, encontradas, recortadas, limpias, fotos = {}, {}, 0, {}, []
    # las del usuario quedan como están: los copos y adornos de Snow Miku pasaban por «firma» y su imagen salía
    propias_usuario = [m for m in muestras if del_usuario(m)]
    todas, muestras = muestras, [m for m in muestras if not del_usuario(m)]
    for m in muestras:
        txt = m.with_suffix(".txt")
        texto = txt.read_text(encoding="utf-8-sig") if txt.is_file() else ""
        propias = [t.strip().replace(" ", "_") for t in texto.replace(chr(10), ",").split(",") if es_texto(t)]
        encontradas[m] = dict.fromkeys(propias)
        puntaje[m] = 1.0 if propias else 0.0
    try:
        import numpy as np
        from PIL import Image
        wd = etiquetador_wd(o)
        segmentador = abrir_segmentador(o)
        elegir = elector(o, todas) if segmentador else None
        destino = Path(o.trabajo) / "figuras"
        for m in muestras:
            with Image.open(m) as archivo:
                rgb = np.asarray(archivo.convert("RGB"))
            if es_foto(wd, rgb):
                fotos.append(m)   # cosplay: enseña la cara de una persona, no la del dibujo
                continue
            probs = wd.probabilidades(rgb)
            for i in wd.de_texto:
                if wd.categorias[i] == 0 and probs[i] >= UMBRAL_TEXTO:
                    encontradas[m][wd.nombres[i]] = None
                    puntaje[m] = max(puntaje[m], float(probs[i]))
            # una firma, un usuario o un marco en el borde: se recorta la imagen en vez de apartarla
            recorte = recortar_texto(wd, rgb, list(encontradas[m]), 384) if encontradas[m] else None
            if recorte is not None:
                guardar_recorte(m, recorte)
                texto = m.with_suffix(".txt")
                if texto.is_file():
                    etiquetas = [t for t in texto.read_text(encoding="utf-8-sig").split(",")
                                 if t.strip() and not es_texto(t)]
                    texto.write_text(",".join(etiquetas).strip(), encoding="utf-8")
                encontradas[m], puntaje[m] = {}, 0.0
                recortadas += 1
            # el arte oficial, siempre solo el personaje; las capturas y el fan art guardan su lugar de fondo, que evita que
            # la LoRA imponga el blanco en todas las escenas
            oficial = m.stem.lower().startswith("oficial-") and plano(np.asarray(imagen_rgb(m)))[0] < LISO
            if (encontradas[m] or oficial) and segmentador:
                # las letras o el marco están detrás: se separa al personaje. El arte oficial de Lululee Ashford tiene su
                # nombre de fondo y quedaba afuera (21-12-2026). Si el texto está sobre la figura, sigue saliendo
                sola = sobre_blanco(np.asarray(imagen_rgb(m)), segmentador, elegir)
                if sola is None:
                    continue
                probs = wd.probabilidades(np.ascontiguousarray(sola))
                if any(wd.categorias[i] == 0 and probs[i] >= UMBRAL_TEXTO for i in wd.de_texto):
                    continue
                destino.mkdir(parents=True, exist_ok=True)
                nueva = destino / f"{m.stem}-sola.png"
                Image.fromarray(sola).save(nueva)
                texto = m.with_suffix(".txt")
                if texto.is_file():
                    etiquetas = [t.strip() for t in texto.read_text(encoding="utf-8-sig").replace(chr(10), ",").split(",")
                                 if t.strip() and not es_texto(t) and not FONDO.search(t.strip().lower())
                                 and not VARIAS_PERSONAS.match(clave(t))]
                    nueva.with_suffix(".txt").write_text(", ".join([*etiquetas, "simple_background", "white_background"]),
                                                         encoding="utf-8")
                limpias[m], puntaje[m] = nueva, 0.0
        if limpias:
            print(f"{len(limpias)} imágenes con letras, marco o escenario: separado el personaje, sin el fondo.", flush=True)
        if recortadas:
            print(f"{recortadas} imágenes con firma o marco en el borde: recortadas para usarlas.", flush=True)
        del wd, segmentador, elegir
        gc.collect()
    except Exception as error:  # noqa: BLE001 — sin el etiquetador se filtra solo por las descripciones
        print(f"Sin el etiquetador WD ({error}): las imágenes con texto se buscan solo en las descripciones.",
              flush=True)
    if fotos:
        print(f"Fotos de personas, no dibujos, fuera del entrenamiento: {', '.join(m.name for m in fotos)}.", flush=True)
        todas, muestras = [m for m in todas if m not in fotos], [m for m in muestras if m not in fotos]
    sucias = sorted((m for m in muestras if puntaje[m] > 0), key=lambda m: -puntaje[m])
    piso = max(0, min(len(todas), max(MINIMO, PISO_TEXTO)) - len(propias_usuario))
    sobran = max(0, len(muestras) - piso)
    fuera = set(sucias[:sobran])
    for m in sucias[:sobran]:
        print(f"Salteada {m.name}: con texto, firma o marco ({', '.join(list(encontradas[m])[:3])}).", flush=True)
    for m in sucias[sobran:]:
        CON_TEXTO[m] = [t for t in encontradas[m] if TEXTO.match(t)]
        print(f"{m.name} tiene texto ({', '.join(CON_TEXTO[m][:3])}) y queda para llegar al mínimo: "
              "su descripción lo nombra para que la LoRA no lo aprenda.", flush=True)
    if fuera:
        print(f"{len(fuera)} imágenes con texto o marco fuera del entrenamiento.", flush=True)
    return [limpias.get(m, m) for m in todas if m not in fuera]


DEGRADADAS = set()   # «oficial-*» de otro medio en un dataset con referencias del anime (ver jerarquia)
PESO_REF = {"valor": PESO_REFERENCIA}
COLOR_OJOS = {"valor": ""}   # el del anime: reemplaza en las descripciones los colores de ojos del fan art


def del_usuario(imagen):
    """Imagen que pasó el usuario como diseño: es la verdad, ningún filtro la aparta ni la recorta."""
    return imagen.stem.lower().startswith("referencia-")


def referencia(imagen):
    return imagen.stem.lower().startswith(("referencia-", "oficial-")) and imagen not in DEGRADADAS


def del_anime(imagen):
    return imagen.stem.lower().startswith(DEL_ANIME)


def jerarquia(muestras, o):
    """Lo del anime manda sobre lo oficial de otro medio, y eso sobre el fan art. Con referencias del anime, el resto
    de lo «oficial-» deja de pesar ×3. Después, el peso de las referencias sube si son pocas frente al fan art, y el
    color de ojos de las referencias del anime pasa a todas las descripciones."""
    DEGRADADAS.clear()
    muestras = sin_cabezones(otra_temporada(muestras, o), o)
    anime = [m for m in muestras if del_anime(m)]
    # Con un video, lo oficial no se degrada: el video y las fichas oficiales mandan juntos (18-12-2026). Solo las
    # capturas del anime de la web oficial o los fotogramas del anime pasan por encima del arte de otro medio.
    solo_video = bool(anime) and all(m.stem.lower().startswith("video-") for m in anime)
    if anime and not solo_video:
        DEGRADADAS.update(m for m in muestras if referencia(m) and not del_anime(m))
        if DEGRADADAS:
            nota = (f"{len(anime)} referencias del anime: {len(DEGRADADAS)} imágenes oficiales de otro medio (novela, "
                    "manga) entran como fan art, para que manden el diseño y los colores del anime.")
            o.notas.append(nota)
            print(nota, flush=True)
    muestras = fan_art_parecido(muestras, o)
    refs = [m for m in muestras if referencia(m)]
    otras = sum(1 for m in muestras if not fiel(m))
    PESO_REF["valor"] = PESO_REFERENCIA
    if refs and otras:
        PESO_REF["valor"] = max(PESO_REFERENCIA, min(AJUSTE["peso_maximo"], math.ceil(
            PARTE_REFERENCIAS * otras / ((1 - PARTE_REFERENCIAS) * len(refs)))))
        if PESO_REF["valor"] > PESO_REFERENCIA:
            print(f"Pocas referencias ({len(refs)}) frente a {otras} de fan art: pesan ×{PESO_REF['valor']}.", flush=True)
    COLOR_OJOS["valor"] = ""
    fuentes = anime or refs
    colores = Counter()
    for m in fuentes:
        texto = m.with_suffix(".txt").read_text(encoding="utf-8-sig") if m.with_suffix(".txt").is_file() else ""
        propios = {clave(t) for t in texto.split(",") if clave(t).endswith("_eyes") and color_de(clave(t))}
        if any("heterochromia" in clave(t) for t in texto.split(",")):
            return muestras
        colores.update(propios)
    if colores:
        color, n = colores.most_common(1)[0]
        if n >= min(2, len(fuentes)) and n * 2 >= len(fuentes):
            COLOR_OJOS["valor"] = color
            print(f"Color de ojos del diseño original: {color} (en {n} de {len(fuentes)} referencias).", flush=True)
    return muestras


def imagen_rgb(ruta):
    from PIL import Image
    with Image.open(ruta) as archivo:
        img = archivo.convert("RGBA")
    fondo = Image.new("RGB", img.size, "white")
    fondo.paste(img, mask=img.getchannel("A"))
    return fondo


# Segmentación del personaje (entrenador/segmentar.py, anime-seg): una figura por imagen ------------------------
PARTE_MINIMA = 0.03     # el personaje ocupa menos del 3 % de la imagen: no enseña nada (salvo las referencias)
VARIAS_PERSONAS = re.compile(r"^(?:[2-6]girls|[2-6]boys|multiple_girls|multiple_boys|1boy|group|crowd|male_focus|"
                             r"yuri|yaoi|hetero|holding_hands|hug|couple)$")


def una_figura(muestras, o):
    """Cada imagen con una sola figura, la del personaje. El segmentador separa las figuras del fondo; si hay otra
    persona, cada figura se recorta y CCIP elige la del personaje contra todas las referencias (las del anime o el
    video y las oficiales); el recorte reemplaza a la imagen y conserva su nombre, así sigue pesando como
    referencia, captura o fan art. Si ninguna figura se parece lo bastante, la imagen sale. Las figuras diminutas
    salen salvo que sean referencias. Sin el modelo, todo sigue como estaba."""
    candidatas = [m for m in muestras if not m.stem.lower().startswith(("cara-", "busto-", "medio-", "detalle-"))
                  and not del_usuario(m)]
    if not candidatas:
        return muestras
    try:
        import numpy as np
        import segmentar
        from PIL import Image
        segmentador = segmentar.Segmentador(segmentar.carpeta_de(herramientas(o)))
    except Exception as error:  # noqa: BLE001 — sin el segmentador se entrena como antes
        print(f"Sin el segmentador de personajes ({error}): las imágenes con varias personas no se recortan.", flush=True)
        return muestras
    ccip, vectores_ref = None, None
    refs = [m for m in muestras if del_anime(m)] + [m for m in muestras if referencia(m) and not del_anime(m)]
    try:
        import galeria_ccip
        ccip = galeria_ccip.Ccip(galeria_ccip.carpeta_de(herramientas(o)))
        if refs:
            vectores_ref = np.concatenate([ccip.vectores([imagen_rgb(m) for m in refs[i:i + 16]])
                                           for i in range(0, len(refs), 16)])
    except Exception:  # noqa: BLE001
        ccip = None
    destino = Path(o.trabajo) / "figuras"
    destino.mkdir(parents=True, exist_ok=True)
    reemplazos, fuera, recortadas = {}, set(), 0
    for numero, imagen in enumerate(candidatas, 1):
        fase("preparar", numero / len(candidatas), f"Separando al personaje del fondo ({numero} de {len(candidatas)})")
        try:
            rgb = np.array(imagen_rgb(imagen))
            datos = segmentar.analizar(segmentador.mascara(rgb))
        except Exception:  # noqa: BLE001 — una imagen rara no frena el entrenamiento
            continue
        if datos["figuras"] == 0 or datos["parte"] < PARTE_MINIMA:
            if not referencia(imagen):
                fuera.add(imagen)
            continue
        if datos["figuras"] < 2:
            continue
        recortes = [segmentar.recortar(rgb, caja) for caja in datos["cajas"]]
        recortes = [r for r in recortes if min(r.shape[:2]) >= LADO_MINIMO // 2]
        if not recortes or ccip is None or vectores_ref is None:
            if not referencia(imagen):
                fuera.add(imagen)   # no se puede saber cuál es: mejor sin ella que con otra persona pegada
            continue
        vr = ccip.vectores([Image.fromarray(r) for r in recortes])
        distancias = ((1 - vr @ vectores_ref.T) / 2).min(axis=1)
        mejor = int(np.argmin(distancias))
        if distancias[mejor] > max(AJUSTE["parecido"], ccip.umbral if referencia(imagen) else 0):
            fuera.add(imagen)
            continue
        recorte = destino / f"{imagen.stem}-figura.png"
        Image.fromarray(recortes[mejor]).save(recorte)
        texto = descripcion(imagen, o.disparador, o.base_texto)
        partes = [t.strip() for t in texto.split(",") if t.strip() and not VARIAS_PERSONAS.match(clave(t))]
        if "solo" not in partes:
            partes.insert(min(1, len(partes)), "solo")
        recorte.with_suffix(".txt").write_text(", ".join(partes), encoding="utf-8")
        reemplazos[imagen] = recorte
        recortadas += 1
    if recortadas or fuera:
        nota = (f"Segmentador: {recortadas} imágenes con otra persona recortadas a la figura del personaje (CCIP contra "
                f"el anime/video y lo oficial) y {len(fuera)} fuera (otra persona sin poder separarla, o figura diminuta).")
        o.notas.append(nota)
        print(nota, flush=True)
    return [reemplazos.get(m, m) for m in muestras if m not in fuera]


CABEZON = 4.5   # alto del cuerpo en caras: el dibujo cabezón de Vignette medía 3,2 y ningún otro bajaba de 4,9 (26-12-2026)
CABEZONES = {"chibi", "super_deformed", "big_head", "chibi_only", "mini_person", "minigirl"}


def sin_cabezones(muestras, o, caras=None):
    """Saca los dibujos de cabeza grande y cuerpo chico (pedido del 26-12-2026): le achican el cuerpo a la LoRA. Por su
    etiqueta y, de cuerpo entero y parado, midiendo el alto en caras. Lo que pasó el usuario queda siempre."""
    import numpy as np
    fuera, medir = set(), []
    for m in dict.fromkeys(muestras):
        archivo = m.with_suffix(".txt")
        if del_usuario(m) or not archivo.is_file():
            continue
        tiene = {clave(t) for t in archivo.read_text(encoding="utf-8-sig").replace("\n", ",").split(",")}
        if tiene & CABEZONES:
            fuera.add(m)
        elif {"full_body", "standing"} <= tiene and not tiene & {"multiple_views", "from_above", "2girls"}:
            medir.append(m)
    try:
        if medir and caras is None:
            carpeta = herramientas(o)   # primero esto: suma sus librerías
            from identificar_imagen import CarasYolo
            caras = CarasYolo(carpeta / "modelos" / "caras_yolo")
        for m in medir:
            pixeles = np.array(imagen_rgb(m))
            filas, cara = np.flatnonzero(figura_de(pixeles).any(1)), caja_cara(pixeles, caras)
            if cara and len(filas) and (filas[-1] - filas[0]) / cara[2] < CABEZON:
                fuera.add(m)
    except Exception as error:  # noqa: BLE001 — sin el detector quedan fuera solo los que lo dicen en su etiqueta
        print(f"Sin medir las proporciones de los dibujos: {error}", flush=True)
    if not fuera or len(fuera) * 2 > len(set(muestras)):   # si son la mayoría, el personaje es así
        return muestras
    nota = f"Fuera {len(fuera)} dibujos de cabeza grande y cuerpo chico: {', '.join(sorted(m.name for m in fuera))}."
    o.notas.append(nota)
    print(nota, flush=True)
    return [m for m in muestras if m not in fuera]


MINIMO_DE_FICHA = 5
OTRO_PERSONAJE = 0.178   # el límite de CCIP entre «el mismo personaje» y «otro»


def retrato_de_ficha(o):
    """El retrato de la ficha que se reentrena, si es lo único que dice cómo es el personaje; si no, None."""
    ruta = Path(str(getattr(o, "retrato_ficha", "") or "-"))
    return ruta if ruta.is_file() else None


def fan_art_parecido(muestras, o):
    """Saca el fan art que no es casi igual al diseño original: cada imagen que no es del anime ni oficial se compara
    con CCIP contra las referencias (las del anime si hay) y queda solo si está a menos de PARECIDO_FAN_ART de alguna.
    Sin referencias, se compara contra las tres imágenes más típicas del propio dataset. Lo de otro medio (novela,
    manga) también pasa por acá. Sin el modelo CCIP, todo sigue como estaba."""
    fan = [m for m in muestras if not fiel(m)]
    if not fan:
        return muestras
    # contra todo el diseño fiel junto: el anime o el video y lo oficial que no quedó degradado
    refs = list(dict.fromkeys([m for m in muestras if del_anime(m)] + [m for m in muestras if referencia(m)])) \
        or [m for m in muestras if fiel(m)]
    try:
        import galeria_ccip
        import numpy as np
        ccip = galeria_ccip.Ccip(galeria_ccip.carpeta_de(herramientas(o)))
        vf = np.concatenate([ccip.vectores([imagen_rgb(m) for m in fan[i:i + 16]]) for i in range(0, len(fan), 16)])
        de_ficha = None if refs else retrato_de_ficha(o)
        if refs:
            vr = ccip.vectores([imagen_rgb(m) for m in refs])
        elif de_ficha:   # sin nada oficial, el diseño es el de la ficha; es un dibujo de otra mano: límite de CCIP
            vr = ccip.vectores([imagen_rgb(de_ficha)])
        else:
            if len(fan) < 4:
                return muestras
            entre = (1 - vf @ vf.T) / 2
            vr = vf[np.argsort(np.median(entre, axis=1))[:3]]
        distancia = ((1 - vf @ vr.T) / 2).min(axis=1)
    except Exception as error:  # noqa: BLE001 — sin CCIP no se juzga el parecido
        print(f"Sin el reconocedor CCIP ({error}): el fan art no se filtra por parecido.", flush=True)
        return muestras
    tope = OTRO_PERSONAJE if de_ficha else AJUSTE["parecido"]
    fuera = {m for m, d in zip(fan, distancia) if d > tope}
    if de_ficha and len(fan) - len(fuera) < MINIMO_DE_FICHA:
        raise ValueError(f"Solo {len(fan) - len(fuera)} de {len(fan)} imágenes se parecen al personaje de la ficha: el resto es de otro. "
                         "Su LoRA y su ficha quedan como estaban. Pasá imágenes suyas en «Imágenes del diseño».")
    if fuera:
        nota = (f"Fan art: quedan {len(fan) - len(fuera)} de {len(fan)}, los casi iguales al diseño original "
                f"(distancia CCIP ≤ {tope} a {'las referencias' if refs else 'la ficha' if de_ficha else 'lo más típico del dataset'}).")
        o.notas.append(nota)
        print(nota, flush=True)
    return [m for m in muestras if m not in fuera]


def medidor_parecido(o):
    """Función imagen → distancia CCIP media al diseño oficial, o None sin referencias o sin modelo. El dibujo plano del
    anime tiene menos «nitidez» sin estar quemado: Azuma Yachiho quedó a 0,40 por eso (21-12-2026), y a 0,80 se
    parecía mucho más."""
    refs = [m for m in dict.fromkeys([*getattr(o, "referencias_fieles", []), *getattr(o, "referencias_oficiales", [])])
            if m.is_file()][:12]
    if not refs:
        return None
    try:
        import galeria_ccip
        from PIL import Image
        ccip = galeria_ccip.Ccip(galeria_ccip.carpeta_de(herramientas(o)))
        vr = ccip.vectores([imagen_rgb(m) for m in refs])
        return lambda pixeles: float(((1 - ccip.vectores([Image.fromarray(pixeles)]) @ vr.T) / 2).mean())
    except Exception as error:  # noqa: BLE001 — sin CCIP decide solo el trazo
        print(f"Sin el reconocedor CCIP ({error}): la fuerza se calibra solo por el trazo.", flush=True)
        return None


def fidelidad(o, trabajo):
    """Qué tan cerca del diseño original salió la LoRA: la menor distancia CCIP entre la muestra o el retrato y las
    referencias. Con un video y además imágenes oficiales (18-12-2026: «que trabaje con las dos cosas»), tiene que
    parecerse a las dos: cuenta la peor de las dos distancias. None si no hay referencias, imágenes o modelo."""
    refs = getattr(o, "referencias_fieles", [])
    oficiales = [m for m in getattr(o, "referencias_oficiales", []) if m not in refs]
    hechas = [trabajo / n for n in ("muestra.png", "retrato.png") if (trabajo / n).is_file()]
    if not refs or not hechas:
        return None
    try:
        import galeria_ccip
        import numpy as np
        ccip = galeria_ccip.Ccip(galeria_ccip.carpeta_de(herramientas(o)))
        vm = ccip.vectores([imagen_rgb(m) for m in hechas])
        distancias = []
        for grupo in (refs, oficiales):
            grupo = [m for m in grupo if m.is_file()]
            if grupo:
                vr = np.concatenate([ccip.vectores([imagen_rgb(m) for m in grupo[i:i + 16]])
                                     for i in range(0, len(grupo), 16)])
                distancias.append(float(((1 - vm @ vr.T) / 2).min()))
        if len(distancias) == 2:
            print(f"Fidelidad CCIP: {distancias[0]:.3f} con el anime / video y {distancias[1]:.3f} con lo oficial.",
                  flush=True)
        return round(max(distancias), 3)
    except Exception as error:  # noqa: BLE001 — sin CCIP no hay autocontrol
        print(f"Sin el reconocedor CCIP ({error}): no se mide la fidelidad.", flush=True)
        return None


ROPA_GENERICA = {"school_uniform", "uniform", "serafuku", "shirt", "skirt", "jacket", "long_sleeves", "short_sleeves"}
COBERTURA_ROPA = 0.6   # parte de las prendas del diseño que la muestra tiene que mostrar


def cobertura_ropa(o, trabajo):
    """Qué parte de la ropa del diseño original muestra la muestra (etiquetador WD). CCIP reconoce al personaje pero
    no el traje: Horikita salió con el uniforme de verano y otra pollera y CCIP la daba por fiel (0,088)."""
    o.faltan = []
    pedidas = [t for t in getattr(o, "ropa_oficial", []) if t not in ROPA_GENERICA]
    muestra = trabajo / "muestra.png"
    if len(pedidas) < 2 or not muestra.is_file():
        return None
    try:
        import numpy as np
        from PIL import Image
        wd = etiquetador_wd(o)
        with Image.open(muestra) as archivo:
            pixeles = np.array(archivo.convert("RGB"))
        generales, _ = wd(pixeles)
        vistas = {clave(t) for t in generales}
        if any(ADORNO.search(clave(t)) for t in pedidas):   # de cerca, igual que en el diseño
            from identificar_imagen import CarasYolo
            cerca = adornos_en(pixeles, wd, CarasYolo(herramientas(o) / "modelos" / "caras_yolo"))
            vistas |= {t for t, (mejor, _) in cerca.items() if mejor >= PISO_ADORNO_MUESTRA}
        del wd
        gc.collect()
    except Exception as error:  # noqa: BLE001
        print(f"Sin el etiquetador WD ({error}): no se mide la ropa.", flush=True)
        return None
    o.paleta = paleta_ropa(pedidas, {clave(t): p for t, p in generales.items()})
    # las prendas del diseño que la muestra no trae (ni en otro color, eso lo arregla la paleta): van reforzadas
    # Solo lo que entra en el encuadre: a Alina Clover, con la muestra de medio cuerpo, le «faltaban» los zapatos y las
    # medias, y con eso no quedaba lugar para el broche, que faltaba de verdad (22-12-2026). Los adornos van primero.
    fuera = None if "full_body" in vistas else ABAJO if vistas & {"upper_body", "portrait"} else PIES
    o.faltan = sorted((t for t in pedidas if clave(t) not in vistas and t not in o.paleta["reforzar"]
                       and not (fuera and (fuera.search(clave(t)) or grupo_ropa(t) == "calzado"))),
                      key=lambda t: not ADORNO.search(clave(t)))[:REFUERZOS_ROPA]
    if o.paleta["reforzar"]:
        print("Paleta de la muestra contra el diseño: " + ", ".join(
            f"{a} salió {b}" for a, b in zip(o.paleta["reforzar"], o.paleta["negar"])) + ".", flush=True)
    return round(sum(1 for t in pedidas if clave(t) in vistas) / len(pedidas), 2)


TRAMOS_FIGURA, PUNTOS_TRAMO = 10, 1500
# Lululee Ashford (21-12-2026): con el traje bien, de 4,1 a 6,1; con otro abrigo, de 6,6 a 11,7
TRAJE_FIEL = 6.2


def firma_traje(pixeles):
    """La paleta del diseño de la cabeza a los pies: los colores (Lab) de cada tramo de la figura, resumidos en cuantiles
    sobre direcciones fijas. No depende de la pose ni de etiquetas. None si no es un cuerpo entero sobre fondo liso."""
    import numpy as np
    figura = figura_de(pixeles)
    filas = np.flatnonzero(figura.sum(1) > max(2, pixeles.shape[1] * 0.01))
    if len(filas) < 300 or not 0.05 < figura.mean() < 0.65:
        return None
    lineal = pixeles.astype(np.float32) / 255
    lineal = np.where(lineal > 0.04045, ((lineal + 0.055) / 1.055) ** 2.4, lineal / 12.92)
    xyz = lineal @ np.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]], np.float32)
    xyz = np.cbrt(np.maximum(xyz / np.array([0.9505, 1.0, 1.089], np.float32), 0.0089))
    lab = np.stack([116 * xyz[..., 1] - 16, 500 * (xyz[..., 0] - xyz[..., 1]), 200 * (xyz[..., 1] - xyz[..., 2])], -1)
    azar = np.random.default_rng(7)
    rumbos = azar.normal(size=(3, 16))
    rumbos /= np.linalg.norm(rumbos, axis=0)
    cortes = np.linspace(filas[0], filas[-1] + 1, TRAMOS_FIGURA + 1).astype(int)
    firma = []
    for a, b in zip(cortes, cortes[1:]):
        puntos = lab[a:b][figura[a:b]]
        if len(puntos) < 30:
            return None
        puntos = puntos[azar.integers(0, len(puntos), PUNTOS_TRAMO)]
        firma.append(np.quantile(puntos @ rumbos, np.linspace(0.03, 0.97, 24), axis=0))
    return np.stack(firma)


DETALLES_FIEL = 0.9       # de 0 a 1; el mismo personaje: 0,94 o más con su diseño, 0,89 o menos con otra ropa
ROPA_ENTERA = 0.95        # con todas las prendas en su color, un traje corrido es la luz de la escena
FIDELIDAD_ALTA, TRAJE_CASI_FIEL = 0.05, 8.0   # con esto y lo demás bien, no hace falta el segundo intento
PROPORCION_FIEL = 0.15    # cuánto puede cambiar el alto del cuerpo medido en caras


class MedidorDiseno:
    """Compara una imagen de cuerpo entero con el arte oficial en lo que CCIP (la cara) no ve, todo local:
    los colores del traje por tramos, los detalles (lo que el etiquetador ve en la cabeza, el torso, las piernas y el
    conjunto) y las proporciones (alto del cuerpo en caras). Vale para cualquier personaje con una imagen oficial de
    cuerpo entero sobre fondo liso."""

    def __init__(self, o):
        import numpy as np
        from identificar_imagen import CarasYolo
        self.wd = etiquetador_wd(o)
        self.caras = CarasYolo(herramientas(o) / "modelos" / "caras_yolo")
        self.segmentador = abrir_segmentador(o)
        color = re.compile("^(" + "|".join(COLORES_ROPA) + ")_")
        self.utiles = [i for i, (n, c) in enumerate(zip(self.wd.nombres, self.wd.categorias)) if c == 0
                       and "background" not in n and (es_prenda(n) or RASGO.search(n) or color.match(n))]
        self.oficiales = []
        for m in dict.fromkeys(getattr(o, "referencias_oficiales", [])):
            archivo = m.with_suffix(".txt")
            texto = archivo.read_text(encoding="utf-8-sig") if archivo.is_file() else ""
            tiene = {clave(t) for t in texto.split(",")}
            if "full_body" not in tiene or tiene & {"from_behind", "multiple_views", "2girls", "sitting", "chibi"}:
                continue
            medida = self.medir(np.array(imagen_rgb(m)))
            if medida:
                self.oficiales.append(medida)
            if len(self.oficiales) == 4:
                break

    def medir(self, pixeles):
        import numpy as np
        firma = None
        if self.segmentador:   # siempre solo el personaje: las letras del fondo contaban como parte del traje
            sola = sobre_blanco(pixeles, self.segmentador)
            if sola is not None and max(sola.shape[:2]) < 900:
                import cv2
                escala = 900 / max(sola.shape[:2])
                sola = cv2.resize(sola, None, fx=escala, fy=escala, interpolation=cv2.INTER_CUBIC)
            if sola is not None:
                pixeles, firma = sola, firma_traje(sola)
        firma = firma_traje(pixeles) if firma is None else firma
        if firma is None:
            return None
        figura = figura_de(pixeles)
        filas, columnas = np.flatnonzero(figura.any(1)), np.flatnonzero(figura.any(0))
        recorte = pixeles[filas[0]:filas[-1] + 1, columnas[0]:columnas[-1] + 1]
        alto = len(recorte)
        partes = (recorte, recorte[:int(alto * .35)], recorte[int(alto * .2):int(alto * .7)], recorte[alto // 2:])
        vistas = [np.sqrt(self.wd.probabilidades(np.ascontiguousarray(q))[self.utiles]) for q in partes]
        cara = caja_cara(pixeles, self.caras)
        return firma, [v / max(1e-6, float(np.linalg.norm(v))) for v in vistas], alto / cara[2] if cara else None

    def __call__(self, pixeles):
        """{"traje", "detalles", "proporcion", "puntaje"} contra la oficial más parecida, o None. Puntaje: menor, mejor."""
        import numpy as np
        suya = self.medir(pixeles) if self.oficiales else None
        if suya is None:
            return None
        hechas = []
        for firma, vistas, cuerpo in self.oficiales:
            traje = float(np.abs(firma - suya[0]).mean())
            detalles = float(np.mean([a @ b for a, b in zip(vistas, suya[1])]))
            proporcion = suya[2] / cuerpo - 1 if cuerpo and suya[2] else None
            hechas.append({"traje": round(traje, 1), "detalles": round(detalles, 3),
                           "proporcion": None if proporcion is None else round(proporcion, 2),
                           "puntaje": round(0.02 * traje + 2 * (1 - detalles) + 0.3 * abs(proporcion or 0), 3)})
        return min(hechas, key=lambda h: h["puntaje"])


def medidor_diseno(o):
    """Un MedidorDiseno con al menos una imagen oficial, o None: sin él deciden las otras medidas."""
    try:
        medidor = MedidorDiseno(o)
        return medidor if medidor.oficiales else None
    except Exception as error:  # noqa: BLE001 — es una medida más
        print(f"Sin comparar traje, detalles y proporciones: {error}", flush=True)
        return None


def diseno_muestra(o, trabajo):
    import numpy as np
    muestra = trabajo / "muestra.png"
    medidor = medidor_diseno(o) if muestra.is_file() else None
    try:
        hecho = medidor(np.array(imagen_rgb(muestra))) if medidor else None
    except Exception as error:  # noqa: BLE001
        print(f"Sin comparar traje, detalles y proporciones: {error}", flush=True)
        hecho = None
    del medidor
    gc.collect()
    return hecho


def en_palabras(diseno):
    return (f"detalles {diseno['detalles']:.0%} (fiel desde {DETALLES_FIEL:.0%}), colores a {diseno['traje']} "
            f"(fiel hasta {TRAJE_FIEL})" + (f", proporciones {diseno['proporcion']:+.0%}"
                                            if diseno["proporcion"] is not None else ""))


PRENDA_COLOR = re.compile(r"^(black|white|red|blue|green|yellow|orange|pink|purple|brown|grey|gray|aqua|navy|beige)_"
                          r"(jacket|blazer|skirt|bow|bowtie|ribbon|neckerchief|necktie|footwear|shirt|dress|vest|"
                          r"cardigan|coat|thighhighs|kneehighs|socks|pantyhose|headwear|hairband|gloves)$")
PALETA_VISTA = 0.35


def paleta_ropa(pedidas, generales):
    """La paleta de la muestra contra la del diseño (Horikita, 12-12-2026: la chaqueta roja salía bordó y morada).
    Cada prenda de color del diseño que la muestra no tiene y muestra en otro color: {"reforzar": [del diseño],
    "negar": [la que salió]}; la ficha suma la del diseño con peso y la otra al negativo de ropa."""
    reforzar, negar = [], []
    for pedida in pedidas:
        m = PRENDA_COLOR.match(pedida)
        if not m or generales.get(pedida, 0) >= PALETA_VISTA:
            continue
        otras = {t: p for t, p in generales.items() if p >= PALETA_VISTA and PRENDA_COLOR.match(t)
                 and PRENDA_COLOR.match(t).group(2) == m.group(2) and t != pedida
                 and t not in pedidas}   # el diseño puede llevar los dos: moño rosa y moños blancos
        if otras:
            reforzar.append(pedida)
            negar.append(max(otras, key=otras.get))
    return {"reforzar": reforzar, "negar": negar}


def puntaje_fiel(distancia, ropa, diseno=None):
    """Menor es mejor: la distancia CCIP, lo que falta de la ropa y lo que se aparta del diseño (MedidorDiseno)."""
    return distancia + (0.15 * (1 - ropa) if ropa is not None else 0) + (diseno["puntaje"] if diseno else 0)


def alcanza(o, distancia, ropa, diseno):
    """¿La LoRA quedó fiel? Con el diseño medido manda él: WD contaba como acierto el moño y el abrigo de otro color, y
    daba el 43 % a un traje calcado (Lululee Ashford, 21-12-2026)."""
    if distancia > FIDELIDAD:
        return False
    if diseno:
        return (diseno["detalles"] >= DETALLES_FIEL and diseno["traje"] <= TRAJE_FIEL
                and abs(diseno["proporcion"] or 0) <= PROPORCION_FIEL)
    return ropa is None or ropa >= COBERTURA_ROPA or es_wai(o) and distancia <= FIEL_DE_SOBRA


def muestra_y_retrato(o, trabajo, resultado):
    o.refuerzo = []
    try:
        resultado["fuerza"], resultado["calibracion"] = generar_muestra(o, trabajo / "muestra.png")
        resultado["muestra"] = "muestra.png"
        resultado["prompt_muestra"] = para_modelo(o, prompt_muestra(o), True) if es_wai(o) else prompt_muestra(o)
        if (trabajo / "retrato.png").is_file():
            resultado["retrato"] = "retrato.png"
            resultado["prompt_retrato"] = prompt_retrato(o)
        if getattr(o, "fuerza_cambios", None):
            resultado["fuerza_cambios"] = o.fuerza_cambios
        if getattr(o, "calibracion_fuga", None):
            resultado["fuga_traje"] = o.calibracion_fuga
        resultado["pruebas"] = sorted(p.name for p in trabajo.glob("prueba-*.png"))
        if o.refuerzo:
            import revision
            resultado["rasgos"] = revision.con_peso(resultado["rasgos"], o.refuerzo)
            resultado["rasgos_reforzados"] = o.refuerzo
    except Exception:  # noqa: BLE001 — la LoRA ya está guardada; la muestra es un extra
        logging.exception("No se pudo generar la muestra")
        o.notas.append("No se pudo generar la imagen de muestra.")


def completar(o, resultado):
    resultado["etiquetas"] = o.etiquetas
    resultado["rasgos"], resultado["ropa"] = rasgos_y_ropa(o.etiquetas)
    resultado["rasgos"] = con_refuerzo(resultado["rasgos"])
    resultado["negativo"] = ", ".join(t for t in [negativo_cuerpo(o.etiquetas), *getattr(o, "negativo_extra", [])] if t)
    resultado["ropa_negativo"] = getattr(o, "ropa_negativo", [])
    resultado["expresion"] = getattr(o, "expresion", EXPRESION_POR_DEFECTO)


REFUERZOS_ROPA = 4      # cuántas prendas faltantes se refuerzan como mucho
PESO_FALTANTE = 1.2     # con Anima Turbo (cfg 1) el negativo no actúa: lo que falta se pide más fuerte en el positivo


# Accesorios que se reconocen solos: el arte oficial los tiene o no los tiene. Las prendas grandes no van: el etiquetador
# llama «skirt» a la parte de abajo de un vestido y eso no es una prenda de más. El calzado tampoco: casi nunca entra.
ACCESORIO = re.compile(r"(?:^|_)(cross|earrings?|necklace|pendant|chain|bracelet|brooch|collar|belt|buckle|necktie|bowtie|ascot|scarf|"
                       r"hat|cap|beret|crown|tiara|headband|headdress|gloves|cape|glasses|eyepatch|mask|bell|armband|wristwatch)$")
SOBRA_MUESTRA, SOBRA_DISENO = 0.5, 0.15   # se ve claro en la muestra y en ninguna lámina, ni dudoso


def prendas_de_mas(vistas, laminas, escritas):
    """Los accesorios de la muestra que ninguna lámina tiene. vistas: {etiqueta: certeza} en la muestra; laminas: lo mismo de
    cada lámina, sin piso; escritas: las etiquetas de sus descripciones. Se compara el accesorio sin su color."""
    def cual(t):
        hallado = ACCESORIO.search(t) if "hair" not in t else None
        return hallado and hallado[1].rstrip("s")
    en_diseno = {cual(t) for t in escritas} | {cual(t) for l in laminas for t, p in l.items() if p > SOBRA_DISENO}
    return sorted(t for t, p in vistas.items() if p >= SOBRA_MUESTRA and cual(t) and cual(t) not in en_diseno)


def anotar_sobrantes(o, trabajo, resultado):
    """Lo que la LoRA inventó: a Ani (26-12-2026) le puso cadena, cruces y un collar con hebilla, y CCIP la dio por fiel
    (0,037). Va al negativo de la ropa de la ficha y a las notas del entrenamiento."""
    refs = [m for m in dict.fromkeys([*getattr(o, "referencias_oficiales", []), *getattr(o, "referencias_fieles", [])])
            if m.is_file()][:8]
    muestra = trabajo / "muestra.png"
    if not refs or not muestra.is_file():
        return
    try:
        import numpy as np
        wd = etiquetador_wd(o)

        def mirar(imagen):
            return {clave(n): float(p) for n, c, p in zip(wd.nombres, wd.categorias, wd.probabilidades(np.array(imagen_rgb(imagen))))
                    if c == 0 and ACCESORIO.search(clave(n))}
        vistas = mirar(muestra)
        laminas = [mirar(m) for m in refs] if any(p >= SOBRA_MUESTRA for p in vistas.values()) else []
        wd = None
        gc.collect()
    except Exception as error:  # noqa: BLE001
        print(f"Sin buscar prendas de más: {error}", flush=True)
        return
    escritas = {clave(t) for m in refs for t in descripcion(m, o.disparador, o.base_texto).split(",")} | {clave(t) for t in o.etiquetas}
    sobran = prendas_de_mas(vistas, laminas, escritas)
    resultado.pop("sobran", None)
    if not sobran:
        return
    resultado["sobran"] = sobran
    resultado["ropa_negativo"] = list(dict.fromkeys([*(resultado.get("ropa_negativo") or []), *sobran]))
    o.notas.append(f"La muestra trae algo que el diseño original no tiene: {', '.join(sobran)}. Va al negativo de la ropa.")
    print(o.notas[-1], flush=True)


def revisar_trajes(o, trabajo, resultado):
    """Pinta los trajes alternativos con la LoRA que quedó y los compara con su lámina (entrenador/trajes_fieles.py)."""
    if es_wai(o) or not resultado.get("fuerza") or not (trabajo / "muestra.png").is_file():
        return
    try:
        import numpy as np
        import trajes_fieles
        from PIL import Image
        trajes = {n: (np.array(imagen_rgb(archivo)), tags) for n, (archivo, tags) in trajes_fieles.leer(o.dataset).items()}
        if not trajes:
            return
        fase("retrato", 1, f"Comparando {len(trajes)} trajes alternativos con su lámina")
        # la fuerza con la que el programa genera cuando se pide otra ropa
        fuerza = min(resultado["fuerza"], (resultado.get("fuerza_cambios") or {}).get("ropa") or resultado["fuerza"])
        rasgos = con_refuerzo(rasgos_y_ropa(o.etiquetas)[0])
        sujeto = [t.strip() for t in o.base_texto.split(",") if t.strip().lower() in SUJETOS - {"solo"}]

        def prompt(tags):
            partes = ["masterpiece, best quality, score_7, safe", getattr(o, "estilo", ""), *sujeto, "adult", o.disparador, *rasgos,
                      *getattr(o, "expresion", EXPRESION_POR_DEFECTO), *tags, trajes_fieles.ESCENA]
            return ", ".join(dict.fromkeys(t.strip() for p in partes for t in p.split(",") if t.strip()))

        def con_pintor(pintar):
            wd = etiquetador_wd(o)

            def mirar(pixeles):
                return {clave(n): float(p) for n, c, p in zip(wd.nombres, wd.categorias, wd.probabilidades(pixeles)) if c == 0 and p > .1}
            return trajes_fieles.revisar(trajes, mirar, lambda lista: pintar([prompt(tags) for _, tags in lista], fuerza), es_prenda,
                                         color_prenda, lambda t: print(t, flush=True))
        prueba = copy.copy(o)
        prueba.con_pintor, prueba.notas = con_pintor, []
        medidos, imagenes_ = generar_muestra(prueba, trabajo / "muestra.png")
        for i, pixeles in enumerate(imagenes_.values(), 1):
            Image.fromarray(pixeles).save(trabajo / f"traje-{i}.png")
        resultado["trajes"] = medidos
        resultado["trajes_fieles"] = {n: m["fiel"] for n, m in medidos.items() if m["fiel"] is not None}
    except Exception:  # noqa: BLE001 — es una revisión extra: la LoRA y su ficha ya están
        logging.exception("No se pudieron comparar los trajes alternativos")


def ropa_con_peso(o, ropa):
    """Las prendas con el refuerzo que ya se probó en la muestra (reforzar_y_medir)."""
    peso = getattr(o, "ropa_peso", None) or ()
    return [f"({t}:{PESO_FALTANTE})" if clave(t) in peso and "(" not in t else t for t in ropa]


def reforzar_y_medir(o, trabajo, resultado, medidas):
    """Antes de gastar un segundo intento (unos 6 minutos): la misma LoRA, la misma semilla y las prendas que faltaban
    reforzadas, como las va a pedir la ficha. A Ani (26-12-2026) le faltaban el cinturón, la hebilla y el encaje, y salieron
    con solo pedirlos más fuerte. Devuelve las medidas nuevas si la muestra queda mejor; si no, todo vuelve a como estaba."""
    import shutil
    faltan = {clave(t) for t in getattr(o, "faltan", None) or []}
    muestra = trabajo / "muestra.png"
    if not faltan or es_wai(o) or not resultado.get("fuerza") or not muestra.is_file():
        return None
    antes = trabajo / "muestra-sin-refuerzo.png"
    paleta, mejor = getattr(o, "paleta", None), None
    try:
        shutil.copy2(muestra, antes)
        fase("muestra", .5, "Reforzando las prendas que faltan")
        prueba = copy.copy(o)
        prueba.ropa_peso, prueba.una_sola, prueba.notas = faltan, resultado["fuerza"], []
        generar_muestra(prueba, muestra)
        nuevas = fidelidad(prueba, trabajo), cobertura_ropa(prueba, trabajo), diseno_muestra(prueba, trabajo)
        if nuevas[0] is not None and not que_pierde(nuevas, medidas) and mas_fiel(nuevas, medidas):
            mejor = nuevas
    except Exception:  # noqa: BLE001 — es un atajo: si falla, sigue el segundo intento de siempre
        logging.exception("No se pudo probar la muestra con las prendas reforzadas")
    if mejor is None:
        if antes.is_file():
            shutil.copy2(antes, muestra)
        o.faltan, o.paleta = sorted(faltan), paleta
        print("Reforzar las prendas que faltan no mejoró la muestra.", flush=True)
        return None
    o.ropa_peso, o.faltan, o.paleta = faltan, prueba.faltan, prueba.paleta
    resultado["prompt_muestra"] = prompt_muestra(o)
    o.notas.append(f"Con {', '.join(sorted(faltan))} reforzado, la muestra trae más del traje"
                   + (f" ({round(medidas[1] * 100)} % → {round(mejor[1] * 100)} %)." if None not in (medidas[1], mejor[1]) else "."))
    print(o.notas[-1], flush=True)
    return mejor


def anotar_faltantes(o, resultado):
    """Las prendas del arte oficial que la muestra no dibujó van con peso en la ropa de la ficha (pedido del
    22-12-2026: «que el peso de los trajes sea mayor, mucho más acercado al arte original»)."""
    faltan = {clave(t) for t in getattr(o, "faltan", None) or []} | set(getattr(o, "ropa_peso", None) or ())
    if not faltan:
        resultado.pop("ropa_reforzada", None)
        return
    ropa = [t for t in resultado.get("ropa") or []]
    resultado["ropa"] = [f"({t}:{PESO_FALTANTE})" if clave(t) in faltan and "(" not in t else t for t in ropa]
    resultado["ropa_reforzada"] = sorted(faltan)
    print("Prendas del diseño que la muestra no trae, reforzadas en la ficha: " + ", ".join(sorted(faltan)) + ".",
          flush=True)


def anotar_paleta(o, resultado):
    """La paleta medida en la muestra va al resultado: la app la pasa a la ficha (puente/diseno_anime.con_paleta)."""
    paleta = getattr(o, "paleta", None) or {}
    if paleta.get("reforzar"):
        resultado["paleta"] = paleta
    else:
        resultado.pop("paleta", None)


# Anatomía: el busto de la muestra contra el del diseño (las medidas oficiales ya pusieron su etiqueta en todas las
# descripciones, windows/entrenamiento.aplicar_medidas). Pedido del 18-12-2026: «que sea lo más fiel posible en las
# medidas del personaje, en su anatomía». Lo que se corregía a mano en la ficha (Yuki, Lisa, Yukina, Alina con el
# busto de más porque el fan art del dataset lo agranda) lo hace el entrenador solo.
BUSTOS = ("flat_chest", "small_breasts", "medium_breasts", "large_breasts", "huge_breasts", "gigantic_breasts")
BUSTO_VISTO = 0.35


def cuerpo_muestra(o, trabajo):
    """{"pedido", "visto", "reforzar", "negar"} si el busto de la muestra no es el del diseño; si no, None."""
    pedido = next((clave(t) for t in o.etiquetas if clave(t) in BUSTOS), "")
    muestra = trabajo / "muestra.png"
    if not pedido or not muestra.is_file():
        return None
    try:
        import numpy as np
        from PIL import Image
        wd = etiquetador_wd(o)
        with Image.open(muestra) as archivo:
            generales, _ = wd(np.asarray(archivo.convert("RGB")))
        del wd
        gc.collect()
    except Exception as error:  # noqa: BLE001
        print(f"Sin el etiquetador WD ({error}): no se mide la anatomía.", flush=True)
        return None
    vistos = {clave(t): p for t, p in generales.items() if clave(t) in BUSTOS and p >= BUSTO_VISTO}
    if not vistos or pedido in vistos and vistos[pedido] >= max(vistos.values()) - 0.05:
        return None
    visto = max(vistos, key=vistos.get)
    i, j = BUSTOS.index(pedido), BUSTOS.index(visto)
    negar = [t for t in (BUSTOS[i + 1:] if j > i else BUSTOS[:i]) if t != "flat_chest" or j < i]
    print(f"Anatomía: el diseño pide {pedido} y la muestra salió {visto}: la ficha refuerza {pedido} y niega "
          f"{', '.join(negar)}.", flush=True)
    return {"pedido": pedido, "visto": visto, "reforzar": pedido, "negar": negar}


def anotar_cuerpo(o, trabajo, resultado):
    """La corrección del busto va a la ficha: el rasgo del diseño con peso y lo que salió de más (o de menos) al
    negativo. Con Anima Turbo el negativo no actúa: por eso el peso en el positivo."""
    o.cuerpo = cuerpo_muestra(o, trabajo)
    if not o.cuerpo:
        resultado.pop("cuerpo", None)
        return
    resultado["cuerpo"] = o.cuerpo
    pedido = o.cuerpo["pedido"]
    resultado["rasgos"] = [f"({pedido}:1.2)" if clave(t) == pedido and "(" not in t else t for t in resultado["rasgos"]]
    negativo = [t.strip() for t in str(resultado.get("negativo") or "").split(",") if t.strip()]
    negativo += [t for t in o.cuerpo["negar"] if t not in {clave(x) for x in negativo}]
    resultado["negativo"] = ", ".join(negativo)


def solo_falla_el_color(distancia, diseno, ropa=None):
    """El segundo intento (unos 8 minutos) no corrige un color apenas corrido cuando todo lo demás ya es fiel: Ayame pasó de
    7,8 a 8,0 y Alina Clover quedó como estaba. Ese color lo arregla la ficha (anotar_paleta), no más pasos.
    Si además el etiquetador ve todas las prendas, cada una con su color, la diferencia es la luz de la escena: Karuizawa
    Kei, a contraluz, dio 13,1 con el 100 % de la ropa y el segundo intento la empeoró."""
    return bool(diseno and distancia <= FIDELIDAD_ALTA and diseno["detalles"] >= DETALLES_FIEL
                and abs(diseno["proporcion"] or 0) <= PROPORCION_FIEL and TRAJE_FIEL < diseno["traje"]
                and (diseno["traje"] <= TRAJE_CASI_FIEL or ropa is not None and ropa >= ROPA_ENTERA))


def comparador(o, trabajo, medidas):
    """Para el segundo intento: mide la muestra y el retrato apenas están y dice si le gana al primero. Si pierde, no se
    pintan las pruebas de cambio de diseño ni las de otra ropa: se tiraban con él. Lo medido queda en comparar.medidas."""
    def comparar():
        nuevas = fidelidad(o, trabajo), cobertura_ropa(o, trabajo), diseno_muestra(o, trabajo)
        comparar.medidas = nuevas
        return mas_fiel(nuevas, medidas)
    comparar.medidas = None
    return comparar


def mas_fiel(nuevas, anteriores):
    """¿(distancia, ropa, diseño) nuevas le ganan a las anteriores? Sin distancia no se sabe, y queda lo que había."""
    if nuevas[0] is None:
        return False
    return puntaje_fiel(*nuevas[:2], nuevas[2] if anteriores[2] else None) \
        < puntaje_fiel(*anteriores[:2], anteriores[2] if nuevas[2] else None)


def autocontrol(o, trabajo, resultado):
    """Si la LoRA no quedó fiel al diseño original, la reentrena una vez sola, con más pasos, las referencias con más
    peso y el fan art más estricto, y se queda con la mejor de las dos (la LoRA, la muestra y el retrato)."""
    primera = fidelidad(o, trabajo)
    if primera is None:
        anotar_cuerpo(o, trabajo, resultado)
        return
    ropa1, diseno1 = cobertura_ropa(o, trabajo), diseno_muestra(o, trabajo)
    anotar_paleta(o, resultado)
    anotar_faltantes(o, resultado)
    anotar_cuerpo(o, trabajo, resultado)
    resultado["fidelidad"] = primera
    if ropa1 is not None:
        resultado["ropa_fiel"] = ropa1
    if diseno1:
        resultado["diseno_fiel"] = diseno1
        print(f"La muestra contra el arte oficial: {en_palabras(diseno1)}.", flush=True)
    print(f"Fidelidad al diseño original: {primera} (fiel hasta {FIDELIDAD})"
          + (f", ropa del diseño en la muestra: {round(ropa1 * 100)} %." if ropa1 is not None else "."), flush=True)
    if alcanza(o, primera, ropa1, diseno1) or o.sin_muestra or o.pasos >= PASOS_TOPE:
        return
    if solo_falla_el_color(primera, diseno1, ropa1):
        o.notas.append(f"Sin segundo intento: solo el color del traje quedó apenas corrido ({diseno1['traje']}), y más pasos no lo "
                       "corrigen; lo ajusta la ficha.")
        print(o.notas[-1], flush=True)
        return
    mejor = reforzar_y_medir(o, trabajo, resultado, (primera, ropa1, diseno1))
    if mejor:
        primera, ropa1, diseno1 = mejor
        anotar_paleta(o, resultado)
        anotar_faltantes(o, resultado)
        resultado["fidelidad"] = primera
        if ropa1 is not None:
            resultado["ropa_fiel"] = ropa1
        if diseno1:
            resultado["diseno_fiel"] = diseno1
        if alcanza(o, *mejor) or solo_falla_el_color(primera, diseno1, ropa1):
            o.notas.append("Sin segundo intento: con esas prendas reforzadas en la ficha ya es fiel al diseño.")
            print(o.notas[-1], flush=True)
            return
    import shutil
    respaldo = trabajo / "intento-1"
    respaldo.mkdir(exist_ok=True)
    shutil.copy2(o.salida, respaldo / Path(o.salida).name)
    for nombre in ("muestra.png", "retrato.png", *resultado.get("pruebas", [])):
        if (trabajo / nombre).is_file():
            shutil.copy2(trabajo / nombre, respaldo / nombre)
    anterior = dict(resultado)
    nota = (f"Fidelidad {primera}" + (f", ropa {round(ropa1 * 100)} %" if ropa1 is not None else "")
            + (f", {en_palabras(diseno1)}" if diseno1 else "")
            + f": no alcanza ({FIDELIDAD}, ropa {round(COBERTURA_ROPA * 100)} %). Segundo intento solo, con más "
            "pasos, las referencias con más peso y el fan art más estricto.")
    o.notas.append(nota)
    print(nota, flush=True)
    # sigue desde lo aprendido: empezar de cero repetía los 950 pasos del primero (20 minutos de los 45 de Laila)
    previos, o.pasos, o.semilla = o.pasos, PASOS_SEGUNDO_INTENTO, o.semilla + 1
    o.continuar = respaldo / Path(o.salida).name
    AJUSTE.update(peso_maximo=8, parecido=0.09)
    try:
        resultado.update(entrenar_con_reintentos(o))
        resultado["pasos"] += previos
        completar(o, resultado)
        o.comparar = comparador(o, trabajo, (primera, ropa1, diseno1))
        muestra_y_retrato(o, trabajo, resultado)
        if o.comparar.medidas is None:   # no llegó al retrato: se mide lo que haya, como siempre
            o.comparar()
        segunda, ropa2, diseno2 = o.comparar.medidas
        anotar_paleta(o, resultado)
        anotar_faltantes(o, resultado)
        anotar_cuerpo(o, trabajo, resultado)
    except Exception:  # noqa: BLE001 — si el segundo intento falla, queda el primero
        logging.exception("Falló el segundo intento")
        segunda, ropa2, diseno2 = None, None, None
    finally:
        o.comparar = None
    if mas_fiel((segunda, ropa2, diseno2), (primera, ropa1, diseno1)):
        resultado["fidelidad"], resultado["fidelidad_primer_intento"] = segunda, primera
        if ropa2 is not None:
            resultado["ropa_fiel"] = ropa2
        if diseno2:
            resultado["diseno_fiel"] = diseno2
        o.notas.append(f"Segundo intento más fiel: {segunda} (antes {primera}).")
        print(o.notas[-1], flush=True)
        return
    # el primero era mejor (o el segundo falló): vuelve todo a como estaba
    shutil.copy2(respaldo / Path(o.salida).name, o.salida)
    for nombre in ("muestra.png", "retrato.png", *anterior.get("pruebas", [])):
        if (respaldo / nombre).is_file():
            shutil.copy2(respaldo / nombre, trabajo / nombre)
    resultado.clear()
    resultado.update(anterior)
    o.notas.append(f"El segundo intento no mejoró ({segunda}): queda el primero ({primera}).")
    print(o.notas[-1], flush=True)


LARGOS_PELO = {"very_short_hair": "corto", "short_hair": "corto", "medium_hair": "medio", "long_hair": "largo",
               "very_long_hair": "largo", "absurdly_long_hair": "largo"}


def largo_pelo(imagen):
    archivo = imagen.with_suffix(".txt")
    texto = archivo.read_text(encoding="utf-8-sig") if archivo.is_file() else ""
    largos = {LARGOS_PELO[clave(t)] for t in texto.split(",") if clave(t) in LARGOS_PELO}
    return largos.pop() if len(largos) == 1 else ""


def otra_temporada(muestras, o):
    """La web oficial trae el diseño de cada temporada (Horikita se corta el pelo en la tercera). Si las referencias
    del anime no coinciden en el largo del pelo, queda la versión de la mayoría del dataset y las otras salen: dos
    diseños mezclados dan uno que no es ninguno. Para elegir la otra, basta borrar o renombrar esas referencias."""
    cuenta = Counter(largo_pelo(m) for m in muestras)
    cuenta.pop("", None)
    refs = [m for m in muestras if del_anime(m) or referencia(m)]
    if not cuenta or len({largo_pelo(m) for m in refs} - {""}) < 2:
        return muestras
    mayoria = cuenta.most_common(1)[0][0]
    suyas = {largo_pelo(m) for m in refs if del_usuario(m)} - {""}
    if len(suyas) == 1:
        mayoria = suyas.pop()   # la versión que eligió el usuario
    fuera = [m for m in refs if largo_pelo(m) not in ("", mayoria) and not del_usuario(m)]
    if fuera:
        nota = (f"Referencias de otra versión del diseño (pelo {largo_pelo(fuera[0])}) fuera del entrenamiento: "
                f"{', '.join(m.name for m in fuera[:4])}. Manda la del dataset (pelo {mayoria}).")
        o.notas.append(nota)
        print(nota, flush=True)
    return [m for m in muestras if m not in fuera]


def captura(imagen):
    """Fotograma del anime: del analizador de video o con «anime_screencap» en su descripción."""
    if imagen.stem.lower().startswith(("video-", "captura-")):
        return True
    archivo = imagen.with_suffix(".txt")
    return archivo.is_file() and "anime_screencap" in archivo.read_text(encoding="utf-8-sig", errors="ignore")


def fiel(imagen):
    """Diseño original de la obra: arte oficial, referencia del usuario o captura del anime."""
    return referencia(imagen) or captura(imagen)


def peso(imagen):
    if referencia(imagen):
        return PESO_REF["valor"]
    if imagen.stem.lower().startswith("cara-"):
        return PESO_CARA
    if imagen.stem.lower().startswith("busto-"):
        return PESO_BUSTO
    if imagen.stem.lower().startswith("medio-"):
        return PESO_MEDIO
    if imagen.stem.lower().startswith("detalle-"):
        return PESO_DETALLE
    return PESO_CAPTURA if captura(imagen) else 1


def con_peso(muestras):
    """Repite lo fiel a la obra: el entrenamiento ve más seguido el arte oficial, las capturas y las caras que el
    fan art."""
    return [m for m in muestras for _ in range(peso(m))]


def del_diseno(imagen):
    """El diseño original o un recorte suyo («cara-referencia-1», «detalle-oficial-web-…»)."""
    return referencia(imagen) or re.sub(r"^(cara|busto|medio|detalle)-", "", imagen.stem.lower()).startswith(
        ("referencia-", "oficial-"))


def equilibrar(muestras, o):
    """El diseño original es la mayoría de lo que ve el entrenamiento: se repite entero hasta llegar a PARTE_DISENO
    (con imágenes del usuario) o PARTE_DISENO_OFICIAL (solo arte oficial). El fan art suma poses y ángulos, no decide
    cómo es el traje."""
    diseno = [m for m in muestras if del_diseno(m)]
    otras = len(muestras) - len(diseno)
    if not diseno or not otras:
        return muestras
    # sin imágenes del usuario también: el arte oficial y sus recortes, la mitad de lo que ve el entrenamiento
    parte = PARTE_DISENO if any(del_usuario(m) for m in muestras) else PARTE_DISENO_OFICIAL
    if len(diseno) / len(muestras) >= parte:
        return muestras
    vueltas = math.ceil(parte * otras / ((1 - parte) * len(diseno)))
    for _ in range(max(0, min(4, vueltas) - 1)):
        muestras = muestras + diseno
    print(f"El diseño original es el {sum(map(del_diseno, muestras)) / len(muestras):.0%} de lo que ve el entrenamiento.",
          flush=True)
    return muestras


def descripciones(muestras, o):
    """Las descripciones en el orden de las muestras. Las repeticiones de una imagen del diseño alternan la completa
    con una corta (disparador, encuadre y fondo): así el disparador solo también trae el diseño y no depende de que el
    prompt nombre cada adorno."""
    vistas, textos = Counter(), []
    for m in muestras:
        texto = descripcion(m, o.disparador, o.base_texto)
        vistas[m] += 1
        if vistas[m] % 2 == 0 and del_diseno(m):
            partes = [t.strip() for t in texto.split(",") if t.strip()]
            cortas = [t for t in partes if clave(t) in ("1girl", "1boy", "solo", "adult", clave(o.disparador))
                      or ENCUADRE.search(clave(t)) or FONDO.search(t.lower())]
            texto = ", ".join(cortas)
        textos.append(texto)
    return textos


ENCUADRE = re.compile(r"^(full_body|upper_body|portrait|close-up|cowboy_shot|standing|from_behind|from_side|"
                      r"head_out_of_frame|looking_back)$")


def limitar_fan_art(muestras, o):
    """Con imágenes fieles de sobra, el fan art se limita a la mitad de ellas (los boorus primero, la web y
    Pinterest al final): cada dibujante le enseña otra cara y la LoRA termina con un diseño propio."""
    fieles = [m for m in muestras if fiel(m)]
    otras = [m for m in muestras if not fiel(m)]
    tope = max(4, int(len(fieles) * PARTE_FAN_ART))
    if len(fieles) < FIELES_SUFICIENTES or len(otras) <= tope:
        return muestras
    otras.sort(key=lambda m: next((i for i, p in enumerate(ORDEN_FAN_ART) if m.stem.lower().startswith(p)),
                                  len(ORDEN_FAN_ART)))
    fuera = set(otras[tope:])
    nota = (f"{len(fieles)} imágenes fieles al anime (oficiales y capturas): quedaron afuera {len(fuera)} de fan art "
            f"de {len(otras)}, para que la LoRA no aprenda otro diseño.")
    if nota not in o.notas:
        o.notas.append(nota)
        print(nota, flush=True)
    return [m for m in muestras if m not in fuera]


CARA = re.compile(r"(^|_)(hair|bangs|sidelocks|ahoge|eyes|eyebrows|eyelashes|pupils|blush|smile|mouth|teeth|fang|"
                  r"lips|ears|earrings|freckles|mole|forehead|face|hairband|hairclip|ornament|ribbon|choker|"
                  r"collar|epaulettes|grin|frown|pout|wink|tears|angry|surprised|embarrassed|nervous|sad|happy|"
                  r"crying|laughing|expressionless|serious|smug|:d|:o|:p|;d)($|_)")


RETRATO = re.compile(r"(^|[,_ ])(portrait|close-up|face_focus|eye_focus)($|[,_ ])")


def caja_cara(rgb, detector):
    """(x, y, ancho) de la cara más grande en píxeles de la imagen, o None. Con el detector YOLO (encuentra las
    inclinadas y las de estilos raros: 20 de 20 en Snow Miku 2027 contra 16 del clásico), la caja se lleva a la medida
    del clásico, que es con la que están calibrados los recortes."""
    if hasattr(detector, "caras"):
        caras = detector.caras(rgb)
        if not caras:
            return None
        x, y, w, h = max(caras, key=lambda c: c[2] * c[3])
        return max(0, int(x - 0.14 * w)), max(0, int(y - 0.12 * h)), int(w * 1.28)
    import cv2
    alto, ancho = rgb.shape[:2]
    escala = 960 / max(alto, ancho)
    chico = cv2.resize(rgb, (max(1, int(ancho * escala)), max(1, int(alto * escala))),
                       interpolation=cv2.INTER_AREA if escala < 1 else cv2.INTER_CUBIC)
    gris = cv2.equalizeHist(cv2.cvtColor(chico, cv2.COLOR_RGB2GRAY))
    caras = detector.detectMultiScale(gris, scaleFactor=1.05, minNeighbors=3, minSize=(24, 24))
    if not len(caras):
        return None
    x, y, w, _ = (int(v / escala) for v in max(caras, key=lambda c: c[2]))
    return x, y, w


def recorte_busto(rgb, caja, anchos=ANCHOS_BUSTO, parte=PARTE_BUSTO):
    """Cuadrado con la cabeza arriba (busto, o plano americano con más anchos), o None si la imagen ya es eso."""
    if caja is None:
        return None
    alto, ancho = rgb.shape[:2]
    x, y, w = caja
    lado = int(w * anchos)
    if lado < LADO_MINIMO or lado > min(alto, ancho) or lado > parte * max(alto, ancho):
        return None
    x0 = max(0, min(ancho - lado, x + w // 2 - lado // 2))
    y0 = max(0, min(alto - lado, y - int(w * 0.7)))   # aire sobre la cabeza para lazos, moños y peinados
    return rgb[y0:y0 + lado, x0:x0 + lado].copy()


# Lo que no se ve en un busto: piernas, pies y calzado.
ABAJO = re.compile(r"(^|_)(boots|shoes|heels|sandals|socks|thighhighs|kneehighs|pantyhose|legwear|legs|thighs|feet|"
                   r"barefoot|thigh_strap|garter|knees|full_body|standing|sitting|kneeling|squatting|wide_shot)($|_)")


def recorte_medio(rgb, caja):
    """Rectángulo vertical 3:4 de la cabeza a los muslos (plano americano), o None si la imagen ya es eso."""
    if caja is None:
        return None
    alto, ancho = rgb.shape[:2]
    x, y, w = caja
    alto_rec = int(w * ANCHOS_MEDIO)
    ancho_rec = min(ancho, int(alto_rec * 0.75))
    if ancho_rec < LADO_MINIMO or alto_rec > PARTE_MEDIO * alto:
        return None
    x0 = max(0, min(ancho - ancho_rec, x + w // 2 - ancho_rec // 2))
    y0 = max(0, min(alto - alto_rec, y - int(w * 0.5)))
    return rgb[y0:y0 + alto_rec, x0:x0 + ancho_rec].copy()


# Lo que no se ve en un plano americano: pies, calzado y el encuadre de cuerpo entero.
PIES = re.compile(r"(^|_)(boots|shoes|heels|sandals|socks|feet|barefoot|full_body|wide_shot|kneehighs)($|_)")


def recorte_cara(rgb, detector, caja=None):
    """Cuadrado alrededor de la cara más grande (con el pelo y el cuello), o None si no hay cara o si la imagen
    ya es un retrato."""
    alto, ancho = rgb.shape[:2]
    caja = caja or caja_cara(rgb, detector)
    if caja is None:
        return None
    x, y, w = caja
    lado = int(w * ANCHOS_CARA)
    # sin lugar para el recorte entero (la cara ya llena la imagen) o la imagen ya es un retrato: nada que sumar
    if lado < LADO_CARA or lado > min(alto, ancho) or lado > PARTE_CARA * max(alto, ancho):
        return None
    x0 = max(0, min(ancho - lado, x + w // 2 - lado // 2))
    y0 = max(0, min(alto - lado, y - int(lado * 0.3)))   # más arriba: lazos, moños y orejas
    return rgb[y0:y0 + lado, x0:x0 + lado].copy()


def caras_fieles(muestras, o):
    """Un recorte de cara de cada imagen fiel donde la cara se ve chica (cuerpo entero, plano medio), con el
    detector de caras anime del analizador de video. A 448-640 px la cara de un cuerpo entero ocupa unos 40 px:
    la LoRA aprende el traje pero no los ojos ni la boca, y el modelo base la completa con su propio estilo."""
    try:
        xml = herramientas(o) / "modelos" / "animeface.xml"
        if not xml.is_file():
            return []
        import cv2
        import numpy as np
        from PIL import Image
    except (FileNotFoundError, ImportError):
        return []
    detector = cv2.CascadeClassifier(str(xml))
    try:
        from identificar_imagen import CarasYolo
        detector = CarasYolo(herramientas(o) / "modelos" / "caras_yolo")
    except Exception as error:  # noqa: BLE001 — sin YOLO sigue el clásico
        print(f"Sin el detector YOLO ({error}): las caras se buscan con el clásico.", flush=True)
    destino = Path(o.trabajo) / "caras"
    destino.mkdir(parents=True, exist_ok=True)
    salida = []
    bustos = medios = 0
    for imagen in muestras:
        if not fiel(imagen) or imagen.stem.lower().startswith(("cara-", "busto-", "medio-")):
            continue
        original = descripcion(imagen, o.disparador, o.base_texto)
        if RETRATO.search(original.lower().replace(" ", "_")):
            continue   # ya es un primer plano: el detector confundiría un ojo con la cara
        try:
            with Image.open(imagen) as archivo:
                rgba = archivo.convert("RGBA")
            # PNG con transparencia: sobre blanco (convert("RGB") dejaba el fondo negro y el borde dentado)
            plano = Image.new("RGB", rgba.size, (255, 255, 255))
            plano.paste(rgba, mask=rgba.getchannel("A"))
            rgb = np.array(plano)
            caja = caja_cara(rgb, detector)
            cara = recorte_cara(rgb, detector, caja)
            busto = recorte_busto(rgb, caja)
            medio = recorte_medio(rgb, caja)
        except Exception:  # noqa: BLE001 — una imagen rara no frena el entrenamiento
            continue
        propias = [t.strip() for t in original.split(",") if t.strip()]
        sujeto = [t for t in propias if t in ("1girl", "1boy", "solo", "adult")] or ["1girl", "solo"]
        if cara is not None:
            retrato = Image.fromarray(cara)
            if retrato.width < LADO_CARA_GUARDADO:
                retrato = retrato.resize((LADO_CARA_GUARDADO, LADO_CARA_GUARDADO), Image.Resampling.LANCZOS)
            archivo = destino / f"cara-{imagen.stem}.png"
            retrato.save(archivo)
            rostro = [t for t in propias if CARA.search(t.lower().replace(" ", "_"))]
            archivo.with_suffix(".txt").write_text(", ".join(dict.fromkeys([*sujeto, *rostro, "portrait", "close-up"])),
                                                   encoding="utf-8")
            salida.append(archivo)
        if busto is not None:
            del_busto = Image.fromarray(busto)
            if del_busto.width < LADO_CARA_GUARDADO:
                del_busto = del_busto.resize((LADO_CARA_GUARDADO, LADO_CARA_GUARDADO), Image.Resampling.LANCZOS)
            archivo = destino / f"busto-{imagen.stem}.png"
            del_busto.save(archivo)
            arriba = [t for t in propias if t not in sujeto and not ABAJO.search(t.lower().replace(" ", "_"))]
            archivo.with_suffix(".txt").write_text(", ".join(dict.fromkeys([*sujeto, *arriba, "upper body"])),
                                                   encoding="utf-8")
            salida.append(archivo)
            bustos += 1
        if medio is not None:
            plano_medio = Image.fromarray(medio)
            if plano_medio.width < LADO_CARA_GUARDADO:
                escala = LADO_CARA_GUARDADO / plano_medio.width
                plano_medio = plano_medio.resize((LADO_CARA_GUARDADO, round(plano_medio.height * escala)),
                                                 Image.Resampling.LANCZOS)
            archivo = destino / f"medio-{imagen.stem}.png"
            plano_medio.save(archivo)
            sin_pies = [t for t in propias if t not in sujeto and not PIES.search(t.lower().replace(" ", "_"))]
            archivo.with_suffix(".txt").write_text(", ".join(dict.fromkeys([*sujeto, *sin_pies, "cowboy shot"])),
                                                   encoding="utf-8")
            salida.append(archivo)
            medios += 1
    if bustos:
        print(f"{bustos} recortes de busto (la cara a media distancia), con peso ×{PESO_BUSTO}.", flush=True)
    if medios:
        print(f"{medios} recortes de plano americano (de la cabeza a los muslos), con peso ×{PESO_MEDIO}.", flush=True)
    return salida


def detalles_fieles(muestras, o):
    """De cada imagen del usuario y de las oficiales de cuerpo entero, los recortes de detalle (entrenador/detalles.py):
    a 512 px los adornos, el ruedo y el calzado del diseño miden 15-20 px y la LoRA los inventaba."""
    refs = [m for m in muestras if referencia(m)]
    refs = sorted(refs, key=lambda m: not del_usuario(m))[:REFERENCIAS_DETALLE]
    if not refs:
        return []
    try:
        import detalles
        import numpy as np
        import segmentar
        from identificar_imagen import CarasYolo
        segmentador = segmentar.Segmentador(segmentar.carpeta_de(herramientas(o)))
        caras = CarasYolo(herramientas(o) / "modelos" / "caras_yolo")
        wd = etiquetador_wd(o)
    except Exception as error:  # noqa: BLE001 — sin las herramientas se entrena con las imágenes enteras
        print(f"Sin recortes de detalle ({error}).", flush=True)
        return []
    destino = Path(o.trabajo) / "caras"
    destino.mkdir(parents=True, exist_ok=True)
    salida = []
    for n, imagen in enumerate(refs, 1):
        fase("preparar", n / len(refs), f"Detalles del diseño ({n} de {len(refs)})")
        try:
            rgb = np.array(imagen_rgb(imagen))
            if max(rgb.shape[:2]) < 640:
                continue
            mascara = segmentador.mascara(rgb)
            caja = caja_cara(rgb, caras)
            if caja and caja[2] > 0.4 * min(rgb.shape[:2]):
                continue   # ya es un primer plano
            propias = [t.strip() for t in descripcion(imagen, o.disparador, o.base_texto).split(",") if t.strip()]
            salida += detalles.recortar_detalles(imagen, rgb, mascara, caja, propias, wd, destino, clave)
        except Exception:  # noqa: BLE001 — una imagen rara no frena el entrenamiento
            logging.exception("No se pudo recortar %s", imagen.name)
    if salida:
        print(f"{len(salida)} recortes de detalle de {len(refs)} imágenes del diseño (adornos, traje, calzado).", flush=True)
    return salida


def _mayoria(textos, disparador):
    cuenta = Counter(t for texto in textos for t in dict.fromkeys(x.strip().lower() for x in texto.split(",")) if t)
    return [t for t, n in cuenta.most_common()
            if n * 2 >= len(textos) and t != disparador.lower() and not circunstancial(t)]


def con_color_de_pelo(etiquetas, textos):
    """El color del pelo nunca falta. Uno muy claro se etiqueta de varias formas y ninguna llega a la mitad: el lila plateado
    de Raphiel (26-12-2026) era «grey_hair» en 23 de 54 y «purple_hair» en 11, y la ficha quedaba sin color."""
    def pelo(t):
        return t.endswith("_hair") and bool(color_de(t) or color_prenda(t) or t in GRISES)
    if any(pelo(clave(t)) for t in etiquetas):
        return etiquetas
    veces = Counter(t for texto in textos for t in {clave(x) for x in texto.split(",")} if pelo(t))
    votos = [(t, n) for t, n in veces.most_common() if n * 7 >= len(textos)]
    if not votos:
        return etiquetas
    gris = next((t for t, _ in votos if t in GRISES | {"white_hair"}), "")
    tono = next((t for t, _ in votos if t not in GRISES | {"white_hair", "black_hair"}), "")
    # gris o blanco y además un color: es ese color, muy claro
    suyo = [f"(light {tono.replace('_', ' ')}:1.2)", gris] if gris and tono else [votos[0][0]]
    donde = next((i for i, t in enumerate(etiquetas) if clave(t).endswith("_hair")), len(etiquetas))
    return [*etiquetas[:donde], *suyo, *etiquetas[donde:]]


def etiquetas_comunes(textos, disparador, oficiales=()):
    """Etiquetas en al menos la mitad de las descripciones: lo que define al personaje o su ropa.

    El fan art casi nunca etiqueta los detalles finos del diseño (medias distintas, moño trasero,
    estampado): lo que está en la mitad de las referencias oficiales también entra, aunque el resto
    del dataset no lo nombre."""
    comunes = _mayoria(textos, disparador)[:36]
    largos = {"very_short_hair", "short_hair", "medium_hair", "long_hair", "very_long_hair", "absurdly_long_hair"}
    con_largo = any(t in largos for t in comunes)  # dos largos de pelo se contradicen: manda el del dataset
    extra = [t for t in _mayoria(oficiales, disparador)
             if t not in comunes and not (con_largo and t in largos)] if oficiales else []
    # con una o dos referencias, un error del etiquetador pasaba por rasgo: Snow Miku salió con orejas de gato porque
    # vio «animal_ears» en el moño de una imagen de veinte
    if len(textos) >= 8 and len(oficiales) <= 3:
        veces = Counter(t for texto in textos for t in {x.strip().lower() for x in texto.split(",")})
        extra = [t for t in extra if veces[t] > 1 or not RASGO.search(t)]
    # El escote del traje se ve en pocos cuadros (la capa, el pelo o el encuadre lo tapan): con uno de cada siete
    # ya es del diseño (Miku Lucky Bon Bon lo tiene en ~1/5 de los fotogramas del video).
    cuenta = Counter(t for texto in textos for t in dict.fromkeys(x.strip().lower() for x in texto.split(",")) if t)
    escote = [t for t, n in cuenta.most_common() if ESCOTE.search(t) and n * 7 >= len(textos)
              and t not in comunes and t not in extra]
    todas = comunes + extra[:30] + escote[:4]
    # El color de pelo y de ojos del diseño original manda: si las referencias oficiales muestran uno, los otros
    # colores (los del fan art, que tiñe a gusto) salen y el oficial queda primero en su lugar.
    oficial = _mayoria(oficiales, disparador) if oficiales else []
    en_oficiales = Counter(t for texto in oficiales for t in {x.strip().lower() for x in texto.split(",")} if t)
    mechas = any(m in t for t in [*oficial, *todas] for m in MECHAS)
    for sufijo in ("_hair", "_eyes"):
        # negro, blanco y gris también son colores: sin contarlos, el castaño de una imagen con otra luz le ganaba al
        # pelo negro de Suou Yuki y la ficha quedaba con los dos. Con mechas, el segundo color es del diseño.
        def es_color(t, neutros=True):
            return t.endswith(sufijo) and bool(color_de(t) or (neutros and color_prenda(t)))
        candidatos = [t for t in oficial if es_color(t, neutros=not mechas)]
        if not candidatos:
            continue
        color = max(candidatos, key=lambda t: (en_oficiales[t], cuenta[t]))
        otros = [i for i, t in enumerate(todas) if es_color(t, neutros=not mechas)]
        donde = otros[0] if otros else len(todas)
        todas = [t for i, t in enumerate(todas) if i not in otros]
        todas.insert(min(donde, len(todas)), color)
    return un_largo_de_pelo(todas, textos)


def un_largo_de_pelo(etiquetas, textos):
    """Un solo largo de pelo en la ficha, el que muestran más imágenes: Suisei quedó con «medium_hair» y «long_hair»
    porque el dataset repetía los dos (23-12-2026). «long_hair» con «very_long_hair» es el mismo largo."""
    largos = {LARGOS_PELO[t] for t in etiquetas if t in LARGOS_PELO}
    if len(largos) < 2:
        return etiquetas
    claros, todos = Counter(), Counter()
    for texto in textos:
        suyos = {LARGOS_PELO[clave(t)] for t in texto.split(",") if clave(t) in LARGOS_PELO} & largos
        todos.update(suyos)
        if len(suyos) == 1:   # la imagen con dos largos no dice cuál es
            claros.update(suyos)
    manda = max(sorted(largos), key=lambda x: (claros[x], todos[x]))
    return [t for t in etiquetas if LARGOS_PELO.get(t, manda) == manda]


ESCOTE = re.compile(r"(^|_)(cleavage|cutout|neckline)($|_)")


# Ficha fiel: lo que el fan art repite y el diseño original contradice (medias de otro color, botas en vez de
# mocasines, la chaqueta atada a la cintura) sale de la ropa de la ficha y va a su negativo de ropa. Antes había que
# corregirlo a mano después de cada entrenamiento (Kei, 10-12-2026).
GRUPOS_ROPA = {
    "medias": {"socks", "kneehighs", "kneehigh", "thighhighs", "thighhigh", "pantyhose", "legwear", "leggings",
               "stockings", "loose_socks"},
    "calzado": {"shoes", "loafers", "boots", "sneakers", "sandals", "footwear", "heels", "mary_janes", "slippers",
                "geta", "zouri"},
    "abrigo": {"jacket", "blazer", "coat", "cardigan", "hoodie", "sweater", "parka", "capelet", "cape"},
    "camisa": {"shirt", "blouse"},
    "falda": {"skirt", "miniskirt", "shorts", "pants", "hakama"},
    "cuello": {"bowtie", "bow", "necktie", "neckerchief", "ascot", "tie"},
}
TIPOS_ROPA = {"medias": ("kneehighs", "thighhighs", "pantyhose", "socks"),
              "calzado": ("loafers", "boots", "sneakers", "sandals", "heels", "mary_janes"),
              "cuello": ("bowtie", "necktie", "neckerchief", "ascot")}
ESTADO_ROPA = re.compile(r"(around_waist|_removed$|^no_|unbuttoned|undone|_off$|_down$)")
PARTE_FAN_CONTRADICE = 0.2  # el fan art lo tiene que repetir en al menos esta parte de sus imágenes
COLORES_ROPA = ("light_blue", "dark_blue", "light_brown", "dark_red", "light_purple", "light_pink", "dark_green",
                "black", "white", "grey", "gray", "brown", "beige", "navy", "silver", "gold", "red", "orange",
                "yellow", "green", "aqua", "blue", "purple", "pink")


def color_prenda(etiqueta):
    """Color de una prenda, también los neutros (negro, blanco, marrón) que color_de no cuenta como tono."""
    t = clave(etiqueta)
    color = next((c for c in COLORES_ROPA if t.startswith(c + "_")), "")
    return {"gray": "grey", "navy": "dark_blue"}.get(color, color)


def grupo_ropa(etiqueta):
    t = clave(etiqueta)
    if "hair" in t:
        return ""
    if "around_waist" in t:
        return "abrigo"
    palabras = set(t.split("_")) | {t}
    return next((g for g, nombres in GRUPOS_ROPA.items() if palabras & nombres), "")


def tipo_ropa(etiqueta, grupo):
    palabras = set(clave(etiqueta).split("_"))
    return next((tipo for tipo in TIPOS_ROPA.get(grupo, ()) if tipo in palabras), "")


def es_prenda(t):
    t = t.lower()
    return bool(ROPA.search(t)) and "hair" not in t


CONTENIDO = 0.75   # parte de las prendas de un busto que están en la lámina entera para que sean el mismo traje
TRAJE_PARECIDO = 0.3   # parte de las prendas en común (Jaccard) para que dos imágenes oficiales sean el mismo traje


def mismo_recortado(a, b):
    """¿Es el mismo traje visto de cuerpo entero y de busto? El busto muestra pocas prendas, pero casi todas están en la
    lámina entera y alguna tiene color. A Sajuna (26-12-2026) dos retratos le ganaban a la lámina con el uniforme completo."""
    chico, grande = sorted((a, b), key=len)
    comunes = chico & grande
    return (len(chico) >= 3 and len(comunes) >= CONTENIDO * len(chico)
            and any(color_prenda(t) not in ("", "white", "black") for t in comunes))


BANO = re.compile(r"(?:^|_)(?:bikini|swimsuit|swimwear|sarong)(?:_|$)")


def un_solo_traje(o, fuente, muestras=()):
    """De las imágenes del diseño, las que muestran el traje principal: la web oficial trae también los trajes
    alternativos, y la ropa salía mezclada (Alina Clover, 22-12-2026: capucha, shorts y abrigo junto a la camisa con
    volados y la falda con tirantes). Manda el traje de las imágenes del usuario; sin ellas, el que más se repite.
    Con solo dos imágenes de trajes distintos manda el que más se ve en el resto del dataset: Suou Yuki quedó con el
    uniforme y la ropa de calle sumados (pollera y pantalón, mocasines y zapatillas).
    Devuelve (imágenes del traje principal, prendas de las imágenes del usuario)."""
    def prendas(m):
        return {clave(t) for t in descripcion(m, o.disparador, o.base_texto).split(",") if es_prenda(clave(t))}

    def parecido(a, b):
        return len(a & b) / max(1, len(a | b))

    def mismo(a, b):
        return parecido(a, b) >= TRAJE_PARECIDO or mismo_recortado(a, b)
    todas = {m: prendas(m) for m in fuente}
    suyas = [m for m in fuente if del_usuario(m)]
    # entre las del usuario también puede haber un traje de playa: a Yuki (26-12-2026) el bikini y la camisa atada le entraban
    # como ropa de siempre junto al uniforme
    de_playa = [m for m in suyas if any(BANO.search(t) for t in todas[m])]
    if de_playa and len(de_playa) * 2 < len(suyas):
        suyas = [m for m in suyas if m not in de_playa]
    propias = set().union(*(todas[m] for m in suyas)) if suyas else set()
    if len(fuente) < 2 and not suyas:
        return fuente, []
    principales = [m for m in fuente if m.name.lower().startswith(PRINCIPAL)]
    if suyas:
        ancla = propias
    elif principales:   # la página oficial dice cuál es (Shirakami Fubuki, 24-12-2026: doce trajes con el mismo peso)
        return principales, []
    elif len(fuente) == 2:
        resto = [prendas(m) for m in dict.fromkeys(muestras) if m not in fuente]
        ancla = todas[max(fuente, key=lambda m: sum(parecido(todas[m], r) for r in resto))]
    else:
        def iguales(m):
            return sum(parecido(todas[m], todas[x]) >= TRAJE_PARECIDO for x in fuente)
        ancla = todas[max(fuente, key=lambda m: sum(parecido(todas[m], todas[x]) for x in fuente if x is not m))]
        resto = [prendas(m) for m in dict.fromkeys(muestras) if m not in fuente]
        if max(map(iguales, fuente)) * 2 < len(fuente) and len(resto) >= 10:
            # ningún traje es mayoría: decide el que más lleva en el resto del dataset
            ancla = todas[max(fuente, key=lambda m: sum(parecido(todas[m], r) for r in resto))]
    mismas = [m for m in fuente if m in suyas or m not in de_playa and mismo(todas[m], ancla)]
    otras = [m.name for m in fuente if m not in mismas]
    if otras and mismas:
        print(f"Con otro traje, no cuentan para la ropa de la ficha: {', '.join(otras)}.", flush=True)
        return mismas, sorted(propias)
    return fuente, sorted(propias)


def refs_del_traje(o, muestras):
    """Las referencias de las que salen los rasgos. Con dos de trajes distintos cada una vale por mayoría y el peinado del
    traje alternativo quedaba fijo (Suou Yuki, 23-12-2026: «ponytail» y «twintails» juntos): va solo la del principal."""
    refs = [m for m in muestras if referencia(m)]
    return un_solo_traje(o, refs, muestras)[0] if len(refs) == 2 else refs


def sin_color_del_usuario(refs, etiquetas, grupo):
    """¿El diseño que pasó el usuario muestra esa prenda y el etiquetador no le dio color? Entonces el color de otra lámina no
    alcanza para negar el del fan art: la corbata azul de Nowa (26-12-2026) fue al negativo porque otra lámina la trae roja."""
    de_ella = [t for m, e in zip(refs, etiquetas) if del_usuario(m) for t in e if grupo_ropa(t) == grupo]
    return bool(de_ella) and not any(color_prenda(t) for t in de_ella)


PARTE_DE_ABAJO = re.compile(r"(?:^|_)(?:skirt|miniskirt|shorts|pants|trousers|jeans|socks|kneehighs|thighhighs|pantyhose|leggings|"
                            r"tights|shoes|footwear|loafers|boots|sneakers|uwabaki|mary_janes|sandals|heels)$")
ENTEROS = re.compile(r"(?:^|_)(?:dress|kimono|leotard|swimsuit|bikini|bodysuit|robe|jumpsuit)$")


def parte_de_abajo(ropa, otras):
    """Un retrato no muestra la falda ni las medias: si la ropa del diseño no tiene nada de la cintura para abajo, sale de la
    lámina oficial del mismo uniforme. A Nowa (26-12-2026) la falda celeste le quedaba «fuera, por no estar en el diseño»."""
    suya = {clave(t) for t in ropa}
    if len(suya) < 3 or any(PARTE_DE_ABAJO.search(t) or ENTEROS.search(t) for t in suya):
        return []
    mejor = []
    for texto in otras:
        prendas = [t for t in dict.fromkeys(clave(x) for x in texto.split(",")) if es_prenda(t)]
        abajo = [t for t in prendas if PARTE_DE_ABAJO.search(t)]
        mismo = len(suya & set(prendas)) >= 3 or "school_uniform" in prendas and len(suya & set(prendas)) >= 2
        if mismo and not any(ENTEROS.search(t) for t in prendas) and len(abajo) > len(mejor):
            mejor = abajo
    return mejor


def ropa_del_diseno(o, muestras):
    """La ropa del diseño original: lo que muestran las imágenes oficiales del personaje (fichas de la web, las del
    usuario) o, sin ellas, la mitad de tres o más capturas del anime. Con eso, la ropa de la ficha es la del anime:
    las prendas que solo trae el fan art (el uniforme de verano, una pollera de otro color) salen."""
    disenos = [m for m in muestras if m.name.lower().startswith(("oficial-web-", "oficial-anime-", "referencia-"))
               and m not in DEGRADADAS]
    capturas = [m for m in muestras if captura(m) and m not in disenos]
    fuente = disenos or (capturas if len(capturas) >= 3 else [])
    if not fuente:
        return []
    fuente, propias = un_solo_traje(o, fuente, muestras)
    textos = [descripcion(m, o.disparador, o.base_texto) for m in fuente]
    ropa = [t for t in _mayoria(textos, o.disparador) if es_prenda(t)]
    # lo que muestran las imágenes del diseño que pasó el usuario es del traje aunque el resto no lo vea (los zapatos
    # de Alina Clover, 22-12-2026, salían «fuera, por no estar en el diseño»)
    ropa += [t for t in propias if t not in ropa]
    # un busto no muestra la falda ni las medias: si los demás son el mismo traje recortado, manda la lámina más completa
    conjuntos = [{clave(t) for t in texto.split(",") if es_prenda(clave(t))} for texto in textos]
    entera = max(range(len(textos)), key=lambda i: len(conjuntos[i]))
    recortes = [c for i, c in enumerate(conjuntos) if i != entera and mismo_recortado(c, conjuntos[entera])
                and len(c) * 3 <= len(conjuntos[entera]) * 2]
    if recortes and len(recortes) * 2 >= len(textos) - 1:
        ropa += [t for t in (clave(x) for x in textos[entera].split(",")) if es_prenda(t) and t not in ropa]
    # lo que el etiquetador pierde en algunas imágenes del diseño, pero ve en un tercio de ellas y en buena parte del
    # dataset, también es del traje: la diadema de Snow Miku 2027 estaba en 3 de 7 y en 15 de 18, y quedaba afuera
    veces = Counter(t for texto in textos for t in {x.strip().lower() for x in texto.split(",")} if t)
    todas = [{x.strip().lower() for x in descripcion(m, o.disparador, o.base_texto).split(",")} for m in muestras]
    ropa += [t for t, n in veces.most_common() if t not in ropa and es_prenda(t) and n >= 2 and n * 3 >= len(textos)
             and sum(t in e for e in todas) * 5 >= len(todas) * 2]
    ropa += [t for t in parte_de_abajo(ropa, [descripcion(m, o.disparador, o.base_texto) for m in disenos if m not in fuente])
             if t not in ropa]
    # «black_shirt» y «black_dress» de la misma lámina: es el vestido visto en un busto, no dos prendas
    ropa = [t for t in ropa if not (clave(t).endswith("_shirt") and clave(t)[:-5] + "dress" in {clave(x) for x in ropa})]

    def claves(m):
        return {clave(t) for t in descripcion(m, o.disparador, o.base_texto).split(",")}
    a_mano = prendas_a_mano(ropa, [claves(m) for m in dict.fromkeys(fuente)],
                            [claves(m) for m in dict.fromkeys(muestras) if m.name.lower().startswith("danbooru-")])
    return [*ropa[:MAXIMO_ROPA - len(a_mano)], *a_mano]


CALZADO_RGB = {"black": (38, 36, 40), "brown": (98, 72, 58), "white": (232, 232, 236), "red": (170, 40, 45),
               "blue": (55, 80, 160), "pink": (232, 160, 185), "grey": (135, 135, 142)}
LAZOS = re.compile(r"^(?:(?:black|white|red|pink|blue|purple|yellow|green)_)?(?:neck_)?(bow|bowtie|ribbon)$")


def color_calzado(pixeles, colores):
    """De los colores que el etiquetador le puso al calzado, el que de verdad tiene: la parte baja de la figura, de
    cuerpo entero, contra cada color. "" si no se puede decir."""
    import numpy as np
    figura = figura_de(pixeles)
    filas = np.flatnonzero(figura.sum(1) > 2)
    if len(filas) < 200:
        return ""
    alto = filas[-1] - filas[0]
    zona = slice(filas[-1] - int(alto * 0.10), filas[-1] + 1)
    puntos = pixeles[zona][figura[zona]].astype(np.float32)
    if len(puntos) < 100:
        return ""
    centro = np.median(puntos, axis=0)
    # el brillo cambia con la sombra; el tono (la diferencia entre canales) es lo que separa un marrón de un negro
    def lejos(color):
        ideal = np.array(CALZADO_RGB[color], dtype=np.float32)
        tono = (centro - centro.mean()) - (ideal - ideal.mean())
        return float(np.abs(tono).sum() * 2 + abs(centro.mean() - ideal.mean()) * 0.5)
    return min(colores, key=lejos)


ADORNO_SUELTO = re.compile(r"(?:(?:^|_)(?:earrings|necklace|pendant|chain|jewelry|bracelet|brooch|wrist_cuffs)|^(?:black_|leather_|spiked_|belt_)?collar)$")


def con_el_mismo_traje(disenos, resto):
    """De las etiquetas del resto, las que muestran el traje del diseño: tres prendas concretas en común o más."""
    veces = Counter(t for e in disenos for t in e if es_prenda(t) and t not in GENERICAS_ROPA)
    suyas = {t for t, n in veces.items() if n * 2 >= len(disenos)}
    return [e for e in resto if len(suyas & e) >= min(3, max(2, len(suyas)))]


def adornos_sin_respaldo(disenos, resto):
    """Adornos que el etiquetador vio en la mitad o menos de las láminas y que casi nadie más dibuja con ese mismo traje.
    Ani (26-12-2026): cadena, collar con hebilla y cruces, cada uno en una sola lámina y en 1 a 3 de 33 imágenes; la LoRA se
    probaba y se medía con ellos puestos."""
    mismas = con_el_mismo_traje(disenos, resto)
    if len(disenos) < 3 or len(mismas) < 10:
        return []
    fuera = []
    for t in sorted({t for e in disenos for t in e if ADORNO_SUELTO.search(t)}):
        if sum(t in e for e in disenos) * 2 <= len(disenos) and sum(t in e for e in mismas) * 20 < len(mismas) * 3:
            fuera.append(t)
    return fuera


def prendas_a_mano(ropa, disenos, humanas):
    """Lo que el etiquetador automático no ve en las láminas y la gente sí etiqueta: la prenda que lleva la mitad de las
    imágenes de Danbooru con ese mismo traje. A Ani le faltaban el corsé y las cintas de los brazos."""
    mismas = con_el_mismo_traje(disenos, humanas)
    if len(ropa) < 4 or len(mismas) < 10:
        return []
    puestos = {grupo_ropa(clave(t)) for t in ropa} - {None, ""}
    tiene = {clave(t) for t in ropa}
    veces = Counter(t for e in mismas for t in e if es_prenda(t))
    return [t for t, n in veces.most_common() if n * 2 >= len(mismas) and t not in tiene and t not in GENERICAS_ROPA
            and t not in RASGOS_FALSOS and not circunstancial(t) and not grupo_ropa(t) in puestos
            and not any(x.endswith("_" + t) for x in tiene) and not LAZOS.match(t)][:5]


def ropa_falsa(muestras):
    """Prendas que el etiquetador (o Gemini) le puso al diseño original y no son: dos colores para el mismo calzado, y
    un moño que ninguna otra imagen del personaje tiene. Lululee Ashford (21-12-2026): botas marrones también como
    «black_footwear» y «bow» por los cordones del pecho; la ficha y la LoRA le dibujaban un moño rojo."""
    import numpy as np

    def etiquetas(m):
        archivo = m.with_suffix(".txt")
        texto = archivo.read_text(encoding="utf-8-sig") if archivo.is_file() else ""
        return {clave(t) for t in texto.replace("\n", ",").split(",") if t.strip()}
    unicas = list(dict.fromkeys(muestras))
    disenos = [m for m in unicas if m.name.lower().startswith(("oficial-web-", "oficial-anime-", "referencia-"))
               and m not in DEGRADADAS]
    if not disenos:
        return []
    de_diseno, falsas = {m: etiquetas(m) for m in disenos}, []
    votos, colores = Counter(), set()
    for m, suyas in de_diseno.items():
        propios = {t[:-9] for t in suyas if t.endswith("_footwear") and t[:-9] in CALZADO_RGB}
        if len(propios) < 2 or "multiple_views" in suyas:
            continue
        colores |= propios
        gana = color_calzado(np.asarray(imagen_rgb(m)), sorted(propios)) if "full_body" in suyas else ""
        if gana:
            votos[gana] += 1
    if votos:
        falsas += [f"{c}_footwear" for c in sorted(colores) if c != votos.most_common(1)[0][0]]
    resto = [etiquetas(m) for m in unicas if m not in disenos]
    if len(resto) >= 10:
        for t in sorted({t for suyas in de_diseno.values() for t in suyas if LAZOS.match(t)}):
            palabra = LAZOS.match(t).group(1)
            if sum(any(palabra in x.split("_") for x in e) for e in resto) * 10 < len(resto):
                falsas.append(t)
    falsas += [t for t in adornos_sin_respaldo(list(de_diseno.values()), resto) if t not in falsas]
    return falsas


PISO_COLOR, VENTAJA_COLOR, PARTE_COLOR = 0.08, 2.0, 0.03


def parte_de_color(pixeles, color):
    """Qué parte de la figura es de ese color, comparada con la paleta de CALZADO_RGB."""
    import numpy as np
    puntos = pixeles[figura_de(pixeles)][::7].astype(np.float32)
    nombres = list(CALZADO_RGB)
    if color not in nombres or not len(puntos):
        return 0.0
    ideales = np.array([CALZADO_RGB[c] for c in nombres], np.float32)
    media, medias = puntos.mean(1, keepdims=True), ideales.mean(1, keepdims=True)
    lejos = np.abs((puntos - media)[:, None] - (ideales - medias)[None]).sum(2) * 2 + np.abs(media - medias.T) * 0.5
    return float((lejos.argmin(1) == nombres.index(color)).mean())


def colores_prendas(o, muestras):
    """El color de cada prenda del diseño que quedó sin él: «belt» → brown_belt. El etiquetador mira el cuerpo entero y
    por partes, y los píxeles confirman que ese color está. Es lo que aporta Gemini cuando responde; esto anda siempre."""
    import numpy as np
    COLOR_ROPA.clear()
    disenos = [m for m in dict.fromkeys(muestras) if m not in DEGRADADAS
               and m.name.lower().startswith(("oficial-web-", "oficial-anime-", "referencia-"))
               and "full_body" in {clave(t) for t in descripcion(m, o.disparador, o.base_texto).split(",")}][:6]
    if not disenos:
        return []
    try:
        wd = etiquetador_wd(o)
        for m in disenos:
            tiene = {clave(t) for t in descripcion(m, o.disparador, o.base_texto).split(",")}
            pixeles = np.asarray(imagen_rgb(m))
            figura = figura_de(pixeles)
            filas, columnas = np.flatnonzero(figura.any(1)), np.flatnonzero(figura.any(0))
            if len(filas) < 300:
                continue
            recorte = pixeles[filas[0]:filas[-1] + 1, columnas[0]:columnas[-1] + 1]
            alto = len(recorte)
            partes = [recorte, recorte[:int(alto * .55)], recorte[int(alto * .2):int(alto * .75)], recorte[alto // 2:]]
            probs = np.max([wd.probabilidades(np.ascontiguousarray(p)) for p in partes], axis=0)
            halladas = {}
            for nombre, categoria, p in zip(wd.nombres, wd.categorias, probs):
                color = color_prenda(nombre) if categoria == 0 and p >= PISO_COLOR / VENTAJA_COLOR else ""
                prenda = nombre[len(color) + 1:] if color else ""
                if prenda in tiene and es_prenda(prenda) and nombre not in RASGOS_FALSOS:
                    halladas.setdefault(prenda, []).append((float(p), nombre, color))
            nuevas = []
            for prenda, lista in halladas.items():
                lista.sort(reverse=True)
                if any(nombre in tiene for _, nombre, _ in lista) or lista[0][0] < PISO_COLOR:
                    continue
                if len(lista) > 1 and lista[0][0] < VENTAJA_COLOR * lista[1][0]:
                    continue   # dos colores parejos: no se adivina
                if parte_de_color(recorte, lista[0][2]) >= PARTE_COLOR:
                    nuevas.append(lista[0][1])
            if nuevas:
                COLOR_ROPA[m] = nuevas
        del wd
        gc.collect()
    except Exception as error:  # noqa: BLE001 — sin el etiquetador quedan las etiquetas que ya había
        print(f"Sin medir los colores de las prendas: {error}", flush=True)
    return list(dict.fromkeys(t for lista in COLOR_ROPA.values() for t in lista))


INTERIOR_MINIMO = 0.03   # parte de la zona del cuello pintada de ese color para contarla


def tono_de(rgb):
    """El color de TONOS de un RGB, o "" si es un gris."""
    import colorsys
    h, s, v = colorsys.rgb_to_hsv(*(float(c) / 255 for c in rgb))
    if s < .15 or v < .15:
        return ""
    return next((c for c, (d, a) in TONOS.items() if (d <= h * 360 < a if d < a else h * 360 >= d or h * 360 < a)), "")


def interior_por_descarte(textos, arriba):
    """Con el interior tapado por el pelo de afuera (el rubio de Moona asoma recién en la cintura): si las imágenes del diseño
    nombran dos colores de pelo y el de arriba, medido, es uno, el interior es el otro. textos: las etiquetas de cada una."""
    veces = Counter(c for t in textos for c in {color_de(e) for e in t if re.fullmatch(r"[a-z]+(_[a-z]+)?_hair", e)} if c)
    dos = [c for c, n in veces.items() if n * 2 > len(textos)]
    return next(c for c in dos if c != arriba) if len(dos) == 2 and arriba in dos else ""


def color_interior(o, muestras):
    """El color del interior del pelo en el arte oficial, como frase («blue inner hair»), o "". Danbooru solo dice
    colored_inner_hair, sin el color: el de Alina Clover es azul y salía violáceo en Anima y turquesa en WAI. Se mide a los
    costados del cuello, sin la cara ni lo que es del color del pelo de arriba, y lo tiene que decir la mayoría."""
    import numpy as np
    COLOR_INTERIOR["valor"] = ""
    disenos = [m for m in dict.fromkeys(muestras) if referencia(m) or del_anime(m)]
    textos = {m: {clave(t) for t in descripcion(m, o.disparador, o.base_texto).split(",")} for m in disenos}
    con = [m for m in disenos if "colored_inner_hair" in textos[m] and m not in DEGRADADAS][:16]
    if not con:
        return ""
    votos, medidas, afuera = Counter(), 0, Counter()
    try:
        carpeta = herramientas(o)   # suma sus librerías (cv2)
        import cv2
        from identificar_imagen import CarasYolo
        detector = CarasYolo(carpeta / "modelos" / "caras_yolo")
        for m in con:
            rgb = np.array(imagen_rgb(m))
            caras = detector.caras(rgb)
            if not caras:
                continue
            x, y, w, h = max(caras, key=lambda c: c[2] * c[3])
            if w < 60:
                continue
            arriba = rgb[max(0, int(y - .1 * h)):max(1, int(y + .12 * h)), max(0, int(x + .2 * w)):int(x + .8 * w)]
            if not arriba.size:
                continue
            base = np.median(arriba.reshape(-1, 3), axis=0)
            y0, x0 = max(0, int(y + .55 * h)), max(0, int(x - .35 * w))
            zona = rgb[y0:int(y + 1.4 * h), x0:int(x + 1.35 * w)]
            hsv = cv2.cvtColor(zona, cv2.COLOR_RGB2HSV).astype(int)
            sirve = (hsv[..., 1] > 50) & (hsv[..., 2] > 40) & (np.abs(zona.astype(int) - base).max(2) > 30)
            sirve[:max(0, int(y + .95 * h) - y0), max(0, int(x + .1 * w) - x0):max(0, int(x + .9 * w) - x0)] = False
            tono, partes = hsv[..., 0] * 2, {}
            propio = tono_de(base)
            afuera[propio] += 1
            rueda = list(TONOS)
            vecinos = {rueda[(rueda.index(propio) + k) % len(rueda)] for k in (-1, 1)} if propio else set()
            otro = any(color_de(t) not in ("", propio) for t in textos[m] if re.fullmatch(r"[a-z]+(_[a-z]+)?_hair", t))
            for color, (desde, hasta) in TONOS.items():
                # la sombra del pelo de afuera no es el interior: la ficha de Moona, violeta por fuera y rubia por dentro,
                # salía al revés (24-12-2026)
                if otro and (color == propio or color in vecinos and not any(color_de(t) == color for t in textos[m]
                                                                              if t.endswith("_hair"))):
                    continue
                # la piel es roja y naranja: ahí solo vale si el etiquetador también vio ese color en el pelo
                nombres = {color, "blonde"} if color == "yellow" else {color}
                if color in ("red", "orange", "yellow") and not any(f"{n}_hair" in textos[m] for n in nombres):
                    continue
                en = (tono >= desde) & (tono < hasta) if desde < hasta else (tono >= desde) | (tono < hasta)
                partes[color] = float((en & sirve).mean())
            medidas += 1
            color = max(partes, key=partes.get)
            if partes[color] >= INTERIOR_MINIMO:
                votos[color] += 1
        del detector
        gc.collect()
    except Exception as error:  # noqa: BLE001 — sin las herramientas queda sin nombrar, como antes
        print(f"Sin medir el color interior del pelo: {error}", flush=True)
        return ""
    if votos:
        color, n = votos.most_common(1)[0]
        segundo = max((v for c, v in votos.items() if c != color), default=0)
        if n >= 2 and n >= max(0.5 * medidas, 2 * segundo) or n == medidas == 1 and del_usuario(con[0]):
            COLOR_INTERIOR["valor"] = f"{'blonde' if color == 'yellow' else color} inner hair"
    if not COLOR_INTERIOR["valor"] and afuera:
        arriba, n = afuera.most_common(1)[0]
        color = interior_por_descarte([textos[m] for m in con], arriba) if n * 2 > medidas else ""
        if color:
            COLOR_INTERIOR["valor"] = f"{'blonde' if color == 'yellow' else color} inner hair"
    return COLOR_INTERIOR["valor"]


# Adornos chicos del traje: en la imagen entera (el etiquetador la ve a 448 px) el broche con gema del moño de Alina
# Clover daba 4-14 % y en un recorte del cuello, 61-73 %. Sin nombre, la LoRA no lo dibujaba (22-12-2026).
ADORNO = re.compile(r"^(?:(?:%s|heart|star|flower|butterfly|wing|cross|crescent)_)?(?:brooch|pendant|gem|bell|jingle_bell|"
                    r"neck_bell|necklace|choker|belt_buckle|buckle|o-ring_belt|o-ring_choker|pendant_choker|chest_jewel|"
                    r"medal|tassel|belt|belt_pouch|center_frills|epaulettes|aiguillette)$" % "|".join(COLORES_ROPA))
PISO_ADORNO, PISO_ADORNO_OTRA = 0.55, 0.3   # en el mejor recorte y en otro con distinto encuadre: uno solo se equivoca
PISO_ADORNO_MUESTRA = 0.35                  # en la muestra ya se sabe qué buscar
CARA_ADORNO = 48                            # con la cara más chica no hay qué ampliar


def adornos_en(pixeles, wd, caras):
    """{adorno: (mejor, segunda)} certeza en recortes ampliados del cuello, el pecho y la cintura, ubicados por la cara."""
    import numpy as np
    from PIL import Image
    caja = caja_cara(pixeles, caras)
    if not caja or caja[2] < CARA_ADORNO:
        return {}
    x, y, w = caja
    alto, ancho = pixeles.shape[:2]
    halladas = {}
    # (arriba, lado) en anchos de cara
    for arriba, lado in ((0.8, 1.3), (0.7, 1.7), (0.9, 2.2), (2.0, 2.0), (2.2, 2.4)):
        n = int(min(lado * w, alto, ancho))
        y0 = int(y + arriba * w)
        if y0 + 0.75 * n > alto:
            continue   # esa parte del cuerpo no entró en la imagen
        x0, y0 = int(max(0, min(ancho - n, x + w / 2 - n / 2))), max(0, min(alto - n, y0))
        recorte = Image.fromarray(pixeles[y0:y0 + n, x0:x0 + n]).resize((640, 640), Image.Resampling.LANCZOS)
        for nombre, categoria, p in zip(wd.nombres, wd.categorias, wd.probabilidades(np.asarray(recorte))):
            if categoria == 0 and ADORNO.search(clave(nombre)):
                halladas.setdefault(clave(nombre), []).append(float(p))
    return {t: tuple((sorted(ps, reverse=True) + [0.0])[:2]) for t, ps in halladas.items()}


ADORNO_COLOR = re.compile(r"^(?:%s)_(?:bow|ribbon)$" % "|".join(COLORES_ROPA))
PISO_PELO, VENTAJA_PELO = 0.35, 0.15


def adornos_pelo(o, muestras):
    """Los moños y cintas de color que van en el pelo. Danbooru los llama igual que a los del cuello («red_bow») y se
    tomaban por ropa: los moños rojos de Laila terminaron en el negativo (23-12-2026). El etiquetador mira aparte la
    cabeza y el cuerpo del diseño, y manda donde se ve. Llena ADORNO_PELO y devuelve los nombres nuevos."""
    import numpy as np
    from PIL import Image
    ADORNO_PELO.clear()
    disenos = [m for m in dict.fromkeys(muestras) if referencia(m)]
    disenos = sorted(disenos, key=lambda m: not del_usuario(m))
    con = []
    for m in disenos:
        tiene = {clave(t) for t in descripcion(m, o.disparador, o.base_texto).split(",")}
        if tiene & {"hair_bow", "hair_ribbon"} and any(ADORNO_COLOR.match(t) for t in tiene):
            con.append((m, tiene))
    if not con:
        return []
    colores = {color_prenda(t) for _, tiene in con for t in tiene if ADORNO_COLOR.match(t)}
    cabeza, cuerpo, pelo, medidas = Counter(), Counter(), Counter(), 0
    try:
        from identificar_imagen import CarasYolo
        wd = etiquetador_wd(o)
        caras = CarasYolo(herramientas(o) / "modelos" / "caras_yolo")

        def ver(rgb, x0, y0, x1, y1):
            alto, ancho = rgb.shape[:2]
            zona = rgb[int(max(0, y0)):int(min(alto, y1)), int(max(0, x0)):int(min(ancho, x1))]
            if min(zona.shape[:2]) < 24:
                return Counter()
            zona = Image.fromarray(zona).resize((448, max(64, int(448 * zona.shape[0] / zona.shape[1]))),
                                                Image.Resampling.LANCZOS)
            return Counter({clave(n): float(p) for n, c, p in
                            zip(wd.nombres, wd.categorias, wd.probabilidades(np.asarray(zona))) if c == 0})
        for m, _ in con[:6]:
            rgb = np.array(imagen_rgb(m))
            caja = caja_cara(rgb, caras)
            if not caja or caja[2] < CARA_ADORNO:
                continue
            x, y, w = caja
            medidas += 1
            # la cabeza sin nada por debajo del mentón y cada costado, donde cuelgan las coletas; el cuello y el pecho
            arriba = [ver(rgb, x - .8 * w, y - .8 * w, x + 1.8 * w, y + .95 * w),
                      ver(rgb, x - 1.1 * w, y - .6 * w, x + .15 * w, y + 1.3 * w),
                      ver(rgb, x + .85 * w, y - .6 * w, x + 2.1 * w, y + 1.3 * w)]
            abajo = ver(rgb, x - .15 * w, y + 1.02 * w, x + 1.15 * w, y + 2.4 * w)
            for color in colores:
                # moño o cinta, el etiquetador duda entre los dos: lo que dice dónde va es el color
                cabeza[color] += max(z[f"{color}_{tipo}"] for z in arriba for tipo in ("bow", "ribbon"))
                cuerpo[color] += max(abajo[f"{color}_{tipo}"] for tipo in ("bow", "ribbon"))
            for tipo in ("bow", "ribbon"):
                pelo[tipo] += max(z[f"hair_{tipo}"] for z in arriba)
        wd = caras = None
        gc.collect()
    except Exception as error:  # noqa: BLE001 — sin las herramientas quedan como estaban
        print(f"Sin separar los moños del pelo: {error}", flush=True)
        return []
    for color in cabeza:
        en_pelo, en_ropa = cabeza[color] / medidas, cuerpo[color] / medidas
        if en_pelo >= PISO_PELO and en_pelo >= en_ropa + VENTAJA_PELO:
            tipo = "bow" if pelo["bow"] >= pelo["ribbon"] else "ribbon"
            for t in ("bow", "ribbon"):
                ADORNO_PELO[f"{color}_{t}"] = f"{color.replace('_', ' ')} hair {tipo}"
    return sorted(set(ADORNO_PELO.values()))


# prendas de las que se lleva una sola: con dos colores a la vez, el segundo es la sombra o una duda del etiquetador
PRENDA_UNICA = re.compile(r"^(pantyhose|thighhighs|kneehighs|socks|leggings|footwear|shoes|boots|loafers|skirt|shirt|dress|"
                          r"jacket|coat|gloves|necktie|bowtie|shorts|pants|cardigan|sweater|hoodie|blazer)$")


def un_color_por_prenda(o, muestras):
    """La misma prenda con dos colores en el diseño («white_pantyhose» y «grey_pantyhose», la sombra de unas medias
    blancas: Laila, 23-12-2026): queda el más visto y, si empatan, el que el etiquetador da más seguro (los .txt van de
    la más segura a la menos). Llena COLOR_SOBRA y devuelve los que salen."""
    COLOR_SOBRA.clear()
    veces, primero, juntos = Counter(), Counter(), Counter()
    for m in dict.fromkeys(m for m in muestras if referencia(m)):
        prendas = {}
        for t in descripcion(m, o.disparador, o.base_texto).split(","):
            t = clave(t)
            color = color_prenda(t)
            if color and PRENDA_UNICA.match(t[len(color) + 1:]):
                prendas.setdefault(t[len(color) + 1:], []).append(t)
        for lista in prendas.values():
            veces.update(lista)
            primero[lista[0]] += 1
            juntos.update((a, b) for a in lista for b in lista if a != b)
    for (a, b), n in juntos.items():
        # de dos colores de verdad (medias distintas) no son: ahí el diseño dice «mismatched_»
        if (veces[a], primero[a]) > (veces[b], primero[b]) and n * 2 >= veces[b]:
            COLOR_SOBRA[b] = a
    if any("mismatched" in clave(t) or "asymmetrical" in clave(t) for m in muestras if referencia(m)
           for t in descripcion(m, o.disparador, o.base_texto).split(",")):
        COLOR_SOBRA.clear()
    return sorted(COLOR_SOBRA)


def adornos_del_diseno(o, muestras):
    """Suma a las descripciones del arte oficial los adornos chicos que el etiquetador pierde en la imagen entera. De ahí
    llegan al entrenamiento, a los recortes y a la ropa de la ficha. Devuelve los sumados."""
    import numpy as np
    disenos = [m for m in dict.fromkeys(muestras) if m not in DEGRADADAS
               and m.name.lower().startswith(("oficial-web-", "oficial-anime-", "referencia-"))]
    disenos = sorted(disenos, key=lambda m: not del_usuario(m))[:8]
    sumados = Counter()
    try:
        if not disenos:
            return []
        from identificar_imagen import CarasYolo
        wd = etiquetador_wd(o)
        caras = CarasYolo(herramientas(o) / "modelos" / "caras_yolo")
        for m in disenos:
            tiene = {clave(t) for t in descripcion(m, o.disparador, o.base_texto).split(",")}
            vistos = {t: v for t, v in adornos_en(np.array(imagen_rgb(m)), wd, caras).items()
                      if t not in tiene and t not in RASGOS_FALSOS}
            nuevos = [t for t, (mejor, otra) in vistos.items() if mejor >= PISO_ADORNO and otra >= PISO_ADORNO_OTRA]
            # «belt» no aporta nada si la descripción ya dice black_belt
            nuevos = [t for t in nuevos if not any(x.endswith("_" + t) for x in tiene | set(nuevos))]
            if nuevos:
                COLOR_ROPA[m] = [*COLOR_ROPA.get(m, ()), *nuevos]
                sumados.update(nuevos)
        del wd, caras
        gc.collect()
    except Exception as error:  # noqa: BLE001 — sin las herramientas quedan las etiquetas que ya había
        print(f"Sin buscar los adornos chicos: {error}", flush=True)
    return [t for t, _ in sumados.most_common()]


def traje_de_siempre(o, refs, fan):
    """Las prendas del traje de siempre cuando la única o las dos láminas oficiales muestran otro, o []. Vignette (26-12-2026):
    una lámina con campera verde y 35 de 60 imágenes con el uniforme del anime; la ficha quedaba con la campera y el uniforme
    iba al negativo. Hace falta que la mitad del resto lleve el mismo conjunto, con sus colores. Sin ninguna lámina alcanza con
    dos de cada cinco: a Raphiel le quedaba «long_sleeves, white_shirt»."""
    if len(refs) > 2 or len(fan) < 10 or any(del_usuario(m) for m in refs):
        return []
    textos = [descripcion(m, o.disparador, o.base_texto) for m in fan]
    # el conjunto se reconoce por su prenda más repetida; el resto sale de las imágenes que la llevan
    veces = Counter(t for x in textos for t in {y.strip().lower() for y in x.split(",")} if t)
    ancla = next((t for t, n in veces.most_common() if n * (2 if refs else 2.5) >= len(textos) and not circunstancial(t)
                  and es_prenda(t) and "sleeve" not in t and clave(t) not in GENERICAS_ROPA), "")
    con_ella = [x for x in textos if ancla and ancla in {t.strip().lower() for t in x.split(",")}]
    comunes = [t for t in _mayoria(con_ella, o.disparador) if es_prenda(t)] if con_ella else []
    # un busto no muestra la pollera: la prenda de color cuenta contra las imágenes donde se ve algo de esa zona
    vistas = [{t.strip().lower() for t in x.split(",")} for x in con_ella]
    for t, n in Counter(t for v in vistas for t in v if t and es_prenda(t) and color_prenda(clave(t))).most_common():
        zona = grupo_ropa(clave(t))
        se_ve = sum(any(grupo_ropa(clave(x)) == zona for x in v) for v in vistas) if zona else 0
        if t not in comunes and n * 2 >= se_ve and se_ve * 3 >= len(vistas) and se_ve:
            comunes.append(t)
    comunes = sin_genericas(comunes)[:MAXIMO_ROPA]
    if len(comunes) < 4 or sum(bool(color_prenda(clave(t))) for t in comunes) < 2:
        return []
    if not refs:
        return comunes
    suyas = {clave(t) for m in refs for t in descripcion(m, o.disparador, o.base_texto).split(",") if es_prenda(clave(t))}
    claves = {clave(t) for t in comunes}
    # una lámina de busto muestra poco, pero lo que muestra es del traje: eso no es otro traje
    return comunes if len(suyas) >= 4 and len(suyas & claves) * 2 < min(len(suyas), len(claves)) else []


def ficha_fiel(o, muestras):
    """Corrige la ficha contra las referencias del diseño original (las del anime si hay): saca de las etiquetas la
    ropa del fan art que el diseño contradice y la deja en o.ropa_negativo; los colores de ojos del fan art que no son
    el del diseño van a o.negativo_extra. Si hay imágenes oficiales del diseño, la ropa es la de ellas."""
    o.ropa_negativo, o.negativo_extra = [], []
    o.ropa_oficial = ropa_del_diseno(o, muestras)
    if o.ropa_oficial:
        oficial = set(o.ropa_oficial)
        # con el diseño completo a la vista (4 prendas o más) manda solo él; con un retrato o un busto, lo que muestra
        # se suma y el resto queda como estaba
        sacadas = [t for t in o.etiquetas if es_prenda(t) and t not in oficial] if len(oficial) >= 4 else []
        o.etiquetas = [t for t in o.etiquetas if t not in sacadas]
        o.etiquetas += [t for t in o.ropa_oficial if t not in o.etiquetas]
        nota = f"Ropa del diseño original: {', '.join(o.ropa_oficial)}."
        if sacadas:
            nota += f" Fuera, por no estar en el diseño: {', '.join(sacadas)}."
        o.notas.append(nota)
        print(nota, flush=True)
    refs = [m for m in muestras if referencia(m)]
    fan = [m for m in muestras if not fiel(m)]
    if not fan:
        return
    siempre = [] if o.ropa_oficial else traje_de_siempre(o, refs, fan)
    if siempre:
        o.etiquetas = [t for t in o.etiquetas if not es_prenda(clave(t))] + siempre
        nota = (("La lámina oficial muestra otro traje: el" if refs else "Sin láminas oficiales, el traje")
                + f" original es el que más lleva, {', '.join(siempre)}.")
        o.notas.append(nota)
        print(nota, flush=True)
    if not refs:
        return
    de_refs = [{clave(t) for t in descripcion(m, o.disparador, o.base_texto).split(",") if t.strip()} for m in refs]
    crudas = []
    for m in fan:
        archivo = m.with_suffix(".txt")
        texto = archivo.read_text(encoding="utf-8-sig") if archivo.is_file() else ""
        crudas.append({clave(t) for t in texto.replace("\n", ",").split(",") if t.strip()} - set(ADORNO_PELO))
    cuenta = Counter(t for etiquetas in crudas for t in etiquetas)
    oficiales = set().union(*de_refs)
    for t, n in cuenta.most_common() if not siempre else ():
        g = grupo_ropa(t)
        if not g or n < PARTE_FAN_CONTRADICE * len(fan) or t in oficiales:
            continue
        con_grupo = [r for r in de_refs if any(grupo_ropa(x) == g for x in r)]
        if not con_grupo:
            continue   # ninguna referencia muestra esa prenda (un retrato no dice nada de las medias)
        del_diseno = {x for r in con_grupo for x in r if grupo_ropa(x) == g}
        colores = {color_prenda(x) for x in del_diseno if color_prenda(x)}
        if g == "cuello":   # el moño de una gargantilla es del color de ella: «green_bow» de Kiara es oficial
            colores |= {color_prenda(x) for r in con_grupo for x in r
                        if color_prenda(x) and re.search(r"_(choker|ribbon)$", x) and "hair" not in x}
        tipos = {tipo_ropa(x, g) for x in del_diseno} - {""}
        contradice = ((color_prenda(t) and colores and not sin_color_del_usuario(refs, de_refs, g) and color_prenda(t) not in colores)
                      or (tipo_ropa(t, g) and tipos and tipo_ropa(t, g) not in tipos)
                      or bool(ESTADO_ROPA.search(t)))
        if contradice:
            o.ropa_negativo.append(t)
    if COLOR_OJOS["valor"]:
        ojos = Counter(t for etiquetas in crudas for t in etiquetas if t.endswith("_eyes") and color_de(t))
        # si el arte oficial también los tiene (rosa violáceo: pink_eyes y purple_eyes), negarlo los aleja del diseño
        del_oficial = set()
        for m in refs:
            archivo = m.with_suffix(".txt")
            if archivo.is_file():
                del_oficial |= {clave(t) for t in archivo.read_text(encoding="utf-8-sig").replace("\n", ",").split(",")}
        o.negativo_extra = [t for t, n in ojos.most_common() if t != COLOR_OJOS["valor"] and t not in del_oficial
                            and n >= PARTE_FAN_CONTRADICE * len(fan)][:2]
    if o.ropa_negativo:
        fuera = set(o.ropa_negativo)
        o.etiquetas = [t for t in o.etiquetas if clave(t) not in fuera]
        nota = f"Del fan art y no del diseño original (al negativo de ropa): {', '.join(o.ropa_negativo)}."
        o.notas.append(nota)
        print(nota, flush=True)
    if o.negativo_extra:
        print(f"Colores de ojos del fan art al negativo: {', '.join(o.negativo_extra)}.", flush=True)


def sin_memoria(error):
    texto = f"{type(error).__name__} {error}".lower()
    return "out of memory" in texto or "outofmemory" in texto


def preparar_imagen(imagen, lado, multiplo=16):
    """Conserva el encuadre con un presupuesto aproximado de lado² píxeles."""
    from PIL import Image, ImageOps
    with Image.open(imagen) as archivo:
        img = ImageOps.exif_transpose(archivo).convert("RGBA")
    ancho, alto = img.size
    escala = min(1.0, lado / (ancho * alto) ** 0.5, lado * 1.5 / max(ancho, alto))
    img = img.resize((max(1, round(ancho * escala)), max(1, round(alto * escala))),
                     Image.Resampling.LANCZOS)
    ancho, alto = img.size
    # Anima necesita dimensiones compatibles con el VAE y el tamaño de parche; WAI, con las dos reducciones del UNet (32).
    dimensiones = tuple(max(multiplo, ((n + multiplo - 1) // multiplo) * multiplo) for n in img.size)
    fondo = img.getpixel((0, 0))[:3] if img.getpixel((0, 0))[3] == 255 else (255, 255, 255)
    lienzo = Image.new("RGB", dimensiones, fondo)
    lienzo.paste(img, ((dimensiones[0] - ancho) // 2, (dimensiones[1] - alto) // 2), img.getchannel("A"))
    return lienzo


def liberar_comfy(puerto):
    try:
        cuerpo = json.dumps({"unload_models": True, "free_memory": True}).encode()
        pedido = urllib.request.Request(f"http://127.0.0.1:{puerto}/free", cuerpo,
                                        {"Content-Type": "application/json"})
        urllib.request.urlopen(pedido, timeout=10).read()
        time.sleep(3)
    except OSError:
        pass  # ComfyUI apagado: la GPU ya está libre


class VaeUnaVez:
    """El VAE, sin volver a codificar una imagen repetida: el dataset de Nao tenía 150 entradas y 60 imágenes."""
    def __init__(self, vae):
        self.vae, self.hechas = vae, {}

    def encode(self, imagen):
        clave_imagen = (imagen.data_ptr(), tuple(imagen.shape))   # las repetidas comparten la memoria
        if clave_imagen not in self.hechas:
            self.hechas[clave_imagen] = self.vae.encode(imagen)
        return self.hechas[clave_imagen]


class ClipUnaVez:
    """El codificador de textos, una vez por descripción distinta."""
    def __init__(self, clip):
        self.clip, self.hechos = clip, {}

    def tokenize(self, texto):
        return texto

    def encode_from_tokens_scheduled(self, texto):
        if texto not in self.hechos:
            self.hechos[texto] = self.clip.encode_from_tokens_scheduled(self.clip.tokenize(texto))
        return self.hechos[texto]


def ritmo(paso, pasos, suavizar):
    """Cuánto del ritmo de aprendizaje se usa en ese paso: entero hasta que falta la parte «suavizar» y de ahí baja en
    coseno hasta la décima parte."""
    desde = pasos * (1 - suavizar)
    if suavizar <= 0 or paso <= desde:
        return 1.0
    return 0.1 + 0.45 * (1 + math.cos(math.pi * min(1.0, (paso - desde) / max(1e-9, pasos - desde))))


def suavizar_final(nodes_train, o):
    """Parche: con lotes de una imagen y ritmo constante, los últimos pasos dejan ruido en la LoRA, sin aprender más."""
    crear = nodes_train._create_optimizer

    def con_ritmo(nombre, parametros, lr):
        optimizador = crear(nombre, parametros, lr)
        dados = [0]

        def antes(op, *_):
            for grupo in op.param_groups:
                grupo["lr"] = lr * ritmo(dados[0], o.pasos, o.suavizar)
            dados[0] += 1
        optimizador.register_step_pre_hook(antes)
        return optimizador
    return patch.object(nodes_train, "_create_optimizer", con_ritmo)


def normalizar_dataset(nodes_train, unet):
    """Parche para el nodo de entrenamiento de ComfyUI (0.47): con imágenes de distintos tamaños usa los latentes
    crudos del VAE, sin la media y el desvío por canal que el modelo espera (process_latent_in). Anima recibía datos
    con el doble de contraste (desvío 1,73 en vez de 0,81): todas las LoRA quemaban la imagen desde 0,6 y la
    calibración las bajaba a 0,45, donde el diseño casi no se ve (Snow Miku 2027, 18-12-2026). Devuelve None si
    ComfyUI ya lo hace."""
    import inspect
    if "process_latent_in" in inspect.getsource(nodes_train):
        return None
    iniciar = nodes_train.TrainSampler.__init__

    def con_escala(self, *args, real_dataset=None, **kwargs):
        if real_dataset is not None:
            listos = []
            for latente in real_dataset:
                cinco = latente if latente.ndim == 5 else latente.unsqueeze(2)
                normal = unet.model.process_latent_in(cinco.float()).to(latente.dtype)
                listos.append(normal if latente.ndim == 5 else normal.squeeze(2))
            real_dataset = listos
        iniciar(self, *args, real_dataset=real_dataset, **kwargs)
    return patch.object(nodes_train.TrainSampler, "__init__", con_escala)


def peso_snr(nodes_train):
    """Parche para WAI (SDXL predice ruido): el nodo compara la imagen limpia, y así un paso con mucho ruido pesa
    cientos de veces más que uno con poco: la LoRA aprendía la mancha general y no los detalles. Con el peso min-SNR
    (γ = 5) cada paso pesa lo que en los entrenadores de SDXL."""
    original = nodes_train.TrainSampler.fwd_bwd

    def con_peso_snr(self, model_wrap, batch_sigmas, *args, bwd=True, **kwargs):
        perdida = original(self, model_wrap, batch_sigmas, *args, bwd=False, **kwargs)
        sigma2 = float(batch_sigmas.detach().float().pow(2).mean())
        perdida = perdida * min(1.0 / max(sigma2, 1e-6), GAMMA_SNR)
        if bwd:
            (perdida / self.grad_acc).backward()
        return perdida
    return patch.object(nodes_train.TrainSampler, "fwd_bwd", con_peso_snr)


def cargar_wai(nombre, unet=False, textos=False, dtype=None):
    """Las piezas del checkpoint que hacen falta: (unet, clip, vae); las otras, None."""
    import comfy.sd
    import folder_paths
    salida = comfy.sd.load_checkpoint_guess_config(
        modelo("checkpoints", "checkpoints", nombre), output_vae=textos, output_clip=textos, output_model=unet,
        embedding_directory=folder_paths.get_folder_paths("embeddings"), model_options={"dtype": dtype} if dtype else {})
    return salida[:3]


def modelo(carpetas, tipo, nombre):
    import folder_paths
    ruta = folder_paths.get_full_path(tipo, nombre)
    if not ruta:
        raise RuntimeError(f"Falta {nombre} en models/{carpetas}. Descargalo desde Motor y modelos.")
    return ruta


def entrenar(o):
    carpeta = Path(o.comfy).resolve()
    sys.path.insert(0, str(carpeta))
    os.chdir(carpeta)
    fase("preparar")
    liberar_comfy(o.puerto)   # si el programa dejó su modelo cargado, no quedaba lugar para los que miran las imágenes
    turno_placa(True)
    RASGOS_FALSOS.update(clave(t) for t in o.rasgos_falsos.split(",") if t.strip())
    if RASGOS_FALSOS:
        nota = f"Rasgos que el personaje no tiene, errores del etiquetador: {', '.join(sorted(RASGOS_FALSOS))}."
        o.notas.append(nota)
        print(nota, flush=True)
    muestras = jerarquia(disenos_limpios(sin_texto(depurar(imagenes(o.dataset)), o), o), o)
    muestras = una_figura(muestras, o)
    # Las dos fuentes del diseño juntas: lo del anime o el video y lo oficial (hojas, arte oficial, web oficial).
    o.referencias_fieles = [m for m in muestras if del_anime(m)] or [m for m in muestras if referencia(m)]
    o.referencias_oficiales = [m for m in muestras if referencia(m) and not m.stem.lower().startswith(("video-", "captura-"))]
    muestras = limitar_fan_art(muestras, o)
    # con la hoja del usuario alcanzan sus vistas: de cada una salen después los recortes de cara y de detalle
    minimo = 1 if any(del_usuario(m) for m in muestras) else MINIMO
    if len(muestras) < minimo:
        raise RuntimeError(f"La carpeta tiene {len(muestras)} imágenes útiles; hacen falta al menos {minimo}.")
    falsas = ropa_falsa(muestras)
    if falsas:
        RASGOS_FALSOS.update(falsas)   # tampoco a las descripciones: la LoRA ataría la palabra a otra prenda
        nota = f"Ropa mal etiquetada en el diseño original, no va: {', '.join(falsas)}."
        o.notas.append(nota)
        print(nota, flush=True)
    pintadas = colores_prendas(o, muestras)
    if pintadas:
        print(f"Colores de prendas medidos en el diseño original: {', '.join(pintadas)}.", flush=True)
    interior = color_interior(o, muestras)
    if interior:
        print(f"Color interior del pelo medido en el diseño original: {interior}.", flush=True)
    dobles = un_color_por_prenda(o, muestras)
    if dobles:
        print("La misma prenda en dos colores, queda uno: "
              + ", ".join(f"{COLOR_SOBRA[t]} (no {t})" for t in dobles) + ".", flush=True)
    del_pelo = adornos_pelo(o, muestras)
    if del_pelo:
        print(f"Adornos de color que van en el pelo y no en la ropa: {', '.join(del_pelo)}.", flush=True)
    o.adornos = adornos_del_diseno(o, muestras)
    if o.adornos:
        print(f"Adornos chicos vistos de cerca en el diseño original: {', '.join(o.adornos)}.", flush=True)
    o.etiquetas = etiquetas_comunes([descripcion(m, o.disparador, o.base_texto) for m in muestras], o.disparador,
                                    [descripcion(m, o.disparador, o.base_texto) for m in refs_del_traje(o, muestras)])
    o.etiquetas = con_color_de_pelo(o.etiquetas, [descripcion(m, o.disparador, o.base_texto) for m in muestras])
    o.etiquetas = flor_con_color(o.etiquetas, [descripcion(m, o.disparador, o.base_texto) for m in muestras])
    ficha_fiel(o, muestras)
    oficiales = sum(map(referencia, muestras))
    o.expresion = expresion_oficial([descripcion(m, o.disparador, o.base_texto) for m in muestras if referencia(m)])
    if oficiales:
        print(f"{oficiales} referencias del diseño oficial, con peso ×{PESO_REFERENCIA}.", flush=True)
    unicas = list(dict.fromkeys(muestras))
    frecuencia = {}
    for muestra in unicas:
        for etiqueta in dict.fromkeys(t.strip() for t in descripcion(muestra, o.disparador, o.base_texto).split(",")):
            if etiqueta:
                frecuencia[etiqueta] = frecuencia.get(etiqueta, 0) + 1
    # después de las etiquetas comunes: los recortes de cara no muestran la ropa y no la sacan de la ficha
    caras = caras_fieles(muestras, o)
    solo_caras = [m for m in caras if m.stem.startswith("cara-")]
    if solo_caras:
        print(f"{len(solo_caras)} recortes de cara de las imágenes fieles, con peso ×{PESO_CARA}.", flush=True)
    detalle = detalles_fieles(muestras, o)
    muestras = equilibrar(con_peso(muestras + caras + detalle), o)
    textos = descripciones(muestras, o)
    sin_descripcion = sum(not m.with_suffix(".txt").is_file() for m in muestras)
    if sin_descripcion:
        print(f"{sin_descripcion} imágenes sin archivo de descripción. Revisá que todas muestren el diseño original: "
              "la descripción base se usa para esas imágenes.", flush=True)
    print(f"Dataset: {len(muestras)} imágenes (con el peso de las referencias), resolución {o.resolucion}px, "
          "encuadres conservados.",
          flush=True)
    # con el diseño del usuario, cada imagen se tiene que ver unas 9,5 veces: con 7,5 el ruedo de corazones de Snow
    # Miku 2027 se perdía, y los pasos fijos quedaban cortos al sumar referencias
    if any(del_usuario(m) for m in muestras) and not getattr(o, "continuar", None):
        o.pasos = max(o.pasos, min(PASOS_DISENO_TOPE, round(VISTAS_POR_IMAGEN * len(muestras) / 50) * 50))

    import torch
    from safetensors.torch import save_file
    import folder_paths  # noqa: F401  (registra las carpetas de modelos)
    extra = carpeta / "extra_model_paths.yaml"
    if extra.is_file():
        from utils.extra_config import load_extra_path_config
        load_extra_path_config(str(extra))
    import comfy.model_management as memoria
    import comfy.quant_ops
    from comfy_extras import nodes_dataset, nodes_train
    import nodes

    if not o.descarga and torch.cuda.is_available():
        vram = torch.cuda.get_device_properties(0).total_memory / 1024 ** 3
        if vram < VRAM_JUSTA or (o.resolucion >= 640 and vram < VRAM_ALTA_RESOLUCION and not es_wai(o)):
            o.descarga = True
            o.notas.append(f"«Ahorrar VRAM» activado solo (la GPU tiene {vram:.1f} GB).")
            print(o.notas[-1], flush=True)

    # GTX 900/1000 no calculan en bf16: entrenan en fp32 (más lento, mismo resultado).
    o.precision = "fp32" if torch.cuda.is_available() and torch.cuda.get_device_capability(0)[0] < 7 else "bf16"
    if es_wai(o):
        modelo("checkpoints", "checkpoints", o.modelo_base)
    else:
        modelo("diffusion_models", "diffusion_models", o.modelo_base)
        modelo("text_encoders", "text_encoders", "qwen_3_06b_base.safetensors")
        modelo("vae", "vae", "qwen_image_vae.safetensors")
    fase("imagenes", 0, "Liberando la GPU")
    turno_placa(False)
    liberar_comfy(o.puerto)

    fotos = []
    listas = {}   # las repetidas (el peso de las referencias) se preparan y se codifican una sola vez
    for numero, muestra in enumerate(muestras, 1):
        if muestra not in listas:
            img = preparar_imagen(muestra, o.resolucion, 32 if es_wai(o) else 16)
            pixeles = torch.frombuffer(bytearray(img.tobytes()), dtype=torch.uint8)
            listas[muestra] = pixeles.reshape(1, img.height, img.width, 3).float() / 255.0
        fotos.append(listas[muestra])
        fase("imagenes", numero / len(muestras), f"Preparando las imágenes ({numero} de {len(muestras)})")
    fase("codificar", 0, f"Codificando {len(muestras)} imágenes y descripciones")
    print("Codificando imágenes y descripciones…", flush=True)
    with torch.inference_mode():
        if es_wai(o):
            _, clip, vae = cargar_wai(o.modelo_base, textos=True)
        else:
            # en la placa, que en este momento está libre: 0,06 s por descripción contra 0,49 en el procesador, y da lo mismo
            clip = nodes.CLIPLoader().load_clip("qwen_3_06b_base.safetensors")[0]
            vae = nodes.VAELoader().load_vae("qwen_image_vae.safetensors")[0]
        if not es_wai(o):   # WAI le anota después el tamaño a cada descripción: ahí no se comparten
            vae, clip = VaeUnaVez(vae), ClipUnaVez(clip)
        latentes, condicion = nodes_dataset.MakeTrainingDataset.execute(
            fotos, [vae], [clip], [para_modelo(o, t) for t in textos]).result
        if es_wai(o):   # SDXL recibe el tamaño de la imagen; sin esto el nodo le daba el de la primera a todas
            for foto, fila in zip(fotos, condicion):
                for _, datos in fila:
                    datos["height"], datos["width"] = int(foto.shape[1]), int(foto.shape[2])
    del fotos, listas, vae, clip
    memoria.unload_all_models()
    gc.collect()
    memoria.soft_empty_cache()

    fase("cargar", 0, f"Cargando {o.modelo_base.rsplit('.', 1)[0]}")
    print(f"Cargando {o.modelo_base.rsplit('.', 1)[0]}…", flush=True)
    if es_wai(o):
        unet = cargar_wai(o.modelo_base, unet=True, dtype=None if o.bf16 else torch.float8_e4m3fn)[0]
    else:
        unet = nodes.UNETLoader().load_unet(o.modelo_base, "default" if o.bf16 else "fp8_e4m3fn")[0]
    original = nodes_train._setup_lora_adapters_bypass

    def solo_bloques(patcher, existente, algoritmo, dtype, rango):
        raiz = patcher.model
        if getattr(o, "continuar", None):   # el segundo intento sigue desde la LoRA del primero
            from safetensors.torch import load_file
            existente = load_file(str(o.continuar))
            print(f"Sigue desde la LoRA del primer intento ({len(existente)} tensores).", flush=True)
        modulos = raiz.named_modules

        def bloques(*args, **kwargs):
            for nombre, modulo in modulos(*args, **kwargs):
                peso = getattr(modulo, "weight", None)
                if es_wai(o):   # atención y capas densas de cada bloque, como los LoRA de kohya
                    if (nombre.startswith("diffusion_model.") and ".transformer_blocks." in nombre
                            and peso is not None and peso.ndim == 2):
                        yield nombre, modulo
                elif (nombre.startswith("diffusion_model.blocks.") and peso is not None
                        and peso.ndim == 2 and ("_attn." in nombre or ".mlp." in nombre)):
                    yield nombre, modulo

        if not any(True for _ in bloques()):
            raise RuntimeError(f"El modelo base no es {'SDXL' if es_wai(o) else 'Anima'}: no tiene los bloques que entrena esta LoRA.")
        with patch.object(raiz, "named_modules", bloques):
            return original(patcher, existente, algoritmo, dtype, rango)

    parches = [patch.object(nodes_train, "_setup_lora_adapters_bypass", solo_bloques)]
    escala = normalizar_dataset(nodes_train, unet)
    if escala is not None:
        parches.append(escala)
    if getattr(o, "suavizar", 0) > 0:
        parches.append(suavizar_final(nodes_train, o))
    if es_wai(o):
        parches.append(peso_snr(nodes_train))
    elif not o.descarga and not getattr(o, "recalcular_todo", False):
        parches.append(recalcular_menos(nodes_train, o))
    try:
        from comfy_kitchen.backends.eager.rope import rms_rope_split_half
        if hasattr(comfy.quant_ops, "ck"):
            parches.append(patch.object(comfy.quant_ops.ck, "rms_rope_split_half", rms_rope_split_half))
    except ImportError:
        pass
    if not es_wai(o) and not o.descarga and o.precision == "bf16" and torch.cuda.is_available():
        try:
            import capa_directa
            import comfy.weight_adapter.bypass as bypass
            parche, capas = capa_directa.activar(bypass, memoria.get_torch_device())
            parches.append(parche)
            o.capa_directa = True   # recalcular_menos cuenta con que cada bloque ocupa menos
        except Exception as error:  # noqa: BLE001 — otra versión de ComfyUI: por el camino de siempre, más lento
            print(f"Sin la capa directa: {error}", flush=True)
    for p in parches:
        p.start()
    fase("entrenar", 0, f"Entrenando la LoRA ({o.pasos} pasos)")
    try:
        pesos, perdidas, pasos = nodes_train.TrainLoraNode.execute(
            model=[unet], latents=latentes, positive=condicion, batch_size=[1], steps=[o.pasos],
            grad_accumulation_steps=[1], learning_rate=[o.lr], rank=[o.rango], optimizer=["AdamW"],
            loss_function=["MSE"], seed=[o.semilla], training_dtype=[o.precision], lora_dtype=["fp32"],
            quantized_backward=[False], algorithm=["LoRA"], gradient_checkpointing=[True],
            checkpoint_depth=[3 if es_wai(o) else 2], offloading=[o.descarga], existing_lora=["[None]"],
            bucket_mode=[False], bypass_mode=[True],
        ).result
    finally:
        for p in parches:
            p.stop()
    pesos = {k: v.to("cpu").contiguous() for k, v in pesos.items()
             if k.startswith("diffusion_model." if es_wai(o) else "diffusion_model.blocks.") and (".lora_" in k or k.endswith(".alpha"))}
    if len(pesos) < 100 or not all(torch.isfinite(v).all() for v in pesos.values()):
        raise RuntimeError("El entrenamiento no produjo pesos válidos (pérdida infinita). Probá una tasa más baja.")
    fase("guardar")
    salida = Path(o.salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    temporal = salida.with_suffix(".tmp")
    save_file(pesos, str(temporal), metadata={
        "modelspec.title": o.nombre,
        "modelspec.architecture": "stable-diffusion-xl-v1-base/lora" if es_wai(o) else "anima/lora",
        "ss_base_model_version": ("illustrious " if es_wai(o) else "") + o.modelo_base.rsplit(".", 1)[0],
        "ss_network_dim": str(o.rango),
        "ss_steps": str(pasos),
        "ss_learning_rate": str(o.lr),
        "trigger_word": o.disparador,
        "training_images": str(len(muestras)),
        "training_resolution": f"presupuesto {o.resolucion}px, formato variable",
        # Como los LoRA de kohya: el puente lee qué etiquetas tenía el dataset (traje dentro del disparador,
        # fondos de sprite) para adaptar el LoRA a la ropa y al lugar que pida Escena.
        "ss_tag_frequency": json.dumps({o.nombre: frecuencia}, ensure_ascii=False),
        "ss_dataset_dirs": json.dumps({o.nombre: {"n_repeats": 1, "img_count": len(unicas)}}, ensure_ascii=False),
    })
    os.replace(temporal, salida)
    comprimir(salida)
    if isinstance(perdidas, dict):
        perdidas = perdidas.get("loss") or next(iter(perdidas.values()), [])
    perdida = [float(x) for x in perdidas[-50:]] if isinstance(perdidas, (list, tuple)) else []
    print(f"Guardada {salida.name}: {len(pesos)} tensores, {pasos} pasos.", flush=True)
    return {"pasos": int(pasos), "imagenes": len(muestras), "resolucion": o.resolucion,
            "perdida": round(sum(perdida) / len(perdida), 4) if perdida else None}


# Memoria de un paso de Anima a 512 px, medida el 23-12-2026: 3,04 GB recalculando todos los bloques al volver para atrás
# (1,06 s por paso), 7,17 GB recalculando la mitad (0,72 a 0,78 s) y 11,6 GB sin recalcular ninguno, que no entra en 8 GB y va
# cuatro veces más lento. El resultado es el mismo: solo cambia si se guarda lo ya calculado o se hace dos veces.
VRAM_FIJA, VRAM_BLOQUES, VRAM_MARGEN = 3.1, 8.6, 0.5
# Con la capa directa (capa_directa.py, 26-12-2026) ningún bloque guarda copias de sus pesos: con 13 de 35 el pico es de
# 4,9 GB y con 24, de 6,66 (0,563 s por paso contra 0,773 de antes). Con los 35 no entra en 8 GB y tarda 1,02 s.
VRAM_DIRECTA = (2.85, 5.6, 0.3)


def bloques_guardados(libre, resolucion, cuantos, directa=False):
    """Cuántos de los bloques se guardan en la memoria de video en vez de recalcularlos, según los GB libres."""
    fija, bloques, margen = VRAM_DIRECTA if directa else (VRAM_FIJA, VRAM_BLOQUES, VRAM_MARGEN)
    parte = (libre - margen - fija) / (bloques * (resolucion / 512) ** 2)
    return max(0, min(cuantos, int(parte * cuantos)))


def recalcular_menos(nodes_train, o):
    """Parche: el nodo de ComfyUI recalcula todos los bloques y deja sin usar más de la mitad de la memoria de video.
    Se guardan los que entran, repartidos parejo."""
    import torch
    buscar, adentro = nodes_train.find_modules_at_depth, []

    def elegidos(*args, **kwargs):
        if adentro:   # se llama a sí misma por cada rama del modelo: se elige una sola vez, sobre la lista completa
            return buscar(*args, **kwargs)
        adentro.append(True)
        try:
            modulos = list(buscar(*args, **kwargs))
        finally:
            adentro.clear()
        try:
            libre = (torch.cuda.mem_get_info()[0] + torch.cuda.memory_reserved()) / 1024 ** 3
        except Exception:  # noqa: BLE001 — sin el dato, como siempre
            return modulos
        n = bloques_guardados(libre, o.resolucion, len(modulos), getattr(o, "capa_directa", False))
        guardados = {int(i * len(modulos) / n) for i in range(n)} if n else set()
        print(f"Velocidad: {n} de {len(modulos)} bloques en la memoria de video ({libre:.1f} GB libres).", flush=True)
        return [m for i, m in enumerate(modulos) if i not in guardados]
    return patch.object(nodes_train, "find_modules_at_depth", elegidos)


def entrenar_con_reintentos(o):
    """Si la GPU se queda sin memoria, reintenta solo: primero recalculando todos los bloques (más lento, menos memoria),
    después ahorrando VRAM y al final bajando la resolución."""
    while True:
        ajuste = ""
        try:
            return entrenar(o)
        except Exception as error:  # noqa: BLE001
            if not sin_memoria(error):
                raise
            if not es_wai(o) and not o.descarga and not getattr(o, "recalcular_todo", False):
                o.recalcular_todo = True
                ajuste = "Sin memoria en la GPU: reintento más despacio, con menos memoria de video."
            elif not o.descarga:
                o.descarga = True
                ajuste = "Sin memoria en la GPU: reintento con «Ahorrar VRAM»."
            elif o.resolucion > RESOLUCIONES[0]:
                o.resolucion = max(r for r in RESOLUCIONES if r < o.resolucion)
                ajuste = f"Sin memoria en la GPU: reintento a {o.resolucion} px."
            else:
                raise
        o.notas.append(ajuste)
        print(ajuste, flush=True)
        import comfy.model_management as memoria
        memoria.unload_all_models()
        gc.collect()
        memoria.soft_empty_cache()


ROPA = re.compile(r"(^|[_ ])((?<![_ ])miko|nontraditional[_ ]miko|hip[_ ]vent|dress|shirt|skirt|cheerleader|pom_pom|shorts|pants|jacket|coat|cape|cloak|uniform|kimono|hoodie|sweater|vest|"
                  r"apron|armor|gloves|sleeves?|thighhighs?|pantyhose|socks|kneehighs?|boots|shoes|sneakers|hats?|cap|beret|deerstalker|hood|feathers|pocket_watch|magnifying_glass|stethoscope|"
                  r"ascot|miniskirt|cuffs|strap|capelet|double-breasted|plaid|wristband|sailor|neckerchief|"
                  r"ribbon|bow|bowtie|necktie|tie|choker|earrings|necklace|scarf|collar|belt|leotard|bodysuit|serafuku|"
                  r"hakama|tiara|crown|veil|costume|clothes|outfit|bikini|swimsuit|sandals|footwear|legwear|headwear|"
                  r"underwear|bra|panties|frills|fur-trimmed|buttons|zipper|pocket|bag|jewelry|bracelet|"
                  r"wristband|garter|harness|epaulettes|sash|obi|shawl|stole|corset|lace|trim|brooch|chain|print|thighhigh|kneehigh|"
                  # armas y utilería del traje: con otra escena tienen que irse con la ropa, no quedar fijas en la cara
                  r"sword|katana|sheath|sheathed|scabbard|weapon|gun|rifle|staff|spear|polearm|bow_\(weapon\)|shield|"
                  r"rope|shimenawa|mask|zettai|geta|tabi|okobo|zouri|holding|"
                  # el escote es del traje (Miku Lucky Bon Bon): con otra ropa no tiene que quedar
                  r"cleavage|cutout|neckline|plunging|warmers|beanie|breastplate|pauldrons|gauntlets|bracer|armlet|"
                  r"overalls|suspenders|denim|camisole|tank_top|crop_top|t-shirt|blouse|cardigan|parka|robe|nightgown|pajamas|"
                  r"pendant|buckle|gem|bell|o-ring|medal|tassel|"
                  # el vendaje de color es parte del traje (Yuki de Animates lo llevaba con cualquier ropa); «bandages» sola, no
                  r"arm_wraps?|(?:black|white|red|pink)_bandages|"
                  # lo que el traje deja ver (Tenka): con otra ropa el ombligo y los hombros salían igual
                  r"navel|midriff|see-through|bare_(?:shoulders|arms|legs|back)|backless|strapless|sleeveless|off_shoulder|"
                  r"off-shoulder|sideboob|underboob|armpits|stomach|"
                  r"headdress|blazer|loafers|mary_janes|heels|slippers|leggings|stockings|kneehighs|uwabaki)($|[_ ])")
SUJETOS = {"1girl", "1boy", "1other", "girl", "boy", "woman", "man", "adult", "solo"}
# Escenas de calibración tomadas de las opciones de escena: la LoRA tiene que aguantar el traje propio, otro traje
# y otro fondo/luz. Si quema en cualquiera, no sirve para las opciones de escena ni para un prompt nuevo.
ESCENAS = (
    "{ropa}, solo, full body, standing, front view, simple background, white background",
    "school_uniform, serafuku, pleated_skirt, solo, cowboy_shot, sitting, classroom, indoors, desk, window, daylight",
    "winter_clothes, coat, scarf, solo, upper_body, walking, from_side, city, street, night, neon_lights",
)


def rasgos_y_ropa(etiquetas):
    """Separa las etiquetas comunes en rasgos fijos del personaje y ropa (lo que cambian las opciones de escena)."""
    rasgos, ropa = [], []
    for t in etiquetas:
        if t.lower() in SUJETOS or circunstancial(t) or t.lower() == "breasts":   # sin tamaño no dice nada
            continue
        # lo que va en el pelo (moño, broche) es del personaje y queda aunque cambie la ropa
        es_ropa = (ROPA.search(t.lower()) and "hair" not in t.lower()) or "costume)" in t.lower()
        (ropa if es_ropa else rasgos).append(t)
    rasgos = sin_ojos_repetidos(sin_colores_repetidos(sin_genericas(rasgos)))[:MAXIMO_RASGOS]
    return puntas_con_color(rasgos), sin_genericas(ropa)[:MAXIMO_ROPA]


def flor_con_color(etiquetas, descripciones):
    """«hair_flower» no dice el color: la flor roja de Mariya salía rosa en la muestra y el retrato (26-12-2026). El
    etiquetador lo nombra solo en algunas imágenes; vale si está en dos o más y triplica al segundo color."""
    if not any(clave(t) == "hair_flower" for t in etiquetas):
        return etiquetas
    colores = Counter()
    for texto in descripciones:
        suyas = {clave(t) for t in texto.split(",")}
        if "hair_flower" in suyas:
            colores.update(t for t in suyas if re.fullmatch(r"(?:%s)_flower" % "|".join(COLORES_ROPA), t))
    orden = colores.most_common(2)
    if not orden or orden[0][1] < 2 or len(orden) > 1 and orden[0][1] < 3 * orden[1][1]:
        return etiquetas
    color = orden[0][0].replace("_flower", "")
    return [f"{color.replace('_', ' ')} hair flower" if clave(t) == "hair_flower" else t for t in etiquetas]


MAXIMO_RASGOS, MAXIMO_ROPA = 18, 22   # la ropa prenda por prenda: blazer, moño, medias y calzado incluidos


def sin_ojos_repetidos(rasgos):
    """Un solo color de ojos (el más común), salvo heterocromía: dos colores en el positivo se mezclan o se
    reparten al azar entre los ojos (Pamiat Merkuria tenía «purple_eyes» y «pink_eyes»)."""
    if any("heterochromia" in t.lower() for t in rasgos):
        return rasgos
    # el gris, el negro y el blanco también son colores: Ina'nis quedaba con «blue_eyes» y «grey_eyes» (24-12-2026)
    ojos = [t for t in rasgos if re.fullmatch(r"(?:%s)_eyes" % "|".join(COLORES_ROPA), clave(t))]
    return [t for t in rasgos if t not in ojos[1:]]


# Etiqueta genérica que sobra cuando hay una más precisa del mismo objeto: «animal_ears» con «dog_ears», «tail» con
# «dog_tail». Danbooru pone las dos (la específica implica la genérica); en el prompt la genérica solo suma ruido y
# alarga la ficha. Las del primer grupo caen con cualquier prefijo; las de ropa, solo con un color delante
# («white_dress» sí, «sailor_collar» no reemplaza a «collar»).
GENERICAS_PELO = {"animal_ears": ("_ears",), "tail": ("_tail",), "braid": ("_braid", "_braids"),
                  "hair_ornament": ("_hair_ornament", "hairclip", "hair_flower"),
                  "multicolored_hair": ("two-tone_hair", "gradient_hair", "streaked_hair", "colored_inner_hair"),
                  "horns": ("_horns",), "wings": ("_wings",), "earrings": ("_earrings",), "bracelet": ("_bracelet",),
                  "long_hair": ("very_long_hair", "absurdly_long_hair"), "breasts": ("_breasts", "flat_chest"),
                  "hairband": ("_hairband",), "ribbon": ("_ribbon",), "bow": ("_bow",), "bowtie": ("_bowtie",),
                  "headwear": ("_headwear", "_hat"), "hat": ("_hat", "beanie", "beret", "_cap", "_headwear"), "halo": ("_halo",), "hair_bow": ("_hair_bow",)}
GENERICAS_ROPA = {"dress", "jacket", "collar", "skirt", "shirt", "gloves", "boots", "thighhighs", "bow", "ribbon",
                  "coat", "hat", "socks", "shoes", "necktie", "choker", "hoodie", "sweater", "vest", "cape",
                  "pantyhose", "kneehighs", "pants", "shorts", "leggings"}


NEUTROS = ("white_", "black_", "grey_", "gray_", "silver_", "gold_", "brown_", "beige_", "dark_", "light_")


def sin_genericas(etiquetas):
    claves = [t.strip().lower().replace(" ", "_") for t in etiquetas]
    fuera = set()
    for i, g in enumerate(claves):
        otras = [c for j, c in enumerate(claves) if j != i and c != g]
        if g in GENERICAS_PELO and any(c.endswith(f) or c == f.lstrip("_") for c in otras for f in GENERICAS_PELO[g]):
            fuera.add(i)
        elif g in GENERICAS_ROPA and any(c.endswith("_" + g) and (color_de(c) or c.startswith(NEUTROS)) for c in otras):
            fuera.add(i)
        elif g.endswith("_headwear") and g[:-9] + "_hat" in otras:   # «white_headwear» con «white_hat»
            fuera.add(i)
    return [t for i, t in enumerate(etiquetas) if i not in fuera]


GRISES = {"grey_hair", "gray_hair", "silver_hair"}


AFINES = ({"blonde", "light_brown"}, {"light_brown", "brown"}, {"blue", "light_blue"}, {"purple", "light_purple"},
          {"pink", "light_pink"}, {"white", "silver", "grey"}, {"red", "orange"}, {"blue", "dark_blue"},
          {"green", "dark_green"}, {"aqua", "blue"}, {"aqua", "green"}, {"aqua", "light_blue"})
MECHAS = ("multicolored", "two-tone", "gradient", "streaked", "colored_inner", "split-color", "colored_tips")


COLOR_DEL_PELO = re.compile(r"_(streaks?|highlights|hair_tips|inner_hair|roots|bangs|sidelocks)$")


def puntas_con_color(rasgos):
    """«red_hair, black_hair, colored_tips» → «red_hair, (black hair tips:1.1), colored_tips»: el segundo color de un
    degradé va en las puntas. Como «black_hair» suelto, competía con el primero y podía teñir todo el pelo."""
    claves = [clave(t) for t in rasgos]
    if not {"gradient_hair", "colored_tips"} & set(claves):
        return rasgos
    pelo = [t for t in claves if re.fullmatch(r"(?:%s|blonde)_hair" % "|".join(COLORES_ROPA), t)]
    if len(pelo) != 2:   # con tres colores no se sabe cuál es el de las puntas
        return rasgos
    return [f"({pelo[1][:-5].replace('_', ' ')} hair tips:1.1)" if k == pelo[1] else t for t, k in zip(rasgos, claves)]


def sin_colores_repetidos(rasgos):
    """Un solo color de pelo base. Danbooru etiqueta todos los colores de un pelo con mechas («white_hair,
    grey_hair, red_hair»): en el prompt suman y tiñen todo (Ayame salía pelirroja y saturada). Queda el primero (el más
    común); los otros salen si la mecha, la punta o el degradé ya los nombra, y el gris junto al blanco es lo mismo."""
    pelo = [t for t in rasgos if t.lower().endswith("_hair") and color_de(t) or t.lower() in GRISES | {"white_hair"}]
    if len(pelo) < 2:
        return rasgos
    interior = {color_de(t) for t in rasgos if clave(t).endswith("inner_hair") and color_de(t)}
    pelo.sort(key=lambda t: color_de(t) in interior)   # el del interior no es el color base aunque venga primero
    base = pelo[0].lower()
    # solo lo que nombra un color DEL PELO: el moño y la gargantilla verdes de Kiara le borraban «green_hair» de la ficha y
    # de todas las descripciones, y el degradé del pelo quedaba sin color (23-12-2026)
    nombrados = {color_de(t) for t in rasgos if COLOR_DEL_PELO.search(clave(t)) and color_de(t)}
    mechas = any(m in t.lower() for t in rasgos for m in MECHAS)
    colores = {t.lower().replace(" ", "_").strip("()").split(":")[0][:-5] for t in pelo}
    if not mechas and ({"blue", "green"} <= colores or ("aqua" in colores and colores & {"blue", "green", "dark_blue"})):
        # verde azulado (Azuma Himari): el etiquetador duda entre azul y verde; «aqua_hair» es ese tono y queda
        # uno solo en el lugar del primero (dos colores en el prompt tiñen el pelo de azul puro)
        primero = rasgos.index(pelo[0])
        resto = [t for t in rasgos if t not in pelo]
        return resto[:primero] + ["aqua_hair"] + resto[primero:]
    fuera = set()
    for t in pelo[1:]:
        c = t.lower()
        if (c in GRISES and base in GRISES | {"white_hair"}) or color_de(c) in nombrados:
            fuera.add(t)
        elif not mechas and any({base[:-5], c[:-5]} <= grupo for grupo in AFINES):
            fuera.add(t)   # dos tonos vecinos del mismo pelo liso: el etiquetador duda, no son dos colores
    return [t for t in rasgos if t not in fuera]


# El cuerpo del diseño original queda fijo: el negativo evita que la LoRA derive a otra silueta.
CUERPO_NEGATIVO = {
    "flat_chest": "large_breasts, huge_breasts, gigantic_breasts, curvy, wide_hips, thick_thighs",
    "small_breasts": "large_breasts, huge_breasts, gigantic_breasts, curvy, wide_hips, thick_thighs",
    # sin muslos ni caderas en el negativo, Anima engordaba las piernas en tomas desde abajo
    "medium_breasts": "huge_breasts, gigantic_breasts, wide_hips, thick_thighs, plump",
    "large_breasts": "flat_chest, small_breasts",
}


def negativo_cuerpo(etiquetas):
    """El negativo del tipo de cuerpo, sin lo que el propio personaje tiene: Sakayanagi (small_breasts) llevaba
    «wide_hips» en sus rasgos y en el negativo a la vez (11-12-2026)."""
    negativo = next((CUERPO_NEGATIVO[t.lower()] for t in etiquetas if t.lower() in CUERPO_NEGATIVO), "")
    propias = {clave(t) for t in etiquetas}
    return ", ".join(t.strip() for t in negativo.split(",") if t.strip() and clave(t) not in propias)


OJOS_PALIDOS = ("light_", "pale_", "grey_", "gray_", "white_")


def con_refuerzo(rasgos):
    """El color de ojos reforzado: con el pelo claro, el modelo los aclaraba (azul → celeste grisáceo). Un color
    pleno además pide su tono profundo («deep blue eyes»), que Anima entiende como frase."""
    salida = []
    en_pelo = {color_de(t) for t in rasgos if "hair" in t.lower() or "streak" in t.lower()} - {""}
    for t in rasgos:
        base = t.strip().lower().replace(" ", "_")
        color = base[:-5] if base.endswith("_eyes") else ""
        if color and color_de(base) in en_pelo and "(" not in t:
            salida.append(f"({t}:1.15)")  # el color ya está en el pelo: reforzarlo más satura toda la figura
        elif color and color_de(base) and "(" not in t:
            salida.append(f"({t}:1.3)")
            if not base.startswith(OJOS_PALIDOS) and "_" not in color:
                salida.append(f"(deep {color} eyes:1.2)")
        else:
            salida.append(t)
    return salida


def prompt_muestra(o, escena=ESCENAS[0]):
    base = [t.strip() for t in o.base_texto.split(",") if t.strip()]
    sujeto = [t for t in base if t.lower() in SUJETOS - {"solo"}]
    # el disparador solo no alcanza: la LoRA aprende al personaje junto con sus etiquetas Danbooru
    rasgos, ropa = rasgos_y_ropa(o.etiquetas)
    # con el estilo del anime, como lo va a usar la ficha: calibrar y comparar sin él medía otro dibujo
    partes = ["masterpiece, best quality, score_7, safe", getattr(o, "estilo", ""), *sujeto, "adult", o.disparador, *con_refuerzo(rasgos),
              *getattr(o, "expresion", EXPRESION_POR_DEFECTO), escena.replace("{ropa}", ", ".join(ropa_con_peso(o, ropa)))]
    return ", ".join(dict.fromkeys(t.strip() for p in partes for t in p.split(",") if t.strip()))


# Retrato de la ficha, con el diseño de los retratos buenos: cuadrado, cara y torso de cerca mirando a cámara, una
# expresión simpática, el fondo detallado y desenfocado del mundo del personaje y un marco redondeado con brillo.
FONDOS_RETRATO = (  # (palabras de su ropa, fondo que va con ella)
    (("armor", "pauldron", "gauntlet", "breastplate", "cape", "cloak"),
     "fantasy, medieval town, castle, banner, blue_sky, clouds"),
    (("school_uniform", "serafuku", "sailor_collar", "blazer", "gakuran"),
     "school, building, window, trees, blue_sky, day"),
    (("maid", "apron"), "mansion, indoors, window, sunlight"),
    (("kimono", "miko", "hakama", "yukata", "japanese_clothes"), "shrine, torii, cherry_blossoms, petals"),
    (("gothic", "lolita", "lace", "idol", "frills", "choker", "corset"),
     "stage, stage_lights, drum_set, concert, bokeh"),
)
FONDO_RETRATO = "cherry_blossoms, petals, falling_petals, building, outdoors, blue_sky"
POSES_RETRATO = (
    "smile, blush, closed_mouth, head_tilt, looking_at_viewer",
    "one_eye_closed, open_mouth, :d, blush, double_v, looking_at_viewer",
    "smile, open_mouth, blush, v, leaning_forward, looking_at_viewer",
    "one_eye_closed, smile, open_mouth, hand_on_own_cheek, blush, looking_at_viewer",
)
ESTILO_RETRATO = ("close-up, portrait, upper_body, face_focus, detailed_background, blurry_background, "
                  "depth_of_field, vibrant_colors, shiny_hair, sparkling_eyes, detailed_eyes, anime_coloring")
# El personaje de un anime se pinta como en su anime: los brillos de ilustración (shiny_hair, sparkling_eyes, colores
# vivos, fondo desenfocado) le daban otro dibujo (pedido del 21-12-2026: «que respete el estilo de su anime»).
ESTILO_RETRATO_ANIME = "close-up, portrait, upper_body, face_focus, detailed_background"
NEGATIVO_RETRATO = ("border, frame, multiple_views, from_behind, full_body, lowres, blurry_face, bad_eyes, "
                    "extra_fingers, simple_background")
CALIDOS = {"red", "pink", "orange", "yellow"}
BRILLO_CALIDO, BRILLO_FRIO = (255, 72, 190), (172, 88, 255)   # rosa y violeta, como los retratos de ejemplo


def fondo_retrato(ropa):
    texto = " ".join(ropa).lower()
    return next((fondo for palabras, fondo in FONDOS_RETRATO if any(p in texto for p in palabras)), FONDO_RETRATO)


def prompt_retrato(o, variante=None):
    base = [t.strip() for t in o.base_texto.split(",") if t.strip()]
    sujeto = [t for t in base if t.lower() in SUJETOS - {"solo"}] + ["solo"]
    rasgos, ropa = rasgos_y_ropa(o.etiquetas)
    if variante is None:   # la misma pose para el mismo personaje: reentrenar no le cambia la cara del retrato
        variante = sum(map(ord, o.disparador)) % len(POSES_RETRATO)
    partes = ["masterpiece, best quality, score_7, safe, newest", getattr(o, "estilo", ""), *sujeto, "adult", o.disparador,
              *con_refuerzo(rasgos), *ropa_con_peso(o, ropa), POSES_RETRATO[variante],
              ESTILO_RETRATO_ANIME if getattr(o, "estilo", "") else ESTILO_RETRATO, fondo_retrato(ropa)]
    return ", ".join(dict.fromkeys(t.strip() for p in partes for t in p.split(",") if t.strip()))


def color_brillo(etiquetas):
    """Rosa si los ojos son de color cálido (rojo, rosa, naranja, ámbar); violeta si son fríos o grises."""
    ojos = next((color_de(t) for t in etiquetas if clave(t).endswith("_eyes") and color_de(clave(t))), "")
    return BRILLO_CALIDO if ojos in CALIDOS else BRILLO_FRIO


def enmarcar(pixeles, color, lado=1024):
    """La imagen dentro de un cuadrado redondeado con borde de neón; las esquinas quedan transparentes."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    foto = Image.fromarray(pixeles).convert("RGB").resize((lado, lado), Image.LANCZOS)
    margen, radio, linea = round(lado * 0.022), round(lado * 0.115), max(3, round(lado * 0.006))
    caja = (margen, margen, lado - 1 - margen, lado - 1 - margen)
    mascara = Image.new("L", (lado, lado), 0)
    ImageDraw.Draw(mascara).rounded_rectangle(caja, radio, fill=255)
    lienzo = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
    lienzo.paste(foto, (0, 0), mascara)
    # el brillo: el borde grueso desenfocado dos veces (halo amplio y halo cercano) y encima la línea fina clara
    borde = Image.new("L", (lado, lado), 0)
    ImageDraw.Draw(borde).rounded_rectangle(caja, radio, outline=255, width=linea * 3)
    halo = ImageChops.add(borde.filter(ImageFilter.GaussianBlur(lado * 0.014)),
                          borde.filter(ImageFilter.GaussianBlur(lado * 0.005)))
    lienzo = Image.alpha_composite(lienzo, Image.merge("RGBA", (*Image.new("RGB", (lado, lado), color).split(), halo)))
    claro = tuple(round(c + (255 - c) * 0.55) for c in color)
    fina = Image.new("L", (lado, lado), 0)
    ImageDraw.Draw(fina).rounded_rectangle(caja, radio, outline=255, width=linea)
    return Image.alpha_composite(lienzo, Image.merge("RGBA", (*Image.new("RGB", (lado, lado), claro).split(), fina)))


def figura_de(pixeles):
    """Máscara del dibujo sin el fondo liso, sea del color que sea. Antes solo se descartaba el fondo blanco: con uno
    negro, todo ese negro contaba como personaje y daba la LoRA por quemada (Snow Miku 2027 quedó a 0,40 cuando a
    1,0 salía perfecta)."""
    import numpy as np
    rgb = pixeles.astype(np.int16)
    borde = np.concatenate([rgb[:6].reshape(-1, 3), rgb[-6:].reshape(-1, 3), rgb[:, :6].reshape(-1, 3), rgb[:, -6:].reshape(-1, 3)])
    color = np.median(borde, axis=0)
    figura = rgb.mean(2) < FONDO_CLARO * 255
    if (np.abs(borde - color).max(1) < 18).mean() > 0.6:
        figura &= np.abs(rgb - color).max(2) >= 18
    return figura


def nitidez(pixeles):
    """Energía de trazo (laplaciano) de la figura. Una LoRA pasada de fuerza borra el lineart y la baja."""
    import numpy as np
    gris = pixeles.astype(np.float32).mean(2) / 255
    borde = np.abs(4 * gris[1:-1, 1:-1] - gris[:-2, 1:-1] - gris[2:, 1:-1] - gris[1:-1, :-2] - gris[1:-1, 2:])
    figura = figura_de(pixeles)[1:-1, 1:-1]
    return float(borde[figura].mean()) if figura.any() else 0.0


def saturacion(pixeles):
    """Saturación media (HSV) de la figura. Una LoRA pasada de fuerza quema los colores aunque el trazo siga nítido."""
    import numpy as np
    rgb = pixeles.astype(np.float32) / 255
    maximo, minimo = rgb.max(2), rgb.min(2)
    figura = figura_de(pixeles)
    valor = (maximo - minimo) / (maximo + 1e-6)
    return float(valor[figura].mean()) if figura.any() else 0.0


# Tonos (grados HSV) de los colores Danbooru, para ver si el color del traje oficial aparece en escenas con otra ropa.
TONOS = {"red": (345, 15), "orange": (15, 40), "yellow": (40, 68), "green": (68, 165), "aqua": (165, 195),
         "blue": (195, 250), "purple": (250, 290), "pink": (290, 345)}
SINONIMOS = {"light_blue": "blue", "dark_blue": "blue", "light_purple": "purple", "dark_green": "green",
             "blonde": "yellow", "light_brown": "orange", "brown": "orange"}
FUGA = 0.35  # en otra escena, el color del traje no puede ocupar más que esta parte de lo que ocupa con el traje
FUGA_MINIMA = 0.03  # ni más que esta fracción de la figura


def color_de(etiqueta):
    t = etiqueta.lower().replace(" ", "_")
    for nombre in sorted(set(TONOS) | set(SINONIMOS), key=len, reverse=True):
        if t.startswith(nombre + "_"):
            return SINONIMOS.get(nombre, nombre)
    return ""


def colores_traje(rasgos, ropa):
    """Colores de la ropa oficial que no son del pelo ni de los ojos (esos aparecen en cualquier escena)."""
    propios = {color_de(t) for t in rasgos if t.lower().endswith(("_hair", "_eyes"))}
    return [c for c in dict.fromkeys(color_de(t) for t in ropa) if c and c not in propios]


def fraccion_color(pixeles, color):
    """Parte de la figura (sin el fondo claro) pintada con ese tono, saturado y no oscuro."""
    import numpy as np
    rgb = pixeles.astype(np.float32) / 255
    maximo, minimo = rgb.max(2), rgb.min(2)
    delta = maximo - minimo + 1e-6
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    tono = np.where(maximo == r, (g - b) / delta % 6, np.where(maximo == g, (b - r) / delta + 2, (r - g) / delta + 4))
    tono = tono * 60
    figura = figura_de(pixeles)
    vivo = figura & (delta / (maximo + 1e-6) > 0.35) & (maximo > 0.25)
    desde, hasta = TONOS[color]
    dentro = (tono >= desde) | (tono < hasta) if desde > hasta else (tono >= desde) & (tono < hasta)
    return float((vivo & dentro).sum() / max(1, figura.sum()))


def control_fuga(rasgos, ropa, minimas):
    """Elige el color del traje oficial que mejor lo distingue (mucho en la escena 0, poco en las demás a la fuerza
    mínima). Devuelve (color, fracción en el traje, bases por escena) o None si el traje no tiene un color propio."""
    mejor = None
    for color in colores_traje(rasgos, ropa):
        propio = fraccion_color(minimas[0], color)
        bases = [fraccion_color(m, color) for m in minimas]
        margen = propio - max(bases[1:], default=0)
        if margen >= 0.04 and (mejor is None or margen > mejor[3]):
            mejor = (color, propio, bases, margen)
    return mejor and mejor[:3]


def fuga(control, escena, pixeles):
    """Cuánto del color del traje oficial aparece de más en una escena con otra ropa (0 = nada)."""
    color, propio, bases = control
    return max(0.0, fraccion_color(pixeles, color) - bases[escena] - max(FUGA_MINIMA, FUGA * propio))


def candidatas(maxima):
    """De la fuerza máxima pedida hacia abajo, en escalones de 0.15, sin bajar de FUERZA_MINIMA."""
    serie, fuerza = [], round(maxima, 2)
    while fuerza >= FUERZA_MINIMA - 1e-6:
        serie.append(fuerza)
        fuerza = round(fuerza - 0.15, 2)
    return serie or [round(maxima, 2)]


def marco_blanco(pixeles):
    """¿La escena salió pegada sobre papel blanco? Dos esquinas o más en blanco puro con el centro dibujado: marco,
    franja arriba o borde recortado. Con la fuerza al máximo, Ayumu lo hacía en varias de sus pruebas."""
    import numpy as np
    a = np.asarray(pixeles)[..., :3].astype(np.float32)
    if a.max() <= 1.0:
        a = a * 255
    alto, ancho = a.shape[:2]
    y, x = max(2, alto // 150), max(2, ancho // 100)
    blanco = a.min(-1) > 246
    esquinas = sum(float(z.mean()) > 0.97 for z in (blanco[:y, :x], blanco[:y, -x:], blanco[-y:, :x], blanco[-y:, -x:]))
    centro = float(blanco[alto // 6:-alto // 6, ancho // 6:-ancho // 6].mean())
    return esquinas >= 2 and centro < 0.35


@contextlib.contextmanager
def pintar_rapido():
    """Las muestras en fp16, como genera el programa en las RTX: 2,71 pasos por segundo contra 2,05 (medido el 23-12-2026).
    Solo al pintar: entrenar en fp16 da pérdidas nan y tarda el triple, así que al salir todo vuelve a bf16."""
    import torch
    import comfy.model_management as memoria
    if not (torch.cuda.is_available() and "RTX" in torch.cuda.get_device_name(0).upper()
            and hasattr(memoria, "PRIORITIZE_FP16") and hasattr(torch.backends.cuda.matmul, "allow_fp16_accumulation")):
        yield
        return
    antes = memoria.PRIORITIZE_FP16, torch.backends.cuda.matmul.allow_fp16_accumulation
    memoria.PRIORITIZE_FP16 = torch.backends.cuda.matmul.allow_fp16_accumulation = True
    try:
        yield
    finally:
        memoria.PRIORITIZE_FP16, torch.backends.cuda.matmul.allow_fp16_accumulation = antes


def revisar_ropa(o, carpeta, pintar):
    """El personaje con tres conjuntos ajenos (prueba-*.png) y en o.refuerzo los rasgos que hay que pedir con más peso.
    pintar(prompts) da los píxeles de todos, en orden (entrenador/revision.py)."""
    import revision
    from PIL import Image
    fase("retrato", 1, "Revisando al personaje con otra ropa")
    rasgos = con_refuerzo(rasgos_y_ropa(o.etiquetas)[0])
    sujeto = [t.strip() for t in o.base_texto.split(",") if t.strip().lower() in SUJETOS - {"solo"}]

    def prompt(con, i):
        partes = ["masterpiece, best quality, score_7, safe", getattr(o, "estilo", ""), *sujeto, "adult", o.disparador, *con,
                  *getattr(o, "expresion", EXPRESION_POR_DEFECTO), revision.ESCENAS[i][1]]
        return ", ".join(dict.fromkeys(t.strip() for p in partes for t in p.split(",") if t.strip()))

    imagenes_, o.refuerzo = revision.revisar(lambda con: pintar([prompt(con, i) for i in range(len(revision.ESCENAS))]), etiquetador_wd(o), rasgos, lambda t: print(t, flush=True))
    for nombre, pixeles in imagenes_:
        Image.fromarray(pixeles).save(Path(carpeta) / f"prueba-{nombre}.png")


def turno_placa(mio):
    """Los modelos que miran las imágenes van en la placa solo mientras no se entrena ni se pinta (onnx_placa.turno)."""
    try:
        import onnx_placa
        onnx_placa.turno(mio)
    except Exception as error:  # noqa: BLE001 — sin esto siguen en el procesador, como siempre
        print(f"DETALLE: los modelos de imagen siguen en el procesador ({error}).", flush=True)


def generar_muestra(o, destino):
    turno_placa(False)
    try:
        with pintar_rapido():
            return _generar_muestra(o, destino)
    finally:
        turno_placa(True)


def _generar_muestra(o, destino):
    """Calibra la fuerza y deja la muestra con la elegida, sobre el mismo modelo con que se entrenó.

    Para cada escena de ESCENAS genera la imagen con la fuerza más baja (referencia) y prueba fuerzas decrecientes
    desde --fuerza. Se queda con la más alta cuyo trazo conserva al menos TRAZO_MINIMO de la referencia en TODAS las
    escenas: por encima, la LoRA sobresatura, borra el lineart o impone el fondo y la ropa del dataset. La referencia
    no es el modelo sin LoRA porque sin ella sale otra chica. Devuelve la fuerza elegida y la tabla (peor escena).
    """
    import numpy as np
    import torch
    from PIL import Image
    import comfy.model_management as memoria
    import comfy.sd
    import comfy.utils
    import folder_paths
    import nodes
    memoria.unload_all_models()
    gc.collect()
    memoria.soft_empty_cache()
    # se entrena sobre Base, pero se prueba con el modelo con el que se generan las imágenes
    instalados = folder_paths.get_filename_list("diffusion_models")
    prueba = o.modelo_base if es_wai(o) else TURBO if TURBO in instalados else next(
        (m for m in instalados if "anima-turbo" in m.lower()), o.modelo_base)
    turbo = "turbo" in prueba.lower()
    pasos, cfg = (12, 1.0) if turbo else (30, 4.0)
    muestreo, planificador, canales = "er_sde", "simple", 16
    if es_wai(o):
        pasos, cfg = MUESTREO_WAI["pasos"], MUESTREO_WAI["cfg"]
        muestreo, planificador, canales = MUESTREO_WAI["sampler"], MUESTREO_WAI["scheduler"], 4
    serie = candidatas(o.fuerza)
    # sin LoRA (todas menos la primera escena) + fuerza mínima + cada fuerza a probar; la prueba corta antes si sirve
    hechas, previstas = [0], (len(ESCENAS) - 1) + len(ESCENAS) * len(serie)
    fase("calibrar", 0, "Calibrando la fuerza: cargando el modelo")
    print(f"Calibrando la fuerza de la LoRA en {len(ESCENAS)} escenas (traje propio, otro traje, otro fondo)…",
          flush=True)
    with torch.inference_mode():
        base, clip, vae = (cargar_wai(prueba, unet=True, textos=True) if es_wai(o)
                           else (nodes.UNETLoader().load_unet(prueba, "default")[0], None, None))
        lora = comfy.utils.load_torch_file(str(o.salida), safe_load=True)
        clip = clip or nodes.CLIPLoader().load_clip("qwen_3_06b_base.safetensors")[0]
        positivos = [nodes.CLIPTextEncode().encode(clip, para_modelo(o, prompt_muestra(o, e), True))[0] for e in ESCENAS]
        negativo = nodes.CLIPTextEncode().encode(clip, para_anima(", ".join(filter(None, (NEGATIVO, negativo_cuerpo(o.etiquetas),
            "multiple_views, 2girls, multiple_girls" if getattr(o, "con_pintor", None) else "")))))[0]
        positivo_retrato = nodes.CLIPTextEncode().encode(clip, para_modelo(o, prompt_retrato(o), True))[0]
        negativo_retrato = nodes.CLIPTextEncode().encode(clip, para_anima(", ".join(filter(None, (
            NEGATIVO, NEGATIVO_RETRATO, negativo_cuerpo(o.etiquetas))))))[0]
        vae = vae or nodes.VAELoader().load_vae("qwen_image_vae.safetensors")[0]
        libres_cambios = []   # cuánto deja cambiarle el diseño (entrenador/obediencia.py); con CFG alto alcanza el negativo
        if turbo and not es_wai(o) and not getattr(o, "una_sola", None) and not getattr(o, "con_pintor", None):
            try:
                import obediencia
                rasgos_, ropa_ = rasgos_y_ropa(o.etiquetas)
                sujeto = [t.strip() for t in o.base_texto.split(",") if t.strip().lower() in SUJETOS - {"solo"}]
                antes = ", ".join(t for t in ("masterpiece, best quality, score_7, safe", getattr(o, "estilo", ""), *sujeto,
                                              "adult, solo", o.disparador) if t)
                libres_cambios = [(prueba_, nodes.CLIPTextEncode().encode(
                    clip, para_modelo(o, f"{antes}, {', '.join(prueba_[1])}", True))[0])
                    for prueba_ in obediencia.pruebas(rasgos_, ropa_)]
            except Exception:  # noqa: BLE001 — es una medida extra: sin ella el generador usa su tope de siempre
                logging.exception("No se pudieron preparar las pruebas de cambio de diseño")
        del clip
        cache = {}

        @lru_cache(maxsize=1)
        def textos():   # solo si hace falta: durante la calibración esa memoria es del modelo
            return nodes.CLIPLoader().load_clip("qwen_3_06b_base.safetensors")[0]

        def latente_de(fuerza, positivo, negativo_, semilla, ancho=832, alto=1216):
            if fuerza not in cache:
                cache.clear()
                cache[fuerza] = comfy.sd.load_lora_for_models(base, None, lora, fuerza, 0)[0]
            latente = {"samples": torch.zeros([1, canales, alto // 8, ancho // 8], device=memoria.intermediate_device())}
            return nodes.common_ksampler(cache[fuerza], semilla, pasos, cfg, muestreo, planificador,
                                         positivo, negativo_, latente, denoise=1.0)[0]["samples"]

        def pixeles_de(latente):
            salida = vae.decode(latente)
            while salida.ndim > 4:
                salida = salida.reshape(-1, *salida.shape[-3:])
            return (salida[0].clamp(0, 1) * 255).round().to(torch.uint8).cpu().numpy()

        def pintar(*pedido, **medidas):
            return pixeles_de(latente_de(*pedido, **medidas))

        def pintar_juntas(pedidos):
            """Las mismas imágenes que de a una, pero el modelo no sale de la placa entre ellas: primero se pintan
            todas y después se decodifican (con 8 GB, cada decodificación sacaba 3 GB y había que volver a cargarlos)."""
            return [pixeles_de(x) for x in [latente_de(*p) for p in pedidos]]

        def anotar(fuerza):
            hechas[0] += 1
            fase("calibrar", hechas[0] / previstas,
                 f"Calibrando la fuerza: imagen {hechas[0]} de hasta {previstas} (fuerza {fuerza:.2f})")

        def imagen(fuerza, escena):
            pixeles = pintar(fuerza, positivos[escena], negativo, o.semilla + escena)
            anotar(fuerza)
            return pixeles

        def imagenes_juntas(fuerza, escenas):
            salida = pintar_juntas([(fuerza, positivos[e], negativo, o.semilla + e) for e in escenas])
            for _ in escenas:
                anotar(fuerza)
            return salida

        if getattr(o, "con_pintor", None):   # solo lo que pida revisar_trajes, con la LoRA ya calibrada
            def varias(prompts, fuerza):
                listos = [nodes.CLIPTextEncode().encode(textos(), para_modelo(o, t, True))[0] for t in prompts]
                return pintar_juntas([(fuerza, p, negativo, o.semilla + 60 + i) for i, p in enumerate(listos)])
            hecho = o.con_pintor(varias)
            cache.clear()
            memoria.unload_all_models()
            return hecho

        if getattr(o, "una_sola", None):   # solo la escena del traje propio, con una LoRA ya calibrada (contra_anterior)
            Image.fromarray(pintar(o.una_sola, positivos[0], negativo, o.semilla)).save(destino)
            cache.clear()
            memoria.unload_all_models()
            return o.una_sola, {}

        # el fondo sin LoRA: con ella, el aula y la calle no pueden salir como fondo liso (la LoRA lo impone)
        libres = [0.0, *(plano(x)[0] for x in imagenes_juntas(0.0, range(1, len(ESCENAS))))]

        def fondo_impuesto(e, pixeles):
            if e and marco_blanco(pixeles):   # el aula o la calle con el marco blanco de las láminas (Ayumu, 27-12-2026)
                return 1.0
            return max(0.0, plano(pixeles)[0] - libres[e] - FONDO_IMPUESTO) if e else 0.0

        minimas = imagenes_juntas(serie[-1], range(len(ESCENAS)))
        if any(fondo_impuesto(e, m) for e, m in enumerate(minimas)):
            o.notas.append("Aun a la fuerza mínima la LoRA borra el fondo de algunas escenas: el dataset tiene casi "
                           "solo fondos lisos. Sumá imágenes con lugares (calle, aula, exterior) y reentrená.")
            print(o.notas[-1], flush=True)
        referencias = [max(nitidez(m), 1e-6) for m in minimas]
        saturadas = [max(saturacion(m), 1e-6) for m in minimas]
        # además del trazo: con otra ropa (escenas 1 y 2) no tiene que colarse el color del traje oficial
        control = control_fuga(*rasgos_y_ropa(o.etiquetas), minimas)
        if control:
            print(f"Control de traje: el color {control[0]} ocupa {control[1]:.0%} con el traje oficial.", flush=True)
        o.calibracion_fuga = {}
        # con el traje propio, los colores del diseño no son una quemadura: el tope es lo saturado del arte oficial
        propias = [saturacion(np.array(imagen_rgb(m))) for m in getattr(o, "referencias_fieles", [])[:8] if m.is_file()]
        if propias:
            saturadas[0] = max(saturadas[0], float(np.median(propias)))
        tabla, elegida, pixeles = {}, serie[-1], minimas[0]
        parecido = medidor_parecido(o)
        lejos = parecido(minimas[0]) if parecido else 0.0
        medidor = medidor_diseno(o)
        flojo = medidor(minimas[0]) if medidor else None
        for fuerza in serie[:-1]:
            peor, primera, colada, quemado, liso = 9.0, None, 0.0, 0.0, 0.0
            for e in range(len(ESCENAS)):
                actual = imagen(fuerza, e)
                primera = actual if e == 0 else primera
                peor = min(peor, nitidez(actual) / referencias[e])
                quemado = max(quemado, saturacion(actual) / saturadas[e])
                liso = max(liso, fondo_impuesto(e, actual) - fondo_impuesto(e, minimas[e]))
                if control and e:
                    colada = max(colada, fuga(control, e, actual))
                if e == 0:
                    cerca = parecido(actual) if parecido else 9.0
                    # más fiel de cara, o en traje, detalles y proporciones sin perder la cara: se tolera menos trazo
                    diseno = medidor(actual) if flojo else None
                    gana = diseno and diseno["puntaje"] <= MEJORA_PARECIDO * flojo["puntaje"] and cerca <= 1.2 * lejos
                    piso = TRAZO_ACEPTABLE if cerca <= MEJORA_PARECIDO * lejos or gana else TRAZO_MINIMO
                if peor < piso or colada > 0 or quemado > SATURACION_MAXIMA or liso > 0:
                    break
            tabla[f"{fuerza:.2f}"] = round(peor, 2)
            if control:
                o.calibracion_fuga[f"{fuerza:.2f}"] = round(colada, 3)
            print(f"Fuerza {fuerza:.2f}: peor escena con el trazo al {peor:.0%} de la fuerza {serie[-1]:.2f}"
                  + (f"; colores {quemado - 1:+.0%} más saturados" if quemado > SATURACION_MAXIMA else "")
                  + ("; borra el fondo de la escena" if liso > 0 else "")
                  + (f"; el traje oficial se cuela en otra escena (+{colada:.0%} de {control[0]})." if colada else "."),
                  flush=True)
            if parecido:
                print(f"  Distancia al diseño oficial: {cerca:.3f} (a {serie[-1]:.2f}: {lejos:.3f}).", flush=True)
            if diseno:
                print(f"  Diseño: {en_palabras(diseno)}.", flush=True)
            if peor >= piso and not colada and quemado <= SATURACION_MAXIMA and not liso:
                elegida, pixeles = fuerza, primera
                break
        tabla[f"{serie[-1]:.2f}"] = 1.0
        fase("muestra", 0, f"Guardando la muestra (fuerza {elegida:.2f})")
        Image.fromarray(pixeles).save(destino)
        # el retrato de la ficha, con la fuerza elegida: de cerca, en cuadrado y enmarcado
        try:
            if not getattr(o, "sin_retrato", False):   # con los dos modelos, el retrato es el de Anima
                fase("retrato", 0, "Pintando el retrato de la ficha")
                cara = pintar(elegida, positivo_retrato, negativo_retrato, o.semilla + 7, 1024, 1024)
                enmarcar(cara, color_brillo(o.etiquetas)).save(Path(destino).with_name("retrato.png"))
            fase("retrato", 1, "Retrato listo")
        except Exception:  # noqa: BLE001 — sin retrato queda la muestra recortada, como antes
            logging.exception("No se pudo pintar el retrato")
        sirve = True
        if libres_cambios and getattr(o, "comparar", None):
            try:
                sirve = o.comparar()
            except Exception:  # noqa: BLE001 — sin comparar se sigue como siempre
                logging.exception("No se pudo comparar el segundo intento antes de las pruebas")
            if not sirve:
                print("El primer intento es más fiel: no se pintan las pruebas de este.", flush=True)
        if libres_cambios and sirve:
            try:
                fase("retrato", 1, "Midiendo hasta qué fuerza se le puede cambiar el diseño")
                o.fuerza_cambios = obediencia.medir(
                    lambda f, i: pintar(f, libres_cambios[i][1], negativo, o.semilla + 20 + i), etiquetador_wd(o),
                    [p for p, _ in libres_cambios], elegida, lambda t: print(t, flush=True))
                print(f"Fuerza para cambiarle el diseño: {obediencia.en_palabras(o.fuerza_cambios)} "
                      f"(con el suyo, {elegida:.2f}).", flush=True)
            except Exception:  # noqa: BLE001
                logging.exception("No se pudo medir hasta qué fuerza se le puede cambiar el diseño")
            if not getattr(o, "sin_retrato", False):
                try:
                    def con_otra_ropa(prompts):   # todos los textos primero: así el codificador entra a la placa una sola vez
                        listos = [nodes.CLIPTextEncode().encode(textos(), para_modelo(o, t, True))[0] for t in prompts]
                        return pintar_juntas([(elegida, p, negativo, o.semilla + 40 + i) for i, p in enumerate(listos)])

                    revisar_ropa(o, Path(destino).parent, con_otra_ropa)
                except Exception:  # noqa: BLE001 — es una revisión extra: la LoRA y la muestra ya están
                    logging.exception("No se pudo revisar al personaje con otra ropa")
        cache.clear()
    lora = None   # suelta el archivo: con él abierto Windows no deja reemplazarlo
    memoria.unload_all_models()
    gc.collect()
    if getattr(o, "fuerza_cambios", None):
        try:
            obediencia.guardar(o.salida, o.fuerza_cambios)
            comprimir(o.salida)
        except (OSError, ValueError):
            logging.exception("No se pudo guardar la fuerza para cambios en la LoRA")
    arriba = [f for f in serie if f > elegida]
    if arriba and elegida == serie[-1] and tabla[f"{arriba[-1]:.2f}"] < QUEMADA:
        o.notas.append(f"La LoRA quema la imagen ya a {arriba[-1]:.2f}: quedó sobreentrenada. "
                       "Reentrená con menos pasos o una tasa más baja.")
    elif elegida < o.fuerza and any(o.calibracion_fuga.values()):
        o.notas.append(f"A {o.fuerza:.2f} el traje oficial se colaba en escenas con otra ropa: la ficha usa "
                       f"{elegida:.2f}, que respeta la vestimenta de Escena.")
    elif elegida < o.fuerza:
        o.notas.append(f"A {o.fuerza:.2f} la LoRA quemaba alguna escena (trazo, colores saturados o fondo): la ficha usa "
                       f"{elegida:.2f}, que aguanta cambio de traje y de fondo.")
    print(f"Muestra guardada a fuerza {elegida:.2f} ({prueba.rsplit('.', 1)[0]}).", flush=True)
    return elegida, tabla


PARCIAL = "resultado-anima.json"


def version_wai(o, sin_retrato=False):
    """El mismo pedido para WAI / Illustrious: su checkpoint, su archivo y sus ajustes."""
    wai = copy.copy(o)
    wai.notas = o.notas if not sin_retrato else []
    wai.etiquetas = []
    wai.familia, wai.salida, wai.modelo_base = "checkpoint", o.salida_wai, o.modelo_wai
    wai.lr, wai.resolucion, wai.sin_retrato = o.lr_wai, o.resolucion_wai, sin_retrato
    return wai


ROPA_COMPLETA = 0.8   # con esta parte de las prendas el traje se ve entero
VENTAJA_ANTERIOR = 0.95   # la LoRA anterior se queda solo si es claramente más fiel que la nueva


def que_pierde(nueva, anterior):
    """Lo que la LoRA nueva hace claramente peor que la anterior, cosa por cosa: (distancia, ropa, diseño) de cada una. Con un
    solo puntaje, una cara mejor tapaba un traje peor (pedido del 26-12-2026: no perder ni el personaje ni la vestimenta).
    Una diferencia que sigue dentro de lo fiel no cuenta."""
    (d1, r1, x1), (d0, r0, x0) = nueva, anterior
    pierde = []
    if d1 > max(d0 + 0.03, FIDELIDAD):
        pierde.append("el parecido del personaje")
    if r1 is not None and r0 is not None and r1 < min(r0 - 0.15, ROPA_COMPLETA):
        pierde.append("prendas del traje")
    if x1 and x0:
        if x1["traje"] > max(x0["traje"] + 1.0, TRAJE_FIEL):
            pierde.append("los colores del traje")
        if x1["detalles"] < min(x0["detalles"] - 0.05, DETALLES_FIEL):
            pierde.append("detalles del diseño")
        if abs(x1["proporcion"] or 0) > max(abs(x0["proporcion"] or 0) + 0.05, PROPORCION_FIEL):
            pierde.append("las proporciones")
    return pierde


def contra_anterior(o, trabajo, resultado):
    """Reentrenamiento: la LoRA nueva contra la que ya tenía la ficha, con la misma escena y la misma semilla. Si la
    anterior es más fiel al diseño, vuelve a su lugar con su fuerza: reentrenar nunca empeora a un personaje."""
    import shutil
    anterior = Path(o.anterior) if getattr(o, "anterior", "") else None
    if not anterior or not anterior.is_file() or not (trabajo / "muestra.png").is_file():
        return
    nueva, vieja = trabajo / "comparar" / "nueva", trabajo / "comparar" / "anterior"
    try:
        for carpeta in (nueva, vieja):
            carpeta.mkdir(parents=True, exist_ok=True)
        shutil.copy2(trabajo / "muestra.png", nueva / "muestra.png")
        fase("muestra", .5, "Comparando con la LoRA anterior")
        prueba = copy.copy(o)
        prueba.salida, prueba.una_sola, prueba.notas = str(anterior), o.fuerza_anterior, []
        generar_muestra(prueba, vieja / "muestra.png")
        puntos = []
        for carpeta in (nueva, vieja):
            distancia = fidelidad(prueba, carpeta)
            if distancia is None:
                return
            puntos.append((distancia, cobertura_ropa(prueba, carpeta), diseno_muestra(prueba, carpeta)))
        medidas = all(d for _, _, d in puntos)
        notas = [puntaje_fiel(c, r, d if medidas else None) for c, r, d in puntos]
    except Exception:  # noqa: BLE001 — sin poder comparar queda la nueva, como siempre
        logging.exception("No se pudo comparar con la LoRA anterior")
        return
    resultado["contra_anterior"] = {"nueva": round(notas[0], 3), "anterior": round(notas[1], 3),
                                    "fuerza_nueva": resultado.get("fuerza")}
    # si cada una pierde algo distinto, decide el puntaje de las dos
    pierde = que_pierde(*puntos) if not que_pierde(*puntos[::-1]) else []
    if pierde:
        resultado["contra_anterior"]["pierde"] = pierde
    if not pierde and notas[1] >= notas[0] * VENTAJA_ANTERIOR:
        o.notas.append(f"Más fiel que la LoRA anterior ({notas[0]:.3f} contra {notas[1]:.3f}; menos es mejor).")
        print(o.notas[-1], flush=True)
        return
    shutil.copy2(o.salida, nueva / Path(o.salida).name)   # la nueva queda guardada por si se la quiere probar
    shutil.copy2(anterior, o.salida)
    shutil.copy2(vieja / "muestra.png", trabajo / "muestra.png")
    (trabajo / "retrato.png").unlink(missing_ok=True)
    resultado.pop("retrato", None)
    for nombre in resultado.pop("pruebas", []):   # eran de la nueva, igual que su refuerzo
        (trabajo / nombre).unlink(missing_ok=True)
    if resultado.get("rasgos_reforzados"):
        import revision
        resultado["rasgos"] = revision.sin_peso(resultado["rasgos"], resultado.pop("rasgos_reforzados"))
    resultado.update(fuerza=o.fuerza_anterior, conservada=True)
    o.notas.append(f"La LoRA nueva perdía {', '.join(pierde)}: queda la anterior." if pierde else
                   f"La LoRA anterior es más fiel ({notas[1]:.3f} contra {notas[0]:.3f}; menos es mejor): queda esa.")
    print(o.notas[-1], flush=True)


def una_vuelta(o, trabajo):
    """Entrena una LoRA entera: pesos, etiquetas, calibración, muestra y autocontrol."""
    resultado = {"ok": True, "archivo": Path(o.salida).name, **entrenar_con_reintentos(o)}
    completar(o, resultado)
    if not o.sin_muestra:
        muestra_y_retrato(o, trabajo, resultado)
        autocontrol(o, trabajo, resultado)
        if not es_wai(o):
            contra_anterior(o, trabajo, resultado)
        anotar_sobrantes(o, trabajo, resultado)   # sobre la muestra que quedó
        revisar_trajes(o, trabajo, resultado)     # una sola vez, con la LoRA que ganó
    return resultado


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--comfy", required=True)
    a.add_argument("--dataset", required=True)
    a.add_argument("--salida", required=True)
    a.add_argument("--trabajo", required=True, help="carpeta donde se escribe resultado.json")
    a.add_argument("--nombre", default="LoRA")
    a.add_argument("--disparador", default="")
    a.add_argument("--base-texto", default="1girl, solo")
    a.add_argument("--estilo", default="", help="etiquetas de estilo del anime de origen, para la muestra y el retrato")
    a.add_argument("--rasgos-falsos", default="", help="etiquetas que el personaje no tiene, separadas por comas")
    a.add_argument("--pasos", type=int, default=600)
    a.add_argument("--rango", type=int, default=16)
    a.add_argument("--lr", type=float, default=0.00012)
    a.add_argument("--suavizar", type=float, default=0.0)   # a prueba: 0 es el ritmo constante de siempre
    a.add_argument("--resolucion", type=int, default=448)
    a.add_argument("--semilla", type=int, default=41222)
    a.add_argument("--modelo-base", default="anima-base-v1.0.safetensors")
    a.add_argument("--bf16", action="store_true")
    a.add_argument("--descarga", action="store_true", help="descarga bloques a RAM (menos VRAM, más lento)")
    a.add_argument("--fuerza", type=float, default=1.0, help="fuerza máxima: la calibración baja desde acá hasta que la LoRA no queme la imagen")
    a.add_argument("--sin-muestra", action="store_true", help="no generar la imagen de muestra al terminar")
    a.add_argument("--puerto", type=int, default=8188)
    a.add_argument("--familia", choices=("anima", "checkpoint", "ambas"), default="anima",
                   help="para qué modelo: Anima, WAI / Illustrious (checkpoint) o las dos LoRA en el mismo trabajo")
    a.add_argument("--modelo-wai", default="WAI-Nsfw-Illustrious-17.safetensors")
    a.add_argument("--salida-wai", default="", help="archivo de la LoRA de WAI")
    a.add_argument("--lr-wai", type=float, default=LR_WAI)
    a.add_argument("--resolucion-wai", type=int, default=RESOLUCION_WAI)
    a.add_argument("--identidad", default="", help="personaje y serie en Danbooru, para WAI")
    a.add_argument("--anterior", default="", help="copia de la LoRA que tenía la ficha, para comparar y quedarse con la mejor")
    a.add_argument("--retrato-ficha", default="", help="retrato de la ficha que se reentrena, si nada más prueba quién es")
    a.add_argument("--fuerza-anterior", type=float, default=0.9)
    a.add_argument("--marca", default="")
    a.add_argument("--log", default="")
    o = a.parse_args()
    if o.familia != "anima" and not o.salida_wai:
        a.error("--familia checkpoint o ambas necesita --salida-wai")
    o.notas, o.etiquetas = [], []
    _fases["lista"] = tramos(o.sin_muestra)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    trabajo = Path(o.trabajo)
    trabajo.mkdir(parents=True, exist_ok=True)
    marca = Path(o.marca) if o.marca else None
    inicio = time.time()
    if marca:
        marca.parent.mkdir(parents=True, exist_ok=True)
        marca.write_text(json.dumps({"pid": os.getpid(), "nombre": o.nombre, "inicio": inicio,
                                     "log": o.log, "origen": "programa"}), encoding="utf-8")
    resultado = {"ok": False}
    try:
        if o.familia == "checkpoint":
            resultado = una_vuelta(version_wai(o), trabajo)
            resultado["familia"] = "checkpoint"
        elif o.familia == "ambas":
            wai = version_wai(o, sin_retrato=True)
            o.familia = "anima"
            _fases.update(vueltas=2, prefijo="Anima · ")
            resultado = una_vuelta(o, trabajo)
            # si el trabajo se corta en la vuelta de WAI, la LoRA de Anima y su ficha no se pierden
            (trabajo / PARCIAL).write_text(json.dumps({**resultado, "notas": o.notas}, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
            _fases.update(vuelta=1, prefijo="WAI · ")
            try:
                (trabajo / "wai").mkdir(exist_ok=True)
                AJUSTE.update(peso_maximo=PESO_REFERENCIA_MAXIMO, parecido=PARECIDO_FAN_ART)
                resultado["wai"] = una_vuelta(wai, trabajo / "wai")
            except Exception as error:  # noqa: BLE001 — la de Anima ya está lista: se guarda igual
                logging.exception("Falló la LoRA de WAI")
                resultado["wai"] = {"ok": False, "error": (str(error) or type(error).__name__)[:300]}
                o.notas.append("No se pudo entrenar la LoRA de WAI: " + resultado["wai"]["error"])
            if wai.notas:
                resultado["wai"]["notas"] = wai.notas
        else:
            resultado = una_vuelta(o, trabajo)
    except BaseException as error:  # noqa: BLE001 — también KeyboardInterrupt: queda registrado
        logging.exception("Falló el entrenamiento")
        mensaje = str(error) or type(error).__name__
        if "out of memory" in mensaje.lower():
            mensaje = "La GPU se quedó sin memoria. Bajá la resolución o el rango, o activá «Ahorrar VRAM»."
        resultado = {"ok": False, "error": mensaje[:400]}
    finally:
        resultado["segundos"] = round(time.time() - inicio)
        contar_tiempo(time.time())
        resultado["tiempos"] = _fases["tiempos"]
        if o.notas:
            resultado["notas"] = o.notas
        (trabajo / "resultado.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
        if marca:
            try:
                if json.loads(marca.read_text(encoding="utf-8")).get("pid") == os.getpid():
                    marca.unlink()
            except (OSError, ValueError):
                pass
    sys.exit(0 if resultado.get("ok") else 1)


if __name__ == "__main__":
    main()
