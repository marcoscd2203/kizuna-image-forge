"""«Agregar un traje»: de una imagen (un traje alternativo, uno oficial o el de un fan art que elige el usuario) a la lista
de trajes de una ficha, sin reentrenar (pedido del 26-12-2026). La PC lee las prendas con los etiquetadores WD y Camie y,
si Gemini está disponible, él la mira y completa lo que falte. La LoRA y el resto de la ficha no se tocan."""
import base64
import io
import re

from puente import gemini, gemini_vision
from puente.imagenes_web import (OUTFIT_ACTION, OUTFIT_BASICS, OUTFIT_EXTRA, ROPA_TAG, outfit_name, prendas_en_orden,
                                 traje_completo)

SEGURO = 0.35
MAXIMO = 20          # trajes por ficha: la lista de Escena los muestra todos
PEDIDO = """Estas imágenes muestran a «{nombre}» con un traje que hay que copiar igual. Un etiquetador anotó estas prendas, con
errores y faltantes: {prendas}

Vestilo de la cabeza a los pies como si tuvieras que coserlo. Respondé SOLO un objeto JSON:
{{"titulo": "", "abrigo": [], "arriba": [], "abajo": [], "medias": [], "calzado": [], "cuello": [], "otros": [], "equivocadas": []}}
- "titulo": nombre corto del traje en castellano (Uniforme de verano, Vestido de gala…), sin el nombre del personaje.
- Cada lista: etiquetas de Danbooru de lo que SE VE, con su color y su forma (white_jacket, pleated_skirt además de black_skirt).
  Un vestido o una prenda entera va en "arriba". Si una zona no se ve, su lista va vacía: no inventes.
- "equivocadas": las anotadas que no se ven o son de otro color.
- El adorno del pelo que lleva siempre es del personaje, no del traje.
Solo etiquetas que existan en Danbooru, en minúsculas y con guiones bajos. Si dudás de una, no la pongas."""


def _es_prenda(tag):
    return bool((ROPA_TAG.search(tag) or tag in OUTFIT_EXTRA) and "hair" not in tag and not OUTFIT_ACTION.search(tag))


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
    vistas = [str(e.get("etiqueta", "")) for e in etiquetar(datos).get("etiquetas") or []
              if e.get("tipo") == "general" and float(e.get("prob") or 0) >= SEGURO]
    prendas, titulo, ayudo = [t for t in vistas if _es_prenda(t)], "", False
    if gemini.ve_imagenes():
        try:
            fila = gemini.ver(PEDIDO.format(nombre=nombre, prendas=", ".join(prendas) or "ninguna"), [_parte(datos)])
            zonas = [fila.get(z) for z in gemini_vision.ZONAS_TRAJE]
            sirven = gemini_vision.validas(zonas)
            suyas = [t for z in zonas if isinstance(z, list) for t in map(gemini_vision.clave, z) if t in sirven
                      and "hair" not in t and not OUTFIT_ACTION.search(t)]   # la zona ya dice que es una prenda
            if len(suyas) >= 2:
                malas = {gemini_vision.clave(t) for t in fila.get("equivocadas") or [] if isinstance(t, str)}
                prendas, ayudo = list(dict.fromkeys([*suyas, *(t for t in prendas if t not in malas)])), True
                titulo = re.sub(r"[:\n\r]+", " ", str(fila.get("titulo") or "")).strip()[:40]
                titulo = titulo[:1].upper() + titulo[1:]
        except (gemini.GeminiError, OSError, ValueError, TypeError, AttributeError):
            pass   # con lo que vieron los etiquetadores de la PC alcanza
    prendas = prendas_en_orden(prendas)
    if len(prendas) < 2:
        raise ValueError("No se reconoce la ropa en esta imagen: probá con una donde el traje se vea entero y de frente.")
    titulo = titulo or outfit_name(prendas) or next((t for k, t in OUTFIT_BASICS if any(k in p for p in prendas)), "Traje")
    return {"titulo": titulo, "prendas": prendas, "gemini": ayudo}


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
