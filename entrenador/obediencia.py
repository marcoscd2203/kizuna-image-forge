"""Hasta qué fuerza una LoRA deja cambiarle el diseño al personaje.

La calibración elegía 1,00 para Laila porque el uniforme de otra escuela salía bien, pero a esa fuerza «con un vestido
rojo», «con el pelo azul» y «con una campera de cuero» dibujaban a la Laila de siempre (visto el 23-12-2026). Acá se
pide otro vestido y otro color de pelo, el etiquetador WD mira si aparecieron, y la fuerza más alta que respeta cada uno
queda escrita en el archivo de la LoRA (metadata «kif_fuerza_ropa» y «kif_fuerza_diseno»). El generador la usa solo cuando se pide un cambio; el diseño propio
sigue con la fuerza de la ficha.
"""
import json
import os
import re
import shutil
from pathlib import Path

CLAVES = {"ropa": "kif_fuerza_ropa", "diseno": "kif_fuerza_diseno"}
VIEJA = "kif_fuerza_cambios"   # la primera medida mezclaba ropa y pelo
FUERZAS = (1.0, 0.85, 0.7, 0.6, 0.5, 0.4)
MAS_BAJAS = (0.3, 0.16)   # solo para la ropa: con el traje muy pegado (las Miku de evento) recién ahí se va
RESTO = 0.35     # confianza para dar por dibujada una prenda del traje propio que no se pidió
# Prendas que se reconocen solas y se ven en el encuadre de la prueba. No bastaba con ver el vestido pedido: el moño del
# uniforme de Alisa, la capa de Magical Mirai y la gorra de Senbonzakura seguían puestos encima (26-12-2026).
PROPIA = re.compile(r"(?:^|_)(?:bow|bowtie|necktie|neckerchief|ribbon|ascot|scarf|cape|capelet|cloak|jacket|blazer|coat|vest|"
                    r"cardigan|sweater|hoodie|apron|corset|armor|kimono|obi|sailor_collar|hat|cap|beret|headdress|gloves|"
                    r"epaulettes|harness|haori|hakama|serafuku|school_uniform)$")
VISTO = 0.25     # confianza del etiquetador para dar el cambio por dibujado (bien: de 0,30 para arriba; mal: 0,00-0,11)
NADA = 0.1       # con la fuerza más baja por debajo de esto, el cambio no aparece con ninguna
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
    # se exige el color: «dress» solo daba por bueno el traje de siempre teñido (Hoshimachi Suisei a 1,00)
    vestido = next((c for c in ("red", "blue", "green") if c not in texto_ropa), "red")
    pelo = next((c for c in COLORES if not any(p in texto_pelo for p in PARECIDOS[c])), "green")
    sin_color = [t for t in rasgos if not re.fullmatch(r"(?:[a-z-]+_)*(?:black|white|blonde|brown|red|blue|green|pink|purple|orange|"
                                                       r"grey|gray|silver|aqua|yellow|multicolored|two-tone|gradient|streaked)_hair",
                                                       _clave(t))]
    out = [("ropa", [*rasgos, f"({vestido}_dress:{PESO})", *ENCUADRE, "(street:1.1)", "(outdoors:1.1)"],
            [{f"{vestido}_dress"}], [t for t in dict.fromkeys(map(_clave, ropa)) if PROPIA.search(t) and "hair" not in t])]
    if len(sin_color) < len(rasgos):   # sin color de pelo en la ficha no hay nada que cambiar
        out.append(("diseno", [*sin_color, f"({pelo}_hair:{PESO})", *ropa, *ENCUADRE], [{f"{pelo}_hair"}]))
    return out


def cumple(wd, pixeles, grupos):
    """¿El etiquetador ve lo pedido? Devuelve (sí/no, la confianza más baja de los grupos)."""
    probs = wd.probabilidades(pixeles)
    indice = {n: i for i, n in enumerate(wd.nombres)}
    vistos = [max((float(probs[indice[t]]) for t in g if t in indice), default=0.0) for g in grupos]
    peor = min(vistos, default=1.0)
    return peor >= VISTO, peor


def restos(wd, pixeles, prohibidas):
    """Las prendas del traje propio que siguen dibujadas aunque se pidió otra ropa."""
    probs = wd.probabilidades(pixeles)
    indice = {n: i for i, n in enumerate(wd.nombres)}
    return [t for t in prohibidas if t in indice and float(probs[indice[t]]) >= RESTO]


