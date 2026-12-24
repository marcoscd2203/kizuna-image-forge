"""La revisión que se hacía a mano después de entrenar: el personaje con otra ropa, y la ficha corregida con lo que se ve.

Con el traje propio casi cualquier LoRA sale bien; lo que falla aparece al cambiarlo (un adorno del pelo, las orejas o un
peinado que se pierden). Se pintan tres conjuntos que no son suyos, el etiquetador WD mira si siguen sus rasgos y lo que
falta en la mayoría se pide con más peso. El refuerzo queda en la ficha solo si al volver a pintar mejora de verdad.
Pedido del 23-12-2026: «que el entrenador use los mismos métodos que usás vos para crear LoRA y ficha».
"""
import re

ESCENAS = (
    ("militar", "(military_uniform:1.3), (olive_jacket:1.2), epaulettes, necktie, (olive_skirt:1.2), miniskirt, black_pantyhose, "
                "solo, full_body, standing, straight-on, front view, hallway, indoors"),
    ("casual-1", "(casual:1.2), (sweater_vest:1.3), white_shirt, long_sleeves, (plaid_skirt:1.2), miniskirt, kneehighs, "
                 "solo, full_body, standing, straight-on, front view, street, day"),
    ("casual-2", "(casual:1.2), (polo_shirt:1.3), (denim_skirt:1.2), miniskirt, sneakers, solo, full_body, standing, straight-on, front view, park, day"),
)
VISTO = 0.25        # confianza desde la que el etiquetador da un rasgo por dibujado (la de obediencia.py)
PESO = 1.2
MAXIMO = 3          # más rasgos con peso a la vez se pelean entre ellos
# Lo que se reconoce de cuerpo entero. El busto y los ojos tienen su propio control; «hair_between_eyes» y parecidos
# son tan chicos a esa distancia que el etiquetador no los ve aunque estén.
DISTINTIVO = re.compile(r"(^|_)(ears|tail|horns|wings|halo|twintails|ponytail|braids?|bun|double_bun|ahoge|hairband|"
                        r"hair_ornament|hair_flower|hair_bow|hair_ribbon|drill_hair|two_side_up|one_side_up|"
                        r"streaked_hair|gradient_hair|multicolored_hair|two-tone_hair)$|"
                        r"^(black|white|grey|blonde|brown|red|blue|green|pink|purple|orange|aqua)_hair$")


def _clave(t):
    return re.sub(r"^\(+|(?::[\d.]+)?\)+$", "", t.strip()).strip().lower().replace(" ", "_")


def distintivos(rasgos, nombres):
    """Los rasgos que se pueden comprobar: distintivos, conocidos por el etiquetador y todavía sin peso."""
    return [t for t in rasgos if "(" not in t and DISTINTIVO.search(_clave(t)) and _clave(t) in nombres]


def con_peso(rasgos, refuerzo):
    refuerzo = set(refuerzo)
    return [f"({t}:{PESO})" if "(" not in t and _clave(t) in refuerzo else t for t in rasgos]


def sin_peso(rasgos, refuerzo):
    refuerzo = set(refuerzo)
    return [_clave(t) if _clave(t) in refuerzo and t.endswith(f":{PESO})") else t for t in rasgos]


def revisar(pintar, wd, rasgos, avisar=print):
    """([(nombre, píxeles)], [claves a reforzar]). pintar(rasgos, i) da la imagen de la escena i con esos rasgos."""
    indice = {n: i for i, n in enumerate(wd.nombres)}
    mirar = [_clave(t) for t in distintivos(rasgos, indice)]

    def vistos(imagenes):
        tabla = [wd.probabilidades(im) for im in imagenes]
        return {t: sum(float(p[indice[t]]) >= VISTO for p in tabla) for t in mirar}

    primeras = [pintar(rasgos, i) for i in range(len(ESCENAS))]
    nombres = [n for n, _ in ESCENAS]
    antes = vistos(primeras)
    faltan = sorted((t for t in mirar if antes[t] * 2 < len(ESCENAS)), key=lambda t: antes[t])[:MAXIMO]
    if not faltan:
        avisar(f"Con otra ropa conserva sus {len(mirar)} rasgos distintivos.")
        return list(zip(nombres, primeras)), []
    avisar(f"Con otra ropa pierde {', '.join(faltan)}: se prueba con más peso.")
    segundas = [pintar(con_peso(rasgos, faltan), i) for i in range(len(ESCENAS))]
    despues = vistos(segundas)
    mejora = [t for t in faltan if despues[t] > antes[t]]
    if not mejora or sum(despues.values()) <= sum(antes.values()):
        avisar("El refuerzo no lo mejora: la ficha queda como estaba.")
        return list(zip(nombres, primeras)), []
    avisar(f"Reforzado en la ficha: {', '.join(faltan)}.")
    return list(zip(nombres, segundas)), faltan   # todos los que se probaron juntos: es la ficha que se vio
