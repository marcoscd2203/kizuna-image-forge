"""Medidas oficiales de un personaje (busto, cintura, cadera, copa y altura) buscadas en internet.

El entrenador las usa para fijar el cuerpo de la LoRA (windows/entrenamiento.py, cuerpo_por_medidas) en vez del
que vota el fan art, que casi siempre exagera. Orden de búsqueda, de la más confiable a la menos:

1. AniList: la descripción del personaje suele traer «Three sizes: B86-W57-H83» o «Height: 165 cm».
2. Fandom: la wiki de la serie (el subdominio se adivina con los títulos de la serie y se confirma con la API de
   MediaWiki) y la ficha del personaje: «|bust = 86 cm», «|three sizes = 86-57-83», «|height = 165 cm».
3. La wiki de Danbooru del personaje (rara vez trae medidas, pero a veces sí).

Devuelve {} si no encuentra nada. Nunca inventa: cada dato sale de un texto con su fuente.
"""
from puente.proporciones import combinar
import json
import re
import unicodedata
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

AGENT = "KizunaImageForge/1.0 (generador local de imágenes)"
# AniList rechaza (403) los User-Agent que no parecen de navegador
NAVEGADOR = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
             "Chrome/131.0 Safari/537.36")
IDIOMAS = ("", "es/", "ja/", "pt-br/", "fr/", "de/")   # las wikis de Fandom en otro idioma viven en /es/, /ja/…
ANILIST = "https://graphql.anilist.co"
TIMEOUT = 8
# HTTPException: una respuesta cortada o una dirección con caracteres raros tumbaba la preparación entera
ERRORES = (HTTPError, URLError, HTTPException, TimeoutError, OSError, ValueError, KeyError, TypeError)

# «B86-W57-H83», «B86 / W57 / H83», «B: 86 W: 57 H: 83»
TRES_BWH = re.compile(r"(?:\b|(?<=[^\x00-\x7f]))B\s*[:.]?\s*(\d{2,3}(?:\.\d)?)\s*(?:cm)?\s*(?:\([A-K]\))?\s*[-/,;·|\s]+\s*W\s*[:.]?\s*(\d{2,3}(?:\.\d)?)"
                      r"\s*(?:cm)?\s*[-/,;·|\s]+\s*H\s*[:.]?\s*(\d{2,3}(?:\.\d)?)", re.IGNORECASE)
# «three sizes = 86-57-83», «measurements: 86–57–83 cm»
TRES_NUM = re.compile(r"(?:three[ _-]?sizes?|measurements?|3[ _-]?sizes|スリーサイズ|三围|三圍|쓰리사이즈|bwh|tres[ _]medidas)\W{0,12}"
                      r"(\d{2,3}(?:\.\d)?)\s*(?:cm)?\s*[-–/,·]\s*(\d{2,3}(?:\.\d)?)\s*(?:cm)?\s*[-–/,·]\s*"
                      r"(\d{2,3}(?:\.\d)?)", re.IGNORECASE)
SUELTA = {"busto": re.compile(r"(?:\|\s*|\b)(?:bust|busto|バスト)\s*[:=]\s*(\d{2,3}(?:\.\d)?)", re.IGNORECASE),
          "cintura": re.compile(r"(?:\|\s*|\b)(?:waist|cintura|ウエスト)\s*[:=]\s*(\d{2,3}(?:\.\d)?)", re.IGNORECASE),
          "cadera": re.compile(r"(?:\|\s*|\b)(?:hips?|caderas?|ヒップ)\s*[:=]\s*(\d{2,3}(?:\.\d)?)", re.IGNORECASE)}
COPA = re.compile(r"(?:cup(?:[ _]size)?\s*[:=]?\s*([A-K])\b|\b([A-K])[ -]?cup\b|\(([A-K])\)|カップ\s*[:=]?\s*([A-K]))",
                  re.IGNORECASE)
FRASE_BUSTO = re.compile(r"\b(?:bust(?:[ _]size)?|busto)\s+(?:is|of|es|de|mide)?\s*(?:about\s*|unos\s*)?(\d{2,3}(?:\.\d)?)\s*cm",
                         re.IGNORECASE)
