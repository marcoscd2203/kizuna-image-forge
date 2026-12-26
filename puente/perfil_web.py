"""Perfil oficial de un personaje desde internet: medidas, personalidad y rutina.

Junta el texto de AniList, la wiki de Fandom de su serie (en inglés y en otros idiomas), Baidu Baike global
(baike.baidu.com/es|en, con su buscador /global/index/sug) y la wiki de Danbooru. De ahí salen:

- las medidas (puente/medidas.py, leer_medidas), para el cuerpo de la LoRA;
- la personalidad, en castellano, como la línea «Personalidad — Seria, aplicada, orgullosa…» de la ficha
  (puente/personalidad.py la convierte en expresiones y gestos al generar);
- la rutina, como la línea «Rutina · fighting stance, serious | studying, holding pencil | …» (puente/escena.py
  elige de ahí qué está haciendo en «Rutina» y «Desprevenida»): solo etiquetas Danbooru reales.

Nada se inventa: cada rasgo y cada actividad sale de una palabra del texto, y lo que va negado («dislikes people
who are lazy») no cuenta.
"""
import json
import re
from collections import Counter
from urllib.parse import quote, urlencode

from puente import medidas as _medidas
from puente.proporciones import combinar
from puente.medidas import (es_el_mismo, ERRORES, _de_wikipedia, _otras_wikis, IDIOMAS, NAVEGADOR, PALABRAS_VACIAS, _limpio, _pagina_fandom, _pedir,
                           _wikis_fandom, leer_medidas)

BAIKE = "https://baike.baidu.com"

