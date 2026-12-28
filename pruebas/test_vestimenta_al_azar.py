"""La vestimenta al azar cambia en cada imagen: sin repetir, sin el traje oficial y ya decidida antes de la LoRA."""
import random
import unittest

from puente import escena


class VestimentaAlAzar(unittest.TestCase):
    def setUp(self):
        escena._RECENT_OUTFITS.clear()

    def sorteo(self, opcion, veces):
        rng = random.Random(7)
        return [escena.draw_outfit({"ropa": opcion, "pose": "x"}, rng)["ropa"] for _ in range(veces)]

    def test_militar_no_repite(self):
        lista = escena.RANDOM_CHOICES[escena.MILITARY_RANDOM]
        self.assertEqual(len(lista), 22)
        salieron = self.sorteo(escena.MILITARY_RANDOM, 16)
        self.assertEqual(len(set(salieron)), 16)
        self.assertTrue(set(salieron) <= set(lista))

    def test_casual_no_repite(self):
        self.assertEqual(len(escena.RANDOM_CHOICES[escena.CASUAL_RANDOM]), 71)
        self.assertEqual(len(set(self.sorteo(escena.CASUAL_RANDOM, 10))), 10)

    def test_rockeras_con_su_sorteo(self):
        grupo = escena.RANDOM_CHOICES[escena.ROCKER_RANDOM]
        self.assertEqual((len(grupo), len({escena.BASE_OPTIONS["ropa"][n] for n in grupo})), (30, 30))
        self.assertTrue(set(grupo) < set(escena.RANDOM_CHOICES[escena.CASUAL_RANDOM]))
        self.assertIn(escena.ROCKER_RANDOM, escena.BASE_OPTIONS["ropa"])
        self.assertNotIn(escena.ROCKER_RANDOM, escena.RANDOM_POOL["ropa"])
        self.assertEqual(set(self.sorteo(escena.ROCKER_RANDOM, 400)), set(grupo))
        # solo prendas: nada que empuje la pose, la cámara, el lugar, la luz o la expresión
        otras = set().union(*(tags for clave, tags in escena.OPTION_TAGS.items() if clave != "ropa"))
        for nombre in grupo:
            tags = escena.tag_set_of(escena.BASE_OPTIONS["ropa"][nombre])
            self.assertIn("miniskirt", escena.BASE_OPTIONS["ropa"][nombre], nombre)
            self.assertIn("low-cut_top", tags, nombre)
            self.assertFalse(any("turtleneck" in t or t == "scarf" for t in tags), nombre)
            self.assertFalse(tags & otras - {"casual"}, nombre)
            self.assertFalse(any(escena.HELD_PROP.search(t) for t in tags), nombre)

    def test_minifaldas_informales_y_combinadas(self):
        casual = set(escena.RANDOM_CHOICES[escena.CASUAL_RANDOM])
        informal = set(escena.RANDOM_CHOICES[escena.INFORMAL_RANDOM])
        self.assertEqual(len(informal), 12)
        self.assertFalse(casual & informal)
        for opcion, grupo in [(escena.INFORMAL_RANDOM, informal), (escena.MINIFALDA_RANDOM, casual | informal)]:
            self.assertIn(opcion, escena.BASE_OPTIONS["ropa"])
            self.assertEqual(set(escena.RANDOM_CHOICES[opcion]), grupo)
            self.assertTrue(grupo <= set(escena.RANDOM_POOL["ropa"]))
            self.assertNotIn(opcion, escena.RANDOM_POOL["ropa"])
            elegidas = self.sorteo(opcion, len(grupo)*3//4)
            self.assertTrue(set(elegidas) <= grupo)
            self.assertEqual(len(elegidas),len(set(elegidas)))
            for nombre in grupo:
                tags = escena.BASE_OPTIONS["ropa"][nombre]
                self.assertIn("miniskirt",tags,nombre)
                self.assertFalse(any(escena.FIGURE_TAG.fullmatch(escena.to_tag(t)) for t in escena.split(tags)),nombre)

    def test_bikinis_de_coleccion(self):
        opcion = escena.BIKINI_COLLECTION
        grupo = escena.RANDOM_CHOICES[opcion]
        self.assertEqual(len(grupo),16)
        self.assertEqual(len(set(self.sorteo(opcion,12))),12)
        self.assertNotIn(opcion,escena.RANDOM_POOL["ropa"])
        for n in grupo:
            tags = escena.BASE_OPTIONS["ropa"][n]
            self.assertIn(n,escena.RANDOM_POOL["ropa"])
            self.assertIn("bikini",tags)
            for figura in ((),("small_breasts",),("large_breasts",)):
                self.assertIn(tags,escena.bikini_designs(figura))
            self.assertFalse(any(escena.FIGURE_TAG.fullmatch(escena.to_tag(t)) for t in escena.split(tags)),n)

    def test_general_cambia_siempre(self):
        salieron = self.sorteo(escena.RANDOM_ANY, 60)
        self.assertEqual(len(set(salieron)), 60)
        self.assertFalse(set(salieron) & (escena.ORIGINAL_OUTFITS | {escena.RANDOM_ANY, escena.MILITARY_RANDOM}))

    def test_lo_elegido_no_cambia(self):
        for ropa in ("Pijama", "Diseño oficial", None):
            self.assertEqual(self.sorteo(ropa, 1), [ropa])

    def test_idol_al_azar_sin_uniformes_sobrios(self):
        self.assertFalse([n for n in escena.RANDOM_CHOICES["Vestido de idol (aleatorio)"] if n.startswith("Militar")])


if __name__ == "__main__":
    unittest.main()
