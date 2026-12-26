"""Más fuentes para el buscador de LoRAs, cuando Danbooru no encuentra al personaje o tiene pocas imágenes.

1. Nombres: AniList da el nombre completo, el orden japonés y los alias, y con eso se vuelve a probar Danbooru.
2. Etiquetas: Safebooru, Konachan y Yande.re tienen sus propias etiquetas de personaje (a veces el que falta en
   Danbooru está ahí, o con más imágenes).
3. Imágenes: de esos tres boorus y de la web (buscador de imágenes de Bing, que también trae lo de Pinterest,
   Zerochan, Pixiv y las wikis). Nada de esto llega con etiquetas fiables: el entrenador las etiqueta con el
   etiquetador WD y descarta lo que no es el personaje solo (entrenador/imagenes_dataset.py).

Google no entra directo: corta las búsquedas automáticas (pantalla de consentimiento o captcha) y su API pide clave
de pago. Pinterest tampoco responde a programas (403); sus pines llegan por el buscador de imágenes.
"""

import hashlib
import html
import json
import re
from http.client import HTTPException
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from puente.danbooru import AGENT
from puente.refinador import plain

BROWSER = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
           "Chrome/131.0 Safari/537.36")
ANILIST = "https://graphql.anilist.co"
SAFEBOORU = "https://safebooru.org/index.php"
MOEBOORUS = {"konachan": "https://konachan.net", "yandere": "https://yande.re"}
BING = "https://www.bing.com/images/async"
BING_SEARCH = "https://www.bing.com/images/search"
TIMEOUT = 8
MURL = re.compile(r'"murl":"([^"]+)"')
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")
# en la web: lo que es foto, merchandising o captura de video no sirve
WEB_SKIP = re.compile(r"(cosplay|figure|figma|nendoroid|plush|merch|keychain|acrylic|shirt|poster|wallpaper.*\d{3,}x|"
                      r"youtube|ytimg|tiktok|amazon|ebay|aliexpress|etsy|mercari|redbubble)", re.IGNORECASE)


def _json(url, data=None, agent=AGENT, timeout=TIMEOUT):
    headers = {"User-Agent": agent}
    if data is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode()
    with urlopen(Request(url, data=data, headers=headers), timeout=timeout) as response:
        return json.loads(response.read(6_000_000) or b"null")


def _text(url, timeout=TIMEOUT):
    return _page(url, timeout)[0]


def web_address(url):
    """La dirección con espacios y letras japonesas codificados («/item/白井 黒子/1145474»): sin esto urlopen la
    rechaza con un error que no es de red, y cortaba el entrenamiento entero de Shirai Kuroko."""
    return quote(str(url).strip(), safe="%/:=&?~#+!$,;'@()*[]")


def _page(url, timeout=TIMEOUT):
    """(texto, dirección final): con redirección, los enlaces relativos van contra la dirección a la que llegó."""
    pedido = Request(web_address(url), headers={"User-Agent": BROWSER, "Accept-Language": "en"})
    try:
        with urlopen(pedido, timeout=timeout) as response:
            return response.read(3_000_000).decode("utf-8", "replace"), response.geturl()
    except HTTPException as error:
        raise OSError(f"Respuesta inválida: {error}") from None


# ---------------------------------------------------------------------------------------------------------------
# Nombres
_anilist = {}


def anilist(query):
    """[{'nombres', 'nativo', 'series', 'imagen', 'favoritos', 'exacto'}] de AniList: nombre completo, orden
    japonés, apodos y nombres alternativos (también los de spoiler), y la obra principal.

    exacto: lo escrito es uno de sus nombres o apodos entero («Genesis» es Tenchi Kaibyaku, no «Mother of
    Genesis»)."""
    key = plain(query)
    if key in _anilist:
        return _anilist[key]
    gql = ("query($q:String){Page(perPage:15){characters(search:$q,sort:[SEARCH_MATCH,FAVOURITES_DESC]){"
           "favourites name{full first last native alternative alternativeSpoiler} image{large} "
           "media(perPage:2,sort:POPULARITY_DESC){nodes{title{romaji english native}}}}}}")
    found = []
    try:
        data = _json(ANILIST, {"query": gql, "variables": {"q": query}}, timeout=6)
        for row in (((data or {}).get("data") or {}).get("Page") or {}).get("characters") or []:
            name = row.get("name") or {}
            names = [name.get("full"), *(name.get("alternative") or []), *(name.get("alternativeSpoiler") or [])]
            if name.get("first") and name.get("last"):
                names.append(f"{name['last']} {name['first']}")   # orden japonés, el de Danbooru
            names = [n for n in dict.fromkeys(names) if n and plain(n)]
            series = []
            for node in ((row.get("media") or {}).get("nodes") or []):
                series += [t for t in (node.get("title") or {}).values() if t]
            image = (row.get("image") or {}).get("large") or ""
            found.append({"nombres": names, "nativo": name.get("native") or "",
                          "series": list(dict.fromkeys(series)), "imagen": "" if "/default." in image else image,
                          "favoritos": row.get("favourites") or 0,
                          "exacto": any(plain(n) == key for n in names + [name.get("native") or ""])})
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    _anilist[key] = found
    return found


def by_alias(query):
    """El personaje cuyo nombre o apodo es exactamente lo escrito (el más conocido si hay varios), o None."""
    exact = [entry for entry in anilist(query) if entry["exacto"]]
    return max(exact, key=lambda entry: entry["favoritos"]) if exact else None


SEPARATORS = (" - ", " – ", " — ", " / ", " | ", ", ", " de ", " del ", " from ", " of ", " en ", " in ")
_resolved = {}


def split_query(query):
    """[(nombre, serie)] que puede haber escrito el usuario: «Genesis (Tensei Goblin…)», «Genesis - Tensei…»,
    «Genesis de Tensei…». Lo confirma después AniList: un nombre con «de» adentro no se rompe si la serie no existe."""
    text = " ".join(str(query or "").split())
    out = []
    match = re.match(r"^(.+?)\s*[(\[](.+?)[)\]]?\s*$", text)
    if match:
        out.append((match.group(1).strip(), match.group(2).strip()))
    low = text.lower()
    for sep in SEPARATORS:
        start = low.find(sep)
        while start > 0:
            name, series = text[:start].strip(" (["), text[start + len(sep):].strip(" )]")
            if len(plain(name)) >= 2 and len(plain(series)) >= 3:
                out.append((name, series))
            start = low.find(sep, start + 1)
    return list(dict.fromkeys(out))


def _same_name(wanted, name):
    have = plain(name).replace(":", " ").split()
    return bool(wanted) and bool(have) and (wanted == have or set(wanted) <= set(have) or set(have) <= set(wanted)
                                            and len(have) >= 2)


def anilist_in_series(name, series):
    """El personaje dentro de la obra, en AniList: {'nombres', 'nativo', 'series', 'imagen'} o None.

    Sirve para los que se buscan por un apodo o un título traducido («Genesis» es Tenchi Kaibyaku en
    «Tensei Goblin dakedo Shitsumon Aru?»): con el nombre solo, AniList devuelve personajes de otras obras."""
    gql = ("query($s:String){Page(perPage:3){media(search:$s,sort:[SEARCH_MATCH,POPULARITY_DESC]){"
           "title{romaji english native} characters(perPage:50,sort:[ROLE,FAVOURITES_DESC]){nodes{"
           "name{full first last native alternative alternativeSpoiler} image{large}}}}}}")
    wanted = plain(name).replace(":", " ").split()
    data = _json(ANILIST, {"query": gql, "variables": {"s": series}}, timeout=8)
    for media in (((data or {}).get("data") or {}).get("Page") or {}).get("media") or []:
        titles = [t for t in (media.get("title") or {}).values() if t]
        for node in ((media.get("characters") or {}).get("nodes") or []):
            row = node.get("name") or {}
            names = [row.get("full"), *(row.get("alternative") or []), *(row.get("alternativeSpoiler") or [])]
            if row.get("first") and row.get("last"):
                names.append(f"{row['last']} {row['first']}")
            names = [n for n in dict.fromkeys(names) if n and plain(n)]
            if any(_same_name(wanted, n) for n in names):
                image = (node.get("image") or {}).get("large") or ""
                return {"nombres": names, "nativo": row.get("native") or "", "series": titles,
                        "imagen": "" if "/default." in image else image}
    return None