# Rasgo en inglés o castellano → adjetivo en castellano (femenino, masculino). Las raíces coinciden con las de
# puente/personalidad.py, así el rasgo se ve en la cara y el gesto.
RASGOS = [
    (r"serious|stoic|kuudere|seri[ao]s?", ("seria", "serio")),
    (r"earnest|hard[- ]?working|diligent|aplicad[ao]|diligente", ("aplicada", "aplicado")),
    (r"strict|stern|estrict[ao]", ("estricta", "estricto")),
    (r"disciplined|disciplinad[ao]", ("disciplinada", "disciplinado")),
    (r"responsible|responsable", ("responsable", "responsable")),
    (r"proud|prideful|arrogant|haughty|conceited|orgullos[ao]|arrogante|soberbi[ao]", ("orgullosa", "orgulloso")),
    (r"confident|self-assured|bold|segur[ao] de s[ií]", ("segura", "seguro")),
    (r"competitive|competitiv[ao]", ("competitiva", "competitivo")),
    (r"ambitious|ambicios[ao]", ("ambiciosa", "ambicioso")),
    (r"charismatic|carism[aá]tic[ao]", ("carismática", "carismático")),
    (r"aloof|reserved|introvert(?:ed)?|distant|reservad[ao]|distante", ("reservada", "reservado")),
    (r"distrustful|suspicious|wary|desconfiad[ao]", ("desconfiada", "desconfiado")),
    (r"short[- ]tempered|hot[- ]headed|quick to anger|quick to lose (?:her|his) temper|angry|irritable|tsundere|temperamental|gets angry|"
     r"se enoja|irascible", ("temperamental", "temperamental")),
    (r"impulsive|reckless|impulsiv[ao]", ("impulsiva", "impulsivo")),
    (r"stubborn|headstrong|obstinate|obstinad[ao]|terc[ao]", ("obstinada", "obstinado")),
    (r"determined|resolute|determinad[ao]", ("determinada", "determinado")),
    (r"loyal|leal", ("leal", "leal")),
    (r"protective|protector[a]?", ("protectora", "protector")),
    (r"cheerful|bubbly|upbeat|fun-loving|alegre", ("alegre", "alegre")),
    (r"energetic|lively|enthusiastic|entusiasta|en[eé]rgic[ao]", ("enérgica", "enérgico")),
    (r"optimistic|optimista", ("optimista", "optimista")),
    (r"outgoing|extroverted|sociable|friendly|amigable", ("sociable", "sociable")),
    (r"shy|timid|bashful|t[ií]mid[ao]", ("tímida", "tímido")),
    (r"quiet|soft-spoken|callad[ao]", ("callada", "callado")),
    (r"kind|kind-hearted|good-natured|amable|bondados[ao]", ("amable", "amable")),
    (r"gentle|sweet|dulce", ("dulce", "dulce")),
    (r"caring|affectionate|cari[ñn]os[ao]", ("cariñosa", "cariñoso")),
    (r"calm|composed|level-headed|tranquil[ao]|seren[ao]", ("tranquila", "tranquilo")),
    (r"mature|sensible|sensat[ao]", ("sensata", "sensato")),
    (r"polite|well-mannered|formal|educad[ao]", ("formal", "formal")),
    (r"playful|mischievous|teasing|juguet[oó]n[a]?|travies[ao]|p[ií]car[ao]", ("juguetona", "juguetón")),
    (r"witty|clever|intelligent|smart|ingenios[ao]|inteligente", ("ingeniosa", "ingenioso")),
    (r"sarcastic|sarc[aá]stic[ao]", ("sarcástica", "sarcástico")),
    (r"blunt|straightforward|outspoken|direct[ao]|frontal", ("directa", "directo")),
    (r"elegant|graceful|refined|elegante", ("elegante", "elegante")),
    (r"eccentric|weird|odd|exc[eé]ntric[ao]|peculiar", ("excéntrica", "excéntrico")),
    (r"carefree|laid-back|easygoing|despreocupad[ao]", ("despreocupada", "despreocupado")),
    (r"dramatic|theatrical|dram[aá]tic[ao]|teatral", ("teatral", "teatral")),
    (r"imaginative|dreamy|imaginativ[ao]|so[ñn]ador[a]?", ("imaginativa", "imaginativo")),
    (r"brave|courageous|valiente", ("valiente", "valiente")),
    (r"lazy|slothful|slacker|perezos[ao]|holgazana?", ("perezosa", "perezoso")),
    (r"sadistic|mocking|s[aá]dic[ao]|burl[oó]na?", ("burlona", "burlón")),
    (r"romantic|rom[aá]ntic[ao]", ("romántica", "romántico")),
]
RASGOS = [(re.compile(rf"\b(?:{patron})\b", re.IGNORECASE), palabras) for patron, palabras in RASGOS]
# La web oficial de la serie está en japonés: sin esto, su personalidad oficial se bajaba y no se leía
RASGOS += [(re.compile(patron), palabras) for patron, palabras in [
    (r"真面目|まじめ|生真面目", ("seria", "serio")), (r"努力家|頑張り屋|勤勉", ("aplicada", "aplicado")),
    (r"責任感", ("responsable", "responsable")), (r"プライドが高|誇り高|負けず嫌い", ("orgullosa", "orgulloso")),
    (r"クール|冷静|落ち着い|沈着", ("tranquila", "tranquilo")), (r"人見知り|内気|恥ずかしがり|引っ込み思案", ("tímida", "tímido")),
    (r"明る[いく]|元気|朗らか|陽気", ("alegre", "alegre")), (r"活発|エネルギッシュ|行動力", ("enérgica", "enérgico")),
    (r"優し[いくさ]|やさし[いくさ]|心優し|思いやり|面倒見", ("amable", "amable")), (r"包容力|慈愛|聖母|癒やし|癒し", ("cariñosa", "cariñoso")),
    (r"おっとり|おだやか|穏やか|温厚|ほんわか", ("dulce", "dulce")), (r"天然|マイペース|自由奔放", ("despreocupada", "despreocupado")),
    (r"無口|口数が少な|物静か|寡黙", ("callada", "callado")), (r"ツンデレ|短気|怒りっぽ|気が強", ("temperamental", "temperamental")),
    (r"頭脳明晰|才色兼備|聡明|天才|頭が良", ("ingeniosa", "ingenioso")), (r"いたずら|お茶目|からか|小悪魔", ("juguetona", "juguetón")),
    (r"正義感", ("valiente", "valiente")), (r"忠実|忠誠", ("leal", "leal")), (r"社交的|人懐っこ|誰とでも", ("sociable", "sociable")),
    (r"お嬢様|淑女|気品|上品|優雅", ("elegante", "elegante")), (r"孤高|人を寄せ|近寄りがた", ("reservada", "reservado")),
    (r"ドジ|おっちょこちょい", ("torpe", "torpe")), (r"頑固|意地っ張り", ("obstinada", "obstinado"))]]
