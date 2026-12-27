from puente import escena as e
from puente import anima_orden
from puente.etiquetas import for_model


def test_pose_antes_del_traje():
    c = "1girl, solo, adult, blue hair, standing, school uniform"
    for family in ("anima", "illustrious"):
        for outfit in ({"ropa": "Bailarina flamenca"}, {"ropa": "Uniforme original"},
                       {"ropa": e.SHORT_DRESS_RANDOM}, {"ropa": e.LINGERIE_RANDOM},
                       {"ropa": e.CUSTOM_OUTFIT, e.CUSTOM_KEY: "standing, red dress, running shoes"}):
            asked = set()
            p, n = e.condition_scene(c, "sitting", {"pose": "Sentada", **outfit}, 11,
                                     "school uniform", c, family=family, guidance=1,
                                     baked_outfit=True, asked_tags=asked)
            assert "(sitting:1.4)" in p.lower()
            assert not asked & {"standing", "dancing"}
            final = for_model(anima_orden.cumplir(p, c) if family == "anima" else p, family)
            assert not e.tag_set_of(final) & {"standing", "dancing"}
            assert "sitting" not in e.tag_set_of(n)
            assert "sitting" in e.tag_set_of(final)
            if outfit["ropa"] == e.CUSTOM_OUTFIT:
                assert "running_shoes" in e.tag_set_of(final)
                assert final.lower().index("sitting") < final.lower().index("dress")


def test_sin_pose_y_pesos_explicitos():
    assert e.scene_parts_in_order({"ropa": "dancing, dress"}) == ["dancing", "dress"]
    assert e.scene_parts_in_order({"ropa": "dress", "pose": "(kneeling:1.6)"}) == ["(kneeling:1.6)", "dress"]


def test_escena_completa():
    choices = dict(ropa="Bailarina flamenca", pose="Sentada", fondo="Habitación",
                   contexto="Posando para la foto · Brazos cruzados y sonrisa segura",
                   expresion="Seria", camara="De perfil", luz="Amanecer",
                   efectos="Alas de luz", paleta="Arcoíris vibrante", clima="Arcoíris")
    for family in ("anima", "checkpoint"):
        p, _ = e.condition_scene("1girl, solo, adult", "", choices, 18, family=family)
        tags = e.tag_set_of(p)
        assert {"sitting", "flamenco_dress", "crossed_arms", "serious", "bedroom", "profile"} <= tags
        assert not tags & {"standing", "dancing", "smirk"}
        assert "standing with" not in p.lower()
