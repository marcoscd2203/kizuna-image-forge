"""Lo que el usuario pasa como diseño, aprovechado entero: hojas de personaje separadas en vistas y recortes de detalle.

Snow Miku 2027 (18-12-2026): con la imagen oficial sola, a 512 px la diadema mide 20 px y el ruedo de corazones 15: la
LoRA aprendía «vestido blanco con volantes» y ponía los adornos a gusto. Cada referencia suma acá recortes de cerca de
cada zona (cabeza, torso, falda, puntas del pelo, piernas y calzado), con las etiquetas de lo que se ve en ese recorte.
"""
import re
from pathlib import Path

DETALLES = 6               # recortes de detalle por referencia, como máximo
LADO_DETALLE = 0.40        # lado del recorte, en altos de la figura
CUBIERTO = 0.38            # parte del recorte que tiene que ser personaje
LADO_GUARDADO = 640
VISTA_MINIMA = 0.16        # una vista de la hoja mide al menos esto del alto de la hoja
OTRA_VISTA = 0.24          # distancia CCIP máxima de una vista de espaldas (el umbral de «mismo personaje» es 0,178)
ESCALADOR = "RealESRGAN_x4plus_anime_6B.pth"


def sin_lineas(rgb):
    """Borra las líneas negras y finas de las notas de una hoja (flechas, llamadas) sin tocar el dibujo: trazos casi
    negros, largos y finos."""
    import cv2
    import numpy as np
    # lo negro y sin color que sobresale de lo que tiene al lado; el contorno del dibujo lleva el tono de la zona
    gris = rgb.max(axis=2).astype(np.int16)
    fondo = cv2.morphologyEx(gris.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8)).astype(np.int16)
    fino = ((fondo - gris > 45) & (rgb.max(axis=2).astype(np.int16) - rgb.min(axis=2) < 60)).astype(np.uint8)
    largo = max(10, round(0.05 * max(rgb.shape[:2])))   # más corto se comía los contornos del dibujo
    rectas = cv2.HoughLinesP(fino * 255, 1, np.pi / 360, int(largo * 0.7), minLineLength=largo, maxLineGap=4)
    if rectas is None:
        return rgb
    mascara = np.zeros(gris.shape, np.uint8)
    for x0, y0, x1, y1 in np.asarray(rectas).reshape(-1, 4):
        puntos = np.linspace((x0, y0), (x1, y1), 40).round().astype(int)
        if np.median(gris[puntos[:, 1], puntos[:, 0]]) < 110:   # negra de punta a punta: una nota, no un pliegue
            cv2.line(mascara, (int(x0), int(y0)), (int(x1), int(y1)), 1, 4)
            for x, y in ((x0, y0), (x1, y1)):                    # la punta de la flecha o el círculo
                cv2.circle(mascara, (int(x), int(y)), max(3, round(0.011 * max(rgb.shape[:2]))), 2, -1)
    # en las puntas solo lo negro: nada del dibujo
    borrar = ((mascara == 1) | ((mascara == 2) & (gris < 110))).astype(np.uint8)
    if not borrar.any():
        return rgb
    return cv2.inpaint(rgb, cv2.dilate(borrar, np.ones((3, 3), np.uint8)), 3, cv2.INPAINT_TELEA)


def agrandar(rgb, comfy, lado=1024):
    """La vista agrandada con Real-ESRGAN anime (el del motor); sin él, Lanczos."""
    import numpy as np
    from PIL import Image
    alto, ancho = rgb.shape[:2]
    if max(alto, ancho) >= lado:
        return rgb
    modelo = Path(comfy) / "models" / "upscale_models" / ESCALADOR
    if modelo.is_file():
        try:
            import torch
            from spandrel import ModelLoader
            red = ModelLoader(device="cpu").load_from_file(str(modelo)).eval()
            with torch.inference_mode():
                x = torch.from_numpy(rgb.copy()).permute(2, 0, 1)[None].float() / 255
                y = red(x)[0].clamp(0, 1).permute(1, 2, 0).numpy()
            rgb = (y * 255).round().astype(np.uint8)
        except Exception as error:  # noqa: BLE001 — sin el escalador se agranda igual
            print(f"Sin Real-ESRGAN ({error}): la vista se agranda con Lanczos.", flush=True)
    escala = lado / max(rgb.shape[:2])
    return np.asarray(Image.fromarray(rgb).resize((round(rgb.shape[1] * escala), round(rgb.shape[0] * escala)),
                                                  Image.Resampling.LANCZOS))