ALTURA = re.compile(r"(?:\|\s*|\b)(?:height|estatura|altura|身長)\s*[:=]\s*(?:about\s*|approx\.?\s*|~)?(\d{3}(?:\.\d)?)\s*cm",
                    re.IGNORECASE)
PALABRAS_VACIAS = {"the", "and", "other", "with", "from", "demo", "shitai", "koi", "wo", "no", "ga", "ni", "to", "wa",
                   "season", "movie", "anime", "kun", "san", "chan", "sama", "part", "ova", "special"}


def _pedir_directo(url, data=None, timeout=TIMEOUT, agente=AGENT):
    headers = {"User-Agent": agente}
    if data is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode()
    with urlopen(Request(url, data=data, headers=headers), timeout=timeout) as respuesta:
        return respuesta.read(4_000_000).decode("utf-8", "replace")


FRENOS = [0]   # veces que un sitio contestó «demasiados pedidos» (429)


def _pedir(url, data=None, timeout=TIMEOUT, agente=AGENT):
    try:
        return _pedir_directo(url, data, timeout, agente)
    except HTTPError as error:
        if error.code == 429:
            FRENOS[0] += 1
        raise


def _limpio(texto):
    """Sin etiquetas HTML ni marcado de wiki; los spoilers de AniList («~!…!~») también cuentan."""
    texto = re.sub(r"<br\s*/?>", "\n", str(texto or ""), flags=re.IGNORECASE)
    texto = re.sub(r"<[^>]+>|'''?|\[\[(?:[^|\]]*\|)?|\]\]|__|~!|!~", "", texto)
    return texto.replace("&nbsp;", " ")


def leer_medidas(texto):
    """Las medidas que trae un texto: {'busto', 'cintura', 'cadera', 'copa', 'altura'} (solo las que estén).
    Descarta números fuera de lo humano (un 865 de una tabla, un busto de 20)."""
    # las webs japonesas escriben «身長：156cm» y «スリーサイズ：B79(D)/W54/H79» (dos puntos de ancho completo)
    texto = _limpio(texto).replace("：", ":").replace("／", "/")
    salida = {}
    # Mantener separadas las cifras aproximadas para dar prioridad a datos publicados sin estimación.
    aprox = re.compile(r"\b(?:about|approximately|approx\.?|aprox\.?|aproximadamente|estimated|estimadas?|unos|推定|推算|추정)\s*|[~≈約]", re.I)
    estimadas = [linea for linea in texto.splitlines() if aprox.search(linea) and re.search(r"\d", linea)]
    if estimadas:
        exactas = leer_medidas("\n".join(l for l in texto.splitlines() if l not in estimadas))
        otras = leer_medidas(aprox.sub("", "\n".join(estimadas)))
        faltan = sorted(otras.keys() - exactas.keys())
        if faltan:
            exactas.update({k: otras[k] for k in faltan})
            exactas["estimadas"] = faltan
        return exactas
    tres = TRES_BWH.search(texto) or TRES_NUM.search(texto)
    if tres:
        busto, cintura, cadera = (float(n) for n in tres.groups())
        if 60 <= busto <= 130 and 40 <= cintura <= 90 and 60 <= cadera <= 130 and cintura < min(busto, cadera):
            salida.update(busto=busto, cintura=cintura, cadera=cadera)
    else:
        for clave, patron in SUELTA.items():
            m = patron.search(texto)
            if m and 40 <= float(m.group(1)) <= 130:
                salida[clave] = float(m.group(1))
        frase = FRASE_BUSTO.search(texto)   # «Himari's bust size is 83 cm (D-cup)»
        if frase and "busto" not in salida and 60 <= float(frase.group(1)) <= 130:
            salida["busto"] = float(frase.group(1))
    copa = COPA.search(texto)
    if len(salida) < 2 and not copa:   # un número suelto (una «waist» de un traje) no alcanza sin la copa
        salida = {}
    if copa and (salida or re.search(r"cup|カップ", copa.group(0), re.IGNORECASE)):
        salida["copa"] = next(g for g in copa.groups() if g).upper()
    altura = ALTURA.search(texto)
    if altura and 120 <= float(altura.group(1)) <= 210:
        salida["altura"] = float(altura.group(1))
    return {k: (int(v) if isinstance(v, float) and v.is_integer() else v) for k, v in salida.items()}


