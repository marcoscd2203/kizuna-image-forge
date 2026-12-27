import random

from puente import a_mano, anima_orden as o, criollo, escena as e, refinador as r

FICHA = "1girl, adult, yuki, blonde hair, smile"


def test_la_pose_pedida_va_con_peso_y_descripcion():
    pos = o.cumplir(FICHA + ", (Dancing:1.15), (beach:1.15)", FICHA)
    assert "(Dancing:1.4)" in pos and "(arms up:1.2)" in pos and "(leg up:1.2)" in pos and "(beach:1.15)" in pos


def test_lo_de_la_ficha_no_se_toca():
    assert o.cumplir(FICHA, FICHA) == FICHA


def test_de_cerca_no_describe_las_piernas():
    pos = o.cumplir("1girl, (jumping:1.15), (close-up:1.3)", "1girl")
    assert "midair" not in pos and "(jumping:1.4)" in pos


def test_no_se_contradice():
    pos = o.cumplir("1girl, (laughing:1.3), (closed mouth:1.1), (waving:1.15), (holding umbrella:1.1)", "1girl")
    assert "(open mouth" not in pos and pos.count("arms up") == 0


def test_la_pose_al_azar_cabe_en_el_lugar():
    for i in range(150):
        op = e.resolve_random({"pose": e.RANDOM_ANY, "fondo": "Cafetería acogedora"}, random.Random(i))
        texto = e.SCENE_OPTIONS["pose"][1][op["pose"]].lower()
        assert not any(p in texto for p in (" bed", "diving", "bathtub", "shower", "horse")), op


def test_la_camara_escrita_usa_la_de_escena():
    pos, escena = a_mano.a_escena("1girl, yuki, from behind, beach", "1girl, yuki", {})
    assert escena["camara"] == "Toma desde atrás" and "from behind" not in pos
    pos, escena = a_mano.a_escena("1girl, yuki, from behind", "1girl, yuki", {"camara": "Picado"})
    assert escena["camara"] == "Picado" and "from behind" in pos


def test_buzo_sin_mangas_cortas():
    fuera, _ = a_mano.choques(["grey hoodie"], ["white shirt", "short sleeves", "plaid skirt"])
    assert "short_sleeves" in fuera and "plaid_skirt" not in fuera


def test_tejer_una_bufanda_no_es_ponersela():
    pos = r.refine("que esté tejiendo una bufanda", "anima", [], web=False)["positivo"]
    assert "knitting" in pos and "scarf" not in pos


def test_gato_callejero_no_cambia_la_ropa():
    pos = r.refine("dándole de comer a un gato callejero en la vereda", "anima", [], web=False)["positivo"]
    assert "feeding" in pos and "streetwear" not in pos


def test_mirar_para_otro_lado_gira_la_cabeza():
    pos = o.cumplir("1girl, (looking away:1.4)", "1girl")
    assert "(profile:1.1)" in pos
    assert "profile" not in o.cumplir("1girl, from behind, (looking away:1.4)", "1girl")


def test_parada_en_un_muro_se_ve_entera():
    pos = r.refine("haciendo equilibrio en una pierna arriba de un muro", "anima", [], web=False)["positivo"]
    pos = o.cumplir(pos, "")
    assert "(full body:1.4)" in pos and "brick wall under her shoes" in pos and "one knee raised" in pos


def test_las_poses_de_cama_no_se_contradicen():
    for nombre in e.ESTIRAMIENTOS_CAMA:
        pos, _ = e.condition_scene("1girl, solo, adult", "", {"pose": nombre}, 5, family="anima")
        pos = o.cumplir(pos, "1girl, solo, adult")
        assert "legs stretched out" not in pos and "overhead" not in pos and "arms up" not in pos, pos


def test_el_abrigo_va_encima():
    pos = o.cumplir("1girl, (black jacket:1.4), grey shirt", "1girl, grey shirt")
    assert "(wearing a black jacket over her clothes:1.2)" in pos and "(long sleeves:1.2)" in pos
    assert o.cumplir("1girl, black jacket", "1girl, black jacket") == "1girl, black jacket"   # el de su ficha no se toca
    fuera, _ = a_mano.choques(["black jacket"], ["grey shirt", "detached sleeves", "sleeveless shirt", "black skirt"])
    assert {"detached_sleeves", "sleeveless_shirt"} <= fuera and "black_skirt" not in fuera


def test_el_buzo_tapa_lo_de_abajo():
    ropa = ["grey jacket", "sailor collar", "blue bow", "blue bowtie", "plaid sleeves", "white shirt", "black skirt", "blue socks"]
    fuera, _ = a_mano.choques(["pink hoodie"], ropa)
    assert {"grey_jacket", "sailor_collar", "blue_bowtie", "plaid_sleeves", "white_shirt"} <= fuera
    assert not fuera & {"black_skirt", "blue_socks"}
    fuera, _ = a_mano.choques(["pink hoodie"], ["blue plaid", "yellow armband", "gold trim", "star halo", "angel wings", "plaid skirt", "hair bow"])
    assert fuera == {"blue_plaid", "yellow_armband", "gold_trim"}
    assert a_mano.tapa_el_traje("1girl, pink hoodie", "1girl") and not a_mano.tapa_el_traje("1girl, black jacket", "1girl")
    assert "over her clothes" not in o.cumplir("1girl, (pink hoodie:1.4)", "1girl")
