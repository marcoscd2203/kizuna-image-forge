"""Diseño, estilo y paleta del anime en las fichas: lo que se corrigió a mano en Horikita Suzune (12-12-2026),
pasado a regla para toda la biblioteca y para cada ficha que crea el entrenador.

- Estilo: si el personaje sale en un anime (AniList: TV, película u OVA), el positivo arranca con
  «anime_coloring, (anime_screencap:0.8)»; sin eso Anima lo dibuja con el coloreado del fan art.
- Diseño: las imágenes del anime en Danbooru (o, si no hay, el arte oficial sin las ilustraciones de la novela)
  mandan sobre la ficha en las medias (Horikita tenía kneehighs y prohibía thighhighs), en los ojos en degradé y en
  el color de las prendas (chaqueta, pollera, moño, calzado).
- Paleta: lo que el entrenador midió en la muestra contra las referencias (entrenador/entrenar_lora.paleta_ropa)
  llega como {"reforzar": [...], "negar": [...]}: el color del diseño con peso y el que salió, al negativo de ropa.

El color de ojos no se cambia solo (el arte oficial mezcla medios): se anota en las notas para revisarlo.
Cada ficha se revisa una vez por versión de las reglas (registro compartido con puente/mejorar_fichas).
"""
import json
import re
import shutil
import time
from collections import Counter
from pathlib import Path

VERSION = 1
CLAVE = "diseno-{}"
ESTILO = ("anime_coloring", "(anime_screencap:0.8)")
FORMATOS_ANIME = {"TV", "TV_SHORT", "MOVIE", "OVA"}
MINIMO_POSTS = 3
DOMINANTE = 0.3      # parte de las referencias que tiene que mostrarlo para que mande sobre la ficha
RARO = 0.1           # lo de la ficha que las referencias casi no muestran
PESO = 1.2
MEDIAS = ("thighhighs", "kneehighs", "socks", "pantyhose")
PRENDAS = ("jacket", "blazer", "skirt", "bow", "bowtie", "ribbon", "neckerchief", "necktie", "footwear", "shirt",
           "dress", "vest", "cardigan", "coat", "sailor_collar")
COLOR = (r"(?:black|white|red|blue|green|yellow|orange|pink|purple|brown|grey|gray|aqua|navy|beige|"
         r"light_blue|dark_blue|light_brown|dark_red)")
PRENDA = re.compile(rf"^({COLOR})_({'|'.join(PRENDAS)})$")
MEDIA = re.compile(rf"^(?:({COLOR})_)?({'|'.join(MEDIAS)})$")
OJOS = re.compile(rf"^({COLOR}|violet|amber|golden)_eyes$")
_ULTIMA = [0.0]
_ULTIMA_ANILIST = [0.0]
OJOS_CLARO = 0.6     # color de ojos en las referencias que alcanza para corregir la ficha sola
CAPTURAS_ANIME = 3    # capturas del anime en Danbooru que alcanzan para decir que sale de un anime
PAUSA_ANILIST = 2.5    # AniList admite unas 30 consultas por minuto cuando está cargado


def partes(texto):
    return [p.strip() for p in str(texto or "").split(",") if p.strip()]


def tag(parte):
    return re.sub(r"^\(+|:[\d.]+\)+$|\)+$", "", parte.strip()).strip().lower().replace(" ", "_")


def _estilo_de(texto):
    """Cómo escribe la ficha: con guiones bajos o con espacios."""
    con_espacios = sum(" " in re.sub(r"^\(+|:[\d.]+\)+$", "", p.strip()) for p in partes(texto))
    con_guiones = sum("_" in p for p in partes(texto))
    if not partes(texto) or con_guiones >= con_espacios:
        return lambda t: t
    return lambda t: t.replace("_", " ")


def _pausa_anilist():
    espera = PAUSA_ANILIST - (time.monotonic() - _ULTIMA_ANILIST[0])
    if espera > 0:
        time.sleep(espera)
    _ULTIMA_ANILIST[0] = time.monotonic()


def _pausa():
    """Danbooru corta con 429 si se le pide seguido: una consulta por segundo como mucho."""
    espera = 1.1 - (time.monotonic() - _ULTIMA[0])
    if espera > 0:
        time.sleep(espera)
    _ULTIMA[0] = time.monotonic()


