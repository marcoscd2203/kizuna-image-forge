"""Trajes alternativos de la ficha: siempre completos, y con su chaqueta en vez del blazer de siempre."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from puente import escena  # noqa: E402


class Trajes(unittest.TestCase):
    def test_traje_16_sin_cortar_calzado(self):
        ropa = "white_shirt, blue_jeans, " + "embroidered_cuffs, " * 32 + "(brown_loafers:1.2)"
        ficha = {"trajes": "Otro: dress\n" * 15 + "Último: " + ropa}
        op = {"ropa": "Traje alternativo 16"}
        self.assertTrue(escena.valid_scene(op))
        elegido = escena.resolve_alternate(op, [ficha], random.Random(1))
        self.assertTrue(escena.valid_scene(elegido))
        self.assertEqual(escena.scene_tags(elegido)["ropa"], ropa)
        self.assertNotIn(op["ropa"], escena.RANDOM_POOL["ropa"])

    def resuelto(self, trajes, positivo="1girl"):
        return escena.resolve_alternate({"ropa": "Traje alternativo 1"}, [{"trajes": trajes, "positivo": positivo}],
                                        random.Random(1))[escena.CUSTOM_KEY]

    def test_sin_nada_abajo_se_completa(self):
        self.assertIn("skirt", self.resuelto("Casual: white_jacket, spaghetti_strap, choker"))
        self.assertIn("skirt", self.resuelto("Delantal: apron, red_shirt, thighhighs"))
        self.assertIn("black_pants", self.resuelto("Casual: hoodie", "1boy, black hair"))

    def test_lo_completo_no_cambia(self):
        for tags in ("grey_jacket, miniskirt", "white_shirt, blue_jeans", "kimono, obi", "maid, apron, shirt",
                     "school_uniform, white_shirt", "swimsuit, shirt", "choker, hat"):
            self.assertEqual(tags, self.resuelto("X: " + tags))

    def test_otra_chaqueta(self):
        def otra(tags, original="blazer, grey_jacket", ropa=escena.CUSTOM_OUTFIT):
            return escena.otra_chaqueta({"ropa": ropa, escena.CUSTOM_KEY: tags}, original)
        self.assertTrue(otra("white_jacket, black_skirt"))
        self.assertFalse(otra("blue_blazer, jacket") or otra("school_uniform, jacket") or otra("kimono, obi"))
        self.assertFalse(otra("white_jacket", "serafuku") or otra("white_jacket", ropa="Diseño oficial"))


if __name__ == "__main__":
    unittest.main()
