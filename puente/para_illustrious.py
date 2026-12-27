"""Las fichas con un modelo Illustrious (WAI, NoobAI…), que no usa las LoRA de Anima.

Con esa familia el prompt de la ficha es «positivo + ropa»: trae el disparador de la LoRA de Anima («itsukakotori»), que
el modelo no conoce, y le falta la etiqueta de Danbooru del personaje («itsuka kotori, date a live»), que sí conoce y
solo estaba en el campo Danbooru. Acá, al generar, entra la etiqueta y sale el disparador de la LoRA que no se usa.
"""
import re
from pathlib import Path

from puente.anticlon import bare
from puente.escena import split
from puente.loras import family_of, header
from puente.nombres_danbooru import nombres as nombres_danbooru

# Etiquetas que en Anima describen y acá se dibujan al pie de la letra («round eyes» = dos círculos por ojos).
LITERALES = {"round eyes"}
AJUSTES = ("sumar", "quitar", "reforzar", "negativo", "negativo_ropa")
CUENTA = {"1girl", "1boy", "1other", "solo"}
# Fichas viejas sin la etiqueta del personaje en ningún campo: (comienzo del nombre de la ficha, etiquetas).
POR_NOMBRE = (("hatsune miku", ("hatsune miku", "vocaloid")), ("yuki asuna", ("asuna (sao)", "sword art online")))


def identidad(entry):
    """Personaje y serie: las etiquetas con las que empieza el campo Danbooru y no están en el positivo ni la ropa."""
    ficha = {bare(part) for part in split(f"{entry.get('positivo', '')}, {entry.get('ropa', '')}")}
    propias = []
    for part in split(str(entry.get("danbooru", ""))):
        if bare(part) in ficha or bare(part) in CUENTA:
            if propias:
                break
            continue
        propias.append(part.strip())
    nombre = bare(str(entry.get("nombre", "")))
    if not propias:
        for comienzo, etiquetas in POR_NOMBRE:
            if nombre.startswith(comienzo) and bare(etiquetas[0]) not in ficha:
                return list(etiquetas)
    return propias[:3]


def disparadores(entry, folder, usadas):
    """Palabras de activación de las LoRA de la ficha que no van en esta imagen (nunca el nombre real del personaje)."""
    if not folder:
        return set()
    nombre = {bare(part) for part in identidad(entry)} | {bare(str(entry.get("nombre", "")))}
    out = set()
    for item in entry.get("loras") or []:
        archivo = str(item.get("nombre", "")) if isinstance(item, dict) else ""
        if archivo and archivo not in usadas:
            out |= {bare(word) for word in split(_trigger(Path(folder) / archivo))}
    return {word for word in out if word and " " not in word and "_" not in word} - nombre


def adaptar(positive, character_text, picked, folder=None, usadas=()):
    """(positivo, texto de personajes) para Illustrious. El texto de personajes conserva el disparador: con él se
    reconoce después qué ficha está elegida."""
    parts = split(positive)
    for entry in picked:
        fuera = disparadores(entry, folder, set(usadas))
        propias = {bare(part) for part in split(f"{entry.get('positivo', '')}, {entry.get('ropa', '')}")} - CUENTA
        lugar = next((i for i, part in enumerate(parts) if bare(part) in propias), len(parts))
        have = {bare(part) for part in parts}
        nuevas = [part for part in identidad(entry) if bare(part) not in have]
        parts[lugar:lugar] = nuevas
        parts = [part for part in parts if bare(part) not in fuera]
        if nuevas:
            character_text = ", ".join([*nuevas, character_text])
    return ", ".join(parts), character_text


def limpiar_ajuste(ajuste):
    """El ajuste de WAI de una ficha: {"sumar", "quitar", "reforzar", "negativo", "negativo_ropa"}, listas de etiquetas;
    {} si no hay nada. Lo escriben el entrenador y Gemini al mirar la muestra pintada con WAI."""
    if not isinstance(ajuste, dict):
        return {}
    salida = {campo: list(dict.fromkeys(str(t).strip()[:60] for t in ajuste.get(campo) or [] if str(t).strip()))[:12]
              for campo in AJUSTES if isinstance(ajuste.get(campo) or [], list)}
    return {campo: lista for campo, lista in salida.items() if lista}


def negativo_wai(entry, traje_original=True):
    """Lo que en WAI sale de más en esta ficha: ahí el negativo sí actúa. Lo del traje, solo con su traje original."""
    ajuste = entry.get("illustrious_ajuste") or {}
    return [*(ajuste.get("negativo") or []), *((ajuste.get("negativo_ropa") or []) if traje_original else [])]


