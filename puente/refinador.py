"""Refinador de prompts: un concepto escrito como sea («Romelia comiendo un helado en la playa al atardecer»)
→ prompt válido para el motor, con el personaje.

1) Personajes: los nombres de las fichas se detectan en el texto (y se devuelven para elegirlos con sus LoRA).
   Un nombre que no es ficha se busca en Danbooru (personaje + serie + rasgos más frecuentes).
2) Español → etiquetas de Danbooru con un diccionario propio (cantidad, pelo, ojos, ropa con color, poses,
   expresiones, lugares, luz, clima, cámara) y las opciones de Escena.
3) Lo que queda sin traducir: traductor web (español → inglés) y búsqueda de etiquetas en Danbooru.
   Sin conexión se trabaja solo con el diccionario.
4) Orden: estilo, sujeto (cantidad, ancla de edad, personaje), cara, pelo, ropa, pose, cámara, fondo, luz, efectos.

Anima entiende frases en inglés: además de las etiquetas recibe la frase traducida. Illustrious/NoobAI solo etiquetas.
"""
import html
import json
import re
import time
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from difflib import SequenceMatcher
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from puente import criollo
from puente.a_mano import lugar
from puente.danbooru import AGE_ANCHORS, AGENT, CHARACTER, COPYRIGHT, DanbooruError, lookup, name_guesses, to_tag
from puente.escena import CHARACTER_COUNT, SCENE_OPTIONS, correct, is_trait, to_danbooru
from puente.escena_danbooru import TAGS as SCENE_PHRASES
from puente.etiquetas import split
from puente.frases import STOP as ENGLISH_STOP, to_tags as phrase_tags

DANBOORU = "https://danbooru.donmai.us"
TRANSLATE = "https://translate.googleapis.com/translate_a/single"
TIMEOUT = 5
ORDER = ("estilo", "sujeto", "personaje", "cara", "pelo", "ropa", "pose", "camara", "fondo", "luz", "efectos", "otro")
_offline_until = 0.0
_translations = {}
_characters = {}


def plain(text):
    """minúsculas, sin tildes (la ñ queda como n), solo letras, números y espacios."""
    text = unicodedata.normalize("NFD", str(text).lower())
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return " ".join(re.findall(r"[a-z0-9:']+", text))


# ---------------------------------------------------------------------------------------------------------------
# Diccionario. Cada línea: formas separadas por | ; categoría ; etiquetas.
LEXICON_TEXT = """
sirena|una sirena ; pelo ; mermaid
traje espacial|traje de astronauta|astronauta ; ropa ; spacesuit
sin remera|sin camiseta|sin camisa ; ropa ; topless male
ojos vendados|con los ojos vendados|venda en los ojos ; cara ; blindfold
sin zapatos|descalza|descalzo|pies descalzos ; ropa ; barefoot
sombrero de paja ; ropa ; straw hat
barco|un barco ; fondo ; ship
bote ; fondo ; boat
fiesta|una fiesta ; fondo ; party
piso|en el piso|en el suelo ; fondo ; on floor
pasto|en el pasto|cesped|en el cesped ; fondo ; grass
cola|una cola ; pelo ; tail
carne ; pose ; meat
el te|tomando te|sirviendo te|tomando el te|taza de te ; pose ; tea, teacup
cerveza|tomando cerveza ; pose ; beer, beer mug
bar|en un bar ; fondo ; bar (place)
chica|una chica|muchacha|una muchacha|mujer|una mujer|joven|una joven|dama|senorita ; sujeto ; 1girl, solo
chico|un chico|muchacho|un muchacho|hombre|un hombre|caballero|senor ; sujeto ; 1boy, solo
pareja|una pareja ; sujeto ; couple
grupo|un grupo|amigas|amigos ; sujeto ; group
paisaje|sin personas|sin gente|nadie ; sujeto ; no humans, scenery
gato|un gato|gatito ; otro ; cat
perro|un perro|perrito|cachorro ; otro ; dog
conejo ; otro ; rabbit
pajaro|pajaros ; otro ; bird
mariposa|mariposas ; otro ; butterfly
dragon ; otro ; dragon
caballo ; otro ; horse
orejas de gato|orejas de gata|nekomimi ; pelo ; cat ears
orejas de zorro ; pelo ; fox ears
orejas de conejo|orejas de coneja ; pelo ; rabbit ears
cola de gato ; pelo ; cat tail
cola de zorro ; pelo ; fox tail
cuernos ; pelo ; horns
alas ; pelo ; wings
alas de angel ; pelo ; angel wings
alas de demonio ; pelo ; demon wings
halo ; pelo ; halo
elfa|elfo|orejas puntiagudas ; pelo ; elf, pointy ears
sonriendo|sonrie|sonriente|sonrisa|feliz|contenta|contento|alegre ; cara ; smile
sonrisa grande|sonriendo mucho|muy feliz ; cara ; smile, :d, open mouth
riendo|se rie|risa|carcajada ; cara ; laughing, open mouth
llorando|llora|lagrimas ; cara ; crying, tears
triste|tristeza|melancolica|melancolico ; cara ; sad
enojada|enojado|enfadada|enfadado|furiosa|furioso|molesta|molesto ; cara ; angry
seria|serio ; cara ; serious, closed mouth
sorprendida|sorprendido|asombrada|asombrado ; cara ; surprised, open mouth
sonrojada|sonrojado|ruborizada|ruborizado|avergonzada|avergonzado|timida|timido ; cara ; blush, embarrassed
guinando un ojo|guino|guinando ; cara ; one eye closed, wink
ojos cerrados|con los ojos cerrados ; cara ; closed eyes
dormida|dormido|durmiendo ; cara ; sleeping, closed eyes
asustada|asustado|con miedo ; cara ; scared
pensativa|pensativo|pensando ; cara ; thinking
aburrida|aburrido ; cara ; bored
cansada|cansado ; cara ; tired
confiada|confiado|presumida|presumido ; cara ; smug
decidida|decidido|determinada|determinado ; cara ; determined
sacando la lengua|lengua afuera ; cara ; tongue out
mirando al espectador|mirando a la camara|mira a la camara|mirandonos|mirando de frente ; cara ; looking at viewer
mirando hacia arriba|mirando arriba|mira al cielo|mirando el cielo ; cara ; looking up
mirando hacia abajo|mirando abajo ; cara ; looking down
mirando hacia atras|mirando atras ; cara ; looking back
mirando a otro lado|mirando a un lado ; cara ; looking away
maquillaje ; cara ; makeup
lapiz labial|labios rojos ; cara ; lipstick
pecas ; cara ; freckles
lentes|gafas|anteojos ; cara ; glasses
gafas de sol|lentes de sol|anteojos de sol ; cara ; sunglasses
parche en el ojo ; cara ; eyepatch
mascara|antifaz ; cara ; mask
pelo|cabello|melena ; pelo ; HAIR
ojos ; cara ; EYES
coleta|cola de caballo ; pelo ; ponytail
dos coletas|coletas ; pelo ; twintails
trenza ; pelo ; braid
trenzas|dos trenzas ; pelo ; twin braids
mono|rodete|chongo ; pelo ; hair bun
flequillo ; pelo ; bangs
pelo suelto ; pelo ; hair down
pelo recogido ; pelo ; hair up
calva|calvo ; pelo ; bald
vestido ; ropa ; dress
vestido de novia ; ropa ; wedding dress
vestido de fiesta|vestido de gala|vestido de noche ; ropa ; evening gown
vestido de verano ; ropa ; sundress
falda ; ropa ; skirt
minifalda ; ropa ; miniskirt
falda plisada ; ropa ; pleated skirt
camisa ; ropa ; shirt
camiseta|remera|playera ; ropa ; t-shirt
blusa ; ropa ; blouse
chaqueta|campera|chamarra ; ropa ; jacket
chaqueta de cuero|campera de cuero|chamarra de cuero ; ropa ; leather jacket
campera de jean|chaqueta de jean|chaqueta vaquera ; ropa ; denim jacket
pantalon de cuero|pantalones de cuero ; ropa ; leather pants
abrigo|tapado ; ropa ; coat
gabardina|trench ; ropa ; trench coat
sueter|jersey|pulover|chompa ; ropa ; sweater
sudadera|buzo con capucha|hoodie ; ropa ; hoodie
cardigan ; ropa ; cardigan
chaleco ; ropa ; vest
pantalon|pantalones ; ropa ; pants
jeans|vaqueros|pantalon de mezclilla ; ropa ; jeans
shorts|pantalones cortos|short ; ropa ; shorts
leggings|calzas ; ropa ; leggings
traje ; ropa ; suit
traje de bano|malla|banador ; ropa ; swimsuit
bikini ; ropa ; bikini
kimono ; ropa ; kimono
yukata ; ropa ; yukata
uniforme escolar|uniforme de colegio|uniforme de escuela ; ropa ; school uniform
marinera|uniforme de marinera ; ropa ; serafuku
uniforme militar ; ropa ; military uniform
uniforme ; ropa ; uniform
armadura ; ropa ; armor
capa ; ropa ; cape
manto ; ropa ; cloak
bufanda ; ropa ; scarf
corbata ; ropa ; necktie
lazo|mono de lazo|cinta ; ropa ; bow
liston ; ropa ; ribbon
sombrero ; ropa ; hat
gorra ; ropa ; baseball cap
gorro|gorro de lana ; ropa ; beanie
sombrero de bruja ; ropa ; witch hat
boina ; ropa ; beret
corona ; ropa ; crown
tiara ; ropa ; tiara
guantes ; ropa ; gloves
botas ; ropa ; boots
zapatos ; ropa ; shoes
zapatillas|tenis ; ropa ; sneakers
tacones|tacos altos ; ropa ; high heels
sandalias ; ropa ; sandals
descalza|descalzo ; ropa ; barefoot
medias|calcetas altas ; ropa ; thighhighs
pantimedias ; ropa ; pantyhose
calcetines|medias cortas ; ropa ; socks
delantal ; ropa ; apron
pijama|piyama ; ropa ; pajamas
camison ; ropa ; nightgown
bata ; ropa ; bathrobe
toalla|envuelta en una toalla ; ropa ; towel
ropa de maid|sirvienta|maid|mucama ; ropa ; maid
enfermera ; ropa ; nurse
bruja ; ropa ; witch
princesa ; ropa ; princess
caballera|caballero con armadura ; ropa ; knight
ropa casual|ropa informal ; ropa ; casual
ropa deportiva ; ropa ; sportswear
ropa de invierno ; ropa ; winter clothes
collar ; ropa ; necklace
aretes|pendientes|aros ; ropa ; earrings
pulsera ; ropa ; bracelet
anillo ; ropa ; ring
gargantilla ; ropa ; choker
mochila ; ropa ; backpack
bolso|cartera ; ropa ; handbag
desnuda|desnudo|sin ropa ; ropa ; nude
en topless|sin camiseta|sin sosten ; ropa ; topless
ropa interior ; ropa ; underwear
lenceria ; ropa ; lingerie
bragas|calzones|bombacha|panties ; ropa ; panties
sosten|corpino|brasier ; ropa ; bra
transparente ; ropa ; see-through
de pie|parada|parado ; pose ; standing
sentada|sentado|se sienta ; pose ; sitting
sentada en una silla|sentado en una silla ; pose ; sitting, chair
sentada en un banco|sentado en un banco ; pose ; sitting, bench
sentada en el suelo|sentado en el suelo ; pose ; sitting, on floor
acostada|acostado|tumbada|tumbado|recostada|recostado ; pose ; lying
boca arriba ; pose ; lying, on back
boca abajo ; pose ; lying, on stomach
de rodillas|arrodillada|arrodillado ; pose ; kneeling
en cuclillas|agachada|agachado ; pose ; squatting
caminando|camina|paseando ; pose ; walking
corriendo|corre ; pose ; running
saltando|salta ; pose ; jumping
bailando|baila ; pose ; dancing
cantando|canta ; pose ; singing, open mouth
volando|vuela ; pose ; flying
nadando ; pose ; swimming
peleando|luchando|combate ; pose ; fighting stance
estirandose ; pose ; stretching
apoyada|apoyado|inclinada|inclinado ; pose ; leaning
comiendo|come ; pose ; eating
bebiendo|tomando|toma ; pose ; drinking
leyendo|lee ; pose ; reading
escribiendo ; pose ; writing
dibujando|pintando ; pose ; drawing
cocinando ; pose ; cooking
estudiando ; pose ; studying
jugando ; pose ; playing
tocando la guitarra ; pose ; playing guitar, guitar
tocando el piano ; pose ; playing piano, piano
tocando el violin ; pose ; playing violin, violin
cantando con microfono|con un microfono ; pose ; singing, holding microphone
saludando|saluda|agitando la mano ; pose ; waving
senalando|apuntando con el dedo ; pose ; pointing
abrazando|abrazo|abraza ; pose ; hug
besando|beso|besa ; pose ; kiss
tomados de la mano|de la mano ; pose ; holding hands
brazos arriba|con los brazos arriba ; pose ; arms up
brazos cruzados ; pose ; crossed arms
manos en la cadera ; pose ; hands on own hips
mano en la cadera ; pose ; hand on hip
signo de paz|haciendo la v|v con los dedos ; pose ; peace sign, v
selfie|tomandose una selfie ; pose ; selfie
sosteniendo|con un|con una|lleva|llevando ; pose ; HOLD
espada|una espada ; pose ; sword
katana ; pose ; katana
moto|motocicleta ; pose ; motorcycle
columpio|hamaca ; pose ; swing
arco ; pose ; bow (weapon)
pistola|arma ; pose ; gun
baculo|vara magica|varita ; pose ; staff
paraguas|sombrilla ; pose ; umbrella
libro|un libro ; pose ; book
taza|una taza ; pose ; cup
taza de cafe|cafe ; pose ; coffee
taza de te ; pose ; tea, cup
tomando te|bebiendo te|te verde|te con leche ; pose ; drinking, tea, cup
helado|un helado ; pose ; ice cream
flor|una flor ; pose ; flower
ramo de flores ; pose ; bouquet
telefono|celular|movil ; pose ; phone
guitarra ; pose ; guitar
microfono ; pose ; microphone
pastel|torta ; pose ; cake
fresa|frutilla ; pose ; strawberry
manzana ; pose ; apple
peluche|osito de peluche ; pose ; stuffed toy, teddy bear
globo|globos ; pose ; balloon
linterna|farol ; pose ; lantern
primer plano|de cerca ; camara ; close-up
retrato ; camara ; portrait
plano medio|medio cuerpo|torso ; camara ; upper body
plano americano|hasta las rodillas ; camara ; cowboy shot
cuerpo entero|cuerpo completo ; camara ; full body
desde arriba|vista desde arriba|vista aerea ; camara ; from above
desde abajo|vista desde abajo|contrapicado ; camara ; from below
de perfil|de costado|de lado ; camara ; from side
de espaldas|desde atras ; camara ; from behind
angulo holandes|inclinada la camara ; camara ; dutch angle
plano general|a lo lejos|lejos ; camara ; wide shot
playa|en la playa|costa ; fondo ; beach, ocean
mar|oceano ; fondo ; ocean
bajo el agua ; fondo ; underwater
piscina|pileta|alberca ; fondo ; pool
bosque ; fondo ; forest
selva|jungla ; fondo ; jungle
montana|montanas ; fondo ; mountain
campo|pradera ; fondo ; field, grass
campo de flores|jardin de flores ; fondo ; flower field
jardin ; fondo ; garden
parque ; fondo ; park
ciudad ; fondo ; city, cityscape
calle ; fondo ; street
callejon ; fondo ; alley
azotea|terraza ; fondo ; rooftop
escuela|colegio|instituto ; fondo ; school
salon de clases|aula|clase ; fondo ; classroom
biblioteca ; fondo ; library
cafeteria|cafe bar|en un cafe|en el cafe ; fondo ; cafe
restaurante ; fondo ; restaurant
cocina ; fondo ; kitchen
dormitorio|habitacion|cuarto|recamara ; fondo ; bedroom
cama|en la cama ; fondo ; bed
bano ; fondo ; bathroom
banera|tina ; fondo ; bathtub
ducha ; fondo ; shower (place)
sala|living ; fondo ; living room
ventana|junto a la ventana|por la ventana ; fondo ; window
balcon ; fondo ; balcony
escaleras ; fondo ; stairs
tienda ; fondo ; shop
mercado ; fondo ; market
acuario ; fondo ; aquarium
invernadero ; fondo ; greenhouse
oficina ; fondo ; office
tren ; fondo ; train interior
estacion ; fondo ; train station
castillo ; fondo ; castle
palacio|salon de baile ; fondo ; ballroom
iglesia|catedral ; fondo ; church
templo|santuario ; fondo ; shrine
ruinas ; fondo ; ruins
desierto ; fondo ; desert
nieve|nevado ; fondo ; snow
lago ; fondo ; lake
rio ; fondo ; river
cascada ; fondo ; waterfall
puente ; fondo ; bridge
escenario|concierto ; fondo ; stage, concert
festival|feria ; fondo ; festival
fuegos artificiales ; fondo ; fireworks
espacio|espacio exterior ; fondo ; space
cielo ; fondo ; sky
nubes ; fondo ; cloud
campo de batalla|batalla ; fondo ; battlefield
fondo blanco ; fondo ; white background, simple background
fondo simple|fondo liso ; fondo ; simple background
fondo negro ; fondo ; black background, simple background
interior|adentro ; fondo ; indoors
exterior|afuera|al aire libre ; fondo ; outdoors
sakura|cerezos|flores de cerezo ; fondo ; cherry blossoms
atardecer|puesta de sol|al atardecer|ocaso ; luz ; sunset
amanecer ; luz ; sunrise
de dia|dia ; luz ; day
de noche|noche|nocturno|nocturna ; luz ; night
luna|luna llena ; luz ; moon, full moon
estrellas|cielo estrellado ; luz ; starry sky
lluvia|lloviendo|bajo la lluvia ; luz ; rain
nevando|nieve cayendo ; luz ; snowing
niebla ; luz ; fog
tormenta ; luz ; storm, lightning
viento|ventoso ; luz ; wind
sol|soleado|luz del sol ; luz ; sunlight
contraluz ; luz ; backlighting
luz suave ; luz ; soft lighting
luz dramatica ; luz ; dramatic lighting
luz cinematografica|cinematografica|cinematico ; luz ; cinematic lighting
neon|luces de neon ; luz ; neon lights
velas|luz de velas ; luz ; candlelight
hora dorada ; luz ; golden hour
primavera ; luz ; spring (season)
verano ; luz ; summer
otono ; luz ; autumn, autumn leaves
invierno ; luz ; winter
navidad ; luz ; christmas
halloween ; luz ; halloween
brillos|destellos ; efectos ; sparkle
petalos|petalos cayendo ; efectos ; falling petals
hojas cayendo ; efectos ; falling leaves
burbujas ; efectos ; bubble
magia|hechizo ; efectos ; magic
fuego|llamas ; efectos ; fire
desenfoque|fondo desenfocado ; efectos ; blurry background, depth of field
acuarela ; estilo ; watercolor (medium)
boceto ; estilo ; sketch
pixel art ; estilo ; pixel art
chibi ; estilo ; chibi
monocromo|blanco y negro ; estilo ; monochrome, greyscale
realista ; estilo ; realistic
"""