def medir(pintar, wd, lista, elegida, avisar=print):
    """{"ropa": fuerza, "diseno": fuerza}: la más alta, desde la de la ficha para abajo, con la que se ve cada cambio. 0 si
    no se ve con ninguna: ahí bajar solo quitaría parecido y el generador sigue con su tope general. Van por separado
    porque casi todas las LoRA dejan cambiar la ropa y pocas el pelo. pintar(fuerza, i) da los píxeles de la prueba i.
    La ropa cuenta como cambiada cuando además no quedan prendas del traje propio; si con ninguna fuerza se van del todo,
    vale la que deja menos.
    Después de la más alta se mira la más baja: si ahí tampoco cambia nada, las del medio sobran (Usada Pekora, 26-12-2026:
    14 imágenes y casi un minuto para quedar en «ropa 1,00, pelo con ninguna»). Si cambia, sigue el recorrido entero."""
    serie = [round(elegida, 2), *(f for f in FUERZAS + MAS_BAJAS if f < elegida - 0.04)]
    medidas, faltan, con_restos, hechas = {}, dict(enumerate(lista)), {}, {}

    def ver(fuerza, i):
        """(se ve el cambio, con qué confianza, prendas propias que siguen), pintando cada caso una sola vez."""
        if (fuerza, i) not in hechas:
            pixeles, propias = pintar(fuerza, i), lista[i][3] if len(lista[i]) > 3 else []
            ok, visto = cumple(wd, pixeles, lista[i][2])
            hechas[fuerza, i] = ok, visto, restos(wd, pixeles, propias) if ok and propias else []
        return hechas[fuerza, i]

    altas = [ver(serie[0], i) for i in range(len(lista))]
    for i, (ok, visto, quedan) in enumerate(altas):
        if ok and not quedan:
            continue
        piso = serie[-1] if ok else [f for f in serie if f not in MAS_BAJAS or f == serie[0]][-1]
        if piso == serie[0]:
            continue
        ok_piso, visto_piso, quedan_piso = ver(piso, i)
        if not ok and max(visto, visto_piso) < NADA:
            avisar(f"  Ni a {serie[0]:.2f} ni a {piso:.2f} se ve el cambio de {lista[i][0]}: no se prueban las del medio.")
            del faltan[i]
            medidas[lista[i][0]] = 0.0
        elif ok and ok_piso and set(quedan) <= set(quedan_piso):
            avisar(f"  A {serie[0]:.2f} y a {piso:.2f} se ve el cambio de {lista[i][0]}, pero sigue {', '.join(quedan)}: "
                   "no se prueban las del medio.")
            del faltan[i]
            medidas[lista[i][0]] = serie[0]
    for fuerza in serie:   # las dos pruebas de una fuerza van juntas: la LoRA se aplica una sola vez
        for i, prueba in list(faltan.items()):
            if fuerza in MAS_BAJAS and i not in con_restos:
                continue   # el cambio no se vio con ninguna: bajar más solo quita parecido
            ok, visto, quedan = ver(fuerza, i)
            if quedan:
                avisar(f"  A {fuerza:.2f} se ve el cambio de {prueba[0]}, pero sigue {', '.join(quedan)}.")
                if i not in con_restos or len(quedan) < con_restos[i][0]:
                    con_restos[i] = (len(quedan), fuerza)
            elif ok:
                medidas[prueba[0]] = fuerza
                del faltan[i]
            else:
                avisar(f"  A {fuerza:.2f} tapa el cambio de {prueba[0]} (visto al {visto:.0%}).")
    return {**medidas, **{prueba[0]: con_restos[i][1] if i in con_restos else 0.0 for i, prueba in faltan.items()}}


def en_palabras(medidas):
    return ", ".join(f"{n.replace('diseno', 'pelo')} {f:.2f}" if f else f"{n.replace('diseno', 'pelo')} con ninguna"
                     for n, f in medidas.items())


def _cabecera(archivo):
    with open(archivo, "rb") as f:
        largo = int.from_bytes(f.read(8), "little")
        if not 2 <= largo < 100_000_000:
            raise ValueError("no es un safetensors")
        return largo, json.loads(f.read(largo))


def leer(archivo):
    """Las medidas guardadas, o {} si no se midió."""
    try:
        datos = _cabecera(archivo)[1].get("__metadata__") or {}
        return {n: float(datos[c]) for n, c in CLAVES.items() if c in datos}
    except (OSError, ValueError, TypeError):
        return {}


def guardar(archivo, medidas):
    """Escribe las medidas en la cabecera sin tocar los pesos: los tensores se copian tal cual y se comprueba el tamaño."""
    archivo = Path(archivo)
    largo, cabeza = _cabecera(archivo)
    datos = {k: v for k, v in (cabeza.get("__metadata__") or {}).items() if k != VIEJA and k not in CLAVES.values()}
    cabeza["__metadata__"] = {**datos, **{CLAVES[n]: f"{f:.2f}" for n, f in medidas.items()}}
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
