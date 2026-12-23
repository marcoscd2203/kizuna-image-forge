"""Hasta qué fuerza una LoRA deja cambiarle el diseño al personaje.

La calibración elegía 1,00 para Laila porque el uniforme de otra escuela salía bien, pero a esa fuerza «con un vestido
rojo», «con el pelo azul» y «con una campera de cuero» dibujaban a la Laila de siempre (visto el 23-12-2026). Acá se
piden esos tres cambios, el etiquetador WD mira si aparecieron, y la fuerza más alta que los respeta queda escrita en el
archivo de la LoRA (metadata «kif_fuerza_cambios»). El generador la usa solo cuando se pide un cambio; el diseño propio
sigue con la fuerza de la ficha.
"""
import json
import os
import re
import shutil
from pathlib import Path

CLAVE = "kif_fuerza_cambios"
FUERZAS = (1.0, 0.85, 0.7, 0.6, 0.5, 0.4)
VISTO = 0.35     # confianza del etiquetador para dar el cambio por dibujado
PESO = 1.4       # el mismo que pone el generador (puente/a_mano.PESO)
COLORES = ("pink", "blonde", "green", "red")   # el azul no: sale casi negro y el etiquetador duda
ENCUADRE = ["cowboy_shot", "standing"]            # de cerca no se ve si es un vestido o una camisa
PARECIDOS = {"blue": ("blue", "aqua", "purple"), "red": ("red", "orange", "pink", "brown"), "green": ("green", "aqua"),
             "pink": ("pink", "red", "purple"), "blonde": ("blonde", "yellow", "orange", "light_brown")}


def _clave(t):
    return re.sub(r"^\(+|(?::[\d.]+)?\)+$", "", t.strip()).strip().lower().replace(" ", "_")


def pruebas(rasgos, ropa):
    """[(nombre, etiquetas del personaje para el prompt, grupos: de cada uno tiene que verse al menos una etiqueta)]."""
    claves = [_clave(t) for t in [*rasgos, *ropa]]
    texto_pelo = " ".join(t for t in claves if t.endswith("_hair"))
    texto_ropa = " ".join(map(_clave, ropa))
    vestido = next((c for c in ("red", "blue", "green") if c not in texto_ropa), "red")
    pelo = next((c for c in COLORES if not any(p in texto_pelo for p in PARECIDOS[c])), "green")
    sin_color = [t for t in rasgos if not re.fullmatch(r"(?:[a-z-]+_)*(?:black|white|blonde|brown|red|blue|green|pink|purple|orange|"
                                                       r"grey|gray|silver|aqua|yellow|multicolored|two-tone|gradient|streaked)_hair",
                                                       _clave(t))]
    out = [("vestido", [*rasgos, f"({vestido}_dress:{PESO})", *ENCUADRE, "(street:1.1)", "(outdoors:1.1)"],
            [{f"{vestido}_dress"} if "dress" in texto_ropa else {f"{vestido}_dress", "dress"}])]
    if len(sin_color) < len(rasgos):   # sin color de pelo en la ficha no hay nada que cambiar
        out.append(("pelo", [*sin_color, f"({pelo}_hair:{PESO})", *ropa, *ENCUADRE], [{f"{pelo}_hair"}]))
    if not re.search(r"jacket|coat|blazer|hoodie|cardigan|cape|cloak", texto_ropa):
        out.append(("campera", [*rasgos, f"(leather_jacket:{PESO})", *ropa, *ENCUADRE], [{"leather_jacket", "jacket", "open_jacket"}]))
    return out


def cumple(wd, pixeles, grupos):
    """¿El etiquetador ve lo pedido? Devuelve (sí/no, la confianza más baja de los grupos)."""
    probs = wd.probabilidades(pixeles)
    indice = {n: i for i, n in enumerate(wd.nombres)}
    vistos = [max((float(probs[indice[t]]) for t in g if t in indice), default=0.0) for g in grupos]
    peor = min(vistos, default=1.0)
    return peor >= VISTO, peor


def medir(pintar, wd, lista, elegida, avisar=print):
    """La fuerza más alta, desde la de la ficha para abajo, con la que se ven todos los cambios. pintar(fuerza, i) da los
    píxeles de la prueba i. Si ninguna los respeta todos, la que más respetó. Corta al primer cambio que falla."""
    serie = [round(elegida, 2), *(f for f in FUERZAS if f < elegida - 0.04)]
    mejor, orden = (-1, serie[-1]), list(range(len(lista)))
    for fuerza in serie:
        bien = 0
        for i in list(orden):
            ok, visto = cumple(wd, pintar(fuerza, i), lista[i][2])
            if not ok:
                avisar(f"  A {fuerza:.2f} tapa el cambio de {lista[i][0]} (visto al {visto:.0%}).")
                orden.remove(i)   # la que falló va primero: a la próxima fuerza se descarta antes
                orden.insert(0, i)
                break
            bien += 1
        if bien == len(lista):
            return fuerza
        if bien > mejor[0]:
            mejor = (bien, fuerza)
    return serie[-1]


def _cabecera(archivo):
    with open(archivo, "rb") as f:
        largo = int.from_bytes(f.read(8), "little")
        if not 2 <= largo < 100_000_000:
            raise ValueError("no es un safetensors")
        return largo, json.loads(f.read(largo))


def leer(archivo):
    try:
        return float(_cabecera(archivo)[1].get("__metadata__", {}).get(CLAVE) or 0) or None
    except (OSError, ValueError, TypeError):
        return None


def guardar(archivo, valor):
    """Escribe la medida en la cabecera sin tocar los pesos: los tensores se copian tal cual y se comprueba el tamaño."""
    archivo = Path(archivo)
    largo, cabeza = _cabecera(archivo)
    cabeza["__metadata__"] = {**(cabeza.get("__metadata__") or {}), CLAVE: f"{valor:.2f}"}
    nueva = json.dumps(cabeza, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    nueva += b" " * (-len(nueva) % 8)
    temporal = archivo.with_suffix(".medida.tmp")
    try:
        with open(archivo, "rb") as de, open(temporal, "wb") as a:
            de.seek(8 + largo)
            a.write(len(nueva).to_bytes(8, "little") + nueva)
            shutil.copyfileobj(de, a, 1 << 22)
        if temporal.stat().st_size - len(nueva) != archivo.stat().st_size - largo:
            raise OSError("copia incompleta")
        os.replace(temporal, archivo)
    finally:
        temporal.unlink(missing_ok=True)