COLORS = {
    "rojo": "red", "roja": "red", "rojos": "red", "rojas": "red", "azul": "blue", "azules": "blue",
    "verde": "green", "verdes": "green", "amarillo": "yellow", "amarilla": "yellow", "amarillos": "yellow",
    "negro": "black", "negra": "black", "negros": "black", "negras": "black", "blanco": "white", "blanca": "white",
    "blancos": "white", "blancas": "white", "rosa": "pink", "rosado": "pink", "rosada": "pink", "rosas": "pink",
    "morado": "purple", "morada": "purple", "violeta": "purple", "purpura": "purple", "lila": "purple",
    "naranja": "orange", "anaranjado": "orange", "gris": "grey", "grises": "grey", "plateado": "silver",
    "plateada": "silver", "dorado": "gold", "dorada": "gold", "marron": "brown", "cafe": "brown", "castano": "brown",
    "castana": "brown", "celeste": "light blue", "celestes": "light blue", "turquesa": "aqua", "cian": "aqua",
    "aguamarina": "aqua", "rubio": "blonde", "rubia": "blonde", "pelirroja": "red", "pelirrojo": "red",
    "azul marino": "navy blue", "verde agua": "aqua", "azul oscuro": "dark blue", "azul claro": "light blue",
    "marrones": "brown", "naranjas": "orange", "turquesas": "aqua", "doradas": "gold", "dorados": "gold", "plateadas": "silver",
    "plateados": "silver", "moradas": "purple", "morados": "purple", "rosadas": "pink", "rosados": "pink", "violetas": "purple",
    "lilas": "purple", "beige": "beige", "crema": "beige", "fucsia": "pink", "bordo": "dark red", "salmon": "pink", "cremita": "beige",
    "multicolor": "multicolored", "arcoiris": "rainbow",
}
HAIR_MODS = {"largo": "long hair", "larga": "long hair", "muy largo": "very long hair", "corto": "short hair",
             "corta": "short hair", "mediano": "medium hair", "ondulado": "wavy hair", "rizado": "curly hair",
             "crespo": "curly hair", "lacio": "straight hair", "liso": "straight hair", "suelto": "hair down",
             "recogido": "hair up", "despeinado": "messy hair", "mojado": "wet hair"}
EYE_MODS = {"brillantes": "sparkling eyes", "grandes": "large eyes", "cerrados": "closed eyes",
            "heterocromaticos": "heterochromia", "rasgados": "narrowed eyes"}
