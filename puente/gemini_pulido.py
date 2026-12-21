"""Gemini pule los detalles de lo que se genera, sin frenar la generación.

Pedido del 18-12-2026 («que Gemini ayude en la generación, para pulir detalles, pero que no la haga más lenta, y aunque
el autocontrol no esté activo»). La imagen se muestra apenas sale; después, en otro hilo, Gemini la compara con el
diseño del personaje y dice qué etiquetas de su ficha salieron mal. Las que se repiten van con más peso desde la
próxima imagen. Antes de generar solo se lee un archivo: nunca se espera a Gemini.

Manda a Google una imagen por tanda y hasta tres referencias del personaje, solo con «Pulir con Gemini» prendido (viene
apagado). Lo que tenga desnudez o ropa interior no se manda. La ficha no se toca: solo cambia el peso en el prompt.
"""
import hashlib
import json
import re
import threading
import time
from collections import Counter
from pathlib import Path

from puente import gemini
from puente.autocontrol import NO_CONTROLAR, _etiquetas, reforzar

ARCHIVO = "gemini_pulido.json"
RECUERDA = 6        # últimas revisiones por ficha
REPETIDA = 2        # veces que tiene que fallar una etiqueta para reforzarla
MAXIMO = 3          # etiquetas reforzadas a la vez: con más, el prompt pierde la escena
EXTRA = 0.15
PAUSA = 60          # segundos entre revisiones
POR_DIA = 15        # con el servicio de Kizuna (40 por día y conexión, que comparte con el entrenador)
POR_DIA_CLAVE = 60
NO_MANDAR = re.compile(r"\b(nude|naked|topless|bottomless|nipples?|areola|pussy|penis|anus|sex|cum|nsfw|explicit|questionable|"
                       r"sensitive|panties|underwear|lingerie|bra|see[ _-]through|undress\w*|no[ _](bra|panties)|ass|"
                       r"cameltoe|bondage|hentai|ecchi|swimsuit|bikini|micro\w*)\b", re.IGNORECASE)
# Lo que «sobra» tiene que ser del personaje: en la primera prueba Gemini marcó «house», del fondo
DEL_PERSONAJE = re.compile(r"(hair|eyes|ears|tail|horns?|wings|halo|fang|bangs|ahoge|braids?|twintails|ponytail|bun|hat|cap|hood|crown|"
                           r"tiara|hairband|headband|headdress|headwear|hairclip|hair_ornament|glasses|eyewear|eyepatch|mask|earrings?|"
                           r"necklace|choker|bracelet|jewelry|bow|bowtie|ribbon|necktie|scarf|collar|dress|shirt|skirt|jacket|coat|"
                           r"vest|sweater|cardigan|apron|shorts|pants|kimono|cape|gloves|sleeves|cuffs|armband|belt|corset|socks|"
                           r"thighhighs|kneehighs|pantyhose|garter|footwear|shoes|boots|loafers|janes|heels|sandals|sneakers|tattoo|mole)$")
_cerrojo = threading.Lock()
_ultima = {"hora": 0.0, "dia": "", "cuenta": 0}

PEDIDO = """Las primeras {n} imágenes son la referencia del personaje «{nombre}». La ÚLTIMA se acaba de generar con estas
etiquetas de su ficha: {etiquetas}

Compará solo el diseño del personaje, no la pose, la expresión, el fondo, el encuadre ni el estilo. Respondé SOLO un
objeto JSON: {{"mal": [], "sobran": []}}
- "mal": de ESAS etiquetas, copiadas igual, las que en la última imagen faltan o salieron con otra forma o color, de la
  más notoria a la menos. Máximo 5. Si la parte del cuerpo donde iría quedó fuera de cuadro o tapada, no la pongas.
- "sobran": etiquetas de Danbooru de lo que la última tiene y el personaje no. Máximo 3.
Si está bien, dejá las listas vacías."""


def _ruta(carpeta):
    return Path(carpeta) / ARCHIVO


