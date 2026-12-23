"""Gemini ayuda al refinador de Crear (pedido del 23-12-2026).

Trabaja a la par del refinador propio, no en su lugar: mientras el diccionario y Danbooru arman el prompt, Gemini lee la
misma idea. De lo que contesta entra solo lo que Danbooru confirma como etiqueta, y la ficha elegida no se toca salvo que
la idea lo pida con palabras (eso lo resuelve puente/a_mano). Si no contesta a tiempo queda el prompt propio.
Solo al tocar «Refinar idea»: generar nunca espera a Gemini.
"""
import re
import time

from puente import gemini
from puente.a_mano import RASGOS, lugar
from puente.danbooru import AGE_ANCHORS, DanbooruError, lookup, to_tag
from puente.etiquetas import split
from puente.gemini_pulido import NO_MANDAR

ESPERA = 12          # segundos que se lo espera como mucho: el 23-12-2026, saturado, ni 25 alcanzaban
TOPE = 60            # si contesta más tarde, queda guardado para la próxima vez que se refine la misma idea
MINIMO = 100         # publicaciones en Danbooru: menos es un invento o una rareza que el modelo no conoce
MAXIMO = 14          # etiquetas nuevas: con más, el prompt pierde lo importante
POR_DIA = 20         # con el servicio de Kizuna, que comparte los pedidos con el entrenador
PAUSA_SIN_SERVICIO = 6 * 3600
_memoria, _estado = {}, {"hasta": 0.0, "dia": "", "cuenta": 0}

PEDIDO = """Pasá a etiquetas de Danbooru esta idea para dibujar una imagen de anime: «{idea}»
{ficha}
Respondé SOLO un objeto JSON con estas claves:
- "escena": etiquetas de Danbooru, en inglés, de lo que la idea dice o necesita para entenderse: acción, pose, gesto, objetos,
  lugar, hora, clima, luz y encuadre. De la más importante a la menos. Máximo 12.
- "aspecto": etiquetas de pelo, ojos, cuerpo o ropa SOLO si la idea las nombra con palabras. Si no nombra ninguna, [].
- "frase": una oración en inglés, de 25 palabras como mucho, que cuente la escena sin describir el aspecto del personaje.
No agregues personajes, ropa ni rasgos que la idea no nombra. No escribas nombres propios, calidad ni estilo."""


def se_puede():
    return gemini.activo() and time.time() >= _estado["hasta"]


def _contar():
    """False si hoy ya se usaron los pedidos que le tocan con el servicio compartido."""
    if gemini.clave():
        return True
    dia = time.strftime("%Y-%m-%d")
    if _estado["dia"] != dia:
        _estado.update(dia=dia, cuenta=0)
    _estado["cuenta"] += 1
    return _estado["cuenta"] <= POR_DIA