# Personas: «rubia», «pelirroja» solas también dicen el color de pelo.
HAIR_ADJECTIVES = {"rubia": "blonde hair", "rubio": "blonde hair", "pelirroja": "red hair", "pelirrojo": "red hair",
                   "morena": "black hair", "moreno": "black hair", "castana": "brown hair", "castano": "brown hair",
                   "peliblanca": "white hair", "peliazul": "blue hair", "pelirrosa": "pink hair", "peliverde": "green hair",
                   "pelinegra": "black hair", "pelimorada": "purple hair", "peliplateada": "silver hair"}
NUMBERS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6}
WOMEN = {"chica", "chicas", "mujer", "mujeres", "muchacha", "muchachas", "jovenes", "amigas", "hermanas", "ninas"}
MEN = {"chico", "chicos", "hombre", "hombres", "muchacho", "muchachos", "amigos", "hermanos", "ninos"}
STOP = {"arriba", "vez", "alrededor", "entrando", "saliendo", "largas", "largos", "hecho", "hecha", "puesto", "puesta", "medio", "de", "del", "la", "el", "los", "las", "un", "una", "unos", "unas", "y", "e", "o", "en", "con", "por",
        "para", "a", "al", "que", "se", "su", "sus", "mientras", "esta", "estan", "esta", "muy", "mas", "pero",
        "como", "sobre", "bajo", "lo", "le", "les", "mi", "tu", "es", "son", "hay", "junto", "entre", "frente",
        "cerca", "dentro", "fuera", "hacia", "desde", "hasta", "sin", "tiene", "tienen", "lleva", "llevando",
        "usando", "usa", "viste", "vistiendo", "vestida", "vestido_", "estilo", "imagen", "foto", "dibujo",
        "anime", "tipo", "algo", "muy", "bien", "mucho", "mucha", "otra", "otro", "ella", "el", "ellos", "ellas",
        "mirando", "viendo", "haciendo", "estando", "yendo",
        "the", "a", "an", "of", "and", "with", "in", "on", "at", "to", "is", "are"}
CATEGORY = {"ropa": "ropa", "expresion": "cara", "pose": "pose", "fondo": "fondo", "contexto": "fondo",
            "camara": "camara", "luz": "luz", "clima": "luz", "paleta": "estilo", "efectos": "efectos"}
HAIR_TAG = re.compile(r"(^|_)(hair|bangs|ponytail|twintails|braids?|bun|sidelocks|ahoge|ears|horns|tail|wings|halo)($|_)")
EYE_TAG = re.compile(r"(^|_)(eyes|pupils|heterochromia)($|_)")


def _variants(form):
    """sentada → también sentado / sentadas / sentados (el diccionario está escrito en una sola forma)."""
    words = form.split()
    last = words[-1]
    out = {form}
    for a, b in (("a", "o"), ("o", "a")):
        if last.endswith(a) and len(last) > 3:
            out.add(" ".join(words[:-1] + [last[:-1] + b]))
    for item in list(out):
        tail = item.split()[-1]
        if tail[-1] in "aeo" and len(tail) > 3:
            out.add(item + "s")
    return out


# Lugares cuyo nombre en Escena solo se entiende con su grupo: «Playa · Con lluvia», «Bosque · De pinos»
DE_GRUPO = {"playa", "bosque", "selva", "cueva", "pueblo"}


def _build_lexicon():
    lexicon = {}
    # Opciones de Escena (sus nombres están en español): «Sentada», «Playa», «Contraluz»…
    for key, (_, options) in SCENE_OPTIONS.items():
        category = CATEGORY.get(key, "otro")
        for name, value in options.items():
            label = name.split("·")[-1]
            label = plain(re.sub(r"\(.*?\)", "", label))
            grupo = plain(name.split("·")[0]) if "·" in name else ""
            if grupo in DE_GRUPO and grupo not in label.split():   # «con lluvia» no es la playa: es «playa con lluvia»
                label = f"{grupo} {label}"
            if not label or "aleatori" in name.lower() or len(label.split()) > (7 if grupo in DE_GRUPO else 5) or not value.strip():
                continue
            for form in _variants(label):
                lexicon.setdefault(form, (category, value))
    exact, variants = {}, {}
    for line in [*criollo.DICCIONARIO.strip().splitlines(), *LEXICON_TEXT.strip().splitlines()]:
        forms, category, tags = (part.strip() for part in line.split(";"))
        for form in forms.split("|"):
            exact[plain(form)] = (category, tags)
            for variant in _variants(plain(form)):
                variants[variant] = (category, tags)
    # Lo escrito tal cual gana a una variante: «chica» (1girl) no la pisa la variante femenina de «chico» (1boy).
    lexicon.update(variants)
    lexicon.update(exact)
    return lexicon, set(lexicon) - set(variants) - set(exact)


LEXICON, SCENE_FORMS = _build_lexicon()
# Palabras comunes de las etiquetas del léxico («dress», «white»…): no nombran a una ficha aunque estén en su nombre.
# Solo las escritas en minúscula: «Hatsune Miku-inspired outfit» no convierte a «miku» en palabra común.
TAG_WORDS = {word for _, tags in LEXICON.values() for word in re.findall(r"\b[a-z]+\b", tags)}
MAX_WORDS = max(len(key.split()) for key in LEXICON)
# Palabras bien escritas, para enderezar las que tienen un error de tipeo («sentda»).
KNOWN = {word for key in LEXICON for word in key.split()} | set(COLORS) | set(HAIR_MODS) | set(EYE_MODS) | set(criollo.FORMAS)


# ---------------------------------------------------------------------------------------------------------------
# Web
def _online():
    return time.monotonic() >= _offline_until


def _offline():
    global _offline_until
    _offline_until = time.monotonic() + 300


# El traductor corta por su lado: con su «demasiadas consultas» (429) se apagaba también Danbooru y ningún personaje sin
# ficha se reconocía durante 5 minutos (23-12-2026).
_translator_until = 0.0
_failures = 0   # consultas a Danbooru que no se pudieron hacer: lo no encontrado por eso no se guarda como inexistente


def danbooru_failed(error):
    global _failures
    _failures += 1
    cause = error.__cause__ if isinstance(error, DanbooruError) and error.__cause__ else error
    if isinstance(cause, OSError) and not isinstance(cause, HTTPError):
        _offline()


def _get(url, params, timeout=TIMEOUT):
    for wait_s in (0.8, 2.0, None):
        try:
            with urlopen(Request(f"{url}?{urlencode(params)}", headers={"User-Agent": AGENT}), timeout=timeout) as response:
                return json.loads(response.read(2_000_000))
        except HTTPError as error:   # «demasiadas consultas» o un tropiezo del servidor: se reintenta en un momento
            if wait_s is None or url == TRANSLATE or error.code not in (429, 500, 502, 503):
                raise
            time.sleep(wait_s)


_suggestions = {}


def tag_title(tag):
    """hoshimachi_suisei → Hoshimachi Suisei; rem_(re:zero) → Rem (re:zero)."""
    name, _, rest = tag.partition("_(")
    title = " ".join(word[:1].upper() + word[1:] for word in name.split("_") if word)
    return f"{title} ({rest.rstrip(')').replace('_', ' ')})" if rest else title


CIVITAI = "https://civitai.com/api/v1/models"
# «Ayame (Kabaneri…) / 菖蒲 [Pony | IL]» → «Ayame»: el nombre del personaje es lo que va antes de la serie o el modelo.
CIVITAI_MODEL = re.compile(r"\b(?:XL|SDXL|SD\s?1\.5|1\.5|Pony|IL|Illustrious|NoobAI|Anima|LoRA|LyCORIS|Flux|"
                           r"v\d+(?:\.\d+)?)\b|&|\+", re.I)
CIVITAI_CUT = re.compile(r"[(\[|/【（「:：,]|\s[-–—~]\s|\s-|-\s|[^\x00-\u024f\s]")
_suggest_retry = {}   # por fuente: hasta cuándo no reintentar tras una falla (no depende del traductor ni de otras)


def _source_ok(source):
    return time.monotonic() >= _suggest_retry.get(source, 0.0)


def _source_failed(source):
    _suggest_retry[source] = time.monotonic() + 30


def _danbooru_suggestions(words):
    rows = _get(f"{DANBOORU}/tags.json", {"search[name_or_alias_matches]": "*" + "*".join(words) + "*",
                                          "search[category]": CHARACTER, "search[order]": "count",
                                          "search[post_count]": ">=20", "limit": 20,
                                          "only": "name,post_count"}, timeout=4)
    rows = [row for row in rows if isinstance(row, dict) and row.get("name")] if isinstance(rows, list) else []
    names = {row["name"] for row in rows}
    # hoshimachi_suisei_(1st_costume) o _(casual) son trajes del mismo personaje, no otro: se omiten.
    return [{"etiqueta": row["name"], "nombre": tag_title(row["name"]), "posts": row.get("post_count") or 0,
             "fuente": "danbooru"}
            for row in rows if row["name"].partition("_(")[0] not in names - {row["name"]}]


def _civitai_suggestions(words):
    """Personajes con LoRA en Civitai (los que Danbooru no tiene o escribe distinto)."""
    data = _get(CIVITAI, {"query": " ".join(words), "types": "LORA", "limit": 20, "nsfw": "true"}, timeout=4)
    found, seen = [], set()
    for item in data.get("items", []) if isinstance(data, dict) else []:
        tags = {str(tag).lower() for tag in item.get("tags") or []}
        if "character" not in tags:
            continue
        raw = CIVITAI_MODEL.sub(" ", str(item.get("name", "")))
        name = " ".join(CIVITAI_CUT.split(raw, 1)[0].split())
        key = plain(name)
        # «Yuki (Animates)», «Yuki Tsukumo [Jujutsu Kaisen]»: la serie corta entre paréntesis queda en el nombre
        # (sin ella «Yuki» no se distingue de las otras Yuki ni coincide con «yuki animates»)
        extra = re.search(r"[(\[]([^()\[\]]+)[)\]]", raw)
        extra = " ".join(extra.group(1).split()) if extra else ""
        if not (2 <= len(extra) <= 30 and all(ord(ch) <= 0x24F for ch in extra) and plain(extra)
                and plain(extra) not in key):
            extra = ""
        # el nombre de la serie («Sousou no Frieren») no es un personaje: lo dicen las etiquetas de la serie
        series = tags & {plain(tag) for tag in tags if len(tag.split()) >= 3}
        both = f"{key} {plain(extra)}"
        if (not key or (frozenset(key.split()), plain(extra)) in seen or len(name) > 40 or len(key.split()) > 4
                or key in series or not all(word in both for word in words)):
            continue
        seen.add((frozenset(key.split()), plain(extra)))   # «Suzuki Mikura» y «Mikura Suzuki» son la misma
        found.append({"etiqueta": "", "nombre": f"{name} ({extra})" if extra else name,
                      "posts": (item.get("stats") or {}).get("downloadCount") or 0, "fuente": "civitai"})
    return found


