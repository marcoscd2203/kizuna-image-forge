"""Las ilustraciones oficiales de las talentos de hololive: su página trae el traje principal y todos los alternativos de
cuerpo entero, a 2000 px y sin fondo (pedido del 24-12-2026 con Momosuzu Nene). La primera es siempre el traje principal:
con Shirakami Fubuki, que tiene doce trajes publicados con el mismo peso, el entrenador había elegido otro."""
import io
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

BASE = "https://hololive.hololivepro.com/en/talents/"
ILUSTRACION = re.compile(r"""["'(]([^"'()\s]+_pr-img_\d+\.(?:webp|png|jpe?g))["')]""", re.IGNORECASE)
CARPETA = "trajes-oficiales"
MARCA = ".buscados"
MAXIMO = 14


def direcciones(etiqueta, serie=""):
    """Las páginas donde puede estar: «momosuzu_nene» → …/momosuzu-nene/; el nombre también al revés."""
    if not str(serie or "").lower().startswith("hololive"):
        return []
    nombre = str(etiqueta or "").lower().replace("_(hololive)", "")
    if "(" in nombre:   # pidieron un traje o una versión puntual: el principal de la página no es ese
        return []
    partes = re.sub(r"[^a-z0-9_-]", "", nombre).strip("_").split("_")
    partes = [p for p in partes if p]
    if not partes:
        return []
    return [f"{BASE}{'-'.join(orden)}/" for orden in dict.fromkeys((tuple(partes), tuple(reversed(partes))))]


def ilustraciones(html, pagina=BASE):
    """Las ilustraciones de cuerpo entero en el orden de la página (la primera, el traje principal)."""
    urls = [urljoin(pagina, u) for u in ILUSTRACION.findall(html)]
    return [u for u in dict.fromkeys(urls) if urlsplit(u).hostname == urlsplit(BASE).hostname][:MAXIMO]


def _bajar(url, limite=20_000_000):
    from puente.imagenes_web import AGENT
    with urlopen(Request(url, headers={"User-Agent": AGENT}), timeout=15) as respuesta:
        datos = respuesta.read(limite + 1)
    if len(datos) > limite:
        raise ValueError("Archivo demasiado grande.")
    return datos