# Lo que va negado o es lo que no le gusta no es un rasgo suyo: «dislikes people who are lazy», «not shy»
NEGACION = re.compile(r"(?:\bnot|n't|\bnever|\bno\b|dislikes?|hates?|despises?|can't stand|odia|detesta|nunca|"
                      r"\bni\b|sin ser|stop(?:s|ped)?|no longer|without|lack(?:s|ed|ing)?|dej[oó] de|who (?:is|are)|que (?:es|son)|instead of|rather than|unlike)\W+(?:\w+\W+){0,3}$",
                      re.IGNORECASE)

# Actividad del texto → etiquetas Danbooru de su rutina (las de la línea «Rutina · … | …» de la ficha)
ACTIVIDADES = [
    (r"\bcook(?:s|ing)?\b(?! class)|\bchef\b|\bcocin(?!a\b)", "cooking, holding ladle, apron"),
    (r"read(?:s|ing)? (?:books?|novels?|manga)|bookworm|\bnovels?\b|lectura|\bleer\b", "reading, holding book"),
    (r"stud(?:y|ies|ying)|class representative|student council|delegad|\bestudia(?:r|ndo)?\b|sus estudios", "studying, holding pencil, notebook"),
    (r"train(?:s|ing)\b|work(?:s|ing)? out|exercis|entren", "exercising, sportswear, sweat"),
    (r"combat|fight(?:s|ing)?|battle|demon hunter|soldier|warrior|cazador|luch|combate", "fighting stance, serious"),
    (r"swords?(?:man|woman|smanship)?|katana|kendo|espada", "holding sword"),
    (r"cheerlead|porrist", "cheerleader, holding pom poms"),
    (r"\bsing(?:s|ing|er)?\b|\bidol\b|karaoke|cantant|\bcanta", "singing, holding microphone"),
    (r"guitar", "playing guitar, holding guitar"),
    (r"video ?games?|mmorpg|online games?|gamer|gaming|videojueg", "playing games, handheld game console"),
    (r"sweets|cakes?|desserts?|dulces|postres?|pasteles?", "eating, holding food, cake"),
    # «te» suelto es un pronombre en castellano: solo «té verde», «tomar el té»…
    (r"\btea\b|\bt[eé] (?:verde|negro|ingl[eé]s)\b|\btomar (?:el )?t[eé]\b", "drinking, holding cup, teacup"),
    # sin «acting»: «acting as…» o «acting cold» no es teatro (a Rem le ponía un escenario)
    # «voice actress» / «actriz de voz» es la de doblaje, no ella (a Himari le ponía un escenario)
    (r"drama club|theat(?:er|re) club|club de teatro|(?<!voice )\bactress\b|\bactriz\b(?! de (?:voz|doblaje))",
     "stage, spotlight"),
    (r"shopping|de compras", "shopping, shopping bag"),
    (r"clean(?:s|ing)\b|housework|maid|\blimpia(?:r|ndo)?\b|limpieza", "cleaning, holding broom"),
    # sin «nada»: en las wikis en castellano casi siempre es «nada» de «nada que ver» (a Rem le ponía a nadar)
    (r"\bswim(?:s|ming)?\b|\bnadar\b|nataci[oó]n", "swimming"),
    (r"draw(?:s|ing)\b|paint(?:s|ing)\b|artist|dibuj|pint(?:a|ar)\b", "drawing, holding pencil, sketchbook"),
    (r"\bgardening\b|flower arrang\w+|(?:likes?|loves?|grows?) flowers|jardiner[ií]a|cuidar (?:las )?flores", "gardening, holding flower"),
    (r"\bcats?\b|\bgat[oa]s?\b", "petting, cat"),
    (r"smartphone|\bphone\b|celular|m[oó]vil", "holding phone, looking at phone"),
    (r"\bsleep(?:s|ing|y)?\b|\bnaps?\b|dormir", "sleeping"),
    (r"\brun(?:s|ning)?\b|jogging|correr", "running, sportswear"),
    (r"\bmusic\b|piano|m[uú]sica", "playing piano"),
    (r"photograph|camera|fotograf", "holding camera"),
]
ACTIVIDADES = [(re.compile(patron, re.IGNORECASE), etiquetas) for patron, etiquetas in ACTIVIDADES]
ACTIVIDADES += [(re.compile(patron), etiquetas) for patron, etiquetas in [
    (r"料理", "cooking, holding ladle, apron"), (r"読書|本を読|小説", "reading, holding book"),
    (r"生徒会|学級委員|勉強|成績優秀", "studying, holding pencil, notebook"), (r"剣士|剣術|剣道|刀", "holding sword"),
    (r"歌うこと|アイドル|カラオケ", "singing, holding microphone"), (r"ギター", "playing guitar, holding guitar"),
    (r"ゲーム(?:好き|が好き|を)", "playing games, handheld game console"), (r"スイーツ|甘いもの|ケーキ", "eating, holding food, cake"),
    (r"紅茶", "drinking, holding cup, teacup"), (r"メイド|掃除", "cleaning, holding broom"), (r"ピアノ", "playing piano"),
    (r"絵を描", "drawing, holding pencil, sketchbook"), (r"猫", "petting, cat")]]
