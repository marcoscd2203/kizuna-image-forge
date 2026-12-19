"""Las formas en que internet llama a un personaje y a sus versiones, para elegir antes de entrenar.

Pedido del 18-12-2026 («el programa debe buscar también otras formas en que lo llaman en internet y mostrarme las
opciones»): con «Hatsune Miku Snow 2027» el entrenador bajaba a hatsune_miku con todos sus diseños. Danbooru tiene
cada versión como etiqueta propia (yuki_miku_(2027)), con alias (snow_miku → yuki_miku) y otros nombres en su wiki
(«SNOWMIKU2027», «雪ミク2027»). opciones() junta las etiquetas de personaje que pueden ser lo escrito, cada una con
sus imágenes, sus otros nombres y una imagen de ejemplo, de la más probable a la menos.
"""
import re
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from itertools import combinations

from puente.refinador import (CHARACTER, DANBOORU, VERSION_MIN, VERSION_WORDS, _get, chosen_tag, plain, tag_title,
                              year_of)

MAXIMO = 12
# las de postulantes y candidatos del concurso de diseño no son la versión ganadora: van al final
CONCURSO = re.compile(r"_\((?:applicant|candidate[^)]*)\)$")


def _palabras(texto):
    """Palabras de lo escrito, con los nombres japoneses que usa Danbooru (snow → yuki), sin el año."""
    texto = plain(texto)
    year = year_of(texto)
    return [VERSION_WORDS.get(w, w) for w in re.split(r"[\s_():]+", texto) if w and w != year], year


def _buscar(patron):
    rows = _get(f"{DANBOORU}/tags.json", {"search[name_or_alias_matches]": patron, "search[category]": CHARACTER,
                                          "search[order]": "count", "limit": 30, "only": "name,post_count"}, 8)
    return [(str(r.get("name") or ""), r.get("post_count") or 0) for r in rows if isinstance(r, dict)] \
        if isinstance(rows, list) else []


TRATOS = {"chan", "san", "kun", "sama", "tan", "senpai", "sensei", "the", "of", "no", "de", "del", "la", "el", "los",
          "las", "from", "and", "y", "ni", "to", "wa", "anime", "manga", "game", "vocaloid", "original", "version", "ver",
          "girl", "boy", "character", "personaje"}
GENERAL_MINIMO = 1000   # una sola palabra («Miku») nombra a un personaje si su etiqueta tiene al menos esto


def _parecida(palabra, conocidas):
    """Escrita de otra forma: «Yūtenji» y yuutenji, «Rāna» y raana."""
    return any(len(w) > 3 and SequenceMatcher(None, palabra, w).ratio() >= 0.85 for w in conocidas)


def faltan(consulta, tag, serie="", con_parentesis=True):
    """Las palabras de lo escrito que esa etiqueta no cubre: con «Hatsune Miku Candy Cookie Chocolate» y hatsune_miku
    son ['candy', 'cookie', 'chocolate'], o sea que la etiqueta es el personaje en general y no la versión pedida (el
    19-12-2026 entrenó a la Miku original). No cuentan la obra, los tratos ni los otros nombres del personaje; un
    apodo que no comparte ninguna palabra con la etiqueta no es una versión: []. con_parentesis=False: lo que va entre
    paréntesis se toma como la obra («Nyamu Yūtenji (Ave Mujica)»)."""
    from puente.fuentes_extra import resolve, series_words
    escrito = chosen_tag(consulta)[0]
    if not con_parentesis:
        escrito = re.sub(r"\(.*?\)", " ", escrito)
    palabras, year = _palabras(escrito)
    cubre = {w for w in re.split(r"[_():]+", str(tag).lower()) if w}
    cubre |= {VERSION_WORDS.get(w, w) for w in cubre}
    if not cubre & set(palabras) or (year and year in cubre):   # con su año, es esa versión
        return []
    faltantes = [w for w in dict.fromkeys(palabras) if w not in cubre and w not in TRATOS and len(w) > 1
                 and not _parecida(w, cubre)]
    if faltantes:
        conocidas = set(re.split(r"[\s_():]+", plain(str(serie).replace("_", " "))))
        try:
            conocidas |= series_words(resolve(escrito))
        except (OSError, ValueError, TypeError, KeyError):
            pass
        for nombre in _otros_nombres(tag):
            # un apodo («mikudayo») cubre sus palabras; el nombre de otra versión en la wiki del general, no
            propias = set(_palabras(nombre)[0])
            if propias and propias <= set(palabras):
                conocidas |= propias
        faltantes = [w for w in faltantes if w not in conocidas]
    return faltantes + ([year] if year and year not in cubre else [])