def en_blanco(datos):
    """La figura recortada, sobre blanco: el fondo transparente entraba negro al entrenamiento."""
    from PIL import Image
    with Image.open(io.BytesIO(datos)) as imagen:
        imagen = imagen.convert("RGBA")
    caja = imagen.getchannel("A").getbbox()
    if not caja or min(caja[2] - caja[0], caja[3] - caja[1]) < 200:
        raise ValueError("Ilustración vacía o demasiado chica.")
    figura = imagen.crop(caja)
    margen = max(8, figura.height // 40)
    hoja = Image.new("RGB", (figura.width + margen * 2, figura.height + margen * 2), "white")
    hoja.paste(figura, (margen, margen), figura)
    return hoja


def bajar_trajes(carpeta, etiqueta, serie=""):
    """Guarda las ilustraciones en «trajes-oficiales/» (01 es el traje principal). Una vez por dataset; sin internet se
    reintenta la próxima. Devuelve los archivos en orden."""
    destino = Path(carpeta) / CARPETA
    if (destino / MARCA).is_file():
        return sorted(destino.glob("*.png"))
    paginas = direcciones(etiqueta, serie)
    for pagina in paginas:
        try:
            urls = ilustraciones(_bajar(pagina, 5_000_000).decode("utf-8", "replace"), pagina)
        except (OSError, ValueError):
            continue
        guardadas = []
        for n, url in enumerate(urls, 1):
            try:
                imagen = en_blanco(_bajar(url))
            except (OSError, ValueError):
                if n == 1:
                    break   # sin la primera no se sabe cuál es el principal
                continue
            destino.mkdir(parents=True, exist_ok=True)
            archivo = destino / f"{n:02d}.png"
            imagen.save(archivo)
            guardadas.append(archivo)
        if guardadas:
            (destino / MARCA).write_text(json.dumps({"pagina": pagina, "imagenes": urls}), encoding="utf-8")
            return guardadas
    return []


LARGOS = ("absurdly_long_hair", "very_long_hair", "long_hair", "medium_hair", "short_hair", "very_short_hair")
PEINADO = re.compile(r"(?:^|_)(?:ponytail|twintails|braids?|bun|drills|updo|ahoge)$|^(?:wavy|curly|straight)_hair$|"
                     r"^(?:hair_up|two_side_up|one_side_up|hime_cut|bob_cut|hairband|hairclip|hair_(?:flower|bow|ribbon|bun|rings))$|"
                     r"^(?:star|crescent|heart|snowflake|butterfly|skull)_hair_ornament$")


def peinado(etiquetas, base):
    """El peinado de un traje cuando no es el del traje principal: largo, forma y adornos del pelo. Los largos
    entre sí («long» y «very long») son el mismo pelo; el corto del blazer de Moona no."""
    def largo(todas):
        return next((t for t in LARGOS if t in todas), "")
    propio, de_base = largo(etiquetas), largo(base)
    salida = [propio] if propio and de_base and (propio in LARGOS[:3]) != (de_base in LARGOS[:3]) else []
    formas = [t for t in etiquetas if PEINADO.search(t) and t not in base]
    # «braid» sobra con «twin_braids», y «ahoge» con «heart_ahoge»
    return salida + [t for t in formas if not any(o != t and t.rstrip("s") in o for o in formas)]


# Trajes que se reconocen por una prenda y antes quedaban como «Casual con chaqueta 2» o «Kimono 3» (Ayame, 26-12-2026)
RECONOCIBLES = ((re.compile(r"^miko$"), "Miko"), (re.compile(r"^track_(?:jacket|pants|suit)$"), "Deportivo"),
                (re.compile(r"^(?:epaulettes|military_uniform|aiguillette)$"), "Uniforme militar"))
# WD la «ve» en telas claras y volados (el pijama de Shion); un traje oficial no la necesita para describirse
INTIMO = re.compile(r"(?:^|_)(?:see-through|panties|underwear|lingerie|babydoll|bra|nude|naked|topless|nipples|cameltoe)(?:_|$)")
COLORES = {"red": "rojo", "black": "negro", "white": "blanco", "yellow": "amarillo", "purple": "violeta", "pink": "rosa",
           "blue": "azul", "green": "verde", "grey": "gris", "brown": "marrón", "orange": "naranja", "aqua": "celeste"}
FEMENINOS = ("chaqueta", "falda", "camisa", "Mucama", "Armadura", "Bruja", "Enfermera", "Conejita", "Yukata")
PRENDA_DE = {"Kimono": "kimono", "Vestido": "dress", "Casual con chaqueta": "jacket", "Conjunto con falda": "skirt",
             "Conjunto con camisa": "shirt", "Conjunto con suéter": "sweater", "Mucama": "dress", "Invierno": "coat"}


def color_de(raiz, prendas):
    """El color que distingue a un traje de otro con el mismo nombre: el tono general y, si no lo hay, el de la prenda
    que le da el nombre. Concuerda con el nombre («Kimono rojo», «Casual con chaqueta negra»)."""
    tono = next((t[:-6] for t in prendas if t.endswith("_theme") and t[:-6] in COLORES), "")
    clave = PRENDA_DE.get(raiz, "")
    color = tono or next((t.split("_")[0] for t in prendas if clave and t.endswith("_" + clave)
                          and t.split("_")[0] in COLORES), "")
    palabra = COLORES.get(color, "")
    return palabra[:-1] + "a" if palabra.endswith("o") and raiz.endswith(FEMENINOS) else palabra


def con_nombres(trajes, base=()):
    """[(archivo, prendas, etiquetas)] → (líneas «Nombre: prendas», {archivo: nombre}); los que se llaman igual se
    distinguen por su color y recién después se numeran. Sin ropa interior mal leída.
    base: las etiquetas del traje principal; con ellas cada línea suma el peinado propio de su traje."""
    from puente.imagenes_web import OUTFIT_BASICS, outfit_name
    trajes = [(a, [t for t in p if not INTIMO.search(t)], e) for a, p, e in trajes]
    raices = []
    for _, prendas, etiquetas in trajes:
        vistas = [*prendas, *etiquetas]
        raices.append(next((titulo for patron, titulo in RECONOCIBLES if any(patron.search(t) for t in vistas)), "")
                      or outfit_name(vistas) or next(
            (titulo for clave, titulo in OUTFIT_BASICS if any(clave in t for t in prendas)), "Traje oficial"))
    lineas, nombres, usados = [], {}, set()
    for (archivo, prendas, etiquetas), raiz in zip(trajes, raices):
        if raices.count(raiz) > 1:
            raiz = f"{raiz} {color_de(raiz, prendas)}".strip()
        nombre, n = raiz, 2
        while nombre in usados:
            nombre, n = f"{raiz} {n}", n + 1
        usados.add(nombre)
        nombres[archivo] = nombre
        # con esta etiqueta aprendió la LoRA el traje, y con ella el programa saca el nombre que trae el de siempre
        oficial = [t for t in etiquetas if t == "official_alternate_costume" and t not in prendas]
        lineas.append(f"{nombre}: {', '.join([*oficial, *prendas, *(peinado(etiquetas, base) if base else ())])}")
    return lineas, nombres