# Consultas ----------------------------------------------------------------------------------------------------------
def es_de_anime(nombre):
    """True si el personaje sale en un anime (lo más popular de AniList), False si no, None sin conexión."""
    from puente.medidas import ERRORES, NAVEGADOR, _pedir
    consulta = ("query($q:String){Character(search:$q){media(perPage:4,sort:POPULARITY_DESC){nodes{format}}}}")
    from urllib.error import HTTPError
    datos = None
    for intento in range(2):
        _pausa_anilist()
        try:
            datos = json.loads(_pedir("https://graphql.anilist.co", {"query": consulta, "variables": {"q": nombre}},
                                      agente=NAVEGADOR))
            break
        except HTTPError as error:
            if error.code == 404:          # AniList no conoce al personaje
                return False
            if error.code == 429 and not intento:   # límite de consultas: esperar lo que pide y reintentar
                try:
                    espera = int(error.headers.get("Retry-After") or 60)
                except (TypeError, ValueError):
                    espera = 60
                time.sleep(min(max(espera, 5), 90))
                continue
            return None
        except ERRORES:
            return None
        except Exception:  # noqa: BLE001 — respuesta rara: como si no lo conociera
            return False
    if datos is None:
        return None
    personaje = ((datos or {}).get("data") or {}).get("Character") or {}
    formatos = {(n or {}).get("format") for n in ((personaje.get("media") or {}).get("nodes") or [])}
    return bool(formatos & FORMATOS_ANIME)


def nombres_para_buscar(entry, personaje=""):
    """Cómo buscarlo en AniList: el nombre de la ficha sin aclaraciones («Rem (Re:Zero)» → «Rem», «Hatsune Miku V6»
    → «Hatsune Miku») y el de Danbooru, que suele usar la grafía del anime («souryuu asuka langley»)."""
    nombres = []
    nombre = re.sub(r"\s*\(.*?\)\s*", " ", str(entry.get("nombre") or "")).strip()
    if nombre:
        nombres.append(nombre)
        palabras = nombre.split()
        if len(palabras) > 2:            # variantes: «Hatsune Miku Lucky Orb Miku», «Yatogami Tohka2»
            nombres.append(" ".join(palabras[:2]))
    nombres.append(re.sub(r"\d+$", "", nombre).strip())
    if personaje:
        nombres.append(re.sub(r"_\(.*?\)$", "", personaje).replace("_", " ").strip())
    largas = str.maketrans({"ā": "aa", "ī": "ii", "ū": "uu", "ē": "ei", "ō": "ou",
                            "Ā": "Aa", "Ī": "Ii", "Ū": "Uu", "Ē": "Ei", "Ō": "Ou"})
    for n in list(nombres):          # AniList: nombre de pila primero y vocales largas escritas («Asuna Yuuki»)
        n = re.sub(r"\s+(SAO|SV\d*|V\d+)$", "", n.translate(largas))
        palabras = n.split()
        largo = [re.sub(r"oh$", "ou", w) if len(w) > 3 else (w + "u" if re.fullmatch(r"\w{1,3}o", w) else w)
                 for w in palabras]        # «Gotoh» → «Gotou», «Ryo» → «Ryou»
        for variante in ([palabras, largo] if largo != palabras else [palabras]):
            nombres.append(" ".join(variante))
            if len(variante) == 2:
                nombres.append(f"{variante[1]} {variante[0]}")
    vistos = []
    for n in nombres:
        if n and n.lower() not in {v.lower() for v in vistos}:
            vistos.append(n)
    return vistos


def referencias(personaje, serie=""):
    """(cantidad, Counter de etiquetas) de las imágenes del diseño original en Danbooru, del anime de donde viene el
    personaje (no de otra obra donde aparece: crossovers, juegos, otra temporada con otro estudio): con la serie de
    la ficha, solo las imágenes de esa serie. Las del anime si hay al menos MINIMO_POSTS, si no el arte oficial que
    no es de la novela ni del manga. (0, Counter()) sin datos."""
    from puente import imagenes_web as web
    posts, respondio = [], False
    for extra in ("anime_screencap", "official_art", "anime_coloring"):
        _pausa()
        try:
            posts += web._get("/posts.json", {"tags": f"{personaje} {extra} -rating:e", "limit": 100}) or []
            respondio = True
        except Exception:  # noqa: BLE001 — sin conexión o con límite: sin referencias
            continue
    if not respondio:
        raise ConnectionError("Danbooru no respondió")
    from puente.refinador import same_character
    mismos = same_character(personaje)   # una versión (yuki_miku_(2027)) trae también hatsune_miku: no es otra persona
    vistos, unicos = set(), []
    for post in posts:
        if post.get("id") not in vistos and set(post.get("tag_string_character", "").split()) <= mismos:
            vistos.add(post.get("id"))
            unicos.append(post)
    if serie:
        de_serie = [p for p in unicos if serie in p.get("tag_string_copyright", "").split()]
        unicos = de_serie if len(de_serie) >= MINIMO_POSTS else unicos
    anime = [p for p in unicos if web.tier(p) == 0]
    fuente = anime if len(anime) >= MINIMO_POSTS else [p for p in unicos if web.tier(p) <= 1]
    if len(fuente) < MINIMO_POSTS:
        return 0, Counter()
    return len(fuente), Counter(t for p in fuente for t in web.post_tags(p))