def general(consulta):
    """La etiqueta del personaje en general de lo escrito («Candy Cookie Chocolate Miku» → hatsune_miku), o "": el
    tramo más largo que Danbooru conoce y, con una sola palabra, el personaje más usado que la lleva."""
    palabras, _year = _palabras(chosen_tag(consulta)[0])
    for largo in range(min(len(palabras) - 1, 4), 0, -1):
        halladas = {}
        for i in range(len(palabras) - largo + 1):
            tramo = palabras[i:i + largo]
            if largo == 1 and (len(tramo[0]) < 3 or tramo[0] in TRATOS):
                continue
            for patron in {"_".join(tramo), "_".join(reversed(tramo))} if largo > 1 else {f"*{tramo[0]}*"}:
                for tag, n in _seguro(_buscar, patron):
                    propias = re.split(r"[_():]+", tag)
                    if set(tramo) <= set(propias) and (largo > 1 or n >= GENERAL_MINIMO):
                        halladas[tag] = max(halladas.get(tag, 0), n)
        if halladas:
            return max(halladas, key=halladas.get)
    return ""


def _patrones(palabras, year):
    """Lo escrito entero y sin una o dos palabras («hatsune miku yuki» no existe; «miku yuki» sí, en otro orden)."""
    unicas = list(dict.fromkeys(palabras))
    out = []
    for largo in range(len(unicas), max(0, len(unicas) - 2), -1):
        for grupo in combinations(unicas, largo):
            for orden in {grupo, grupo[::-1]}:
                out.append("*" + "*".join(orden) + "*" + (f"({year})*" if year else ""))
    if year:
        out.append(f"*({year})*")
    return list(dict.fromkeys(out))[:10]


def _otros_nombres(tag):
    """Alias de Danbooru y otros nombres de su wiki (japonés, inglés, como lo escribe la web oficial)."""
    nombres = []
    try:
        wiki = _get(f"{DANBOORU}/wiki_pages.json", {"search[title]": tag, "only": "other_names"}, 8)
        for page in wiki if isinstance(wiki, list) else []:
            nombres += [str(n).replace("_", " ") for n in page.get("other_names") or []]
        alias = _get(f"{DANBOORU}/tag_aliases.json", {"search[consequent_name]": tag, "search[status]": "active",
                                                      "only": "antecedent_name"}, 8)
        nombres += [str(a.get("antecedent_name") or "").replace("_", " ") for a in alias if isinstance(a, dict)] \
            if isinstance(alias, list) else []
    except (OSError, ValueError, TypeError):
        pass
    return [n for n in dict.fromkeys(nombres) if n][:8]


def _ejemplo(tag):
    """Una imagen chica del personaje solo y apto (la vista previa de Danbooru), o ""."""
    try:
        posts = _get(f"{DANBOORU}/posts.json", {"tags": f"{tag} solo", "limit": 8,
                                                "only": "rating,preview_file_url,is_deleted"}, 8)
    except (OSError, ValueError, TypeError):
        return ""
    for post in posts if isinstance(posts, list) else []:
        if post.get("rating") == "g" and not post.get("is_deleted") and post.get("preview_file_url"):
            return post["preview_file_url"]
    return ""


def _de_gemini(sugerido):
    """Etiquetas de Danbooru que existen para lo que sugirió Gemini: sus etiquetas tal cual, los nombres en
    alfabeto latino como búsqueda y los japoneses por los «otros nombres» de las wikis. {etiqueta: imágenes}."""
    halladas = {}
    for tag in sugerido.get("danbooru") or []:
        for nombre, n in _seguro(_buscar, tag):
            if nombre == tag:
                halladas[tag] = n
    for nombre in sugerido.get("nombres") or []:
        if plain(nombre):
            palabras, year = _palabras(nombre)
            patron = "*" + "*".join(palabras) + "*" + (f"({year})*" if year else "") if palabras else ""
            filas = _seguro(_buscar, patron) if patron else []
        else:
            filas = []
        if not filas:   # japonés u otro alfabeto: el título de la wiki que lo nombra
            try:
                wiki = _get(f"{DANBOORU}/wiki_pages.json", {"search[other_names_include_any]": nombre,
                                                            "only": "title"}, 8)
            except (OSError, ValueError, TypeError):
                wiki = []
            for page in wiki if isinstance(wiki, list) else []:
                filas += [(t, n) for t, n in _seguro(_buscar, str(page.get("title") or "")) if t == page.get("title")]
        for tag, n in filas[:3]:
            halladas[tag] = max(halladas.get(tag, 0), n)
    return halladas


def buscar_opciones(consulta, maximo=MAXIMO, con_gemini=None):
    """{'opciones', 'gemini': {...} o None, 'error_gemini'}. Con Gemini activo (clave guardada), suma lo que
    encuentra en internet, ya comprobado en Danbooru; las opciones que vienen de ahí llevan 'gemini': True."""
    from puente import gemini
    usar = gemini.activo() if con_gemini is None else con_gemini
    sugerido, error, extra = None, "", {}
    if usar:
        try:
            sugerido = gemini.buscar(chosen_tag(consulta)[0])
            extra = _de_gemini(sugerido)
        except gemini.GeminiError as falla:
            error = str(falla)
    lista = opciones(consulta, maximo, extra)
    # ninguna es lo escrito: se avisa antes de que alguien elija al personaje general creyendo que es la versión
    aviso = ""
    sobra = faltan(consulta, lista[0]["etiqueta"], con_parentesis=False) if lista else []
    if sobra:
        aviso = (f"Ojo: Danbooru no tiene esta versión («{' '.join(sobra)}»); las de abajo son otras. Para entrenar la "
                 "tuya sumá su hoja o sus imágenes en «Imágenes del diseño» y seguí con «Como lo escribí».")
        for opcion in lista:
            opcion["recomendada"] = False
    return {"opciones": lista, "gemini": sugerido, "error_gemini": error, "aviso": aviso}


