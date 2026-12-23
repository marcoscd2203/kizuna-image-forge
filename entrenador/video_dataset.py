"""Del enlace de un video a un dataset de LoRA: fotogramas del personaje, recortados y descritos.

Corre con el Python de ComfyUI (python_embeded), igual que entrenar_lora.py. Las piezas que ComfyUI no trae
(yt-dlp, onnxruntime, OpenCV) se instalan aparte en --herramientas/lib, sin tocar las librerías del motor; el
etiquetador WD (anime) y el detector de caras anime se descargan una sola vez a --herramientas/modelos.

Es la técnica que se usa a mano para una LoRA precisa desde un video:
1. Bajar el video (hasta 1080p, solo imagen).
2. Tomar un fotograma cada medio segundo y descartar los oscuros, borrosos y los de transición.
3. Encontrar las caras anime y recortar dos cuadrados por cara: uno de cuerpo (cabeza arriba, el cuerpo
   debajo) para el traje y uno de retrato para la cara y los ojos en detalle.
4. Etiquetar cada recorte con el etiquetador WD y quedarse con el personaje principal: el que más aparece
   o el que coincide con el nombre pedido. Los chibi y los recortes con varios personajes se descartan.
5. Sacar los casi repetidos y repartir los elegidos a lo largo de todo el video.
6. Guardar cada recorte con su .txt: rasgos, ropa (escote incluido), encuadre, pose, expresión y fondo, más
   «anime_screencap» para que el disparador no se quede con el estilo del video.

Avanza escribiendo líneas «ETAPA: …» (lo que hace ahora), «AVANCE {json}» (fase 1-5, porcentaje del total y
segundos que faltan) y «DETALLE: …» (lo que va encontrando), y termina con una línea «RESULTADO {json}».
"""
import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

# OpenCV 4: la 5 ya no trae los detectores en cascada que usa el de caras anime.
PAQUETES = ("yt-dlp", "onnxruntime", "opencv-python-headless<5")
ETIQUETADOR = "SmilingWolf/wd-vit-tagger-v3"
CARAS_XML = "https://raw.githubusercontent.com/nagadomi/lbpcascade_animeface/master/lbpcascade_animeface.xml"
CADA = 0.5            # segundos entre fotogramas mirados
UMBRAL = 0.35         # etiquetas generales del etiquetador
UMBRAL_PERSONAJE = 0.6
HUELLA_IGUAL = 26     # bits de 256 del dHash: por debajo, el mismo recorte
HUELLA_PARECIDA = 120 # por debajo, repetido si además las etiquetas coinciden (el fondo animado mueve mucho la huella)
MISMAS_ETIQUETAS = 0.95
COLOR_MINIMO = 0.45  # del croma típico del video: por debajo, escena lavada (gris, sepia)
LADO_MINIMO = 320     # recortes más chicos que esto no sirven para entrenar a 512
LADO_GUARDADO = 1024
CERCA = 3.4           # lado del recorte de retrato, en anchos de cara (el de cuerpo usa 7.5)
LEJOS = 7.5
PARTE_RETRATOS = 0.4  # de los elegidos, cuántos de retrato: la cara se aprende de cerca, el traje de lejos
MAXIMO_MINUTOS = 30   # de videos más largos se mira solo esta parte, repartida
MUESTRAS_PANTALLA = 48  # fotogramas repartidos para encontrar lo fijo de la pantalla (cuadros de diálogo, menús)
# Etiquetas que no describen la imagen o que atarían algo que no es del personaje.
FUERA = re.compile(r"^(rating_|general$|sensitive$|questionable$|explicit$|signature|watermark|artist_name|"
                   r"twitter_username|web_address|subtitled|(.*_)?text$|text_focus|(.*_)?logo$|copyright_name|"
                   r"character_name|song_name|lyrics|dated|letterboxed|border|pillarboxed|viewfinder|recording|"
                   r"battery_indicator|user_interface|(fake_)?(phone_)?screenshot|fake_screenshot|progress_bar|"
                   r"timestamp|subtitles|camera_ui|health_bar|cursor|scrollbar|play_button|youtube|cosplay$)")
# Texto pintado en la ilustración: carteles de festejo, firmas, usuarios, logos y marcos. La LoRA lo aprende como
# parte del personaje y lo garabatea en todas las escenas (Alina salía con «Congratulations» en cada imagen). Con
# Anima Turbo (CFG 1) el negativo no lo saca: la única defensa es que no entre al dataset. El etiquetador lo ve con
# poca seguridad (una firma chica da 0.2), por eso tiene un umbral propio mucho más bajo que el de las demás.
TEXTO = re.compile(r"^(signature|artist_name|(.+_)?username|watermark|web_address|dated|text|(.+_)?text|"
                   r"text_focus|speech_bubble|thought_bubble|spoken_.+|(.+_)?logo|copyright_name|copyright_notice|"
                   r"copyright|character_name|series_name|company_name|circle_name|song_name|lyrics|subtitled|"
                   r"sound_effects|translated|translation_request|happy_(birthday|new_year|valentine|halloween|"
                   r"easter|tanabata|white_day|anniversary|holidays)|merry_christmas|congratulations|"
                   r"(.+_)?celebration|thank_you|countdown|(white|black|outside|colored|rounded)_border|border|"
                   r"framed|letterboxed|pillarboxed|title|caption|qr_code|barcode|autograph)$")
UMBRAL_TEXTO = 0.12
UMBRAL_TEXTO_VIDEO = 0.3   # los fotogramas ya vienen sin cuadros de diálogo; un cartel al fondo no tira la escena


# Firmas, usuarios, logos y marcos van en un borde: recortando ese borde la imagen se puede usar. El texto pintado
# en el medio (globos, carteles) no se salva así.
RESCATABLE = re.compile(r"^(signature|artist_name|(.+_)?username|watermark|web_address|dated|(.+_)?logo|"
                        r"border|framed|(white|black|outside|colored|rounded)_border|pillarboxed|autograph)$")
