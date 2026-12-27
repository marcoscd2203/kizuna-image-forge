from puente import escena as e


def test_acostada_respeta_vestuario():
    original = "school uniform, pleated skirt, sailor collar"
    character = "1girl, solo, adult, blue hair, " + original
    for family in ("illustrious", "anima"):
        for outfit, expected in [({"ropa": "Pijama"}, "pajamas"),
                                 ({"ropa": e.CUSTOM_OUTFIT, e.CUSTOM_KEY: "red dress"}, "red_dress")]:
            choices = {"pose": "Acostada...", **outfit}
            positive, _ = e.condition_scene(character, "", choices, 42, original, character, family=family)
            tags = e.tag_set_of(positive)
            assert {expected, "knees_up", "on_back"} <= tags
            assert not tags & {"school_uniform", "pleated_skirt", "skirt_lifted", "panties", "panty_pull"}


def test_acostada_sin_cambio_de_ropa():
    for extra in ({}, {"ropa": "Uniforme original"}):
        assert e.scene_tags({"pose": "Acostada...", **extra})["pose"] == e.BASE_OPTIONS["pose"]["Acostada..."]


def test_acostada_lenceria_y_sorteo():
    from puente.anima_orden import cumplir
    from puente.etiquetas import for_model
    original = "school uniform, pleated skirt, sailor collar"
    c = "1girl, solo, adult, blue hair, " + original
    for name in ("Lencería sensual", e.LINGERIE_RANDOM, *e.RANDOM_CHOICES[e.LINGERIE_RANDOM]):
        choices = {"pose": "Acostada...", "ropa": name}
        for family in ("anima", "checkpoint"):
            p, _ = e.condition_scene(c, "", choices, 25, original, c, family=family,
                                     guidance=1, baked_outfit=True)
            final = for_model(cumplir(p, c) if family == "anima" else p, family)
            tags = e.tag_set_of(final)
            assert {"lying", "on_back", "legs_apart", "knees_up"} <= tags
            assert not tags & {"skirt_lifted", "school_uniform", "pleated_skirt", "legs_stretched_out"}
            assert "lingerie" in final
            garment = next((g for g in ("shorts", "bodysuit", "briefs") if g in final), "panties")
            assert "hand pulling " + garment in final, name
            if garment != "panties":
                assert "panties" not in final
