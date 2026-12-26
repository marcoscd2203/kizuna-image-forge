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
        self.assertEqual(len(escena.RANDOM_CHOICES[escena.CASUAL_RANDOM]), 29)
        self.assertEqual(len(set(self.sorteo(escena.CASUAL_RANDOM, 10))), 10)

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
