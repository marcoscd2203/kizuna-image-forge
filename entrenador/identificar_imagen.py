"""Identificar un personaje anime a partir de una imagen, sin internet.

Corre con el Python de ComfyUI, igual que video_dataset.py, y usa sus mismas piezas: el etiquetador WD
(SmilingWolf/wd-vit-tagger-v3, unas 2.900 etiquetas de personajes de Danbooru) y el detector de caras anime. Suma
Camie v2 (Camais03/camie-tagger-v2, unas 70.000 etiquetas, con personajes y series más nuevos), que se descarga
una sola vez; si no está o falla, sigue con WD solo. Mira la imagen entera y cada cara por separado, y se queda
con la probabilidad más alta de cada etiqueta entre los dos etiquetadores.

Termina con una línea «RESULTADO {json}»:
  personajes: [{etiqueta, nombre, serie, prob}] de más a menos probable (hasta 5)
  series: etiquetas de la obra que reconoció aunque no sepa el personaje
  rasgos: pelo y ojos, para buscarlo a mano si no lo reconoce
  etiquetas: {etiqueta: prob} generales (ropa, peinado, accesorios) para que el programa lo busque en internet
  parecidos: [{id, nombre, serie, distancia}] los personajes de la galería CCIP (galeria_ccip.py) que más se le
    parecen, con «umbral» (por debajo es el mismo personaje) y «galeria» (cuántos personajes tiene)
  figuras: con dos o más personajes en la imagen, uno por figura (de izquierda a derecha) con su «caja»
    (x0, y0, x1, y1 de 0 a 1) y sus propios personajes, rasgos, etiquetas y parecidos

Lo que los etiquetadores no conocen (personajes con pocas imágenes en Danbooru) lo reconoce el parecido visual
contra los retratos oficiales de AniList.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import galeria_ccip  # noqa: E402
import video_dataset as vd  # noqa: E402

MINIMO_PERSONAJE = 0.25   # más bajo que en el video: acá se muestran candidatos para que elija la persona
MINIMO_SERIE = 0.3
MINIMO_GENERAL = 0.3
CAMIE = "Camais03/camie-tagger-v2"
CAMIE_CATEGORIAS = {"general": 0, "copyright": 3, "character": 4}
CARAS_YOLO = ("deepghs/anime_face_detection", "face_detect_v1.4_s")


class CarasYolo:
    """Detector YOLOv8 de caras anime (deepghs, 40 MB): en imágenes grupales encuentra todas las caras donde el
    lbpcascade se saltea la mitad (banco de grupos: 19 de 20 bien contadas contra 7 de 20)."""

    def __init__(self, carpeta):
        import onnxruntime as ort
        carpeta.mkdir(parents=True, exist_ok=True)
        modelo, umbral = carpeta / "model.onnx", carpeta / "threshold.json"
        if not (modelo.is_file() and umbral.is_file()):
            vd.etapa("Descargando el detector de caras (una sola vez, 40 MB)…")
            import shutil
            import tempfile
            from huggingface_hub import hf_hub_download
            with tempfile.TemporaryDirectory(dir=carpeta) as tmp:
                for archivo in (umbral, modelo):
                    shutil.move(hf_hub_download(CARAS_YOLO[0], f"{CARAS_YOLO[1]}/{archivo.name}", local_dir=tmp), archivo)
        self.umbral = float(json.loads(umbral.read_text(encoding="utf-8")).get("threshold", 0.3))
        proveedores = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in ort.get_available_providers()]
        from memoria_modelos import Sesion
        self.sesion = Sesion(ort.InferenceSession(str(modelo), providers=proveedores), modelo)

    def caras(self, rgb, lado=640):
        """[(x, y, ancho, alto)] en píxeles de la imagen."""
        import cv2
        import numpy as np
        alto, ancho = rgb.shape[:2]
        escala = lado / max(alto, ancho)
        nuevo_ancho, nuevo_alto = max(1, round(ancho * escala)), max(1, round(alto * escala))
        lienzo = np.full((lado, lado, 3), 114, np.uint8)
        lienzo[:nuevo_alto, :nuevo_ancho] = cv2.resize(rgb, (nuevo_ancho, nuevo_alto), interpolation=cv2.INTER_AREA)
        entrada = lienzo.astype(np.float32).transpose(2, 0, 1)[None] / 255
        salida = self.sesion.run(None, {self.sesion.get_inputs()[0].name: entrada})[0][0]
        if salida.shape[0] > salida.shape[1]:
            salida = salida.T
        cajas, confianza = salida[:4].T, salida[4:].max(0)
        elegidas = confianza >= self.umbral
        cajas, confianza = cajas[elegidas] / escala, confianza[elegidas]
        rectangulos = [[float(cx - w / 2), float(cy - h / 2), float(w), float(h)] for cx, cy, w, h in cajas]
        indices = cv2.dnn.NMSBoxes(rectangulos, confianza.tolist(), self.umbral, 0.5) if rectangulos else []
        return [tuple(int(v) for v in rectangulos[i]) for i in np.array(indices).flatten()]


class Camie:
    """Etiquetador Camie v2: 512 px con relleno gris, normalización ImageNet, salida «refined» con sigmoide."""

    def __init__(self, carpeta):
        import onnxruntime as ort
        carpeta.mkdir(parents=True, exist_ok=True)
        modelo, meta = carpeta / "camie-tagger-v2.onnx", carpeta / "camie-tagger-v2-metadata.json"
        if not (modelo.is_file() and meta.is_file()):
            vd.etapa("Descargando el etiquetador Camie (una sola vez, 790 MB)…")
            import shutil
            import tempfile
            from huggingface_hub import hf_hub_download
            with tempfile.TemporaryDirectory(dir=carpeta) as tmp:
                shutil.move(hf_hub_download(CAMIE, meta.name, local_dir=tmp), meta)
                shutil.move(hf_hub_download(CAMIE, modelo.name, local_dir=tmp), modelo)
        mapa = json.loads(meta.read_text(encoding="utf-8"))["dataset_info"]["tag_mapping"]
        indices = mapa["idx_to_tag"]
        self.nombres = [indices[str(i)] for i in range(len(indices))]
        self.categorias = [CAMIE_CATEGORIAS.get(mapa["tag_to_category"].get(n), -1) for n in self.nombres]
        proveedores = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in ort.get_available_providers()]
        from memoria_modelos import Sesion
        self.sesion = Sesion(ort.InferenceSession(str(modelo), providers=proveedores), modelo, salida=1)   # la refinada

    def probabilidades(self, rgb):
        import numpy as np
        from PIL import Image
        imagen = Image.fromarray(rgb)
        escala = 512 / max(imagen.size)
        imagen = imagen.resize((max(1, round(imagen.width * escala)), max(1, round(imagen.height * escala))),
                               Image.Resampling.LANCZOS)
        lienzo = Image.new("RGB", (512, 512), (124, 116, 104))
        lienzo.paste(imagen, ((512 - imagen.width) // 2, (512 - imagen.height) // 2))
        datos = (np.asarray(lienzo, dtype=np.float32) / 255 - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)
        salida = self.sesion.run(None, {self.sesion.get_inputs()[0].name: datos.transpose(2, 0, 1)[None].astype(np.float32)})
        return 1 / (1 + np.exp(-salida[0][0]))


def nombre(etiqueta):
    limpio = re.sub(r"_\(.*?\)", "", etiqueta).replace("_", " ").strip()
    return " ".join(p[:1].upper() + p[1:] for p in limpio.split()) or etiqueta


def serie_de(etiqueta):
    m = re.search(r"_\(([^)]*)\)$", etiqueta)
    return m.group(1).replace("_", " ") if m else ""


def figuras(rgb, detector, yolo=None):
    """Una columna por personaje: desde arriba de la cabeza hasta los pies, centrada en su cara y cortada a mitad de
    camino de la cara vecina (en una imagen grupal, cada uno sin los de al lado). Vacía si hay una sola cara.
    Devuelve [(recorte, (x0, y0, x1, y1), cabeza)] de izquierda a derecha: «cabeza» es la cara con el pelo y los
    hombros, la vista que más ayuda a los etiquetadores a reconocer al personaje (como en una imagen sola)."""
    import cv2
    alto, ancho = rgb.shape[:2]
    if yolo is not None:
        caras = yolo.caras(rgb)
    else:
        escala = 960 / max(alto, ancho)
        chico = cv2.resize(rgb, (int(ancho * escala), int(alto * escala)), interpolation=cv2.INTER_AREA)
        gris = cv2.equalizeHist(cv2.cvtColor(chico, cv2.COLOR_RGB2GRAY))
        caras = [tuple(int(v / escala) for v in c)
                 for c in detector.detectMultiScale(gris, scaleFactor=1.06, minNeighbors=5, minSize=(28, 28))]
    if len(caras) < 2:
        return []
    mayor = max(w for _, _, w, _ in caras)
    elegidas = []
    for x, y, w, h in sorted(caras, key=lambda c: -c[2]):   # sin caras chicas sueltas ni repetidas
        repetida = any(abs((x + w / 2) - (a + b / 2)) < max(w, b) * 0.8
                       and abs((y + h / 2) - (c + d / 2)) < max(h, d) * 1.5 for a, c, b, d in elegidas)
        # una cara chica dentro del cuerpo de otra más grande (debajo de su cara, en su columna) es una miniatura,
        # un póster o un reflejo; una chica al lado es otro personaje más lejos (antes se perdía con el 40 %)
        en_cuerpo = w < mayor * 0.5 and any(y + h / 2 > c + d and abs((x + w / 2) - (a + b / 2)) < b * 1.5
                                            for a, c, b, d in elegidas)
        if w < mayor * 0.25 or repetida or en_cuerpo:
            continue
        elegidas.append((x, y, w, h))
    elegidas = sorted(elegidas[:6], key=lambda c: c[0] + c[2] / 2)
    if len(elegidas) < 2:
        return []
    centros = [x + w / 2 for x, _, w, _ in elegidas]
    salida = []
    for i, (x, y, w, h) in enumerate(elegidas):
        izquierda = (centros[i] + centros[i - 1]) / 2 if i else 0
        derecha = (centros[i] + centros[i + 1]) / 2 if i + 1 < len(centros) else ancho
        x0, x1 = int(max(izquierda, centros[i] - w * 2.2, 0)), int(min(derecha, centros[i] + w * 2.2, ancho))
        y0, y1 = int(max(0, y - h * 0.8)), int(min(alto, y + h * 9))
        if x1 - x0 >= 24 and y1 - y0 >= 24:
            cx0, cx1 = int(max(x0, x - w * 0.9)), int(min(x1, x + w * 1.9))
            cy0, cy1 = int(max(0, y - h * 0.7)), int(min(alto, y + h * 2.2))
            cabeza = rgb[cy0:cy1, cx0:cx1].copy() if cx1 - cx0 >= 24 and cy1 - cy0 >= 24 else None
            salida.append((rgb[y0:y1, x0:x1].copy(), (x0 / ancho, y0 / alto, x1 / ancho, y1 / alto), cabeza))
    return salida if len(salida) >= 2 else []


def etiquetar(etiquetadores, vistas):
    """Personajes, series, rasgos (pelo y ojos) y etiquetas generales: lo más alto de cada etiqueta entre todas las
    vistas y los etiquetadores."""
    import numpy as np
    personajes, series, rasgos, generales = {}, {}, {}, {}
    for etiquetador in etiquetadores:
        for vista in vistas:
            probs = etiquetador.probabilidades(vista)
            for i in np.flatnonzero(probs >= min(MINIMO_PERSONAJE, MINIMO_SERIE, MINIMO_GENERAL)):
                etiqueta, categoria, p = etiquetador.nombres[i], etiquetador.categorias[i], float(probs[i])
                if categoria == 4 and p >= MINIMO_PERSONAJE:
                    personajes[etiqueta] = max(p, personajes.get(etiqueta, 0))
                elif categoria == 3 and p >= MINIMO_SERIE:
                    series[etiqueta] = max(p, series.get(etiqueta, 0))
                elif categoria == 0 and p >= MINIMO_GENERAL:
                    generales[etiqueta] = max(p, generales.get(etiqueta, 0))
                    if p >= 0.4 and vd.FIRMA.search(etiqueta) and etiqueta not in vd.NO_FIRMA:
                        rasgos[etiqueta] = max(p, rasgos.get(etiqueta, 0))
    return personajes, series, rasgos, generales


def lista_personajes(personajes):
    return [{"etiqueta": e, "nombre": nombre(e), "serie": serie_de(e), "prob": round(p, 3)}
            for e, p in sorted(personajes.items(), key=lambda kv: -kv[1])[:5]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--imagen", action="append", default=[],
                        help="una o varias (repetido): los modelos se cargan una sola vez")
    parser.add_argument("--herramientas", required=True)
    parser.add_argument("--solo-etiquetas", action="store_true",
                        help="sólo las etiquetas Danbooru de la imagen (sin galería ni figuras)")
    parser.add_argument("--prendas", action="store_true",
                        help="las prendas de un traje: el personaje recortado y por partes, con lo que vio cada etiquetador")
    parser.add_argument("--carpeta", help="escanear a fondo cada imagen de un dataset y sumar a su .txt lo que ve")
    args = parser.parse_args()
    if not args.imagen and not args.carpeta:
        parser.error("hace falta --imagen o --carpeta")
    try:
        herramientas = Path(args.herramientas)
        vd.preparar_librerias(herramientas / "lib")
        modelo, tags, caras = vd.preparar_modelos(herramientas / "modelos")
        import cv2
        etiquetadores = [vd.Etiquetador(modelo, tags)]
        try:
            etiquetadores.append(Camie(herramientas / "modelos" / "camie"))
        except Exception as error:  # sin Camie sigue con WD: identifica menos, pero identifica
            vd.etapa(f"Sin el etiquetador Camie ({error or type(error).__name__}); sigo con WD.")
        detector = cv2.CascadeClassifier(str(caras))
        if args.carpeta:
            print("RESULTADO " + json.dumps(escanear_carpeta(Path(args.carpeta), etiquetadores, detector),
                                            ensure_ascii=False), flush=True)
            return
        if args.solo_etiquetas:
            for ruta in args.imagen:
                try:
                    salida = etiquetas_danbooru(ruta, etiquetadores, detector)
                except Exception as error:  # el programa muestra el motivo
                    salida = {"ok": False, "error": str(error) or type(error).__name__}
                salida["imagen"] = ruta
                print("RESULTADO " + json.dumps(salida, ensure_ascii=False), flush=True)
            return
        try:
            yolo = CarasYolo(herramientas / "modelos" / "caras_yolo")
        except Exception as error:  # sin YOLO sigue con el lbpcascade: encuentra menos caras en las grupales
            vd.etapa(f"Sin el detector de caras YOLO ({error or type(error).__name__}); sigo con el básico.")
            yolo = None
        if args.prendas:
            for ruta in args.imagen:
                try:
                    salida = votos_de_prendas(ruta, etiquetadores, detector, yolo)
                except Exception as error:  # el programa muestra el motivo
                    salida = {"ok": False, "error": str(error) or type(error).__name__}
                print("RESULTADO " + json.dumps(salida, ensure_ascii=False), flush=True)
            return
    except Exception as error:  # el programa muestra el motivo
        print("RESULTADO " + json.dumps({"ok": False, "error": str(error) or type(error).__name__},
                                        ensure_ascii=False), flush=True)
        return
    ccip = [None]
    for ruta in args.imagen:
        try:
            salida = identificar(ruta, herramientas, etiquetadores, detector, ccip, yolo)
        except Exception as error:  # el programa muestra el motivo
            salida = {"ok": False, "error": str(error) or type(error).__name__}
        salida["imagen"] = ruta
        print("RESULTADO " + json.dumps(salida, ensure_ascii=False), flush=True)


ETIQUETA_GENERAL = 0.35     # etiquetas para describir una imagen: más exigente que la búsqueda (0.3)
CAMIE_GENERAL = 0.6
ETIQUETA_NOMBRE = 0.5       # personaje y obra sólo si están bastante seguros: WD casi nunca inventa nombres,
CAMIE_NOMBRE = 0.92         # Camie sí (a un personaje poco conocido le encuentra parecido con cualquiera)
MAXIMO_ETIQUETAS = 60
DE_CARA = ("_mouth", "_eyebrows", "blush", "smile", "teeth", "tongue", "_out", "eyelashes", "_pupils", "expressionless")
CUENTA = re.compile(r"^(\d\+?(girl|boy|other)s?|solo|solo_focus|multiple_(girls|boys|others))$")
FUERA = {"tagme", "commentary_request", "translated", "translation_request", "bad_id", "bad_pixiv_id",
         "highres", "absurdres", "lowres", "jpeg_artifacts", "check_commentary", "md5_mismatch"}


def leer_rgb(ruta):
    import numpy as np
    from PIL import Image
    try:
        imagen = Image.open(ruta)
    except (OSError, ValueError):   # UnidentifiedImageError incluido
        raise ValueError("No es una imagen que se pueda abrir (¿está dañada o es otro tipo de archivo?).") from None
    with imagen:
        imagen = imagen.convert("RGBA")
        fondo = Image.new("RGBA", imagen.size, (255, 255, 255, 255))
        return np.array(Image.alpha_composite(fondo, imagen).convert("RGB"))


def etiquetas_danbooru(ruta, etiquetadores, detector):
    """Las etiquetas Danbooru (en inglés, con guion bajo) de cualquier imagen, como las pondría alguien en el
    sitio: primero cuántos hay (1girl, solo), después personaje y obra, y el resto de más a menos seguro. La
    imagen entera manda; las caras recortadas sólo suman los detalles finos de la cara (ojos, expresión). Camie
    se pasa de generoso con sus 70.000 etiquetas: le pido más seguridad que a WD, sobre todo con los nombres."""
    import numpy as np
    vd.etapa("Mirando la imagen…")
    rgb = leer_rgb(ruta)
    try:
        caras = [r for r, tipo in vd.recortes(rgb, detector) if tipo != "sin_cara"][:3]
    except Exception:  # sin caras queda la imagen entera
        caras = []
    generales, personajes, series = {}, {}, {}
    for etiquetador in etiquetadores:
        es_camie = isinstance(etiquetador, Camie)
        minimo = CAMIE_GENERAL if es_camie else ETIQUETA_GENERAL
        minimo_nombre = CAMIE_NOMBRE if es_camie else ETIQUETA_NOMBRE
        for n, vista in enumerate([rgb] + caras):
            probs = etiquetador.probabilidades(vista)
            for i in np.flatnonzero(probs >= minimo):
                etiqueta, categoria, p = etiquetador.nombres[i], etiquetador.categorias[i], float(probs[i])
                if etiqueta in FUERA:
                    continue
                if categoria in (3, 4):
                    if p < minimo_nombre:
                        continue
                    destino = personajes if categoria == 4 else series
                elif categoria == 0:
                    # de una cara recortada sólo lo de la cara: nada de cuentas, ropa ni fondo
                    if n and not (vd.FIRMA.search(etiqueta) or etiqueta.endswith(DE_CARA)):
                        continue
                    destino = generales
                else:
                    continue
                destino[etiqueta] = max(p, destino.get(etiqueta, 0))
    cuenta = sorted((e for e in generales if CUENTA.match(e)), key=lambda e: (not e[0].isdigit(), -generales[e]))
    nombres = [e for e, _ in sorted(personajes.items(), key=lambda kv: -kv[1])][:3]
    obras = [e for e, _ in sorted(series.items(), key=lambda kv: -kv[1])][:2]
    resto = [e for e, _ in sorted(generales.items(), key=lambda kv: -kv[1]) if e not in cuenta][:MAXIMO_ETIQUETAS]
    orden = list(dict.fromkeys(cuenta + nombres + obras + resto))
    prob = {**generales, **personajes, **series}
    return {"ok": True, "etiquetas": [{"etiqueta": e, "prob": round(prob[e], 3),
                                       "tipo": "personaje" if e in nombres else "obra" if e in obras else "general"}
                                      for e in orden],
            "texto": ", ".join(orden)}


# Las prendas de un traje («Agregar un traje»). En la imagen entera, a 448 px, el calzado y los adornos quedan de pocos
# píxeles: se mira también al personaje recortado y cada parte del cuerpo de cerca. Acá no se decide nada: se devuelve
# lo que vio cada etiquetador en cada vista y windows/traje_imagen.py lo pesa y explica cada decisión.
VOTO_WD, VOTO_CAMIE = 0.15, 0.4   # por debajo ni se cuenta como duda


def sin_margen(rgb, tolerancia=14):
    """(x0, y0, x1, y1) de lo dibujado si el fondo es liso; la imagen entera si no lo es."""
    import numpy as np
    alto, ancho = rgb.shape[:2]
    borde = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]).astype(np.int16)
    fondo = np.median(borde, axis=0)
    if (np.abs(borde - fondo).max(axis=1) <= tolerancia).mean() < 0.8:
        return 0, 0, ancho, alto
    dibujo = np.abs(rgb.astype(np.int16) - fondo).max(axis=2) > tolerancia
    filas, columnas = np.flatnonzero(dibujo.mean(axis=1) > 0.004), np.flatnonzero(dibujo.mean(axis=0) > 0.004)
    if len(filas) < alto * 0.1 or len(columnas) < ancho * 0.05:
        return 0, 0, ancho, alto
    return int(columnas[0]), int(filas[0]), int(columnas[-1]) + 1, int(filas[-1]) + 1


def figura_de(rgb, cara, tolerancia=18):
    """(x0, y0, x1, y1) del personaje de esa cara: lo dibujado que está unido a ella, sobre un fondo liso. Así no molestan las
    barras de una captura de pantalla, un marco ni una franja de la página. None si el fondo no es liso."""
    import cv2
    import numpy as np
    alto, ancho = rgb.shape[:2]
    x, y, w, h = cara
    a0, b0, a1, b1 = int(max(0, x - w * 3)), int(max(0, y - h)), int(min(ancho, x + w * 4)), int(min(alto, y + h * 8))
    zona = rgb[b0:b1, a0:a1].reshape(-1, 3)
    grupos, cuantos = np.unique(zona // 16, axis=0, return_counts=True)
    if not len(cuantos) or cuantos.max() < len(zona) * 0.25:
        return None
    fondo = np.median(zona[(zona // 16 == grupos[cuantos.argmax()]).all(axis=1)], axis=0)
    dibujo = (np.abs(rgb.astype(np.int16) - fondo).max(axis=2) > tolerancia).astype(np.uint8)
    lado = max(3, int(w * 0.06)) | 1
    dibujo = cv2.morphologyEx(dibujo, cv2.MORPH_CLOSE, np.ones((lado, lado), np.uint8))
    _, partes, datos, _ = cv2.connectedComponentsWithStats(dibujo, connectivity=8)
    en_cara = partes[max(0, y):y + h, max(0, x):x + w]
    en_cara = en_cara[en_cara > 0]
    if not en_cara.size:
        return None
    fx, fy, fw, fh = (int(v) for v in datos[np.bincount(en_cara).argmax()][:4])
    # más ancho que alto o casi toda la imagen: quedó pegado a un fondo o a otro personaje
    if fh < h * 1.5 or fw > w * 9 or fh > h * 13:
        return None
    return fx, fy, fx + fw, fy + fh


def vistas_de_traje(rgb, caras):
    """([(nombre, recorte)], cuántos personajes). La imagen entera, el personaje principal (la cara más grande) y su
    torso, cintura y piernas. Sin caras (de espaldas, un maniquí) las partes salen de lo dibujado."""
    alto, ancho = rgb.shape[:2]
    x0, y0, x1, y1 = sin_margen(rgb)
    mayor = max((w for _, _, w, _ in caras), default=0)
    caras = sorted((c for c in caras if c[2] >= mayor * 0.4), key=lambda c: -c[2] * c[3])
    arriba = y0
    if caras:
        x, y, w, h = caras[0]
        medio = x + w / 2
        # hasta la mitad del camino a la cara vecina, para no leer la ropa de otro
        izquierda = max([(medio + a + c / 2) / 2 for a, _, c, _ in caras[1:] if a + c / 2 < medio] + [x0, medio - w * 3.2])
        derecha = min([(medio + a + c / 2) / 2 for a, _, c, _ in caras[1:] if a + c / 2 >= medio] + [x1, medio + w * 3.2])
        x0, x1 = int(max(0, izquierda)), int(min(ancho, derecha))
        y0, y1 = int(max(y0, y - h * 1.2)), int(min(y1, y + h * 10))
        figura = figura_de(rgb, caras[0])
        if figura:
            x0, x1 = max(x0, figura[0]), min(x1, figura[2])
            y0, y1 = max(0, figura[1]), min(alto, figura[3])
        arriba = int(min(y1, y + h * 0.8))   # el mentón: de ahí para abajo es ropa
    vistas = [("imagen", rgb)]

    def sumar(nombre, a, b):
        a, b = int(max(0, a)), int(min(alto, b))
        if x1 - x0 >= 48 and b - a >= 48:
            vistas.append((nombre, rgb[a:b, x0:x1].copy()))
    if (x1 - x0) * (y1 - y0) < ancho * alto * 0.85:
        sumar("personaje", y0, y1)
    cuerpo = y1 - arriba
    # un retrato no tiene cintura ni piernas: partirlo inventaba faldas y zapatos
    if caras and cuerpo < caras[0][3] * 2.5:
        sumar("torso", arriba, y1)
    elif caras and cuerpo < caras[0][3] * 4:
        sumar("torso", arriba, arriba + cuerpo * 0.7)
        sumar("cintura", arriba + cuerpo * 0.4, y1)
    else:
        sumar("torso", arriba, arriba + cuerpo * 0.45)
        sumar("cintura", arriba + cuerpo * 0.25, arriba + cuerpo * 0.65)
        sumar("piernas", arriba + cuerpo * 0.55, y1)
    return vistas, len(caras)


def votos_de_prendas(ruta, etiquetadores, detector, yolo=None):
    """{"vistas", "personajes", "etiquetadores", "votos": {etiqueta: {vista: {"wd": p, "camie": p}}}}"""
    import numpy as np
    vd.etapa("Buscando al personaje en la imagen…")
    rgb = leer_rgb(ruta)
    try:
        caras = yolo.caras(rgb) if yolo is not None else [c for c in detector.detectMultiScale(rgb.mean(axis=2).astype(np.uint8), 1.06, 5)]
        caras = [tuple(int(v) for v in c) for c in caras]
    except Exception:  # sin caras las partes salen de lo dibujado
        caras = []
    vistas, personajes = vistas_de_traje(rgb, caras)
    votos = {}
    for nombre_vista, vista in vistas:
        vd.etapa({"imagen": "Mirando la imagen entera…", "personaje": "Mirando al personaje recortado…"}.get(
            nombre_vista, f"Mirando de cerca: {nombre_vista}…"))
        for etiquetador in etiquetadores:
            es_camie = isinstance(etiquetador, Camie)
            probs = etiquetador.probabilidades(vista)
            for i in np.flatnonzero(probs >= (VOTO_CAMIE if es_camie else VOTO_WD)):
                if etiquetador.categorias[i] == 0 and etiquetador.nombres[i] not in FUERA:
                    votos.setdefault(etiquetador.nombres[i], {}).setdefault(nombre_vista, {})[
                        "camie" if es_camie else "wd"] = round(float(probs[i]), 3)
    return {"ok": True, "vistas": [n for n, _ in vistas], "personajes": personajes,
            "etiquetadores": ["Camie" if isinstance(e, Camie) else "WD" for e in etiquetadores], "votos": votos}


# Escaneo a fondo del dataset: el entrenador arma sus propias etiquetas mirando cada imagen (WD + Camie, la imagen
# entera y las caras), en vez de fiarse solo de lo que etiquetó la gente en Danbooru, que casi nunca nombra los
# detalles finos del diseño (el moño, las medias, el color de la pollera).
EXTENSIONES = {".png", ".jpg", ".jpeg", ".webp"}
COLOR_PELO = re.compile(r"^(?:[a-z]+_)?(?:black|brown|blonde|red|orange|pink|purple|blue|aqua|green|white|grey|silver|light_brown|light_blue|light_purple|dark_blue)_hair$")
COLOR_OJOS = re.compile(r"^(?:[a-z]+_)?(?:black|brown|red|orange|yellow|pink|purple|blue|aqua|green|white|grey|gold|amber)_eyes$")
# el cuerpo lo deciden la ficha y las medidas oficiales, no lo que exagera un fan art
CUERPO = re.compile(r"(^|_)(breasts|chest|hips|thighs|waist|curvy|plump|petite|muscular|toned|cleavage|sideboob|underboob)($|_)")
COLORES = {"black", "brown", "blonde", "red", "orange", "pink", "purple", "blue", "aqua", "green", "white", "grey",
           "gray", "silver", "yellow", "gold", "beige", "navy", "dark_blue", "light_blue", "light_brown"}


def prenda_con_color(etiqueta):
    """«blue_socks» → «socks» (la prenda), si empieza con un color; si no, ""."""
    for color in sorted(COLORES, key=len, reverse=True):
        if etiqueta.startswith(color + "_"):
            return etiqueta[len(color) + 1:]
    return ""


NO_SUMAR = {"official_art", "anime_screencap", "simple_background", "white_background", "transparent_background",
            "looking_at_viewer", "general", "sensitive", "questionable", "explicit", "parody", "blurry",
            "blurry_background", "blurry_foreground", "depth_of_field", "chromatic_aberration", "motion_blur",
            "film_grain", r"\m/", "meme", "cosplay", "realistic"}
# Peinados: si la descripción ya nombra uno, el etiquetador no suma otro (a Himari, con sus aros, le ponía
# «twintails» y «braid»)
PEINADO = re.compile(r"(^|_)(twintails|braids?|ponytail|buns?|hair_rings|drills?|one_side_up|two_side_up|"
                     r"hime_cut|bob_cut|ahoge|odango|updo)($|_)")
# lo que contradice a algo que la descripción ya tiene
CHOCA = {"thigh_boots": {"thighhighs", "black_thighhighs", "white_thighhighs", "zettai_ryouiki", "kneehighs"},
         "knee_boots": {"kneehighs"}, "pantyhose": {"thighhighs", "kneehighs", "bare_legs"},
         "long_sleeves": {"short_sleeves", "sleeveless"}, "short_sleeves": {"long_sleeves", "sleeveless"},
         "puffy_short_sleeves": {"long_sleeves", "sleeveless"}, "sleeveless": {"long_sleeves", "short_sleeves"},
         "skirt": {"pants", "shorts"}, "pants": {"skirt", "miniskirt"}}
SEGURIDAD_USUARIO = 0.6   # las referencias del usuario ya vienen descritas: el etiquetador solo suma lo muy seguro


def escanear_carpeta(carpeta, etiquetadores, detector):
    """Escanea cada imagen de la carpeta y suma a su .txt las etiquetas que ve y la descripción no tenía. No
    cambia lo que ya estaba (la descripción de Danbooru o de la ficha) ni suma otro color de pelo u ojos que
    contradiga al de la descripción; tampoco el cuerpo. Las ya escaneadas (escaneo.json) no se repiten."""
    registro = carpeta / "escaneo.json"
    try:
        hechas = json.loads(registro.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        hechas = {}
    cuerpos = hechas.setdefault("_cuerpo", {})   # lo que ve del cuerpo: el entrenador lo usa sin medidas oficiales
    fotos = sorted(p for p in carpeta.iterdir() if p.suffix.lower() in EXTENSIONES and p.name not in hechas)
    total_sumadas = 0
    for n, foto in enumerate(fotos, 1):
        vd.etapa(f"Escaneando a fondo {n} de {len(fotos)}: {foto.name}")
        print("AVANCE " + json.dumps({"pct": round(100 * (n - 1) / max(1, len(fotos)))}), flush=True)
        try:
            vistas = etiquetas_danbooru(str(foto), etiquetadores, detector)
        except Exception:  # noqa: BLE001 — una imagen rara no corta el escaneo
            hechas[foto.name] = []
            continue
        txt = foto.with_suffix(".txt")
        actual = [t.strip() for t in txt.read_text(encoding="utf-8-sig").split(",") if t.strip()] if txt.is_file() else []
        tiene = {t.lower().replace(" ", "_").strip("()").split(":")[0] for t in actual}
        con_pelo, con_ojos = any(COLOR_PELO.match(t) for t in tiene), any(COLOR_OJOS.match(t) for t in tiene)
        con_peinado = any(PEINADO.search(t) for t in tiene)
        chocan = set().union(*(CHOCA.get(t, set()) for t in tiene))
        minimo = SEGURIDAD_USUARIO if foto.name.lower().startswith("referencia-usuario") else 0
        coloreadas = {prenda_con_color(t) for t in tiene} - {""}   # «blue_socks» ya dice el color de las medias
        nuevas = []
        cuerpos[foto.name] = [i["etiqueta"] for i in vistas.get("etiquetas", []) if CUERPO.search(i["etiqueta"])]
        for item in vistas.get("etiquetas", []):
            t = item["etiqueta"]
            if (item["tipo"] != "general" or t in tiene or t in FUERA or t in NO_SUMAR or CUENTA.match(t)
                    or CUERPO.search(t) or (con_pelo and COLOR_PELO.match(t)) or (con_ojos and COLOR_OJOS.match(t))
                    or prenda_con_color(t) in coloreadas or t in chocan or (con_peinado and PEINADO.search(t))
                    or item["prob"] < minimo):
                continue
            nuevas.append(t)
        if nuevas:
            txt.write_text(", ".join(actual + nuevas), encoding="utf-8")
        hechas[foto.name] = nuevas
        total_sumadas += len(nuevas)
        registro.write_text(json.dumps(hechas, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "escaneadas": len(fotos), "sumadas": total_sumadas}


def identificar(ruta, herramientas, etiquetadores, detector, ccip_, yolo=None):
    vd.etapa("Mirando la imagen…")
    rgb = leer_rgb(ruta)
    vistas = [rgb]
    try:
        vistas += [r for r, tipo in vd.recortes(rgb, detector) if tipo != "sin_cara"][:6]
        grupo = figuras(rgb, detector, yolo)
    except Exception:  # sin figuras sigue con la imagen entera
        grupo = []
    personajes, series, rasgos, generales = etiquetar(etiquetadores, vistas)
    por_figura = []
    if grupo:
        vd.etapa(f"Hay {len(grupo)} personajes: mirando a cada uno…")
        for recorte, caja, cabeza in grupo:
            p_, s_, r_, g_ = etiquetar(etiquetadores, [recorte] + ([cabeza] if cabeza is not None else []))
            por_figura.append({"caja": [round(v, 3) for v in caja], "personajes": lista_personajes(p_),
                               "rasgos": [e for e, _ in sorted(r_.items(), key=lambda kv: -kv[1])[:4]],
                               "etiquetas": {e: round(p, 3) for e, p in sorted(g_.items(), key=lambda kv: -kv[1])[:80]},
                               "parecidos": [], "recorte": [recorte] + ([cabeza] if cabeza is not None else [])})
    parecidos, umbral, galeria = [], None, 0
    try:
        carpeta = galeria_ccip.carpeta_de(herramientas)
        galeria = len(galeria_ccip.Galeria(carpeta))
        if galeria or (carpeta / "aprendidos.npy").is_file():
            vd.etapa("Comparando con la galería de personajes…")
            if ccip_[0] is None:
                ccip_[0] = galeria_ccip.Ccip(carpeta)
            umbral = ccip_[0].umbral
            parecidos = galeria_ccip.parecidos(carpeta, ccip_[0].vectores(vistas[:3]))
            for figura in por_figura:
                figura["parecidos"] = galeria_ccip.parecidos(carpeta, ccip_[0].vectores(figura["recorte"]))
    except Exception as error:  # sin galería quedan los etiquetadores
        vd.etapa(f"Sin la galería de parecidos ({error or type(error).__name__}).")
    for figura in por_figura:
        figura.pop("recorte")
    return {
        "ok": True,
        "personajes": lista_personajes(personajes),
        "figuras": por_figura,
        "series": [e.replace("_", " ") for e, _ in sorted(series.items(), key=lambda kv: -kv[1])[:3]],
        "series_prob": {e: round(p, 3) for e, p in sorted(series.items(), key=lambda kv: -kv[1])[:5]},
        "rasgos": [e for e, _ in sorted(rasgos.items(), key=lambda kv: -kv[1])[:4]],
        "etiquetas": {e: round(p, 3) for e, p in sorted(generales.items(), key=lambda kv: -kv[1])[:80]},
        "parecidos": parecidos, "umbral": umbral, "galeria": galeria,
    }


if __name__ == "__main__":
    main()