def _palabras(texto, minimo=2):
    plano = "".join(c for c in unicodedata.normalize("NFKD", str(texto or "")) if not unicodedata.combining(c))
    return {p for p in re.findall(r"[^\W_]+", plano.lower()) if len(p) >= minimo}


def es_el_mismo(nombre, serie, hallado, titulos):
    """Si el personaje que devolvió AniList es el que se buscó. Siempre contesta algo: para «Ani» da a Eren Yeager y para
    «Yuki», a Yuki Souma, y la ficha de Ani salió con las medidas y el carácter de él (26-12-2026).
    Vale con la misma serie y algo del nombre en común, o con el nombre completo (dos palabras o más) aunque la serie esté
    escrita de otra forma."""
    pedido = _palabras(re.sub(r"\(.*?\)", " ", str(nombre or "").replace("_", " ")))
    nombres = hallado if isinstance(hallado, dict) else {"full": hallado}
    dado = _palabras(" ".join(str(x or "") for x in (nombres.get("full"), nombres.get("native"), *(nombres.get("alternative") or []))))
    comunes = pedido & dado
    if not comunes:
        return False
    if len(pedido) >= 2 and pedido <= dado:
        return True
    de_serie = _palabras(str(serie or "").replace("_", " "), 3) - PALABRAS_VACIAS
    return bool(de_serie & _palabras(" ".join(str(t or "") for t in titulos), 3))


def _anilist(nombre, serie=""):
    """(medidas, títulos de la serie, nombre en AniList) desde la descripción del personaje en AniList."""
    consulta = ("query($q:String){Character(search:$q){name{full native alternative} description "
                "media(perPage:4,sort:POPULARITY_DESC){nodes{title{romaji english} synonyms}}}}")
    datos = json.loads(_pedir(ANILIST, {"query": consulta, "variables": {"q": nombre}}, agente=NAVEGADOR))
    personaje = ((datos or {}).get("data") or {}).get("Character") or {}
    titulos = []
    for nodo in ((personaje.get("media") or {}).get("nodes") or []):
        titulos += [t for t in ((nodo.get("title") or {}).get("english"), (nodo.get("title") or {}).get("romaji"),
                                # el apodo de la serie suele ser el nombre de su wiki («Roshidere»)
                                *[s for s in nodo.get("synonyms") or [] if re.fullmatch(r"[A-Za-z0-9 !?.'-]{4,24}", s or "")]) if t]
    if not es_el_mismo(nombre, serie, personaje.get("name") or {}, titulos):
        return {}, [], ""
    return leer_medidas(personaje.get("description") or ""), titulos, (personaje.get("name") or {}).get("full") or ""


def _subdominios(titulos):
    """Subdominios probables de la wiki de Fandom de la serie: cada palabra larga de los títulos, las dos primeras
    juntas y el título entero junto o con guiones («Love, Chunibyo & Other Delusions» → chunibyo, lovechunibyo…)."""
    vistos = []
    for titulo in sorted(titulos, key=lambda t: len(t.split()) > 1):   # primero los de una palabra: «Roshidere»
        palabras = [p for p in re.findall(r"[a-z0-9]+", titulo.lower())]
        utiles = [p for p in palabras if len(p) >= 4 and p not in PALABRAS_VACIAS]
        for candidato in (*utiles[:3], "".join(palabras[:2]), "".join(palabras), "-".join(palabras),
                          "".join(utiles[:2]),
                          "".join(p[:3] for p in utiles[:2]) if len(utiles) == 2 else ""):   # «Gabriel DropOut» es gabdro
            if candidato and len(candidato) >= 3 and candidato not in vistos:
                vistos.append(candidato)
    return vistos[:12]


def _wikis_fandom(titulos):
    """Las wikis de Fandom que existen con los subdominios probables de la serie, en orden."""
    for sub in _subdominios(titulos):
        try:
            datos = json.loads(_pedir(f"https://{sub}.fandom.com/api.php?"
                                      + urlencode({"action": "query", "meta": "siteinfo", "format": "json"}), timeout=6))
            if (datos.get("query") or {}).get("general"):
                yield sub
        except ERRORES:
            continue