# (arriba, abajo, izquierda, derecha) en fracción del lado: primero lo que menos corta
RECORTES = ((0, .1, 0, 0), (0, 0, 0, .1), (0, 0, .1, 0), (.1, 0, 0, 0), (0, .1, 0, .1), (0, .1, .1, 0),
            (0, .18, 0, 0), (.06, .06, .06, .06), (0, .16, 0, .16), (0, .16, .16, 0), (.1, .1, .1, .1))


def recortar_texto(etiquetador, rgb, textos, lado_minimo=512):
    """La imagen sin la firma, el usuario o el marco del borde: prueba recortes cada vez más grandes y devuelve el
    primero en el que el etiquetador ya no ve texto (con la mitad del umbral del filtro), o None si no se salva."""
    if not textos or not all(RESCATABLE.match(t) for t in textos):
        return None
    alto, ancho = rgb.shape[:2]
    for arriba, abajo, izquierda, derecha in RECORTES:
        recorte = rgb[int(alto * arriba):alto - int(alto * abajo), int(ancho * izquierda):ancho - int(ancho * derecha)]
        if min(recorte.shape[:2]) < lado_minimo:
            continue
        probs = etiquetador.probabilidades(recorte)
        # más exigente que el filtro: un recorte que todavía deja ver medio cartel no se acepta
        if not any(probs[i] >= UMBRAL_TEXTO / 2 and etiquetador.categorias[i] == 0 for i in etiquetador.de_texto):
            return recorte.copy()
    return None


def con_texto(generales, umbral=UMBRAL_TEXTO):
    """Las etiquetas de texto o marco que el etiquetador ve en la imagen, de la más segura a la menos."""
    return sorted((t for t, p in generales.items() if p >= umbral and TEXTO.match(t)), key=lambda t: -generales[t])
# Pelo y ojos: la firma del personaje para separarlo del resto de los que salen en el video.
ESCOTE = re.compile(r"(^|_)(cleavage|cutout|neckline)($|_)")
FIRMA = re.compile(r"_(hair|eyes)$")
NO_FIRMA = {"long_hair", "short_hair", "medium_hair", "very_long_hair", "absurdly_long_hair", "very_short_hair",
            "hair_between_eyes", "closed_eyes", "half-closed_eyes", "multicolored_hair", "two-tone_hair",
            "streaked_hair", "gradient_hair", "floating_hair", "messy_hair", "wet_hair", "hair_over_eyes",
            "one_eye_closed", "empty_eyes", "glowing_eyes", "heterochromia", "hair_ornament", "colored_inner_hair"}
VARIOS = {"multiple_girls", "multiple_boys", "2girls", "3girls", "4girls", "5girls", "6+girls", "2boys", "3boys",
          "1girl 1boy", "group", "crowd"}


# Fases del dataset y el tramo de la barra que ocupa cada una (la 6, el entrenamiento, la sigue el programa).
TRAMOS = {1: (0, 8), 2: (8, 25), 3: (25, 90), 4: (90, 94), 5: (94, 100)}


def etapa(texto):
    print(f"ETAPA: {texto}", flush=True)


def avance(fase, fraccion=0.0, restante=None):
    desde, hasta = TRAMOS[fase]
    pct = desde + (hasta - desde) * max(0.0, min(1.0, fraccion))
    print("AVANCE " + json.dumps({"fase": fase, "pct": round(pct, 1),
                                  "restante": int(restante) if restante is not None else None}), flush=True)


def detalle(texto):
    print(f"DETALLE: {texto}", flush=True)


def reloj(segundos):
    segundos = int(segundos or 0)
    return f"{segundos // 3600}:{segundos // 60 % 60:02d}:{segundos % 60:02d}" if segundos >= 3600 \
        else f"{segundos // 60}:{segundos % 60:02d}"


def megas(n):
    return f"{(n or 0) / 1048576:.1f} MB"


# Herramientas ---------------------------------------------------------------------------------
def preparar_librerias(lib):
    """Instala yt-dlp, onnxruntime y OpenCV en una carpeta propia la primera vez (sin dependencias: numpy ya
    está en ComfyUI) y la suma al final de sys.path, así nunca reemplaza una librería del motor."""
    lib.mkdir(parents=True, exist_ok=True)
    if str(lib) not in sys.path:
        sys.path.append(str(lib))
    actualizar_yt_dlp(lib)
    faltan = []
    for paquete, modulo, pieza in zip(PAQUETES, ("yt_dlp", "onnxruntime", "cv2"),
                                      ("YoutubeDL", "InferenceSession", "CascadeClassifier")):
        try:
            if not hasattr(__import__(modulo), pieza):
                raise ImportError(modulo)
        except ImportError:
            faltan.append(paquete)
    if faltan:
        etapa("Instalando las herramientas de video (una sola vez)…")
        detalle("Instalando " + ", ".join(faltan) + " (solo la primera vez).")
        subprocess.run([sys.executable, "-s", "-m", "pip", "install", "--disable-pip-version-check", "-q",
                        "--no-deps", "--upgrade", "--target", str(lib), *faltan], check=True,
                       stdout=sys.stdout, stderr=sys.stdout)
        import importlib
        importlib.invalidate_caches()


def version_yt_dlp(lib):
    """La versión instalada de yt-dlp (fecha «2026.12.6») sin importarlo: así se puede actualizar antes."""
    versiones = [tuple(int(n) for n in found.groups()) for info in Path(lib).glob("yt_dlp-*.dist-info")
                 if (found := re.match(r"yt_dlp-(\d{4})\.(\d{1,2})\.(\d{1,2})", info.name))]
    return max(versiones) if versiones else None


