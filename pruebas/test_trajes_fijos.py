"""Los trajes de «Agregar un traje» quedan fijos en Vestimenta y le hacen caso a Escena como los del catálogo."""
import json
import random

import pytest

from puente import anima_orden
from puente import escena as e
from puente.etiquetas import for_model

FALDA = "white shirt, white skirt, miniskirt, wrist ribbon, bracelet, frills"


@pytest.fixture
def datos(tmp_path):
    antes = e.CUSTOM_STATE["path"]
    (tmp_path / "escena_personal.json").write_text(json.dumps(
        {"ropa": {"Conjunto con falda": FALDA}, "pose": {"Mi pose": "sitting on a bench"}}), encoding="utf-8")
    e.use_custom_file(tmp_path / "escena_personal.json")
    yield tmp_path
    if antes:
        e.use_custom_file(antes)
    else:
        e._set_added({})
        e._apply_custom({})
        e.CUSTOM_STATE["path"] = None


def leer(datos, nombre):
    return json.loads((datos / nombre).read_text(encoding="utf-8"))


def test_los_que_ya_estaban_pasan_a_fijos_una_vez(datos):
    assert leer(datos, e.ADDED_FILE) == {"Conjunto con falda": FALDA}
    assert leer(datos, "escena_personal.json") == {"pose": {"Mi pose": "sitting on a bench"}}
    assert e.option_kind("ropa", "Conjunto con falda") == "" and e.option_kind("pose", "Mi pose") == "agregada"
    assert "ropa" not in e.custom_summary()
    e.save_option("ropa", "Escrita por mí", "red dress")
    e.use_custom_file(datos / "escena_personal.json")   # al reabrir, lo escrito en Escena sigue siendo propio
    assert e.option_kind("ropa", "Escrita por mí") == "agregada"
    assert "Conjunto con falda" in e.RANDOM_POOL["ropa"]


def test_editar_eliminar_y_restaurar(datos):
    e.save_outfit("Conjunto con falda", FALDA + ", sandals")
    e.save_option("ropa", "Conjunto blanco", FALDA, "Conjunto con falda")
    assert leer(datos, e.ADDED_FILE) == {"Conjunto blanco": FALDA} and not e.option_kind("ropa", "Conjunto blanco")
    e.delete_option("ropa", "Conjunto blanco")
    assert "Conjunto blanco" not in e.SCENE_OPTIONS["ropa"][1]
    e.restore_options("ropa")
    assert e.SCENE_OPTIONS["ropa"][1]["Conjunto blanco"] == FALDA
    with pytest.raises(ValueError):
        e.save_outfit("Bailarina flamenca", FALDA)


def test_archivo_ilegible_no_los_pierde(datos):
    (datos / e.ADDED_FILE).write_text("{cortado", encoding="utf-8")
    e.refresh_custom()
    assert e.SCENE_OPTIONS["ropa"][1]["Conjunto con falda"] == FALDA


def test_hacen_caso_a_escena(datos):
    """Las diez categorías a la vez: el traje agregado conserva todo lo que conserva el mismo traje del catálogo."""
    original = "red blazer, blue bow, black skirt, pleated skirt, black thighhighs, brown loafers"
    ficha = "1girl, solo, adult, aqua hair, twintails, aqua eyes, " + original
    rng = random.Random(285)

    def final(choices):
        p, n = e.condition_scene(ficha, "", choices, 7, original, ficha, guidance=1, baked_outfit="ropa" in choices)
        return e.tag_set_of(for_model(anima_orden.cumplir(p, ficha), "anima")), e.tag_set_of(n)
    for _ in range(60):
        escena = {k: rng.choice(e.RANDOM_POOL[k]) for k in e.SCENE_OPTIONS if k != "ropa"}
        pedido = set().union(*(e.tag_set_of(e.to_danbooru(e.SCENE_OPTIONS[k][1][v])) for k, v in escena.items()))
        con, negativo = final({**escena, "ropa": "Conjunto con falda"})
        sin, _ = final(escena)
        assert not (pedido & sin) - con - {"soles", "barefoot"}, escena
        assert not negativo & (e.tag_set_of(FALDA) | pedido & con), escena
        assert "white_skirt" in con and not con & {"red_blazer", "blue_bow", "brown_loafers"}, escena


def test_traje_de_ficha_y_vestimenta_con_toda_escena(datos):
    original = "red blazer, blue bow, black skirt, brown loafers"
    ficha = "1girl, solo, adult, aqua hair, twintails, aqua eyes, " + original
    prendas = "green jacket, white shirt, blue pants, short hair"
    e.save_outfit("Paseo verde", prendas)
    entrada = {"positivo": ficha, "ropa": original, "trajes": "Paseo verde: " + prendas}

    def resolver(ropa):
        return e.resolve_alternate({"ropa": ropa}, [entrada], random.Random(7))

    fijo = resolver("Paseo verde")
    alternativo = resolver(e.ALTERNATE_OUTFITS[0])
    assert e.otra_chaqueta(fijo, original) and e.otra_chaqueta(alternativo, original)
    assert resolver(e.ALTERNATE_RANDOM) == alternativo

    def final(opciones):
        p, n = e.condition_scene(ficha, "", opciones, 7, original, ficha, guidance=1, baked_outfit=True)
        return e.tag_set_of(for_model(anima_orden.cumplir(p, ficha), "anima")), e.tag_set_of(n)

    for categoria, (_, opciones) in e.SCENE_OPTIONS.items():
        if categoria == "ropa":
            continue
        for valor in opciones:
            escena = {categoria: valor}
            p, n = final({**fijo, **escena})
            assert (p, n) == final({**alternativo, **escena}), escena
            assert {"green_jacket", "blue_pants", "short_hair"} <= p, escena
            assert not {"red_blazer", "brown_loafers", "twintails"} & p, escena