def resolve(query):
    """{'nombre', 'serie', 'nombres', 'nativo', 'series', 'imagen'} de lo escrito.

    Si trae la obra («Genesis (Tensei Goblin dakedo Shitsumon Aru?)») y AniList la confirma, o si lo escrito es un
    apodo o nombre alternativo exacto, el nombre real, los alias, la obra y la imagen oficial; si no, lo escrito tal
    cual y la serie vacía."""
    from puente.refinador import chosen_tag
    query = chosen_tag(query)[0]   # «Nombre [etiqueta]»: el nombre solo
    key = plain(query)
    if key in _resolved:
        return _resolved[key]
    found = {"nombre": " ".join(str(query or "").split()), "serie": "", "nombres": [], "nativo": "", "series": [],
             "imagen": ""}
    for name, series in split_query(query):
        try:
            hit = anilist_in_series(name, series)
        except (OSError, ValueError, TypeError, AttributeError):
            hit = None
        if hit:
            found = {"nombre": name, "serie": hit["series"][0] if hit["series"] else series, **hit}
            break
    else:
        # sin la obra: un apodo o nombre alternativo exacto («Genesis», «Emilia-tan», «Rem-rin»)
        hit = by_alias(found["nombre"])
        if hit:
            found.update({field: hit[field] for field in ("nombres", "nativo", "series", "imagen")})
            found["serie"] = hit["series"][0] if hit["series"] else ""
    _resolved[key] = found
    return found


def series_words(found):
    """Palabras de la obra (todas las formas del título) para comparar con etiquetas y series de los boorus."""
    from puente.refinador import SERIES_SMALL
    words = set()
    for title in found.get("series") or [found.get("serie") or ""]:
        words |= set(plain(title).replace(":", " ").split())
    return words - SERIES_SMALL


def resolve_for(query, tag="", series=""):
    """resolve(query), pero vacío si ya se conoce el personaje (tag/series de los boorus) y AniList habla de otra
    obra: «Miku» es hatsune_miku en Danbooru, no la Miku de Gokushufudou."""
    found = resolve(query)
    known = set(re.split(r"[_():\s]+", f"{tag} {series}".lower())) - {""}
    if tag and found["serie"] and not series_words(found) & known:
        return {**found, "nombre": found["nombre"], "serie": "", "nombres": [], "nativo": "", "series": [],
                "imagen": ""}
    return found


def guesses(query):
    """Nombres para volver a probar en Danbooru: los de AniList (dentro de la obra si se escribió), sin repetir."""
    found = resolve(query)
    out = list(found["nombres"])
    if not out:
        for entry in anilist(found["nombre"])[:2]:
            out += entry["nombres"]
    if found["serie"] and plain(found["nombre"]) != plain(query):
        out.insert(0, found["nombre"])
    return [name for name in dict.fromkeys(out) if plain(name) and plain(name) != plain(query)][:6]


def _tag_words(query):
    return [w for w in plain(query).replace(":", " ").split() if w]


VERSION_ASSUMED = 5   # imágenes que se suponen para una etiqueta elegida por el usuario (ya verificada)


def booru_tag(query):
    """(etiqueta, imágenes, sitio) del personaje en Safebooru, Konachan o Yande.re, el que más tenga; o None.

    Prueba lo escrito y los nombres de AniList en los dos órdenes (minami_kotori / kotori_minami). Con la etiqueta
    elegida («Nombre [etiqueta]») es esa; con un año escrito, solo una etiqueta de ese año: nunca el personaje general."""
    from puente.refinador import chosen_tag, year_of
    query, chosen = chosen_tag(query)
    if chosen:
        return chosen, VERSION_ASSUMED, "danbooru"
    year = year_of(plain(query))
    found = resolve(query)
    series = series_words(found)
    names = [found["nombre"], *guesses(query)]
    wanted = []
    for name in names:
        words = _tag_words(name)
        if words:
            wanted.append(words)
            if len(words) == 2:
                wanted.append(words[::-1])
    best = None

    def safebooru(words):
        rows = _json(SAFEBOORU.replace("index.php", "autocomplete.php") + "?" + urlencode({"q": "_".join(words)}))
        out = []
        for row in rows if isinstance(rows, list) else []:
            match = re.match(r"^(.*) \((\d+)\)$", str(row.get("label", "")))
            if match and set(words) <= set(re.split(r"[_():]+", match.group(1))):
                out.append((match.group(1), int(match.group(2)), "safebooru"))
        return out

    def moebooru(site, words):
        rows = _json(f"{MOEBOORUS[site]}/tag.json?" + urlencode({"name": "_".join(words), "type": 4,
                                                                  "order": "count", "limit": 10}))
        return [(row["name"], int(row.get("count") or 0), site) for row in rows if isinstance(row, dict)
                and set(words) <= set(re.split(r"[_():]+", str(row.get("name", ""))))]

    jobs = []
    with ThreadPoolExecutor(6) as pool:
        for words in wanted[:6]:
            jobs.append(pool.submit(safebooru, words))
            for site in MOEBOORUS:
                jobs.append(pool.submit(moebooru, site, words))
        for job in jobs:
            try:
                for item in job.result():
                    # Safebooru mezcla etiquetas generales: solo vale si el nombre entero coincide
                    if item[2] == "safebooru" and not any("_".join(w) == item[0].split("_(")[0] for w in wanted):
                        continue
                    # «genesis_(elsword)» no es la Genesis de otra obra: el calificador tiene que ser de la serie
                    qualifier = re.findall(r"_\(([^)]*)\)", item[0])
                    if series and qualifier and not series & set(re.split(r"[_:]+", qualifier[-1])):
                        continue
                    # con la obra conocida, un apodo de una palabra («genesis») sin calificador es de cualquiera
                    if series and not qualifier and "_" not in item[0]:
                        continue
                    if not best or item[1] > best[1]:
                        best = item
            except (OSError, ValueError, TypeError, KeyError):
                continue
    if best and year and f"({year})" not in best[0]:
        return None
    return best if best and best[1] >= 5 else None


# ---------------------------------------------------------------------------------------------------------------
# Imágenes (solo direcciones: el entrenador baja, etiqueta y filtra)
def _safebooru_posts(tag, limit, page=0):
    rows = _json(SAFEBOORU + "?" + urlencode({"page": "dapi", "s": "post", "q": "index", "json": 1, "limit": limit,
                                              "pid": page,
                                              "tags": f"{tag} solo -comic -monochrome -multiple_views"}))
    out = []
    for row in rows if isinstance(rows, list) else []:
        if row.get("rating") not in ("general", "safe", "sensitive") or min(row.get("width") or 0,
                                                                            row.get("height") or 0) < 640:
            continue
        url = row.get("sample_url") if row.get("sample") else row.get("file_url")
        if url:
            out.append({"url": url, "fuente": "safebooru", "id": f"safebooru-{row.get('id')}",
                        "etiquetas": str(row.get("tags", "")).split()})
    return out


def _moebooru_posts(site, tag, limit, page=0):
    rows = _json(f"{MOEBOORUS[site]}/post.json?" + urlencode({"tags": f"{tag} rating:s", "limit": limit,
                                                              "page": page + 1}))
    out = []
    for row in rows if isinstance(rows, list) else []:
        if min(row.get("width") or 0, row.get("height") or 0) < 640:
            continue
        url = row.get("sample_url") or row.get("jpeg_url") or row.get("file_url")
        if url:
            out.append({"url": url, "fuente": site, "id": f"{site}-{row.get('id')}",
                        "etiquetas": str(row.get("tags", "")).split()})
    return out


