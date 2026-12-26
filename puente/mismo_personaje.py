"""¿Las imágenes juntadas para reentrenar son del personaje de la ficha, o de otro que se llama igual?

Yuki (Animates), 26-12-2026: rubia, de trenza y ojos celestes. Sin serie ni etiqueta de Danbooru, la búsqueda juntó a un chico de
pelo gris que también se llama Yuki, y el reentreno le cambió la LoRA y la ficha. Solo se mira lo que no cambia con la ropa ni la
escena: el color del pelo y si es chica o chico. Los colores vecinos (un rubio que el etiquetador ve castaño) no cuentan."""
import re

VECINOS = [("blonde", "brown", "orange", "yellow", "white"), ("brown", "black", "red", "orange"), ("grey", "white", "silver", "blue", "purple", "black"),
           ("pink", "red", "purple", "orange", "white"), ("aqua", "blue", "green"), ("black", "blue", "purple", "green"),
           ("blue", "purple"), ("green", "yellow")]
PELO = re.compile(r"^(?:(?:light|dark|pale|deep|platinum)_)?(blonde|brown|orange|yellow|white|black|red|grey|gray|silver|blue|purple|pink|aqua|green)_"
                  r"(?:inner_)?hair$")


def _clave(etiqueta):
    return re.sub(r":[\d.]+$", "", etiqueta.strip().strip("()")).strip().lower().replace(" ", "_")


def _etiquetas(texto):
    return {_clave(t) for t in str(texto or "").replace("\n", ",").split(",") if t.strip()}


def _pelo(etiquetas):
    return {m.group(1).replace("gray", "grey") for t in etiquetas if (m := PELO.match(t))}


def _cerca(uno, otro):
    # el primero de cada grupo es vecino de los demás; dos vecinos suyos no lo son entre sí
    return uno == otro or any((g[0] == uno and otro in g) or (g[0] == otro and uno in g) for g in VECINOS)


def es_otro(ficha, texto):
    """True si la imagen contradice a la ficha, False si no, None si no dice nada de su pelo ni de si es chica o chico."""
    suyas, vistas = _etiquetas(ficha), _etiquetas(texto)
    chica, chico = "1girl" in vistas, bool({"1boy", "male_focus"} & vistas)
    if "1girl" in suyas and chico and not chica or "1boy" in suyas and chica and not chico:
        return True
    pelo, visto = _pelo(suyas), _pelo(vistas)
    if not pelo or not visto:
        return None
    return not any(_cerca(a, b) for a in pelo for b in visto)


def ajenas(ficha, textos, segura=False):
    """Los nombres de las imágenes que son de otro. segura: se buscó por su etiqueta de Danbooru, así que son del personaje; si
    entonces la mayoría contradice a la ficha, la equivocada es la ficha y no se aparta nada."""
    votos = {nombre: es_otro(ficha, texto) for nombre, texto in textos.items()}
    otras = [n for n, v in votos.items() if v]
    dichas = sum(v is not None for v in votos.values())
    return [] if segura and len(otras) * 2 > dichas else otras


def busqueda(ficha):
    """Los rasgos de la ficha para afinar la búsqueda cuando el nombre no alcanza: «blonde hair side braid»."""
    pelo = [t for t in map(_clave, str(ficha or "").split(",")) if PELO.match(t)][:1]
    peinado = [t for t in map(_clave, str(ficha or "").split(",")) if re.search(r"braid|twintails|ponytail|_bun$|bob_cut|drill", t)][:1]
    return " ".join(pelo + peinado).replace("_", " ")