# Reglas -------------------------------------------------------------------------------------------------------------
def _quitar(texto, fuera):
    return ", ".join(p for p in partes(texto) if tag(p) not in fuera)


def _sumar(texto, nuevas, despues_de=None):
    """Suma las etiquetas que faltan, al lado de «despues_de» si está; con el estilo de escritura del texto."""
    lista, tiene = partes(texto), {tag(p) for p in partes(texto)}
    escribir = _estilo_de(texto)
    nuevas = [escribir(n) for n in nuevas if tag(n) not in tiene]
    if not nuevas:
        return texto
    donde = next((i + 1 for i, p in enumerate(lista) if despues_de and tag(p) == despues_de), len(lista))
    return ", ".join(lista[:donde] + nuevas + lista[donde:])


def _con_peso(etiqueta):
    return f"({etiqueta}:{PESO})"


def con_estilo(entry):
    """El positivo y el Danbooru con el estilo del anime al principio (después de personaje y serie en Danbooru)."""
    entry = dict(entry)
    if {tag(p) for p in partes(entry.get("positivo"))} & {"anime_coloring"}:
        return entry, []
    escribir = _estilo_de(entry.get("positivo"))
    entry["positivo"] = ", ".join([escribir(t) for t in ESTILO] + partes(entry.get("positivo")))
    if str(entry.get("danbooru") or "").strip():
        lista = partes(entry["danbooru"])
        donde = next((i for i, p in enumerate(lista) if tag(p) in {"1girl", "1boy", "adult", "solo"}), min(2, len(lista)))
        entry["danbooru"] = ", ".join(lista[:donde] + [t.replace("_", " ") for t in ESTILO] + lista[donde:])
    return entry, ["estilo del anime: " + ", ".join(ESTILO)]


def _cambiar(entry, campo_fuera, fuera, campo_dentro, dentro, despues_de=None):
    """Saca «fuera» de los campos de la ficha (y del Danbooru) y suma «dentro» en «campo_dentro»."""
    fuera_set = {tag(t) for t in fuera}
    for campo in ("positivo", "ropa", "danbooru", campo_fuera):
        if campo and fuera_set:
            entry[campo] = _quitar(entry.get(campo), fuera_set)
    dentro_set = {tag(t) for t in dentro}
    for campo in ("negativo", "ropa_negativo"):
        entry[campo] = _quitar(entry.get(campo), dentro_set)
    entry[campo_dentro] = _sumar(entry.get(campo_dentro), dentro, despues_de)
    if str(entry.get("danbooru") or "").strip():
        entry["danbooru"] = _sumar(entry["danbooru"], [t.replace("_", " ") for t in dentro], despues_de)
    return entry


# Colores que un mismo iris mezcla: los ojos de Pekora son rojos arriba y dorados abajo, y con «orange_eyes» elegido el rojo
# iba al negativo (26-12-2026). El color vecino deja el positivo, pero no se prohíbe.
OJOS_VECINOS = [{"red", "orange"}, {"orange", "yellow"}, {"yellow", "brown"}, {"orange", "brown"}, {"red", "pink"},
                {"pink", "purple"}, {"purple", "violet"}, {"blue", "purple"}, {"blue", "aqua"}, {"aqua", "green"},
                {"yellow", "amber"}, {"orange", "amber"}, {"brown", "amber"}, {"yellow", "golden"}, {"orange", "golden"}]