def preguntar(idea, ficha=""):
    """{'escena', 'aspecto', 'frase'} o None. Nunca lanza."""
    idea = " ".join(str(idea or "").split())[:600]
    if len(idea) < 4 or not se_puede() or NO_MANDAR.search(idea.replace("_", " ")):
        return None
    clave = (idea.lower(), to_tag((split(ficha) or [""])[0]))
    if clave in _memoria:
        return _memoria[clave]
    if not _contar():
        return None
    suyas = ", ".join(t for t in split(ficha) if not NO_MANDAR.search(t.replace("_", " ")))[:700]
    texto = PEDIDO.format(idea=idea.replace("«", "").replace("»", ""), ficha=(
        f"El personaje ya está elegido y se ve así (no lo repitas): {suyas}" if suyas else "Si nombra a un personaje, ignoralo."))
    cuerpo = {"contents": [{"role": "user", "parts": [{"text": texto}]}],
              "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}}
    try:
        hallado = gemini._json_de(gemini._texto(gemini._pedir(cuerpo, gemini.clave(), TOPE)))
    except gemini.GeminiError as error:
        # el servicio que todavía no atiende este pedido, o sin cupo: no se insiste con cada idea. No toca al entrenador
        if not gemini.clave() or getattr(error, "codigo", 0) == 429:
            _estado["hasta"] = time.time() + PAUSA_SIN_SERVICIO
        return None
    except Exception:  # noqa: BLE001 — la ayuda es opcional
        return None
    if not isinstance(hallado, dict):
        return None
    lista = lambda c, n: [to_tag(t) for t in gemini._lista(hallado.get(c), n) if len(t) <= 60]  # noqa: E731
    frase = " ".join(str(hallado.get("frase") or "").split())
    if len(frase.split()) > 40 or not frase.isascii():
        frase = ""
    salida = {"escena": lista("escena", 14), "aspecto": lista("aspecto", 8), "frase": frase}
    if len(_memoria) > 200:
        _memoria.clear()
    _memoria[clave] = salida
    return salida


# Un rasgo de la ficha solo cambia si la idea lo nombra; la palabra de Gemini no alcanza
NOMBRA = {"ojos": re.compile(r"\b(ojos?|mirada|eyes?|eyed)\b", re.I),
          "pelo": re.compile(r"\b(pelo|cabell\w*|melena|peinad\w*|trenz\w*|colet\w*|rodete\w*|flequillo|rubi[ao]|moroch[ao]|"
                             r"peliroj[ao]|pel[ai]da|hair\w*|ponytail|twintails|braids?|blonde|bangs)\b", re.I)}


def nombrado(etiqueta, idea, faltaba):
    """¿La idea habla de eso? La ropa, solo si el refinador propio dejó palabras sin entender."""
    if etiqueta.endswith("_eyes") or etiqueta == "heterochromia":
        return bool(NOMBRA["ojos"].search(idea))
    if lugar(etiqueta):
        return bool(faltaba)
    return bool(NOMBRA["pelo"].search(idea)) if "hair" in etiqueta or RASGOS["peinado"].match(etiqueta) else bool(faltaba)


def validas(hallado, tiene, buscar=lookup, idea="", faltaba=()):
    """Las etiquetas de Gemini que se pueden sumar: existen en Danbooru, son generales y no repiten ni contradicen lo que hay."""
    escena, aspecto = hallado.get("escena") or [], hallado.get("aspecto") or []
    pedidas = list(dict.fromkeys([*aspecto, *escena]))
    if not pedidas:
        return []
    try:
        conocidas = buscar(pedidas)
    except DanbooruError:
        return []
    tiene = {to_tag(t) for t in tiene}
    ocupados = {n for n, g in RASGOS.items() for t in tiene if g.match(t)}
    lugares = {lugar(t) for t in tiene} - {"", "detalle"}
    salida = []
    for t in pedidas:
        categoria, cuantas = conocidas.get(t, (None, 0))
        if categoria != 0 or cuantas < MINIMO or t in tiene or t in AGE_ANCHORS or re.fullmatch(r"\d\+?(girl|boy|other)s?|solo", t):
            continue
        grupo = next((n for n, g in RASGOS.items() if g.match(t)), "")
        de_aspecto = bool(lugar(t)) or grupo and grupo != "expresión" or re.search(r"_(hair|eyes|breasts)$", t)
        if de_aspecto and (t not in aspecto or not nombrado(t, idea, faltaba)):
            continue   # ropa o rasgos que nadie pidió
        # lo que el refinador propio ya resolvió (o eligió la idea) no se cambia: una expresión, una prenda por lugar
        if grupo in ocupados or lugar(t) in lugares:
            continue
        if any(t in x.split("_") or x in t.split("_") for x in tiene if "_" in x or "_" in t) and t.count("_") == 0:
            continue   # «cup» con «holding_cup»
        salida.append(t)
        if grupo:
            ocupados.add(grupo)
    return salida[:MAXIMO]


def sumar(resultado, hallado, elegido="", familia="anima", buscar=lookup, idea=""):
    """El resultado del refinador con lo de Gemini. Las etiquetas del personaje elegido no cuentan como pedidas a mano."""
    suyas = {to_tag(t) for t in split(elegido)}
    partes = split(resultado["positivo"])
    propias = [t for t in partes if to_tag(t) not in suyas]
    nuevas = validas(hallado, propias, buscar, idea, resultado.get("sin_traducir") or ())
    nuevas = [t for t in nuevas if t not in suyas]
    frase = hallado.get("frase") or ""
    if familia == "anima" and frase and (nuevas or resultado.get("sin_traducir")):
        # una sola oración: la de Gemini reemplaza a la traducción literal
        partes = [t for t in partes if not (t.strip().endswith(".") and len(t.split()) > 3)]
        cierre = [frase.rstrip(".").replace(",", "") + "."]
    else:
        cierre = []
    if not nuevas and not cierre:
        return resultado
    aviso = "Gemini sumó: " + ", ".join(t.replace("_", " ") for t in nuevas) if nuevas else "Gemini mejoró la frase de la escena."
    return {**resultado, "aviso": aviso, "positivo": ", ".join([*partes, *(t.replace("_", " ") for t in nuevas), *cierre]),
            "sin_traducir": [] if nuevas and frase else resultado.get("sin_traducir") or [],
            "entendido": [*resultado.get("entendido", []), {"texto": "Gemini", "etiquetas": ", ".join(t.replace("_", " ") for t in nuevas)}],
            "web": sorted({*resultado.get("web", []), "Gemini"})}


def refinar(texto, familia, fichas, elegido, web=True):
    """refine() con Gemini a la par: ninguno espera al otro para empezar."""
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as Tarde
    from puente.refinador import refine
    if not web or not se_puede():
        return refine(texto, familia, fichas, elegido, web=web)
    grupo = ThreadPoolExecutor(1)
    try:
        inicio, pedido = time.time(), grupo.submit(preguntar, texto, elegido)
        resultado = refine(texto, familia, fichas, elegido, web=web)
        try:
            hallado = pedido.result(max(0.5, ESPERA - (time.time() - inicio)))
        except Tarde:
            return {**resultado, "aviso": "Gemini está tardando: volvé a tocar «Refinar idea» en un rato para sumar su ayuda."}
        return sumar(resultado, hallado, elegido, familia, idea=texto) if hallado else resultado
    finally:
        grupo.shutdown(wait=False)
