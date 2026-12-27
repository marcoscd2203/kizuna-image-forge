import random

import pytest

from puente import escena as e

GRUPOS = {"Bosque (aleatorio)": (69, {"forest", "bamboo_forest", "jungle", "wisteria", "willow", "tree", "cherry_blossoms"}),
          "Selva (aleatorio)": (26, {"jungle"}), "Playa (aleatorio)": (51, {"beach", "ocean", "shore", "seashell"})}


@pytest.mark.parametrize("grupo", GRUPOS)
def test_sortea_todos_los_suyos(grupo):
    lugares = set(e.RANDOM_CHOICES[grupo])
    assert len(lugares) == GRUPOS[grupo][0] and not lugares & e.RANDOM_CHOICES.keys()
    assert {e.resolve_random({"fondo": grupo}, random.Random(i))["fondo"] for i in range(1500)} == lugares


@pytest.mark.parametrize("grupo", GRUPOS)
def test_exteriores_y_con_su_etiqueta_en_los_dos_modelos(grupo):
    for nombre in e.RANDOM_CHOICES[grupo]:
        assert not e.indoor_scene({"fondo": nombre}), nombre
        for familia in ("anima", "checkpoint"):
            tags = {e.to_tag(t) for t in e.split(e.condition_scene("1girl, solo", "", {"fondo": nombre}, 3, family=familia)[0])}
            assert tags & GRUPOS[grupo][1], (nombre, tags)


def test_el_aleatorio_va_al_principio_de_su_lista():
    nombres = list(e.SCENE_OPTIONS["fondo"][1])
    for lugar in ("Bosque", "Playa"):
        assert nombres.index(f"{lugar} (aleatorio)") == nombres.index(lugar) + 1
