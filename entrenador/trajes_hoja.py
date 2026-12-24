"""Las prendas de cada traje alternativo de la hoja de personaje: recorta cada imagen de la sección «Trajes
alternativos» (las cajas que ubicó puente/hoja_personaje.guardar_trajes_hoja con el OCR) y la etiqueta con WD.
Deja en «trajes-hoja.json» las líneas «Nombre: prendas» que la ficha usa como trajes alternativos.

Corre con el Python de ComfyUI, como el resto del entrenador:
    python trajes_hoja.py --carpeta <dataset> --herramientas <datos/herramientas>
Termina con una línea «RESULTADO {json}».
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

UMBRAL = 0.35
MISMO_TRAJE = 0.5     # parte de las prendas en común con la ilustración principal
LADO_MINIMO = 448      # los recortes de la hoja son chicos (~100 × 150 px): se agrandan para el etiquetador
NO_PRENDA = ("holding", "zettai", "print", "trim", "lace", "frills", "buttons", "pocket", "strap", "cleavage", "official_alternate", "alternate_", "clothes_writing")


def prendas(generales, el, tope=14):
    """Las prendas del recorte, de la más segura a la menos: un solo color por prenda («black_bow» y «blue_bow» en el
    mismo moño: queda el más seguro) y sin la genérica si está la precisa («ribbon» con «white_ribbon»)."""
    vistas = sorted(((t, p) for t, p in generales.items() if p >= UMBRAL and el.es_prenda(t)
                     and not t.startswith(NO_PRENDA)), key=lambda x: -x[1])
    elegidas, bases = [], set()
    for t, _ in vistas:
        color = el.color_prenda(t)
        base = t[len(color) + 1:] if color else ""
        if base:
            if base in bases:
                continue
            bases.add(base)
        elegidas.append(t)
    return el.sin_genericas(elegidas)[:tope]


SEGURO_PROPIO = 0.2    # una prenda que el traje principal no tiene se anota aunque WD la vea con menos seguridad
SEGURO_COLOR = 0.1     # para ponerle color a una prenda que quedó sin él
MINIMO_PROPIAS = 4     # con menos prendas propias que estas, las compartidas se quedan: describir de menos es peor
SIN_FORMA = {"jewelry", "shoes", "clothes", "footwear", "open_clothes", "skirt", "dress", "shirt", "jacket", "coat",
             "bow", "ribbon", "belt", "sleeveless", "midriff", "navel", "bare_shoulders", "off_shoulder"}


# Con poca seguridad WD también «ve» ropa interior, piel y mangas de otro largo: de lo flojo, eso no entra
DUDOSO = re.compile(r"^(?:no_|stomach|armpits|underwear|(?:\w+_)?(?:bra|panties)$|(?:long|short)_sleeves|sleeves_past|sleeveless|"
                    r"bikini_under|mask$|collar$|hood$|\w*(?:pantyhose|thighhighs)$)")
MAX_DUDOSAS = 5
# Lo que hace reconocible a un disfraz y no es una prenda para el resto del entrenador
UTILERIA = re.compile(r"(?:^|_)(?:skates|ofuda|guanmao|jiangshi|pelvic_curtain|id_card|lanyard|nun|witch|cheerleader|wings|tail_bow)$")


def prendas_propias(puntajes, base, el, tope=18, puntajes_base=None):
    """Las prendas que distinguen a un traje alternativo del principal (24-12-2026, con Marine, Moona y Nene).
    La LoRA completa con el traje principal todo lo que los dos comparten: «belt», «midriff» o «black_footwear» en el
    traje de idol de Moona traían sus botas y su vestido de siempre. Lo compartido sale, lo propio entra aunque WD lo vea
    con poca seguridad («overskirt» 0,20, «coat_on_shoulders» 0,28) y cada prenda sin color recibe el suyo.
    Lo compartido que da la forma del torso («crop_top») queda: sin eso Moona salía con la panza tapada.
    puntajes: {etiqueta: probabilidad} sin umbral. base: las etiquetas del traje principal; puntajes_base, los suyos."""
    base = {t.lower() for t in base}
    vistas = prendas(puntajes, el, 40)
    vistas += [t for t, p in puntajes.items() if p >= UMBRAL and UTILERIA.search(t) and t not in vistas]
    if not base:
        return con_color(vistas, puntajes, el)[:tope]
    dudosas = {t: p for t, p in puntajes.items() if SEGURO_PROPIO <= p < UMBRAL and t not in base}
    # «prendas» filtra con UMBRAL: se le pasan por encima de él conservando el orden, y siempre detrás de las seguras
    extra = [t for t in prendas({t: UMBRAL + p for t, p in dudosas.items()}, el, 40) if not DUDOSO.search(t)][:MAX_DUDOSAS]
    propias = [t for t in vistas if t not in base and t not in SIN_FORMA and not re.search(r"^(?:underwear|stomach|armpits|bra)$", t)]
    if len(propias) < MINIMO_PROPIAS:
        propias = [t for t in vistas if t not in base] + [t for t in vistas if t in base]
    pintadas = {t[len(el.color_prenda(t)) + 1:] for t in propias if el.color_prenda(t)}
    for t in extra:
        color = el.color_prenda(t)
        nombre = t[len(color) + 1:] if color else t
        if t in SIN_FORMA or t in propias or (color and nombre in pintadas):
            continue
        pintadas |= {nombre} if color else set()
        propias.append(t)
    genericas = [t for t in vistas if t in el.GENERICAS_ROPA and t not in propias]
    pintadas_nuevas = [t for t in con_color(genericas, puntajes, el) if t not in genericas and t not in propias
                       and t[len(el.color_prenda(t)) + 1:] not in pintadas]
    torso = [t for t in ("crop_top", "navel", "leotard", "bikini", "swimsuit") if puntajes.get(t, 0) >= UMBRAL and t not in propias]
    lista = el.sin_genericas(torso + con_color(propias, puntajes, el) + pintadas_nuevas)[:tope]
    color = color_dominante(puntajes, el)
    # el naranja de Nene seguía en su traje rosa aunque dijera «pink_skirt»: el tono general lo saca
    return lista + [f"{color}_theme"] if color and color != color_dominante(puntajes_base or {}, el) else lista


def color_dominante(puntajes, el):
    """El color que más se repite en las prendas del traje, sumando los puntajes de WD («pink_skirt», «pink_choker»…)."""
    suma = {}
    for t, p in puntajes.items():
        color = el.color_prenda(t)
        if color and el.es_prenda(t):
            suma[color] = suma.get(color, 0) + p
    return max(suma, key=suma.get) if suma else ""


def con_color(etiquetas, puntajes, el):
    """A cada prenda genérica sin color («dress») le pone el más probable que haya visto WD («blue_dress»)."""
    salida = []
    for t in etiquetas:
        if t in el.GENERICAS_ROPA and not any(o != t and o.endswith("_" + t) and el.color_prenda(o) for o in etiquetas):
            colores = [(p, o) for o, p in puntajes.items() if p >= SEGURO_COLOR and o.endswith("_" + t)
                       and el.color_prenda(o) and o == f"{el.color_prenda(o)}_{t}"]
            t = max(colores)[1] if colores else t
        if t not in salida:
            salida.append(t)
    return salida


def todos_los_puntajes(etiquetador, rgb):
    """Los puntajes generales de WD sin umbral: los flojos también dicen de qué traje se trata."""
    probabilidades = etiquetador.probabilidades(rgb)
    return {n: float(p) for n, c, p in zip(etiquetador.nombres, etiquetador.categorias, probabilidades)
            if c == 0 and p >= SEGURO_COLOR}


LARGOS = {"absurdly_long_hair", "very_long_hair", "long_hair", "medium_hair", "short_hair", "very_short_hair"}


def etiquetas_seguras(puntajes):
    """Las etiquetas por encima del umbral. El largo del pelo va siempre: si ninguno llega, el más probable (Nene de
    jiangshi tiene el pelo corto con 0,22 y ningún otro largo a la vista)."""
    seguras = [t for t, p in puntajes.items() if p >= UMBRAL]
    largos = {t: p for t, p in puntajes.items() if t in LARGOS and p >= SEGURO_PROPIO}
    if largos and not LARGOS & set(seguras):
        seguras.append(max(largos, key=largos.get))
    return seguras


def base_de_las_oficiales(carpeta):
    """Las etiquetas del traje principal según las imágenes oficiales del dataset: las que están en la mitad o más.
    Con menos de dos imágenes no alcanza para saberlo y no se saca nada."""
    textos = [{t.strip().lower() for t in a.read_text(encoding="utf-8", errors="replace").split(",") if t.strip()}
              for a in sorted(Path(carpeta).glob("oficial-*.txt"))]
    if len(textos) < 2:
        return set()
    return {t for t in set().union(*textos) if sum(t in x for x in textos) * 2 >= len(textos)}


def nombre_final(nombre, etiquetas):
    """El OCR lee «cin blazer» con o sin blazer: el uniforme se nombra por lo que se ve."""
    if nombre.startswith("Uniforme"):
        return "Uniforme" if {"blazer", "jacket", "red_jacket"} & set(etiquetas) else "Uniforme sin blazer"
    return nombre


def etiquetar(carpeta, herramientas):
    from PIL import Image
    import numpy as np
    sys.path.append(str(Path(herramientas) / "lib"))
    import entrenar_lora as el
    import video_dataset as vd
    archivo = Path(carpeta) / "trajes-hoja.json"
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    hoja = Path(carpeta) / "hojas" / datos["hoja"]
    modelos = Path(herramientas) / "modelos"
    etiquetador = vd.Etiquetador(modelos / "wd-vit-tagger-v3.onnx", modelos / "wd-vit-tagger-v3.csv")
    with Image.open(hoja) as imagen:
        imagen = imagen.convert("RGB")
    lineas, usados, base = [], set(), base_de_las_oficiales(carpeta)
    for traje in datos["trajes"]:
        recorte = imagen.crop(tuple(traje["caja"]))
        escala = max(1.0, LADO_MINIMO / max(recorte.size))
        recorte = recorte.resize((round(recorte.width * escala), round(recorte.height * escala)), Image.Resampling.LANCZOS)
        etiquetas = prendas_propias(todos_los_puntajes(etiquetador, np.array(recorte)), base, el, tope=14)
        traje["prendas"] = etiquetas
        if not etiquetas:
            continue
        nombre = nombre_final(traje["nombre"], etiquetas)
        base, n = nombre, 2
        while nombre in usados:
            nombre, n = f"{base} {n}", n + 1
        usados.add(nombre)
        traje["nombre"] = nombre
        lineas.append(f"{nombre}: {', '.join(etiquetas)}")
    datos["lineas"] = lineas
    archivo.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "trajes": lineas}


def etiquetar_oficiales(carpeta, herramientas):
    """Las ilustraciones de la página oficial (puente/sitio_oficial.py): la primera es el traje principal; las que
    llevan esa misma ropa en otra pose también lo son, y el resto son los alternativos."""
    from PIL import Image
    import numpy as np
    sys.path.append(str(Path(herramientas) / "lib"))
    import entrenar_lora as el
    import video_dataset as vd
    modelos = Path(herramientas) / "modelos"
    etiquetador = vd.Etiquetador(modelos / "wd-vit-tagger-v3.onnx", modelos / "wd-vit-tagger-v3.csv")
    vistas = []
    for archivo in sorted((Path(carpeta) / "trajes-oficiales").glob("*.png")):
        with Image.open(archivo) as imagen:
            puntajes = todos_los_puntajes(etiquetador, np.array(imagen.convert("RGB")))
        vistas.append((archivo.name, prendas(puntajes, el, 22), etiquetas_seguras(puntajes), puntajes))
    if not vistas or not vistas[0][1]:
        return {"ok": False, "error": "sin prendas en la ilustración principal"}
    ancla = set(vistas[0][1])
    principales = [i == 0 or len(ancla & set(p)) / max(1, len(ancla | set(p))) >= MISMO_TRAJE
                   for i, (_, p, _, _) in enumerate(vistas)]
    base = {t for es, (_, _, e, _) in zip(principales, vistas) if es for t in e}
    filas = [{"archivo": n, "prendas": p if es else prendas_propias(puntajes, base, el, puntajes_base=vistas[0][3]), "etiquetas": e, "principal": es}
             for es, (n, p, e, puntajes) in zip(principales, vistas)]
    return {"ok": True, "oficiales": filas}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--carpeta", required=True)
    a.add_argument("--herramientas", required=True)
    a.add_argument("--oficiales", action="store_true")
    o = a.parse_args()
    try:
        resultado = (etiquetar_oficiales if o.oficiales else etiquetar)(o.carpeta, o.herramientas)
    except Exception as error:  # noqa: BLE001
        resultado = {"ok": False, "error": f"{type(error).__name__}: {error}"}
    print("RESULTADO " + json.dumps(resultado, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
