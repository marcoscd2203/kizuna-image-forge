"""Retoque de caras chicas (como ADetailer): en un cuerpo entero la cara ocupa ~70 px de 832×1216 y el modelo no
tiene lugar para dibujar los ojos ni los rasgos del personaje. Se detecta cada cara chica, se recorta con aire, se
agranda a 1024 px, se vuelve a generar encima con el mismo modelo, LoRA y prompt (pidiendo primer plano) y se pega de
vuelta con borde suave. De cerca la LoRA funciona como se entrenó (con recortes de cara) y aguanta más fuerza.

Corre con el Python de ComfyUI (como el entrenador) y OpenCV de la carpeta de herramientas:
    python retocar_caras.py --imagen <png> --herramientas <datos/herramientas> [--puerto 8188]
Imprime una línea JSON con el resultado. Si no hay nada que retocar, no toca la imagen.
"""
import argparse
import copy
import io
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # el Python embebido no suma la carpeta del script

LADO = 1024            # el recorte se genera a este tamaño
AIRE = 2.4             # lado del recorte, en anchos de la caja de la cara: suma pelo, orejas y cuello
CARA_CHICA = 0.22      # solo caras más angostas que esta parte del lado menor de la imagen
CARA_MINIMA = 14       # px en la imagen: se busca en la imagen agrandada ×2 para ver las caras de planos lejanos
MAX_CARAS = 6
# Cuanto más chica la cara, más hay que redibujar: de 0,50 (caja de ~140 px, plano medio) a 0,62 (~40 px, muy lejos).
# Anima Turbo (CFG ≤ 1,5) con euler; probado con Azuma Himari de cuerpo entero y de lejos (10-12-2026).
DENOISE_TURBO = (0.42, 0.62)
DENOISE_CFG = (0.38, 0.5)
CAJA_GRANDE, CAJA_CHICA = 190, 40   # caras de planos enteros a 832×1216: ~160 px
PASOS_TURBO = 0.6      # se redibuja media imagen: con 6 de 10 pasos la cara sale igual y tarda la mitad (28-12-2026)
LORA_CERCA = 1.8       # de cerca la LoRA de un personaje aguanta casi el doble sin quemar
LORA_TOPE = 0.9
LEJOS = re.compile(r"\(?\b(full body|wide shot|very wide shot|from afar|from a distance|distant)\b(:[\d.]+\))?\)?,?\s*",
                   re.IGNORECASE)