DOBLAJE = re.compile(r"voice actress|voice actor|voiced by|seiyuu|声優|actriz de voz|doblad[ao]|doblaje|"
                     r"character song|opening|ending theme", re.IGNORECASE)
SECCION = re.compile(r"^(=+)\s*([^=]+?)\s*\1\s*$", re.MULTILINE)
SECCIONES_PERFIL = re.compile(r"personalit|personalidad|personnalit|性格|character design|trivia|curiosidades|"
                              r"datos|hobbies|aficiones|likes|gustos", re.IGNORECASE)
FICHA = re.compile(r"^\s*\|\s*(occupation|ocupaci[oó]n|hobbies?|aficiones|likes|gustos|affiliation|afiliaci[oó]n|"
                   r"personality|personalidad)\s*=\s*(.+)$", re.IGNORECASE | re.MULTILINE)


def secciones(wikitexto):
    """El texto de las secciones de personalidad, curiosidades y gustos de una página de wiki, y los campos de su
    ficha (ocupación, aficiones, gustos). Sin la historia: ahí «pelea» o «estudia» es un hecho, no su rutina."""
    partes = [f"{m.group(1)}: {m.group(2)}" for m in FICHA.finditer(wikitexto)]
    marcas = list(SECCION.finditer(wikitexto))
    for i, marca in enumerate(marcas):
        if SECCIONES_PERFIL.search(marca.group(2)):
            fin = marcas[i + 1].start() if i + 1 < len(marcas) else len(wikitexto)
            partes.append(wikitexto[marca.end():fin])
    return _limpio("\n".join(partes))


def _baike(nombre, titulos=()):
    """(ficha y diseño del personaje en Baidu Baike global, dirección) o ("", ""). Con varias entradas del mismo
    nombre (Baike tiene cuatro «Rem»: Re:Zero, Death Note, Princess Connect, 300 Great War) elige la que nombra su
    serie en la descripción; si se sabe la serie y ninguna la nombra, ninguna."""
    de_serie = {p for t in titulos for p in re.findall(r"\w+", str(t or "").lower())
                if len(p) >= 3 and p not in PALABRAS_VACIAS}
    for idioma in ("es", "en"):
        sug = json.loads(_pedir(f"{BAIKE}/global/index/sug?" + urlencode({"word": nombre, "lang": idioma}),
                                agente=NAVEGADOR))
        palabras = {p for p in re.findall(r"\w+", nombre.lower()) if len(p) >= 3}
        candidatos = []
        for item in ((sug or {}).get("data") or {}).get("list") or []:
            titulo = item.get("lemmaTitle") or ""
            if not palabras <= {p for p in re.findall(r"\w+", titulo.lower())}:
                continue
            coinciden = len(de_serie & set(re.findall(r"\w+", str(item.get("lemmaDesc") or "").lower())))
            if coinciden or not de_serie:
                candidatos.append((-coinciden, len(candidatos), item))
        for _, _, item in sorted(candidatos, key=lambda c: c[:2]):
            titulo = item.get("lemmaTitle") or ""
            url = f"{BAIKE}/{item.get('language') or idioma}/item/{quote(titulo)}/{item.get('lemmaId')}"
            pagina = _pedir(url, agente=NAVEGADOR, timeout=12)
            datos = re.search(r'__NEXT_DATA__" type="application/json">(.*?)</script>', pagina, re.S)
            lema = (json.loads(datos.group(1)) if datos else {}).get("props", {}).get("pageProps", {}).get("lemmaData", {})
            return _texto_baike(lema), url
    return "", ""


