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

    def test_adornos_del_traje_de_santa(self):
        vistas = ("santa_dress", "red_dress", "fur-trimmed_dress", "red_capelet", "fur-trimmed_capelet", "white_socks", "boots",
                  "black_footwear", "black_belt", "white_gloves", "santa_hat", "red_hat", "red_headwear", "fur-trimmed_headwear",
                  "fur_trim", "santa_costume", "pom_pom_(clothes)", "ribbon", "aqua_nails", "aqua_hair", "standing_on_one_leg")
        fila = {"titulo": "Navidad", "arriba": ["red_dress"], "adornos": ["belt_buckle", "wrist_bow", "red_ribbon", "pom_pom_(clothes)"]}
        with patch.object(gemini, "ve_imagenes", return_value=True), patch.object(gemini, "ver", return_value=fila), \
                patch.object(gemini_vision, "validas", side_effect=lambda z: {gemini_vision.clave(x) for l in z for x in l or []}):
            prendas = t.leer(foto(), etiquetas(*vistas))["prendas"]
        for esperada in ("pom_pom_(clothes)", "belt_buckle", "wrist_bow", "red_ribbon", "santa_costume", "white_gloves"):
            self.assertIn(esperada, prendas)
        for sobra in ("ribbon", "red_headwear", "fur_trim", "aqua_nails", "aqua_hair", "standing_on_one_leg"):
            self.assertNotIn(sobra, prendas)

    def test_gemini_no_borra_lo_correcto(self):
        """El uniforme de Nao (26-12-2026): marcaba como equivocado casi todo y proponía etiquetas que no existen."""
        existen = {"brown_boots", "brown_skirt", "pleated_skirt", "serafuku", "yellow_bowtie", "kneehighs", "black_socks", "skirt"}
        fila = {"arriba": ["red_serafuku"], "abajo": ["brown_pleated_skirt"], "medias": ["black_kneehighs"], "calzado": ["brown_boots"],
                "cuello": ["yellow_bowtie"], "colores": {"skirt": "brown_pleated_skirt"},
                "equivocadas": ["black_socks", "serafuku", "red_shirt", "loafers", "pleated_skirt", "brown_skirt"]}
        with patch.object(gemini, "ve_imagenes", return_value=True), patch.object(gemini, "ver", return_value=fila), \
                patch.object(gemini_vision, "validas", side_effect=lambda z: {x for l in z for x in l} & existen):
            prendas = t.leer(foto(), etiquetas("serafuku", "red_shirt", "loafers", "skirt", "pleated_skirt", "brown_skirt", "black_socks"))["prendas"]
        self.assertEqual({"serafuku", "red_shirt", "pleated_skirt", "brown_skirt", "black_socks", "kneehighs", "brown_boots",
                          "yellow_bowtie"}, set(prendas))

    def test_clave_conserva_el_parentesis_del_nombre(self):
        for texto, esperada in (("pom_pom_(clothes)", "pom_pom_(clothes)"), ("(pom pom (clothes):1.2)", "pom_pom_(clothes)"),
                                ("(blue_eyes:1.2)", "blue_eyes"), ("blue eyes", "blue_eyes")):
            self.assertEqual(gemini_vision.clave(texto), esperada)

    def test_a_vestimenta_para_cualquiera(self):
        from puente import escena
        antes = escena.CUSTOM_STATE["path"]
        escena.use_custom_file(Path(self.tmp.name) / "escena_personal.json")
        try:
            with patch.object(gemini, "ve_imagenes", return_value=False):
                uno, dos = (t.agregar_a_vestimenta(foto(), etiquetas("white_shirt", "blue_skirt", "sandals"), "Prueba de playa")
                            for _ in range(2))
            self.assertEqual((uno["traje"], dos["traje"], uno["nombre"]), ("Prueba de playa", "Prueba de playa 2", ""))
            self.assertEqual(escena.SCENE_OPTIONS["ropa"][1]["Prueba de playa"], "white shirt, blue skirt, sandals")
            self.assertEqual(self.lib.character(self.ficha["id"])["trajes"], self.ficha["trajes"])
        finally:
            if antes:
                escena.use_custom_file(antes)
            else:
                escena._apply_custom({})
                escena.CUSTOM_STATE["path"] = None

    def test_dialogo_para_cualquier_personaje(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtWidgets import QApplication
        except ImportError:
            self.skipTest("sin PySide6")
        from windows.reentrenar import ElegirFichaDialog
        QApplication.instance() or QApplication([])
        elegida = []
        ventana = ElegirFichaDialog(None, self.lib, [], elegida.append)
        ventana.general.click()
        self.assertEqual(elegida, [""])

    def test_nombre_repetido_y_sin_ropa(self):
        self.assertEqual(t.sumar("Kimono: a, b", "Kimono", ["c", "d"])[1], "Kimono 2")
        with patch.object(gemini, "ve_imagenes", return_value=False), self.assertRaises(ValueError):
            t.agregar(self.lib, self.ficha["id"], foto(), etiquetas("smile", "outdoors"))


if __name__ == "__main__":
    unittest.main()