def con_ojos(entry, nuevos):
    """Cambia el color de ojos de la ficha por «nuevos» [(etiqueta, peso)]: en el lugar del primero que había, en el
    positivo y en el Danbooru; los colores viejos pasan al negativo (salvo los que siguen en «nuevos»)."""
    entry = dict(entry)
    dentro = {t for t, _ in nuevos}
    viejos = set()
    for campo in ("positivo", "danbooru"):
        if not str(entry.get(campo) or "").strip():
            continue
        escribir = _estilo_de(entry[campo]) if campo == "positivo" else (lambda t: t.replace("_", " "))
        lista, salida, puesto = partes(entry[campo]), [], False
        for p in lista:
            t = tag(p)
            if OJOS.match(t) or t in dentro:
                viejos.add(t)
                if not puesto:
                    salida += [escribir(f"({n}:{w})" if w and w != 1 else n) for n, w in nuevos]
                    puesto = True
                continue
            salida.append(p)
        if not puesto:
            donde = next((i + 1 for i, p in enumerate(salida) if tag(p).endswith("_hair")), len(salida))
            salida[donde:donde] = [escribir(f"({n}:{w})" if w and w != 1 else n) for n, w in nuevos]
        entry[campo] = ", ".join(salida)
    entry["negativo"] = _quitar(entry.get("negativo"), dentro)
    color = lambda t: t.removesuffix("_eyes")
    fuera = sorted(v for v in viejos - dentro if not any({color(v), color(d)} in OJOS_VECINOS for d in dentro))
    if fuera:
        entry["negativo"] = _sumar(entry.get("negativo"), [_estilo_de(entry.get("negativo"))(t) for t in fuera])
    return entry


def con_diseno(entry, total, cuenta):
    """Medias, ojos en degradé y colores de prendas según las referencias. (ficha, cambios, avisos)."""
    entry, cambios, avisos = dict(entry), [], []
    if total < MINIMO_POSTS:
        return entry, cambios, avisos
    parte = {t: n / total for t, n in cuenta.items()}
    ficha = {tag(p) for c in ("positivo", "ropa") for p in partes(entry.get(c))}
    prohibido = {tag(p) for c in ("negativo", "ropa_negativo") for p in partes(entry.get(c))}
    # medias: el tipo que muestran las referencias contra el de la ficha
    tipos = {m: parte.get(m, 0) for m in MEDIAS}
    dominante = max(tipos, key=tipos.get)
    de_ficha = {MEDIA.match(t).group(2) for t in ficha if MEDIA.match(t)}
    if tipos[dominante] >= DOMINANTE and de_ficha and dominante not in de_ficha \
            and all(tipos[t] <= RARO for t in de_ficha):
        colores = {t: p for t, p in parte.items() if MEDIA.match(t) and MEDIA.match(t).group(2) == dominante
                   and MEDIA.match(t).group(1)}
        nueva = max(colores, key=colores.get) if colores else dominante
        viejas = sorted(t for t in ficha if MEDIA.match(t))
        entry = _cambiar(entry, None, viejas, "ropa", [_con_peso(nueva), *(["zettai_ryouiki"] if dominante ==
                                                                          "thighhighs" else [])])
        entry["ropa_negativo"] = _sumar(entry.get("ropa_negativo"), [t for t in viejas if t not in {"socks"}]
                                        + [m for m in MEDIAS if m != dominante])
        cambios.append(f"medias del diseño: {nueva} (antes {', '.join(viejas)})")
    elif tipos[dominante] >= DOMINANTE and dominante in prohibido and dominante not in de_ficha:
        entry = _cambiar(entry, None, [], "ropa", [_con_peso(dominante)])
        cambios.append(f"medias del diseño: {dominante} (estaba prohibido)")
    # ojos en degradé
    if parte.get("gradient_eyes", 0) >= DOMINANTE / 2 and "gradient_eyes" not in ficha:
        ojo = next((tag(p) for p in partes(entry.get("positivo")) if OJOS.match(tag(p))), None)
        entry["positivo"] = _sumar(entry.get("positivo"), ["(gradient_eyes:1.1)"], ojo)
        if str(entry.get("danbooru") or "").strip():
            entry["danbooru"] = _sumar(entry["danbooru"], ["(gradient eyes:1.1)"], ojo)
        cambios.append("ojos en degradé (gradient_eyes)")
    # color de las prendas: el de la ficha que las referencias no muestran contra el que sí
    for t in sorted(ficha):
        m = PRENDA.match(t)
        if not m or parte.get(t, 0) > RARO / 2:
            continue
        otras = {x: p for x, p in parte.items() if PRENDA.match(x) and PRENDA.match(x).group(2) == m.group(2)}
        if not otras:
            continue
        mejor = max(otras, key=otras.get)
        if otras[mejor] >= DOMINANTE + 0.1 and mejor not in ficha:
            entry = _cambiar(entry, None, [t], "ropa", [_con_peso(mejor)])
            entry["ropa_negativo"] = _sumar(entry.get("ropa_negativo"), [t])
            cambios.append(f"color del diseño: {mejor} (antes {t})")
    # ojos: con un color claro en las referencias (OJOS_CLARO) y el de la ficha casi ausente, se corrige; si no, aviso
    ojos_ficha = {t for t in ficha if OJOS.match(t)}
    ojos_ref = {t: p for t, p in parte.items() if OJOS.match(t)}
    if ojos_ficha and ojos_ref:
        mejor = max(ojos_ref, key=ojos_ref.get)
        distinto = mejor not in ojos_ficha and all(ojos_ref.get(t, 0) <= RARO for t in ojos_ficha)
        if distinto and ojos_ref[mejor] >= OJOS_CLARO:
            entry = con_ojos(entry, [(mejor, PESO)])
            cambios.append(f"ojos del diseño: {mejor} ({round(ojos_ref[mejor] * 100)} %; antes "
                           f"{', '.join(sorted(ojos_ficha))})")
        elif distinto and ojos_ref[mejor] >= 0.5:
            avisos.append(f"las referencias del diseño tienen {mejor} ({round(ojos_ref[mejor] * 100)} %) y la ficha "
                          f"{', '.join(sorted(ojos_ficha))}: revisar")
    return entry, cambios, avisos