GOOGLE_SUGGEST = "https://www.google.com/complete/search"
# las sugerencias de Google traen fichas de entidades con descripción: solo las de personajes
GOOGLE_CHARACTER = re.compile(r"personaje|character|vtuber|virtual youtuber", re.I)


def _google_suggestions(words):
    """Personajes que Google reconoce como entidad («Frieren · Personaje de ficción»), con lo escrito y con
    «personaje» al final (así aparece «Rem» entre los remedios caseros)."""
    found, seen = [], set()
    for query in (" ".join(words), " ".join(words) + " personaje"):
        request = Request(f"{GOOGLE_SUGGEST}?{urlencode({'client': 'gws-wiz', 'hl': 'es', 'q': query})}",
                          headers={"User-Agent": AGENT})
        with urlopen(request, timeout=3) as response:
            text = response.read(500_000).decode("utf-8", "replace")
        for item in json.loads(text[text.index("(") + 1:text.rindex(")")])[0]:
            info = item[3] if len(item) > 3 and isinstance(item[3], dict) else {}
            name, about = html.unescape(str(info.get("zh") or "")).strip(), str(info.get("zi") or "")
            key = plain(name)
            if (not key or key in seen or not GOOGLE_CHARACTER.search(about) or len(name) > 40
                    or not all(any(part.startswith(word) for part in key.split()) for word in words)):
                continue
            seen.add(key)
            found.append({"etiqueta": "", "nombre": name, "posts": 0, "fuente": "google", "serie": about})
    return found


ANILIST = "https://graphql.anilist.co"
SUGGESTIONS_DEADLINE = 5   # segundos para juntar las sugerencias de todas las fuentes
ANILIST_QUERY = ("query($s:String){Page(perPage:15){characters(search:$s,sort:[FAVOURITES_DESC]){"
                 "name{full} favourites media(perPage:1,sort:POPULARITY_DESC){nodes{title{romaji}}}}}}")


def _anilist_suggestions(words):
    """Personajes de anime, manga y juegos de AniList (la base más completa con nombres y series)."""
    body = json.dumps({"query": ANILIST_QUERY, "variables": {"s": " ".join(words)}}).encode()
    request = Request(ANILIST, data=body, headers={"User-Agent": AGENT, "Content-Type": "application/json",
                                                   "Accept": "application/json"})
    with urlopen(request, timeout=4) as response:
        data = json.loads(response.read(2_000_000))
    found = []
    for item in ((data.get("data") or {}).get("Page") or {}).get("characters") or []:
        name = " ".join(str((item.get("name") or {}).get("full") or "").split())
        key = plain(name)
        # AniList también encuentra por la serie («suis» → Suletta, de «Suisei no Majo»): solo los que se llaman así
        # y cada palabra escrita es el comienzo de una del nombre («rem» no trae a «Fremy»)
        if not key or (item.get("favourites") or 0) < 30 or not all(
                any(part.startswith(word) for part in key.split()) for word in words):
            continue
        media = ((item.get("media") or {}).get("nodes") or [{}])[0] or {}
        series = str((media.get("title") or {}).get("romaji") or "")
        found.append({"etiqueta": "", "nombre": name, "posts": item.get("favourites") or 0,
                      "fuente": "anilist", "serie": series})
    return found


def _same_name(a, b):
    """«Kuroko Shirai» = «Shirai Kuroko», «Kuroko Shira» ≈ «Shirai Kuroko», «Asuka Langley Soryu» ≈
    «Souryuu Asuka Langley»: mismas palabras en cualquier orden, con diferencias de romanización."""
    series_a, series_b = plain(a.partition(" (")[2]), plain(b.partition(" (")[2])
    if series_a and series_b and series_a != series_b:   # «Yuki (Animates)» no es «Yuki (Chaos Zero Nightmare)»
        return False
    short, long_ = sorted((plain(a.partition(" (")[0]).split(), plain(b.partition(" (")[0]).split()), key=len)
    if not short or (len(short) == 1 and len(long_) > 1 and short[0] not in long_):
        return False
    misses = sum(not any(x == y or (len(x) >= 3 and (y.startswith(x) or x.startswith(y)))
                         or SequenceMatcher(None, x, y).ratio() >= 0.8 for y in long_) for x in short)
    return misses == 0 or (misses == 1 and len(short) >= 3)   # «Sohryu» / «Souryuu» con el resto igual


SERIES_GENERIC = {"original", "virtual_youtuber", "indie_virtual_youtuber", "real_life"}
SERIES_SMALL = {"no", "wo", "ni", "ga", "to", "de", "wa", "na", "e", "kara", "the", "of", "a", "an", "and", "in", "to"}
NAME_LIMIT = 60   # lo que entra en la cola de Automático
_series = {}   # etiqueta de Danbooru → serie («frieren» → «Sousou no Frieren»), "" si no tiene


def series_title(tag):
    """sousou_no_frieren → Sousou no Frieren; re:zero_kara_hajimeru… → Re:Zero kara Hajimeru…"""
    words = tag.replace("_(series)", "").replace("_", " ").split()
    out = []
    for i, word in enumerate(words):
        word = ":".join(part[:1].upper() + part[1:] for part in word.split(":"))
        out.append(word.lower() if i and word.lower() in SERIES_SMALL else word)
    return " ".join(out)


def _danbooru_series(tag):
    """La serie o franquicia del personaje: el copyright que acompaña a la mayoría de sus imágenes."""
    if tag not in _series:
        data = _get(f"{DANBOORU}/related_tag.json", {"query": tag, "category": "copyright", "limit": 5}, timeout=3)
        rows = data.get("related_tags") or [] if isinstance(data, dict) else []
        top = next((row["tag"]["name"] for row in rows if isinstance(row, dict) and row.get("tag")
                    and row["tag"].get("name") not in SERIES_GENERIC and (row.get("frequency") or 0) >= 0.3), "")
        _series[tag] = series_title(top) if top else ""
    return _series[tag]


def with_series(rows, deadline=3):
    """Cada sugerencia con su serie entre paréntesis («Frieren (Sousou no Frieren)», «Hoshimachi Suisei
    (Hololive)»): así la búsqueda de imágenes trae ese personaje y no otro con el mismo nombre. La serie sale del
    nombre de Danbooru, de AniList o, si no, del copyright más común en Danbooru. Devuelve si alguna no llegó."""
    anilist = [row for row in rows if row.get("fuente") == "anilist" and row.get("serie")]
    pending = {}
    for row in rows:
        if "(" in row["nombre"]:
            if row.get("fuente") == "danbooru":   # «Fern (sousou no frieren)» → «Fern (Sousou no Frieren)»
                name, _, rest = row["nombre"].partition(" (")
                row["nombre"] = name + "".join(f" ({series_title(part.rstrip(')').replace(' ', '_'))})"
                                               for part in rest.split(" ("))
            continue
        twin = row if row in anilist else next((r for r in anilist if _same_name(r["nombre"], row["nombre"])), None)
        if twin:
            row["serie_nombre"] = twin["serie"]
        else:
            pending[id(row)] = row.get("etiqueta") or "_".join(plain(row["nombre"]).split())
    missing = False
    if pending:
        pool = ThreadPoolExecutor(min(len(pending), 8))
        jobs = {key: pool.submit(_danbooru_series, tag) for key, tag in pending.items() if _source_ok("danbooru")}
        wait(jobs.values(), timeout=deadline)
        pool.shutdown(wait=False)
        for row in rows:
            job = jobs.get(id(row))
            if job is None:
                missing = missing or id(row) in pending
                continue
            try:
                row["serie_nombre"] = job.result() if job.done() else ""
                missing = missing or not job.done()
            except (HTTPError, URLError, TimeoutError, OSError, ValueError, TypeError, AttributeError, KeyError):
                missing = True
    for row in rows:
        series = row.pop("serie_nombre", "")
        if len(row["nombre"]) + len(series) + 3 > NAME_LIMIT:
            # «Kaguya-sama wa Kokurasetai ~Tensai-tachi…~» → «Kaguya-sama wa Kokurasetai»: la cola entra en 60
            series = re.split(r" ~| - | \(", series)[0].strip()
        if series and plain(series) not in plain(row["nombre"]) and len(row["nombre"]) + len(series) + 3 <= NAME_LIMIT:
            row["nombre"] = f"{row['nombre']} ({series})"
    return missing


def suggestion_detail(row):
    if row.get("fuente") == "civitai":
        return "LoRA en Civitai"
    if row.get("fuente") == "google":
        return "Google"
    if row.get("fuente") == "anilist":
        series = row.get("serie") or ""
        return "AniList" + (f" · {series[:28]}…" if len(series) > 30 else f" · {series}" if series else "")
    return f"{row['posts']:,} imágenes".replace(",", ".")


