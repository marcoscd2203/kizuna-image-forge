import random
from puente import escena as e


def test_colecciones_vestimenta(monkeypatch):
    monkeypatch.setattr(e, "_RECENT_OUTFITS", {})
    rng = random.Random(275)
    for key, count in ((e.SHORT_DRESS_RANDOM, 12), (e.LINGERIE_RANDOM, 19)):
        names = e.RANDOM_CHOICES[key]
        assert len(set(names)) >= count
        assert key not in e.RANDOM_POOL["ropa"]
        assert {e.draw_outfit({"ropa": key}, rng)["ropa"] for _ in range(500)} == set(names)
        for name in names:
            tags = e.scene_tags({"ropa": name, "pose": "Acostada..."}, rng)
            assert tags["ropa"] == e.BASE_OPTIONS["ropa"][name]
            if key == e.SHORT_DRESS_RANDOM:
                assert "short dress" in tags["ropa"] and "above-knee" in tags["ropa"]
        monkeypatch.delitem(e.SCENE_OPTIONS["ropa"][1], names[0])
        assert all(e.draw_outfit({"ropa": key}, rng)["ropa"] != names[0] for _ in range(100))

def test_vestidos_escotados_conservan_pose_y_camara():
    from puente.anima_orden import cumplir
    from puente.etiquetas import for_model

    nombres = e.RANDOM_CHOICES[e.SHORT_DRESS_RANDOM]
    assert len(nombres) >= 84
    assert len(set(e.LOW_CUT_DRESSES.values())) >= 72
    # un vestido nombra solo la prenda: nada que empuje la pose, la cámara, el lugar, la luz o la expresión
    escena = set().union(*(tags for clave, tags in e.OPTION_TAGS.items() if clave != "ropa"))
    for nombre, detalle in e.LOW_CUT_DRESSES.items():
        assert not e.tag_set_of(detalle) & escena, nombre
        assert "back" not in detalle, nombre
    ficha = "1girl, adult, blue hair, standing, red blazer"
    for nombre in e.LOW_CUT_DRESSES:
        vestido = "Vestido corto de una pieza · " + nombre
        assert vestido in nombres
        for pose, postura in [("Sentada", {"sitting"}), ("Acostada...", {"lying", "on_back", "knees_up"})]:
            opciones = dict(ropa=vestido, pose=pose, camara="30° · Picado")
            p, _ = e.condition_scene(ficha, "", opciones, 77, "red blazer", ficha, guidance=1, baked_outfit=True)
            final = for_model(cumplir(p, ficha), "anima")
            tags = e.tag_set_of(final)
            assert postura | {"one-piece_dress", "short_dress", "short_skirt", "low-cut_dress", "from_above"} <= tags
            assert not tags & {"standing", "red_blazer"}
