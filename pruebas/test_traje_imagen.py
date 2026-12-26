"""«Agregar un traje»: de una imagen a la ficha, sin reentrenar (pedido del 26-12-2026)."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from puente import gemini, gemini_vision
from puente.biblioteca import Library
from windows import traje_imagen as t


def foto():
    b = io.BytesIO()
    Image.new("RGBA", (64, 96), (255, 0, 0, 0)).save(b, "PNG")
    return b.getvalue()


def etiquetas(*tags):
    return lambda datos: {"etiquetas": [{"etiqueta": x, "prob": 0.9, "tipo": "general"} for x in tags]}


class TrajeDeImagen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = Library(Path(self.tmp.name))
        self.ficha = self.lib.save_character({"nombre": "Mariya", "positivo": "adult, brown_hair", "ropa": "blazer",
                                              "trajes": "Kimono: pink_kimono, obi", "loras": [{"nombre": "m.safetensors", "fuerza": 0.8}]})

    def tearDown(self):
        self.tmp.cleanup()

    def test_sin_gemini_y_sin_tocar_el_resto(self):
        with patch.object(gemini, "ve_imagenes", return_value=False):
            r = t.agregar(self.lib, self.ficha["id"], foto(), etiquetas("white_shirt", "blue_skirt", "brown_hair", "smile", "sandals"))
        ahora = self.lib.character(self.ficha["id"])
        self.assertTrue(r["completo"])
        self.assertTrue(ahora["trajes"].startswith("Kimono: pink_kimono, obi\n"))
        self.assertEqual(ahora["trajes"].splitlines()[1].partition(": ")[2], "white_shirt, blue_skirt, sandals")
        for campo in ("positivo", "ropa", "loras", "negativo"):
            self.assertEqual(ahora[campo], self.ficha[campo])

    def test_gemini_completa_y_corrige(self):
        fila = {"titulo": "Verano: playa", "arriba": ["white_sundress"], "calzado": ["brown_sandals"], "equivocadas": ["black_dress"]}
        with patch.object(gemini, "ve_imagenes", return_value=True), patch.object(gemini, "ver", return_value=fila), \
                patch.object(gemini_vision, "validas", return_value={"white_sundress", "brown_sandals"}):
            r = t.agregar(self.lib, self.ficha["id"], foto(), etiquetas("black_dress", "straw_hat"))
        self.assertNotIn("black_dress", r["prendas"])
        self.assertIn("straw_hat", r["prendas"])
        self.assertEqual(r["traje"], "Verano playa")

    def test_si_gemini_falla_sigue_la_pc(self):
        with patch.object(gemini, "ve_imagenes", return_value=True), patch.object(gemini, "ver", side_effect=gemini.GeminiError("x")):
            self.assertFalse(t.agregar(self.lib, self.ficha["id"], foto(), etiquetas("white_shirt", "blue_skirt"))["gemini"])

    def test_nombre_repetido_y_sin_ropa(self):
        self.assertEqual(t.sumar("Kimono: a, b", "Kimono", ["c", "d"])[1], "Kimono 2")
        with patch.object(gemini, "ve_imagenes", return_value=False), self.assertRaises(ValueError):
            t.agregar(self.lib, self.ficha["id"], foto(), etiquetas("smile", "outdoors"))


if __name__ == "__main__":
    unittest.main()