def character_suggestions(text, limit=8):
    """Personajes cuyo nombre o alias contiene las palabras escritas: los de Danbooru más conocidos primero y
    después los de AniList, los que tienen LoRA en Civitai y los que Google reconoce (que Danbooru no trae):
    [{"etiqueta", "nombre", "posts", "fuente"}], el nombre con su serie entre paréntesis. Sin conexión o con menos de 2 letras devuelve []."""
    words = plain(text).replace(":", " ").split()
    key = " ".join(words)
    if len(key) < 2:
        return []
    if key in _suggestions:
        return _suggestions[key][:limit]
    sources = {"danbooru": _danbooru_suggestions, "anilist": _anilist_suggestions, "civitai": _civitai_suggestions,
               "google": _google_suggestions}
    results, failed = {}, False
    # todas a la vez y con tope total: una fuente lenta no deja la lista esperando (lo suyo se ignora esta vez)
    pool = ThreadPoolExecutor(len(sources))
    jobs = {name: pool.submit(fetch, words) for name, fetch in sources.items() if _source_ok(name)}
    wait(jobs.values(), timeout=SUGGESTIONS_DEADLINE)
    pool.shutdown(wait=False)
    for name, job in jobs.items():
        if not job.done():
            failed = True
            continue
        try:
            results[name] = job.result()
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, TypeError, AttributeError):
            _source_failed(name)
            failed = True
    danbooru = results.get("danbooru", [])
    # «Ayame Nakiri» de Civitai es «Nakiri Ayame» de Danbooru: mismo personaje si tiene las mismas palabras
    # (aunque cambie la romanización) y «Miku» ya está en «Hatsune Miku»; «Sousou no Frieren» es la serie de
    # «Fern (sousou no frieren)». Danbooru va primero porque su nombre sirve tal cual como etiqueta.
    series = {plain(part.rstrip(")")) for row in danbooru for part in row["nombre"].split(" (")[1:]}
    found = list(danbooru)
    extra = []
    for source, room in (("civitai", 2), ("google", 2), ("anilist", 2)):
        added = 0
        for row in results.get(source, []):
            if plain(row["nombre"]) in series or any(_same_name(row["nombre"], other["nombre"]) for other in found + extra):
                continue
            extra.append(row)
            added += 1
            if added >= room + limit:
                break
    # lugar asegurado para Civitai, Google y AniList (hasta 2 cada uno, en ese orden); el resto, Danbooru
    reserved = [row for source in ("civitai", "google", "anilist")
                for row in [row for row in extra if row["fuente"] == source][:2]]
    reserved = reserved[:max(limit // 2 + 1, 1)]
    top = max(limit - len(reserved), 0)
    found = danbooru[:top] + reserved + danbooru[top:] + [row for row in extra if row not in reserved]
    # la serie solo para las que se muestran: cada una es una consulta más
    failed = with_series(found[:limit]) or failed
    if not failed:   # con una fuente caída no se guarda: al volver se pide de nuevo
        if len(_suggestions) > 500:
            _suggestions.clear()
        _suggestions[key] = found
    return found[:limit]


def translate(text):
    """Español → inglés con el traductor web. Sin conexión devuelve ''."""
    global _translator_until
    text = text.strip()
    if text in _translations:
        return _translations[text]
    if not text or time.monotonic() < _translator_until:
        return ""
    try:
        # con «auto», «fiesta», «barco» o «cola» sueltas pasaban por otro idioma y volvían sin traducir
        data = _get(TRANSLATE, {"client": "gtx", "sl": "es" if all(ord(c) < 0x250 for c in text) else "auto", "tl": "en", "dt": "t", "q": text[:500]})
        result = "".join(chunk[0] for chunk in data[0] if chunk and chunk[0]).strip()
    except (HTTPError, URLError, TimeoutError, OSError, ValueError, IndexError, TypeError):
        _translator_until = time.monotonic() + 300
        return ""
    _translations[text] = result
    return result


# Versiones de un personaje con año (Snow Miku 2027, Racing Miku 2025, Magical Mirai Miku 2024): en Danbooru cada una
# es su propia etiqueta, «yuki_miku_(2027)», que implica la general (yuki_miku → hatsune_miku). Con el año escrito hay
# que entrenar ESA versión: el nombre solo trae todos los diseños mezclados (18-12-2026, Hatsune Miku Snow 2027).
YEAR = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
VERSION_WORDS = {"snow": "yuki", "nieve": "yuki"}   # Danbooru usa el nombre japonés: Snow Miku es yuki_miku
VERSION_MIN = 5     # imágenes mínimas de la etiqueta de la versión (las nuevas tienen pocas)
COMPANION = 0.2     # otro «personaje» en esta parte de las imágenes solas de una versión es su mascota (rabbit_yukine)


# Lo que eligió el usuario en la lista de nombres: «Hatsune Miku Snow 2027 [yuki_miku_(2027)]» es ese nombre para la
# ficha y esa etiqueta de Danbooru, sin volver a adivinar.
CHOSEN = re.compile(r"^(.*?)\s*\[([a-z0-9_():.'!+-]*[_(][a-z0-9_():.'!+-]*)\]\s*$")


def chosen_tag(text):
    """(nombre, etiqueta elegida) de «Nombre [etiqueta]»; sin etiqueta, (texto, "")."""
    found = CHOSEN.match(" ".join(str(text or "").split()))
    return (found.group(1).strip(), found.group(2)) if found else (" ".join(str(text or "").split()), "")


def current_tag(tag):
    """La etiqueta que Danbooru usa hoy para una elegida que quedó vacía: «amelia_watson» → «watson_amelia» (24-12-2026: con
    la vieja, Amelia se entrenó sin traje oficial ni alternativos). Sin una mejor o sin conexión, la misma."""
    def posts(name):
        rows = _get(f"{DANBOORU}/tags.json", {"search[name]": name, "only": "name,post_count"})
        return int(rows[0].get("post_count") or 0) if isinstance(rows, list) and rows else 0
    try:
        if not tag or posts(tag):
            return tag
        rows = _get(f"{DANBOORU}/tag_aliases.json", {"search[antecedent_name]": tag, "only": "consequent_name"})
        options = [str(row.get("consequent_name") or "") for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
        words = tag.split("_")
        if len(words) == 2 and "(" not in tag:   # nombre y apellido al revés
            options.append("_".join(reversed(words)))
        return next((name for name in options if name and posts(name)), tag)
    except (HTTPError, URLError, TimeoutError, OSError, ValueError, TypeError, AttributeError):
        return tag


def year_of(text):
    """El año de una versión escrito en el nombre o la etiqueta («… Snow 2027», «yuki_miku_(2027)»), o ""."""
    found = YEAR.search(str(text or ""))
    return found.group(1) if found else ""


def version_character(name):
    """«Hatsune Miku Snow 2027» → «yuki_miku_(2027)»: la etiqueta de personaje de Danbooru con ese año cuyas
    palabras están todas en lo escrito (la que más coincide y, empatadas, la más usada). Las de postulantes y
    candidatos del concurso («_(applicant)», «_(candidate_no.1)») no entran salvo que se escriban. None si no hay."""
    year = year_of(plain(name))
    if not year:
        return None
    words = {VERSION_WORDS.get(w, w) for w in re.split(r"[\s_():]+", plain(name)) if w} - {year}
    rows = _get(f"{DANBOORU}/tags.json", {"search[name_matches]": f"*({year})*", "search[category]": CHARACTER,
                                          "search[order]": "count", "limit": 100, "only": "name,post_count"})
    best = None
    for row in rows if isinstance(rows, list) else []:
        tag, count = str(row.get("name") or ""), row.get("post_count") or 0
        own = {w for w in re.split(r"[_():]+", tag) if w} - {year}
        if count >= VERSION_MIN and own and own <= words and (not best or (len(own), count) > best[0]):
            best = ((len(own), count), tag)
    return best[1] if best else None


_same = {}


def same_character(tag):
    """Etiquetas de personaje que en una imagen de `tag` no son otra persona: las que implica en Danbooru
    (yuki_miku_(2027) → yuki_miku → hatsune_miku) y, en una versión con año, la mascota que la acompaña en buena
    parte de sus imágenes solas (rabbit_yukine). Sin conexión, solo la etiqueta."""
    if tag in _same:
        return _same[tag]
    same, pending = {tag}, [tag]
    try:
        while pending and len(same) < 8:
            rows = _get(f"{DANBOORU}/tag_implications.json", {"search[antecedent_name]": pending.pop(),
                                                               "search[status]": "active",
                                                               "only": "consequent_name"})
            for row in rows if isinstance(rows, list) else []:
                parent = str(row.get("consequent_name") or "")
                if parent and parent not in same:
                    same.add(parent)
                    pending.append(parent)
        if year_of(tag):
            posts = _get(f"{DANBOORU}/posts.json", {"tags": f"{tag} solo", "limit": 100,
                                                    "only": "tag_string_character"})
            posts = posts if isinstance(posts, list) else []
            seen = Counter(t for post in posts for t in set(str(post.get("tag_string_character") or "").split()))
            same |= {t for t, n in seen.items() if n >= 3 and n >= len(posts) * COMPANION and not year_of(t)}
    except (HTTPError, URLError, TimeoutError, OSError, ValueError, TypeError):
        return {tag}
    _same[tag] = same
    return same


def _with_series(tag):
    """(etiqueta, serie, rasgos de pelo y ojos) desde las etiquetas relacionadas de Danbooru."""
    series, traits = "", []
    data = _get(f"{DANBOORU}/related_tag.json", {"query": tag, "category": "copyright", "limit": 3})
    for item in data.get("related_tags", []):
        if item["tag"]["category"] == COPYRIGHT and item["tag"]["name"] != tag:
            series = item["tag"]["name"]
            break
    data = _get(f"{DANBOORU}/related_tag.json", {"query": tag, "category": "general", "limit": 25})
    for item in data.get("related_tags", []):
        general = item["tag"]["name"]
        freq = item.get("frequency", 0)
        if freq >= 0.5 and (HAIR_TAG.search(general) or EYE_TAG.search(general)
                            or general in ("1girl", "1boy")):
            traits.append(general)
    return tag, series, traits


def web_character(name):
    """Nombre libre («Rem», «Asuka Langley») → (etiqueta de personaje, serie, rasgos) desde Danbooru, o None.
    Con un año escrito, la etiqueta de esa versión («Hatsune Miku Snow 2027» → yuki_miku_(2027)) o None: nunca el
    personaje general con todos sus diseños."""
    key = plain(name)
    if not key or not _online():
        return None
    if key in _characters:
        return _characters[key]
    words = key.replace(":", " ").split()   # «Rem (Re:Zero)» → rem_(re:zero)
    found = None
    try:
        _, tag = chosen_tag(name)
        if tag:
            found = _with_series(tag)
            _characters[key] = found
            return found
        if year_of(key):
            version = version_character(name)
            found = _with_series(version) if version else None
            _characters[key] = found
            return found
        exact = lookup(name_guesses(name) + ["_".join(words)], TIMEOUT)
        candidates = {tag: n for tag, (category, n) in exact.items() if category == CHARACTER}
        # «Suisei» no es suisei_(kancolle) sino hoshimachi_suisei: se compara con todos los personajes cuyo nombre
        # contiene esas palabras enteras y gana el más conocido (el que la gente quiere decir).
        rows = _get(f"{DANBOORU}/tags.json", {"search[name_or_alias_matches]": "*" + "*".join(words) + "*",
                                              "search[category]": CHARACTER, "search[order]": "count", "limit": 40,
                                              "only": "name,post_count"})
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict) and set(words) <= set(re.split(r"[_():]+", row.get("name", ""))):
                candidates[row["name"]] = max(candidates.get(row["name"], 0), row.get("post_count") or 0)
        candidates = sorted(candidates.items(), key=lambda item: -item[1])
        if candidates and candidates[0][1] >= 50:
            found = _with_series(candidates[0][0])
        elif " (" in name:
            # la serie escrita distinto que en Danbooru: con el nombre solo
            base, _, wanted = name.partition(" (")
            found = web_character(base)
            wanted = set(plain(wanted).replace(":", " ").replace(")", " ").split()) - SERIES_SMALL
            have = set(re.split(r"[_():]+", " ".join(found[:2]) if found else "")) - {""}
            if not found or not wanted & have:   # «Yuki (Animates)» no es nagato_yuki
                found = None
    except (DanbooruError, HTTPError, URLError, TimeoutError, OSError, ValueError, KeyError, TypeError):
        _offline()
        return None
    _characters[key] = found
    return found


# ---------------------------------------------------------------------------------------------------------------
# Personajes de las fichas
def _ficha_aliases(entry):
    name = str(entry.get("nombre", ""))
    base = plain(re.sub(r"\(.*?\)", "", name))
    aliases = {plain(name), base}
    words = base.split()
    aliases.update(word for word in words if len(word) >= 4 and word not in TAG_WORDS)
    aliases.update(" ".join(words[i:j]) for i in range(len(words)) for j in range(i + 2, len(words) + 1))
    aliases.update(plain(guess.replace("_", " ")) for guess in name_guesses(name))
    # «de la» (de Louise de La Vallière) nombraba a Louise en «tomadas de la mano»
    return {alias for alias in aliases if alias and alias not in LEXICON and not all(word in STOP for word in alias.split())}


def find_characters(text, fichas):
    """Fichas nombradas en el texto: [(ficha, alias encontrado)], la más específica primero."""
    words = f" {plain(text)} "
    hits = []
    for entry in fichas or []:
        if not isinstance(entry, dict):
            continue
        best = max((alias for alias in _ficha_aliases(entry) if f" {alias} " in words), key=len, default="")
        if best:
            hits.append((entry, best))
    # «miku» nombra a varias fichas: gana la de nombre exacto o el más corto («Hatsune Miku» antes que «(PPPP)»).
    chosen, used = [], set()
    for entry, alias in sorted(hits, key=lambda hit: (-len(hit[1]), len(str(hit[0].get("nombre", ""))))):
        if alias in used or any(alias in other for other in used):
            continue
        used.add(alias)
        chosen.append((entry, alias))
    return chosen


def ficha_named(name, fichas):
    """La ficha que nombra «Rem», «Rem (Re:Zero)» o «Haruno Sakura», o None: «Sakura Haruno» no es la ficha de otra Sakura."""
    exact = next((e for e in fichas or [] if plain(e.get("nombre", "")) == plain(name)), None)
    if exact:
        return exact
    base, _, series = name.partition("(")
    wanted = set(plain(series).replace(":", " ").split()) - SERIES_SMALL
    for entry, alias in find_characters(base, fichas):
        have = set(plain(f"{entry.get('nombre', '')} {entry.get('danbooru', '')}".replace("_", " ")).replace(":", " ").split())
        if set(plain(base).split()) <= set(alias.split()) and (not wanted or wanted & have):
            return entry
    return None


def character_prompt(entry, family):
    if family == "anima" and str(entry.get("danbooru", "")).strip():
        return str(entry["danbooru"]).strip()
    if family == "checkpoint" and str(entry.get("illustrious", "")).strip():
        return str(entry["illustrious"]).strip()
    return ", ".join(part.strip() for part in (str(entry.get("positivo", "")), str(entry.get("ropa", ""))) if part.strip())


# ---------------------------------------------------------------------------------------------------------------
SPANISH_WORD = re.compile(r"^(?!commando).{2,}(?:ando|iendo|yendo|cion|mente)$")


def _is_tag_part(part):
    """«long hair», «(smile:1.2)», «hatsune miku» ya son etiquetas: se dejan como están."""
    text = part.strip()
    if text.startswith(("(", "[", "<", "{")) or "_" in text:
        return True
    words = plain(text).split()
    # Frases de Escena («Eating an ice cream») y la frase inglesa que deja el refinador para Anima: ya refinadas.
    if to_tag(text) in SCENE_PHRASES:
        return True
    # Etiquetas que comparten palabra con el castellano: «short hair» no es un short y «cafe», suelta, es el lugar. Sin
    # esto un prompt ya refinado se refinaba otra vez y perdía la ropa.
    if _ready_tag(text):
        return True
    if text.endswith(".") and text.isascii() and words and not any(w in STOP and w not in ENGLISH_STOP for w in words):
        return True
    if not words or len(words) > 4 or any(word in STOP for word in words):
        return False
    if any(SPANISH_WORD.search(word) or word in criollo.CASTELLANO for word in words):   # «mezclando medicina» no es una etiqueta inglesa
        return False
    if any(" ".join(words[i:j]) in LEXICON for i in range(len(words)) for j in range(i + 1, len(words) + 1)):
        return False
    return text.isascii() and not re.search(r"[áéíóúñ¿¡]", text.lower())


def _ready_tag(text):
    from puente import personaje_web
    tag = to_tag(text)
    if not text.isascii() or not tag:
        return False
    if tag == "cafe" or re.fullmatch(r"(?:\d+(?:girl|boy|other)s?|solo)", tag):
        return True
    if tag in _own_outputs():
        return True
    color, _, noun = tag.partition("_")   # «red kimono»: «red» no es la red de pescar
    if color in COLORS.values() and noun in _own_outputs():
        return True
    return plain(text) not in LEXICON and (is_trait(tag) or personaje_web.conocida(tag))


_outputs = set()


def _own_outputs():
    """Las etiquetas que escribe el propio refinador, menos las que como palabra quieren decir otra cosa («casual»)."""
    if not _outputs:
        for _, tags in LEXICON.values():
            _outputs.update(to_tag(tag) for tag in split(tags))
        for phrase, (_, tags) in LEXICON.items():
            if to_tag(phrase) not in {to_tag(tag) for tag in split(tags)}:
                _outputs.discard(to_tag(phrase))
    return _outputs


class _Result:
    def __init__(self):
        self.parts = {key: [] for key in ORDER}
        self.understood = []
        self.leftover = []
        self.order = False     # se escribió como orden sobre lo que ya estaba
        self.removed = set()   # sustantivos en inglés de lo que se pidió sacar («sacale el sombrero» → hat)

    def add(self, category, tags, source=""):
        for tag in split(tags):
            self.parts.setdefault(category, []).append(tag)
        if source:
            self.understood.append((source, tags))


def prenda_doble(category, tags):
    """Prendas de dos palabras que llevan el color adelante («white tank top»)."""
    return category == "ropa" and tags in ("tank top", "baseball cap", "sports bra", "high heels", "hair bow", "one-piece swimsuit",
                                           "cargo pants", "track pants", "rubber boots", "combat boots", "fingerless gloves",
                                           "elbow gloves", "down jacket")


def _parse(words, result, original_words):
    """Recorre las palabras: frases del diccionario (la más larga primero), cantidades, pelo/ojos/ropa con color."""
    i, run = 0, []
    pending_hold = False

    def flush():
        while run and plain(run[-1]) in STOP:
            run.pop()
        if run:
            result.leftover.append(" ".join(run))
            run.clear()

    while i < len(words):
        word = words[i]
        # cantidad: «dos chicas», «3 chicos»
        number = NUMBERS.get(word) or (int(word) if word.isdigit() and 0 < int(word) < 10 else 0)
        if number and i + 1 < len(words) and (words[i + 1] in WOMEN or words[i + 1] in MEN):
            kind = "girl" if words[i + 1] in WOMEN else "boy"
            result.add("sujeto", f"{number}{kind}{'s' if number > 1 else ''}" + (", solo" if number == 1 else ""),
                       " ".join(original_words[i:i + 2]))
            i += 2
            continue
        if word in HAIR_ADJECTIVES:
            flush()
            result.add("pelo", HAIR_ADJECTIVES[word], original_words[i])
            result.add("sujeto", "1girl" if word.endswith("a") else "1boy")
            i += 1
            continue
        if word == "sin":   # «sin lentes»: lo que no lleva no se pide (salvo las frases propias, «sin zapatos»)
            largo = min(MAX_WORDS, len(words) - i)
            if not any(" ".join(words[i:i + n]) in LEXICON for n in range(largo, 1, -1)):
                saca = next((n for n in range(largo - 1, 0, -1) if " ".join(words[i + 1:i + 1 + n]) in LEXICON), 0)
                if saca:
                    flush()
                    fuente = " ".join(original_words[i:i + 1 + saca])
                    categoria, prenda = LEXICON[" ".join(words[i + 1:i + 1 + saca])]
                    nombre = split(prenda)[0] if split(prenda) else ""
                    if categoria == "ropa" and lugar(nombre):   # «sin guantes»: la ficha los trae y hay que sacarlos
                        result.add("ropa", "bare legs" if lugar(nombre) == "piernas" else f"no {nombre}")
                    result.understood.append((fuente, "fuera"))
                    result.removed.update(to_tag(t).split("_")[-1] for t in split(prenda))
                    i += 1 + saca
                    continue
        match = None
        for n in range(min(MAX_WORDS, len(words) - i), 0, -1):
            phrase = " ".join(words[i:i + n])
            # una opción de Escena seguida de un color («sosteniendo un paraguas azul») cede ante el diccionario,
            # que sabe ponerle el color al objeto
            if phrase in SCENE_FORMS and i + n < len(words) and words[i + n] in COLORS:
                continue
            if phrase in LEXICON and not (n == 1 and phrase in STOP):
                match = (n, *LEXICON[phrase])
                break
        if not match:
            if word not in STOP:
                run.append(original_words[i])
            elif run:
                run.append(original_words[i])
            i += 1
            continue
        flush()
        n, category, tags = match
        source = " ".join(original_words[i:i + n])
        i += n
        if tags in ("HAIR", "EYES"):
            mods, colors = [], []
            while i < len(words):
                two = " ".join(words[i:i + 2])
                if two in COLORS or two in HAIR_MODS:
                    item, step = two, 2
                elif words[i] in COLORS or words[i] in HAIR_MODS or words[i] in EYE_MODS:
                    item, step = words[i], 1
                elif words[i] in ("y", "e", "muy", "de", "color", "a", "al", "en", "mas") and i + 1 < len(words):
                    i += 1
                    continue
                else:
                    break
                if item == "muy" or (item == "largo" and i > 0 and words[i - 1] == "muy"):
                    item = "muy largo"
                if item in COLORS:
                    colors.append(COLORS[item])
                elif tags == "HAIR" and item in HAIR_MODS:
                    mods.append(HAIR_MODS[item])
                elif tags == "EYES" and item in EYE_MODS:
                    mods.append(EYE_MODS[item])
                source += " " + " ".join(original_words[i:i + step])
                i += step
            noun = "hair" if tags == "HAIR" else "eyes"
            produced = [f"{'yellow' if noun == 'eyes' and color == 'blonde' else color} {noun}" for color in colors]
            produced += mods
            if produced:
                result.add("pelo" if noun == "hair" else "cara", ", ".join(produced), source)
            continue
        if tags == "HOLD":
            pending_hold = True
            continue
        # prenda u objeto + color: «vestido rojo» → red dress, «paraguas rojo» → red umbrella (solo de una palabra;
        # «school uniform» no admite color; de las poses solo los objetos, no los verbos como «sitting»)
        objeto = category == "pose" and not tags.strip().endswith("ing")
        if prenda_doble(category, tags) and i < len(words) and (COLORS.get(" ".join(words[i:i + 2])) or COLORS.get(words[i])):
            two = " ".join(words[i:i + 2])   # «musculosa blanca» → white tank top
            step = 2 if two in COLORS else 1
            tags = f"{COLORS.get(two) or COLORS[words[i]]} {tags}"
            source += " " + " ".join(original_words[i:i + step])
            i += step
        if (category in ("ropa", "otro") or objeto or tags in ("sky", "flower", "curtains", "smoke", "fire", "petals")) and len(tags.split(",")) == 1 and len(tags.split()) == 1 and i < len(words):
            j = i + (1 if words[i] in ("de", "color") else 0)
            j += 1 if j < len(words) and words[j] == "color" else 0
            two = " ".join(words[j:j + 2])
            color = COLORS.get(two) or COLORS.get(words[j]) if j < len(words) else None
            if color:
                step = 2 if two in COLORS else 1
                source += " " + " ".join(original_words[i:j + step])
                tags = f"{color} {tags}"
                i = j + step
        # «pollera a cuadros», «vestido rojo largo», «campera de cuero negra»
        prenda = split(tags)[0].split()[-1] if category == "ropa" and len(split(tags)) == 1 else ""
        if prenda in criollo.PRENDAS:
            base = tags
            for _ in range(3):
                extra, usadas = criollo.detalle(words, i, prenda)
                two = " ".join(words[i:i + 2])
                color = "" if base.split()[0] in COLORS.values() else COLORS.get(two) or (COLORS.get(words[i]) if i < len(words) else "")
                if not usadas and color:
                    extra, usadas = [f"{color} {prenda}"], 2 if two in COLORS else 1
                    base = extra[0]
                if not usadas:
                    break
                source += " " + " ".join(original_words[i:i + usadas])
                tags = ", ".join([tags, *extra])
                i += usadas
        if pending_hold and category in ("pose", "otro") and tags not in ("HOLD",):
            first = split(tags)[0]
            # «sosteniendo un paraguas azul» → holding umbrella, blue umbrella
            objeto_con_color = len(first.split()) == 2 and first.split()[0] in COLORS.values()
            if len(split(tags)) == 1 and (" " not in first.strip() or objeto_con_color) and category == "pose":
                tags = f"holding {first.split()[-1]}, {first}"
            pending_hold = False
        if category != "pose":
            pending_hold = False
        result.add(category, tags, source)
    flush()


PROPER = r"(?:[A-ZÁÉÍÓÚÑ0-9][\w:'’!.\-]*)"
PROPER_NAME = re.compile(rf"(?<![\w]){PROPER}(?:\s+(?:(?:de|del|of|from|no)\s+)?{PROPER})+")
FROM = re.compile(r"\s+(?:de|del|of|from)\s+", re.I)


def _with_origin(name):
    """«Fubuki de One Punch Man» → «Fubuki (One Punch Man)»."""
    base, *origin = FROM.split(name.strip(), 1)
    return f"{base} ({origin[0]})" if origin else base


def _proper_names(text):
    """[(como está escrito, nombre a buscar)] de los nombres de dos palabras o más con mayúscula."""
    out = []
    for match in PROPER_NAME.finditer(text):
        source = match.group(0).rstrip(".!’'")
        words = source.split()
        # la primera palabra de la frase lleva mayúscula sin ser parte del nombre: «Chica Rem» / «Dibujá a Makima»
        while words and (plain(words[0]) in STOP or plain(words[0]) in LEXICON and len(words) > 2):
            words = words[1:]
        source = " ".join(words)
        if len(words) >= 2 and source in text:
            out.append((source, _with_origin(source)))
    return out


def _loose_name(segment):
    """(como está escrito, nombre, imágenes mínimas) del posible nombre en un resto sin traducir."""
    words = segment.split()
    while words and plain(words[0]) in STOP:
        words = words[1:]
    while words and plain(words[-1]) in STOP:
        words = words[:-1]
    if not words:
        return "", "", 0
    capital = [i for i, word in enumerate(words) if word[:1].isupper()]
    if capital:
        source = " ".join(words[capital[0]:capital[-1] + 1])
        return source, _with_origin(source), 50
    if len(words) > 5:
        return "", "", 0
    source = " ".join(words)   # en minúscula puede ser cualquier palabra: tiene que ser alguien muy conocido
    return source, _with_origin(source), 1000 if len(words) == 1 else 300


def _web_design(name, minimum=50):
    from puente import personaje_web
    key = (plain(name), minimum)
    if key not in _designs:
        saved = personaje_web.guardado(name)
        if saved:
            return saved
        if not _online():
            return None
        before = _failures
        strict = minimum > 50 and len(plain(name).split()) == 1
        found = personaje_web.buscar(name, minimum, suelto=not strict)
        if not found and " (" in name:   # la serie escrita distinto que en Danbooru: con el nombre solo, si es de esa serie
            base, _, wanted = name.partition(" (")
            found = personaje_web.buscar(base, minimum)
            wanted = set(plain(wanted).replace(":", " ").split()) - SERIES_SMALL
            have = set(re.split(r"[_():\-]+", f"{found['etiqueta']} {found['serie']}".replace(" ", "_"))) if found else set()
            found = found if wanted & have else None
        if not found and _failures != before:
            return None   # no se pudo consultar: se intenta de nuevo la próxima vez
        if found:
            personaje_web.recordar(found, name)
        if len(_designs) > 500:
            _designs.clear()
        _designs[key] = found
    return _designs[key]


_designs = {}
NOT_NAMES = {"masterpiece", "best_quality", "high_quality", "absurdres", "highres", "newest", "safe", "sensitive", "nsfw",
             "explicit", "general", "very_aesthetic", "aesthetic", "amazing_quality", "ultra-detailed", "detailed"}


def _saved_design(tag):
    from puente import personaje_web
    return next(iter(personaje_web.en_prompt(tag)), None)


def _tag_names(parts, named):
    """[(parte, diseño)] de las partes con forma de etiqueta que son un personaje. Lo que Danbooru conoce como etiqueta
    común queda como está; con el prompt ya armado (muchas etiquetas) solo se miran unas pocas."""
    plain_parts = [p for p in parts if not p.strip().startswith(("(", "[", "<", "{")) and not p.strip().endswith(".")
                   and to_tag(p) not in SCENE_PHRASES and to_tag(p) not in NOT_NAMES and not to_tag(p).startswith("score_")
                   and not set(plain(p).replace(":", " ").split()) <= named]
    if not plain_parts:
        return []
    try:
        known = lookup([to_tag(p) for p in plain_parts], TIMEOUT)
    except DanbooruError:
        return []
    out, tries = [], 0
    for part in plain_parts:
        category, count = known.get(to_tag(part), (None, 0))
        if count and category != CHARACTER:
            continue
        tries += 1
        if tries > 5:
            break
        saved = _saved_design(to_tag(part))
        if saved and set(saved["rasgos"]) & {to_tag(p) for p in parts}:
            continue   # ya está armado en el prompt: lo que se le haya sacado (la ropa) no vuelve
        found = _web_design(part.strip(), 50 if category == CHARACTER or part.strip()[:1].isupper() else 300)
        if found:
            out.append((part, found))
    return out


HAIR_COLOR = re.compile(r"(?:light_|dark_)?(?:%s)_hair" % "|".join(sorted({c.replace(" ", "_") for c in COLORS.values()})))
EYE_COLOR = re.compile(HAIR_COLOR.pattern.replace("_hair", "_eyes"))


def _apply_changes(result, tag_parts):
    """Una orden escrita al lado de un prompt ya armado lo corrige: «sacale el sombrero» borra el «straw hat» que estaba,
    «cambiale el pelo a rosa» borra el «blonde hair» y «ponele una pollera negra», la «blue skirt»."""
    from puente import personaje_web
    clothes = {to_tag(t).split("_")[-1] for t in result.parts["ropa"]} & criollo.PRENDAS
    largo = any(personaje_web.PELO_LARGO.match(to_tag(t)) for t in result.parts["pelo"])
    hair = any(HAIR_COLOR.fullmatch(to_tag(t)) for t in result.parts["pelo"])
    eyes = any(EYE_COLOR.fullmatch(to_tag(t)) for t in result.parts["cara"])
    asked = {to_tag(piece) for key in ORDER if key != "otro" for t in result.parts[key]
             for piece in split(to_danbooru(t, "checkpoint"))}
    asked |= {tag.split("_")[-1] for tag in asked if tag.split("_")[-1] in criollo.GRUPOS[0]}
    clash = set().union(*(group for group in criollo.GRUPOS if group & asked))
    clash |= set().union(*(extra for place, extra in criollo.MAR.items() if place in clash and place not in asked))
    for part in tag_parts:
        tag = to_tag(re.sub(r"^\(+|(?::[\d.]+)?\)+$", "", part.strip()))
        noun = tag.split("_")[-1]
        if tag in criollo.HORAS and tag not in asked and asked & criollo.HORAS:
            result.removed.add(tag)
            noun = tag
        if result.order and tag not in asked and (tag in clash or noun in clash and noun in criollo.GRUPOS[0]):
            noun = "="
            result.removed.add(noun)
        if noun in result.removed or noun in clothes or (largo and personaje_web.PELO_LARGO.match(tag)) or (
                hair and HAIR_COLOR.fullmatch(tag)) or (eyes and EYE_COLOR.fullmatch(tag)):
            written = correct(part)
            result.parts["otro"] = [t for t in result.parts["otro"] if t != written]


# Con estas palabras la frase entera dice lo contrario de lo que se ve («sacale el gorro» traduce un gorro)
NIEGA = {"no", "sin", "ni", "nada", "nunca", "tampoco", "menos", *criollo.SACAR, *criollo.CAMBIAR}
SINGLE_OK = {"knitting", "sewing", "crying", "blushing", "drawing", "painting", "fishing", "surfing", "skiing", "yawning"}


def refine(text, family="anima", fichas=None, selected_text="", web=True):
    """Concepto → {'positivo', 'personajes', 'entendido', 'sin_traducir', 'web'}.

    selected_text: el prompt de las fichas ya elegidas en Crear (no se toca y va primero).
    """
    from puente import personaje_web
    text = str(text or "").strip()
    selected = {to_tag(part) for part in split(selected_text)}
    result = _Result()
    used_web, web_found = [], []
    # 1) personajes nombrados que no están elegidos. Antes, los que comparten un nombre con una ficha y son otros:
    # «Miku Nakano» no es la ficha de Hatsune Miku.
    others = []
    for source, name in _proper_names(text) if web and fichas else ():
        words = set(plain(name).split())
        near = find_characters(name, fichas)
        if not near or ficha_named(name, fichas) or any(
                len(base) > 1 and base <= words for base in (set(plain(re.sub(r"\(.*?\)", "", str(e.get("nombre", "")))).split())
                                                             for e, _ in near)):
            continue
        hallado = _web_design(name)
        if hallado and not any(hallado["etiqueta"] in {to_tag(p) for p in split(str(e.get("danbooru", "")))} for e in fichas):
            others.append((hallado, source))
            text = text.replace(source, " ", 1)
    found = find_characters(text, fichas)
    characters = []
    for entry, alias in found:
        ficha_text = character_prompt(entry, family)
        if selected and {to_tag(part) for part in split(ficha_text)} <= selected:
            pass  # ya está elegido
        else:
            characters.append(entry)
            result.add("personaje", ficha_text)
        result.understood.append((str(entry.get("nombre", "")), "ficha"))
        text = _remove_alias(text, alias)
    named = set(plain(" ".join([selected_text, *(f"{e.get('nombre', '')} {e.get('danbooru', '')}" for e, _ in found)])
                      .replace("_", " ").replace(":", " ")).split())

    def sumar(hallado, source):
        if hallado and to_tag(hallado["etiqueta"]) not in selected and all(
                hallado["etiqueta"] != otro["etiqueta"] for otro in web_found):
            web_found.append(hallado)
            result.understood.append((source, hallado["nombre"]))
            used_web.append("Danbooru")
        return bool(hallado)

    for hallado, source in others:
        sumar(hallado, source)
    # Los nombres con dos mayúsculas o más van antes que el diccionario: «Sakura Haruno» no son flores de cerezo.
    if web:
        for source, name in _proper_names(text):
            if set(plain(name).replace(":", " ").split()) <= named:
                continue
            if re.search(rf"\b(?:en|in|at)\s+{re.escape(source)}", text, re.I):
                continue   # «en Nueva York»
            if sumar(_web_design(name), source):
                text = text.replace(source, " ", 1)
    # 2) partes ya escritas como etiquetas quedan; el resto se interpreta
    tag_parts, enteras = [], {}   # resto sin entender → la frase completa de donde salió
    for part in split(re.sub(r"(?<=\w\w)\.(?=\s|$)", ",", text).replace(";", ",")):
        if selected and to_tag(part) in selected:
            continue
        if _is_tag_part(part):
            result.add("otro", correct(part))
            tag_parts.append(part)
            continue
        original = re.findall(r"[^\s,]+", part)
        cleaned = [plain(word) for word in original]
        pairs = [(w, o) for w, o in zip(cleaned, original) if w]
        result.order |= criollo.es_orden(pairs)
        pairs = criollo.normalizar(pairs, LEXICON, KNOWN,
                                   {str(e.get("nombre", "")).split(" ")[0].casefold() for e in fichas or ()})
        if pairs:
            antes = len(result.leftover)
            _parse([w for w, _ in pairs], result, [o.strip("¿?¡!\"'") for _, o in pairs])
            if not set(cleaned) & NIEGA and not any(o[:1].isupper() for _, o in pairs[1:]):
                for chunk in result.leftover[antes:]:
                    enteras[chunk] = " ".join(w if w in criollo.FORMAS else o for w, o in pairs)
    _apply_changes(result, tag_parts)
    contadas = set()
    # 3) lo que quedó: nombres propios (personajes de Danbooru) y traducción web
    leftovers, sentence, failures, unknown = [], [], _failures, 0
    for chunk in result.leftover:
        if web:
            for segment in re.split(r"\s+(?:y|e|and|con|with|junto|en|in|at|sobre|bajo)\s+", f" {chunk} "):
                source, name, minimum = _loose_name(segment)
                if source and re.search(rf"\b(?:en|in|at)\s+{re.escape(source)}", text, re.I):
                    continue   # «en París» es un lugar
                words = set(plain(name).replace(":", " ").split())
                if not words:
                    continue
                if words <= named:   # la serie de una ficha ya nombrada («Rem de Re:Zero»)
                    chunk = chunk.replace(source, " ", 1)
                elif " " not in source and source.islower() and plain(translate(source) or source) != plain(source):
                    continue   # «un paraguas roto»: una palabra que se traduce no es el Roto de Dragon Quest
                elif sumar(_web_design(name, minimum), source):
                    chunk = chunk.replace(source, " ", 1)
                elif source[:1].isupper() and (not _online() or _failures != failures):
                    # Danbooru no contestó: el nombre queda escrito, que el modelo a muchos los conoce igual
                    result.add("personaje", plain(source))
                    result.understood.append((source, plain(source)))
                    unknown += 1
                    chunk = chunk.replace(source, " ", 1)
        if any(plain(word) not in STOP for word in chunk.split()):
            leftovers.append(chunk)
    for chunk in leftovers:
        english = translate(chunk) if web else ""
        if english and plain(english) != plain(chunk):
            used_web.append("traductor")
        elif not english and chunk.isascii() and not any(plain(w) in STOP for w in chunk.split()):
            english = chunk  # sin conexión: si parece inglés se usa tal cual
        if not english or all(word in ENGLISH_STOP for word in plain(english).split()):
            result.understood.append((chunk, ""))
            continue
        tags = phrase_tags(english) if web else []
        if tags:
            used_web.append("Danbooru")
            result.add("otro", ", ".join(tag.replace("_", " ") for tag in tags), chunk)
        else:
            result.understood.append((chunk, english if family == "anima" else ""))
        # A Anima la frase entera, no el pedazo: «balancing on one leg» dice más que «on one leg»
        entera = enteras.get(chunk, "") if family == "anima" and web and not tags else ""
        if entera and entera != chunk and len(entera.split()) <= 25:
            if entera in contadas:
                continue
            completa = translate(entera).strip().rstrip(".").replace(",", " and")
            completa = re.sub(r"^(?:than|that|to|let|with it|and)\s+", "", completa, flags=re.I)
            completa = re.sub(r"\b(?:my|your|his)\b", "her", completa)   # «tears in my eyes»
            if completa and plain(completa) != plain(entera):
                contadas.add(entera)
                english = completa
        # Una palabra suelta («looking.», «throw.») no le dice nada a Anima; un sustantivo sí, y va como etiqueta
        if 1 < len(english.split()) <= 2:   # «puffed cheeks»: una etiqueta, no una oración
            result.add("otro", english.strip().rstrip(".").lower())
        elif len(english.split()) > 1:
            sentence.append(english.strip().rstrip(".") + ".")
        elif not tags and not english.strip().lower().endswith(("ing", "ing.")) or to_tag(english) in SINGLE_OK:
            result.add("otro", english.strip().rstrip(".").lower(), chunk)
    # Lo que ya parecía una etiqueta puede ser un nombre («ganyu», «Yor Forger»): lo que Danbooru no tiene se busca.
    if web and _online():
        for part, hallado in _tag_names(tag_parts, named):
            if sumar(hallado, part):
                result.parts["otro"] = [t for t in result.parts["otro"] if t != correct(part)]
    # El diseño de los que no tienen ficha: su ropa va salvo que se haya pedido otra.
    if "topless male" in result.parts["ropa"] and not any(
            to_tag(t) == "1boy" for t in [*result.parts["sujeto"], *(h["persona"] for h in web_found)]):
        result.parts["ropa"].remove("topless male")
    asked = {to_tag(tag) for tag in result.parts["ropa"]}
    # «Zelda con el pelo corto»: el largo y los colores pedidos le ganan a los de su diseño
    if len(web_found) == 1:
        wanted = [to_tag(tag) for key in ("pelo", "cara") for tag in result.parts[key]]
        clash = [rule for rule in (personaje_web.PELO_COLOR, personaje_web.OJOS_COLOR, personaje_web.PELO_LARGO)
                 if any(rule.match(tag) for tag in wanted)]
        web_found[0] = {**web_found[0], "rasgos": [t for t in web_found[0]["rasgos"] if not any(r.match(t) for r in clash)]}
    for hallado in web_found:
        result.add("sujeto", hallado["persona"])
        own = {to_tag(tag) for tag in hallado["ropa"]}
        result.add("personaje", personaje_web.texto(hallado, ropa=False))
        if not asked or asked <= own or len(web_found) + len(characters) > 1:
            result.add("ropa", personaje_web.con_espacios(hallado["ropa"]))
    # 4) sujeto y ancla de edad
    parts = result.parts
    subject = [tag for tag in parts["sujeto"]]
    has_people = bool(selected or characters or parts["personaje"] or subject or any(
        re.fullmatch(r"\d+(?:girl|boy|other)s?", to_tag(tag)) for tag in parts["otro"]))
    if not has_people:
        subject = ["1girl", "solo"]
    if "no humans" in subject and (characters or selected or parts["personaje"] or any(
            re.fullmatch(r"\d+(?:girl|boy)s?", tag) for tag in subject)):   # «Miku en la playa sin gente»: sin otra gente
        subject = [tag for tag in subject if tag not in ("no humans", "scenery")] + ["solo"]
    if "no humans" in subject:
        subject = [tag for tag in subject if tag != "solo"]
    if len(web_found) > 1 and not characters and not selected:   # «Zero Two y Makima» son 2girls
        subject = [tag for tag in subject if not re.fullmatch(r"(?:\d(?:girl|boy)s?|solo)", tag)]
        for kind in ("girl", "boy"):
            count = sum(h["persona"] == f"1{kind}" for h in web_found)
            subject += [f"{count}{kind}{'s' if count > 1 else ''}"] if count else []
    elif len(web_found) == 1 and not characters and not selected and not unknown and "solo" not in subject and len(
            set(subject)) == 1:
        subject.append("solo")
    counts = [tag for tag in subject if re.fullmatch(r"\d(girl|boy)s?", tag)]
    if len(counts) > 1 or any(tag in ("couple", "group") for tag in subject):
        subject = [tag for tag in subject if tag != "solo"]
    if characters or selected:
        subject = [tag for tag in subject if not CHARACTER_COUNT.fullmatch(to_tag(tag))]
    everything = {to_tag(tag) for key in ORDER for tag in parts[key]} | selected
    if "no humans" not in subject and not (everything & AGE_ANCHORS):
        subject.append("adult")
    parts["sujeto"] = subject
    if family == "anima" and sentence:
        parts["otro"].append(", ".join(sentence) if len(sentence) > 1 else sentence[0])
    ordered = [selected_text.strip()] if selected_text.strip() else []
    seen = set(selected)
    for tag in parts["otro"]:   # «1girl, solo» de un prompt ya armado sigue adelante de lo que se le agrega
        if (CHARACTER_COUNT.fullmatch(to_tag(tag)) or to_tag(tag) == "solo") and to_tag(tag) not in seen:
            seen.add(to_tag(tag))
            ordered.append(tag)
    for key in ORDER:
        for tag in parts[key]:
            tag = to_danbooru(tag, family)  # frases de Escena → etiquetas (Anima conserva además la frase)
            for piece in split(tag):
                k = to_tag(piece.strip().rstrip("."))  # «looking at viewer.» repite «looking at viewer»
                if k and k not in seen:
                    seen.add(k)
                    ordered.append(piece.strip())
    return {
        "positivo": ", ".join(part for part in ordered if part),
        "personajes": [str(entry.get("id", "")) for entry in characters if entry.get("id")],
        "entendido": [{"texto": source, "etiquetas": tags} for source, tags in result.understood if source],
        "sin_traducir": [source for source, tags in result.understood if source and not tags],
        "web": sorted(set(used_web)),
        "personajes_web": [{"nombre": h["nombre"], "etiqueta": h["etiqueta"]} for h in web_found],
    }


def _remove_alias(text, alias):
    """Saca el nombre del personaje del texto original (comparando sin tildes ni mayúsculas)."""
    words = re.findall(r"\S+", text)
    target = alias.split()
    out, i = [], 0
    while i < len(words):
        if [plain(w) for w in words[i:i + len(target)]] == target:
            i += len(target)
            continue
        out.append(words[i])
        i += 1
    return " ".join(out)


def needs_refining(text):
    """¿Hay algo escrito en lenguaje natural (no etiquetas)?"""
    return any(not _is_tag_part(part) for part in split(str(text or "")))