def _bing_pages(query, limit, first=0):
    """Direcciones originales («murl») de Bing Imágenes: el pedido «async» y, si vuelve vacío (pasa desde fines de
    2026), una vez la página de búsqueda común. Bing a veces responde sin resultados: no se insiste, las otras
    fuentes cubren lo que falte."""
    urls = []
    for url in (f"{BING}?" + urlencode({"q": query, "first": first, "count": min(150, limit * 2), "mmasync": 1,
                                         "adlt": "strict", "qft": "+filterui:imagesize-large"}),
                f"{BING_SEARCH}?" + urlencode({"q": query, "qft": "+filterui:imagesize-large",
                                               **({"first": first + 1} if first else {})})):
        try:
            urls = MURL.findall(html.unescape(_text(url, timeout=10)))
        except OSError:
            continue
        if urls:
            break
    return list(dict.fromkeys(urls))


def _bing(query, limit, only_host="", first=0):
    """Direcciones de imágenes grandes del buscador de imágenes de Bing (búsqueda segura estricta).
    first: desde qué resultado (las rondas siguientes piden otra página)."""
    out = []
    for url in _bing_pages(query, limit * (3 if only_host else 1), first):
        url = url.replace("\\/", "/")
        host = urlsplit(url).hostname or ""
        if (not url.startswith("https://") or WEB_SKIP.search(url) or (only_host and only_host not in host)
                or not urlsplit(url).path.lower().endswith(IMAGE_EXT)):
            continue
        source = "pinterest" if "pinimg.com" in host else "web"
        row = {"url": url, "fuente": source, "id": f"{source}-{hashlib.md5(url.encode()).hexdigest()[:12]}",
               "etiquetas": []}
        if source == "pinterest":
            # el pin en tamaño original; si no existe, el de 736 que dio el buscador
            row["url"], row["alterna"] = re.sub(r"/(?:\d+x|\d+x\d+)/", "/originals/", url, count=1), url
        out.append(row)
    return out[:limit]


# ---------------------------------------------------------------------------------------------------------------
# Web oficial de la obra: el diseño original, tal cual lo publica el estudio
_sites = {}
OFFICIAL_MAX_PAGES = 10   # páginas de la web oficial que se bajan como máximo
OFFICIAL_PAGES = re.compile(r"chara|character|cast", re.IGNORECASE)
OFFICIAL_DATA = re.compile(r"""(?:data-[\w-]+|src|href)=["']([^"'#]+\.(?:json|php)(?:\?[^"']*)?)["']""", re.IGNORECASE)
OFFICIAL_IMAGE = re.compile(r"""["'(]([^"'()\s]+\.(?:png|jpe?g|webp))(?:\?[^"'()\s]*)?["')]""", re.IGNORECASE)
OFFICIAL_SKIP = re.compile(r"(logo|banner|bnr|^og\.|_name|name_|text_|txt_|bn_|icon|ogp|btn|button|arrow|sns|twitter|share|bg_|/bg/|loading|"
                           r"thumb|title|menu|close|nav|cast_|staff|blu-?ray|bd_|dvd|goods|music|jacket|cd_)",
                           re.IGNORECASE)


def official_site(titles):
    """La web oficial de la obra según AniList (enlace «Official Site»); el primer título que la tenga."""
    for title in [t for t in dict.fromkeys(titles) if t][:3]:
        if title in _sites:
            return _sites[title]
        site, fallo = "", False
        # la del anime primero (la del manga suele ser una página de la revista, sin diseños de personajes)
        for kind in ("ANIME", "MANGA"):
            gql = f"query($s:String){{Media(search:$s,type:{kind}){{externalLinks{{url site type}}}}}}"
            try:
                data = _json(ANILIST, {"query": gql, "variables": {"s": title}}, timeout=6)
                for link in (((data or {}).get("data") or {}).get("Media") or {}).get("externalLinks") or []:
                    if "official" in str(link.get("site", "")).lower() and str(link.get("url", "")).startswith("http"):
                        site = link["url"]
                        break
            except (OSError, ValueError, TypeError, AttributeError):
                fallo = True
                continue
            if site:
                break
        if site or not fallo:   # un corte de AniList no quiere decir que la serie no tenga web
            _sites[title] = site
        if site:
            return site
    return ""


def _name_keys(names, native):
    """Formas del nombre para encontrarlo en la web oficial: completo en los dos órdenes, el nombre de pila (el
    primero del nombre completo de AniList) y el japonés sin espacios. Nunca el apellido solo: las hermanas de la
    misma obra lo comparten (Azuma Himari y Azuma Yachiho)."""
    keys = set()
    for name in names:
        words = [w for w in re.split(r"[\s_]+", name.lower()) if w]
        if len(words) >= 2:
            keys |= {" ".join(words), " ".join(reversed(words)), "".join(words), "_".join(words)}
    if names:
        given = re.split(r"[\s_]+", names[0].lower())[0]
        if len(given) >= 4:
            keys.add(given)
    if native:
        keys |= {native, native.replace(" ", "").replace("　", "")}
    return {k for k in keys if k}


def _mentions(text, keys):
    low = text.lower().replace("　", " ")
    return any((k in low or k in low.replace(" ", "")) if not k.isascii() or " " in k or "_" in k or len(k) > 7
               else re.search(rf"(?<![a-z]){re.escape(k)}(?![a-z])", low) for k in keys)


def _walk_official(data, keys, base, found):
    """En los datos de personajes de la web (JSON), las imágenes del bloque que nombra al personaje."""
    from urllib.parse import urljoin
    if isinstance(data, dict):
        # solo los campos cortos (nombre, kana, nombre en inglés): la descripción de una hermana la nombra
        textos = " | ".join(re.sub(r"<[^>]+>", " ", v) for v in data.values() if isinstance(v, str) and len(v) <= 48)
        if _mentions(textos, keys):
            for valor in re.findall(r"[^\s\"']+\.(?:png|jpe?g|webp)", json.dumps(data, ensure_ascii=False).replace("\\/", "/"),
                                    re.IGNORECASE):
                if not OFFICIAL_SKIP.search(valor.rsplit("/", 1)[-1]):
                    found.append(urljoin(base, valor))
            return
        for valor in data.values():
            _walk_official(valor, keys, base, found)
    elif isinstance(data, list):
        for valor in data:
            _walk_official(valor, keys, base, found)


CARD = re.compile(r"<(?:li|article|section|dl)\b|<div\b[^>]*\bid=", re.IGNORECASE)
INLINE = re.compile(r"</?(?:span|b|i|em|strong|small|ruby|rb|rp|rt|br)\b[^>]*>", re.IGNORECASE)
CARD_IMAGE = re.compile(r"""\b(?:data-src|data-original|data-lazy|src|href)=["']([^"']+\.(?:png|jpe?g|webp))(?:\?[^"']*)?["']""",
                        re.IGNORECASE)


def _card_images(html, keys):
    """Imágenes de la ficha del personaje en una página de personajes: cada bloque (li, article, section o div con
    id) que lo nombra en un texto corto (nombre, nombre en inglés, kana) aporta las imágenes de ese bloque. Muchas webs
    de anime numeran los archivos («c/2d2.webp») y ponen el nombre al lado, no en el archivo (you-zitsu.com)."""
    out = []
    starts = [m.start() for m in CARD.finditer(html)] + [len(html)]
    for start, end in zip(starts, starts[1:]):
        bloque = html[start:end]
        textos = [t.strip() for t in re.split(r"<[^>]+>", INLINE.sub("", bloque)) if t.strip()]
        imagenes = [img for img in dict.fromkeys(CARD_IMAGE.findall(bloque))
                    if not OFFICIAL_SKIP.search(img.rsplit("/", 1)[-1])]
        # una ficha trae una a tres imágenes (cuerpo entero, cara, otro traje); más es la lista de todos
        if len(imagenes) <= 3 and any(len(t) <= 48 and _mentions(t, keys) for t in textos):
            out.extend(imagenes)
    return out