def _mismo_nombre(palabras, titulo):
    """Cada palabra del nombre está en el título, con otra romanización si hace falta: «Mariya» es «Maria» y «Yūki»,
    «Yuuki», pero «Alisa» no es «Akemi»."""
    from difflib import SequenceMatcher
    otras = set(re.findall(r"\w+", titulo.lower()))
    return bool(palabras) and all(p in otras or len(p) >= 5 and any(
        o[0] == p[0] and SequenceMatcher(None, p, o).ratio() >= 0.85 for o in otras if len(o) >= 4) for p in palabras)


def _pagina_fandom(base, nombre):
    """(texto de la ficha del personaje, dirección) en una wiki («https://sub.fandom.com/es/»), o ("", "")."""
    api = base + "api.php?"
    buscado = json.loads(_pedir(api + urlencode({"action": "query", "list": "search", "srsearch": nombre,
                                                 "format": "json", "srlimit": 5}), timeout=6))
    palabras = {p for p in re.findall(r"\w+", nombre.lower()) if len(p) >= 3}
    filas = (buscado.get("query") or {}).get("search") or []
    if len(palabras) > 1 and not any(_mismo_nombre(palabras, f.get("title") or "") for f in filas):
        # otra romanización («Mariya» / «Maria»): se busca por el resto del nombre y se compara el título
        otra = json.loads(_pedir(api + urlencode({"action": "query", "list": "search", "srsearch": " ".join(nombre.split()[1:]),
                                                  "format": "json", "srlimit": 15}), timeout=6))
        filas = filas + ((otra.get("query") or {}).get("search") or [])

    def sobrantes(resultado):
        titulo = resultado.get("title") or ""
        suyas = {p for p in re.findall(r"\w+", titulo.lower()) if len(p) >= 3}
        return max(0, len(suyas) - len(palabras)) if _mismo_nombre(palabras, titulo) else len(suyas - palabras)

    # la página del personaje (no «/Gallery» ni «/Relaciones») con su nombre en el título, en cualquier orden; la
    # que menos palabras de más tiene primero y nunca un capítulo o un artículo con su nombre («Rem's Very Ordinary
    # Happy Day» se tomaba como la página de Rem)
    for resultado in sorted(filas, key=sobrantes):
        titulo = resultado.get("title") or ""
        if ("/" in titulo or sobrantes(resultado) > 2
                or not _mismo_nombre(palabras, titulo)):
            continue
        pagina = json.loads(_pedir(api + urlencode({"action": "parse", "page": titulo, "prop": "wikitext",
                                                    "format": "json", "redirects": 1}), timeout=8))
        texto = ((pagina.get("parse") or {}).get("wikitext") or {}).get("*") or ""
        if texto:
            return texto, base.removesuffix("w/") + "wiki/" + quote(titulo.replace(" ", "_"))
    return "", ""


def _otras_wikis(titulos):
    """Direcciones de wikis que no son de Fandom, para cuando Fandom no contesta o su página no dice nada (pedido del
    26-12-2026: casi siempre hay más de una por franquicia)."""
    juntos = " ".join(titulos).lower()
    if re.search(r"hololive|holostars", juntos):
        yield "https://hololive.wiki/w/"
    for sub in _subdominios(titulos)[:5]:
        yield f"https://{sub}.miraheze.org/w/"
        yield f"https://{sub}.wiki.gg/"


def _de_wikipedia(nombre, titulos):
    """(texto, dirección) de lo que dice Wikipedia del personaje: casi nunca tiene página propia, pero el artículo de la serie
    (o «List of … characters») trae un párrafo de cada uno."""
    api = "https://en.wikipedia.org/w/api.php?"
    palabras = {p for p in re.findall(r"\w+", nombre.lower()) if len(p) >= 3}
    vistas = []
    for titulo in titulos[:3]:
        for consulta in (f"List of {titulo} characters", titulo):
            datos = json.loads(_pedir(api + urlencode({"action": "query", "list": "search", "srsearch": consulta, "format": "json",
                                                       "srlimit": 2}), timeout=6))
            utiles = {p for p in re.findall(r"\w+", titulo.lower()) if len(p) >= 4 and p not in PALABRAS_VACIAS}
            for fila in (datos.get("query") or {}).get("search") or []:
                pagina = fila.get("title") or ""
                if pagina in vistas or not utiles & set(re.findall(r"\w+", pagina.lower())):
                    continue
                vistas.append(pagina)
                texto = json.loads(_pedir(api + urlencode({"action": "parse", "page": pagina, "prop": "wikitext", "format": "json",
                                                           "redirects": 1}), timeout=8))
                parrafo = _parrafo_de(((texto.get("parse") or {}).get("wikitext") or {}).get("*") or "", palabras)
                if parrafo:
                    return parrafo, "https://en.wikipedia.org/wiki/" + quote(pagina.replace(" ", "_"))
                if len(vistas) >= 4:
                    return "", ""
    return "", ""


