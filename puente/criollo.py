"""Instrucciones en castellano rioplatense → la forma que lee el refinador.

«hacela correr», «que corra» y «corre» son «corriendo»; «sacale el gorro», «que no tenga gorro» y «nada de gorros» son
«sin gorro»; «cambiale el pelo a rosa» es «pelo rosa». Trabaja con pares (palabra sin tildes, palabra original).
"""
import re

# infinitivo: gerundio. Las formas regulares se arman solas; las otras van en IRREGULARES.
VERBOS = {}
for _fila in """correr corriendo|caminar caminando|saltar saltando|bailar bailando|cantar cantando|mirar mirando|comer comiendo
tomar tomando|beber bebiendo|leer leyendo|escribir escribiendo|dormir durmiendo|llorar llorando|gritar gritando|nadar nadando
volar volando|pelear peleando|cocinar cocinando|abrazar abrazando|besar besando|saludar saludando|rezar rezando
estudiar estudiando|dibujar dibujando|pintar pintando|descansar descansando|bostezar bostezando|señalar señalando
manejar manejando|esperar esperando|escuchar escuchando|jugar jugando|tocar tocando|agarrar agarrando
sostener sosteniendo|estirar estirando|sonreir sonriendo|reir riendo|pensar pensando|guiñar guiñando|susurrar susurrando
lavar lavando|barrer barriendo|regar regando|peinar peinando|patinar patinando|meditar meditando|festejar festejando
trepar trepando|flotar flotando|posar posando|temblar temblando|soplar soplando|levantar levantando|tapar tapando|atar atando|fumar fumando|estornudar estornudando|apuntar apuntando
disparar disparando|acariciar acariciando|gatear gateando|maquillar maquillando""".replace("\n", "|").split("|"):
    _infinitivo, _gerundio = _fila.split()
    VERBOS[_infinitivo.replace("ñ", "n")] = _gerundio.replace("ñ", "n")
IRREGULARES = {
    "leyendo": "lee lea leela", "durmiendo": "duerme duerma dormi dormite", "volando": "vuela vuele", "jugando": "juega juegue",
    "sosteniendo": "sostiene sostenga sostene", "sonriendo": "sonrie sonria sonrei", "riendo": "rie ria",
    "pensando": "piensa piense", "regando": "riega riegue", "temblando": "tiembla tiemble", "rezando": "reza rece",
    "tomando": "tomate", "abrazando": "abrace", "bostezando": "bostece", "tocando": "toque", "sentada": "siente sentate sentala sentarse sentar",
    "acostada": "acueste acuesta acostate acostala acostarse acostar", "arrodillada": "arrodille arrodilla arrodillate arrodillarse",
    "parada": "pare parate parala pararse", "apoyada": "apoye apoya apoyate apoyarse"}
# Sustantivos o palabras de otra cosa: «la cocina», «nada de gente», «un beso», «toque», «pinta»
NO_VERBO = {"nada", "cocina", "cocine", "toque", "pare", "para", "espera", "pinta", "pinte", "tome", "pose", "rio", "ria", "siente",
            "come", "leo", "saludo", "salta"}
PEGADO = re.compile(r"^(.{2,}(?:ando|iendo|yendo))(?:mel|sel|tel)?(?:se|me|te|le|les|la|las|lo|los|nos|a|o)$")
PEGADOS = ("mela", "melo", "sela", "selo", "la", "lo", "las", "los", "le", "les", "se", "me", "nos", "te")
FORMAS = {}
for _infinitivo, _gerundio in VERBOS.items():
    _raiz, _ar = _infinitivo[:-2], _infinitivo.endswith("ar")
    _suave = _raiz[:-1] + "qu" if _ar and _raiz.endswith("c") else _raiz + "u" if _ar and _raiz.endswith("g") else _raiz
    _suave = _raiz[:-1] + "c" if _ar and _raiz.endswith("z") else _suave
    _vocales = ("a", "an", "e", "en") if _ar else ("e", "en", "a", "an")
    FORMAS.update({_infinitivo: _gerundio, _raiz + _vocales[0]: _gerundio, _raiz + _vocales[1]: _gerundio,
                   _suave + _vocales[2]: _gerundio, _suave + _vocales[3]: _gerundio})
    for _p in PEGADOS:
        FORMAS[_infinitivo + _p] = FORMAS[_gerundio + _p] = _gerundio
for _gerundio, _formas in IRREGULARES.items():
    FORMAS.update(dict.fromkeys(_formas.split(), _gerundio))

PEDIR = {"parezca", "parece", "quiero", "donde", "verla", "verlo", "ver", "imagen", "llevala", "llevalo", "quisiera", "queria", "necesito", "haceme", "hace", "hacela", "hacelo", "haz", "hazla", "hazlo", "hacer", "pone",
         "ponele", "poneme", "ponela", "ponelo", "pon", "ponle", "ponla", "agrega", "agregale", "agregame", "suma", "sumale",
         "sumame", "dale", "dibuja", "dibujame", "dibujala", "genera", "generame", "crea", "creame", "mostra", "mostrame",
         "mostrala", "imagina", "vestila", "vestilo", "haga", "ponga", "porfa", "porfi", "favor", "please", "che", "gustaria",
         "encantaria", "deja", "dejala", "dejalo", "dejale", "metele", "mete", "aparezca", "aparece", "salga", "sale", "vea", "vean", "ve", "puesta", "puesto",
         "puestas", "puestos"}