def _texto_baike(lema):
    def texto(o):
        if isinstance(o, dict):
            if o.get("tag") == "ref":
                return ""
            if o.get("tag") == "text":
                return o.get("text", "")
            return " ".join(texto(v) for v in o.values())
        if isinstance(o, list):
            return " ".join(texto(v) for v in o)
        return ""
    ficha = "\n".join(f"{c.get('title')}: {texto(c.get('data'))}"
                      for c in ((lema.get("modules") or {}).get("card") or {}).get("content") or [])
    diseño = "\n".join(texto(bloque) for bloque in lema.get("structuredContent") or []
                       if bloque and isinstance(bloque[0], dict)
                       and SECCIONES_PERFIL.search(str(bloque[0].get("title") or "")))
    return ficha + "\n" + diseño


MAXIMO_WIKIS = 3
VTUBER = re.compile(r"\b(?:hololive|holostars|nijisanji|vshojo|phase connect|indie virtual youtuber|virtual youtuber|vtuber)\b", re.IGNORECASE)


def textos(nombre, serie="", etiqueta="", contexto=None):
    """[(fuente, texto completo, texto de perfil)] de AniList, Fandom, Baike y Danbooru, en ese orden."""
    salida, titulos = [], [serie.replace("_", " ")] if serie else []
    nombre = " ".join(str(nombre or "").replace("_", " ").split())
    try:
        consulta = ("query($q:String){Character(search:$q){name{full native alternative} description "
                    "media(perPage:4,sort:POPULARITY_DESC){nodes{title{romaji english}}}}}")
        datos = json.loads(_pedir("https://graphql.anilist.co", {"query": consulta, "variables": {"q": nombre}},
                                  agente=NAVEGADOR))
        personaje = ((datos or {}).get("data") or {}).get("Character") or {}
        de_anilist = [t for nodo in ((personaje.get("media") or {}).get("nodes") or [])
                      for t in ((nodo.get("title") or {}).get("english"), (nodo.get("title") or {}).get("romaji")) if t]
        if not es_el_mismo(nombre, serie, personaje.get("name") or {}, de_anilist):
            personaje, de_anilist = {}, []
        titulos = de_anilist + titulos
        descripcion = _limpio(personaje.get("description") or "")
        if descripcion:
            salida.append(("AniList", descripcion, descripcion))
        nombre = (personaje.get("name") or {}).get("full") or nombre
    except ERRORES:
        pass
    # las VTubers no tienen anime: su wiki es la de todas ellas
    if VTUBER.search(" ".join((str(serie), *titulos)).replace("_", " ")):
        titulos = ["Virtual Youtuber"] + titulos
    wikis = 0
    try:
        for sub in _wikis_fandom(titulos):
            halladas = []
            for idioma in IDIOMAS:
                try:
                    texto, pagina = _pagina_fandom(f"https://{sub}.fandom.com/{idioma}", nombre)
                except ERRORES:
                    continue
                if texto:
                    halladas.append((pagina, _limpio(texto), secciones(texto)))
            if halladas:
                # la misma wiki contesta por varios nombres («mydressupdarling», «my-dress-up-darling»): una vez alcanza
                vistos = {completo for _, completo, _ in salida}
                salida += [h for h in halladas if h[1] not in vistos]
                wikis += 1
                # hay series con dos wikis y una casi vacía: la de Raphiel decía 25 letras y la otra, 3.180
                if wikis >= MAXIMO_WIKIS or any(rasgos(suyo) for _, _, suyo in halladas):
                    break
    except ERRORES:
        pass
    # Fandom no contestó, o ninguna de sus wikis dice cómo es: siempre hay otra
    if not any(rasgos(suyo) for fuente, _, suyo in salida if fuente != "AniList"):
        for base in _otras_wikis(titulos):
            try:
                texto, pagina = _pagina_fandom(base, nombre)
            except ERRORES:
                continue
            if texto:
                salida.append((pagina, _limpio(texto), secciones(texto) or _limpio(texto)[:6000]))
                if rasgos(salida[-1][2]):
                    break
        else:
            try:
                texto, pagina = _de_wikipedia(nombre, titulos)
                if texto:
                    salida.append((pagina, _limpio(texto), _limpio(texto)))
            except ERRORES:
                pass
    try:
        texto, url = _baike(nombre, titulos)
        if texto.strip():
            salida.append((url, _limpio(texto), _limpio(texto)))
    except ERRORES:
        pass
    try:   # la ficha de la web oficial de la serie
        from puente.fuentes_extra import official_profile, official_site, resolve
        hallado = resolve(f"{nombre} ({serie})" if serie else nombre)
        if contexto is not None:
            contexto["nativo"] = hallado.get("nativo") or ""
        # si la web oficial no contesta o no la nombra, la de otra temporada o la de otro título de la obra
        sitio, texto, probados = "", "", set()
        for titulo in list(dict.fromkeys([*(hallado.get("series") or []), *titulos]))[:4]:
            sitio = official_site([titulo])
            if not sitio or sitio in probados:
                continue
            probados.add(sitio)
            try:
                texto = official_profile(sitio, hallado.get("nombres") or [nombre], hallado.get("nativo", ""))
            except ERRORES:
                texto = ""
            if texto:
                break
        if texto:
            if contexto is not None:
                contexto["oficial"] = sitio
            salida.append((sitio, _limpio(texto), _limpio(texto)))
    except ERRORES + (KeyError, TypeError, ValueError):
        pass
    if etiqueta:
        try:
            cuerpo = json.loads(_pedir(f"https://danbooru.donmai.us/wiki_pages/{quote(etiqueta)}.json")).get("body") or ""
            if cuerpo:
                salida.append(("Danbooru", _limpio(cuerpo), ""))
        except ERRORES:
            pass
    return salida


