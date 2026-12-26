"""Personajes que no tienen ficha, armados desde Danbooru: etiqueta, serie, rasgos y la ropa con que más se los dibuja.

Sirven igual que una ficha (fichas()): Escena les cambia la ropa, se cuentan como una persona y el autocontrol los
compara. Lo hallado queda en datos/personajes_web.json, así el mismo prompt funciona después sin conexión.
"""
import json
import os
import re
import threading
import time
from pathlib import Path
from http.client import HTTPException
from urllib.error import HTTPError, URLError

from puente.danbooru import CHARACTER, DanbooruError, lookup, name_guesses, to_tag
from puente.escena import _clothing, is_trait
from puente.etiquetas import split

ERRORES = (DanbooruError, HTTPError, URLError, HTTPException, TimeoutError, OSError, ValueError, KeyError, TypeError, AttributeError)
VIGENCIA = 60 * 86400
MAXIMO = 400
PARTE_RASGO, PARTE_ROPA = 0.3, 0.2   # parte de sus imágenes a solas que lleva la etiqueta
ROPA_MAXIMA = 12
_cerrojo = threading.RLock()
_archivo = None
_datos = {}

# Lo que se dibuja seguido pero no es su diseño: ropa interior, desnudez y trajes de otra ocasión.
NO_DISENO = re.compile(r"(^|_)(?:panties|underwear|bra|lingerie|nude|naked|topless|bottomless|bikini|swimsuit|lift|pull|"
                       r"aside|removed|torn|open_clothes|open_shirt|open_jacket|undressing|bow_panties|alternate|cosplay|"
                       r"partially|unbuttoned|wet|see-through|covered)(_|$)")
OTRAS_PRENDAS = re.compile(r"(^|_)(?:neck_bell|bodystocking|goggles|glasses|eyewear|eyepatch|blindfold|mask|armband|headwear|"
                           r"headset|brooch|hairband|hairclip|gem|bridal_gauntlets|gauntlets|bodysuit|plugsuit|obi|sash|"
                           r"hood|haori|hakama|wrist_cuffs|crown|tiara|jewelry|earrings|scarf|thighlet|obijime)$")
COLOR = r"(?:light_|dark_)?(?:black|white|grey|red|blue|green|yellow|purple|pink|orange|brown|aqua|gold|silver|blonde)"
PELO_COLOR, OJOS_COLOR = re.compile(rf"^{COLOR}_hair$"), re.compile(rf"^{COLOR}_eyes$")
PELO_LARGO = re.compile(r"^(?:(?:very_|absurdly_)?(?:long|short)|medium)_hair$")
PECHO = re.compile(r"^(?:flat_chest|(?:small|medium|large|huge|gigantic)_breasts)$")
VAGOS = {"breasts", "sidelocks", "hair_between_eyes", "hair_ornament", "jewelry", "closed_eyes", "one_eye_closed",
         "half-closed_eyes", "large_breasts_", "thighs", "bangs", "eyelashes", "hair_flower", "ass", "abs"}
# Dos trajes distintos mezclados (el vestido de noche y el suéter de Yor): queda el más dibujado.
CUERPO_ENTERO = re.compile(r"(^|_)(?:dress|kimono|yukata|bodysuit|plugsuit|leotard|gown|robe)$")
DOS_PIEZAS = re.compile(r"(^|_)(?:skirt|miniskirt|pants|shorts|jeans|sweater|shirt|blouse|t-shirt|hoodie)$")


def usar_archivo(ruta):
    """Dónde se guardan los diseños ya consultados (lo fija el puente al arrancar)."""
    global _archivo, _datos
    with _cerrojo:
        if _archivo == Path(ruta):
            return
        _archivo = Path(ruta)
        try:
            leidos = json.loads(_archivo.read_text(encoding="utf-8"))
            _datos = {k: v for k, v in leidos.items() if isinstance(v, dict) and v.get("etiqueta") == k} | _datos
        except (OSError, ValueError, AttributeError):
            pass


# Cómo los nombra la gente cuando Danbooru usa otro nombre sin parecido (ni sus alias ni su wiki lo dicen).
APODOS = {
    "bocchi": "gotoh_hitori", "bocchi chan": "gotoh_hitori", "anya forger": "anya_(spy_x_family)", "anya": "anya_(spy_x_family)",
    "loid forger": "twilight_(spy_x_family)", "luffy": "monkey_d._luffy", "zoro": "roronoa_zoro", "goku": "son_goku",
    "sailor moon": "sailor_moon", "deku": "midoriya_izuku", "gojo": "gojo_satoru", "gojo satoru": "gojo_satoru",
    "satoru gojo": "gojo_satoru",
}


