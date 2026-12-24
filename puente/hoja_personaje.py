"""Lector de hojas de personaje: la imagen con el diseño explicado (perfil, medidas, detalles de pelo y ojos, desglose
de la ropa, paleta de colores) pasa a una ficha con etiquetas Danbooru.

Las hojas van en «hojas/» dentro del dataset (nunca se entrenan). El texto lo lee el reconocedor de texto de Windows
(Windows.Media.Ocr, en español, sin instalar nada) sobre la imagen ampliada al doble; las líneas se ordenan por su
posición, así que las tablas («Estatura · 145 cm») y las listas («• Color: Rojo carmesí») se leen en pares. La paleta
de colores manda para el color: «Cabello (base) #D94E63» da el color exacto del pelo, «Medias #222222» el de las
medias. El resultado («ficha-usuario.json» del dataset) lo usa windows/entrenamiento.py: manda sobre lo que deduce el
entrenador y sobre la web.
"""
import colorsys
import json
import os
import re
import subprocess
import tempfile
import unicodedata
from pathlib import Path

EXTENSIONES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")

OCR_PS1 = r"""
param([string]$Ruta, [string]$Idioma = "")
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
    $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Esperar($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
$file = Esperar ([Windows.Storage.StorageFile]::GetFileFromPathAsync($Ruta)) ([Windows.Storage.StorageFile])
$stream = Esperar ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$dec = Esperar ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bmp = Esperar ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
if ($Idioma) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($Idioma)) }
else { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if ($null -eq $engine) { exit 3 }
$res = Esperar ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
[Console]::OutputEncoding = [Text.Encoding]::UTF8
foreach ($l in $res.Lines) { $r = $null; foreach ($w in $l.Words) { $r = $w.BoundingRect; break }
    "{0}`t{1}`t{2}" -f [int]$r.X, [int]$r.Y, $l.Text }
"""


