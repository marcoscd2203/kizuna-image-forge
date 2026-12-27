"""Los trajes alternativos, comparados con su lámina oficial como el traje de siempre.

Hasta la 1.6.262 el entrenador guardaba la lista de prendas de cada traje y nadie miraba si salían: de 39 personajes, 25 tenían trajes
sin color o a medias (26-12-2026). Pedido del usuario: «que los trajes sean también lo más fieles posible a sus diseños originales».

La lámina es la ilustración oficial de la que salió el traje (puente/imagenes_web.outfit_catalog, carpeta «trajes-laminas» del dataset).
El etiquetador WD la mira y completa las prendas y los colores que faltan; después mira la imagen pintada con la LoRA. Lo que está en
la lámina y no en la imagen se pide con más peso, y queda así solo si mejora."""
import json
import re
from pathlib import Path

CARPETA = "trajes-laminas"
# la ficha no los toma (windows/entrenamiento.trajes_del_anime): pintarlos gastaba dos de los seis lugares con Ayumu
FUERA = re.compile(r"bikini|swimsuit|bra$|panties|underwear|lingerie")
NO_ES = re.compile(r"^holding_|_ball$")   # «holding_ball» pasaba por prenda
MAXIMO = 6            # trajes que se pintan: unos 5 segundos cada uno
CLARO = 0.5           # certeza para dar una prenda de la lámina por segura
SUMAR = 0.6           # y para agregarla a la ficha
VISTO = 0.25          # en la imagen pintada ya se sabe qué buscar (como revision.py)
FIEL = 0.7            # parte de las prendas de la lámina que tiene que verse
PESO, REFUERZOS = 1.2, 4
ESCENA = "solo, full_body, standing, front view, simple background, white background"


def _clave(t):
    return re.sub(r"^\(+|(?::[\d.]+)?\)+$", "", t.strip()).strip().lower().replace(" ", "_")


def leer(carpeta):
    """{título: (archivo de la lámina, [etiquetas])} de los trajes que tienen lámina, en el orden de la ficha."""
    carpeta = Path(carpeta)
    try:
        indice = json.loads((carpeta / CARPETA / "indice.json").read_text(encoding="utf-8"))
        lineas = (carpeta / "trajes.txt").read_text(encoding="utf-8-sig").splitlines()
    except (OSError, ValueError):
        return {}
    salida = {}
    for linea in lineas:
        titulo, _, tags = linea.partition(":")
        archivo = carpeta / CARPETA / str(indice.get(titulo.strip()) or "-")
        if archivo.is_file() and tags.strip() and not any(FUERA.search(_clave(t)) for t in tags.split(",")):
            salida[titulo.strip()] = (archivo, [_clave(t) for t in tags.split(",") if t.strip()])
    return dict(list(salida.items())[:MAXIMO])


def completar(tags, lamina, es_prenda, color):
    """Las prendas del traje con lo que la lámina muestra claro y la lista no dice. lamina: {etiqueta: certeza}. Una prenda sin
    color («dress») pasa a su versión con color («black_dress»); la que ya tiene color no recibe otro."""
    tags = list(dict.fromkeys(tags))

    def base(t):
        c = color(t)
        return t[len(c) + 1:] if c and t.startswith(c + "_") else t
    con_color = {base(t) for t in tags if color(t)}
    for t, p in sorted(lamina.items(), key=lambda x: -x[1]):
        if p < SUMAR or t in tags or NO_ES.search(t) or not es_prenda(t):
            continue
        if color(t):
            if base(t) in con_color:
                continue
            con_color.add(base(t))
            tags = [t if x == base(t) else x for x in tags] if base(t) in tags else [*tags, t]
        elif t not in con_color and not any(x.endswith("_" + t) for x in tags):
            tags.append(t)
    return list(dict.fromkeys(tags))


def comparar(lamina, pintada, es_prenda):
    """(parte de las prendas claras de la lámina que se ven en la imagen, las que faltan)."""
    pedidas = [t for t, p in lamina.items() if p >= CLARO and es_prenda(t) and not NO_ES.search(t)]
    if len(pedidas) < 2:
        return None, []
    faltan = sorted((t for t in pedidas if pintada.get(t, 0) < VISTO), key=lambda t: -lamina[t])
    return round(1 - len(faltan) / len(pedidas), 2), faltan


def con_peso(tags, faltan, color=lambda t: ""):
    """Las que faltan, reforzadas; la que no estaba en la lista entra también, salvo que la prenda ya tenga su color: con
    «red_socks» escrito no se suma ni «white_socks» ni «socks» a secas."""
    prendas = {t[len(color(t)) + 1:] for t in tags if color(t)}
    faltan = [t for t in faltan if t in tags or (t[len(color(t)) + 1:] if color(t) else t) not in prendas][:REFUERZOS]
    return [f"({t}:{PESO})" if t in faltan else t for t in tags] + [f"({t}:{PESO})" for t in faltan if t not in tags]


def revisar(trajes, mirar, pintar, es_prenda, color, avisar=print):
    """trajes: {título: (píxeles de la lámina, etiquetas)}; mirar(píxeles) → {etiqueta: certeza}; pintar([(título, etiquetas)]) →
    píxeles de cada uno. Devuelve ({título: {"prendas", "cubre", "faltan", "fiel"}}, {título: píxeles})."""
    laminas = {n: mirar(px) for n, (px, _) in trajes.items()}
    listas = {n: completar(tags, laminas[n], es_prenda, color) for n, (_, tags) in trajes.items()}
    imagenes = dict(zip(listas, pintar(list(listas.items()))))
    medidas = {n: comparar(laminas[n], mirar(imagenes[n]), es_prenda) for n in listas}
    flojos = {n: con_peso(listas[n], faltan, color) for n, (cubre, faltan) in medidas.items() if cubre is not None and cubre < FIEL}
    if flojos:
        avisar(f"Trajes que no salen como en su lámina: {', '.join(flojos)}. Se prueba con más peso en lo que falta.")
        for (nombre, tags), pixeles in zip(flojos.items(), pintar(list(flojos.items()))):
            nueva = comparar(laminas[nombre], mirar(pixeles), es_prenda)
            if nueva[0] is not None and nueva[0] > medidas[nombre][0]:
                medidas[nombre], listas[nombre], imagenes[nombre] = nueva, tags, pixeles
    salida = {n: {"prendas": listas[n], "cubre": cubre, "faltan": faltan, "fiel": None if cubre is None else cubre >= FIEL}
              for n, (cubre, faltan) in medidas.items()}
    for n, m in salida.items():
        if m["cubre"] is not None:
            avisar(f"Traje «{n}»: {m['cubre']:.0%} de lo que muestra su lámina" + (f"; falta {', '.join(m['faltan'][:5])}." if m["faltan"] else "."))
    return salida, imagenes
