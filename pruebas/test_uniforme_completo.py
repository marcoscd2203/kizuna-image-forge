"""Inui Sajuna (26-12-2026): dos retratos oficiales le ganaban a la lámina con el uniforme entero, y el diseño que pasó el
usuario se descartaba por angosto. La ficha quedaba sin falda, medias, chaleco ni moño."""
import argparse
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import entrenar_lora as e  # noqa: E402

BUSTO = "1girl, pink_hair, red_sailor_collar, sailor_collar, school_uniform, serafuku, white_shirt"
ENTERA = BUSTO + (", red_skirt, pleated_skirt, black_sweater_vest, sweater_vest, yellow_bow, yellow_bowtie, black_thighhighs, "
                  "loafers, black_footwear, short_sleeves")
CASUAL = "1girl, pink_hair, black_dress, black_hat, fishnet_pantyhose, frills, black_bow, long_sleeves, black_footwear"


class Uniforme(unittest.TestCase):
    def ropa(self, **textos):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            muestras = []
            for nombre, texto in textos.items():
                m = Path(d) / f"oficial-web-{nombre}.png"
                m.with_suffix(".txt").write_text(texto, encoding="utf-8")
                muestras.append(m)
            return e.ropa_del_diseno(argparse.Namespace(disparador="x", base_texto="1girl", notas=[]), muestras)

    def test_la_lamina_entera_completa_a_los_bustos(self):
        ropa = self.ropa(a=CASUAL, b=BUSTO, c=BUSTO, d=ENTERA)
        for prenda in ("red_skirt", "black_thighhighs", "yellow_bow", "black_sweater_vest", "red_sailor_collar"):
            self.assertIn(prenda, ropa)
        self.assertNotIn("black_dress", ropa)

    def test_otro_traje_no_se_suma(self):
        ropa = self.ropa(a=BUSTO, b=BUSTO, c=CASUAL)
        self.assertIn("serafuku", ropa)
        self.assertNotIn("black_dress", ropa)

    def test_una_camisa_blanca_no_hace_el_mismo_traje(self):
        self.assertFalse(e.mismo_recortado({"white_shirt", "shirt", "black_footwear"}, {"white_shirt", "shirt", "black_footwear", "red_skirt", "red_bow"}))

    def test_el_diseno_del_usuario_queda_aunque_sea_angosto(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            suya, otra = Path(d) / "referencia-usuario-1.png", Path(d) / "danbooru-1.png"
            Image.new("RGB", (170, 588), "red").save(suya)
            Image.new("RGB", (170, 588), "blue").save(otra)
            self.assertEqual(e.depurar([suya, otra]), [suya])


if __name__ == "__main__":
    unittest.main()
