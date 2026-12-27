"""Capturas del anime sacadas de la web oficial: recorta cada figura de las escenas y se queda con las del personaje.

La web oficial de un anime trae escenas de cada episodio (historia, especiales, noticias) con el trazo y los colores
exactos del anime, pero con varios personajes. Por cada imagen: la imagen entera y un recorte por cara (de cuerpo y,
si la cara está lejos, de retrato, como el armado por video); CCIP compara cada uno con las referencias del dataset
(«oficial-web-», «oficial-anime-», «referencia-») y queda el más parecido si está bajo el umbral y no hay otra
persona en el recorte. Se guardan como «captura-oficial-*.png» (pesan como capturas) con su descripción del
etiquetador WD. Sin referencias no hace nada: no hay contra qué comparar.

Uso: python capturas_oficiales.py --herramientas H --carpeta DATASET --urls lista.json [--umbral 0.12] [--maximo 30]
"""
import argparse
import hashlib
import json
import re
import sys
import threading
import urllib.parse
import urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

UMBRAL = 0.15        # distancia CCIP a la referencia más cercana (el de «mismo personaje» es 0,178). Probado con
#                      Amasawa (11-12-2026): a 0,15 las 3 que pasan los filtros de otra persona y texto son ella
MAXIMO = 30
LADO_MINIMO = 320
DUPLICADA = 0.02     # dos recortes más cerca que esto son el mismo cuadro
OTRAS_PERSONAS = {"1boy", "2boys", "multiple_boys", "2girls", "3girls", "multiple_girls", "multiple_others"}
PERSONA = {"1girl", "1boy", "1other", *OTRAS_PERSONAS}
FOTO = {"photo_(medium)", "cosplay_photo", "realistic", "photorealistic", "photo_background"}
REFERENCIAS = ("oficial-web-", "oficial-anime-", "referencia-")
# Una foto de cosplay da 0,16 o más de «realistic» y un dibujo 0,00 (medido el 23-12-2026: 5 fotos y 34 dibujos). Con el
# umbral común del etiquetador (0,35) una de Laila entró al entrenamiento.
UMBRAL_FOTO = 0.1


def es_foto(etiquetador, imagen):
    """¿Es una foto de una persona real y no un dibujo?"""
    probs = etiquetador.probabilidades(imagen)
    return any(nombre in FOTO and float(p) >= UMBRAL_FOTO and nombre != "photo_background"
               for nombre, p in zip(etiquetador.nombres, probs))


def etapa(texto):
    print("ETAPA: " + texto, flush=True)


DE_A_POCAS = threading.BoundedSemaphore(4)   # Danbooru limita al que pide mucho junto; las webs oficiales, no


def bajar(url):
    """Con diez a la vez: cada escena tarda 1,5 s en llegar y mirarla 0,1 (Ayumu, 263 escenas: 26-12-2026)."""
    if "donmai.us/" in url:
        with DE_A_POCAS:
            return _bajar(url)
    return _bajar(url)


def _bajar(url):
    # direcciones con espacios o letras japonesas: codificadas, urlopen no las acepta tal cual
    url = urllib.parse.quote(str(url).strip(), safe="%/:=&?~#+!$,;'@()*[]")
    # Danbooru rechaza (403) al que dice ser un navegador y no lo es
    agente = "KizunaImageForge" if "donmai.us/" in url else "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
    pedido = urllib.request.Request(url, headers={"User-Agent": agente})
    with urllib.request.urlopen(pedido, timeout=20) as respuesta:
        return respuesta.read()


def imagen_de(datos):
    import io
    import numpy as np
    from PIL import Image
    with Image.open(io.BytesIO(datos)) as archivo:
        img = archivo.convert("RGBA")
    fondo = Image.new("RGB", img.size, "white")
    fondo.paste(img, mask=img.getchannel("A"))
    return np.asarray(fondo)


def grande(url):
    """Muchas webs sirven la miniatura «…t.webp» o «…_th.png» y la grande sin la marca: primero la grande."""
    carpeta, archivo = url.rsplit("/", 1)
    if archivo.endswith("t.webp"):
        return [f"{carpeta}/{archivo[:-6]}.webp", url]
    if "_th." in archivo:
        return [f"{carpeta}/{archivo.replace('_th.', '.')}", url]
    return [url]


