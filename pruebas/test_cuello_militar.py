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

    def test_la_gala_se_reconoce(self):
        """Con blazer en la LoRA la gala va a la mitad de fuerza: si no, sale con la solapa del uniforme."""
        self.assertTrue(escena.es_gala(AZUL) and escena.es_gala("Idol · estilo militar de gala"))
        self.assertFalse(escena.es_gala("Casual · cárdigan con minifalda") or escena.es_gala(None) or escena.es_gala(""))

    def test_las_casuales_entran_al_azar(self):
        casuales = [k for k in escena.BASE_OPTIONS["ropa"] if k.startswith("Casual · ")]
        self.assertGreaterEqual(len(casuales), 29)
        self.assertEqual(set(casuales), set(escena.RANDOM_CHOICES[escena.CASUAL_RANDOM]))
        self.assertLessEqual(set(casuales), set(escena.RANDOM_POOL["ropa"]))
        for ropa in casuales:
            self.assertIn("skirt", escena.BASE_OPTIONS["ropa"][ropa], ropa)
            self.assertNotIn("bowtie", self.con(ropa), ropa)

    def test_lora_con_traje_adentro_tiene_su_fuerza(self):
        import tempfile
        from pathlib import Path
        from puente.loras import fuerza_cambios
        with tempfile.TemporaryDirectory() as d:
            for nombre in ("Anima-vs-MM2025Miku02.safetensors", "otra.safetensors"):
                (Path(d) / nombre).write_bytes(b"\x02" + b"\0" * 7 + b"{}")
            self.assertEqual(0.16, fuerza_cambios(d, "Anima-vs-MM2025Miku02.safetensors"))
            self.assertIsNone(fuerza_cambios(d, "Anima-vs-MM2025Miku02.safetensors", "diseno"))
            self.assertIsNone(fuerza_cambios(d, "otra.safetensors"))

    def test_el_evento_sale_con_otra_ropa(self):
        """«magical mirai (vocaloid)» es un traje: le ponía una capa amarilla a la falda de tul (26-12-2026)."""
        ficha = "hatsune miku, vocaloid, magical mirai (vocaloid), adult, mkmm25"
        def con(escena_elegida, positivo=ficha):
            return escena.condition_scene(positivo, "", escena_elegida, 1, "", ficha, guidance=1, baked_outfit=True)[0]
        otra = con({"ropa": "Casual · tul y campera con minifalda"})
        self.assertNotIn("magical mirai", otra)
        self.assertIn("hatsune miku", otra)
        self.assertIn("mkmm25", otra)
        self.assertIn("magical mirai", con({"pose": "De pie"}))
        self.assertIn("magical mirai", con({"ropa": next(iter(escena.ORIGINAL_OUTFITS))}))

    def test_lo_escrito_a_mano_manda(self):
        t = self.con(AZUL, extra=", red bowtie")
        self.assertIn("red bowtie", t)
        self.assertNotIn("black necktie", t)


if __name__ == "__main__":
    unittest.main()