IDIOMAS_PS1 = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
[Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object { $_.LanguageTag }
"""

# El paquete de texto japonés de Windows (para las hojas oficiales: 身長, スリーサイズ, 性格). Se instala solo
# (el programa corre como administrador); sin él las hojas japonesas se leen igual, pero sin esos campos.
CAPACIDAD_JA = "Language.OCR~~~ja-JP~0.0.1.0"
INSTALAR_JA_PS1 = r"""
$ErrorActionPreference = 'Stop'
try {
    $c = Get-WindowsCapability -Online -Name '%s'
    if ($c.State -eq 'Installed') { 'ya instalado'; exit 0 }
    Add-WindowsCapability -Online -Name '%s' | Out-Null
    'instalado'
} catch { 'error: ' + $_.Exception.Message; exit 1 }
""" % (CAPACIDAD_JA, CAPACIDAD_JA)
_IDIOMAS = None


def _powershell(script, *argumentos, timeout=180):
    with tempfile.TemporaryDirectory() as carpeta:
        archivo = Path(carpeta) / "script.ps1"
        archivo.write_text(script, encoding="utf-8-sig")
        return subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(archivo),
                               *argumentos], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)


def idiomas_ocr(refrescar=False):
    """Las etiquetas de idioma que el OCR de Windows sabe leer («es-MX», «ja»…)."""
    global _IDIOMAS
    if _IDIOMAS is None or refrescar:
        try:
            salida = _powershell(IDIOMAS_PS1, timeout=60)
            _IDIOMAS = [x.strip() for x in salida.stdout.decode("utf-8", "replace").splitlines() if x.strip()]
        except (OSError, subprocess.TimeoutExpired):
            _IDIOMAS = []
    return _IDIOMAS


def japones_disponible(refrescar=False):
    return any(x.lower().startswith("ja") for x in idiomas_ocr(refrescar))


def asegurar_ocr_japones(registro=None):
    """Instala el OCR japonés de Windows si falta (necesita administrador; tarda unos minutos la primera vez).
    Pensado para un hilo de fondo al abrir el programa. Devuelve True si quedó disponible."""
    if os.name != "nt" or japones_disponible():
        return os.name == "nt"
    try:
        salida = _powershell(INSTALAR_JA_PS1, timeout=1800)
        texto = salida.stdout.decode("utf-8", "replace").strip() or salida.stderr.decode("utf-8", "replace").strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        texto = f"error: {error}"
    listo = not texto.startswith("error") and japones_disponible(refrescar=True)
    if registro:
        try:
            from datetime import datetime
            with Path(registro).open("a", encoding="utf-8") as archivo:
                archivo.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} OCR japonés: {texto}\n")
        except OSError:
            pass
    return listo


def ocr(ruta, idioma=""):
    """[(x, y, texto)] de la imagen, con el OCR de Windows sobre la imagen ampliada al doble (la letra chica de las
    hojas se lee mucho mejor). Con «idioma» («ja») usa ese motor. [] si no hay OCR (otro sistema, sin el idioma)."""
    from PIL import Image
    with tempfile.TemporaryDirectory() as carpeta:
        ampliada = Path(carpeta) / "hoja.png"
        with Image.open(ruta) as img:
            img = img.convert("RGB")
            escala = 2 if max(img.size) <= 2400 else 1
            img.resize((img.width * escala, img.height * escala), Image.Resampling.LANCZOS).save(ampliada)
        script = Path(carpeta) / "ocr.ps1"
        script.write_text(OCR_PS1, encoding="utf-8-sig")
        try:
            salida = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Ruta",
                 str(ampliada), *(["-Idioma", idioma] if idioma else [])], capture_output=True, timeout=180, stdin=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        except (OSError, subprocess.TimeoutExpired):
            return []
    lineas = []
    for fila in salida.stdout.decode("utf-8", "replace").splitlines():
        partes = fila.split("\t", 2)
        if len(partes) == 3 and partes[0].lstrip("-").isdigit() and partes[1].lstrip("-").isdigit():
            lineas.append((int(partes[0]) // escala, int(partes[1]) // escala, partes[2].strip()))
    return lineas


def plano(texto):
    texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(texto.split())


# Colores ----------------------------------------------------------------------------------------
COLORES = [  # (palabra en castellano, color Danbooru) — lo más específico primero
    ("rubio fresa", "strawberry_blonde"), ("rojizo", "red"), ("carmesi", "red"), ("escarlata", "red"),
    ("granate", "red"), ("bordo", "red"), ("rojo", "red"), ("rosado", "pink"), ("rosa", "pink"), ("fucsia", "pink"),
    ("ciruela", "purple"), ("purpura", "purple"), ("violeta", "purple"), ("morado", "purple"), ("lila", "light_purple"),
    ("lavanda", "light_purple"), ("azul marino", "blue"), ("celeste", "light_blue"), ("turquesa", "aqua"),
    ("aguamarina", "aqua"), ("marino", "blue"), ("merino", "blue"), ("azul", "blue"), ("blanca", "white"), ("verde", "green"), ("amarillo", "yellow"), ("dorado", "yellow"),
    ("ambar", "orange"), ("naranja", "orange"), ("anaranjado", "orange"), ("rubio", "blonde"), ("castano", "brown"),
    ("marron", "brown"), ("chocolate", "brown"), ("plateado", "silver"), ("plata", "silver"), ("gris", "grey"),
    ("negro", "black"), ("azabache", "black"), ("blanco", "white"),
]


def color_de_texto(texto):
    t = plano(texto)
    return next((danbooru for palabra, danbooru in COLORES if re.search(rf"\b{palabra}", t)), "")


def color_de_hex(codigo, de_pelo=False):
    """El nombre Danbooru más cercano a un color «#D94E63» de la paleta (por tono, saturación y brillo)."""
    codigo = re.sub(r"[^0-9a-fA-F]", "", codigo.replace("O", "0").replace("o", "0").replace("I", "1")
                    .replace("l", "1").replace("S", "5"))[:6]
    if len(codigo) != 6:
        return ""
    r, g, b = (int(codigo[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    h *= 360
    if v < 0.2:
        return "black"
    if v < 0.35 and s >= 0.3 and 200 <= h < 330:   # azul marino «#2A3050», púrpura oscuro de ojos «#4A3252»
        return "blue" if h < 250 else "purple"
    if v < 0.35:   # muy oscuro: negro, o marrón oscuro si tira a rojo (zapatos «#3A2A2A»)
        return "black" if s < 0.25 or 45 <= h < 345 else "brown"
    if s < 0.15:
        return "white" if v > 0.85 else ("silver" if de_pelo and v > 0.6 else "grey")
    if s < 0.3 and v > 0.85:
        return "white" if not de_pelo else ("light_purple" if 240 <= h < 330 else "blonde" if 30 <= h < 70 else "white")
    if h < 12 or h >= 345:
        return "pink" if (v > 0.8 and s < 0.55) else "red"
    if h < 40:
        return ("brown" if v < 0.6 else "blonde" if de_pelo and s < 0.6 else "orange") if not (s < 0.5 and v > 0.75) \
            else ("blonde" if de_pelo else "orange")
    if h < 70:
        return "blonde" if de_pelo else "yellow"
    if h < 165:
        return "green"
    if h < 200:
        return "aqua"
    if h < 250:
        return "blue" if v < 0.85 or s > 0.5 else "light_blue"
    if h < 290:
        return "purple" if s > 0.35 else "light_purple"
    return "pink" if v > 0.6 else "purple"


# Lectura ----------------------------------------------------------------------------------------
HEX = re.compile(r"[#8{]?([0-9A-Fa-fOoIlS]{6})\b")
HEX_CELDA = re.compile(r"^[#8{]?([0-9A-Fa-fOoIlS]{6})$")


def es_hex(texto):
    """«#D94E63», «8FFE6D9» (el # leído como 8), «{000000»: una celda que es solo un código de color."""
    t = texto.replace(" ", "")
    m = HEX_CELDA.match(t)
    return m.group(1) if m and (t[0] in "#8{" or sum(c.isdigit() for c in m.group(1)) >= 2) else ""
ETIQUETAS_TABLA = ("nombre", "obra", "estatura", "altura", "medidas", "busto", "cintura", "cadera", "tipo de cuerpo",
                   "complexion", "personalidad", "ocupacion", "rol")


def filas(lineas, tolerancia=14):
    """Las líneas agrupadas por renglón (misma altura) y ordenadas de izquierda a derecha."""
    salida = []
    for x, y, texto in sorted(lineas, key=lambda l: (l[1], l[0])):
        if salida and abs(salida[-1][0] - y) <= tolerancia:
            salida[-1][1].append((x, texto))
        else:
            salida.append([y, [(x, texto)]])
    return [(y, sorted(partes)) for y, partes in salida]


def tabla(lineas):
    """{etiqueta: valor} de las tablas «Etiqueta · valor» (perfil y resumen): el valor es lo que está a la derecha
    de la etiqueta en el mismo renglón y los renglones siguientes de esa columna hasta la próxima etiqueta."""
    salida = {}
    etiquetas = [(x, y, plano(t).rstrip(":")) for x, y, t in lineas
                 if any(plano(t).rstrip(":").startswith(e) for e in ETIQUETAS_TABLA) and len(t) <= 22]
    for x, y, nombre in etiquetas:
        siguiente = min([yy for xx, yy, _ in etiquetas if abs(xx - x) < 40 and yy > y + 8] or [y + 120])
        # la columna del valor: la del primer texto a la derecha de la etiqueta en su renglón
        primero = min((xx for xx, yy, _ in lineas if abs(yy - y) <= 12 and x + 40 < xx < x + 400), default=None)
        if primero is None:
            continue
        valor = [t for xx, yy, t in sorted(lineas, key=lambda l: (l[1], l[0]))
                 if abs(xx - primero) <= 25 and y - 12 <= yy < siguiente - 6]
        clave = next(e for e in ETIQUETAS_TABLA if nombre.startswith(e))
        if valor and clave not in salida:
            salida[clave] = " ".join(valor)
    return salida


CLAVES_VINETA = (("flequ", "flequillo"), ("flaqu", "flequillo"), ("acces", "accesorios"), ("acceo", "accesorios"),
                 ("esti", "estilo"), ("larg", "largo"), ("colo", "color"))


def clave_vineta(clave):
    """La clave de la viñeta con los errores típicos del OCR corregidos («flequlllo» → «flequillo»)."""
    return next((buena for prefijo, buena in CLAVES_VINETA if clave.startswith(prefijo)), clave)


def vinetas(lineas):
    """{campo: texto} de las listas «• Color: …», «• Largo: …» (sigue en el renglón de abajo si continúa)."""
    salida, actual, padre = {}, None, None
    for x, y, texto in sorted(lineas, key=lambda l: (l[0] // 300, l[1])):
        m = re.match(r"^[•·\-*]?\s*([A-Za-zÁÉÍÓÚáéíóúñÑ ()/]{3,30}):\s*(.*)$", texto)
        if m and texto.lstrip().startswith(("•", "·", "-", "*")):
            clave = clave_vineta(plano(m.group(1)))
            # «• Lazos (coletas):» sin valor y debajo, más adentro, «• Color: Negro» → «lazos (coletas).color»
            if padre and x > padre[1] + 10 and x // 300 == padre[1] // 300:
                actual = f"{padre[0]}.{clave}"
            else:
                padre = (clave, x) if not m.group(2).strip() else None
                actual = clave
            if actual in salida and "." not in actual and salida[actual]:
                actual = f"{actual}@{x // 300}"   # el mismo campo en otra columna (otro bloque) no se mezcla
            salida.setdefault(actual, "")
            salida[actual] = (salida[actual] + " " + m.group(2)).strip()
        elif actual and texto.startswith("(") and len(texto) < 60:
            salida[actual] += " " + texto
        else:
            actual = None if m else actual
    return salida


def paleta(lineas):
    """{parte: color Danbooru} de la paleta: «Cabello (base)» con el #código de su renglón."""
    salida = {}
    renglones = filas(lineas)
    for y, partes in renglones:
        celda = next(((x, es_hex(t)) for x, t in partes if es_hex(t)), None)
        if not celda:
            continue
        # el nombre: el texto más cercano a la izquierda del código, en su renglón
        nombres = [(x, t) for x, t in partes if x < celda[0] and celda[0] - x < 260 and re.search(r"[A-Za-z]{3}", t)]
        if not nombres:
            # la otra forma: el código arriba y «Azul aguamarina - Cabello» debajo, en la misma columna
            abajo = next((t for x2, y2, t in lineas if abs(x2 - celda[0]) < 30 and 4 < y2 - y < 26 and " - " in t), "")
            for parte in re.split(r",|\by\b", plano(abajo.rpartition(" - ")[2])):
                parte = parte.strip(" -_—.")
                if parte:
                    salida.setdefault(parte, color_de_hex(celda[1], de_pelo=parte.startswith(("cabel", "pelo"))))
            continue
        codigo, nombre = celda[1], plano(max(nombres)[1])
        parte = re.sub(r"\s*\(.*$", "", nombre).strip(" -_—").replace("cabelo", "cabello")
        tono = re.search(r"\((\w+)", nombre)
        tono = tono.group(1) if tono else "base"
        if tono not in ("base",) and parte in salida:
            continue   # la sombra y el brillo no cambian el color base
        salida[parte] = color_de_hex(codigo, de_pelo=parte.startswith(("cabel", "pelo")))
    return salida


def medidas_de(texto):
    """{'altura', 'busto', 'cintura', 'cadera', 'copa'} de «145 cm», «B: 74 cm / C: 54cm / Ca: 76 cm», «(Copa F)»."""
    t = texto.replace("：", ":")
    salida = {}
    for clave, patron in (("busto", r"\b(?:B|Busto|Bust)\s*:?\s*(\d{2,3})"),
                          ("cintura", r"\b(?:W|C|Cintura|Waist)\s*:?\s*(\d{2,3})"),
                          ("cadera", r"\b(?:H|Ca|Cadera|Hips?)\s*:?\s*(\d{2,3})")):
        m = re.search(patron, t, re.IGNORECASE)
        if m and 40 <= int(m.group(1)) <= 130:
            salida[clave] = int(m.group(1))
    copa = re.search(r"copa\s*([A-K])\b|\b([A-K])[ -]?cup\b", t, re.IGNORECASE)
    if copa:
        salida["copa"] = (copa.group(1) or copa.group(2)).upper()
    return salida


# Pelo, ojos y ropa a etiquetas ----------------------------------------------------------------------
LARGOS = [(r"muy larg", "very_long_hair"), (r"(media melena|medio|hombros|semilarg|medio-larg|medio larg)", "medium_hair"),
          (r"\blarg", "long_hair"), (r"muy cort", "very_short_hair"), (r"\bcort", "short_hair")]
PEINADOS = [(r"(dos coletas|coletas gemelas|coletas)", "twintails"), (r"coleta alta", "high_ponytail"),
            (r"\bcoleta\b", "ponytail"), (r"trenza lateral", "side_braid"), (r"trencitas", "braid"),
            (r"trenza", "braid"), (r"rodete|mono alto|chongo", "hair_bun"), (r"lacio|liso", "straight_hair"),
            (r"ondulad", "wavy_hair"), (r"rizad|crespo", "curly_hair"), (r"ahoge", "ahoge"),
            (r"flequillo recto|flequillo denso|recto y denso", "blunt_bangs"),
            (r"mechones? laterales|mechones? a los lados", "sidelocks"), (r"entre los ojos", "hair_between_eyes")]
ACCESORIOS_PELO = [(r"lazo|mono|moño", "hair_bow"), (r"cinta", "hair_ribbon"), (r"scrunchie|coletero", "scrunchie"),
                   (r"pasador|horquilla|broche de pelo", "hairclip"), (r"diadema|vincha", "hairband"),
                   (r"boina", "beret")]
PRENDAS = [  # (palabra, prenda Danbooru, ¿lleva color?)
    (r"blazer|saco", "blazer", True), (r"chaqueta|campera", "jacket", True), (r"camisa", "shirt", True),
    (r"corbata", "necktie", True),
    (r"la[zc]o (?:al cuello|escolar|del? uniforme|\((?:rojo|azul|verde|negro|blanco|amarillo|rosa)\))|corbata de (?:lazo|mono)|mono (?:al cuello|escolar)", "bowtie", True),
    (r"fald[ae] plisad|pollera plisad", "pleated_skirt", False),
    (r"fald[ae]\b|pollera", "skirt", True), (r"[bp][rlio]{1,2}azalete|brazal\b", "armband", True), (r"cinturon", "belt", False), (r"liguero|portaligas", "garter_straps", False),
    (r"medias largas|medias altas|medias (?:hasta|por encima)", "thighhighs", True),
    (r"medias (?:a|hasta|por) la rodilla|calcetas", "kneehighs", True), (r"calcetines|soquetes", "socks", True),
    (r"\bmedias\b", "thighhighs", True), (r"mocasines|zapatos escolares|zapatos", "loafers", False),
    (r"botas", "boots", True), (r"pin|broche", "brooch", False), (r"boina", "beret", False),
    (r"manga larga", "long_sleeves", False), (r"manga corta", "short_sleeves", False), (r"baston", "cane", False),
]
CON_COLOR = {"armband": "armband", "blazer": "jacket", "jacket": "jacket", "shirt": "shirt", "necktie": "necktie", "bowtie": "bowtie",
             "skirt": "skirt", "thighhighs": "thighhighs", "kneehighs": "socks", "socks": "socks", "boots": "boots"}
PALETA_PRENDA = {"armband": ("brazalete",), "blazer": ("uniforme", "blazer", "saco"), "jacket": ("chaqueta", "uniforme", "blazer"),
                 "shirt": ("camisa",), "necktie": ("corbata",), "bowtie": ("lazo (escuela)", "lazo", "mono"),
                 "skirt": ("falda", "pollera"), "thighhighs": ("medias",), "kneehighs": ("medias",),
                 "socks": ("medias", "calcetines"), "boots": ("botas", "zapatos")}
CUERPO = [(r"petite|menuda|pequena|fragil", "petite"), (r"delgad|esbelt", "slender"), (r"curvilin|curvy", "curvy"),
          (r"atletic|tonificad", "toned")]


def _todas(patrones, texto):
    return [etiqueta for patron, etiqueta in patrones if re.search(patron, texto)]


def _palabra_rara(w):
    w = w.strip(".,;:•·()")
    return bool(w) and (re.search(r".[A-ZÁÉÍÓÚ]", w) and re.search(r"[a-záéíóúñ]", w)
                        or (len(w) <= 2 and w[:1].isupper()) or re.search(r"[a-záéíóúñ][A-ZÁÉÍÓÚ]", w) or re.search(r"[^\w\-áéíóúñÁÉÍÓÚÑ]", w)
                        or (len(w) > 2 and w.isupper()) or (len(w) > 2 and not re.search(r"[aeiouáéíóúAEIOU]", w)))


def limpiar_ocr(texto):
    """El texto sin los pedazos que el OCR leyó mal («Lc ustan IOS SUIccs•»): un pedazo (entre comas o puntos) con
    muchas palabras raras (mayúsculas en el medio, sin vocales, símbolos) se descarta."""
    texto = " ".join(str(texto or "").split())
    inicio = re.match(r"^\(([^)]{0,40})\)\s*", texto)
    if inicio and sum(bool(_palabra_rara(w)) for w in inicio.group(1).split()) >= max(1, len(inicio.group(1).split()) / 2):
        texto = texto[inicio.end():]   # «(AoodM1bp ó&t01) Refinada…»: la aclaración ilegible del renglón de arriba
    pedazos = re.split(r"(?<=[.,;])\s+", texto)
    buenos = []
    for pedazo in pedazos:
        palabras = pedazo.split()
        # desde la primera palabra rara, si de ahí en adelante la mitad es rara, el resto es ilegible
        corte = next((i for i, w in enumerate(palabras) if _palabra_rara(w)
                      and sum(bool(_palabra_rara(x)) for x in palabras[i:]) >= len(palabras[i:]) / 2), None)
        if corte is None:
            buenos.append(pedazo)
            continue
        if palabras[:corte]:
            buenos.append(" ".join(palabras[:corte]))
        break   # lo que sigue a un pedazo ilegible suele ser otro bloque de la hoja
    return " ".join(buenos).strip(" ,;")


# Hojas oficiales en japonés -------------------------------------------------------------------------------------
COLORES_JA = [  # lo más específico primero
    ("ピンク", "pink"), ("桃", "pink"), ("紫", "purple"), ("すみれ", "purple"), ("赤", "red"), ("紅", "red"),
    ("水色", "light_blue"), ("青", "blue"), ("蒼", "blue"), ("緑", "green"), ("翠", "green"), ("金", "blonde"),
    ("黄", "yellow"), ("橙", "orange"), ("オレンジ", "orange"), ("茶", "brown"), ("銀", "silver"),
    ("灰", "grey"), ("グレー", "grey"), ("黒", "black"), ("白", "white"),
]
CAMPOS_JA = r"(身長|体重|スリーサイズ|3サイズ|バスト|ウエスト|ヒップ|性格|髪|瞳|誕生日|年齢|血液型|趣味|好き|嫌い|特技|所属|一人称|CV|声優)"


def ficha_japonesa(lineas):
    """{'medidas', 'personalidad', 'pelo', 'ojos'} de las líneas que leyó el OCR japonés. El OCR separa cada
    carácter con espacios: se juntan antes de buscar. La edad de la hoja no se usa (la edad es de la ficha)."""
    texto = unicodedata.normalize("NFKC", " ".join(x for _, _, x in lineas))
    junto = re.sub(r"\s+", "", texto)
    salida = {"medidas": {}, "personalidad": "", "pelo": "", "ojos": ""}
    m = re.search(r"身長[:：]?(\d{3})", junto)
    if m and 120 <= int(m.group(1)) <= 210:
        salida["medidas"]["altura"] = int(m.group(1))
    for clave, patron in (("busto", r"(?:バスト|B)[:：]?(\d{2,3})"), ("cintura", r"(?:ウエスト|ウェスト|W)[:：]?(\d{2,3})"),
                          ("cadera", r"(?:ヒップ|H)[:：]?(\d{2,3})")):
        m = re.search(patron, junto)
        if m and 40 <= int(m.group(1)) <= 130:
            salida["medidas"][clave] = int(m.group(1))
    m = re.search(r"([A-K])カップ|カップ[:：]?([A-K])|\(([A-K])\)", junto)
    if m:
        salida["medidas"]["copa"] = next(x for x in m.groups() if x)
    m = re.search(r"性格[:：]?(.+?)(?=" + CAMPOS_JA + r"[:：]|$)", junto)   # corta en el próximo «campo:»
    if m:
        salida["personalidad"] = m.group(1).strip("。、・:： ")[:200]
    for clave, patron in (("pelo", r"(?:髪色|髪の色|髪)[:：]?(.{1,6})"), ("ojos", r"(?:瞳の色|瞳|目の色)[:：]?(.{1,6})")):
        m = re.search(patron, junto)
        if m:
            salida[clave] = next((d for palabra, d in COLORES_JA if palabra in m.group(1)), "")
    return salida


def ficha_de_hoja(lineas, lineas_ja=()):
    """La ficha (positivo sin disparador, ropa, medidas, personalidad, detalles) de las líneas leídas de la hoja.
    «lineas_ja»: lo que leyó el OCR japonés de la misma hoja; completa lo que el castellano no leyó."""
    ficha = _ficha_de_hoja(lineas)
    if not lineas_ja:
        return ficha
    ja = ficha_japonesa(lineas_ja)
    for clave, valor in ja["medidas"].items():
        ficha["medidas"].setdefault(clave, valor)
    positivo = [x for x in ficha["positivo"].split(", ") if x]
    if ja["pelo"] and not any(x.endswith("_hair") and x.split("_")[0] in {c for _, c in COLORES + COLORES_JA}
                              or x == "strawberry_blonde" for x in positivo):
        positivo.insert(0, f"{ja['pelo']}_hair")
    if ja["ojos"] and not any("_eyes" in x for x in positivo):
        positivo.append(f"({ja['ojos']}_eyes:1.3)")
    ficha["positivo"] = ", ".join(dict.fromkeys(positivo))
    if ja["personalidad"] and not ficha["personalidad"]:
        ficha["personalidad"] = f"(hoja japonesa) {ja['personalidad']}"
    ficha["detalles"]["japones"] = ja
    return ficha


def _ficha_de_hoja(lineas):
    t = tabla(lineas)
    v = vinetas(lineas)
    p = paleta(lineas)
    todo = plano(" ".join(texto for _, _, texto in lineas))
    medidas = medidas_de(" ".join(t.get(k, "") for k in ("medidas", "busto", "cintura", "cadera")))
    altura = re.search(r"(\d{3})\s*cm", t.get("estatura", "") or t.get("altura", ""))
    if not altura:   # «145cm» suelto en una hoja en japonés («身長» no se lee): la única estatura posible
        sueltas = {int(x) for x in re.findall(r"\b(1[2-9]\d)\s*cm\b", todo)}
        altura = re.match(r"(\d+)", str(sueltas.pop())) if len(sueltas) == 1 else None
    if altura and 120 <= int(altura.group(1)) <= 210:
        medidas["altura"] = int(altura.group(1))
    if "busto" not in medidas and "busto" in todo:   # «Busto: 75 cm» suelto al lado del dibujo, sin tabla
        medidas = {**medidas_de(todo), **medidas}
    if "copa" not in medidas:
        medidas.update({k: x for k, x in medidas_de(todo).items() if k == "copa"})
    positivo, ropa = [], []
    cuerpo_texto = plano(t.get("tipo de cuerpo", "") + " " + t.get("complexion", ""))
    positivo += _todas(CUERPO, cuerpo_texto)
    # pelo: el color de la paleta manda; si no, el de «• Color:»
    pelo = plano(" ".join(v.get(k, "") for k in ("color", "largo", "estilo", "flequillo", "ahoge", "accesorios")))
    color_pelo = p.get("cabello") or p.get("pelo") or color_de_texto(v.get("color", ""))
    if "rubio fresa" in plano(v.get("color", "")):
        color_pelo = "strawberry_blonde"
    if color_pelo:
        positivo.append(color_pelo if color_pelo == "strawberry_blonde" else f"{color_pelo}_hair")
    positivo += _todas(LARGOS, plano(v.get("largo", "")))[:1] or _todas(LARGOS, pelo)[:1]
    positivo += _todas(PEINADOS, pelo)
    if "ahoge" in v or re.search(r"\bahoge\b", todo):
        positivo.append("ahoge")
    flequillo = plano(v.get("flequillo", ""))
    if re.search(r"dens|recto|cerquillo", flequillo):
        positivo.append("blunt_bangs")
    if re.search(r"centr|entre los ojos|en pico", flequillo):
        positivo.append("hair_between_eyes")
    if re.search(r"lateral|a los lados|largos? a los lados", flequillo):
        positivo.append("sidelocks")
    accesorios = plano(v.get("accesorios", "") + " " + " ".join(x for k, x in v.items() if k.startswith(("lazo", "cinta"))))
    color_lazo = p.get("lazo") or color_de_texto(" ".join(x for k, x in v.items()
                                                         if k.startswith(("lazo", "cinta")) and k.endswith(".color"))) \
        or color_de_texto(accesorios)
    for etiqueta in _todas(ACCESORIOS_PELO, accesorios):
        if etiqueta == "beret":
            ropa.append("beret")
            continue
        positivo.append(etiqueta)
        if etiqueta in ("hair_bow", "hair_ribbon") and color_lazo:
            positivo.append(f"{color_lazo}_{etiqueta.split('_')[1]}")
    # ojos: la paleta o la descripción al lado de «Ojos»
    # solo cerca de la palabra «Ojos»: «Rojo vivo - Vestido» de la paleta daba ojos rojos
    de_ojos = [(x, y) for x, y, texto in lineas if re.search(r"\bojos?\b", plano(texto))]
    ojos_texto = " ".join(texto for x, y, texto in lineas if any(abs(x - a) < 280 and abs(y - b) < 70 for a, b in de_ojos)
                          and re.match(r"^(rojo|azul|verde|violeta|morado|purpur|amarill|"
                                                                   r"castan|ambar|dorad|celeste|gris|negro|rosa|carmes)",
                                                                   plano(texto)))
    color_ojos = p.get("ojos") or color_de_texto(ojos_texto)
    if color_ojos in ("black", "grey") and color_de_texto(ojos_texto) not in ("", "black", "grey"):
        color_ojos = color_de_texto(ojos_texto)   # el hex oscuro se leyó negro; el texto dice el tono
    if color_ojos:
        positivo.append(f"({color_ojos}_eyes:1.3)")
    # ropa: el desglose de la vestimenta principal, cada prenda con el color de la paleta
    seccion = [texto for x, y, texto in lineas]
    vestimenta = plano(" ".join(seccion))
    for patron, prenda, colorea in PRENDAS:
        if re.search(patron, vestimenta) and prenda not in ropa:
            if prenda == "thighhighs" and "kneehighs" in ropa:
                continue
            if prenda == "skirt" and "pleated_skirt" in ropa:
                prenda_color = "skirt"
            else:
                prenda_color = prenda
            ropa.append(prenda)
            if colorea:
                escrito = re.search("(?:" + patron + r")[a-z]*[^.,;()]{0,22}?\((?P<col>\w+(?: \w+)?)\)", vestimenta)
                escrito = color_de_texto(escrito.group("col")) if escrito else ""
                color = escrito or next((p[k] for k in PALETA_PRENDA.get(prenda_color, ()) if k in p), "") or color_de_texto(
                    " ".join(x for k, x in v.items() if k.startswith(PALETA_PRENDA.get(prenda_color, ("-",)))
                             and k.endswith(".color")))
                if color:
                    ropa.append(f"{color}_{CON_COLOR.get(prenda_color, prenda_color)}")
    if "skirt" in ropa and "pleated_skirt" in ropa:
        ropa.remove("skirt")
    if "jacket" in ropa and "blazer" in ropa:
        ropa.remove("jacket")
    zapatos = p.get("zapatos")
    if zapatos:
        ropa.append(f"{zapatos}_footwear")
    personalidad = limpiar_ocr(t.get("personalidad", ""))
    return {"positivo": ", ".join(dict.fromkeys(positivo)), "ropa": ", ".join(dict.fromkeys(ropa)),
            "medidas": medidas, "personalidad": personalidad.rstrip(" .") + ("." if personalidad else ""),
            "detalles": {"tabla": t, "vinetas": v, "paleta": p}}


# Trajes alternativos de la hoja --------------------------------------------------------------------------------
# Las hojas traen una sección «TRAJES ALTERNATIVOS / OUTFITS» con una fila de imágenes y el nombre de cada traje
# debajo. Acá se ubica la caja de cada imagen (las columnas son parejas entre el título y la sección de al lado);
# entrenador/trajes_hoja.py la recorta y la etiqueta con WD para sacar sus prendas. Es lo que se hacía a mano con
# las hojas de Classroom of the Elite (11-12-2026): los trajes del dataset traían armaduras y enfermeras de fan art.
TITULO_TRAJES = re.compile(r"trajes?\s+alternativ|outfits?\b|vestuario\s+alternativ")
NOMBRES_TRAJE = (   # (patrón sobre el texto leído, con los errores típicos del OCR; nombre)
    (r"unifor.*(sin|cin)\s*blaz|sin\s*blaz", "Uniforme sin blazer"),
    (r"unifor|blazer", "Uniforme"),
    (r"depor|deper|gimnas|sport|educaci.n\s*f", "Deportivo"),
    (r"ba[nñ]o|batio|bano\b|playa|piscina|swim|bikini|malla", "Traje de baño"),
    (r"estar|relaj|en\s*casa|pijama|dormir", "Ropa de estar"),
    (r"vestido|formal|fermal|fiesta|gala", "Vestido formal"),
    (r"paseo", "De paseo"),
    (r"salida", "Casual de salida"),
    (r"casu.l.*invier", "Casual de invierno"),
    (r"casu.l.*verano", "Casual de verano"),
    (r"invier|abrigo|frio", "Invierno"),
    (r"verano|calor", "Verano"),
    (r"kimono|yukata", "Kimono"),
    (r"casual|diari|rapa|repa", "Casual"),
)


def nombre_traje(texto):
    t = plano(texto)
    return next((nombre for patron, nombre in NOMBRES_TRAJE if re.search(patron, t)),
                " ".join(texto.split()).strip(" ()").capitalize() or "Traje")


def trajes_de_hoja(lineas, ancho):
    """[{nombre, caja: [x0, y0, x1, y1]}] de la sección de trajes alternativos de la hoja; [] si no la tiene."""
    titulo = next(((x, y) for x, y, t in lineas if TITULO_TRAJES.search(plano(t))), None)
    if not titulo:
        return []
    tx, ty = titulo
    vecinos = [x for x, y, t in lineas if abs(y - ty) <= 14 and x > tx + 150]   # el título de la sección de al lado
    izquierda, derecha = max(0, tx - 10), (min(vecinos) - 8 if vecinos else ancho)
    debajo = sorted(((x, y, t) for x, y, t in lineas if izquierda <= x < derecha and ty + 60 < y < ty + 500
                     and not TITULO_TRAJES.search(plano(t))), key=lambda l: l[1])
    if not debajo:
        return []
    fila = debajo[0][1]
    primeras = sorted(x for x, y, t in debajo if y <= fila + 8)
    columnas = []
    for x in primeras:   # «raje» y «e bano» leídos aparte son un solo nombre
        if columnas and x - columnas[-1] < 45:
            continue
        columnas.append(x)
    if not 2 <= len(columnas) <= 10:
        return []
    paso = (derecha - izquierda) / len(columnas)
    nombres = [[] for _ in columnas]
    for x, y, t in debajo:
        if y <= fila + 30:   # el nombre ocupa una o dos líneas
            nombres[min(len(columnas) - 1, max(0, int((x - izquierda + 4) / paso)))].append((y, x, t))
    trajes = []
    for i, partes in enumerate(nombres):
        texto = " ".join(t for _, _, t in sorted(partes))
        trajes.append({"nombre": nombre_traje(texto), "leido": texto,
                       "caja": [round(izquierda + i * paso), ty + 20, round(izquierda + (i + 1) * paso), fila - 3]})
    vistos = set()
    for traje in trajes:   # dos «Casual» en la misma hoja: el segundo con su número
        base, n = traje["nombre"], 2
        while traje["nombre"] in vistos:
            traje["nombre"], n = f"{base} {n}", n + 1
        vistos.add(traje["nombre"])
    return trajes


def guardar_trajes_hoja(carpeta):
    """Ubica los trajes alternativos de las hojas de «hojas/» y los deja en «trajes-hoja.json» para que
    entrenador/trajes_hoja.py los etiquete. Una vez por hoja (si cambian las hojas, se vuelve a leer)."""
    from PIL import Image
    carpeta = Path(carpeta)
    hojas = sorted((p for p in (carpeta / "hojas").glob("*") if p.suffix.lower() in EXTENSIONES),
                   key=lambda p: (p.name.startswith("web-"), p.name.lower())) if (carpeta / "hojas").is_dir() else []
    destino = carpeta / "trajes-hoja.json"
    try:
        previo = json.loads(destino.read_text(encoding="utf-8")) if destino.is_file() else {}
    except (OSError, ValueError):
        previo = {}
    if previo.get("oficial") and previo.get("lineas"):
        return previo   # los de la página oficial (puente/sitio_oficial.py) mandan sobre los de una hoja
    if previo.get("hoja") and (carpeta / "hojas" / previo["hoja"]).is_file():
        return previo
    for hoja in hojas:
        with Image.open(hoja) as imagen:
            ancho = imagen.width
        trajes = trajes_de_hoja(ocr(hoja), ancho)
        if trajes:
            datos = {"hoja": hoja.name, "trajes": trajes}
            destino.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
            return datos
    return {}


CONSULTAS_HOJA = ("reference_sheet", "color_guide", "settei", "turnaround")
MARCA_BUSCADAS = ".buscadas-en-la-web"


def hojas_web(carpeta, etiqueta, maximo=4):
    """Busca en Danbooru las hojas del personaje (reference_sheet, color_guide, settei, turnaround; primero el arte
    oficial) y las guarda en «hojas/» como «web-danbooru-<id>»: el OCR las lee como las que pasa el usuario. Una vez
    por dataset (queda la marca «.buscadas-en-la-web»). Devuelve las guardadas."""
    from urllib.request import Request, urlopen
    from puente.imagenes_web import AGENT, _get
    carpeta = Path(carpeta) / "hojas"
    if not etiqueta or (carpeta / MARCA_BUSCADAS).is_file():
        return []
    from puente.refinador import same_character
    mismos = same_character(etiqueta)   # las etiquetas implicadas de una versión no son otro personaje
    posts = {}
    for consulta in CONSULTAS_HOJA:
        try:
            for post in _get("/posts.json", {"tags": f"{etiqueta} {consulta}", "limit": 20}) or []:
                # solo las del personaje solo: una imagen grupal con la etiqueta de hoja no sirve (recortes ajenos)
                if post.get("rating") in ("g", "s") and post.get("file_url") and post.get("id") not in posts \
                        and set(str(post.get("tag_string_character") or "").split()) <= mismos:
                    posts[post["id"]] = post
        except Exception:  # noqa: BLE001 — sin internet o Danbooru caído: se intenta en el próximo entrenamiento
            return []
    # primero el arte oficial, después las que traen texto legible (inglés o castellano) y las más grandes
    def orden(post):
        etiquetas = set(str(post.get("tag_string", "")).split())
        return ("official_art" not in etiquetas and "settei" not in etiquetas,
                not etiquetas & {"english_text", "spanish_text", "translated"},
                -(post.get("image_width") or 0) * (post.get("image_height") or 0))
    guardadas = []
    carpeta.mkdir(parents=True, exist_ok=True)
    for post in sorted(posts.values(), key=orden)[:maximo]:
        extension = Path(str(post["file_url"]).split("?")[0]).suffix.lower()
        if extension not in EXTENSIONES:
            continue
        destino = carpeta / f"web-danbooru-{post['id']}{extension}"
        try:
            with urlopen(Request(post["file_url"], headers={"User-Agent": AGENT}), timeout=40) as respuesta:
                datos = respuesta.read(40_000_000)
        except Exception:  # noqa: BLE001
            continue
        if len(datos) < 40_000_000:
            destino.write_bytes(datos)
            guardadas.append(destino)
    (carpeta / MARCA_BUSCADAS).write_text(f"{etiqueta}: {len(guardadas)} hojas\n", encoding="utf-8")
    return guardadas


def leer_hojas(carpeta):
    """Lee las hojas de «hojas/» del dataset y escribe «ficha-usuario.json» (si no hay uno escrito a mano). Devuelve
    la ficha o {}. Varias hojas: la primera manda y las otras completan lo que falte."""
    carpeta = Path(carpeta)
    hojas = sorted((p for p in (carpeta / "hojas").glob("*") if p.suffix.lower() in EXTENSIONES),
                   key=lambda p: (p.name.startswith("web-"), p.name.lower())) if (carpeta / "hojas").is_dir() else []
    destino = carpeta / "ficha-usuario.json"
    if not hojas:
        return {}
    if destino.is_file():
        try:
            actual = json.loads(destino.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            actual = {}
        if actual and not str(actual.get("fuente", "")).startswith("hoja leída"):
            return actual   # la escrita a mano (o por Claude desde la hoja) no se pisa
    ficha = {}
    for hoja in hojas:
        leida = ficha_de_hoja(ocr(hoja), ocr(hoja, "ja") if japones_disponible() else ())
        for clave, valor in leida.items():
            if valor and not ficha.get(clave):
                ficha[clave] = valor
    if not ficha.get("positivo") and not ficha.get("ropa") and not ficha.get("medidas"):
        return {}
    ficha["fuente"] = "hoja leída: " + ", ".join(h.name for h in hojas)
    destino.write_text(json.dumps(ficha, ensure_ascii=False, indent=1), encoding="utf-8")
    return ficha


if __name__ == "__main__":
    import sys
    print(json.dumps(ficha_de_hoja(ocr(sys.argv[1]), ocr(sys.argv[1], "ja") if japones_disponible() else ()),
                     ensure_ascii=False, indent=1))
