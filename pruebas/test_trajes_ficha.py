"""Los trajes alternativos que el entrenador suma a la ficha: con nombre, sin accesorios sueltos ni repetidos."""
import ast
import re
import unittest
from pathlib import Path

from puente.imagenes_web import OUTFIT_ACTION, merge_outfits, outfit_line, outfit_name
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

    def test_el_traje_de_miko_es_ropa_y_el_nombre_no(self):
        fuente = (Path(__file__).parent.parent / "entrenador" / "entrenar_lora.py").read_text(encoding="utf8")
        nodo = next(n for n in ast.parse(fuente).body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "ROPA")
        ropa = eval(ast.unparse(nodo.value), {"re": re})
        for tag in ("miko", "nontraditional_miko", "hip_vent", "white_kimono"):
            self.assertTrue(ropa.search(tag), tag)
        for tag in ("sakura_miko", "yae miko", "misaka_mikoto", "ahoge"):
            self.assertFalse(ropa.search(tag), tag)

    def test_un_meme_no_es_una_prenda(self):
        self.assertTrue(OUTFIT_ACTION.search("your_bra_strap_is_showing_(meme)"))
        self.assertFalse(OUTFIT_ACTION.search("white_jacket"))


if __name__ == "__main__":
    unittest.main()