def vocales(palabra):
    """«Kochou» y «Kocho», «Hyuuga» y «Hyuga»: la misma palabra sin las vocales largas."""
    return re.sub(r"u+", "u", re.sub(r"o[ouh]+(?=$|[^aeiou])", "o", palabra))


def _guardar(diseno):
    with _cerrojo:
        _datos[diseno["etiqueta"]] = diseno
        while len(_datos) > MAXIMO:
            _datos.pop(min(_datos, key=lambda k: _datos[k].get("hora", 0)))
        if not _archivo:
            return
        try:
            provisorio = _archivo.with_suffix(".tmp")
            provisorio.write_text(json.dumps(_datos, ensure_ascii=False), encoding="utf-8")
            os.replace(provisorio, _archivo)
        except OSError:
            pass


def elegir(filas):
    """(rasgos, ropa) de [(etiqueta, parte de sus imágenes)], de la más común a la menos."""
    filas = sorted(filas, key=lambda f: -f[1])
    rasgos, ropa, vistos = [], [], set()
    for etiqueta, parte in filas:
        if etiqueta in VAGOS or parte < min(PARTE_RASGO, PARTE_ROPA):
            continue
        if is_trait(etiqueta) or etiqueta in ("horns", "halo", "wings", "tail", "elf"):
            if parte < PARTE_RASGO:
                continue
            # un solo color de ojos, un largo de pelo y un tamaño: los demás son dudas de quien etiquetó
            unico = next((n for n, r in (("ojos", OJOS_COLOR), ("largo", PELO_LARGO), ("pecho", PECHO)) if r.match(etiqueta)), "")
            if unico and unico in vistos:
                continue
            vistos.add(unico)
            rasgos.append(etiqueta)
        elif parte >= PARTE_ROPA and not NO_DISENO.search(etiqueta) and (_clothing(etiqueta) or OTRAS_PRENDAS.search(etiqueta)):
            ropa.append(etiqueta)
    primera = next((t for t in ropa if CUERPO_ENTERO.search(t) or DOS_PIEZAS.search(t)), "")
    if CUERPO_ENTERO.search(primera):
        ropa = [t for t in ropa if not DOS_PIEZAS.search(t)]
    elif primera:
        ropa = [t for t in ropa if not CUERPO_ENTERO.search(t)]
    # «shirt» sobra con «white_shirt»; «horns», con «goat_horns»
    def sin_genericas(lista):
        return [t for t in lista if not any(o != t and o.endswith("_" + t) for o in lista)]
    return sin_genericas(rasgos), sin_genericas(ropa)[:ROPA_MAXIMA]


def diseno(etiqueta):
    """{etiqueta, nombre, serie, persona, rasgos, ropa} de una etiqueta de personaje de Danbooru, o None sin conexión."""
    from puente import refinador
    with _cerrojo:
        guardado = _datos.get(etiqueta)
    if guardado and time.time() - guardado.get("hora", 0) < VIGENCIA:
        return guardado
    try:
        def comunes(consulta, categoria, limite):
            datos = refinador._get(f"{refinador.DANBOORU}/related_tag.json",
                                   {"query": consulta, "category": categoria, "limit": limite}, timeout=8)
            return [(f["tag"]["name"], float(f.get("frequency") or 0)) for f in datos.get("related_tags") or []]
        filas = comunes(f"{etiqueta} solo", "general", 100) or comunes(etiqueta, "general", 100)
        if not filas:
            return guardado
        series = [t for t, parte in comunes(etiqueta, "copyright", 5) if parte >= 0.3 and t not in refinador.SERIES_GENERIC]
    except ERRORES as error:
        refinador.danbooru_failed(error)
        return guardado
    partes = dict(filas)
    rasgos, ropa = elegir(filas)
    hallado = {"etiqueta": etiqueta, "nombre": refinador.tag_title(etiqueta), "serie": series[0] if series else "",
               "persona": "1boy" if partes.get("1boy", 0) > partes.get("1girl", 0) else "1girl",
               "rasgos": rasgos, "ropa": ropa, "hora": time.time(), "pedido": (guardado or {}).get("pedido", [])}
    _guardar(hallado)
    return hallado