def _leer(carpeta):
    try:
        datos = json.loads(_ruta(carpeta).read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def firma(ficha):
    """Cambia al corregir la ficha o reentrenar su LoRA (otra fuerza o archivo): lo aprendido antes ya no vale."""
    partes = [ficha.get("positivo"), ficha.get("ropa"), ficha.get("loras")]
    return hashlib.sha1(json.dumps(partes, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]


def _clave(ficha, familia="anima"):
    """Lo aprendido con WAI va aparte («id@wai»): lo que ese modelo dibuja mal no es lo que Anima dibuja mal."""
    return str(ficha.get("id") or ficha.get("nombre")) + ("@wai" if familia == "checkpoint" else "")


def aprendido(carpeta, ficha, familia="anima"):
    """(etiquetas a reforzar, etiquetas para el negativo) que las últimas revisiones repiten."""
    try:
        datos = _leer(carpeta).get(_clave(ficha, familia)) or {}
        if datos.get("firma") != firma(ficha):
            return [], []
        cuentas = [Counter(t for r in datos["revisiones"] for t in r.get(campo, ())) for campo in ("mal", "sobran")]
        necesarias = max(REPETIDA, len(datos["revisiones"]) / 2)
        return tuple([t for t, n in cuenta.most_common() if n >= necesarias][:MAXIMO] for cuenta in cuentas)
    except (KeyError, TypeError, AttributeError):
        return [], []


def aplicar(positivo, negativo, mal, sobran, ya=()):
    """Sube el peso de lo que sale mal, solo si esta imagen lo pide (con otro traje, su ropa no vuelve a entrar)."""
    pedidas = set(_etiquetas(positivo))
    for etiqueta in mal:
        if etiqueta in pedidas and etiqueta not in ya:
            positivo = reforzar(positivo, etiqueta, EXTRA)
    nuevas = [t.replace("_", " ") for t in sobran if t not in pedidas and t not in _etiquetas(negativo)]
    return positivo, ", ".join(x for x in [negativo.strip().rstrip(","), *nuevas] if x)


def referencias(carpeta, ficha):
    """Hasta tres: el diseño del dataset, las hojas del personaje y, si no hay otra, su retrato."""
    from puente.gemini_vision import fieles
    nombre = str(ficha.get("nombre") or "").strip()
    dataset = Path(carpeta) / "datasets" / nombre
    if not nombre or dataset.parent != Path(carpeta) / "datasets":
        return []
    fotos = fieles(dataset, 3) if dataset.is_dir() else []
    if len(fotos) < 3 and (dataset / "hojas").is_dir():
        fotos += sorted(p for p in (dataset / "hojas").iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))
    retrato = Path(carpeta) / "retratos" / Path(str(ficha.get("retrato") or "-")).name
    return fotos[:3] or ([retrato] if retrato.is_file() else [])


def preparar(ficha, positivo, familia="anima"):
    """Lo que hace falta para revisar la imagen al terminar, o None si esta no se manda."""
    if not gemini.pule() or NO_MANDAR.search(re.sub(r"[_-]", " ", positivo)):
        return None
    pedidas = set(_etiquetas(positivo))
    propias = [t for t in dict.fromkeys(_etiquetas(f"{ficha.get('positivo', '')}, {ficha.get('ropa', '')}"))
               if t in pedidas and not NO_CONTROLAR.search(t) and t not in ("solo", "adult", "anime_coloring", "anime_screencap")]
    return {"ficha": ficha, "etiquetas": propias[:60], "pedidas": sorted(pedidas), "familia": familia} if propias else None


def revisar(carpeta, imagen, datos):
    """Compara la imagen y guarda lo que falló. Devuelve la revisión, o None si no se pudo."""
    from puente.gemini_vision import _parte, clave, validas
    ficha = datos["ficha"]
    fotos = referencias(carpeta, ficha)
    if not fotos or not Path(imagen).is_file():
        return None
    visto = gemini.ver(PEDIDO.format(n=len(fotos), nombre=ficha.get("nombre", ""), etiquetas=", ".join(datos["etiquetas"])),
                       [_parte(p) for p in [*fotos, imagen]])
    lista = lambda campo: [clave(t) for t in visto.get(campo) if t] if isinstance(visto.get(campo), list) else []  # noqa: E731
    propias = set(datos["etiquetas"])
    mal = [t for t in dict.fromkeys(lista("mal")) if t in propias][:5]
    sobran = [t for t in dict.fromkeys(lista("sobran")) if t not in datos["pedidas"] and DEL_PERSONAJE.search(t)
              and not NO_CONTROLAR.search(t)][:3]
    sobran = [t for t in sobran if t in validas([sobran])] if sobran else []
    revision = {"mal": mal, "sobran": sobran}
    with _cerrojo:
        todo = _leer(carpeta)
        identidad, actual = _clave(ficha, datos.get("familia")), firma(ficha)
        previa = todo.get(identidad) or {}
        viejas = previa.get("revisiones") or [] if previa.get("firma") == actual else []
        todo[identidad] = {"nombre": ficha.get("nombre", ""), "firma": actual, "revisiones": [*viejas, revision][-RECUERDA:]}
        temporal = _ruta(carpeta).with_suffix(".tmp")
        temporal.write_text(json.dumps(todo, ensure_ascii=False, indent=1), encoding="utf-8")
        temporal.replace(_ruta(carpeta))
    return revision


def lanzar(carpeta, imagen, datos):
    """En otro hilo y a lo sumo una por minuto: la generación sigue como si esto no existiera."""
    hoy, ahora = time.strftime("%Y-%m-%d"), time.time()
    with _cerrojo:
        if _ultima["dia"] != hoy:
            _ultima.update(dia=hoy, cuenta=0)
        if ahora - _ultima["hora"] < PAUSA or _ultima["cuenta"] >= (POR_DIA_CLAVE if gemini.clave() else POR_DIA):
            return None
        _ultima.update(hora=ahora, cuenta=_ultima["cuenta"] + 1)

    def trabajo():
        try:
            revisar(carpeta, imagen, datos)
        except Exception:  # noqa: BLE001 — sin cupo, sin internet, imagen borrada: no cambia nada
            pass
    hilo = threading.Thread(target=trabajo, name="gemini-pulido", daemon=True)
    hilo.start()
    return hilo