SACAR = {"saca", "sacale", "sacame", "sacala", "quita", "quitale", "quitame", "borra", "borrale", "borrame", "elimina", "eliminale"}
CAMBIAR = {"cambia", "cambiale", "cambiame", "cambiala", "teni", "tenile", "tenilo"}
TENER = {"tenga", "tengan", "tiene", "tienen", "lleve", "lleven", "lleva", "llevan", "use", "usen", "usa", "usan", "haya", "hay",
         "vista", "viste", "aparezca", "aparezcan", "salga", "salgan", "este", "esten", "esta", "estan", "sea", "sean", "ponga"}
ESTAR = {"este", "esten", "esta", "estan", "estar", "estando", "sea", "sean", "ser", "quede", "queda", "tenga", "tengan", "tiene",
         "tienen", "lleve", "lleven", "use", "usen", "vista", "viste", "haya", "ande", "estuviera", "tuviera"}
ARTICULOS = {"el", "la", "los", "las", "un", "una", "unos", "unas", "ningun", "ninguna", "su", "sus", "ese", "esa", "esos", "esas"}
CORTOS = {"q": "que", "k": "que", "xq": "porque", "x": "por", "d": "de", "c": "con", "tmb": "tambien", "pq": "porque"}
# «que no sonría»: lo contrario, dicho en positivo (los motores no entienden «no smile»)
CONTRARIO = {"sonriendo": "seria", "riendo": "seria", "llorando": "seria", "mirando": "mirando para otro lado"}


# Lo que no va junto: al pedir uno con una orden se borra el que estaba escrito
GRUPOS = ({"skirt", "pants", "shorts", "jeans", "miniskirt", "leggings", "track_pants", "denim_shorts"},
          {"smile", "happy", "sad", "angry", "serious", "expressionless", "frown", "laughing", "crying", "annoyed", "scared",
           "surprised", "bored", "grin"},
          {"standing", "sitting", "lying", "kneeling", "squatting", "walking", "running", "jumping", "on_back", "on_stomach",
           "sleeping", "crawling"},
          {"looking_at_viewer", "looking_away", "looking_up", "looking_down", "looking_back", "looking_to_the_side"},
          {"full_body", "upper_body", "cowboy_shot", "portrait", "close-up", "wide_shot"},
          {"day", "night", "sunset", "sunrise", "evening", "morning"},
          {"beach", "forest", "classroom", "bedroom", "kitchen", "bathroom", "street", "city", "park", "library", "rooftop",
           "garden", "living_room", "church", "shrine", "pool", "gym", "desert", "castle", "cave", "jungle", "cafe", "stage",
           "train_station", "hallway", "supermarket", "mall", "simple_background", "white_background"})
MAR = {"beach": {"ocean", "sand", "horizon", "sandy_shore", "rolling_waves", "sea_horizon"}}


def es_orden(pares):
    """¿Es una corrección («ponela en un bosque», «que esté seria») y no una descripción nueva?"""
    palabras = [p for p, _ in pares[:3]]
    return bool(palabras) and (palabras[0] in PEDIR | SACAR | CAMBIAR | {"que", "q", "no", "mejor", "ahora"} or palabras[0] in FORMAS
                               and palabras[0].endswith(("la", "lo", "le")))


# Palabras que solo son castellano: «hacela correr» no es una etiqueta inglesa aunque no tenga tildes ni artículos
CASTELLANO = {p for p in (*FORMAS, *PEDIR, *SACAR, *CAMBIAR) if len(p) > 4} - {"please", "cante", "salta", "pinta"}


def _errata(palabra, conocidas):
    """«sentda» → «sentada»: falta, sobra o está cambiada de lugar una letra. Cambiar una letra por otra no: «corra» no es «gorra»."""
    if len(palabra) < 6 or palabra in conocidas:
        return palabra
    letras = "abcdefghijlmnopqrstuvxyz"
    cerca = {palabra[:i] + c + palabra[i:] for i in range(1, len(palabra) + 1) for c in letras}
    cerca |= {palabra[:i] + palabra[i + 1:] for i in range(1, len(palabra))}
    cerca |= {palabra[:i] + palabra[i + 1] + palabra[i] + palabra[i + 2:] for i in range(1, len(palabra) - 1)}
    # singular y plural no son errores: esas formas ya están en el diccionario
    halladas = {c for c in cerca & conocidas if c.rstrip("s") != palabra.rstrip("s") and c[:-1] != palabra[:-1]}
    return halladas.pop() if len(halladas) == 1 else palabra


