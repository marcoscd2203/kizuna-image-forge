import re

import pytest

from puente import refinador as r

ARMADO = "1girl, solo, adult, blonde hair, blue eyes, straw hat, blue skirt, white shirt, smile, beach, "


def refinar(texto, fichas=()):
    limpio = re.sub(r"\(([^():]+):[\d.]+\)", r"\1", r.refine(texto, "anima", list(fichas), web=False)["positivo"])
    return {t.strip().replace("_", " ") for t in limpio.split(",")}


@pytest.mark.parametrize("idea, si, no", [
    ("hacela correr", "running", ""),
    ("que corra bajo la lluvia", "running, rain", ""),
    ("quiero q este sentda en el piso", "sitting, on floor", ""),
    ("mirándome", "looking at viewer", ""),
    ("que mire a la cámara", "looking at viewer", ""),
    ("que la cámara esté más lejos", "wide shot", ""),
    ("que no sonría", "serious", "smile"),
    ("que no lleve guantes ni sombrero", "no gloves, no hat", "gloves, hat"),
    ("no quiero que tenga anteojos", "", "glasses"),
    ("nada de sombreros", "no hat", "hat"),
    ("cambiale el pelo a rosa", "pink hair", ""),
    ("pollera negra a cuadros y campera abierta", "black skirt, plaid skirt, open jacket", ""),
    ("un cielo rosa con nubes", "pink sky", ""),
    ("la cocina de noche", "kitchen, night", "cooking"),
    ("running, blue sky, wind", "running, blue sky, wind", ""),
])
def test_entiende_como_se_habla(idea, si, no):
    salen = refinar(idea)
    assert {t for t in si.split(", ") if t} <= salen, salen
    assert not {t for t in no.split(", ") if t} & salen, salen


@pytest.mark.parametrize("orden, entra, sale", [
    ("sacale el sombrero", "no hat", "straw hat"),
    ("cambiale el pelo a rosa", "pink hair", "blonde hair"),
    ("que tenga los ojos verdes", "green eyes", "blue eyes"),
    ("cambiale la pollera por un pantalón negro", "black pants", "blue skirt"),
    ("ponela en un bosque de noche", "forest", "beach"),
    ("que no sonría", "serious", "smile"),
])
def test_corrige_un_prompt_ya_armado(orden, entra, sale):
    salen = refinar(ARMADO + orden)
    assert entra in salen and sale not in salen, salen
    assert {"1girl", "solo", "adult", "white shirt"} <= salen


def test_una_descripcion_no_borra_lo_escrito():
    assert {"beach", "smile", "forest"} <= refinar(ARMADO + "un bosque al fondo")


def test_sin_gente_con_un_personaje_no_lo_borra():
    ficha = {"id": "a", "nombre": "Hatsune Miku", "prompt": "hatsune miku", "danbooru": "hatsune_miku"}
    assert "no humans" not in refinar("Miku en la playa sin gente", [ficha])
