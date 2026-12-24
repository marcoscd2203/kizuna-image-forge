"""El entrenador describe cada traje alternativo por lo que lo distingue del principal (24-12-2026)."""
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "entrenador")]
import entrenar_lora as el  # noqa: E402
import trajes_hoja as th  # noqa: E402
from puente import escena  # noqa: E402


class Propias(unittest.TestCase):
    BASE = {"black_shirt", "belt", "black_belt", "midriff", "black_footwear", "crop_top", "white_jacket"}
    ORANGE = {"orange_skirt": .9, "orange_shirt": .8}

    def test_lo_compartido_sale_y_lo_propio_flojo_entra(self):
        puntajes = {"black_footwear": .9, "belt": .9, "crop_top": .8, "striped_bow": .7, "capelet": .6, "pleated_skirt": .6,
                    "single_thighhigh": .6, "coat_on_shoulders": .28, "overskirt": .15}
        r = th.prendas_propias(puntajes, self.BASE, el)
        self.assertNotIn("black_footwear", r)
        self.assertNotIn("belt", r)
        self.assertIn("coat_on_shoulders", r)
        self.assertNotIn("overskirt", r)       # demasiado flojo
        self.assertEqual("crop_top", r[0])     # la forma del torso queda aunque se comparta

    def test_lo_dudoso_no_suma_ropa_interior_ni_mangas(self):
        puntajes = {"white_shirt": .8, "black_skirt": .8, "beret": .7, "black_gloves": .7, "bra": .3, "no_panties": .25,
                    "long_sleeves": .3, "black_bra": .3}
        r = th.prendas_propias(puntajes, self.BASE, el)
        self.assertFalse({"bra", "no_panties", "long_sleeves", "black_bra"} & set(r))

    def test_color_para_la_generica_y_utileria(self):
        puntajes = {"dress": .9, "blue_dress": .28, "purple_dress": .12, "china_dress": .8, "ofuda": .7, "roller_skates": .7,
                    "grey_thighhighs": .8, "purple_headwear": .6}
        r = th.prendas_propias(puntajes, self.BASE, el)
        self.assertIn("blue_dress", r)
        self.assertNotIn("dress", r)
        self.assertTrue({"ofuda", "roller_skates"} <= set(r))

    def test_con_pocas_propias_quedan_las_compartidas(self):
        r = th.prendas_propias({"black_shirt": .9, "black_belt": .8, "beret": .7}, self.BASE, el)
        self.assertTrue({"beret", "black_shirt", "black_belt"} <= set(r))

    def test_tono_general_solo_si_cambia(self):
        rosa = {"pink_skirt": .8, "pink_choker": .7, "visor_cap": .8, "white_shirt": .4, "frilled_choker": .6}
        self.assertEqual("pink_theme", th.prendas_propias(rosa, self.BASE, el, puntajes_base=self.ORANGE)[-1])
        self.assertNotIn("pink_theme", th.prendas_propias(rosa, self.BASE, el, puntajes_base={"pink_dress": .9}))


    def test_el_largo_del_pelo_siempre_se_anota(self):
        self.assertIn("short_hair", th.etiquetas_seguras({"short_hair": .22, "bell": .5}))
        self.assertEqual(["long_hair"], th.etiquetas_seguras({"short_hair": .3, "long_hair": .6}))

    def test_base_de_las_hojas(self):
        with tempfile.TemporaryDirectory() as d:
            for n, texto in enumerate(("school_uniform, red_bow, long_hair", "school_uniform, red_bow", "school_uniform, hat")):
                (Path(d) / f"oficial-web-{n}.txt").write_text(texto, encoding="utf-8")
            self.assertEqual({"school_uniform", "red_bow"}, th.base_de_las_oficiales(d))
            for a in list(Path(d).glob("*.txt"))[1:]:
                a.unlink()
            self.assertEqual(set(), th.base_de_las_oficiales(d))

    def test_el_nombre_no_pisa_las_etiquetas_del_principal(self):
        """El largo distinto se perdía: la variable del traje principal quedaba con el nombre del traje."""
        from puente.sitio_oficial import con_nombres
        lineas, _ = con_nombres([("a", ["white_shirt"], ["short_hair"]), ("b", ["black_dress"], ["long_hair", "hair_flower"])],
                                ["long_hair", "hair_flower"])
        self.assertTrue(lineas[0].endswith("white_shirt, short_hair"), lineas)
        self.assertTrue(lineas[1].endswith("black_dress"), lineas)


class Peinado(unittest.TestCase):
    def con(self, ropa):
        ficha = "1girl, adult, blonde hair, long hair, hair flower, double bun, two side up, green eyes"
        return escena.condition_scene(ficha, "", {"ropa": escena.CUSTOM_OUTFIT, escena.CUSTOM_KEY: ropa}, 1, "orange_shirt",
                                      ficha)[0].replace("_", " ")

    def test_pelo_corto_saca_las_coletas(self):
        t = self.con("purple_dress, short_hair, hair_bell")
        for fuera in ("two side up", "long hair", "hair flower"):
            self.assertNotIn(fuera, t)
        self.assertIn("blonde hair", t)

    def test_sin_peinado_propio_queda_el_de_la_ficha(self):
        t = self.con("purple_dress")
        for queda in ("two side up", "long hair", "hair flower"):
            self.assertIn(queda, t)
        self.assertIn("hair flower", self.con("purple_dress, short_hair"))


if __name__ == "__main__":
    unittest.main()