def con_paleta(entry, paleta):
    """Lo que el entrenador midió en la muestra: el color del diseño con peso, el que salió al negativo de ropa."""
    entry, cambios = dict(entry), []
    reforzar = [t for t in (paleta or {}).get("reforzar") or [] if t]
    negar = [t for t in (paleta or {}).get("negar") or [] if t]
    if not reforzar and not negar:
        return entry, cambios
    entry = _cambiar(entry, None, reforzar + negar, "ropa", [_con_peso(t) for t in reforzar])
    entry["ropa_negativo"] = _sumar(entry.get("ropa_negativo"), negar)
    cambios.append("paleta de la muestra: " + ", ".join([f"{t} reforzado" for t in reforzar]
                                                        + [f"{t} al negativo" for t in negar]))
    return entry, cambios


NO_PERSONAJE = {"1girl", "1boy", "adult", "solo", "anime_coloring", "anime_screencap"}


def _par_danbooru(entry):
    """(personaje, serie) del campo Danbooru, que empieza con «personaje, serie, ...»; ("", "") si empieza con otra
    cosa (1girl, el estilo). Si esa primera etiqueta no está en el positivo y otra etiqueta de Danbooru más adelante
    sí (un campo que arrastró otro personaje: «sakuma mayu, idolmaster, mayu (vocaloid), vocaloid»), vale esa: es la
    que se genera. Solo una etiqueta con el nombre de la ficha y aclaración entre paréntesis («mayu_(vocaloid)»)."""
    suya = [p.strip().lower().replace(" ", "_") for p in partes(entry.get("identidad"))]
    if suya:   # la elegida al entrenar: por el nombre solo, a Laila le ponía los ojos violetas de una homónima
        return suya[0], suya[1] if len(suya) > 1 else ""
    lista = [p.strip().lower().replace(" ", "_") for p in partes(entry.get("danbooru"))]
    if not lista or lista[0].startswith("(") or lista[0] in NO_PERSONAJE:
        return "", ""
    positivo = {p.strip().lower().replace(" ", "_") for p in partes(entry.get("positivo"))}
    elegido = 0
    if lista[0] not in positivo:
        palabras = {w for w in re.findall(r"[a-z]{3,}", str(entry.get("nombre") or "").lower())}
        elegido = next((i for i, p in enumerate(lista[1:8], 1) if p in positivo and re.search(r"_\(.+\)$", p)
                        and palabras & set(re.findall(r"[a-z]{3,}", p))), 0)
    serie = lista[elegido + 1] if elegido + 1 < len(lista) else ""
    return lista[elegido], ("" if serie.startswith("(") or serie in NO_PERSONAJE else serie)


def personaje_danbooru(entry):
    """La etiqueta de Danbooru del personaje (ver _par_danbooru), o la que da imagenes_web."""
    personaje = _par_danbooru(entry)[0]
    if personaje:
        return personaje
    try:
        from puente.imagenes_web import character_source
        return (character_source(entry.get("nombre", "")) or ("",))[0]
    except Exception:  # noqa: BLE001
        return ""