def _parrafo_de(wikitexto, palabras):
    """Desde el renglón que presenta al personaje («; {{nihongo|Gabriel White Tenma|…}}», un título o un {{anime voices}}) hasta
    el que presenta al siguiente."""
    entrada = re.compile(r"^\s*(?:;|=|\{\{(?:nihongo|character|anchor|visible anchor)|'{2,3})", re.IGNORECASE)
    lineas = wikitexto.splitlines()
    for i, linea in enumerate(lineas):
        if palabras and entrada.match(linea) and _mismo_nombre(palabras, linea):
            fin = next((j for j in range(i + 1, len(lineas)) if entrada.match(lineas[j])), len(lineas))
            texto = "\n".join(lineas[i:fin])
            if len(texto) > len(linea) + 60:
                return texto
    return ""


def _fandom(nombre, titulos):
    """Medidas de la ficha del personaje en la wiki de Fandom de su serie: la primera wiki que TIENE su página
    (un subdominio adivinado puede ser de otra cosa: «soldier.fandom.com» no es Mato Seihei no Slave), en inglés
    y, si ahí faltan, en otros idiomas (/es/, /ja/…). Devuelve (medidas, dirección de la página)."""
    for sub in _wikis_fandom(titulos):
        mejor = ({}, "")
        for idioma in IDIOMAS:
            try:
                texto, pagina = _pagina_fandom(f"https://{sub}.fandom.com/{idioma}", nombre)
            except ERRORES:
                continue
            if not texto:
                continue
            halladas = leer_medidas(texto)
            if {"busto", "cintura", "cadera"} <= set(halladas):
                return halladas, pagina
            if len(halladas) > len(mejor[0]) or not mejor[1]:
                mejor = (halladas, pagina)
        if mejor[1]:
            return mejor
    return {}, ""


def _danbooru(etiqueta):
    datos = json.loads(_pedir(f"https://danbooru.donmai.us/wiki_pages/{quote(etiqueta)}.json"))
    return leer_medidas((datos or {}).get("body") or "")


def buscar(nombre, serie="", etiqueta=""):
    """Las medidas oficiales de un personaje, juntando las fuentes en orden (lo primero que se halla manda y lo
    demás completa lo que falte). {} si ninguna trae busto/cintura/cadera, copa o altura."""
    medidas, titulos = {}, [serie.replace("_", " ")] if serie else []
    nombre = " ".join(str(nombre or "").replace("_", " ").split())
    if not nombre:
        return {}
    completo = nombre

    def sumar(halladas, fuente):
        nonlocal medidas
        medidas = combinar(medidas, dict(halladas, fuente=fuente))

    try:
        halladas, de_anilist, nombre_anilist = _anilist(nombre, serie)
        titulos = de_anilist + titulos
        sumar(halladas, "AniList")
        completo, nombre = nombre, nombre_anilist or nombre
    except ERRORES:
        pass
    if medidas.get("estimadas") or not {"altura", "busto", "cintura", "cadera"} <= set(medidas) or "copa" not in medidas:
        try:
            halladas, pagina = _fandom(nombre, titulos)
            if not halladas and completo != nombre:   # AniList acorta el nombre; la wiki puede tener el entero
                halladas, pagina = _fandom(completo, titulos)
            sumar(halladas, pagina or "Fandom")
        except ERRORES:
            pass
    if etiqueta and (medidas.get("estimadas") or not {"altura", "busto", "cintura", "cadera"} <= set(medidas)):
        try:
            sumar(_danbooru(etiqueta), "Danbooru (wiki del personaje)")
        except ERRORES:
            pass
    return medidas