def opciones(consulta, maximo=MAXIMO, extra=None):
    """[{'etiqueta', 'titulo', 'imagenes', 'otros', 'ejemplo', 'consulta', 'recomendada'}] de lo escrito.

    La recomendada es la que más palabras de lo escrito tiene (con el año, si se escribió) y, empatadas, la más
    usada. 'consulta' es lo que va a la cola: «Nombre escrito [etiqueta]». Sin conexión, []."""
    escrito, elegida = chosen_tag(consulta)
    palabras, year = _palabras(escrito)
    extra = dict(extra or {})
    if not palabras and not year and not extra:
        return []
    halladas = dict(extra)
    with ThreadPoolExecutor(5) as pool:
        for filas in pool.map(lambda p: _seguro(_buscar, p), _patrones(palabras, year)):
            for tag, n in filas or []:
                halladas[tag] = max(halladas.get(tag, 0), n)
    if elegida:
        halladas.setdefault(elegida, VERSION_MIN)
    quiero = set(palabras)

    def puntaje(item):
        tag, n = item
        propias = {w for w in re.split(r"[_():]+", tag) if w}
        con_year = bool(year) and year in propias
        return (tag == elegida, con_year, not CONCURSO.search(tag), len(propias & quiero) + (tag in extra),
                -len(propias - quiero - {year}), n)
    ordenadas = sorted(((t, n) for t, n in halladas.items() if n >= VERSION_MIN or t == elegida),
                       key=puntaje, reverse=True)
    # con año escrito, solo las de ese año y, después, la general sin año (por si es lo que se quería)
    ordenadas = [(t, n) for t, n in ordenadas
                 if not year or year_of(t) == year or not year_of(t)][:maximo]
    if not ordenadas:
        return []
    with ThreadPoolExecutor(6) as pool:
        otros = list(pool.map(_otros_nombres, [t for t, _ in ordenadas]))
        ejemplos = list(pool.map(_ejemplo, [t for t, _ in ordenadas]))
    out = []
    for i, (tag, n) in enumerate(ordenadas):
        out.append({"etiqueta": tag, "titulo": tag_title(tag), "imagenes": n, "otros": otros[i],
                    "ejemplo": ejemplos[i], "consulta": f"{escrito} [{tag}]", "recomendada": i == 0,
                    "concurso": bool(CONCURSO.search(tag)), "gemini": tag in extra})
    return out


def _seguro(funcion, *args):
    try:
        return funcion(*args)
    except (OSError, ValueError, TypeError):
        return []


def resolver(consulta):
    """Lo escrito que Danbooru no encuentra → «Nombre [etiqueta]» con la etiqueta que halló Gemini en internet, ya
    comprobada en Danbooru; "" si no hay clave, falla o no existe ninguna. Es para la cola, donde nadie elige."""
    from puente import gemini
    if not gemini.activo() or chosen_tag(consulta)[1]:
        return ""
    try:
        sugerido = gemini.buscar(consulta)
    except gemini.GeminiError:
        return ""
    year = year_of(plain(consulta))
    for tag in sugerido.get("danbooru") or []:
        if CONCURSO.search(tag) or (year and year_of(tag) != year) or tag == sugerido.get("general"):
            continue
        if faltan(consulta, tag, sugerido.get("obra") or "", con_parentesis=False):
            continue   # el personaje en general: no es la versión que se pidió
        if any(nombre == tag and n >= VERSION_MIN for nombre, n in _seguro(_buscar, tag)):
            return f"{consulta} [{tag}]"
    return ""


_sinonimos = {}


def sinonimos(consulta, tag="", maximo=6):
    """Otras formas de llamar al personaje para buscar sus imágenes en la web y Pinterest (pedido del 18-12-2026:
    «que busque por el nombre y también por sinónimos»): lo escrito, los otros nombres y alias de su etiqueta en
    Danbooru («SNOWMIKU2027», «雪ミク2027») y, con Gemini activo, los que encontró en Google. Sin repetir."""
    escrito = chosen_tag(consulta)[0]
    from puente import gemini
    clave = (plain(escrito), tag, gemini.activo())
    if clave in _sinonimos:
        return _sinonimos[clave]
    nombres = [escrito]
    if tag:
        nombres += _otros_nombres(tag)
    if gemini.activo():
        try:
            nombres += gemini.buscar(escrito).get("nombres") or []
        except gemini.GeminiError:
            pass
    vistos, out = set(), []
    for nombre in nombres:
        llave = re.sub(r"[\s_()]+", "", str(nombre).lower())
        if llave and llave not in vistos and not CONCURSO.search(str(nombre).replace(" ", "_")) \
                and "candidate" not in llave and "applicant" not in llave:
            vistos.add(llave)
            out.append(str(nombre).strip())
    _sinonimos[clave] = out[:maximo]
    return _sinonimos[clave]
