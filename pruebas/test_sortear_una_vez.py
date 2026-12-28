"""«Sortear una vez» (PC y APK): una opción concreta por categoría, sin otro sorteo adentro ni nada explícito."""
import random

from puente import escena as e


def test_sortea_opciones_concretas():
    for semilla in range(400):
        opciones = e.shuffle_once(random.Random(semilla))
        assert e.valid_scene(opciones)
        assert set(opciones) == set(e.SCENE_OPTIONS)
        for clave, nombre in opciones.items():
            assert nombre not in (e.RANDOM_ANY, e.CUSTOM_OUTFIT, e.CANDID, e.ROUTINE, *e.VARIANTS, *e.RANDOM_CHOICES), nombre
            assert not e.EXPLICIT.search(e.SCENE_OPTIONS[clave][1][nombre].lower()), nombre


def test_lo_explicito_no_entra_en_ningun_sorteo():
    for clave, nombres in e.RANDOM_POOL.items():
        assert not [n for n in nombres if "masturb" in f"{n} {e.SCENE_OPTIONS[clave][1][n]}".lower()], clave


def test_camara_que_no_es_texto():
    assert e.moved_camera({"camara": ["x"]}) == {"camara": ["x"]}
