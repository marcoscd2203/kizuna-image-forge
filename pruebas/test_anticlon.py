from puente.anticlon import bare, no_clones, single_composition, LAYOUT
from puente.anima_orden import cumplir
from puente.comfy import workflow
from puente.etiquetas import split


def test_alina_un_solo_angulo():
    p = "1girl, solo, alina clover, (standing:1.4), (from directly below:1.3), (from below:1.3), (extreme low angle:1.3), (looking away:1.3), (looking to the side:1.2)"
    p, n = no_clones(p, "", ["girl"], True)
    p = cumplir(p, "1girl, alina clover")
    graph = workflow({"nombre": "anima-turbo-v1.1.safetensors", "familia": "anima"}, p, n, 832, 1216)
    tags = [bare(t) for t in split(graph["2"]["inputs"]["text"])]
    assert tags.count("1girl") == tags.count("solo") == tags.count("alina clover") == 1
    assert "one person in a single continuous scene" in tags
    assert "profile" not in tags and "from below" in tags and "looking to the side" in tags
    assert "multiple panels" in graph["3"]["inputs"]["text"]


def test_composicion_sin_conteo_y_con_grupo():
    for start in ("forest", "2girls, hugging", "1boy, 1girl"):
        p, n = single_composition(start + ", (multiple_views:1.4), 4koma, manga, zoom_layer, grid, reading manga, grid pattern", "")
        assert not {bare(t) for t in split(p)} & LAYOUT
        assert set(split(start)) <= set(split(p)) and "reading manga" in p and "grid pattern" in p
        assert "one person" not in p
        assert single_composition(p, n) == (p, n)


def test_cuenta_duplicada():
    p, n = no_clones("1girl, (1girl:1.1), solo, standing", "", natural=True)
    assert "separate people" not in p and "side-by-side" not in p
    assert p.count("1girl") == 1
    p, n = no_clones("1girl, 1girl", "", ["girl", "girl"], True)
    assert "2girls" in p and "two separate people" in p