def adelantar(tareas, hacer, juntas=10, ventana=16):
    """(tarea, resultado) en el mismo orden, bajando las siguientes mientras se mira la actual. Nunca más de «ventana» en
    memoria: hay láminas de 4096 px."""
    import collections
    import concurrent.futures as cf
    tareas, espera = iter(tareas), collections.deque()
    with cf.ThreadPoolExecutor(juntas) as grupo:
        while True:
            while len(espera) < ventana and (t := next(tareas, None)) is not None:
                espera.append((t, grupo.submit(hacer, t)))
            if not espera:
                return
            t, futuro = espera.popleft()
            yield t, futuro.result()


def bajada(url):
    """La imagen más grande de esa dirección, o None si no baja o no es una imagen."""
    for opcion in grande(url):
        try:
            return imagen_de(bajar(opcion))
        except Exception:  # noqa: BLE001 — la que no baja o no es imagen se saltea
            continue
    return None


def describir(imagenes, herramientas):
    """Las imágenes del usuario sin descripción reciben la del etiquetador: con la genérica, la LoRA ataba a cualquier
    palabra los adornos que no estaban nombrados."""
    faltan = [i for i in imagenes if not i.with_suffix(".txt").is_file()]
    if not faltan:
        return
    import video_dataset as vd
    wd = vd.Etiquetador(herramientas / "modelos" / "wd-vit-tagger-v3.onnx", herramientas / "modelos" / "wd-vit-tagger-v3.csv")
    for imagen in faltan:
        generales, _ = wd(imagen_de(imagen.read_bytes()))
        etiquetas = [t.strip() for t in vd.leyenda(generales, None).split(",") if t.strip() != "anime_screencap"]
        imagen.with_suffix(".txt").write_text(", ".join([*etiquetas, "official_art"]), encoding="utf-8")


def con_recortes(imagenes, vd, detector):
    """Las imágenes del diseño y sus recortes de retrato y medio cuerpo: una escena de la cintura para arriba se
    compara con la misma parte del diseño, no con la figura entera (la pollera y las medias que no se ven restaban)."""
    return list(imagenes) + [r for i in imagenes[:4] for r, tipo in vd.recortes(i, detector) if tipo != "sin_cara"]


class MismoTraje:
    """¿Es el mismo traje que el de las referencias? CCIP reconoce al personaje, no la ropa: las Snow Miku de otros
    años y sus muñecos entraban como si fueran la de 2027. Compara los colores de la figura recortada y los rasgos y
    prendas que ve el etiquetador. Medido (18-12-2026, 32 imágenes): el traje correcto da color ≥ 0,63 y rasgos
    ≥ 0,72; los otros trajes, color ≤ 0,61 y rasgos ≤ 0,66 (o son chibi)."""

    COLOR, RASGOS, IGUAL = 0.62, 0.70, 0.90
    FUERA = {"chibi", "figure", "photo_(medium)", "doll", "cosplay_photo"}

    def __init__(self, herramientas, etiquetador, referencias):
        import re
        import numpy as np
        import segmentar
        self.np, self.wd = np, etiquetador
        self.segmentador = segmentar.Segmentador(segmentar.carpeta_de(herramientas))
        nombres = [n.replace(" ", "_") for n in etiquetador.nombres]
        prendas = re.compile(r"hair|dress|bow|wing|skirt|frill|sleeve|ornament|ribbon|glove|thigh|shoe|boots|footwear|"
                             r"shirt|jacket|uniform|collar|headdress|hat|apron|cape|belt|sock|pantyhose|kimono|armor|"
                             r"choker|necktie|coat|shorts|pants|sweater|hood|earring|leotard")
        self.indices = [i for i, n in enumerate(nombres) if etiquetador.categorias[i] == 0 and prendas.search(n)]
        self.malas = [i for i, n in enumerate(nombres) if n in self.FUERA]
        self.refs = [self.firma(r) for r in referencias]

    def firma(self, rgb):
        import cv2
        np = self.np
        mascara = (self.segmentador.mascara(rgb) > 0.5).astype(np.uint8)
        lab = cv2.cvtColor(cv2.GaussianBlur(rgb, (5, 5), 0), cv2.COLOR_RGB2LAB)
        h = cv2.calcHist([lab], [0, 1, 2], mascara, [4, 10, 10], [0, 256, 90, 170, 90, 170])
        h = cv2.GaussianBlur(h.reshape(4, 10, 10).transpose(1, 2, 0), (3, 3), 0).ravel()
        p = np.asarray(self.wd.probabilidades(rgb))
        v = np.sqrt(np.clip(p[self.indices], 0, 1))
        return h / max(h.sum(), 1e-6), v / max(np.linalg.norm(v), 1e-6), float(p[self.malas].max()) if self.malas else 0.0

    def comparar(self, rgb):
        """(sirve, es el mismo dibujo del diseño, es una copia de una referencia)"""
        color, rasgos, mala = self.firma(rgb)
        c = max(float(self.np.minimum(color, r[0]).sum()) for r in self.refs)
        g = max(float(rasgos @ r[1]) for r in self.refs)
        # de noche o con luz cálida cambian los colores y no las prendas: con las mismas prendas alcanza menos color
        color_ok = c >= self.COLOR or (c >= 0.43 and g >= 0.86)
        return (color_ok and g >= self.RASGOS and mala < 0.5, c >= self.IGUAL and g >= self.IGUAL and mala < 0.3,
                c >= 0.985 and g >= 0.985)


