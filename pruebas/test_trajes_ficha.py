"""Los trajes alternativos que el entrenador suma a la ficha: con nombre, sin accesorios sueltos ni repetidos."""
import unittest

from puente.imagenes_web import merge_outfits, outfit_line, outfit_name
from puente.proporciones import actualizar


def linea(tags):
    return outfit_line({"tag_string_general": tags}, "")


class Trajes(unittest.TestCase):
    def test_la_camisa_no_es_un_vestido(self):
        self.assertNotIn("Vestido", linea("dress_shirt cloak long_sleeves miniskirt pleated_skirt black_thighhighs"))
        self.assertTrue(linea("white_dress long_sleeves").startswith("Vestido:"))

    def test_mucama_y_no_delantal(self):
        self.assertEqual(outfit_name(["maid", "apron", "maid_apron", "black_dress"]), "Mucama")
        self.assertEqual(outfit_name(["apron"]), "Delantal")

    def test_un_accesorio_no_es_un_traje(self):
        for suelto in ("earrings", "black_pantyhose", "blue_necktie"):
            self.assertEqual(linea(suelto), "")

    def test_la_misma_ropa_no_se_suma_dos_veces(self):
        antes = "Vestido: black_dress, frills, bow, long_sleeves"
        self.assertEqual(merge_outfits(antes, ["Casual: black_dress, frills, bow"]), antes)
        self.assertIn("Kimono", merge_outfits(antes, ["Kimono: kimono, obi, sash"]))

    def test_reentrenar_conserva_el_talle(self):
        def ficha():
            return {"positivo": "1girl, adult, small breasts, medium_breasts, pink hair", "negativo": "",
                    "medidas": {"busto": 76, "cintura": 53, "cadera": 75, "proporciones": ["small_breasts"]}}
        medidas = {"altura": 153, "busto": 76, "cintura": 53, "cadera": 75}
        entry = ficha()
        actualizar(entry, medidas, conservar=True)
        self.assertIn("small breasts", entry["positivo"].replace("_", " "))
        self.assertNotIn("medium", entry["positivo"])
        self.assertNotIn("small_breasts", entry["negativo"])
        con_copa = ficha()
        actualizar(con_copa, {**medidas, "copa": "C", "fuente": "oficial · web"}, conservar=True)
        self.assertIn("medium_breasts", con_copa["positivo"])


if __name__ == "__main__":
    unittest.main()