def _negado(texto, inicio):
    """Si la palabra que empieza en «inicio» va negada en su oración («not shy», «dislikes people who are lazy»).
    Solo mira la misma oración: «Dislikes people who are lazy. She is cheerful» negaba «cheerful»."""
    antes = texto[max(0, inicio - 40):inicio]
    return bool(NEGACION.search(re.split(r"[.;!?\n]", antes)[-1]))


COMUNES = {"aplicada", "aplicado", "amable", "formal", "ingeniosa", "ingenioso", "leal", "sociable", "seria", "serio", "sensata", "sensato"}
ANTES = re.compile(r"^\W*(?:originally|formerly|initially|at first|previously|in the past|originalmente|al principio|antes era)\b|"
                   r"\bused to be\b|\b(?i:originally|formerly|initially), |\bsol[ií]a ser\b", re.IGNORECASE)
AHORA = re.compile(r"\b(?:became|becomes|changed|now|currently|over time|eventually|when she|when he|se volvi[oó]|ahora|cambi[oó])\b", re.IGNORECASE)


def presente(texto):
    """El texto sin cómo era antes. La wiki de Gabriel empieza «Originally… polite and diligent» y recién después cuenta que
    se volvió vaga y sarcástica: la ficha salía «aplicada, formal» (26-12-2026)."""
    parrafos = []
    for parrafo in str(texto or "").split("\n"):
        quedan, pasado = [], False
        for oracion in re.split(r"(?<=[.!?])\s+", parrafo):
            if ANTES.search(oracion):
                pasado = True
            elif pasado and AHORA.search(oracion):
                pasado = False
            if not pasado:
                quedan.append(oracion)
        parrafos.append(" ".join(quedan))
    return "\n".join(parrafos)


def rasgos(texto, masculino=False):
    """Los adjetivos de personalidad del texto, en castellano, del más nombrado al menos (sin los negados)."""
    texto, cuenta = presente(texto), Counter()
    for patron, palabras in RASGOS:
        for m in patron.finditer(texto):
            if not _negado(texto, m.start()):
                cuenta[palabras[1 if masculino else 0]] += 1
    # a igual número de menciones, primero lo que la distingue: «sádica» dice más de Raphiel que «amable»
    return sorted(cuenta, key=lambda p: (-cuenta[p], p in COMUNES))


def rutina(texto):
    """Hasta cuatro actividades de su día, como grupos de etiquetas Danbooru (los más nombrados primero)."""
    cuenta = Counter()
    for patron, etiquetas in ACTIVIDADES:
        n = sum(1 for m in patron.finditer(texto) if not _negado(texto, m.start()))
        if n:
            cuenta[etiquetas] += n
    return [etiquetas for etiquetas, _ in cuenta.most_common(4)]


