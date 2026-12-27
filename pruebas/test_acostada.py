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