PROFILE_SKIP = re.compile(r"(STAFF|CAST|COMMENT|スタッフ|キャスト|コメント|役の|Copyright|©)", re.IGNORECASE)
ENLACE = re.compile(r"""<a\b[^>]*\bhref=["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.IGNORECASE | re.DOTALL)


# La portada de algunas webs solo enlaza a la de cada temporada o al anime («re-zero-anime.jp/tv/»)
TEMPORADA = re.compile(r"^/(?:tv|anime|tvanime|movie|\d+(?:st|nd|rd|th)|season-?\d*|s\d+)/?(?:index\.html)?$", re.IGNORECASE)


def _temporadas(text, base):
    from urllib.parse import urljoin
    enlaces = [urljoin(base, link) for link, _ in ENLACE.findall(text)]
    if any(re.search("chara", urlsplit(e).path, re.IGNORECASE) for e in enlaces):
        return []
    return [e for e in dict.fromkeys(enlaces) if urlsplit(e).hostname == urlsplit(base).hostname
            and TEMPORADA.search(urlsplit(e).path)][:3]


def _paginas_propias(text, base, keys):
    """(las páginas de un solo personaje que lo nombran, las de los demás): la mayoría de las webs de anime da una
    página a cada uno («/chara/mariya.html», «/tv/character/nibutani/», «chris.html» con el nombre en el botón)."""
    from urllib.parse import urljoin
    host, propias, ajenas = urlsplit(base).hostname, [], []
    for link, dentro in ENLACE.findall(text):
        full = urljoin(base, link)
        ruta = urlsplit(full).path
        if urlsplit(full).hostname != host or not OFFICIAL_PAGES.search(ruta) or ruta.lower().endswith(IMAGE_EXT):
            continue
        titulos = re.findall(r"""\b(?:alt|title)=["']([^"']+)["']""", dentro + text[max(0, text.find(link) - 80):text.find(link) + 120].split(">")[0])
        nombre = html.unescape(" ".join(re.sub(r"<[^>]+>", " ", dentro).split()))
        archivo = re.sub(r"\.\w+$", "", ruta.rstrip("/").rsplit("/", 1)[-1]).lower()
        if re.fullmatch(r"index|chara(?:cters?)?|cast|staff.?cast", archivo):
            continue
        suya = any(0 < len(t) <= 48 and _mentions(t, keys) for t in (nombre, *titulos)) or archivo in keys
        (propias if suya else ajenas).append(full)
    return list(dict.fromkeys(propias)), [a for a in dict.fromkeys(ajenas) if a not in propias]


def _textos_de(text):
    limpio = re.sub(r"<(script|style|noscript)\b.*?</\1>|<!--.*?-->", " ", text, flags=re.IGNORECASE | re.DOTALL)
    return [" ".join(html.unescape(t).split()) for t in re.split(r"<[^>]+>", INLINE.sub("", limpio)) if t.strip()]


def _ficha_propia(text, otra):
    """Lo que dice la página del personaje y no repite la de otro: así salen el menú, el pie y la lista de todos."""
    comunes = set(_textos_de(otra))
    propios = [t for t in _textos_de(text) if t not in comunes and len(t) > 1 and not PROFILE_SKIP.search(t)
               and not re.search(r"公式サイト|official (?:web ?)?site", t, re.IGNORECASE)]
    return " ".join(propios)[:3000] if any(len(t) >= 25 for t in propios) else ""


def official_profile(site, names, native, max_pages=12):
    """El texto de la ficha del personaje en la web oficial (perfil, personalidad, a veces altura o cumpleaños):
    el bloque de la página de personajes que lo nombra en un texto corto. Lo usa puente/perfil_web.py junto con
    AniList, Fandom y Baidu Baike. "" si no hay."""
    from urllib.parse import urljoin
    keys = _name_keys(names, native)
    if not site or not keys:
        return ""
    raiz = f"{urlsplit(site).scheme}://{urlsplit(site).netloc}/"
    pages, visited, textos, fetched = list(dict.fromkeys([raiz, site])), set(), [], 0
    while pages and fetched < max_pages:
        pages.sort(key=lambda p: not re.search(r"chara", urlsplit(p).path, re.IGNORECASE))
        url = pages.pop(0)
        if url in visited:
            continue
        visited.add(url)
        try:
            text, url = _page(url, timeout=10)
        except OSError:
            continue
        fetched += 1
        host = urlsplit(url).hostname
        for link in re.findall(r"""<a\b[^>]*\bhref=["']([^"'#]+)["']""", text, re.IGNORECASE):
            full = urljoin(url, link)
            if urlsplit(full).hostname == host and OFFICIAL_PAGES.search(urlsplit(full).path) \
                    and not urlsplit(full).path.lower().endswith(IMAGE_EXT) and full not in visited:
                pages.append(full)
        pages += [t for t in _temporadas(text, url) if t not in visited]
        if not OFFICIAL_PAGES.search(urlsplit(url).path):
            continue
        propias, ajenas = _paginas_propias(text, url, keys)
        for propia in [p for p in propias if p not in visited][:2]:
            visited.add(propia)
            try:
                suya = _page(propia, timeout=10)[0]
                otra = _page(ajenas[0], timeout=10)[0] if ajenas else text
            except OSError:
                continue
            fetched += 2
            ficha = _ficha_propia(suya, otra)
            if ficha:
                return ficha
        sin_scripts = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.IGNORECASE | re.DOTALL)
        starts = [m.start() for m in CARD.finditer(sin_scripts)] + [len(sin_scripts)]
        for start, end in zip(starts, starts[1:]):
            bloque = sin_scripts[start:end]
            partes = [html.unescape(t).strip() for t in re.split(r"<[^>]+>", INLINE.sub("", bloque)) if t.strip()]
            if any(len(t) <= 48 and _mentions(t, keys) for t in partes):
                cuerpo = " ".join(t for t in partes if len(t) > 1)
                # un índice de personajes (muchos nombres sueltos) o un bloque sin una frase larga no es su ficha
                if sum(1 for t in partes if len(t) <= 10) > 12 or not any(len(t) >= 40 for t in partes):
                    continue
                # la lista de staff y elenco nombra a todos: no es la ficha de nadie
                if 40 <= len(cuerpo) <= 3000 and not PROFILE_SKIP.search(cuerpo):
                    textos.append(cuerpo)
    return max(textos, key=len) if textos else ""


STILL_PAGES = re.compile(r"(story|episode|special|gallery|intro|movie|news|outline)", re.IGNORECASE)
STILL_SKIP = re.compile(r"(logo|common|navi|bnr|banner|sns|icon|btn|button|arrow|bg[_-]|loading|favicon|ogp|"
                        r"twitter|x\.png|close|open)", re.IGNORECASE)
STILL_SEASON = re.compile(r"^/(?:\d+(?:st|nd|rd|th)|season\d*|s\d+|\d+)/?$", re.IGNORECASE)


def official_stills(site, limit=900, max_pages=40):
    """Capturas del anime en la web oficial: las páginas de historia, episodios, especiales y galería de la portada
    y de cada temporada («/1st/», «/2nd/»...). Traen escenas con varios personajes: entrenador/capturas_oficiales.py
    recorta cada figura y se queda con las del personaje (CCIP). Devuelve las direcciones de las imágenes."""
    from urllib.parse import urljoin
    if not site:
        return []
    host = urlsplit(site).netloc
    raiz = f"{urlsplit(site).scheme}://{host}/"
    roots = list(dict.fromkeys([raiz, site]))
    pages, visited, found, fetched = list(roots), set(), [], 0
    while pages and fetched < max_pages and len(found) < limit:
        url = pages.pop(0)
        if url in visited:
            continue
        visited.add(url)
        try:
            text, url = _page(url, timeout=10)
        except OSError:
            continue
        fetched += 1
        path = urlsplit(url).path
        for link in re.findall(r"""<a\b[^>]*\bhref=["']([^"'#]+)["']""", text, re.IGNORECASE):
            full = urljoin(url, link)
            parts = urlsplit(full)
            if parts.netloc != host or parts.path.lower().endswith(IMAGE_EXT) or full in visited or full in pages:
                continue
            if STILL_SEASON.match(parts.path):
                pages.insert(0, full)   # otra temporada: su portada antes que el resto
            elif STILL_PAGES.search(parts.path) and parts.path.count("/") <= 4:
                pages.append(full)
        if not STILL_PAGES.search(path):
            continue   # en la portada y las de personajes no hay escenas (los retratos ya los trae official_images)
        for image in re.findall(r"""(?:src|data-src|data-original|href)=["']([^"']+\.(?:png|jpe?g|webp))["']""", text,
                                re.IGNORECASE):
            if STILL_SKIP.search(image.rsplit("/", 1)[-1]) or STILL_SKIP.search(image):
                continue
            full = urljoin(url, image)
            if urlsplit(full).netloc == host:
                found.append(full)
        # las webs de Aniplex sirven las escenas sin extensión («SYS/CONTENTS/story_3774_photo_1735…»)
        for image in re.findall(r"""<img\b[^>]*?\b(?:data-src|data-original|src)=["']([^"']+)["']""", text, re.IGNORECASE):
            full = urljoin(url, image)
            if "." not in urlsplit(full).path.rsplit("/", 1)[-1] and urlsplit(full).netloc == host \
                    and not STILL_SKIP.search(image):
                found.append(full)
    return list(dict.fromkeys(found))[:limit]


YOUTUBE = re.compile(r"(?:youtu\.be/|/vi/|/embed/|watch\?v=|youtube:)([\w-]{11})(?![\w-])")


def official_videos(site, names, native):
    """Los videos oficiales dedicados al personaje («キャラクターPV ライラVer.») de la página de videos de su web: los
    que llevan su nombre en el título. Devuelve enlaces de YouTube."""
    wanted = {n for n in [native, *re.split(r"[\s・=＝]+", native or "")] if len(n) > 1}
    wanted |= {n.casefold() for n in names if len(n) > 2}
    links, root = [], f"{urlsplit(site).scheme}://{urlsplit(site).netloc}/"
    for path in ("movie/", "movies/", "video/", ""):
        try:
            text, _ = _page(root + path, timeout=10)
        except OSError:
            continue
        marks = list(YOUTUBE.finditer(text))
        for i, mark in enumerate(marks):
            # el título va entre un video y el siguiente
            end = marks[i + 1].start() if i + 1 < len(marks) else mark.end() + 600
            title = re.sub(r"<[^>]*>?", " ", text[mark.end():min(end, mark.end() + 1500)].partition(">")[2]).casefold()
            if any(n.casefold() in title for n in wanted):
                links.append(f"https://www.youtube.com/watch?v={mark[1]}")
        if links:
            break
    return list(dict.fromkeys(links))[:3]


def episode_videos(site, limit=13):
    """Los avances de cada episodio (YouTube) de las páginas de historia de la web oficial."""
    from urllib.parse import urljoin
    root = f"{urlsplit(site).scheme}://{urlsplit(site).netloc}/"
    try:
        text, base = _page(root + "story/", timeout=10)
    except OSError:
        return []
    pages = [base] + [urljoin(base, link) for link in re.findall(r"""<a\b[^>]*\bhref=["']([^"'#]+)["']""", text, re.I)]
    pages = [p for p in dict.fromkeys(pages) if urlsplit(p).netloc == urlsplit(root).netloc and "story" in urlsplit(p).path]
    found = []
    for page in pages[:limit + 3]:
        try:
            text, _ = _page(page, timeout=10)
        except OSError:
            continue
        found += [f"https://www.youtube.com/watch?v={m[1]}" for m in YOUTUBE.finditer(text)]
    return list(dict.fromkeys(found))[:limit]


def danbooru_groups(tag, limit=60):
    """Dibujos de Danbooru donde el personaje sale con otros (la búsqueda de imágenes solo toma los de una persona):
    un secundario casi no tiene dibujos a solas. El entrenador recorta cada figura y deja las del personaje."""
    from puente.danbooru import AGENT
    query = urlencode({"tags": f"{tag} rating:g,s", "limit": limit,
                       "only": "file_ext,file_url,tag_string_general,score"})
    with urlopen(Request(f"https://danbooru.donmai.us/posts.json?{query}", headers={"User-Agent": AGENT}),
                 timeout=TIMEOUT) as response:
        posts = json.loads(response.read(4_000_000))
    bad = {"comic", "monochrome", "greyscale", "chibi", "cosplay", "photo_(medium)", "4koma", "ai-generated"}
    good = [p for p in posts if p.get("file_url") and p.get("file_ext") in ("jpg", "png", "webp")
            and not bad & set(p["tag_string_general"].split()) and "solo" not in p["tag_string_general"].split()]
    return [p["file_url"] for p in sorted(good, key=lambda p: -(p.get("score") or 0))]


def official_images(site, names, native, limit=20):
    """Imágenes del personaje en la web oficial: recorre la portada y las páginas de personajes, lee los datos que
    cargan (muchas webs de anime arman la lista con un JSON) y se queda con las imágenes cercanas a su nombre o
    con su nombre en el archivo. El etiquetador después descarta lo que no sea el personaje solo."""
    from urllib.parse import urljoin
    keys = _name_keys(names, native)
    if not site or not keys:
        return []
    # en las rutas («chara/03fujiwara/img_main03.png») vale también el apellido: si lo comparte con una hermana,
    # el etiquetador y CCIP separan después a una de otra
    path_keys = set(keys)
    if names and len(re.split(r"[\s_]+", names[0])) >= 2:
        surname = re.split(r"[\s_]+", names[0].lower())[-1]
        if len(surname) >= 4:
            path_keys.add(surname)
    # la portada de la web además de la temporada que da AniList («/1st/»): ahí está el diseño más nuevo
    raiz = f"{urlsplit(site).scheme}://{urlsplit(site).netloc}/"
    found, visited, pages, fetched = [], set(), list(dict.fromkeys([raiz, site])), 0
    propias, de_otros = set(), {}
    while pages and fetched < OFFICIAL_MAX_PAGES:
        # las páginas de personajes antes que el resto; la suya, primera
        pages.sort(key=lambda p: (p not in propias, not re.search(r"chara", urlsplit(p).path, re.IGNORECASE)))
        url = pages.pop(0)
        if url in visited:
            continue
        visited.add(url)
        suya = url in propias
        try:
            text, url = _page(url, timeout=10)
        except OSError:
            continue
        fetched += 1
        visited.add(url)
        pages += [t for t in _temporadas(text, url) if t not in visited]
        suyas, ajenas = _paginas_propias(text, url, keys)
        propias |= set(suyas)
        if suya and ajenas:   # en su página: las imágenes que la de otro personaje no tiene (menú, logo, botones)
            try:
                otra = de_otros.setdefault(ajenas[0], "") or _page(ajenas[0], timeout=10)[0]
                de_otros[ajenas[0]] = otra
                comunes = set(CARD_IMAGE.findall(otra))
                found.extend(urljoin(url, i) for i in dict.fromkeys(CARD_IMAGE.findall(text))
                             if i not in comunes and not OFFICIAL_SKIP.search(i.rsplit("/", 1)[-1]))
            except OSError:
                pass
        host = urlsplit(url).hostname
        base_tag = re.search(r"""<base\b[^>]*\bhref=["']([^"']+)["']""", text, re.IGNORECASE)
        base = urljoin(url, base_tag.group(1)) if base_tag else url
        for link in re.findall(r"""<a\b[^>]*\bhref=["']([^"'#]+)["']""", text, re.IGNORECASE):
            # un enlace relativo también desde la raíz: hay webs que lo escriben así y lo arreglan con JavaScript
            # (kaguya.love/1st/ enlaza «1st/character/»); la que no existe da error y se saltea
            opciones = [urljoin(base, link)]
            if not re.match(r"^(?:[a-z]+:|/)", link, re.IGNORECASE):
                opciones.append(urljoin(f"https://{host}/", link))
            for full in opciones:
                if urlsplit(full).hostname == host and OFFICIAL_PAGES.search(urlsplit(full).path) \
                        and not urlsplit(full).path.lower().endswith(IMAGE_EXT) and full not in visited \
                        and full not in pages:
                    pages.append(full)
        for data_url in OFFICIAL_DATA.findall(text):
            full = urljoin(base, data_url)
            if full in visited or urlsplit(full).hostname != host:
                continue
            visited.add(full)
            try:
                _walk_official(json.loads(_text(full, timeout=10)), keys, full, found)
            except (OSError, ValueError):
                continue
        found.extend(urljoin(base, image) for image in _card_images(text, keys))
        # en el HTML: imágenes con el nombre en el archivo («img_chara-kaguya.png») o en su texto alternativo
        for tag in re.findall(r"<img\b[^>]*>", text, re.IGNORECASE):
            alt = re.search(r"""\balt=["']([^"']*)["']""", tag, re.IGNORECASE)
            if alt and _mentions(alt.group(1), keys):
                for image in OFFICIAL_IMAGE.findall(tag):
                    if not OFFICIAL_SKIP.search(image.rsplit("/", 1)[-1]):
                        found.append(urljoin(base, image))
        for image in OFFICIAL_IMAGE.findall(text):
            archivo = image.rsplit("/", 1)[-1]
            ruta = "/".join(image.split("/")[-2:]).replace("-", "_")   # carpeta y archivo
            if not OFFICIAL_SKIP.search(archivo) and _mentions(ruta, path_keys):
                found.append(urljoin(base, image))
    out = []
    for url in dict.fromkeys(found):
        if url.startswith("https://") and len(out) < limit:
            out.append({"url": url, "fuente": "oficial",
                        "id": f"oficial-web-{hashlib.md5(url.encode()).hexdigest()[:12]}", "etiquetas": []})
    return out


OG_IMAGE = re.compile(r"""<meta\b(?=[^>]*\b(?:property|name)=["'](?:og:image|twitter:image)["'])[^>]*\bcontent=["']([^"']+)["']""",
                      re.IGNORECASE)
GEMINI_PAGES = 6


def _public_page(url):
    """Solo páginas https de internet: las direcciones las sugiere Gemini, no pueden apuntar a la red de la casa."""
    parts = urlsplit(str(url or ""))
    host = parts.hostname or ""
    return (parts.scheme == "https" and parts.port in (None, 443) and "." in host and ":" not in host
            and not re.fullmatch(r"[\d.]+", host) and not host.endswith((".local", ".lan", ".internal", ".home.arpa")))


def gemini_searches(query):
    """Las frases de búsqueda de imágenes que propone Gemini para lo escrito; [] sin clave o si falla."""
    from puente import gemini
    from puente.refinador import chosen_tag
    if not gemini.activo():
        return []
    try:
        return list(gemini.buscar(chosen_tag(query)[0]).get("busquedas") or [])
    except gemini.GeminiError:
        return []


def gemini_images(query, names=(), native="", limit=24):
    """Imágenes del personaje en las páginas que Gemini encontró en Google (anuncio de la versión, web oficial):
    la imagen principal de cada página y las que lo nombran. Van como «web»: el etiquetador y CCIP las comparan
    con el diseño oficial, así una página equivocada no entra. Sin clave de Gemini, []."""
    from urllib.parse import urljoin
    from puente import gemini
    from puente.refinador import chosen_tag
    if not gemini.activo():
        return []
    try:
        hallado = gemini.buscar(chosen_tag(query)[0])
    except gemini.GeminiError:
        return []
    keys = _name_keys([*names, *(hallado.get("nombres") or [])], native)
    pages = [u for u in dict.fromkeys([*(hallado.get("paginas") or []), *(hallado.get("fuentes") or [])])
             if _public_page(u)][:GEMINI_PAGES]

    def leer(page):
        try:
            text, base = _page(page, timeout=10)
        except (OSError, ValueError):
            return []
        images = [html.unescape(u) for u in OG_IMAGE.findall(text)] + _card_images(text, keys)
        for tag in re.findall(r"<img\b[^>]*>", text, re.IGNORECASE):
            alt = re.search(r"""\balt=["']([^"']*)["']""", tag, re.IGNORECASE)
            if alt and _mentions(alt.group(1), keys):
                images += OFFICIAL_IMAGE.findall(tag)
        images += [u for u in OFFICIAL_IMAGE.findall(text)
                   if _mentions("/".join(u.split("/")[-2:]).replace("-", "_"), keys)]
        return [urljoin(base, u) for u in images if not OFFICIAL_SKIP.search(u.split("?")[0].rsplit("/", 1)[-1])]
    if not pages:
        return []
    with ThreadPoolExecutor(len(pages)) as pool:
        found = list(dict.fromkeys(u for urls in pool.map(leer, pages) for u in urls))
    return [{"url": u, "fuente": "web", "id": f"web-{hashlib.md5(u.encode()).hexdigest()[:12]}", "etiquetas": []}
            for u in found if _public_page(u) and urlsplit(u).path.lower().endswith(IMAGE_EXT)][:limit]


# El diseño original de una etiqueta de Danbooru, para cualquier personaje o versión ----------------------------------
SOCIAL = re.compile(r"(^|\.)(x\.com|twitter\.com|t\.co|pixiv\.net|pximg\.net|fanbox\.cc|patreon\.com|weibo\.com|sinaimg\.cn|"
                    r"bilibili\.com|hdslb\.com|lofter\.com|instagram\.com|facebook\.com|youtube\.com|tumblr\.com|"
                    r"deviantart\.com|artstation\.com|skeb\.jp|nicovideo\.jp|nijie\.info|misskey\.io|bsky\.app|"
                    r"booth\.pm|donmai\.us|yande\.re|konachan\.(?:com|net)|zerochan\.net|discord(?:app)?\.com|"
                    r"twimg\.com|naver\.(?:com|net)|xiaohongshu\.com|tiktok\.com|note\.com|imgur\.com)$", re.IGNORECASE)
WIKI_POST = re.compile(r"!post #(\d+)")
WIKI_LOOKS = re.compile(r"h\d\.\s*(?:appearance|official|design|visual|outfit|images?)[^\n]*\n(.*?)(?=\nh\d\.|\Z)",
                        re.IGNORECASE | re.DOTALL)
WIKI_MAIN = re.compile(r"(visual|official|design by|illustrat|reference|anime|game)", re.IGNORECASE)


def design_sources(tag, limit=8):
    """(imágenes del diseño, páginas oficiales) de una etiqueta de personaje de Danbooru.

    La wiki de la etiqueta enlaza las imágenes que muestran su diseño («Main visual by …») y el arte oficial dice de
    qué web salió: con yuki_miku_(2027) da el visual principal de Sakura Shiori y snowmiku.com/2027 (18-12-2026).
    De las redes sociales no se toma la página, sí la imagen si es del autor del visual principal."""
    from puente.danbooru import AGENT as agent
    from puente.refinador import same_character
    if not tag:
        return [], []
    api = "https://danbooru.donmai.us"
    fields = "id,source,file_url,large_file_url,rating,tag_string,tag_string_artist,tag_string_character,image_width,image_height"
    allowed = same_character(tag)
    ids, posts = [], {}
    try:
        body = str((_json(f"{api}/wiki_pages/{quote(tag, safe='')}.json", agent=agent) or {}).get("body") or "")
        lines = "\n".join(WIKI_LOOKS.findall(body)).splitlines()
        main = [n for line in lines if WIKI_MAIN.search(line) for n in WIKI_POST.findall(line)]
        ids = list(dict.fromkeys(main or [n for line in lines for n in WIKI_POST.findall(line)]))[:limit]
    except (OSError, ValueError, AttributeError):
        pass
    for query in ([f"id:{','.join(ids)}"] if ids else []) + [f"{tag} official_art"]:
        try:
            for post in _json(f"{api}/posts.json?" + urlencode({"tags": query, "limit": 40, "only": fields}), agent=agent) or []:
                posts.setdefault(str(post.get("id")), post)
        except (OSError, ValueError):
            continue
    artists = {a for n in ids if n in posts for a in str(posts[n].get("tag_string_artist") or "").split()}
    images, pages = [], []
    for number, post in sorted(posts.items(), key=lambda p: p[0] not in ids):
        tags = set(str(post.get("tag_string") or "").split())
        source = str(post.get("source") or "")
        host = urlsplit(source).hostname or ""
        official = bool(host) and not SOCIAL.search(host)
        if official and _public_page(source) and "official_art" in tags:
            page = source if not urlsplit(source).path.lower().endswith(IMAGE_EXT) else source.rsplit("/", 1)[0] + "/"
            pages.append(page)
        own = artists & set(str(post.get("tag_string_artist") or "").split())
        people = set(str(post.get("tag_string_character") or "").split())
        if not (number in ids or official or own) or post.get("rating") not in ("g", "s") or not people <= allowed \
                or tags & {"chibi", "alternate_costume", "official_alternate_costume", "swimsuit", "cosplay", "concept_art"} \
                or "solo" not in tags and number not in ids or "comic" in tags:
            continue
        url = post.get("file_url") or post.get("large_file_url") or ""
        if url.startswith("https://") and urlsplit(url).path.lower().endswith(IMAGE_EXT):
            images.append({"url": url, "id": f"oficial-web-danbooru{number}", "etiquetas": sorted(tags)})
    return images[:limit], list(dict.fromkeys(pages))[:4]


def page_images(page, limit=60):
    """Las imágenes grandes de una página oficial del personaje (sin logos, botones ni fondos), para que el
    entrenador elija con CCIP las que son él."""
    from urllib.parse import urljoin
    if not _public_page(page):
        return []
    try:
        text, base = _page(page, timeout=12)
    except (OSError, ValueError):
        return []
    if not _public_page(base):
        return []
    found = [html.unescape(u) for u in [*OG_IMAGE.findall(text), *OFFICIAL_IMAGE.findall(text)]]
    found = [urljoin(base, u) for u in found if not OFFICIAL_SKIP.search(u.split("?")[0].rsplit("/", 1)[-1])]
    found = [u for u in dict.fromkeys(found) if _public_page(u)]
    key = re.compile(r"(chara|main|key|hero|visual|design|kv|og)", re.IGNORECASE)
    return sorted(found, key=lambda u: not key.search(u.rsplit("/", 1)[-1]))[:limit]


def related_pages(names, limit=6):
    """Páginas donde el buscador de imágenes encontró al personaje con «公式» u «official» y que no son redes ni
    galerías de fan art: la web de la obra, notas de prensa, tiendas oficiales."""
    pages = []
    for name in [n for n in names if n][:3]:
        phrase = f"{name} official" if name.isascii() else f"{name} 公式"
        try:
            text = html.unescape(_text(f"{BING}?" + urlencode({"q": phrase, "first": 0, "count": 60, "mmasync": 1,
                                                               "adlt": "strict"}), timeout=10))
        except OSError:
            continue
        pages += [u for u in re.findall(r'"purl":"(https://[^"]+)"', text)]
    hosts, out = {}, []
    for page in dict.fromkeys(pages):
        host = urlsplit(page).hostname or ""
        if SOCIAL.search(host) or not _public_page(page) or WEB_SKIP.search(page) or "pinterest" in host \
                or hosts.get(host, 0) >= 2:
            continue
        hosts[host] = hosts.get(host, 0) + 1
        out.append(page)
    return out[:limit]


def image_urls(query, tag="", series="", cantidad=40, ronda=0, rasgos=""):
    """Direcciones de imágenes del personaje en todas las fuentes extra, intercaladas (para que ninguna domine).

    tag: la etiqueta de booru si se conoce (de Danbooru o de booru_tag); series: la obra, para afinar la web.
    ronda: 0 la primera búsqueda; 1 y 2 piden las páginas siguientes y otras frases (fan art, capturas del anime,
    el nombre japonés), para sumar más cuando el filtro deja pocas (de la web pasa una de cada cuatro)."""
    found = resolve_for(query, tag, series)
    if tag:
        # la serie entre paréntesis sale; el año de una versión queda: «yuki miku 2027», no «yuki miku» de todos los años
        title = re.sub(r"_\((?!\d{4}\))[^()]*\)$", "", tag).replace("_", " ").replace("(", "").replace(")", "")
    else:
        title = found["nombres"][0] if found["nombres"] else found["nombre"]
    series = series.replace("_", " ") or found["serie"]
    web_query = " ".join(dict.fromkeys(f"{title} {series}".split()))[:100]
    if rasgos:   # reentreno de un nombre repetido: «yuki animates blonde hair side braid»
        web_query = f"{web_query} {rasgos}"[:120]
    per = max(20, cantidad)
    first = ronda * per * 2
    # Pinterest y la web, buscando el anime y el arte oficial antes que el fan art: los «icons» de Pinterest son
    # casi siempre recortes de capturas del anime, con su trazo tal cual
    if ronda == 0:
        tasks = {"pinterest": lambda: _bing(f"{web_query} anime icon pinterest", per, "pinimg.com"),
                 "pinterest2": lambda: _bing(f"{web_query} anime screenshot pinterest", per, "pinimg.com"),
                 "pinterest3": lambda: _bing(f"{web_query} official art pinterest", per // 2, "pinimg.com"),
                 "web": lambda: _bing(f"{web_query} anime screenshot", per),
                 "web2": lambda: _bing(f"{web_query} official art", per // 2)}
    else:
        tasks = {"pinterest": lambda: _bing(f"{web_query} {'anime pfp' if ronda == 1 else 'anime'} pinterest", per,
                                            "pinimg.com", first),
                 "pinterest2": lambda: _bing(f"{web_query} pinterest", per, "pinimg.com", first),
                 "web": lambda: _bing(f"{web_query} {'anime icon' if ronda == 1 else 'key visual'}", per),
                 "web2": lambda: _bing(f"{web_query} {'anime scene' if ronda == 1 else 'character design'}", per),
                 "web5": lambda: _bing(f"{web_query} anime character", per, "", first)}
    # obra confirmada por AniList: también con el apodo y el título en inglés, y en japonés
    alias = next((n for n in found["nombres"] if plain(n) != plain(title)), "")
    english = next((t for t in found["series"][1:2] if plain(t)), "")
    if alias and english:
        tasks["web3"] = lambda: _bing(f"{alias} {english}"[:100], per // 2 if not ronda else per, "", first)
    native_title = next((t for t in found["series"] if not plain(t)), "")
    if found["nativo"] and native_title:
        # en japonés: «公式» (oficial) y «アニメ» (anime) traen las capturas y el arte de la propia obra
        tasks["web4"] = lambda: _bing(f"{found['nativo']} {native_title}" + (" アニメ" if ronda else " 公式"),
                                      per // 2 if not ronda else per, "", first if ronda > 1 else 0)
        tasks["pinterest4"] = lambda: _bing(f"{found['nativo']} {native_title} アニメ pinterest", per // 2,
                                            "pinimg.com", first)
    # los sinónimos: otros nombres de su etiqueta en Danbooru y los de Gemini («雪ミク2027», «SNOWMIKU2027»), en la
    # web y en Pinterest; lo escrito y el título ya van arriba
    try:
        from puente.nombres import sinonimos
        otros = [n for n in sinonimos(query, tag) if plain(n) != plain(title) and plain(n) != plain(found["nombre"])]
    except (OSError, ValueError, TypeError):
        otros = []
    for i, otro in enumerate(otros[:3]):
        extra = "" if not ronda else (" fan art" if ronda == 1 else " illustration")
        tasks[f"sinonimo{i}"] = lambda otro=otro, extra=extra: _bing(f"{otro} {series}{extra}".strip()[:100],
                                                                     per // 2, "", first)
        tasks[f"sinonimo-pin{i}"] = lambda otro=otro: _bing(f"{otro} pinterest"[:100], per // 2, "pinimg.com", first)
    # las búsquedas que propone Gemini para esta versión exacta: dos por ronda, en la web y en Pinterest
    for i, frase in enumerate(gemini_searches(query)[ronda * 2:ronda * 2 + 2]):
        tasks[f"gemini-web{i}"] = lambda frase=frase: _bing(frase, per)
        tasks[f"gemini-pin{i}"] = lambda frase=frase: _bing(f"{frase} pinterest", per // 2, "pinimg.com")
    # las páginas que encontró Gemini (solo la primera ronda, como la web oficial)
    if ronda == 0:
        tasks["gemini"] = lambda: gemini_images(query, found["nombres"], found["nativo"])
    # la web oficial de la obra (solo la primera ronda: sus imágenes no cambian entre rondas)
    if ronda == 0 and found["nombres"]:
        titles = found["series"] or [series]
        tasks["oficial"] = lambda: [{**row, "etiquetas": [tag] if tag else []}
                                    for row in official_images(official_site(titles), found["nombres"],
                                                               found["nativo"])]
    if tag:   # cada ronda, la página siguiente de los boorus (las ya bajadas no se repiten)
        tasks["safebooru"] = lambda: _safebooru_posts(tag, per * 2, ronda)
        for site in MOEBOORUS:
            tasks[site] = lambda site=site: _moebooru_posts(site, tag, per * 2, ronda)
    lists, used = {}, []
    with ThreadPoolExecutor(len(tasks)) as pool:
        futures = {name: pool.submit(job) for name, job in tasks.items()}
        for name, future in futures.items():
            try:
                lists[name] = future.result()
                if lists[name]:
                    used.append(name)
            except (OSError, ValueError, TypeError, KeyError):
                lists[name] = []
    ordered, seen = [], set()
    # lo de la web oficial va primero y entero; el resto, intercalado
    oficial = lists.pop("oficial", [])
    for row in [*oficial, *zip_longest_all(*lists.values())]:
        if row and row["url"] not in seen:
            seen.add(row["url"])
            ordered.append(row)
    names = {"safebooru": "Safebooru", "konachan": "Konachan", "yandere": "Yande.re", "web": "Web (Bing)",
             "web2": "Web (Bing)", "web3": "Web (Bing)", "web4": "Web (Bing)", "web5": "Web (Bing)",
             "pinterest": "Pinterest", "pinterest2": "Pinterest", "pinterest3": "Pinterest",
             "pinterest4": "Pinterest", "oficial": "Web oficial", "gemini": "Páginas halladas por Gemini",
             **{f"gemini-{sitio}{i}": "Búsquedas de Gemini" for sitio in ("web", "pin") for i in range(2)},
             **{f"sinonimo{i}": "Web (Bing, otros nombres)" for i in range(3)},
             **{f"sinonimo-pin{i}": "Pinterest (otros nombres)" for i in range(3)}}
    return ordered, list(dict.fromkeys(names[name] for name in used))


def zip_longest_all(*lists):
    for i in range(max((len(items) for items in lists), default=0)):
        for items in lists:
            if i < len(items):
                yield items[i]


_series = {}


def series_characters(query):
    """Los personajes de una obra, para elegir a cuál crearle la LoRA: {'serie', 'titulos', 'otras', 'personajes':
    [{'nombre', 'alias', 'rol', 'favoritos', 'imagen', 'consulta'}]}. 'consulta' es «Nombre (Serie)», lo que el
    entrenador automático resuelve sin confundirse de personaje; principales primero, después los más conocidos."""
    key = plain(query)
    if len(key) < 2:
        return {"serie": "", "titulos": [], "otras": [], "personajes": []}
    if key in _series:
        return _series[key]
    gql = ("query($s:String){Page(perPage:6){media(search:$s,sort:[SEARCH_MATCH,POPULARITY_DESC]){title{romaji english "
           "native} characters(perPage:50,sort:[ROLE,FAVOURITES_DESC]){edges{role node{favourites "
           "name{full alternative} image{large}}}}}}}")
    data = _json(ANILIST, {"query": gql, "variables": {"s": query}}, timeout=10)
    works = (((data or {}).get("data") or {}).get("Page") or {}).get("media") or []
    # la misma obra viene como anime y como manga: se toma la primera y se le suman los personajes de las otras
    # versiones con el mismo título (el manga suele tener más)
    first = next((work for work in works if ((work.get("characters") or {}).get("edges"))), None)
    if not first:
        result = {"serie": "", "titulos": [], "otras": [], "personajes": []}
        _series[key] = result
        return result
    title = first.get("title") or {}
    main = title.get("romaji") or title.get("english") or title.get("native") or query
    same = {plain(t) for t in title.values() if t}
    rows, seen, others = [], set(), []
    for work in works:
        titles = work.get("title") or {}
        if work is not first and not same & {plain(t) for t in titles.values() if t}:
            name = titles.get("romaji") or titles.get("english")
            if name and plain(name) not in {plain(o) for o in others} and plain(name) not in same:
                others.append(name)
            continue
        for edge in ((work.get("characters") or {}).get("edges") or []):
            node = edge.get("node") or {}
            name = ((node.get("name") or {}).get("full") or "").strip()
            if not name or plain(name) in seen:
                continue
            seen.add(plain(name))
            image = (node.get("image") or {}).get("large") or ""
            rows.append({"nombre": name, "alias": [a for a in (node.get("name") or {}).get("alternative") or [] if a][:4],
                         "rol": {"MAIN": "principal", "SUPPORTING": "secundario"}.get(edge.get("role"), "de fondo"),
                         "favoritos": node.get("favourites") or 0,
                         "imagen": "" if "/default." in image else image,
                         "consulta": f"{name} ({main})"})
    order = {"principal": 0, "secundario": 1, "de fondo": 2}
    rows.sort(key=lambda row: (order[row["rol"]], -row["favoritos"]))
    result = {"serie": main, "titulos": [t for t in dict.fromkeys(title.values()) if t], "otras": others[:4],
              "personajes": rows[:80]}
    _series[key] = result
    return result


def character_image(url):
    """La imagen de un personaje para las miniaturas de las listas; solo del CDN de AniList o del de Danbooru."""
    host = urlsplit(str(url or "")).hostname or ""
    if urlsplit(str(url or "")).scheme != "https" or not (host == "anilist.co" or host.endswith(".anilist.co")
                                                          or host == "cdn.donmai.us"):
        raise ValueError("Imagen de origen no permitido.")
    with urlopen(Request(url, headers={"User-Agent": AGENT}), timeout=15) as response:
        data = response.read(3_000_001)
    if len(data) > 3_000_000:
        raise ValueError("La imagen es demasiado grande.")
    return data
