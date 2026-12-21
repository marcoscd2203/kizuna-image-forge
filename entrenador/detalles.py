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


PANELES_ENTEROS, PANELES_BUSTOS = 6, 6
CARA_MINIMA = 26   # píxeles: una cara más chica no enseña nada ni agrandada


def marcos(rgb, parte_ancho, parte_alto):
    """(horizontales, verticales): máscaras con los bordes rectos que miden al menos esa parte de la lámina."""
    import cv2
    import numpy as np
    alto, ancho = rgb.shape[:2]
    gris = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    salida = []
    for eje, largo in ((0, int(ancho * parte_ancho)), (1, int(alto * parte_alto))):
        borde = np.abs(np.diff(gris, axis=eje, append=gris.take([-1], axis=eje))) > 22
        nucleo = np.ones((1, largo) if eje == 0 else (largo, 1), np.uint8)
        # un píxel de tolerancia: la compresión de la imagen mueve el borde
        borde = cv2.dilate(borde.astype(np.uint8), np.ones((3, 1) if eje == 0 else (1, 3), np.uint8))
        salida.append(cv2.morphologyEx(borde, cv2.MORPH_OPEN, nucleo))
    return salida


def paneles(rgb, segmentador, detector):
    """Las vistas de una lámina con paneles (ficha gráfica con perfil, expresiones, paleta y textos sobre un fondo
    cualquiera), donde «vistas» no encuentra figuras sueltas: cada cara lleva a su figura. Devuelve [(tipo, recorte)],
    «entero» o «busto», sobre blanco: los rótulos y los marcos quedan afuera con el fondo. La ficha de Azuma Yachiho
    (21-12-2026) daba cero vistas y se habría entrenado la lámina entera, con los textos."""
    import numpy as np
    import segmentar
    alto, ancho = rgb.shape[:2]
    caras = []
    # la lámina entera y en cuartos encimados: las caras de las expresiones son chicas
    zonas = [(0, 0, ancho, alto)] + [(x, y, min(ancho, x + int(ancho * .55)), min(alto, y + int(alto * .55)))
                                     for x in (0, int(ancho * .45)) for y in (0, int(alto * .45))]
    for zx, zy, zx1, zy1 in zonas:
        for x, y, w, h in detector.caras(rgb[zy:zy1, zx:zx1]):
            c = (int(x) + zx, int(y) + zy, int(w), int(h))
            if min(c[2:]) >= CARA_MINIMA and not any(abs(c[0] + c[2] / 2 - o[0] - o[2] / 2) < 0.6 * max(c[2], o[2])
                                                     and abs(c[1] + c[3] / 2 - o[1] - o[3] / 2) < 0.6 * max(c[3], o[3])
                                                     for o in caras):
                caras.append(c)

    def figura(caja, cara):
        x0, y0, x1, y1 = caja
        zona = rgb[y0:y1, x0:x1]
        mascara = segmentador.mascara(zona)
        cx, cy = cara[0] + cara[2] / 2 - x0, cara[1] + cara[3] / 2 - y0
        for f in segmentar.figuras(mascara):
            a0, b0, a1, b1 = f["caja"]
            if a0 <= cx <= a1 and b0 <= cy <= b1:
                # la vista de al lado, pegada por el pelo: se corta donde casi no hay figura
                llenas = (mascara[b0:b1, a0:a1] > 0.5).mean(axis=0)
                vacias = np.where(llenas < 0.09)[0] + a0
                a0 = max([int(c) for c in vacias if c < cx - .6 * cara[2]] + [a0])
                a1 = min([int(c) for c in vacias if c > cx + .6 * cara[2]] + [a1])
                m = np.clip(mascara[b0:b1, a0:a1, None], 0, 1)
                return (a1 - a0, b1 - b0), (zona[b0:b1, a0:a1] * m + 255 * (1 - m)).astype(np.uint8)
        return None, None

    # los de los paneles son largos: con el largo de las viñetas de expresiones, el ruedo de la falda y los mechones
    # rectos pasaban por marcos y cortaban la figura
    largos, cortos = marcos(rgb, .15, .13), marcos(rgb, .055, .06)

    def panel(cara, lineas):
        """El recuadro de la cara: hasta el marco más cercano a cada lado."""
        x, y, w, h = cara
        horizontales, verticales = lineas
        filas_ = np.where(horizontales[:, x + w // 4:x + w - w // 4].mean(axis=1) > .9)[0]
        columnas = np.where(verticales[y + h // 4:y + h - h // 4].mean(axis=0) > .9)[0]
        aire = 4
        return (max([c + aire for c in columnas if c < x - .3 * w] + [0]), max([f + aire for f in filas_ if f < y - .1 * h] + [0]),
                min([c - aire for c in columnas if c > x + 1.3 * w] + [ancho]),
                min([f - aire for f in filas_ if f > y + 1.1 * h] + [alto]))

    enteros, bustos = [], []
    for cara in sorted(caras, key=lambda c: -c[2]):
        x, y, w, h = cara
        lado = max(w, h)
        centro = x + w / 2
        px0, py0, px1, py1 = panel(cara, largos)
        # hasta la mitad del camino a la cara de al lado: la figura vecina no entra
        vecinas = [o for o in caras if o is not cara and abs(o[1] - y) < 2.5 * lado]
        izq = max([(o[0] + o[2] / 2 + centro) / 2 for o in vecinas if o[0] < x] + [centro - 3.2 * lado, px0])
        der = min([(o[0] + o[2] / 2 + centro) / 2 for o in vecinas if o[0] > x] + [centro + 3.2 * lado, px1])
        debajo = [o[1] - 0.8 * o[3] for o in caras if o[1] > y + 1.5 * lado and izq < o[0] + o[2] / 2 < der]
        arriba, abajo = max(py0, y - 1.3 * lado), min(debajo + [y + 10 * lado, py1])
        if abajo - arriba > 5.5 * lado and len(enteros) < PANELES_ENTEROS:
            medida, recorte = figura(tuple(map(int, (izq, arriba, der, abajo))), cara)
            if medida and medida[0] >= 1.3 * lado and medida[1] >= 5 * lado and medida[1] > 1.4 * medida[0]:
                enteros.append(("entero", recorte))
                continue
        if len(bustos) < PANELES_BUSTOS:
            cx0, cy0, cx1, cy1 = panel(cara, cortos)
            izq, der, py0, py1 = max(izq, cx0), min(der, cx1), max(py0, cy0), min(py1, cy1)
            medida, recorte = figura(tuple(map(int, (max(izq, centro - 1.6 * lado), max(py0, y - 0.9 * lado),
                                                     min(der, centro + 1.6 * lado), min(py1, y + 2.1 * lado)))), cara)
            if medida and min(medida) >= 1.2 * lado:
                bustos.append(("busto", recorte))
    return enteros + bustos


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