LAMINA = {"reference_sheet", "character_profile", "character_sheet", "multiple_views", "expression_chart", "color_guide"}
# el panel de proporciones de una ficha: no enseña el diseño y le dejaba «underwear» y «bikini» al personaje
SIN_TRAJE = re.compile(r"(^|_)(underwear|bra|panties|bikini|swimsuit|lingerie|nude|topless|bottomless|naked|nipples)($|_)")


def de_paneles(herramientas, hoja, datos, segmentador):
    """[(tipo, rgb)] de una lámina con paneles, o None si la imagen no es una lámina."""
    import detalles
    import video_dataset as vd
    from identificar_imagen import CarasYolo
    modelos = herramientas / "modelos"
    wd = vd.Etiquetador(modelos / "wd-vit-tagger-v3.onnx", modelos / "wd-vit-tagger-v3.csv")
    rgb = imagen_de(datos)
    if not LAMINA & set(wd(rgb)[0]):
        return None
    if not (modelos / "caras_yolo" / "model.onnx").is_file():
        return []
    salida = []
    for tipo, vista in detalles.paneles(rgb, segmentador, CarasYolo(modelos / "caras_yolo")):
        ve = wd(vista)[0]
        # tampoco la que arrastra a la vista de al lado
        if not any(SIN_TRAJE.search(t) for t in ve) and not {"multiple_views", "2girls", "multiple_girls"} & set(ve):
            salida.append((tipo, vista))
    return salida


