"""El moño del traje de siempre no se cuela en el uniforme militar de gala (Alisa, 26-12-2026)."""
import unittest

from puente import escena

FICHA = "1girl, adult, white hair, hair ribbon, red hair ribbon"
AZUL = "Idol · militar con minifalda azul marino y blanco"


class CuelloMilitar(unittest.TestCase):
    def con(self, ropa, original="white_shirt, bow, red_bowtie, grey_jacket", cfg=1, extra=""):
        return escena.condition_scene(FICHA + extra, "", {"ropa": ropa}, 1, original, FICHA,
                                      guidance=cfg, baked_outfit=True)[0].replace("_", " ")

    def test_la_gala_lleva_corbata(self):
        galas = [k for k, v in escena.BASE_OPTIONS["ropa"].items() if "military jacket" in v and "aiguillette" in v]
        self.assertGreaterEqual(len(galas), 7)
        for ropa in galas:
            self.assertIn("(black necktie:1.4)", self.con(ropa), ropa)

    def test_la_cinta_del_pelo_queda(self):
        self.assertIn("red hair ribbon", self.con(AZUL))

    def test_no_la_suma_donde_no_hace_falta(self):
        for ropa in ("Militar · marina de guerra con minifalda", "Militar · combate con minifalda",
                     "Idol · militar con minifalda · futurista", "Casual · cárdigan con minifalda"):
            self.assertNotIn("black necktie", self.con(ropa), ropa)
        self.assertNotIn("black necktie", self.con(AZUL, original="black_dress, white_gloves, hair_bow"))
        self.assertNotIn("black necktie", self.con(AZUL, cfg=4))

    def test_lo_escrito_a_mano_manda(self):
        t = self.con(AZUL, extra=", red bowtie")
        self.assertIn("red bowtie", t)
        self.assertNotIn("black necktie", t)


if __name__ == "__main__":
    unittest.main()
