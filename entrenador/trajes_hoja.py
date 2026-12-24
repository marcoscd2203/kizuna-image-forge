"""Las prendas de cada traje alternativo de la hoja de personaje: recorta cada imagen de la sección «Trajes
alternativos» (las cajas que ubicó puente/hoja_personaje.guardar_trajes_hoja con el OCR) y la etiqueta con WD.
Deja en «trajes-hoja.json» las líneas «Nombre: prendas» que la ficha usa como trajes alternativos.

Corre con el Python de ComfyUI, como el resto del entrenador:
    python trajes_hoja.py --carpeta <dataset> --herramientas <datos/herramientas>
Termina con una línea «RESULTADO {json}».
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

UMBRAL = 0.35
MISMO_TRAJE = 0.5     # parte de las prendas en común con la ilustración principal
LADO_MINIMO = 448      # los recortes de la hoja son chicos (~100 × 150 px): se agrandan para el etiquetador
NO_PRENDA = ("holding", "zettai", "print", "trim", "lace", "frills", "buttons", "pocket", "strap", "cleavage", "official_alternate", "alternate_", "clothes_writing")


def prendas(generales, el, tope=14):
    """Las prendas del recorte, de la más segura a la menos: un solo color por prenda («black_bow» y «blue_bow» en el
    mismo moño: queda el más seguro) y sin la genérica si está la precisa («ribbon» con «white_ribbon»)."""
    vistas = sorted(((t, p) for t, p in generales.items() if p >= UMBRAL and el.es_prenda(t)
                     and not t.startswith(NO_PRENDA)), key=lambda x: -x[1])
    elegidas, bases = [], set()
    for t, _ in vistas:
        color = el.color_prenda(t)
        base = t[len(color) + 1:] if color else ""
        if base:
            if base in bases:
                continue
            bases.add(base)
        elegidas.append(t)
    return el.sin_genericas(elegidas)[:tope]


def nombre_final(nombre, etiquetas):
    """El OCR lee «cin blazer» con o sin blazer: el uniforme se nombra por lo que se ve."""
    if nombre.startswith("Uniforme"):
        return "Uniforme" if {"blazer", "jacket", "red_jacket"} & set(etiquetas) else "Uniforme sin blazer"
    return nombre


def etiquetar(carpeta, herramientas):
    from PIL import Image
    import numpy as np
    sys.path.append(str(Path(herramientas) / "lib"))
    import entrenar_lora as el
    import video_dataset as vd
    archivo = Path(carpeta) / "trajes-hoja.json"
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    hoja = Path(carpeta) / "hojas" / datos["hoja"]
    modelos = Path(herramientas) / "modelos"
    etiquetador = vd.Etiquetador(modelos / "wd-vit-tagger-v3.onnx", modelos / "wd-vit-tagger-v3.csv")
    with Image.open(hoja) as imagen:
        imagen = imagen.convert("RGB")
    lineas, usados = [], set()
    for traje in datos["trajes"]:
        recorte = imagen.crop(tuple(traje["caja"]))
        escala = max(1.0, LADO_MINIMO / max(recorte.size))
        recorte = recorte.resize((round(recorte.width * escala), round(recorte.height * escala)), Image.Resampling.LANCZOS)
        generales, _ = etiquetador(np.array(recorte))
        etiquetas = prendas(generales, el)
        traje["prendas"] = etiquetas
        if not etiquetas:
            continue
        nombre = nombre_final(traje["nombre"], etiquetas)
        base, n = nombre, 2
        while nombre in usados:
            nombre, n = f"{base} {n}", n + 1
        usados.add(nombre)
        traje["nombre"] = nombre
        lineas.append(f"{nombre}: {', '.join(etiquetas)}")
    datos["lineas"] = lineas
    archivo.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "trajes": lineas}


def etiquetar_oficiales(carpeta, herramientas):
    """Las ilustraciones de la página oficial (puente/sitio_oficial.py): la primera es el traje principal; las que
    llevan esa misma ropa en otra pose también lo son, y el resto son los alternativos."""
    from PIL import Image
    import numpy as np
    sys.path.append(str(Path(herramientas) / "lib"))
    import entrenar_lora as el
    import video_dataset as vd
    modelos = Path(herramientas) / "modelos"
    etiquetador = vd.Etiquetador(modelos / "wd-vit-tagger-v3.onnx", modelos / "wd-vit-tagger-v3.csv")
    vistas = []
    for archivo in sorted((Path(carpeta) / "trajes-oficiales").glob("*.png")):
        with Image.open(archivo) as imagen:
            generales, _ = etiquetador(np.array(imagen.convert("RGB")))
        vistas.append((archivo.name, prendas(generales, el, 22), [t for t, p in generales.items() if p >= UMBRAL]))
    if not vistas or not vistas[0][1]:
        return {"ok": False, "error": "sin prendas en la ilustración principal"}
    ancla = set(vistas[0][1])
    filas = [{"archivo": n, "prendas": p, "etiquetas": e,
              "principal": i == 0 or len(ancla & set(p)) / max(1, len(ancla | set(p))) >= MISMO_TRAJE}
             for i, (n, p, e) in enumerate(vistas)]
    return {"ok": True, "oficiales": filas}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--carpeta", required=True)
    a.add_argument("--herramientas", required=True)
    a.add_argument("--oficiales", action="store_true")
    o = a.parse_args()
    try:
        resultado = (etiquetar_oficiales if o.oficiales else etiquetar)(o.carpeta, o.herramientas)
    except Exception as error:  # noqa: BLE001
        resultado = {"ok": False, "error": f"{type(error).__name__}: {error}"}
    print("RESULTADO " + json.dumps(resultado, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
