"""Las fichas con un modelo Illustrious (WAI, NoobAI…), que no usa las LoRA de Anima.

Con esa familia el prompt de la ficha es «positivo + ropa»: trae el disparador de la LoRA de Anima («itsukakotori»), que
el modelo no conoce, y le falta la etiqueta de Danbooru del personaje («itsuka kotori, date a live»), que sí conoce y
solo estaba en el campo Danbooru. Acá, al generar, entra la etiqueta y sale el disparador de la LoRA que no se usa.
"""
from pathlib import Path

from puente.anticlon import bare
from puente.escena import split
from puente.loras import family_of, header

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
