"""Las poses de «Posando para la foto» sumadas en 1.6.290 nombran solo el cuerpo: conviven con el resto de Escena."""
import random

from puente import escena as e
from puente.anima_orden import cumplir
from puente.etiquetas import for_model

POSES = list(e.CATALOG["pose"][1])
DESDE = POSES.index("Posando para la foto · Mano en el pecho") + 1
NUEVAS = POSES[DESDE:DESDE + 40]
FICHA = "1girl, solo, adult, aqua hair, red blazer, black pants"


def etiquetas(clave, nombre, familia="illustrious"):
    return e.tag_set_of(e.to_danbooru(e.SCENE_OPTIONS[clave][1][nombre], familia))


def final(escena, semilla):
    p, n = e.condition_scene(FICHA, "", escena, semilla, "red blazer, black pants", FICHA, guidance=1,
                             baked_outfit="ropa" in escena)
    return e.tag_set_of(for_model(cumplir(p, FICHA), "anima")), e.tag_set_of(n)


def test_entran_en_el_sorteo_de_pose_y_contexto():
    grupo = e.RANDOM_CHOICES["Posando para la foto (aleatoria)"]
    assert len(set(NUEVAS)) == 40 and set(NUEVAS) <= set(grupo) and len(grupo) >= 153
    assert set(NUEVAS) <= set(e.RANDOM_POOL["pose"]) and set(NUEVAS) <= set(e.SCENE_OPTIONS["contexto"][1])


def test_no_eligen_cara_mirada_ni_objetos():
    for nombre in NUEVAS:
        tags = etiquetas("pose", nombre)
        assert tags and not tags & e.DEFAULT_EXPRESSIONS, nombre
        assert not any(e.GAZE_TAG.match(t) or e.HELD_PROP.search(t) or e.OUTFIT_TAG.search(t) for t in tags), nombre


def test_conviven_con_las_demas_opciones():
    rng = random.Random(290)
    claves = [k for k in ("ropa", "expresion", "camara", "luz", "paleta", "efectos", "clima")]
    for nombre in NUEVAS:
        for semilla in range(4):
            escena = {k: rng.choice(e.RANDOM_POOL[k]) for k in claves}
            sin, _ = final(escena, semilla)
            con, negativo = final({**escena, "pose": nombre}, semilla)
            pedido = set().union(*(etiquetas(k, v, "anima") for k, v in escena.items())) - e.OUTFIT_ACTIONS
            assert etiquetas("pose", nombre) <= con, (nombre, escena)
            assert not (pedido & sin) - con, (nombre, escena, (pedido & sin) - con)
            assert not negativo & etiquetas("pose", nombre), (nombre, escena)