def _buscar(detector, rgb, vecinos, minimo):
    import cv2
    gris = cv2.equalizeHist(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    return [tuple(map(int, c)) for c in detector.detectMultiScale(gris, scaleFactor=1.05, minNeighbors=vecinos,
                                                                   minSize=(minimo, minimo))]


def _confirmada(detector, rgb, x, y, w):
    """La candidata vuelve a aparecer como cara, centrada, al agrandar su zona: descarta botones, moños y manos."""
    import cv2
    lado = int(w * 2.2)
    x0, y0 = max(0, x + w // 2 - lado // 2), max(0, y + w // 2 - lado // 2)
    zona = rgb[y0:y0 + lado, x0:x0 + lado]
    if zona.size == 0:
        return False
    zona = cv2.resize(zona, (288, 288), interpolation=cv2.INTER_CUBIC)
    return any(c >= 72 and abs(a + c / 2 - 144) < 64 and abs(b + d / 2 - 144) < 72 for a, b, c, d in _buscar(detector, zona, 4, 48))


def detectar(rgb, xml):
    """Caras chicas a cualquier distancia: se busca en la imagen agrandada ×2 (las de planos muy lejanos miden
    15-30 px), cada candidata se confirma de cerca y se descartan las que caen sobre el cuerpo de una cara más grande
    (el detector ve «caras» en botones y hebillas)."""
    import cv2
    detector = cv2.CascadeClassifier(str(xml))
    alto, ancho = rgb.shape[:2]
    grande = cv2.resize(rgb, (ancho * 2, alto * 2), interpolation=cv2.INTER_CUBIC)
    # además a tamaño normal: en ×2 se pierden las caras medianas (planos enteros a 832×1216, ~160 px)
    candidatas = sorted([(x // 2, y // 2, w // 2, h // 2) for x, y, w, h in _buscar(detector, grande, 5, CARA_MINIMA * 2)]
                        + _buscar(detector, rgb, 5, CARA_MINIMA * 4), key=lambda c: -c[2])
    vistas, elegidas = [], []
    for x, y, w, h in candidatas:
        cx, cy = x + w / 2, y + h / 2
        # una caja dentro de otra ya vista es la misma cara (o un ojo)
        if any(abs(cx - (a + c / 2)) < c / 2 and abs(cy - (b + d / 2)) < d / 2 for a, b, c, d in vistas):
            continue
        # mucho más chica y sobre el cuerpo de otra cara (debajo, a lo ancho de los hombros): botón, hebilla, mano
        if any(w < 0.5 * c and abs(cx - (a + c / 2)) < 1.5 * c and 0 < cy - (b + d / 2) < 7 * c for a, b, c, d in vistas):
            continue
        if not _confirmada(detector, rgb, x, y, w):
            continue
        vistas.append((x, y, w, h))
        if w < CARA_CHICA * min(alto, ancho):
            elegidas.append((x, y, w, h))
    return elegidas[:MAX_CARAS]


def fuerza(caja, turbo):
    """Denoise según el tamaño de la cara: más para las lejanas."""
    poco, mucho = DENOISE_TURBO if turbo else DENOISE_CFG
    t = (min(max(caja, CAJA_CHICA), CAJA_GRANDE) - CAJA_CHICA) / (CAJA_GRANDE - CAJA_CHICA)
    return round(mucho - (mucho - poco) * t, 3)


class Comfy:
    def __init__(self, puerto):
        self.base = f"http://127.0.0.1:{puerto}"

    def subir(self, imagen):
        nombre = f"kif-retoque-{uuid.uuid4().hex[:12]}.png"
        datos = io.BytesIO()
        imagen.save(datos, "PNG")
        limite = "----KizunaRetoque" + uuid.uuid4().hex
        partes = [f"--{limite}\r\nContent-Disposition: form-data; name=\"{campo}\"\r\n\r\n{valor}\r\n".encode()
                  for campo, valor in (("type", "input"), ("overwrite", "true"))]
        partes.append((f"--{limite}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{nombre}\"\r\n"
                       "Content-Type: image/png\r\n\r\n").encode() + datos.getvalue() + b"\r\n")
        partes.append(f"--{limite}--\r\n".encode())
        pedido = urllib.request.Request(self.base + "/upload/image", b"".join(partes),
                                        {"Content-Type": f"multipart/form-data; boundary={limite}"})
        with urllib.request.urlopen(pedido, timeout=30) as r:
            respuesta = json.loads(r.read())
        return (respuesta.get("subfolder") + "/" if respuesta.get("subfolder") else "") + respuesta["name"]

    def generar(self, grafo, limite=120):
        from PIL import Image
        cuerpo = json.dumps({"prompt": grafo, "front": True}).encode()
        pedido = urllib.request.Request(self.base + "/prompt", cuerpo, {"Content-Type": "application/json"})
        with urllib.request.urlopen(pedido, timeout=20) as r:
            ident = json.loads(r.read())["prompt_id"]
        fin = time.time() + limite
        while time.time() < fin:
            time.sleep(0.4)
            with urllib.request.urlopen(f"{self.base}/history/{ident}", timeout=10) as r:
                registro = json.loads(r.read()).get(ident)
            if not registro:
                continue
            imagenes = [i for o in registro.get("outputs", {}).values() for i in o.get("images", [])]
            if not imagenes:
                raise RuntimeError("ComfyUI no devolvió el retoque")
            q = urllib.parse.urlencode({k: imagenes[0][k] for k in ("filename", "subfolder", "type")})
            with urllib.request.urlopen(f"{self.base}/view?{q}", timeout=30) as r:
                return Image.open(io.BytesIO(r.read())).convert("RGB")
        raise TimeoutError("el retoque tardó demasiado")


def grafo_cerca(original, imagen_subida, caja=100):
    """El mismo grafo de la imagen, ahora img2img sobre el recorte agrandado y en primer plano."""
    # sin la segunda pasada de nitidez: el recorte ya se dibuja de cerca
    g = {k: n for k, n in copy.deepcopy(original).items()
         if not (isinstance(n, dict) and (n.get("_meta") or {}).get("title") == "nitidez")}
    muestreo = next((k for k, n in g.items() if n.get("class_type") == "KSampler"), None)
    if not muestreo:
        return None
    ks = g[muestreo]["inputs"]
    vae = next(([k, 0] for k, n in g.items() if n.get("class_type") in ("VAELoader",)), None)
    if vae is None:
        vae = next(([k, 2] for k, n in g.items() if n.get("class_type") == "CheckpointLoaderSimple"), None)
    if vae is None or not isinstance(ks.get("positive"), list):
        return None
    turbo = float(ks.get("cfg", 7)) <= 1.5
    # el positivo: sin «cuerpo entero» ni planos lejanos, con primer plano
    nodo_positivo = ks["positive"][0]
    if g[nodo_positivo].get("class_type") != "CLIPTextEncode":
        return None   # ControlNet u otro acondicionamiento: no se toca
    texto = LEJOS.sub("", g[nodo_positivo]["inputs"]["text"]).strip().rstrip(",")
    g[nodo_positivo]["inputs"]["text"] = texto + ", portrait, close-up"
    loras = [n for n in g.values() if n.get("class_type") == "LoraLoader"]
    if len(loras) == 1:
        for clave in ("strength_model", "strength_clip"):
            loras[0]["inputs"][clave] = round(min(LORA_TOPE, float(loras[0]["inputs"][clave]) * LORA_CERCA), 3)
    for clave in [k for k, n in g.items() if n.get("class_type") in ("EmptyLatentImage", "SaveImage")]:
        del g[clave]
    g["90"] = {"class_type": "LoadImage", "inputs": {"image": imagen_subida}}
    g["91"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["90", 0], "vae": vae}}
    ks["latent_image"] = ["91", 0]
    ks["denoise"] = fuerza(caja, turbo)
    ks["seed"] = (int(ks.get("seed", 0)) + 1) % 2 ** 31
    if turbo:
        ks["sampler_name"] = "euler"
        pasos = int(ks.get("steps", 10))
        ks["steps"] = max(min(pasos, 5), math.ceil(pasos * PASOS_TURBO))
    decodificar = next(k for k, n in g.items() if n.get("class_type") == "VAEDecode")
    g["92"] = {"class_type": "PreviewImage", "inputs": {"images": [decodificar, 0]}}
    return g


def igualar_tono(nueva, vieja, mascara):
    """El turbo de cerca aclara la piel: se lleva el color de la cara retocada (media y contraste por canal, medidos
    dentro de la elipse) al de la cara original, para que no quede una cara blanca sobre un cuello rosado."""
    import numpy as np
    from PIL import Image
    zona = np.array(mascara) > 128
    if zona.sum() < 100:
        return nueva
    n = np.asarray(nueva, dtype=np.float32)
    v = np.asarray(vieja, dtype=np.float32)
    for c in range(3):
        mn, sn = n[..., c][zona].mean(), n[..., c][zona].std() + 1e-3
        mv, sv = v[..., c][zona].mean(), v[..., c][zona].std()
        n[..., c] = (n[..., c] - mn) * min(1.5, max(0.67, sv / sn)) + mv
    return Image.fromarray(np.clip(n, 0, 255).astype(np.uint8))


def retocar(ruta, herramientas, puerto=8188, comfy_dir=None):
    sys.path.append(str(Path(herramientas) / "lib"))
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, PngImagePlugin
    xml = Path(herramientas) / "modelos" / "animeface.xml"
    if not xml.is_file():
        return {"retocadas": 0, "motivo": "falta el detector de caras"}
    with Image.open(ruta) as archivo:
        info = dict(archivo.info)
        imagen = archivo.convert("RGB")
    if info.get("retoque_cara"):
        return {"retocadas": 0, "motivo": "ya retocada"}
    try:
        original = json.loads(info.get("prompt") or "")
    except ValueError:
        return {"retocadas": 0, "motivo": "sin datos de generación"}
    caras = detectar(np.array(imagen), xml)
    if not caras:
        return {"retocadas": 0, "motivo": "sin caras chicas"}
    comfy = Comfy(puerto)
    ancho, alto = imagen.size
    hechas = 0
    for x, y, w, h in caras:
        lado = min(int(w * AIRE), ancho, alto)
        cx, cy = x + w // 2, y + h // 2
        x0 = max(0, min(ancho - lado, cx - lado // 2))
        y0 = max(0, min(alto - lado, cy - int(lado * 0.55)))
        recorte = imagen.crop((x0, y0, x0 + lado, y0 + lado)).resize((LADO, LADO), Image.Resampling.LANCZOS)
        subida = comfy.subir(recorte)
        try:
            grafo = grafo_cerca(original, subida, w)
            if grafo is None:
                return {"retocadas": 0, "motivo": "flujo no compatible"}
            nueva = comfy.generar(grafo).resize((lado, lado), Image.Resampling.LANCZOS)
        finally:
            if comfy_dir:   # el recorte subido no se acumula en input/
                (Path(comfy_dir) / "input" / subida).unlink(missing_ok=True)
        # Solo la cara (elipse sobre la caja del detector, con borde difuso): el pelo, las manos y la ropa de
        # alrededor quedan como estaban (pegando el recorte entero, en planos lejanos salían con ruido).
        mascara = Image.new("L", (lado, lado), 0)
        fx, fy = cx - x0, cy - y0
        ImageDraw.Draw(mascara).ellipse((fx - w * 0.5, fy - w * 0.5, fx + w * 0.5, fy + w * 0.56), fill=255)   # la caja incluye pelo
        nueva = igualar_tono(nueva, imagen.crop((x0, y0, x0 + lado, y0 + lado)), mascara)
        imagen.paste(nueva, (x0, y0), mascara.filter(ImageFilter.GaussianBlur(max(2, w * 0.12))))
        hechas += 1
    datos = PngImagePlugin.PngInfo()
    for clave, valor in info.items():
        if isinstance(valor, str):
            datos.add_text(clave, valor)
    datos.add_text("retoque_cara", json.dumps({"caras": hechas}))
    temporal = Path(ruta).with_suffix(".retoque.tmp")
    imagen.save(temporal, "PNG", pnginfo=datos)
    os.replace(temporal, ruta)
    return {"retocadas": hechas}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--imagen", required=True)
    a.add_argument("--herramientas", required=True)
    a.add_argument("--puerto", type=int, default=8188)
    a.add_argument("--comfy", help="carpeta de ComfyUI (la de main.py), para borrar los recortes subidos")
    a.add_argument("--reescalar", default="", help="al final, 2k o 4k (lado largo 2560 / 3840)")
    o = a.parse_args()
    try:
        resultado = retocar(o.imagen, o.herramientas, o.puerto, o.comfy)
    except Exception as error:  # noqa: BLE001 — la imagen original queda como estaba
        resultado = {"retocadas": 0, "error": f"{type(error).__name__}: {error}"}
    if o.reescalar:
        try:
            from reescalar import lado_de, reescalar
            if lado_de(o.reescalar):
                resultado["reescalado"] = reescalar(o.imagen, lado_de(o.reescalar), o.puerto, o.comfy)
        except Exception as error:  # noqa: BLE001 — la imagen queda en 1080
            resultado["reescalado"] = {"error": f"{type(error).__name__}: {error}"}
    print(json.dumps(resultado, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