def buscar(nombre, minimo=50, suelto=True):
    """Nombre escrito como sea → su diseño, o None. minimo: imágenes en Danbooru para darlo por bueno.
    suelto=False: el nombre tiene que ser ese y no una palabra del nombre de otro."""
    from puente import refinador
    nombre = " ".join(str(nombre or "").split())
    if not nombre:
        return None
    _, elegida = refinador.chosen_tag(nombre)
    if elegida:
        return diseno(elegida)
    if refinador.plain(nombre) in APODOS:
        hallado = diseno(APODOS[refinador.plain(nombre)])
        if hallado:
            return hallado
    clave = to_tag(nombre)
    with _cerrojo:
        if clave in _datos:
            return diseno(clave)
    if refinador.year_of(nombre):
        try:
            version = refinador.version_character(nombre)
        except ERRORES as error:
            refinador.danbooru_failed(error)
            version = None
        return diseno(version) if version else None
    palabras = refinador.plain(nombre).replace(":", " ").split()
    if not palabras or len("".join(palabras)) < 2:
        return None
    base = refinador.plain(re.sub(r"\(.*?\)", "", nombre)).split()
    formas = list(dict.fromkeys([clave, *name_guesses(nombre), "_".join(palabras)]))
    candidatas, largas = {}, {}
    try:
        # «Yor Forger» es yor_briar y «Ganyu», ganyu_(genshin_impact): lo dicen los alias de Danbooru
        alias = refinador._get(f"{refinador.DANBOORU}/tag_aliases.json", {
            "search[antecedent_name_comma]": ",".join(formas), "search[status]": "active", "limit": 20,
            "only": "antecedent_name,consequent_name"})
        propias = formas + [f["consequent_name"] for f in alias if isinstance(f, dict) and f.get("consequent_name")]
        candidatas = {t: n for t, (categoria, n) in lookup(propias, refinador.TIMEOUT).items() if categoria == CHARACTER}
        filas = refinador._get(f"{refinador.DANBOORU}/tags.json", {
            "search[name_or_alias_matches]": "*" + "*".join(palabras) + "*", "search[category]": CHARACTER,
            "search[order]": "count", "limit": 40, "only": "name,post_count"})
        for fila in filas if isinstance(filas, list) else []:
            etiqueta, cantidad = fila["name"], fila.get("post_count") or 0
            partes = set(re.split(r"[_():]+", etiqueta)) | set(re.split(r"[_():\-]+", etiqueta))
            principal = set(re.split(r"[_:\-]+", etiqueta.partition("_(")[0]))
            if set(palabras) <= partes and (suelto or principal == set(base)):
                candidatas[etiqueta] = max(candidatas.get(etiqueta, 0), cantidad)
            elif {vocales(p) for p in palabras} <= {vocales(p) for p in partes} and (
                    suelto or {vocales(p) for p in principal} == {vocales(p) for p in base}):
                largas[etiqueta] = cantidad
        if max(candidatas.values(), default=0) < minimo:
            # «Hinata Hyuga», «Ryuko Matoi»: con las vocales largas y en los dos órdenes
            sueltas = [re.sub(r"([ou])", r"\1*", vocales(p)) for p in base]
            for orden in ((sueltas, sueltas[::-1]) if 1 < len(sueltas) < 4 else ()):
                for fila in refinador._get(f"{refinador.DANBOORU}/tags.json", {
                        "search[name_matches]": "*" + "*".join(orden) + "*", "search[category]": CHARACTER,
                        "search[order]": "count", "limit": 10, "only": "name,post_count"}):
                    partes = {vocales(p) for p in re.split(r"[_():\-]+", fila["name"])}
                    if {vocales(p) for p in base} <= partes:
                        largas[fila["name"]] = fila.get("post_count") or 0
            candidatas = largas or candidatas
    except ERRORES as error:
        refinador.danbooru_failed(error)
        return None
    mejores = sorted(candidatas.items(), key=lambda c: -c[1])
    if mejores and mejores[0][1] >= minimo:
        return diseno(mejores[0][0])
    return _por_otro_nombre(nombre, minimo) if len(base) > 1 and "(" not in nombre else None


def _por_otro_nombre(nombre, minimo):
    """Danbooru lo llama de otra forma: «Levi Ackerman» figura entre los otros nombres de levi_(shingeki_no_kyojin)."""
    from puente import refinador
    try:
        paginas = refinador._get(f"{refinador.DANBOORU}/wiki_pages.json", {
            "search[other_names_match]": nombre, "search[order]": "post_count", "limit": 8, "only": "title"}, timeout=6)
        titulos = [p["title"] for p in paginas if isinstance(p, dict) and p.get("title")]
        hallados = {t: n for t, (categoria, n) in lookup(titulos, refinador.TIMEOUT).items() if categoria == CHARACTER} if titulos else {}
        mejor = max(hallados, key=hallados.get, default="")
        return diseno(mejor) if mejor and hallados[mejor] >= minimo else None
    except ERRORES as error:
        refinador.danbooru_failed(error)
        return None


