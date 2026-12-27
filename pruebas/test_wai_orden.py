"""El prompt de WAI: quién es, sus rasgos, la Escena y recién después el detalle. El color del pelo no se contagia."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from puente import para_illustrious as w  # noqa: E402
from puente.anticlon import bare  # noqa: E402
from puente.escena import split  # noqa: E402

REM = {"nombre": "Rem (Re:Zero)", "positivo": "1girl, adult, blue_hair, short_hair, hair_ribbon, rem_(re:zero), "
       "re:zero_kara_hajimeru_isekai_seikatsu", "ropa": "maid, white_apron"}


def test_nombre_y_serie_antes_que_la_escena_y_la_ropa_al_final():
    texto = "1girl, adult, blue hair, short hair, hair ribbon, rem (re:zero), re:zero kara hajimeru isekai seikatsu, maid, " \
            "(sitting:1.15), classroom"
    pos, _ = w.ordenar(texto, "", REM, {"sitting", "classroom"})
    assert [bare(p) for p in split(pos)] == ["1girl", "adult", "rem (re:zero)", "re:zero kara hajimeru isekai seikatsu", "blue hair",
                                             "short hair", "sitting", "classroom", "hair ribbon", "maid"]
    assert "(sitting:1.2)" in pos and "(classroom:1.2)" in pos


def test_lo_escrito_a_mano_cuenta_como_escena():
    pos, _ = w.ordenar("1girl, blue hair, maid, umbrella", "", REM, (), ["umbrella"])
    assert pos.index("umbrella") < pos.index("maid")


def test_las_frases_de_anima_salen_y_el_negativo_tiene_tope():
    pos, neg = w.ordenar("1girl, blonde hair, (black bandages wrapped around one forearm and hand:1.2)", "(camera:1.5), blurry",
                         {"nombre": "Yuki"})
    assert "bandages" not in pos and neg.startswith("(camera:1.2), blurry")


def test_la_cinta_rosa_no_tine_el_pelo():
    pos, neg = w.ordenar("1girl, blonde hair, blue eyes, (pink hair ribbon:1.2), pink belt", "", {"nombre": "Yuki"})
    assert "(blonde hair:1.3)" in pos and neg == "pink hair"
    # el pelo que sí es de dos colores no se toca, ni el color pedido para esta imagen
    assert w.color_de_pelo("grey hair, blue inner hair, blue ribbon", "")[1] == ""
    assert w.color_de_pelo("blonde hair, pink ribbon", "", {"pink hair"})[1] == ""


def test_nombres_en_cualquier_ficha():
    assert w.nombres_de(REM) == {"rem (re:zero)", "re:zero kara hajimeru isekai seikatsu"}
    assert "gotoh hitori" in w.nombres_de({"nombre": "Hitori Gotou (Bocchi the Rock!)", "positivo": "1girl, gotoh_hitori, pink_hair"})


def test_el_adorno_no_nombra_el_pelo_de_su_color():
    pos, _ = w.ordenar("1girl, blonde hair, (pink hair ribbon:1.2)", "", {"nombre": "Yuki"})
    assert "pink hair" not in pos and "(pink ribbon:1.2), (hair ribbon:1.2)" in pos
