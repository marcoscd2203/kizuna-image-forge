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


def test_bano_acostada_y_camara_turbo():
    from puente.anima_orden import cumplir
    from puente.etiquetas import for_model
    ficha = "1girl, solo, adult, standing, from side, red blazer"
    def final(ropa, pose, camara):
        p, _ = e.condition_scene(ficha, "", dict(ropa=ropa, pose=pose, camara=camara),
                                 42, "red blazer", ficha, guidance=1, baked_outfit=True)
        return for_model(cumplir(p, ficha), "anima").lower()

    for nombre in e.SCENE_OPTIONS["ropa"][1]:
        if "bikini" not in nombre.lower() and "traje de baño" not in nombre.lower():
            continue
        for camara, angulo in [("30° · Picado", "from above"), ("30° · Contrapicado", "from below")]:
            p = final(nombre, "Acostada...", camara)
            tags = e.tag_set_of(p)
            assert {"lying", "on_back", "knees_up", "legs_apart"} <= tags, (nombre, p)
            assert "both knees bent equally" in p and "standing" not in tags, (nombre, p)
            assert p.index(angulo) < min(p.find(t) for t in ("swimsuit", "bikini") if t in p), (nombre, p)
            p = final(nombre, "Sentada", camara)
            assert "sitting" in p and angulo in p and "both knees bent" not in p, (nombre, p)


def test_bano_catalogo_de_poses_y_camaras():
    from puente.anima_orden import cumplir
    from puente.etiquetas import for_model
    ficha = "1girl, solo, adult, blue hair, red blazer"

    def final(ropa, opciones):
        p, _ = e.condition_scene(ficha, "", dict(ropa=ropa, **opciones), 42,
                                 "red blazer", ficha, guidance=1, baked_outfit=True)
        return e.tag_set_of(for_model(cumplir(p, ficha), "anima"))

    errores = []
    for categoria, otra in [("pose", {"camara": "30° · Picado"}), ("camara", {"pose": "Acostada..."})]:
        for nombre in e.SCENE_OPTIONS[categoria][1]:
            opciones = {categoria: nombre, **otra}
            base = final("Pijama", opciones)
            for ropa in ("Bikini deportivo", "Traje de baño"):
                tags = final(ropa, opciones)
                faltan = base - tags - {"pajamas", "pajama_pants", "pajama_top"}
                # Una malla conserva el giro y el ángulo, sin inventar una falda.
                faltan -= {"skirt", "skirt_flaring_out", "upskirt", "view_below_skirt", "under-skirt_angle"}
                if faltan:
                    errores.append((nombre, ropa, sorted(faltan)))
    assert not errores, (len(errores), errores[:4])


def test_el_sorteo_de_ropa_no_cambia_la_pose():
    from puente.anima_orden import cumplir
    from puente.etiquetas import for_model
    ficha = "1girl, solo, adult, blue hair"
    def final(ropa, pose, seed):
        p, _ = e.condition_scene(ficha, "", {"ropa": ropa, "pose": pose}, seed, "", ficha, guidance=1)
        return e.tag_set_of(for_model(cumplir(p, ficha), "anima"))
    for seed in (7, 77, 291):
        for pose in ("Acostada boca abajo en el suelo", "De pie (aleatoria)",
                     "Posando para la foto (casual aleatoria)", "Sentada (aleatoria)"):
            base = final("Pijama", pose, seed) - {"pajamas"}
            for ropa in (e.BIKINI_RANDOM, "Ropa de práctica de baile de Nico Yazawa", "Bailarina árabe"):
                tags = final(ropa, pose, seed)
                assert base <= tags, (pose, ropa, base - tags)
                assert "belly_dancing" not in tags
    assert "harem_pants" in final("Bailarina árabe", "Sentada", 77)