def conocida(etiqueta):
    """Si es un rasgo o una prenda de un diseño ya consultado: en el prompt es una etiqueta, no algo para traducir."""
    with _cerrojo:
        return any(etiqueta in d.get("rasgos", ()) or etiqueta in d.get("ropa", ()) or etiqueta in (d["etiqueta"], d.get("serie"))
                   for d in _datos.values())


def recordar(hallado, nombre):
    """Con qué nombre se lo pidió («yor forger» es yor_briar): la próxima vez sale de lo guardado, aun sin conexión."""
    from puente.refinador import plain
    nombre = plain(nombre)
    if nombre and nombre not in hallado.get("pedido", ()):
        _guardar({**hallado, "pedido": [*hallado.get("pedido", ()), nombre][-8:]})


def guardado(nombre):
    """El diseño ya consultado con ese mismo nombre, o None. Uno viejo se vuelve a consultar si hay conexión."""
    from puente.refinador import plain
    nombre = plain(nombre)
    with _cerrojo:
        hallado = next((d for d in _datos.values() if nombre in d.get("pedido", ())), None)
    return diseno(hallado["etiqueta"]) if hallado else None


def con_espacios(etiquetas):
    return ", ".join(t.replace("_", " ") for t in etiquetas if t)


def texto(hallado, ropa=True):
    """El personaje como va en el prompt: etiqueta, serie, adulto, rasgos y ropa."""
    return con_espacios([hallado["etiqueta"], hallado["serie"], "adult", *hallado["rasgos"], *(hallado["ropa"] if ropa else ())])


def ficha(hallado):
    """El diseño con la forma de una ficha de la biblioteca, sin LoRA ni retrato."""
    return {"id": f"web-{hallado['etiqueta']}", "nombre": hallado["nombre"], "web": True,
            "positivo": con_espacios([hallado["persona"], "adult", *hallado["rasgos"]]), "ropa": con_espacios(hallado["ropa"]),
            "danbooru": texto(hallado), "illustrious": texto(hallado), "negativo": "", "ropa_negativo": "", "trajes": "",
            "loras": [], "notas": "", "retrato": ""}


def en_prompt(positivo, texto_fichas="", fichas=()):
    """Los diseños ya consultados cuya etiqueta está en el prompt y no son de una ficha elegida ni de la biblioteca."""
    with _cerrojo:
        if not _datos:
            return []
        propias = {to_tag(p) for p in split(texto_fichas)}
        return [dict(_datos[t]) for t in dict.fromkeys(to_tag(p) for p in split(positivo)) if t in _datos and t not in propias]


CANTIDAD = re.compile(r"^(?:\d+(?:girl|boy|other)s?|multiple_(?:girls|boys)|solo)$")


def sumar(texto_actual, hallado, texto_fichas=""):
    """El prompt de Crear con este personaje agregado, sin repetir etiquetas y con la cantidad de gente que corresponde.

    Con fichas elegidas la cantidad la pone el generador (cuenta las fichas y a estos juntos)."""
    propias = {to_tag(p) for p in split(texto_fichas)}
    resto = [p for p in split(texto_actual) if to_tag(p) not in propias]
    antes = [d for d in en_prompt(", ".join(resto)) if d["etiqueta"] != hallado["etiqueta"]]
    resto = [p for p in resto if not CANTIDAD.match(to_tag(p))]
    ya = {to_tag(p) for p in resto}
    nuevas = [t for t in split(texto(hallado)) if to_tag(t) not in ya]
    gente = []
    if not propias:
        todos = [*antes, hallado]
        for clase in ("girl", "boy"):
            n = sum(d["persona"] == f"1{clase}" for d in todos)
            gente += [f"{n}{clase}{'s' if n > 1 else ''}"] if n else []
        gente += ["solo"] if len(todos) == 1 else []
    del_diseno = {to_tag(t) for d in antes for t in split(texto(d))}
    return ", ".join([*gente, *(p for p in resto if to_tag(p) in del_diseno), *nuevas,
                      *(p for p in resto if to_tag(p) not in del_diseno)])
