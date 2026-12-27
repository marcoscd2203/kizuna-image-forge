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


def _pos(idea, **mas):
    return r.refine(idea, "anima", [], web=False, **mas)["positivo"]


def test_diminutivos():
    assert "yellow dress" in _pos("con un vestidito amarillo") and "hair flower" in _pos("con una florcita en el pelo")
    assert "candle" in _pos("con velitas") and "hoodie" in _pos("con un buzo, chiquita")


def test_los_nexos_no_cortan():
    pos = _pos("parada arriba de una roca al lado de una fuente")
    assert "rock" in pos and "fountain" in pos and "standing" in pos


def test_la_orden_encuentra_la_frase_entera():
    assert "looking back" in _pos("que mire por encima del hombro") and "covering face" in _pos("que se tape la cara de la vergüenza")


def test_color_de_unas():
    assert "red nails" in _pos("con las uñas pintadas de rojo") and "black nails" in _pos("uñas negras")


def test_a_anima_le_llega_la_frase_entera(monkeypatch):
    pedidas = []

    def falso(texto):
        pedidas.append(texto)
        return "that she is juggling with tears in my eyes" if "sentada" in texto or len(texto.split()) > 2 else "juggling"
    monkeypatch.setattr(r, "translate", falso)
    monkeypatch.setattr(r, "phrase_tags", lambda *_: [])
    monkeypatch.setattr(r, "_web_design", lambda *_: None)
    pos = r.refine("sentada haciendo malabares", "anima", [])["positivo"]
    assert "sitting" in pos and "in her eyes." in pos and any("sentada" in p for p in pedidas), (pos, pedidas)
    pedidas.clear()
    r.refine("sacale el malabarrr zurdo", "anima", [])   # al sacar algo la frase entera lo volvería a pintar
    assert not any("sacale" in p for p in pedidas)


LISTO = ("1girl, solo, adult, blonde hair, long hair, smile, white shirt, black skirt, necktie, standing, beach, ocean, sunset, ")


def _tags(idea):
    return {t.strip() for t in _pos(idea).split(",")}


def test_sin_la_prenda_no_la_pone():
    assert "necktie" not in _tags("con el uniforme pero sin la corbata")
    t = _tags(LISTO + "sin la corbata")
    assert "necktie" not in t and "black skirt" in t


def test_el_clima_no_trae_una_playa():
    for idea in ("con lluvia", "al amanecer", "pescando en un muelle al amanecer", "con luna llena"):
        assert "beach" not in _pos(idea), idea
    assert "rainy beach" in _pos("playa con lluvia")


@pytest.mark.parametrize("orden,entra,sale", [
    ("cambiá la playa por un bosque", "forest", "beach"), ("con el pelo corto", "short hair", "long hair"),
    ("que esté enojada en vez de sonriendo", "angry", "smile"), ("al amanecer", "sunrise", "sunset"),
    ("que en lugar de la pollera use un jean", "jeans", "black skirt")])
def test_corregir_un_prompt_armado(orden, entra, sale):
    t = _tags(LISTO + orden)
    assert entra in t and sale not in t and "white shirt" in t, t


@pytest.mark.parametrize("mal,etiqueta", [("en la bereda", "sidewalk"), ("comiendo un elado", "ice cream"), ("con una canpera negra", "black jacket"),
    ("con sapatillas blancas", "white sneakers"), ("avrazando un peluche", "stuffed"), ("en la plasa", "park"), ("yoviendo", "rain")])
def test_faltas_de_ortografia(mal, etiqueta):
    assert etiqueta in _pos(mal)


def test_la_ortografia_no_cambia_nombres_ni_etiquetas():
    assert r.refine("Zenitsu en la calle", "anima", [], web=False)["positivo"].count("street") == 1
    assert "hood up" in _pos("hood up, 1girl")
    from puente import criollo
    assert criollo._ortografia("cocer", r.KNOWN) == "cocer" and criollo._ortografia("maza", r.KNOWN) == "maza"


def test_refinar_dos_veces_da_lo_mismo():
    for idea in ("sentada en la plaza tomando mate", "con una campera negra y zapatillas blancas", "mirando para otro lado, enojada", "tirando un beso a la cámara"):
        una = _pos(idea)
        assert set(_pos(una).split(", ")) >= set(una.split(", ")) - {"blowing a kiss to the viewer"}, idea
