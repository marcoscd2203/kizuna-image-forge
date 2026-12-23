"""Una prenda escrita a mano reemplaza el traje de una pieza de la ficha.

Se corre con: python -m unittest pruebas.test_a_mano
"""
import unittest

from puente import a_mano

TENKA = ("black_hair, hair_bow, armor, elbow_gloves, black_gloves, boots, armored_dress, dress, armored_boots, choker, "
         "detached_sleeves, clothing_cutout, pauldrons, shoulder_armor, thighhighs, navel, see-through, bare_shoulders").split(", ")
YUKI = "black_hair, school_uniform, blazer, white_shirt, collared_shirt, black_skirt, pleated_skirt, black_socks, loafers".split(", ")


class PrendaSuelta(unittest.TestCase):
    def test_se_va_el_vestido_entero(self):
        for pedido in ("jeans", "shorts", "miniskirt", "white_t-shirt"):
            fuera, _ = a_mano.choques([pedido], TENKA)
            self.assertEqual(set(TENKA) - fuera, {"black_hair", "hair_bow"}, pedido)

    def test_un_sueter_va_encima_del_vestido(self):
        self.assertNotIn("dress", a_mano.choques(["sweater"], ["dress", "black_hair"])[0])

    def test_con_camisa_y_pollera_cambia_solo_esa(self):
        self.assertEqual(a_mano.choques(["jeans"], YUKI)[0], {"black_skirt", "pleated_skirt"})

    def test_pinafore_con_camisa_propia(self):
        self.assertNotIn("dress", a_mano.choques(["red_shirt"], ["dress", "white_shirt"])[0])

    def test_un_accesorio_no_saca_el_traje(self):
        for pedido in ("red_scarf", "sneakers", "glasses", "smile", "blonde_hair"):
            self.assertNotIn("dress", a_mano.choques([pedido], TENKA)[0], pedido)

    def test_ropa_casual_reemplaza_el_uniforme(self):
        self.assertEqual(set(YUKI) - a_mano.choques(["casual_clothes", "miniskirt"], YUKI)[0], {"black_hair"})

    def test_completa_lo_que_falta(self):
        ficha = {"positivo": "black_hair", "ropa": "dress, armor"}
        texto = "black_hair, dress, armor"
        solo = a_mano.aplicar(ficha, texto + ", jeans", texto)[1]
        entero = a_mano.aplicar(ficha, texto + ", jeans, white_t-shirt", texto)[1]
        self.assertIn("casual clothes", solo)
        self.assertNotIn("casual clothes", entero)
        self.assertNotIn("dress", solo)
        self.assertNotIn("casual clothes", a_mano.aplicar(ficha, texto + ", jeans", texto, vestida=True)[1])


if __name__ == "__main__":
    unittest.main()