def normalizar(pares, lexico, conocidas=frozenset(), nombres=frozenset()):
    """[(sin tildes, original)] → lo mismo con las órdenes y los verbos en la forma que entiende el refinador."""
    # «atándose» → «atando»: suelto lo entienden el diccionario y el traductor; «mirándome» lo resuelve FORMAS
    pares = [(PEGADO.match(p)[1],) * 2 if PEGADO.match(p) and p not in FORMAS and p not in lexico else (p, o) for p, o in pares]
    pares = [(CORTOS.get(p, p), o if p not in CORTOS else CORTOS[p]) for p, o in pares]
    palabras = [p for p, _ in pares]
    fuera, i = [], 0

    def poner(texto, original=""):
        for palabra in texto.split():
            fuera.append((palabra, original or palabra))

    def frase(desde):
        return any(" ".join(palabras[desde:desde + n]) in lexico for n in range(min(8, len(palabras) - desde), 1, -1))

    def verbo(p):
        return FORMAS.get(p) if p not in NO_VERBO or (i and palabras[i - 1] in ("que", "se", "no")) else None

    while i < len(palabras):
        p, original = pares[i]
        sigue = palabras[i + 1] if i + 1 < len(palabras) else ""
        if frase(i):   # una frase del diccionario queda entera: «mirando por la ventana», «sin zapatos»
            n = next(n for n in range(min(8, len(palabras) - i), 1, -1) if " ".join(palabras[i:i + n]) in lexico)
            fuera.extend(pares[i:i + n])
            i += n
            continue
        if p == "no" and sigue in ("quiero", "quisiera"):   # «no quiero que tenga anteojos» → «que no tenga anteojos»
            i += 2 + (palabras[i + 2:i + 3] == ["que"])
            if palabras[i:i + 1] and palabras[i] not in TENER and palabras[i] not in FORMAS:
                poner("sin")
            else:
                palabras.insert(i, "no")
                pares.insert(i, ("no", "no"))
            continue
        if p == "ni" and any(q == "sin" for q, _ in fuera[-6:]):   # «sin guantes ni sombrero»
            poner("sin")
            i += 1
            while i < len(palabras) and palabras[i] in ARTICULOS:
                i += 1
            continue
        saca = 0
        if p in SACAR:
            saca = 1
        elif p == "nada" and sigue == "de":
            saca = 2
        elif p == "no" and sigue in TENER:
            saca = 2
        elif p == "no" and sigue in ("se", "le", "me", "la", "lo") and i + 2 < len(palabras):
            if palabras[i + 2] in ("vea", "vean", "ve", "ven", "note", "ponga"):
                saca = 3
        if saca:
            i += saca
            while i < len(palabras) and palabras[i] in ARTICULOS | {"a", "ella", "el", "de"}:
                i += 1
            if i < len(palabras):
                poner("sin")
            continue
        if p in ("no", "sin") and sigue:
            j = i + 1 + (sigue in ("se", "me", "le", "la", "lo", "te"))
            gerundio = FORMAS.get(palabras[j]) if j < len(palabras) else None
            if gerundio:
                poner(CONTRARIO.get(gerundio, ""))
                i = j + 1
                while i < len(palabras) and gerundio == "mirando" and palabras[i] in ("a", "la", "camara", "al", "espectador"):
                    i += 1
                continue
        if p in CAMBIAR:   # «cambiale el pelo a rosa», «cambiale la remera por una negra»
            i += 1
            while i < len(palabras) and palabras[i] in ARTICULOS | {"color", "de", "del"}:
                i += 1
            j = next((j for j in range(i, min(i + 5, len(palabras))) if palabras[j] in ("a", "por", "en")), None)
            if j is not None:
                k = j + 1
                while k < len(palabras) and palabras[k] in ARTICULOS | {"color", "otro", "otra"}:
                    k += 1
                prenda = " ".join(palabras[k:k + 1])
                if prenda in lexico and lexico[prenda][0] == "ropa":   # «la pollera por un pantalón»: solo la nueva
                    i = k
                else:
                    fuera.extend(pares[i:j])
                    i = k
            continue
        if (p in PEDIR or p == "camara" and sigue in ESTAR) and p not in lexico and original.casefold() not in nombres:
            i += 1
            continue
        if p in ESTAR and p not in lexico and (p != "vista" or (i and palabras[i - 1] == "que")):
            i += 1
            continue
        gerundio = verbo(p)
        if gerundio and (p not in lexico or gerundio in lexico and p.endswith(PEGADOS)) and not (original[:1].isupper() and i):
            poner(gerundio)
            if p.endswith("me") and gerundio in ("mirando", "senalando", "saludando") and p != gerundio:
                poner("al espectador")
            i += 1
            continue
        if original.islower() and p not in lexico and p not in FORMAS:
            arreglada = _errata(p, conocidas)
            if arreglada != p:
                original = arreglada
                p = arreglada
        fuera.append((p, original))
        i += 1
    return fuera


