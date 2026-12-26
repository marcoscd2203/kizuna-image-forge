"""Una sola lámina oficial con otra ropa no define el traje original (Vignette Tsukinose April, 26-12-2026)."""
import argparse
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import entrenar_lora as e  # noqa: E402

UNIFORME = "1girl, solo, school_uniform, brown_cardigan, white_shirt, red_bow, red_skirt, plaid_skirt, long_sleeves"
CASUAL = "1girl, solo, green_jacket, open_jacket, brown_sweater, blue_shorts, black_pantyhose, necklace"


class TrajeDeSiempre(unittest.TestCase):
    def traje(self, oficial, otras):
        with tempfile.TemporaryDirectory() as tmp:
            def imagen(nombre, texto):
                (Path(tmp) / f"{nombre}.txt").write_text(texto, encoding="utf-8")
                return Path(tmp) / f"{nombre}.png"
            refs = [imagen("oficial-danbooru-1", oficial)] if oficial else []
            fan = [imagen(f"danbooru-{i}", t) for i, t in enumerate(otras)]
            return e.traje_de_siempre(argparse.Namespace(disparador="vigne", base_texto="1girl"), refs, fan)

    def test_la_lamina_muestra_otro(self):
        ropa = self.traje(CASUAL, [UNIFORME] * 8 + ["1girl, solo, pajamas"] * 4)
        self.assertTrue({"brown_cardigan", "red_skirt", "white_shirt"} <= set(ropa))
        self.assertNotIn("green_jacket", ropa)

    def test_no_toca_lo_demas(self):
        self.assertEqual(self.traje(UNIFORME, [UNIFORME] * 12), [])                      # la lámina ya es la de siempre
        self.assertEqual(self.traje(CASUAL, [UNIFORME] * 4 + [CASUAL] * 4 + ["1girl, pajamas"] * 6), [])   # sin mayoría
        self.assertEqual(self.traje("1girl, red_bow, white_shirt", [UNIFORME] * 12), [])   # un busto muestra poco
        self.assertEqual(self.traje(CASUAL, [UNIFORME] * 5), [])                          # pocas imágenes

    def test_sin_laminas(self):
        ropa = self.traje("", [UNIFORME] * 5 + ["1girl, solo, pajamas", "1girl, solo, bikini"] * 3)
        self.assertTrue({"brown_cardigan", "red_skirt", "white_shirt"} <= set(ropa))
        self.assertEqual(self.traje("", [UNIFORME] * 3 + ["1girl, solo, pajamas"] * 9), [])

    def test_color_de_pelo(self):
        textos = ["1girl, long_hair, grey_hair"] * 4 + ["1girl, long_hair, purple_hair"] * 2 + ["1girl, long_hair"] * 4
        self.assertEqual(e.con_color_de_pelo(["1girl", "long_hair"], textos),
                         ["1girl", "(light purple hair:1.2)", "grey_hair", "long_hair"])
        self.assertEqual(e.con_color_de_pelo(["blonde_hair", "long_hair"], textos), ["blonde_hair", "long_hair"])
        self.assertEqual(e.con_color_de_pelo(["long_hair"], ["long_hair, black_hair"] * 2 + ["long_hair"] * 5), ["black_hair", "long_hair"])
        self.assertEqual(e.con_color_de_pelo(["long_hair"], ["long_hair"] * 5), ["long_hair"])
        rasgos, ropa = e.rasgos_y_ropa(["1girl", "(light purple hair:1.2)", "grey_hair", "white_shirt"])
        self.assertIn("(light purple hair:1.2)", rasgos)
        self.assertEqual(ropa, ["white_shirt"])


if __name__ == "__main__":
    unittest.main()