def actualizar_yt_dlp(lib, dias=7):
    """YouTube cambia seguido y un yt-dlp viejo termina en «HTTP Error 403: Forbidden» (18-12-2026: se instalaba
    una sola vez y nunca se actualizaba). Si tiene más de una semana, se actualiza; sin internet sigue el que hay."""
    import datetime
    version = version_yt_dlp(lib)
    if not version:
        return
    try:
        edad = (datetime.date.today() - datetime.date(*version)).days
    except ValueError:
        return
    marca = Path(lib).parent / "yt-dlp-revisado.txt"
    try:
        revisado = time.time() - marca.stat().st_mtime < 86400
    except OSError:
        revisado = False
    if edad < dias or revisado:   # una vez por día: con varios videos seguidos se reinstalaba en cada uno
        return
    try:
        marca.write_text("Última búsqueda de una versión nueva de yt-dlp.", encoding="utf-8")
    except OSError:
        pass
    etapa("Actualizando el descargador de video…")
    resultado = subprocess.run([sys.executable, "-s", "-m", "pip", "install", "--disable-pip-version-check", "-q",
                                "--no-deps", "--upgrade", "--target", str(lib), "yt-dlp"],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    nueva = version_yt_dlp(lib)
    if resultado.returncode == 0 and nueva:   # pip --target deja la carpeta de la versión anterior
        for vieja in Path(lib).glob("yt_dlp-*.dist-info"):
            if not vieja.name.startswith("yt_dlp-" + ".".join(map(str, nueva)) + "."):
                shutil.rmtree(vieja, ignore_errors=True)
    if resultado.returncode == 0 and nueva and nueva != version:
        detalle("Descargador de video actualizado: " + ".".join(map(str, version)) + " a la " + ".".join(map(str, nueva)) + ".")
    elif resultado.returncode != 0:
        detalle("No se pudo actualizar el descargador de video (¿sin internet?): sigue el instalado.")


def preparar_modelos(carpeta):
    carpeta.mkdir(parents=True, exist_ok=True)
    modelo, tags, caras = carpeta / "wd-vit-tagger-v3.onnx", carpeta / "wd-vit-tagger-v3.csv", carpeta / "animeface.xml"
    if not (modelo.is_file() and tags.is_file()):
        etapa("Descargando el etiquetador de anime (unos 380 MB, una sola vez)…")
        detalle("Descargando el etiquetador WD de anime (unos 380 MB, solo la primera vez).")
        from huggingface_hub import hf_hub_download
        with tempfile.TemporaryDirectory(dir=carpeta) as tmp:
            shutil.move(hf_hub_download(ETIQUETADOR, "selected_tags.csv", local_dir=tmp), tags)
            shutil.move(hf_hub_download(ETIQUETADOR, "model.onnx", local_dir=tmp), modelo)
    if not caras.is_file():
        import urllib.request
        etapa("Descargando el detector de caras anime…")
        with urllib.request.urlopen(CARAS_XML, timeout=60) as respuesta:
            datos = respuesta.read()
        if b"<opencv_storage>" not in datos[:4096]:   # va después del comentario con la licencia (~1 KB)
            raise RuntimeError("No se pudo descargar el detector de caras.")
        caras.write_bytes(datos)
    return modelo, tags, caras


# Video ----------------------------------------------------------------------------------------
def bajar_video(url, carpeta):
    """Un archivo local se usa tal cual; un enlace se baja con yt-dlp (solo imagen, hasta 1080p, sin ffmpeg)."""
    if Path(url).is_file():
        detalle(f"Archivo de esta PC: {Path(url).name} ({megas(Path(url).stat().st_size)}).")
        avance(2, 1)
        return Path(url), Path(url).stem
    import yt_dlp
    etapa("Consultando el enlace del video…")
    detalle(f"Enlace: {url}")
    ultimo = [0.0]

    def progreso(d):
        if d.get("status") == "downloading" and time.time() - ultimo[0] > 1:
            ultimo[0] = time.time()
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            bajado = d.get("downloaded_bytes") or 0
            if total:
                velocidad = f" · {megas(d['speed'])}/s" if d.get("speed") else ""
                etapa(f"Descargando el video… {int(bajado * 100 / total)}% · {megas(bajado)} de {megas(total)}"
                      f"{velocidad}")
                avance(2, bajado / total, d.get("eta"))
        elif d.get("status") == "finished":
            detalle(f"Video descargado ({megas(d.get('total_bytes') or d.get('downloaded_bytes'))}).")

    opciones = {
        "format": "bv*[height<=1080][ext=mp4]/bv*[height<=1080]/b[height<=1080]/b",
        "outtmpl": str(carpeta / "video.%(ext)s"), "noplaylist": True, "quiet": True, "no_warnings": True,
        "progress_hooks": [progreso], "retries": 5, "concurrent_fragment_downloads": 4,
    }
    # YouTube a veces rechaza la descarga con 403 (enlaces que vencen o se niegan sin motivo): se reintenta con
    # enlaces nuevos antes de dar el video por perdido. El mismo video bajaba 5 de 5 veces minutos después.
    intentos = 4
    for intento in range(1, intentos + 1):
        try:
            with yt_dlp.YoutubeDL(opciones) as ydl:
                info = ydl.extract_info(url, download=False)
                if intento == 1:
                    partes = [f"«{info.get('title')}»" if info.get("title") else "",
                              f"de {info['uploader']}" if info.get("uploader") else "",
                              reloj(info["duration"]) if info.get("duration") else ""]
                    detalle("Video: " + " · ".join(p for p in partes if p))
                etapa("Descargando el video…")
                info = ydl.process_ie_result(info, download=True)
                archivo = Path(ydl.prepare_filename(info))
            break
        except yt_dlp.utils.DownloadError as error:
            texto = str(error)
            pasajero = any(clave in texto for clave in ("403", "Forbidden", "unable to download", "timed out",
                                                         "Connection", "HTTP Error 5"))
            if not pasajero or intento == intentos:
                raise
            for resto in carpeta.glob("video.*"):
                resto.unlink(missing_ok=True)
            detalle(f"YouTube rechazó la descarga ({texto.split(':')[-1].strip()[:60]}): reintento {intento + 1} de "
                    f"{intentos}…")
            time.sleep(3 * intento)
    if not archivo.is_file():
        encontrados = sorted(carpeta.glob("video.*"))
        if not encontrados:
            raise RuntimeError("No se pudo descargar el video.")
        archivo = encontrados[0]
    avance(2, 1)
    return archivo, str(info.get("title") or "")


def datos_video(archivo):
    """(duración en segundos, ancho, alto, cuadros por segundo) para el registro y el tiempo que falta."""
    import av
    with av.open(str(archivo)) as contenedor:
        stream = contenedor.streams.video[0]
        duracion = float(stream.duration * stream.time_base) if stream.duration else (
            contenedor.duration / 1_000_000 if contenedor.duration else 0)
        fps = float(stream.average_rate) if stream.average_rate else 0
        return duracion, stream.codec_context.width, stream.codec_context.height, fps


def fotogramas(archivo):
    """(segundo, imagen RGB) cada CADA segundos, leyendo el video con PyAV (viene con ComfyUI)."""
    import av
    with av.open(str(archivo)) as contenedor:
        stream = contenedor.streams.video[0]
        stream.thread_type = "AUTO"
        duracion = float(stream.duration * stream.time_base) if stream.duration else (
            contenedor.duration / 1_000_000 if contenedor.duration else 0)
        paso = CADA if not duracion or duracion <= MAXIMO_MINUTOS * 60 else duracion / (MAXIMO_MINUTOS * 120)
        siguiente = 0.25
        for frame in contenedor.decode(stream):
            if frame.time is None or frame.time < siguiente:
                continue
            siguiente = frame.time + paso
            yield frame.time, duracion, frame.to_ndarray(format="rgb24")


# Etiquetador ----------------------------------------------------------------------------------
class Etiquetador:
    def __init__(self, modelo, tags):
        import onnxruntime as ort
        proveedores = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in ort.get_available_providers()]
        from memoria_modelos import Sesion
        self.sesion = Sesion(ort.InferenceSession(str(modelo), providers=proveedores), modelo)
        self.gpu = "CUDAExecutionProvider" in self.sesion.get_providers()
        self.entrada = self.sesion.get_inputs()[0]
        self.lado = int(self.entrada.shape[1])
        with open(tags, encoding="utf-8") as f:
            filas = list(csv.DictReader(f))
        self.nombres = [f["name"] for f in filas]
        self.categorias = [int(f["category"]) for f in filas]
        # las de texto entran con su umbral bajo: si no, una firma o un cartel pasan como imagen limpia
        self.de_texto = {i for i, n in enumerate(self.nombres) if TEXTO.match(n)}

    def umbral(self, indice):
        return UMBRAL_TEXTO if indice in self.de_texto else UMBRAL

    def probabilidades(self, rgb):
        import cv2
        import numpy as np
        alto, ancho = rgb.shape[:2]
        lado = max(alto, ancho)
        lienzo = np.full((lado, lado, 3), 255, np.uint8)
        lienzo[(lado - alto) // 2:(lado - alto) // 2 + alto, (lado - ancho) // 2:(lado - ancho) // 2 + ancho] = rgb
        lienzo = cv2.resize(lienzo, (self.lado, self.lado), interpolation=cv2.INTER_AREA)
        entrada = lienzo[:, :, ::-1].astype(np.float32)[None]   # BGR, 0-255, como lo entrenaron
        return self.sesion.run(None, {self.entrada.name: entrada})[0][0]

    def __call__(self, rgb):
        probs = self.probabilidades(rgb)
        generales, personajes = {}, {}
        for i, (nombre, categoria, p) in enumerate(zip(self.nombres, self.categorias, probs)):
            if categoria == 4 and p >= UMBRAL_PERSONAJE:
                personajes[nombre] = float(p)
            elif categoria == 0 and p >= self.umbral(i):
                generales[nombre] = float(p)
        return generales, personajes


# Lo fijo de la pantalla --------------------------------------------------------------------------
def lineas(rgb):
    """Alturas (0-1) de los bordes horizontales largos del fotograma: el filo de un cuadro de diálogo, de una barra
    de menú o de las franjas negras. En el dibujo del personaje casi no hay rectas que crucen un tercio del cuadro."""
    import cv2
    import numpy as np
    ancho = 480
    alto = max(1, int(rgb.shape[0] * ancho / rgb.shape[1]))
    gris = cv2.cvtColor(cv2.resize(rgb, (ancho, alto), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
    borde = (np.abs(np.diff(gris.astype(np.int16), axis=0)) > 14).astype(np.uint8)
    borde = cv2.morphologyEx(borde, cv2.MORPH_CLOSE, np.ones((1, 9), np.uint8))
    marco = np.pad(borde, ((0, 0), (1, 1)))
    salida = set()
    for y, fila in enumerate(np.diff(marco, axis=1)):
        inicios, fines = np.flatnonzero(fila == 1), np.flatnonzero(fila == 255)
        if len(inicios) and (fines - inicios).max() >= ancho * 0.3:
            salida.add(round((y + 1) * 100 / alto))
    return salida


def lineas_fijas(archivo, duracion):
    """Los bordes que se repiten a la misma altura en muchos fotogramas son de la pantalla, no del dibujo: el
    cuadro de diálogo de un video estilo novela visual, la letra de la canción en una caja, la interfaz de un
    juego. Se buscan en fotogramas repartidos por todo el video."""
    import av
    if not duracion:
        return set()
    cuenta, vistos = Counter(), 0
    with av.open(str(archivo)) as contenedor:
        stream = contenedor.streams.video[0]
        for k in range(MUESTRAS_PANTALLA):
            momento = duracion * (k + 0.5) / MUESTRAS_PANTALLA
            try:
                contenedor.seek(int(momento / stream.time_base), stream=stream)
                for frame in contenedor.decode(stream):
                    if frame.time is not None and frame.time >= momento - 0.05:
                        break
                else:
                    continue
            except (av.error.FFmpegError, StopIteration):  # noqa: PERF203 — un salto fallido no frena el resto
                continue
            vistos += 1
            cuenta.update(lineas(frame.to_ndarray(format="rgb24")))
    # cada altura cuenta también para las vecinas: el mismo filo cae a veces una fila más arriba o más abajo
    return {y for y in cuenta if sum(cuenta[y + d] for d in (-1, 0, 1)) >= max(3, vistos * 0.15)}


def caja_inferior(rgb):
    """Fila donde empieza un cuadro de diálogo liso, claro u oscuro, en la mitad de abajo; None si no hay. Sirve
    para las cajas translúcidas o de filo suave, que no dejan una línea marcada: se reconocen por la franja de
    relleno parejo (blanco o negro, sin color) que corta al dibujo de lado a lado."""
    import cv2
    import numpy as np
    ancho = 320
    alto = max(1, int(rgb.shape[0] * ancho / rgb.shape[1]))
    chico = cv2.resize(rgb, (ancho, alto), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(chico, cv2.COLOR_RGB2HSV)
    sat, val = hsv[..., 1].astype(np.int16), hsv[..., 2].astype(np.int16)
    # las franjas laterales lisas (video 4:3 en pantalla ancha) no cuentan: son parejas de arriba abajo
    util = cv2.cvtColor(chico, cv2.COLOR_RGB2GRAY).std(axis=0) > 6
    if util.sum() < ancho * 0.3:
        return None
    for relleno in ((sat < 40) & (val > 215), val < 45):
        parte = relleno[:, util].mean(axis=1)
        y = alto - 1
        while y > alto * 0.45 and parte[y] < 0.5:   # el margen que queda debajo de la caja
            y -= 1
        fin = y
        while y > alto * 0.45 and parte[y] >= 0.5:
            y -= 1
        inicio = y + 1
        if fin - inicio < alto * 0.08 or inicio <= alto * 0.45:
            continue
        # encima de la caja tiene que estar el dibujo, no un fondo blanco o negro que siga hacia arriba
        if parte[max(0, inicio - int(alto * 0.25)):max(1, inicio - 2)].mean() < 0.3:
            return int(inicio * rgb.shape[0] / alto)
    return None


def zona_util(rgb, fijas):
    """(desde, hasta) en píxeles de alto: la parte del fotograma entre la barra de arriba y el cuadro de abajo,
    si este fotograma los tiene."""
    alto = rgb.shape[0]
    desde, hasta = 0, alto
    if fijas:
        propias = {y for y in lineas(rgb) if any(abs(y - f) <= 1 for f in fijas)}
        arriba = [y for y in propias if y <= 35]
        abajo = [y for y in propias if y >= 50]
        desde = int(max(arriba) / 100 * alto) + 2 if arriba else 0
        hasta = int(min(abajo) / 100 * alto) - 2 if abajo else alto
    caja = caja_inferior(rgb)
    if caja is not None:
        hasta = min(hasta, caja - 4)
    return (desde, hasta) if hasta - desde >= alto * 0.4 else (0, alto)


# Recortes -------------------------------------------------------------------------------------
def nitidez(gris):
    import cv2
    return float(cv2.Laplacian(gris, cv2.CV_64F).var())


def color(rgb):
    """Croma del 10% más vivo del recorte (saturación por brillo): las escenas lavadas de gris o sepia dan muy
    poco aunque el personaje esté entero; un fondo negro no lo baja, porque mira solo lo más colorido."""
    import cv2
    import numpy as np
    hsv = cv2.cvtColor(cv2.resize(rgb, (128, 128), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2HSV).astype(np.float32)
    return float(np.percentile(hsv[:, :, 1] * hsv[:, :, 2] / 255.0, 90))


def huella(rgb):
    """dHash de 16×16: dos recortes casi iguales tienen huellas a pocos bits de distancia."""
    import cv2
    import numpy as np
    chico = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), (17, 16), interpolation=cv2.INTER_AREA)
    return np.packbits(chico[:, 1:] > chico[:, :-1]).tobytes()


def distancia(a, b):
    return sum(bin(x ^ y).count("1") for x, y in zip(a, b))


def parecido(a, b):
    """Coseno entre las etiquetas de dos recortes (0-1): la misma pose y el mismo encuadre dan casi las mismas
    etiquetas con casi la misma seguridad, aunque el fondo o un destello cambien la imagen."""
    punto = sum(p * b[t] for t, p in a.items() if t in b)
    norma = (sum(p * p for p in a.values()) * sum(p * p for p in b.values())) ** 0.5
    return punto / norma if norma else 0.0


def repetido(c, u):
    """Mismo tipo de recorte y casi la misma imagen, o una imagen parecida con las mismas etiquetas (el coro que
    vuelve con otro fondo, la misma pose con otra luz)."""
    if c["tipo"] != u["tipo"]:
        return False
    bits = distancia(c["huella"], u["huella"])
    if bits <= HUELLA_IGUAL:
        return True
    return bits <= HUELLA_PARECIDA and parecido(c["generales"], u["generales"]) >= MISMAS_ETIQUETAS


def cuadrado(rgb, cara, factor):
    """Cuadrado de factor × ancho de la cara, con la cabeza arriba y el cuerpo debajo, dentro del cuadro."""
    alto, ancho = rgb.shape[:2]
    x, y, w, _ = cara
    lado = int(min(alto, ancho, w * factor))
    if lado < LADO_MINIMO:
        return None
    x0 = max(0, min(ancho - lado, x + w // 2 - lado // 2))
    y0 = max(0, min(alto - lado, y - int(lado * (0.12 if factor >= LEJOS else 0.22))))
    return rgb[y0:y0 + lado, x0:x0 + lado].copy()


def recortes(rgb, detector):
    """Por cada cara, uno de cuerpo (la figura tan grande como entre en el cuadro) y, si la cara está lejos, otro
    de retrato: el de cuerpo enseña el traje y el de retrato la cara y los ojos en detalle. Si el detector no
    encuentra ninguna cara (estilos muy dibujados, de perfil, de espaldas), cuadrados de alto completo a la
    izquierda, el centro y la derecha; el etiquetador decide después en cuál está el personaje solo.
    Devuelve [(recorte, tipo)] con tipo "cuerpo", "retrato" o "sin_cara"."""
    import cv2
    alto, ancho = rgb.shape[:2]
    escala = 960 / max(alto, ancho)
    chico = cv2.resize(rgb, (int(ancho * escala), int(alto * escala)), interpolation=cv2.INTER_AREA)
    gris = cv2.equalizeHist(cv2.cvtColor(chico, cv2.COLOR_RGB2GRAY))
    caras = detector.detectMultiScale(gris, scaleFactor=1.06, minNeighbors=4, minSize=(32, 32))
    salida = []
    for cara in (caras if len(caras) else []):
        cara = tuple(int(v / escala) for v in cara)
        cuerpo = cuadrado(rgb, cara, max(LADO_MINIMO / max(1, cara[2]), LEJOS))
        if cuerpo is None:
            continue
        salida.append((cuerpo, "cuerpo"))
        retrato = cuadrado(rgb, cara, CERCA)
        if retrato is not None and retrato.shape[0] * 1.6 <= cuerpo.shape[0]:
            salida.append((retrato, "retrato"))
    if not salida:
        lado = min(alto, ancho)
        for x0 in dict.fromkeys((0, (ancho - lado) // 2, ancho - lado)):
            for y0 in dict.fromkeys((0, (alto - lado) // 2, alto - lado)):
                salida.append((rgb[y0:y0 + lado, x0:x0 + lado].copy(), "sin_cara"))
    return salida


# El personaje ------------------------------------------------------------------------------------
def firma(generales):
    return tuple(sorted(t for t in generales if FIRMA.search(t) and t not in NO_FIRMA))


def normal(texto):
    return re.sub(r"[^a-z0-9]+", "", re.sub(r"_\(.*?\)", "", (texto or "").lower()))


def elegir_personaje(candidatos, buscado):
    """El personaje del video: el de la etiqueta de personaje buscada si el etiquetador la reconoce, si no el
    color de pelo y ojos que más se repite. Devuelve (firma de pelo y ojos, etiqueta de personaje o "")."""
    buscado = normal(buscado)
    personajes = Counter(p for c in candidatos for p in c["personajes"])
    elegido = ""
    if buscado:
        elegido = next((p for p, _ in personajes.most_common() if normal(p) and (normal(p) in buscado
                                                                               or buscado in normal(p))), "")
    if not elegido and personajes:
        p, n = personajes.most_common(1)[0]
        elegido = p if n >= max(4, len(candidatos) // 5) else ""
    base = [c for c in candidatos if elegido in c["personajes"]] if elegido else candidatos
    colores = Counter(t for c in base for t in c["firma"])
    principales = {t for t, n in colores.most_common(4) if n * 3 >= len(base)}
    return principales, elegido


def motivo_descarte(c, elegido, principales):
    """Por qué un recorte no sirve para enseñar al personaje, o "" si sirve."""
    g = c["generales"]
    if elegido and c["personajes"] and elegido not in c["personajes"]:
        return "otro personaje"
    if principales and len(set(c["firma"]) & principales) * 2 < len(principales):
        return "otro pelo u ojos"
    if g.get("chibi", 0) > 0.35 or g.get("super_deformed", 0) > 0.35:
        return "chibi"   # otras proporciones: la LoRA las mezclaría con las del personaje
    if any(t in g for t in VARIOS):
        return "varios personajes"
    if g.get("eye_focus", 0) > 0.35 or g.get("close-up", 0) > 0.7:
        return "solo los ojos o media cara"
    if g.get("silhouette", 0) > 0.5 or g.get("no_lineart", 0) > 0.5:
        return "silueta sin detalle"
    if con_texto(g, UMBRAL_TEXTO_VIDEO):
        return "con texto o subtítulos"   # la LoRA lo aprendería y lo escribiría en todas las escenas
    if c["tipo"] == "sin_cara" and not (g.get("solo", 0) > 0.5 and set(c["firma"]) & principales):
        return "sin cara y sin el personaje solo"
    return ""


def filtrar(candidatos, elegido, principales):
    """Los recortes del personaje solo, nítidos y distintos entre sí, en orden de aparición."""
    import numpy as np
    motivos, buenos = Counter(), []
    for c in candidatos:
        motivo = motivo_descarte(c, elegido, principales)
        if motivo:
            motivos[motivo] += 1
        else:
            buenos.append(c)

    # De los cuadrados sin cara, uno por fotograma: el que más ve al personaje (el que lo corta por el borde ve
    # menos pelo y ojos y baja la seguridad del etiquetador).
    def puntaje(c):
        g = c["generales"]
        return sum(g.get(t, 0) for t in principales) + g.get("solo", 0) + g.get("1girl", 0) + g.get("1boy", 0)
    mejor = {}
    for c in buenos:
        if c["tipo"] == "sin_cara" and (c["cuadro"] not in mejor or puntaje(c) > puntaje(mejor[c["cuadro"]])):
            mejor[c["cuadro"]] = c
    antes = len(buenos)
    buenos = [c for c in buenos if c["tipo"] != "sin_cara" or mejor.get(c["cuadro"]) is c]
    motivos["otro cuadrado del mismo fotograma"] += antes - len(buenos)
    if not buenos:
        return [], motivos
    # Los borrosos fuera (por debajo de la mitad de la nitidez típica de su tipo de recorte) y los casi repetidos:
    # el más nítido gana.
    tipica = {t: float(np.median([c["nitidez"] for c in buenos if c["tipo"] == t]))
              for t in {c["tipo"] for c in buenos}}
    antes = len(buenos)
    buenos = [c for c in buenos if c["nitidez"] >= tipica[c["tipo"]] * 0.45]
    motivos["borrosos"] += antes - len(buenos)
    # Las escenas lavadas (lluvia gris, recuerdos en sepia) enseñarían colores apagados: fuera las que quedan por
    # debajo de la mitad del color típico del video.
    vivo = float(np.median([c["color"] for c in buenos]))
    antes = len(buenos)
    buenos = [c for c in buenos if c["color"] >= vivo * COLOR_MINIMO]
    motivos["escena sin color"] += antes - len(buenos)
    unicos = []
    for c in sorted(buenos, key=lambda c: -c["nitidez"]):
        if not any(repetido(c, u) for u in unicos):
            unicos.append(c)
    motivos["casi repetidos"] += len(buenos) - len(unicos)
    return sorted(unicos, key=lambda c: c["segundo"]), motivos


def repartir(unicos, cantidad):
    """Hasta cantidad recortes repartidos a lo largo del video, con una parte de retratos (la cara de cerca)."""
    import numpy as np

    def a_lo_largo(lista, n):
        if len(lista) <= n:
            return list(lista)
        return [lista[i] for i in dict.fromkeys(np.linspace(0, len(lista) - 1, n).round().astype(int).tolist())]
    if len(unicos) <= cantidad:
        return unicos
    retratos = [c for c in unicos if c["tipo"] == "retrato"]
    resto = [c for c in unicos if c["tipo"] != "retrato"]
    n_retratos = min(len(retratos), max(int(cantidad * PARTE_RETRATOS), cantidad - len(resto)))
    elegidos = a_lo_largo(retratos, n_retratos) + a_lo_largo(resto, cantidad - n_retratos)
    return sorted(elegidos, key=lambda c: c["segundo"])


def leyenda(generales, principales, personaje=""):
    """Las etiquetas del recorte, de la más segura a la menos, con el estilo del video primero. Un color de pelo
    u ojos que no es el del personaje (el etiquetador duda entre aqua y green con la luz del video) se saca:
    enseñaría dos colores para el mismo rasgo. La etiqueta del personaje, si el etiquetador lo reconoce, va
    después del estilo: el modelo base ya sabe algo de él y la LoRA aprende encima de eso."""
    def sirve(t):
        if FUERA.match(t):
            return False
        return not (principales and FIRMA.search(t) and t not in NO_FIRMA and t not in principales)
    etiquetas = [t for t, _ in sorted(generales.items(), key=lambda kv: -kv[1]) if sirve(t)]
    return ", ".join(dict.fromkeys(["anime_screencap", *([personaje] if personaje else []), *etiquetas]))


def descripcion_base(elegidos, principales):
    """Lo que tienen la mitad de los recortes (el personaje y su traje) más el escote, que se ve en pocos."""
    cuenta = Counter(t for c in elegidos for t in leyenda(c["generales"], principales).split(", "))
    base = [t for t, n in cuenta.most_common() if n * 2 >= len(elegidos)][:40]
    # el escote del traje se ve en pocos cuadros (capa, pelo, encuadre): con uno de cada siete ya es del diseño
    base += [t for t, n in cuenta.most_common() if ESCOTE.search(t) and n * 7 >= len(elegidos) and t not in base][:4]
    return base


# Pasos -----------------------------------------------------------------------------------------
def analizar(archivo, etiquetador, detector, esperados, fijas=frozenset()):
    """Mira el video y devuelve los recortes con sus etiquetas, más la cuenta de lo descartado al mirar."""
    import cv2
    import numpy as np
    candidatos, previo, mirados = [], None, 0
    cuenta = Counter()
    inicio, aviso, duracion = time.time(), 0.0, 0
    etapa("Buscando al personaje en los fotogramas…")
    avance(3, 0)
    for segundo, duracion_leida, rgb in fotogramas(archivo):
        mirados += 1
        duracion = duracion or duracion_leida
        if time.time() - aviso > 1.5:
            aviso = time.time()
            fraccion = segundo / duracion if duracion else min(0.99, mirados / esperados)
            pasado = time.time() - inicio
            restante = pasado * (1 - fraccion) / fraccion if fraccion > 0.02 and pasado > 5 else None
            etapa(f"Analizando fotogramas… {reloj(segundo)} de {reloj(duracion)} · {mirados} mirados · "
                  f"{len(candidatos)} recortes")
            avance(3, fraccion, restante)
        gris = cv2.cvtColor(cv2.resize(rgb, (320, 180)), cv2.COLOR_RGB2GRAY)
        if gris.mean() < 30 or gris.std() < 12:
            cuenta["oscuros o lisos"] += 1
            continue   # negro, fundido o un color liso
        if previo is not None and np.abs(gris.astype(np.int16) - previo).mean() > 70:
            previo = gris.astype(np.int16)
            cuenta["de transición"] += 1
            continue   # destello o corte a mitad de una transición
        previo = gris.astype(np.int16)
        desde, hasta = zona_util(rgb, fijas)
        if (desde, hasta) != (0, rgb.shape[0]):
            cuenta["con cuadro de texto o barra (recortados sin ellos)"] += 1
            rgb = rgb[desde:hasta]
        partes = recortes(rgb, detector)
        if partes and partes[0][1] == "sin_cara":
            cuenta["sin cara detectada"] += 1
        for recorte, tipo in partes:
            gris_r = cv2.cvtColor(cv2.resize(recorte, (512, 512), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
            generales, personajes = etiquetador(recorte)
            candidatos.append({"segundo": segundo, "cuadro": mirados, "imagen": recorte, "generales": generales,
                               "personajes": personajes, "firma": firma(generales), "tipo": tipo,
                               "nitidez": nitidez(gris_r), "huella": huella(recorte),
                               "color": color(recorte)})
    avance(3, 1, 0)
    tipos = Counter(c["tipo"] for c in candidatos)
    detalle(f"Análisis terminado en {reloj(time.time() - inicio)}: {mirados} fotogramas mirados · "
            + " · ".join(f"{n} {m}" for m, n in cuenta.items()) + f" · {len(candidatos)} recortes "
            f"({tipos['cuerpo']} de cuerpo, {tipos['retrato']} de retrato, {tipos['sin_cara']} sin cara).")
    return candidatos


def guardar(elegidos, principales, salida, personaje=""):
    import cv2
    etapa(f"Guardando {len(elegidos)} fotogramas con su descripción…")
    avance(5, 0)
    for viejo in salida.glob("video-*"):
        viejo.unlink()
    for i, c in enumerate(elegidos, 1):
        imagen = c["imagen"]
        if imagen.shape[0] > LADO_GUARDADO:
            imagen = cv2.resize(imagen, (LADO_GUARDADO, LADO_GUARDADO), interpolation=cv2.INTER_AREA)
        nombre = f"video-{i:03d}-{int(c['segundo'] * 10):05d}"
        ok, png = cv2.imencode(".png", imagen[:, :, ::-1])
        if not ok:
            continue
        (salida / f"{nombre}.png").write_bytes(png.tobytes())
        (salida / f"{nombre}.txt").write_text(leyenda(c["generales"], principales, personaje), encoding="utf-8")
        if i % 5 == 0:
            avance(5, i / len(elegidos))


def guardar_crudos(archivo, detector, salida):
    """Los fotogramas distintos con alguna cara, enteros: quién es cada una lo decide capturas_oficiales.py contra el
    diseño (aquí ganaría el personaje que más sale, y en el video de Laila ese es otro)."""
    import cv2
    import numpy as np
    previo, guardados = None, 0
    for segundo, _, rgb in fotogramas(archivo):
        chico = cv2.resize(rgb, (64, 36), interpolation=cv2.INTER_AREA).astype(np.float32)
        if previo is not None and float(np.abs(chico - previo).mean()) < 6:
            continue
        gris = cv2.equalizeHist(cv2.cvtColor(cv2.resize(rgb, (960, int(960 * rgb.shape[0] / rgb.shape[1]))),
                                             cv2.COLOR_RGB2GRAY))
        if not len(detector.detectMultiScale(gris, scaleFactor=1.06, minNeighbors=4, minSize=(32, 32))):
            continue
        previo = chico
        ok, jpg = cv2.imencode(".jpg", rgb[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 96])
        if ok:
            (salida / f"fotograma-{int(segundo * 100):06d}.jpg").write_bytes(jpg.tobytes())
            guardados += 1
    return guardados


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--salida", required=True)
    parser.add_argument("--herramientas", required=True)
    parser.add_argument("--personaje", default="")
    parser.add_argument("--cantidad", type=int, default=60)
    parser.add_argument("--minimo", type=int, default=12, help="con menos fotogramas distintos, falla")
    parser.add_argument("--crudo", action="store_true", help="solo los fotogramas con caras, sin elegir personaje")
    o = parser.parse_args()

    herramientas = Path(o.herramientas)
    etapa("Preparando las herramientas de video…")
    avance(1, 0)
    preparar_librerias(herramientas / "lib")
    avance(1, 0.4)
    modelo, tags, caras_xml = preparar_modelos(herramientas / "modelos")
    avance(1, 1)
    detalle("Herramientas listas: descargador de video, detector de caras anime y etiquetador WD.")
    import cv2
    salida = Path(o.salida)
    salida.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="video-", dir=herramientas))
    try:
        archivo, titulo = bajar_video(o.url.strip(), tmp)
        if o.crudo:
            print("RESULTADO " + json.dumps({"ok": True, "cantidad": guardar_crudos(
                archivo, cv2.CascadeClassifier(str(caras_xml)), salida)}), flush=True)
            return
        duracion, ancho, alto, fps = datos_video(archivo)
        if duracion > MAXIMO_MINUTOS * 60:
            esperados = MAXIMO_MINUTOS * 120
            muestreo = f"{esperados} fotogramas repartidos en todo el video (es más largo que {MAXIMO_MINUTOS} min)"
        else:
            esperados = max(1, int(duracion / CADA))
            muestreo = f"un fotograma cada {CADA:g} s (unos {esperados})"
        detalle(f"Duración {reloj(duracion)} · {ancho}×{alto}" + (f" · {fps:.0f} cuadros/s" if fps else "")
                + f" · se mira {muestreo}.")
        etapa("Buscando cuadros de texto y barras fijas en la pantalla…")
        fijas = lineas_fijas(archivo, duracion)
        if fijas:
            detalle("Partes fijas de la pantalla (cuadros de diálogo, letra, menús) a "
                    + ", ".join(f"{y}%" for y in sorted(fijas)) + " del alto: los recortes las dejan afuera.")
        etapa("Cargando el etiquetador de anime…")
        etiquetador = Etiquetador(modelo, tags)
        detalle("Etiquetador WD cargado · corre en " + ("la placa de video (CUDA)." if etiquetador.gpu
                                                        else "el procesador (más lento)."))
        candidatos = analizar(archivo, etiquetador, cv2.CascadeClassifier(str(caras_xml)), esperados, fijas)
        if not candidatos:
            raise RuntimeError("No se encontró ninguna cara de anime en el video.")

        etapa(f"Eligiendo al personaje entre {len(candidatos)} recortes…")
        avance(4, 0)
        principales, elegido = elegir_personaje(candidatos, o.personaje)
        reconocidos = Counter(p for c in candidatos for p in c["personajes"])
        if reconocidos:
            detalle("Personajes que reconoce el etiquetador: " + ", ".join(
                f"{p} ({n})" for p, n in reconocidos.most_common(4)) + ".")
        if elegido:
            detalle(f"Personaje elegido: {elegido}" + (f" (coincide con «{o.personaje}»)" if o.personaje else
                                                       " (el que más aparece)") + ".")
        else:
            detalle("Personaje elegido por su pelo y ojos (el etiquetador no lo reconoce por nombre).")
        if principales:
            detalle("Firma de pelo y ojos: " + ", ".join(sorted(principales)) + ".")
        unicos, motivos = filtrar(candidatos, elegido, principales)
        avance(4, 1)
        if motivos:
            detalle("Descartados: " + " · ".join(f"{n} {m}" for m, n in motivos.most_common() if n) + ".")
        detalle(f"{len(unicos)} recortes distintos del personaje.")
        if len(unicos) < o.minimo:
            raise RuntimeError(f"Solo se encontraron {len(unicos)} fotogramas distintos del personaje; hacen falta {o.minimo}. "
                               "Probá con un video donde aparezca más.")
        elegidos = repartir(unicos, o.cantidad)
        tipos = Counter(c["tipo"] for c in elegidos)
        detalle(f"Elegidos: {len(elegidos)} · del {reloj(elegidos[0]['segundo'])} al {reloj(elegidos[-1]['segundo'])}"
                f" · {tipos['retrato']} de retrato, {tipos['cuerpo']} de cuerpo y {tipos['sin_cara']} sin cara.")

        guardar(elegidos, principales, salida, elegido)
        base = descripcion_base(elegidos, principales)
        avance(5, 1, 0)
        detalle(f"Dataset guardado: {len(elegidos)} imágenes con su .txt. Descripción común: "
                + ", ".join(base[:14]) + ("…" if len(base) > 14 else "") + ".")
        print("RESULTADO " + json.dumps({"ok": True, "cantidad": len(elegidos), "personaje": elegido,
                                          "titulo": titulo, "base": ", ".join(base)}, ensure_ascii=False),
              flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001 — el programa muestra el motivo
        print("RESULTADO " + json.dumps({"ok": False, "error": str(error) or type(error).__name__},
                                        ensure_ascii=False), flush=True)
        sys.exit(1)