def separar_hojas(herramientas, carpeta, refs):
    """Las hojas de personaje que pasó el usuario («hojas/», salvo las «web-»): cada vista de cuerpo entero, limpia y
    agrandada, entra al dataset como «referencia-hoja-…». Devuelve las nuevas."""
    import cv2
    import detalles
    import galeria_ccip
    import numpy as np
    import segmentar
    hojas = [h for h in sorted((carpeta / "hojas").glob("*")) if h.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
             and not h.name.lower().startswith("web-")] if (carpeta / "hojas").is_dir() else []
    # una imagen del usuario que resulta ser una hoja (dos vistas o más) se separa y pasa a «hojas/»
    hojas += [r for r in refs if r.stem.startswith("referencia-") and not r.stem.startswith("referencia-hoja-")]
    nuevas, segmentador, ccip, vectores = [], None, None, None
    for hoja in hojas:
        suelta = hoja.parent == carpeta
        datos = hoja.read_bytes()
        nombre = "referencia-hoja-" + hashlib.md5(datos).hexdigest()[:8]
        if any(carpeta.glob(nombre + "-*.png")):
            continue
        etapa(f"Mirando las vistas de {hoja.name}…")
        try:
            if segmentador is None:
                segmentador = segmentar.Segmentador(segmentar.carpeta_de(herramientas))
                if refs:
                    ccip = galeria_ccip.Ccip(galeria_ccip.carpeta_de(herramientas))
                    vectores = ccip.vectores([imagen_de(r.read_bytes()) for r in refs])
            vistas = detalles.vistas(imagen_de(datos), segmentador, ccip, vectores)
            if len(vistas) < 2:
                de_lamina = de_paneles(herramientas, hoja, datos, segmentador)
                if de_lamina is None and suelta:
                    continue   # una ilustración común: se entrena tal cual
                vistas = [v for _, v in de_lamina] if de_lamina else vistas
            if suelta:
                (carpeta / "hojas").mkdir(exist_ok=True)
                hoja.replace(carpeta / "hojas" / hoja.name)
                hoja.with_suffix(".txt").unlink(missing_ok=True)
            for i, vista in enumerate(vistas, 1):
                vista = np.ascontiguousarray(detalles.agrandar(vista, Path(sys.executable).parent.parent / "ComfyUI"))
                ok, png = cv2.imencode(".png", vista[:, :, ::-1])
                if ok:
                    destino = carpeta / f"{nombre}-{i}.png"
                    destino.write_bytes(png.tobytes())
                    nuevas.append(destino)
        except Exception as error:  # noqa: BLE001 — una hoja rara no frena al resto
            etapa(f"No pude separar {hoja.name}: {error}")
    describir([r for r in [*refs, *nuevas] if r.is_file() and r.stem.startswith("referencia-")], herramientas)
    if nuevas:
        etapa(f"De tus fichas salieron {len(nuevas)} vistas del diseño.")
    return nuevas


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--herramientas", required=True)
    args.add_argument("--carpeta", required=True)
    args.add_argument("--urls", required=True)
    args.add_argument("--version", action="store_true", help="una versión con traje propio: solo ese traje")
    args.add_argument("--umbral", type=float, default=UMBRAL)
    args.add_argument("--maximo", type=int, default=MAXIMO)
    o = args.parse_args()
    herramientas, carpeta = Path(o.herramientas), Path(o.carpeta)
    sys.path.append(str(herramientas / "lib"))
    import cv2
    import numpy as np
    import galeria_ccip
    import video_dataset as vd

    refs = [p for p in sorted(carpeta.iterdir()) if p.name.startswith(REFERENCIAS)
            and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
    refs = [r for r in refs + separar_hojas(herramientas, carpeta, refs) if r.is_file()]
    if not refs:
        etapa("Capturas de la web oficial: no hay referencias del diseño en el dataset para compararlas.")
        return
    urls = [u for u in json.loads(Path(o.urls).read_text(encoding="utf-8")) if isinstance(u, str)]
    # las hojas del usuario ya salieron enteras, vista por vista
    urls = [u for u in urls if not (u.startswith("file:") and "/web-" not in u)]
    ya = {p.stem.replace("oficial-web-", "captura-oficial-") if p.stem.startswith("oficial-web-") else p.stem
          for patron in ("captura-oficial-*.png", "oficial-web-*.png") for p in carpeta.glob(patron)}
    ccip = galeria_ccip.Ccip(galeria_ccip.carpeta_de(herramientas))
    etiquetador = vd.Etiquetador(herramientas / "modelos" / "wd-vit-tagger-v3.onnx",
                                 herramientas / "modelos" / "wd-vit-tagger-v3.csv")
    # un ícono o un objeto bajado de su página («oficial-web-» sin nadie: el martillo de la web de Laila) no es el
    # personaje: ni sirve de referencia ni se entrena
    for r in [r for r in refs if r.stem.startswith("oficial-web-") and "danbooru" not in r.stem]:
        rgb = imagen_de(r.read_bytes())
        if min(rgb.shape[:2]) < LADO_MINIMO or not PERSONA & set(etiquetador(rgb)[0]):
            refs.remove(r)
            r.unlink(missing_ok=True)
            r.with_suffix(".txt").unlink(missing_ok=True)
    if not refs:
        return
    vr = ccip.vectores([imagen_de(r.read_bytes()) for r in refs])
    detector = cv2.CascadeClassifier(str(herramientas / "modelos" / "animeface.xml"))
    hallados = []   # (distancia, nombre, recorte, vector)

    def pedir(tarea):
        url = tarea[1]
        nombre = "captura-oficial-" + hashlib.md5(url.encode()).hexdigest()[:10]
        if nombre in ya or (url.startswith("file:") and any(y.startswith(nombre) for y in ya)):
            return None
        return bajada(url)
    for (i, url), rgb in adelantar(enumerate(urls, 1), pedir):
        if i % 25 == 0:
            etapa(f"Buscando al personaje en las escenas de la web oficial… {i} de {len(urls)} "
                  f"({len(hallados)} halladas)")
        nombre = "captura-oficial-" + hashlib.md5(url.encode()).hexdigest()[:10]
        hoja = url.startswith("file:")
        if rgb is None or min(rgb.shape[:2]) < LADO_MINIMO:
            continue
        candidatos = [rgb] if min(rgb.shape[:2]) >= LADO_MINIMO else []
        candidatos += [r for r, tipo in vd.recortes(rgb, detector) if tipo != "sin_cara"]
        if not candidatos:
            continue
        v = ccip.vectores(candidatos)
        d = ((1 - v @ vr.T) / 2).min(axis=1)
        if hoja:
            # una hoja de personaje trae varias vistas del diseño (frente, espalda, caras): cada una que se parezca
            for k in np.argsort(d)[:8]:
                if d[k] <= o.umbral:
                    hallados.append((float(d[k]), f"{nombre}-h{int(k)}", candidatos[int(k)], v[int(k)]))
            continue
        j = int(np.argmin(d))
        if d[j] <= o.umbral:
            hallados.append((float(d[j]), nombre, candidatos[j], v[j]))
    hallados.sort(key=lambda h: h[0])
    guardados, vectores = 0, []
    # con el diseño a la vista, de las webs entra solo ese traje
    diseno = [r for r in refs if r.stem.startswith("referencia-")] or \
        ([r for r in refs if r.stem.startswith("oficial-web-danbooru")] if o.version else [])
    traje = MismoTraje(herramientas, etiquetador, con_recortes([imagen_de(r.read_bytes()) for r in diseno[:12]], vd, detector)) \
        if diseno and hallados else None
    otros = 0
    for distancia, nombre, recorte, vector in hallados:
        if guardados >= o.maximo:
            break
        if any((1 - float(vector @ w)) / 2 < DUPLICADA for w in vectores):
            continue
        generales, _ = etiquetador(recorte)
        # una pluma o un pergamino también dan «parecido» CCIP; las fotos de cosplay no son el dibujo
        if not PERSONA & set(generales) or es_foto(etiquetador, recorte):
            continue
        if traje is not None:
            sirve, igual, copia = traje.comparar(recorte)
            if not sirve or copia:
                otros += not sirve
                continue
            if igual:   # el arte oficial de este mismo diseño: pesa como tal
                nombre = nombre.replace("captura-oficial-", "oficial-web-")
        if OTRAS_PERSONAS & set(generales):
            continue
        if vd.con_texto(generales):
            continue
        ok, png = cv2.imencode(".png", recorte[:, :, ::-1])
        if not ok:
            continue
        (carpeta / f"{nombre}.png").write_bytes(png.tobytes())
        (carpeta / f"{nombre}.txt").write_text(vd.leyenda(generales, None), encoding="utf-8")
        vectores.append(vector)
        guardados += 1
    etapa(f"Capturas de la web oficial: {guardados} del personaje (de {len(urls)} escenas, "
          f"parecido CCIP ≤ {o.umbral})." + (f" {otros} con otro traje quedaron afuera." if otros else ""))
    print(json.dumps({"guardadas": guardados}), flush=True)


if __name__ == "__main__":
    main()
