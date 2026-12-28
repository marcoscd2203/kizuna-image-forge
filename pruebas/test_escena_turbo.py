import random

from puente import anima_orden as turbo, escena as sc
from puente.etiquetas import for_model


def final(key, name):
    sujeto = "1girl, solo, adult"
    p, _ = sc.condition_scene(sujeto, "", {key: name}, 37, character_text=sujeto, family="anima", guidance=1)
    return for_model(turbo.cumplir(p, sujeto), "anima").lower()


def test_objetos_del_entorno_no_imponen_acciones():
    for k, n, unwanted in [
        ("pose", "Cabello al viento de perfil", "midair"),
        ("fondo", "Bosque · Mágico con árboles luminosos", "weightless"),
        ("fondo", "Biblioteca antigua", "holding an open book"),
        ("fondo", "Club escolar de deportes", "running stride"),
        ("fondo", "Piscina cubierta", "partially submerged"),
        ("fondo", "Selva · Con ruinas mayas", "both hands gripping"),
        ("efectos", "Burbujas flotantes", "midair"),
    ]:
        assert unwanted not in final(k, n), n
    assert "midair" in final("pose", "Flotando")


def test_acciones_concretas():
    for n, wanted, unwanted in [
        ("Flotando en el agua", "water surface", "midair"),
        ("Arrodillada sobre una rodilla", "one knee down", "both knees"),
        ("Arrodillada sobre la cama", "on bed", "on the ground"),
        ("Estirando una pierna hacia arriba", "standing split", "spinning"),
        ("Estiramiento lateral con un brazo arriba", "one arm", "both arms"),
        ("Tierna · Saludando con las dos manos", "both palms", "one hand raised"),
        ("Escribiendo en una laptop", "typing", "holding pen"),
        ("Escribiendo en un cuaderno", "holding pen", "typing"),
        ("Acostada sobre la cama", "on bed", "on the ground"),
    ]:
        p = final("pose", n)
        assert wanted in p and unwanted not in p, (n,p)


def test_estiramiento_lateral_con_dos_brazos():
    p = final("pose", "Estiramiento lateral con un brazo arriba")
    assert "one arm raised over head" in p and "other arm down at her side" in p and "hand on hip" not in p


def test_lenceria_sin_toallas_ni_sabanas():
    for name in ("En casa · lencería (aleatoria)", "Ropa interior (aleatoria)"):
        options = dict(sc.BASE_OPTIONS["ropa"])
        extra = "Lencería sensual · prueba"
        options[extra] = "lace lingerie"
        pool = sc._pool_grupo(name, options)
        assert extra in pool
        assert not set(pool) & {"Solo sábana", "Toalla en la cintura", "Falda con bragas y bra"}
        for i in range(20):
            assert sc.draw_outfit({"ropa": name}, random.Random(i))["ropa"] in pool
    assert "garter belt" in final("ropa", "Lencería de encaje con ligas")