def vistas(rgb, segmentador, ccip=None, vectores=None, umbral=0.178):
    """Las figuras enteras de una hoja de personaje (frente, espalda, otro traje), cada una sobre blanco y sin las
    líneas de las notas. Con referencias, la primera tiene que ser el personaje y las demás pueden alejarse un poco
    más: de espaldas no se ve la cara."""
    import numpy as np
    import segmentar
    alto = rgb.shape[0]
    # la hoja entera y tres franjas: una vista chica se separa mejor de cerca
    halladas = []
    for y0, y1 in ((0, alto), (0, int(alto * .55)), (int(alto * .28), int(alto * .82)), (int(alto * .45), alto)):
        zona = rgb[y0:y1]
        mascara = segmentador.mascara(zona)
        for f in segmentar.figuras(mascara):
            x0, a, x1, b = f["caja"]
            w, h = x1 - x0, b - a
            if h < VISTA_MINIMA * alto or h < w * 1.05 or a <= 2 or b >= zona.shape[0] - 2 and y1 < alto:
                continue
            caja = (x0, a + y0, x1, b + y0)
            if any(min(caja[2], c[2]) - max(caja[0], c[0]) > 0.5 * min(w, c[2] - c[0])
                   and min(caja[3], c[3]) - max(caja[1], c[1]) > 0.5 * min(h, c[3] - c[1]) for c, _ in halladas):
                continue
            m = np.clip(mascara[a:b, x0:x1, None], 0, 1)
            halladas.append((caja, sin_lineas((zona[a:b, x0:x1] * m + 255 * (1 - m)).astype(np.uint8))))
    if not halladas:
        return []
    mayor = max(c[3] - c[1] for c, _ in halladas)
    figuras = [r for c, r in halladas if c[3] - c[1] >= 0.6 * mayor]
    if ccip is None or vectores is None:
        return figuras
    from PIL import Image
    distancias = ((1 - ccip.vectores([Image.fromarray(r) for r in figuras]) @ vectores.T) / 2).min(axis=1)
    if distancias.min() > umbral:
        return []
    return [r for r, d in zip(figuras, distancias) if d <= OTRA_VISTA]


def ventanas(mascara, caja_cara=None):
    """Cuadrados de detalle sobre la figura: la cabeza con sus adornos y las zonas con más personaje, repartidas."""
    import numpy as np
    ys, xs = np.where(mascara > 0.5)
    if not len(ys):
        return []
    alto, ancho = mascara.shape
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    lado = int(min(max(LADO_DETALLE * (y1 - y0), 96), alto, ancho))
    elegidas = []
    if caja_cara:
        x, y, w = caja_cara
        cabeza = int(min(max(w * 2.7, 96), alto, ancho))
        elegidas.append((max(0, min(ancho - cabeza, x + w // 2 - cabeza // 2)),
                         max(0, min(alto - cabeza, y + w // 2 - int(cabeza * 0.56))), cabeza))
    integral = np.pad((mascara > 0.5).astype(np.int32), ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    paso, candidatas = max(8, lado // 5), []
    for y in range(max(0, y0), max(1, min(alto - lado, y1 - lado) + 1), paso):
        for x in range(max(0, x0), max(1, min(ancho - lado, x1 - lado) + 1), paso):
            parte = (integral[y + lado, x + lado] - integral[y, x + lado] - integral[y + lado, x] + integral[y, x]) / lado ** 2
            if parte >= CUBIERTO:
                candidatas.append((parte, x, y, lado))
    for _, x, y, n in sorted(candidatas, reverse=True):
        if len(elegidas) >= DETALLES:
            break
        if all(abs(x + n / 2 - a - c / 2) > 0.55 * n or abs(y + n / 2 - b - c / 2) > 0.55 * n for a, b, c in elegidas):
            elegidas.append((x, y, n))
    # el calzado y las puntas del pelo quedan abajo con poco cuerpo: el extremo inferior entra siempre
    pies = ys >= y1 - max(1, int(0.12 * (y1 - y0)))
    x = int(np.median(xs[pies])) - lado // 2
    abajo = (max(0, min(ancho - lado, x)), max(0, min(alto - lado, y1 - int(lado * 0.93))), lado)
    if all(abs(abajo[0] - a) > 0.4 * lado or abs(abajo[1] - b) > 0.4 * lado for a, b, _ in elegidas):
        elegidas.append(abajo)
    return elegidas


ENCUADRE = re.compile(r"(^|_)(full_body|standing|wide_shot|cowboy_shot|upper_body|lower_body|portrait|close-up|"
                      r"multiple_views|reference_sheet|from_behind|head_out_of_frame)($|_)")


def recortar_detalles(imagen, rgb, mascara, caja_cara, propias, wd, destino, limpiar):
    """Guarda los recortes de una referencia con su descripción: las etiquetas de la referencia que el etiquetador ve
    en ese recorte. Devuelve los archivos."""
    import numpy as np
    from PIL import Image
    salida, figura = [], rgb
    claves = {limpiar(t): t for t in propias}
    for i, (x, y, lado) in enumerate(ventanas(mascara, caja_cara)):
        recorte = Image.fromarray(figura[y:y + lado, x:x + lado])
        if recorte.width < LADO_GUARDADO:
            recorte = recorte.resize((LADO_GUARDADO, LADO_GUARDADO), Image.Resampling.LANCZOS)
        con_cara = bool(i == 0 and caja_cara)
        visto = wd.probabilidades(np.asarray(recorte)) if wd is not None else None
        etiquetas = []
        if visto is not None:
            for k, p in enumerate(visto):
                nombre = limpiar(wd.nombres[k])
                # lo que la referencia ya nombra entra con poca certeza; algo nuevo, solo si es evidente
                if wd.categorias[k] == 0 and (p >= 0.2 and nombre in claves or p >= 0.75) and not ENCUADRE.search(nombre):
                    etiquetas.append(nombre)
        archivo = destino / f"detalle-{imagen.stem}-{i + 1}.png"
        recorte.save(archivo)
        sujeto = ["1girl" if "1boy" not in claves else "1boy", "solo"]
        encuadre = ["portrait", "close-up"] if con_cara else ["close-up", "head_out_of_frame"]
        archivo.with_suffix(".txt").write_text(", ".join(dict.fromkeys([*sujeto, *encuadre, *etiquetas])), encoding="utf-8")
        salida.append(archivo)
    return salida