def _ajustado(partes, ajuste):
    fuera = {bare(t) for t in ajuste.get("quitar") or []}
    partes = [parte for parte in partes if bare(parte) not in fuera]
    tiene = {bare(parte) for parte in partes}
    partes += [t.replace("_", " ") for t in ajuste.get("sumar") or [] if bare(t) not in tiene]
    refuerzo = {bare(t) for t in ajuste.get("reforzar") or []}
    return [f"({parte.strip()}:1.2)" if bare(parte) in refuerzo and "(" not in parte.replace("\\(", "") else parte
            for parte in partes]


# WAI lee el prompt en tramos de 75 palabras y le hace más caso a lo primero de cada uno. Con la ficha entera adelante, la
# Escena quedaba después de 29 etiquetas y no salía (Yuki, 26-12-2026): acá va quién es, sus rasgos principales, la Escena y
# recién después el detalle del pelo y de la ropa.
PERSONA = {"adult", "mature female", "solo", "1girl", "1boy", "1other", "2girls", "3girls", "multiple girls", "solo focus"}
COLOR = r"(black|white|grey|gray|silver|brown|light brown|blonde|light blonde|red|orange|yellow|green|aqua|blue|light blue|purple|pink|multicolored|two-tone|gradient|streaked)"
PRINCIPAL = re.compile(rf"^({COLOR} hair|{COLOR} eyes|(very |absurdly )?(long|short|medium) hair|twintails|low twintails|high twintails|ponytail|"
                       r"side ponytail|braid|side braid|twin braids|hair bun|double bun|single side bun|animal ears|\w+ ears|oni horns|horns|halo|"
                       r"\w+ wings|wings|\w+ tail|heterochromia|dark skin|flat chest|(small|medium|large|huge) breasts)$")
ESTILO = {"anime screencap", "anime screenshot", "anime coloring", "official style", "flat color", "cel shading", "clean lineart"}
PRINCIPALES, ESCENA_PESO, NEGATIVO_TOPE = 9, 1.2, 1.2


def _con_tope(parte, tope):
    m = re.fullmatch(r"\((.+):([\d.]+)\)", parte.strip())
    return f"({m[1]}:{tope})" if m and float(m[2]) > tope else parte


def nombres_de(entry):
    """El personaje y su serie: el campo «identidad» de la ficha, lo que se deduce y la etiqueta que lleva su nombre (en las
    fichas viejas está escrita entre los rasgos y WAI no la tenía en cuenta tan atrás)."""
    nombres = {bare(t) for t in [*split(str(entry.get("identidad") or "")), *identidad(entry)]}
    personajes, series = nombres_danbooru()
    suyo = set(re.findall(r"\w+", bare(str(entry.get("nombre", ""))).split("(")[0]))
    for parte in split(f"{entry.get('positivo', '')}, {entry.get('danbooru', '')}"):
        palabras = set(re.findall(r"\w+", bare(parte).split("(")[0]))
        if palabras and (palabras == suyo or len(palabras) > 1 and palabras <= suyo):
            nombres.add(bare(parte))
        elif bare(parte) in personajes or bare(parte) in series:
            nombres.add(bare(parte))
    return nombres


def color_de_pelo(positive, negative, pedidas=()):
    """(positivo, negativo) con el pelo a salvo: WAI le contagia el color de una cinta o un cinturón (Yuki, rubia, salía con el
    pelo rosa). El color del pelo va reforzado y los otros colores de la ficha, como pelo, al negativo."""
    partes = split(positive)
    claves = [bare(p) for p in partes]
    pelo = {m[1].split()[-1] for t in claves if (m := re.fullmatch(rf"{COLOR} (hair|inner hair|hair tips|streaks|bangs)", t))}
    if not pelo or pelo & {"multicolored"}:
        return positive, negative
    otros = {m[1] for t in claves if (m := re.match(r"(?:light |dark )?(pink|red|blue|green|purple|orange|yellow|aqua|brown) (?!hair$|eyes?$)", t))}
    cerca = {"blonde": {"yellow"}, "orange": {"red", "brown"}, "red": {"orange", "pink"}, "pink": {"red"}, "purple": {"blue"},
             "blue": {"aqua"}, "aqua": {"blue", "green"}, "green": {"aqua"}, "brown": {"orange", "red"}}
    otros -= pelo | set().union(*(cerca.get(c, set()) for c in pelo))
    partes = [f"({p}:1.3)" if re.fullmatch(rf"{COLOR} hair", t) and "(" not in p and otros else p for p, t in zip(partes, claves)]
    ya = {bare(p) for p in split(negative)} | {bare(p) for p in pedidas} | set(claves)
    return ", ".join(partes), ", ".join([*split(negative), *(f"{c} hair" for c in sorted(otros) if f"{c} hair" not in ya)])


