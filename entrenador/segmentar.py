"""Segmentación del personaje (anime-seg, skytnt/anime-seg «isnetis.onnx», Apache-2.0, 176 MB, una sola vez).

Separa la figura del fondo en una imagen anime: una máscara de 0 a 1 por píxel. El entrenador la usa con lo que ya
sabe de cada dataset (referencias oficiales, CCIP, descripciones, la ficha):
  · cuántas figuras hay y qué parte de la imagen ocupan: una imagen con otra persona se recorta a la figura que CCIP
    reconoce como el personaje (o sale si no se puede saber cuál es), y una figura diminuta no enseña nada;
  · el color del pelo y de los ojos se mide solo sobre el personaje, sin el fondo (autocontrol y retratos).
Corre con el Python de ComfyUI y onnxruntime de la carpeta de herramientas, como CCIP. Sin el modelo, todo sigue
como estaba.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO, ARCHIVO = "skytnt/anime-seg", "isnetis.onnx"
LADO = 1024            # el modelo se entrenó a 1024 px
FIGURA = 0.5           # máscara por encima de esto = personaje
MINIMA = 0.02          # una mancha de menos del 2 % de la imagen no es una figura (un brazo, un objeto suelto)
SEGUNDA = 0.30         # otra figura de al menos el 30 % de la mayor = otra persona en la imagen


def carpeta_de(herramientas):
    return Path(herramientas) / "modelos" / "anime_seg"


def avisar(texto):
    print("ETAPA " + texto, flush=True)


class Segmentador:
    def __init__(self, carpeta, liviano=False):
        import onnxruntime as ort
        carpeta = Path(carpeta)
        carpeta.mkdir(parents=True, exist_ok=True)
        modelo = carpeta / ARCHIVO
        if not modelo.is_file():
            avisar("Descargando el segmentador de personajes anime (una sola vez, 176 MB)…")
            from huggingface_hub import hf_hub_download
            with tempfile.TemporaryDirectory(dir=carpeta) as tmp:
                shutil.move(hf_hub_download(REPO, ARCHIVO, local_dir=tmp), modelo)
        proveedores = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in ort.get_available_providers()]
        opciones = ort.SessionOptions()
        if liviano:
            opciones.intra_op_num_threads = max(2, (os.cpu_count() or 4) // 2)
        from memoria_modelos import Sesion
        self.sesion = Sesion(ort.InferenceSession(str(modelo), opciones, providers=proveedores), modelo)
        self.entrada = self.sesion.get_inputs()[0].name

    def mascara(self, imagen, lado=LADO):
        """Máscara float32 (alto × ancho de la imagen) de 0 a 1: 1 es el personaje."""
        import cv2
        import numpy as np
        from PIL import Image
        rgb = np.asarray(imagen.convert("RGB")) if isinstance(imagen, Image.Image) else np.asarray(imagen)[..., :3]
        alto, ancho = rgb.shape[:2]
        escala = lado / max(alto, ancho)
        h, w = max(1, round(alto * escala)), max(1, round(ancho * escala))
        ph, pw = lado - h, lado - w
        lienzo = np.zeros((lado, lado, 3), np.float32)
        lienzo[ph // 2:ph // 2 + h, pw // 2:pw // 2 + w] = cv2.resize(rgb, (w, h), interpolation=cv2.INTER_AREA) / 255
        salida = self.sesion.run(None, {self.entrada: lienzo.transpose(2, 0, 1)[None]})[0][0, 0]
        salida = salida[ph // 2:ph // 2 + h, pw // 2:pw // 2 + w]
        return np.clip(cv2.resize(salida, (ancho, alto), interpolation=cv2.INTER_LINEAR), 0, 1).astype(np.float32)


def figuras(mascara):
    """Las figuras de la máscara, de la mayor a la menor: [{"caja": (x0, y0, x1, y1), "parte": fracción}]."""
    import cv2
    import numpy as np
    binaria = (mascara > FIGURA).astype(np.uint8)
    # un poco de cierre: el pelo suelto o una mano separada no parten a una persona en dos
    binaria = cv2.morphologyEx(binaria, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    cantidad, etiquetas, datos, _ = cv2.connectedComponentsWithStats(binaria, 8)
    total = mascara.shape[0] * mascara.shape[1]
    halladas = [{"caja": (int(x), int(y), int(x + w), int(y + h)), "parte": float(area) / total}
                for x, y, w, h, area in datos[1:] if area / total >= MINIMA]
    return sorted(halladas, key=lambda f: -f["parte"])


def analizar(mascara):
    """{"parte": lo que ocupa el personaje, "figuras": cuántas personas, "cajas": [...]} de una máscara."""
    halladas = figuras(mascara)
    personas = [f for f in halladas if not halladas or f["parte"] >= SEGUNDA * halladas[0]["parte"]]
    return {"parte": round(float((mascara > FIGURA).mean()), 4), "figuras": len(personas),
            "cajas": [f["caja"] for f in personas]}


def recortar(rgb, caja, aire=0.08):
    """El recorte de una figura con un poco de aire alrededor (arreglo RGB)."""
    alto, ancho = rgb.shape[:2]
    x0, y0, x1, y1 = caja
    ax, ay = int((x1 - x0) * aire), int((y1 - y0) * aire)
    return rgb[max(0, y0 - ay):min(alto, y1 + ay), max(0, x0 - ax):min(ancho, x1 + ax)]


def main():
    """Prueba: python segmentar.py --herramientas <carpeta> imagen [imagen…] → un análisis por línea."""
    import argparse
    import time
    from PIL import Image
    parser = argparse.ArgumentParser()
    parser.add_argument("--herramientas", required=True)
    parser.add_argument("imagenes", nargs="+")
    o = parser.parse_args()
    sys.path.append(str(Path(o.herramientas) / "lib"))
    segmentador = Segmentador(carpeta_de(o.herramientas))
    for ruta in o.imagenes:
        inicio = time.time()
        with Image.open(ruta) as imagen:
            resultado = analizar(segmentador.mascara(imagen))
        resultado["segundos"] = round(time.time() - inicio, 2)
        print(Path(ruta).name, json.dumps(resultado), flush=True)


if __name__ == "__main__":
    main()