def perfil(nombre, serie="", etiqueta="", masculino=False):
    """{'medidas', 'personalidad', 'rutina', 'fuentes'}: lo que se halló, vacío si nada."""
    contexto, frenos = {}, _medidas.FRENOS[0]
    hallados = textos(nombre, serie, etiqueta, contexto)
    # las medidas: la búsqueda de puente/medidas.py (AniList, Fandom, Danbooru) y lo que falte, de los textos
    # juntados acá (Baidu Baike trae la altura y a veces las tres medidas)
    try:
        medidas = _medidas.buscar(nombre, serie, etiqueta)
    except ERRORES:
        medidas = {}
    for fuente, completo, _ in hallados:
        if fuente == contexto.get("oficial"):
            medidas = combinar(dict(leer_medidas(completo), fuente="Oficial · "+fuente), medidas)
        else:
            medidas = combinar(medidas, dict(leer_medidas(completo), fuente=fuente))
    # sin las oraciones de la seiyuu o el doblaje: lo que canta o actúa la actriz no es del personaje
    de_perfil = "\n".join(o for o in re.split(r"(?<=[.!?])\s+|\n", "\n".join(p for _, _, p in hallados if p))
                          if not DOBLAJE.search(o))
    # primero lo que dice la web oficial; las páginas de fans completan
    oficial = "\n".join(p for f, _, p in hallados if p and f == contexto.get("oficial"))
    caracter = list(dict.fromkeys(rasgos(oficial, masculino) + rasgos(de_perfil, masculino)))[:6]
    actividades = rutina(de_perfil)
    if not serie and not etiqueta and len(re.sub(r"\(.*?\)", "", str(nombre)).replace("_", " ").split()) < 2:
        caracter, actividades = [], []   # «Yuki» a secas es de muchas: mejor sin carácter que con el de otra
    return {"frenado": _medidas.FRENOS[0] > frenos, "medidas": medidas, "nativo": contexto.get("nativo",""), "oficial": contexto.get("oficial", ""), "fuentes": [f for f, _, _ in hallados],
            "personalidad": ", ".join(caracter).capitalize() + "." if caracter else "",
            "rutina": " | ".join(actividades)}


PERSONALIDAD_LINEA = re.compile(r"^\s*personalidad\s*[·—:\-–]", re.IGNORECASE | re.MULTILINE)
RUTINA_LINEA = re.compile(r"^\s*rutina\s*[·—:\-–]", re.IGNORECASE | re.MULTILINE)


def _partes(texto):
    """Los datos sueltos de un texto de personalidad o rutina (separados por punto, punto y coma o coma)."""
    return [p.strip(" .") for p in re.split(r"[.;,]\s+|\s+y\s+(?=[a-záéíóú]+[,.]?$)", str(texto or "")) if p.strip(" .")]


def _clave_parte(texto):
    import unicodedata
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]{3,}", t))


def completar_linea(vieja, nueva):
    """Lo que la línea vieja no dice de la nueva, agregado al final; lo que ya decía queda como estaba."""
    tiene = _clave_parte(vieja)
    faltan = [p for p in _partes(nueva) if _clave_parte(p) and _clave_parte(p) not in tiene
              and not all(w in tiene.split() for w in _clave_parte(p).split())]
    if not faltan:
        return vieja
    return vieja.rstrip(" .") + "; " + "; ".join(faltan) + "."


def sumar_a_notas(notas, hallado):
    """Las notas de la ficha con «Personalidad — …» y «Rutina · …» del perfil (web o ficha del usuario). La primera
    vez se agregan enteras; después, si ya están, se compara con lo nuevo que llegó y solo se suma lo que falta:
    lo escrito a mano (o por una versión anterior) nunca se borra."""
    notas = str(notas or "").rstrip()
    lineas = notas.splitlines() if notas else []
    for campo, patron, rotulo in (("personalidad", PERSONALIDAD_LINEA, "Personalidad — "),
                                  ("rutina", RUTINA_LINEA, "Rutina · ")):
        nuevo = str((hallado or {}).get(campo) or "").strip()
        if not nuevo:
            continue
        donde = next((i for i, x in enumerate(lineas) if patron.search(x)), None)
        if donde is None:
            lineas.append(rotulo + nuevo)
        else:
            lineas[donde] = completar_linea(lineas[donde], nuevo)
    return "\n".join(lineas)