ADORNO = re.compile(rf"^{COLOR} hair (ribbon|bow|tie|flower|bobbles|scrunchie|ornament|clip|band|bell)s?$")


def separar_adorno(parte):
    """«pink hair ribbon» → «pink ribbon», «hair ribbon»: WAI lee «pink hair» y tiñe el pelo."""
    m = ADORNO.match(bare(parte))
    if not m:
        return [parte]
    peso = re.search(r":([\d.]+)\)$", parte.strip())
    nuevas = [f"{m[1]} {m[2]}", f"hair {m[2]}"]
    return [f"({t}:{peso[1]})" for t in nuevas] if peso else nuevas


def ordenar(positive, negative, entry, escena=(), a_mano=()):
    """(positivo, negativo) en el orden que sigue WAI. escena y a_mano: las etiquetas pedidas, en la forma de «bare»."""
    pedidas = {bare(nueva) for t in [*escena, *a_mano] for nueva in separar_adorno(str(t))}
    nombres = nombres_de(entry)
    grupos = {n: [] for n in ("persona", "nombre", "principal", "escena", "resto", "estilo")}
    for parte in dict.fromkeys(nueva for vieja in split(positive) for nueva in separar_adorno(vieja)):
        t = bare(parte)
        if t in pedidas and t not in PERSONA:
            m = re.fullmatch(r"\((.+):([\d.]+)\)", parte.strip())
            peso = max(float(m[2]), ESCENA_PESO) if m else ESCENA_PESO
            grupos["escena"].append(f"({m[1] if m else parte.strip()}:{peso})" if m or "(" not in parte else parte)
        elif t in PERSONA:
            grupos["persona"].append(parte)
        elif t in nombres:
            grupos["nombre"].append(parte)
        elif t in ESTILO:
            grupos["estilo"].append(parte)
        elif len(re.sub(r"[()]", " ", t).split()) > 4:   # frase escrita para Anima, que lee inglés: WAI toma palabras sueltas
            continue
        elif PRINCIPAL.match(t) and len(grupos["principal"]) < PRINCIPALES:
            grupos["principal"].append(parte)
        else:
            grupos["resto"].append(parte)
    negative = ", ".join(dict.fromkeys(_con_tope(parte, NEGATIVO_TOPE) for parte in split(negative)))
    return color_de_pelo(", ".join(parte for grupo in grupos.values() for parte in grupo), negative, pedidas)


_disparador = {}


def _trigger(path):
    """El trigger_word de una LoRA, leído una sola vez por versión del archivo."""
    try:
        marca = path.stat().st_mtime_ns
    except OSError:
        return ""
    if _disparador.get(str(path), (None,))[0] != marca:
        _disparador[str(path)] = (marca, str(header(path).get("trigger_word") or ""))
    return _disparador[str(path)][1]


def armar(entry, folder=None):
    """Las etiquetas de la sección «WAI / Illustrious» de la ficha: personaje, serie, identidad y ropa."""
    usadas = [item["nombre"] for item in entry.get("loras") or [] if isinstance(item, dict) and item.get("nombre")
              and family_of(folder, item["nombre"]) == "checkpoint"]
    texto = ", ".join(part.strip(" ,") for part in (str(entry.get("positivo", "")), str(entry.get("ropa", "")))
                      if part.strip(" ,"))
    texto = adaptar(texto, "", [entry], folder, usadas)[0]
    partes = [part for part in split(texto) if bare(part) not in LITERALES]
    # una LoRA de WAI entrenada acá necesita su disparador aunque la ficha sea de antes y no lo tenga
    tiene = {bare(part) for part in partes}
    propias = [word for archivo in usadas for word in split(_trigger(Path(folder) / archivo)) if bare(word) not in tiene] if folder else []
    lugar = next((i + 1 for i, part in enumerate(partes) if bare(part) in CUENTA), 0)
    partes[lugar:lugar] = propias[:2]
    return ", ".join(_ajustado(partes, entry.get("illustrious_ajuste") or {}))
