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