def serie_danbooru(entry):
    """La serie de origen: la que sigue al personaje en el campo Danbooru, o la de imagenes_web."""
    personaje, serie = _par_danbooru(entry)
    if personaje:
        return serie
    try:
        from puente.imagenes_web import character_source
        return (character_source(entry.get("nombre", "")) or ("", ""))[1] or ""
    except Exception:  # noqa: BLE001
        return ""


def revisar(entry, paleta=None, red=True):
    """(ficha revisada, [cambios], [avisos]). No toca la ficha recibida. red=False: solo la paleta."""
    entry, cambios, avisos = dict(entry), [], []
    if red:
        personaje = personaje_danbooru(entry)
        total, cuenta = referencias(personaje, serie_danbooru(entry)) if personaje else (0, Counter())
        # De un anime: muchas capturas del anime en Danbooru, o AniList lo pone en una serie de TV, película u OVA
        anime = cuenta.get("anime_screencap", 0) + cuenta.get("anime_screenshot", 0) >= CAPTURAS_ANIME
        for nombre in ([] if anime else nombres_para_buscar(entry, personaje)):
            anime = es_de_anime(nombre)
            if anime is None:
                raise ConnectionError("AniList no respondió")
            if anime:
                break
        if anime:
            entry, hechos = con_estilo(entry)
            cambios += hechos
        if personaje:
            entry, hechos, vistos = con_diseno(entry, total, cuenta)
            cambios += hechos
            avisos += vistos
    entry, hechos = con_paleta(entry, paleta)
    cambios += hechos
    viejas = str(entry.get("notas") or "")
    avisos = [a for a in avisos if a not in viejas]      # un aviso ya anotado no se repite en cada pase
    if cambios or avisos:
        linea = f"Diseño del anime ({time.strftime('%d-%m-%Y')}): " + "; ".join(cambios + avisos) + "."
        entry["notas"] = (str(entry.get("notas") or "").rstrip() + "\n" + linea).strip()
    return entry, cambios, avisos


def revisar_biblioteca(library, solo=None):
    """Revisa las fichas que todavía no pasaron por esta versión de las reglas (o las de «solo», una lista de ids).
    Una por una y con pausa (Danbooru y AniList limitan). Devuelve {nombre: [cambios y avisos]}."""
    from puente.mejorar_fichas import REGISTRO, registro
    data_dir = Path(library.data_dir)
    hechas = registro(data_dir)
    resultado, respaldado = {}, False
    for entry in library.characters():
        ident = entry.get("id")
        clave = CLAVE.format(ident)
        if (solo is not None and ident not in solo) or (solo is None and hechas.get(clave, 0) >= VERSION):
            continue
        try:
            revisada, cambios, avisos = revisar(entry)
        except ConnectionError:  # sin conexión o con límite: el resto queda para el próximo pase
            break
        except Exception:  # noqa: BLE001 — una ficha que falla no frena a las demás
            continue
        if cambios or avisos:
            if not respaldado:
                try:
                    shutil.copy2(library.characters_file,
                                 data_dir / f"personajes.json.antes-diseno-{time.strftime('%Y%m%d-%H%M%S')}")
                except OSError:
                    pass
                respaldado = True
            library.save_character(revisada)
            resultado[entry.get("nombre", ident)] = cambios + avisos
        hechas = registro(data_dir)   # otro pase pudo escribirlo mientras tanto
        hechas[clave] = VERSION
        try:
            (data_dir / REGISTRO).write_text(json.dumps(hechas, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
    return resultado


def revisar_ficha(library, ident, paleta=None):
    """La ficha que acaba de crear o actualizar el entrenador: diseño del anime de origen, estilo y la paleta medida
    en la muestra. Marca la ficha como revisada. Devuelve [cambios y avisos]."""
    from puente.mejorar_fichas import REGISTRO, registro
    entry = library.character(ident)
    if not entry:
        return []
    try:
        revisada, cambios, avisos = revisar(entry, paleta)
    except Exception:  # noqa: BLE001 — sin conexión: al menos la paleta, que no la necesita
        revisada, cambios, avisos = revisar(entry, paleta, red=False)
    if cambios or avisos:
        library.save_character(revisada)
    data_dir = Path(library.data_dir)
    hechas = registro(data_dir)
    hechas[CLAVE.format(ident)] = VERSION
    try:
        (data_dir / REGISTRO).write_text(json.dumps(hechas, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return cambios + avisos