# Dibujo o tela dicho después de la prenda: «pollera a cuadros», «vestido con lunares», «botas de cuero»
TELAS = {"a cuadros": "plaid", "de cuadros": "plaid", "cuadrille": "plaid", "escocesa": "plaid", "escoces": "plaid",
         "a rayas": "striped", "de rayas": "striped", "rayada": "striped", "rayado": "striped", "a lunares": "polka dot",
         "con lunares": "polka dot", "floreado": "floral print", "floreada": "floral print", "con flores": "floral print",
         "de flores": "floral print", "de cuero": "leather", "de jean": "denim", "plisada": "pleated", "tableada": "pleated"}
LARGOS = {"dress": {"largo": "long dress", "corto": "short dress", "ajustado": "tight dress"},
          "skirt": {"larga": "long skirt", "corta": "miniskirt", "cortita": "miniskirt"},
          "shorts": {"corto": "short shorts", "cortos": "short shorts"}, "coat": {"largo": "long coat"},
          "gloves": {"largos": "elbow gloves"}, "boots": {"altas": "thigh boots", "largas": "thigh boots"},
          "t-shirt": {"corta": "crop top", "larga": "oversized shirt"}, "shirt": {"corta": "crop top", "larga": "oversized shirt"},
          "sweater": {"grande": "oversized clothes", "largo": "oversized clothes"}}
PRENDAS = {"jacket", "skirt", "dress", "shirt", "shorts", "pants", "boots", "coat", "hat", "sweater", "gloves", "swimsuit",
           "bikini", "jeans", "leggings", "headwear", "footwear", "sneakers", "hoodie", "scarf", "apron", "kimono", "blazer", "vest", "cardigan", "hood", "socks", "t-shirt", "miniskirt"}


ESTADOS = {"abierta": "open", "abierto": "open", "desabrochada": "unbuttoned", "desabrochado": "unbuttoned", "rota": "torn",
           "roto": "torn", "rotos": "torn", "rotas": "torn", "mojada": "wet", "mojado": "wet", "transparente": "transparent",
           "brillante": "shiny", "brillantes": "shiny"}
TAMANOS = {"larga", "largo", "largas", "largos", "corta", "corto", "grande", "grandes", "linda", "lindo", "nueva", "nuevo", "comun"}


def detalle(palabras, i, prenda):
    """Lo que sigue a la prenda y no es su color → ([etiquetas], palabras usadas)."""
    dos, una = " ".join(palabras[i:i + 2]), palabras[i] if i < len(palabras) else ""
    for texto, n in ((dos, 2), (una, 1)):
        if texto in TELAS:
            return ["floral print" if TELAS[texto] == "floral print" else f"{TELAS[texto]} {prenda}"], n
    if una in ESTADOS:
        return [f"{ESTADOS[una]} {prenda}"], 1
    if una in LARGOS.get(prenda, {}):
        return [LARGOS[prenda][una]], 1
    if una in ("muy", "bien", "bastante") and i + 1 < len(palabras) and palabras[i + 1] in LARGOS.get(prenda, {}):
        return [LARGOS[prenda][palabras[i + 1]]], 2
    if una in TAMANOS:   # «bufanda larga a cuadros»: el tamaño no tiene etiqueta y no corta la lectura
        return [], 1
    return [], 0


