"""Rasgos no humanos (orejas puntiagudas o de animal, cuernos, cola, colmillos) que el etiquetador ve por error.

Azuma Yachiho es humana y salió elfa (21-12-2026): WD leyó «pointy_ears» en sus pocas referencias oficiales y pasó por
rasgo del diseño a la LoRA y a la ficha. Un rasgo así tiene que estar confirmado antes de entrenar, en personajes nuevos
y en reentrenos: por las publicaciones del personaje en Danbooru o, si Danbooru no lo conoce, por el resto del dataset."""
import json
import re
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

NO_HUMANO = re.compile(r"^(?:.+_ears|.*elf|(?:.*_)?horns?|(?:.*_)?tails?|fangs?|fang_out|skin_fangs?|sharp_teeth|scales|"
                       r"third_eye|gills)$")
# peinados, adornos y gestos que terminan igual
NO_ES = re.compile(r"^(?:no|fake|hair|holding|low|side|covered|covering|itself|herself|bookshelf|shelf)_|"
                   r"^(?:.*shelf|.*self|.*_quad_tails|quad_tails|short_tails)$")
MINIMO_PUBLICACIONES = 20   # con menos, Danbooru no dice nada del personaje
PARTE_DANBOORU = 0.05       # en menos de esta parte de sus publicaciones, no es un rasgo suyo
PARTE_DATASET = 0.10        # sin Danbooru: lo mismo, sobre las imágenes que no son la referencia
MINIMO_DATASET = 8
EXTENSIONES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def clave(tag):
    return re.sub(r":[\d.]+$", "", str(tag).strip().strip("()")).strip().lower().replace(" ", "_")


def es_no_humano(tag):
    tag = clave(tag)
    return bool(NO_HUMANO.match(tag)) and not NO_ES.search(tag)


def _publicaciones(*tags):
    url = "https://danbooru.donmai.us/counts/posts.json?" + urlencode({"tags": " ".join(tags)})
    for intento in (1, 2):   # dos consultas seguidas a veces se rechazan
        try:
            with urlopen(Request(url, headers={"User-Agent": "KizunaImageForge/1.0"}), timeout=6) as respuesta:
                return int(json.loads(respuesta.read(10_000))["counts"]["posts"])
        except OSError:
            if intento == 2:
                raise
            time.sleep(1)


def _personaje(nombre):
    """La etiqueta de Danbooru, o "" si no la hay o si es el personaje en general y se pidió una versión."""
    from puente.imagenes_web import character_source
    from puente.nombres import faltan
    hallado = character_source(nombre)
    if not hallado or faltan(nombre, hallado[0], hallado[1]):
        return ""
    return hallado[0]


def revisar(carpeta, nombre, personaje=_personaje, publicaciones=_publicaciones):
    """(falsos, confirmados): los rasgos no humanos de las descripciones del dataset, según sean o no del personaje.
    El que no se puede comprobar no va en ninguna de las dos listas y todo sigue como estaba."""
    textos = {}
    for imagen in Path(carpeta).iterdir():
        txt = imagen.with_suffix(".txt")
        if imagen.suffix.lower() in EXTENSIONES and txt.is_file():
            textos[imagen.name.lower()] = {clave(t) for t in txt.read_text(encoding="utf-8-sig").replace("\n", ",").split(",")}
    candidatos = Counter(t for tags in textos.values() for t in tags if es_no_humano(t))
    if not candidatos:
        return [], []
    usuario = [tags for n, tags in textos.items() if n.startswith("referencia-")]
    resto = [tags for n, tags in textos.items() if not n.startswith(("referencia-", "oficial-"))]
    try:
        tag = personaje(nombre)
        total = publicaciones(tag) if tag else 0
        if not tag:
            # poco publicado: la búsqueda por nombre no lo da, su etiqueta exacta sí («azuma_yachiho», 32)
            palabras = clave(nombre).split("_")
            for tag in dict.fromkeys(["_".join(palabras), "_".join(reversed(palabras))]):
                total = publicaciones(tag) if re.fullmatch(r"[a-z0-9_():'.-]{3,80}", tag) else 0
                if total >= MINIMO_PUBLICACIONES:
                    break
        responde = True
    except Exception:  # noqa: BLE001 — sin conexión el dataset solo puede confirmar: nada se da por falso a ciegas
        tag, total, responde = "", 0, False
    falsos, confirmados = [], []
    for rasgo in candidatos:
        suyas = sum(rasgo in tags for tags in usuario)
        if suyas >= 2 and suyas * 2 >= len(usuario):   # el diseño que pasó el usuario lo muestra: manda
            confirmados.append(rasgo)
            continue
        parte, minimo = None, PARTE_DANBOORU
        if total >= MINIMO_PUBLICACIONES:
            try:
                parte = publicaciones(tag, rasgo) / total
            except Exception:  # noqa: BLE001
                continue
        if parte is None and len(resto) >= MINIMO_DATASET:
            parte, minimo = sum(rasgo in tags for tags in resto) / len(resto), PARTE_DATASET
        if parte is not None:
            if parte >= minimo:
                confirmados.append(rasgo)
            elif responde:
                falsos.append(rasgo)
    return sorted(falsos), sorted(confirmados)


def sin_falsos(texto, falsos):
    """La lista de etiquetas sin los rasgos falsos, también si están con peso o con espacios."""
    fuera = {clave(t) for t in falsos}
    return ", ".join(t.strip() for t in str(texto or "").split(",") if t.strip() and clave(t) not in fuera)