DICCIONARIO = """
mirando a la camara|mirando a camara|mirando al espectador|mirando de frente|mirando al frente ; cara ; looking at viewer
mirando para otro lado|mirando a otro lado|mirando hacia otro lado|mirando a un costado|mirando al costado ; cara ; looking away
mirando para arriba|mirando hacia arriba|mirando arriba|mirando el cielo|mirando al cielo ; cara ; looking up
mirando para abajo|mirando hacia abajo|mirando abajo|mirando el piso ; cara ; looking down
mirando para atras|mirando hacia atras|mirando atras|mirando por encima del hombro ; cara ; looking back
mirando el mar|mirando al mar ; fondo ; ocean, looking afar
seria ; cara ; serious, closed mouth
verguenza|con verguenza|avergonzada|muerta de verguenza ; cara ; embarrassed, blush
colorada|ruborizada|sonrojada ; cara ; blush
llorando de felicidad|llorando de alegria|llorando de la emocion ; cara ; happy tears, tears, smile
muerta de frio|temblando de frio|con frio ; cara ; trembling, cold
muerta de risa|a carcajadas|riendo a carcajadas ; cara ; laughing, open mouth
con cara de culo|mala cara|cara de pocos amigos ; cara ; annoyed, frown
muerta de sueno|con sueno ; cara ; sleepy, half-closed eyes
lengua afuera|sacando la lengua ; cara ; tongue out
recien levantada|recien despierta ; pose ; waking up, messy hair
sin nadie atras|sin gente atras|sin nadie en el fondo|sin gente en el fondo|sin nadie mas|sin otra gente|sin nadie alrededor|sin gente alrededor|sola ; sujeto ; solo
manos atras de la espalda|manos detras de la espalda|manos en la espalda|manos atras|brazos atras ; pose ; arms behind back
manos en los bolsillos|manos en el bolsillo ; pose ; hands in pockets
brazos en jarra|manos en la cintura ; pose ; hands on own hips
agarrando la pollera|levantando la punta de la pollera ; pose ; skirt hold
contra la pared|contra una pared ; pose ; against wall
en brazos|a upa ; pose ; holding, carrying
escondida atras de un arbol|escondida detras de un arbol|escondida tras un arbol ; pose ; hiding, tree, peeking out
escondida|espiando|asomada ; pose ; hiding, peeking out
mirando por la ventana de un tren|mirando por la ventanilla ; pose ; looking outside, train interior, window
mano en la cadera|una mano en la cadera|mano en la cintura ; pose ; hand on own hip
sosteniendo un helado|la otra sosteniendo un helado|con un helado|helado en la mano|tomando un helado|comiendo un helado ; pose ; ice cream, ice cream cone, holding
callejero|callejera ; otro ; animal
ropa callejera|estilo callejero|vestida de calle ; ropa ; streetwear
gato callejero|perro callejero ; otro ; stray cat, cat
dandole de comer a un gato|dando de comer a un gato|alimentando a un gato ; pose ; feeding, cat, holding food
gato en brazos|gatito en brazos|gato a upa ; pose ; cat, holding cat, holding animal
perro en brazos|perrito en brazos|perro a upa ; pose ; dog, holding dog, holding animal
manejando|conduciendo ; pose ; driving
auto|coche|un auto ; otro ; car
auto deportivo|coche deportivo ; otro ; sports car, car
andando en bici|andando en bicicleta|en bici|en bicicleta|bici|bicicleta ; pose ; riding bicycle, bicycle
andando a caballo|a caballo ; pose ; horseback riding, horse
rezando|orando ; pose ; praying, own hands clasped
esperando ; pose ; waiting, standing
esperando el tren|esperando un tren ; pose ; waiting, train
tren|un tren ; otro ; train
hablando por celular|hablando por telefono|al telefono ; pose ; talking on phone, holding phone
mirando el celular|con el celular|usando el celular ; pose ; looking at phone, holding phone
celular|telefono ; otro ; smartphone
jugando a la compu|jugando en la compu|en la compu|usando la compu ; pose ; computer, playing games
compu|computadora ; otro ; computer
jugando a la play|jugando videojuegos|jugando jueguitos ; pose ; playing games, holding controller
haciendo ejercicio|entrenando ; pose ; exercising, sweat
lavando los platos ; pose ; sink, plate
barriendo ; pose ; sweeping, holding broom
regando las plantas|regando ; pose ; watering can, plant
peinando ; pose ; brushing own hair, holding hairbrush
patinando ; pose ; skating
meditando ; pose ; meditation, lotus position
festejando ; pose ; cheering, arms up
trepando ; pose ; climbing
flotando ; pose ; floating
soplando ; pose ; blowing
temblando ; cara ; trembling
tomando mate|un mate|mate ; pose ; drinking, holding cup, drinking straw
tomando un cafe|tomando cafe|cafe con leche ; pose ; drinking, coffee, holding cup
hamburguesa|una hamburguesa ; pose ; burger
pancho|un pancho ; pose ; hot dog
papas fritas ; pose ; french fries
pochoclo|pochoclos ; pose ; popcorn
torta|una torta ; pose ; cake
masitas|galletitas ; pose ; cookie
alfajor|un alfajor ; pose ; cookie, chocolate
gaseosa|una gaseosa|coca ; pose ; soda
chupetin ; pose ; lollipop
siesta|durmiendo la siesta|durmiendo una siesta ; pose ; sleeping, closed eyes
abajo de un arbol|debajo de un arbol|bajo un arbol|al lado de un arbol|arbol|un arbol ; fondo ; tree, under tree
charco|un charco|charcos ; fondo ; puddle
debajo del agua|abajo del agua|bajo el agua ; fondo ; underwater
vereda|en la vereda ; fondo ; sidewalk, street
plaza|en la plaza|en una plaza ; fondo ; park, outdoors
pieza|habitacion|cuarto|dormitorio|en su pieza|en su cuarto ; fondo ; bedroom
living|comedor ; fondo ; living room
pileta|en la pileta|pileta de natacion ; fondo ; pool
quincho|parrilla|asado|haciendo un asado ; fondo ; grill, food, outdoors
colectivo|en un colectivo|en el colectivo|micro|bondi|omnibus ; fondo ; bus interior, bus
subte|en el subte ; fondo ; train interior, subway
kiosco|quiosco|almacen ; fondo ; convenience store, shop
cancha|en la cancha ; fondo ; stadium, soccer field
boliche|en un boliche ; fondo ; nightclub, neon lights
ruta|en la ruta ; fondo ; road
luces de colores|luces de color ; luz ; stage lights, colorful
fondo borroso|fondo desenfocado|fondo difuminado|fondo fuera de foco ; camara ; blurry background, depth of field
fondo liso|fondo simple|fondo vacio ; fondo ; simple background
mas de cerca|mas cerca|bien de cerca|de cerca|primer plano ; camara ; close-up, portrait
mas de lejos|mas lejos|bien de lejos|de lejos|desde lejos ; camara ; wide shot, full body
los pies|se le vean los pies|hasta los pies|entera|toda entera|de pies a cabeza ; camara ; full body
de la cintura para arriba|hasta la cintura|medio cuerpo ; camara ; upper body
de costado|de perfil ; camara ; from side, profile
manana temprano|a la manana|a la mananita|de manana ; luz ; morning, sunlight
de tardecita|a la tardecita|al caer la tarde|tardecita ; luz ; evening, sunset
de madrugada|a la madrugada ; luz ; night, dawn
de dia|a la tarde|al mediodia ; luz ; day, sunlight
pollera|una pollera ; ropa ; skirt
pollera corta|pollerita|minifalda ; ropa ; miniskirt
remera|una remera|playera ; ropa ; t-shirt
remera sin mangas|musculosa ; ropa ; tank top
buzo|un buzo|canguro ; ropa ; hoodie
capucha puesta|la capucha puesta|con capucha ; ropa ; hood up
campera|una campera|chaqueta ; ropa ; jacket
campera de jean|chaqueta de jean ; ropa ; denim jacket
campera de cuero|chaqueta de cuero ; ropa ; leather jacket
campera inflable ; ropa ; down jacket
tapado|un tapado|sobretodo ; ropa ; coat
pulover|sueter ; ropa ; sweater
short de jean|shorts de jean|shorcito de jean ; ropa ; denim shorts
jean|jeans|un jean|vaquero|vaqueros ; ropa ; jeans
calza|calzas ; ropa ; leggings
jogging|joggin|pantalon de jogging ; ropa ; track pants
zapatillas|unas zapatillas ; ropa ; sneakers
ojotas|chancletas|chinelas ; ropa ; flip-flops
borcegos|borcegui|borceguies ; ropa ; combat boots
medias largas|medias altas|medias hasta el muslo ; ropa ; thighhighs
medias hasta la rodilla|medias tres cuartos ; ropa ; kneehighs
medias cortas|soquetes|medias ; ropa ; socks
medias de red ; ropa ; fishnet pantyhose
cancan|medibachas|medias largas finas ; ropa ; pantyhose
malla|una malla|traje de bano|malla enteriza ; ropa ; one-piece swimsuit
anteojos|lentes|gafas ; cara ; glasses
anteojos de sol|lentes de sol|gafas de sol ; cara ; sunglasses
aros|aritos ; ropa ; earrings
collar|collarcito|cadenita ; ropa ; necklace
cartera ; ropa ; handbag
mochila ; ropa ; backpack
gorra|una gorra|visera ; ropa ; baseball cap
gorro de lana|gorrito de lana ; ropa ; beanie
mono en el pelo|un mono en el pelo|mono ; ropa ; hair bow
pelo atado|cabello atado|pelo recogido ; pelo ; hair up, ponytail
pelo suelto|cabello suelto ; pelo ; hair down
dos colitas|colitas|dos coletas ; pelo ; twintails
colita|colita de caballo|cola de caballo ; pelo ; ponytail
trenza|una trenza ; pelo ; single braid
trenzas|dos trenzas ; pelo ; twin braids
rodete|un rodete ; pelo ; hair bun
rodetes|dos rodetes ; pelo ; double bun
flequillo ; pelo ; blunt bangs
fideos|unos fideos|tallarines ; pose ; noodles
pizza|una pizza ; pose ; pizza
ensalada ; pose ; salad
sopa ; pose ; soup
pan|sanguche|sandwich ; pose ; bread, sandwich
frutilla|frutillas ; pose ; strawberry
manzana ; pose ; apple
sandia ; pose ; watermelon
chocolate ; pose ; chocolate
vino|copa de vino|tomando vino ; pose ; wine glass, drinking glass
tomando sol|tomar sol ; pose ; sunbathing, lying, sunlight
sillon|en el sillon|sofa|en el sofa ; fondo ; couch
manta|frazada|una manta|una frazada|tapada con una manta ; pose ; blanket
almohada|abrazando una almohada ; pose ; pillow, pillow hug
de espalda|de espaldas ; camara ; from behind
de frente ; camara ; straight-on, looking at viewer
pelo al viento|cabello al viento ; pelo ; floating hair, wind
panuelo|un panuelo|panuelo en el cuello ; ropa ; bandana, neckerchief
aureola|una aureola ; pelo ; halo
cartel|un cartel|sosteniendo un cartel ; pose ; holding sign, sign
fumando|fumando un cigarrillo|un cigarrillo ; pose ; smoking, cigarette
empapada|toda mojada|mojada ; cara ; wet, wet hair, wet clothes
lloviendo fuerte|lluvia fuerte|a cantaros ; luz ; rain, storm
levantando los brazos|brazos levantados|brazos arriba|manos arriba ; pose ; arms up
levantando un brazo|brazo levantado|mano levantada|levantando la mano ; pose ; arm up
levantando pesas|pesas|haciendo pesas ; pose ; weightlifting, dumbbell
gimnasio|en el gimnasio|gym ; fondo ; gym
sacando la basura|bolsa de basura|basura ; pose ; trash bag
burbujas de jabon|haciendo burbujas de jabon|haciendo burbujas|burbujas ; efectos ; bubble, blowing bubbles
atando los cordones|atandose los cordones|cordones ; pose ; tying footwear, shoelaces
bolsas de compras|bolsas|haciendo compras|de compras ; pose ; shopping bag, holding bag
shopping|en el shopping|centro comercial ; fondo ; mall, shop, indoors
supermercado|en el super|super ; fondo ; supermarket
gorro de papa noel|gorrito de papa noel ; ropa ; santa hat
estornudando ; cara ; sneezing
tapando la boca|tapando la boca con la mano|mano en la boca ; pose ; covering own mouth
tapando la cara|tapando los ojos ; pose ; covering face
puno en alto|puno arriba ; pose ; raised fist, clenched hand
puno cerrado|punos cerrados ; pose ; clenched hand
en la mano ; pose ; holding
rosa en la mano|con una rosa|una rosa ; pose ; holding flower, rose
flor en la mano|una flor en la mano ; pose ; holding flower
flor en el pelo|una flor en el pelo ; pelo ; hair flower
linterna|una linterna ; pose ; flashlight
farol|un farol ; pose ; lantern
globo|globos ; pose ; balloon
regalo|un regalo ; pose ; gift, holding gift
vela|velas ; luz ; candle, candlelight
sacando una foto|sacando fotos|camara de fotos ; pose ; holding camera, camera
abriendo una puerta|puerta ; fondo ; door
escalera|escaleras|en la escalera ; fondo ; stairs
techo|en el techo|terraza|azotea ; fondo ; rooftop
jardin|en el jardin|patio|en el patio ; fondo ; garden, outdoors
pasillo ; fondo ; hallway
biblioteca|en la biblioteca ; fondo ; library
hospital ; fondo ; hospital
aeropuerto ; fondo ; airport
cementerio ; fondo ; graveyard
desierto ; fondo ; desert
campo|en el campo ; fondo ; field, grass
estacion ; fondo ; train station
arcoiris en el cielo|un arcoiris ; luz ; rainbow
apuntando con un arma|apuntando ; pose ; aiming, gun
disparando ; pose ; firing, gun
arco y flecha ; pose ; bow (weapon), arrow (projectile), aiming
acariciando un gato|acariciando al gato ; pose ; petting, cat
acariciando un perro|acariciando al perro ; pose ; petting, dog
maquillando|pintandose los labios ; pose ; applying makeup, lipstick
en cuclillas|agachada ; pose ; squatting
en puntas de pie ; pose ; tiptoes
gateando|en cuatro patas ; pose ; crawling, all fours
de rodillas ; pose ; kneeling
boca abajo ; pose ; on stomach
boca arriba ; pose ; on back
de la mano|agarrados de la mano ; pose ; holding hands
haciendo un corazon|corazon con las manos ; pose ; heart hands
pulgar arriba ; pose ; thumbs up
senalando ; pose ; pointing
senalando al espectador ; pose ; pointing at viewer
saludando al espectador ; pose ; waving, looking at viewer
contenta|re contenta|feliz|muy feliz ; cara ; happy, smile
triste|re triste ; cara ; sad, frown
ojos llorosos ; cara ; tearing up
asustada|con miedo|muerta de miedo ; cara ; scared
aburrida ; cara ; bored
cansada|agotada ; cara ; exhausted, sweat
nerviosa ; cara ; nervous, sweatdrop
borracha ; cara ; drunk, blush
salon|salon grande|un salon ; fondo ; ballroom, indoors
saco|un saco|blazer ; ropa ; blazer
pantalon cargo|pantalones cargo ; ropa ; cargo pants
arena|en la arena ; fondo ; sand, beach
capucha|una capucha ; ropa ; hood
apoyando la cabeza en la mano|cabeza apoyada en la mano ; pose ; head rest
tejiendo ; pose ; knitting, yarn
tejiendo una bufanda|tejiendo un pulover|tejiendo un gorro ; pose ; knitting, yarn, knitting needle
lavando la ropa|colgando la ropa|tendiendo la ropa ; pose ; laundry, clothesline
planchando|planchando la ropa|planchando una camisa ; pose ; ironing
mirando el atardecer|mirando la puesta de sol ; fondo ; sunset, looking afar
mirando la luna ; fondo ; moon, looking up
mirando la tele|mirando television|viendo la tele ; pose ; watching television, television
mirando una pelicula|viendo una pelicula ; pose ; watching television, dark
carteles de neon|cartel de neon|luces de neon ; fondo ; neon lights, sign
chimenea|al lado de la chimenea|hogar a lena ; fondo ; fireplace
sushi ; pose ; sushi
palitos|palitos chinos ; pose ; chopsticks
ramen ; pose ; ramen, bowl
panqueques ; pose ; pancake
huevo|huevos ; pose ; egg
queso ; pose ; cheese
jugo|un jugo|exprimido ; pose ; juice, drinking glass
leche ; pose ; milk
agua mineral|botella de agua|botella ; pose ; water bottle
tirada|tirado|echada ; pose ; lying
labios pintados|labios rojos ; cara ; red lips, lipstick
vincha|una vincha ; ropa ; hairband
hebilla|hebillas ; pelo ; hairclip
guantes sin dedos|mitones ; ropa ; fingerless gloves
guantes largos ; ropa ; elbow gloves
corpino|corpino deportivo ; ropa ; sports bra
pantuflas ; ropa ; slippers
sandalias ; ropa ; sandals
tacos|tacos altos|zapatos de taco ; ropa ; high heels
botas de lluvia ; ropa ; rubber boots
piloto|impermeable ; ropa ; raincoat
chaleco ; ropa ; vest
corbata ; ropa ; necktie
corbatin|mono en el cuello ; ropa ; bowtie
enterito|jardinero de jean ; ropa ; overalls
pijama|piyama ; ropa ; pajamas
bata ; ropa ; bathrobe
reloj|reloj pulsera ; ropa ; wristwatch
pulsera|pulseras ; ropa ; bracelet
anillo|anillos ; ropa ; ring
barbijo|tapabocas ; cara ; mask, mouth mask
curita ; cara ; bandaid
vendas|vendada ; ropa ; bandages
tatuaje|tatuajes ; cara ; tattoo
pecas ; cara ; freckles
colmillo|colmillitos ; cara ; fang
puchero|haciendo puchero ; cara ; pout
sonrisa picara|picara ; cara ; smirk
hamaca paraguaya ; pose ; hammock
hamaca|hamacandose|en la hamaca ; pose ; swing
tobogan ; fondo ; slide
calesita ; fondo ; carousel
vuelta al mundo ; fondo ; ferris wheel
parque de diversiones ; fondo ; amusement park
zoologico ; fondo ; zoo
cine|en el cine ; fondo ; movie theater
teatro ; fondo ; theater
restaurante|en un restaurante ; fondo ; restaurant
escritorio|en el escritorio|arriba del escritorio ; fondo ; desk
mesa|en la mesa|arriba de la mesa ; fondo ; table
silla|en una silla ; fondo ; chair
ventana|al lado de la ventana ; fondo ; window
cortina|cortinas ; fondo ; curtains
espejo|frente al espejo|mirandose al espejo ; fondo ; mirror, reflection
ducha|en la ducha|duchandose ; fondo ; shower (place)
lavadero|lavarropas ; fondo ; washing machine
heladera ; fondo ; refrigerator
granja ; fondo ; farm
establo ; fondo ; stable
lago|en un lago ; fondo ; lake
puente|en un puente ; fondo ; bridge
puerto ; fondo ; harbor
esquina ; fondo ; street, crosswalk
semaforo ; fondo ; traffic light
rascacielos|edificios ; fondo ; skyscraper, building
tokio|en tokio ; fondo ; tokyo (city), city
paris|en paris ; fondo ; eiffel tower, paris
avion|en un avion ; fondo ; airplane interior, airplane
cielo ; fondo ; sky
girasoles|campo de girasoles ; fondo ; sunflower, sunflower field
nieve cayendo|nevando ; luz ; snowing, snow
tormenta|rayos|relampagos ; luz ; storm, lightning
acariciando ; pose ; petting
abrazando la almohada ; pose ; pillow hug
abrazando las rodillas|abrazandose las rodillas ; pose ; hugging own legs, knees up
mano en el pelo|tocandose el pelo ; pose ; hand in own hair
mano en el pecho ; pose ; hand on own chest
mano extendida|estirando la mano|dando la mano ; pose ; outstretched hand, reaching
dedo en la boca|haciendo silencio|shh ; pose ; finger to mouth, shushing
piernas abiertas ; pose ; spread legs
una pierna levantada|pierna levantada ; pose ; leg up
reverencia|haciendo una reverencia ; pose ; bowing
karaoke ; fondo ; karaoke
piano|tocando el piano ; pose ; piano, playing piano
violin|tocando el violin ; pose ; violin
bateria|tocando la bateria ; pose ; drum set, drumsticks
pelota|una pelota ; pose ; ball
futbol|jugando al futbol|pelota de futbol ; pose ; soccer ball, soccer
basquet|jugando al basquet ; pose ; basketball (object), basketball
tenis|jugando al tenis ; pose ; tennis racket, tennis
escoba ; pose ; broom
cuchillo ; pose ; knife
arma|pistola ; pose ; gun, handgun
varita|varita magica ; pose ; wand
magia|haciendo magia|tirando un hechizo ; efectos ; magic, casting spell
fuego|llamas ; efectos ; fire
brillos|brillitos ; efectos ; sparkle
petalos|petalos cayendo ; efectos ; petals, falling petals
corazones|corazoncitos ; efectos ; heart
humo ; efectos ; smoke
"""
