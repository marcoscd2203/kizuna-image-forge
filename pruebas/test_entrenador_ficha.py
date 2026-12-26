"""La ficha que arma el entrenador no se contradice: un traje, un color y un largo de pelo, sin gestos como prendas.

No entrena ni usa la placa. Se corre con: python -m unittest pruebas.test_entrenador_ficha
"""
import argparse
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import entrenar_lora as el  # noqa: E402

UNIFORME = "white_shirt, collared_shirt, red_bowtie, grey_jacket, black_skirt, pleated_skirt, black_socks, loafers"
CALLE = "yellow_shirt, short_sleeves, blue_pants, sneakers, hood"


class Ficha(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.o = argparse.Namespace(disparador="suouyuki", base_texto="1girl", notas=[])

    def imagen(self, nombre, texto):
        m = Path(self.tmp.name) / f"{nombre}.png"
        m.with_suffix(".txt").write_text("1girl, solo, white_background, " + texto, encoding="utf-8")
        return m

    def ropa(self, muestras):
        with contextlib.redirect_stdout(io.StringIO()):
            return set(el.ropa_del_diseno(self.o, muestras))

    def test_dos_trajes_no_se_suman(self):
        calle, uniforme = self.imagen("oficial-web-a", CALLE), self.imagen("oficial-web-b", UNIFORME)
        fan = [self.imagen(f"danbooru-{i}", UNIFORME) for i in range(4)]
        ropa = self.ropa([calle, uniforme, *fan])
        self.assertIn("black_skirt", ropa)
        self.assertFalse(ropa & {"blue_pants", "sneakers", "yellow_shirt"})

    def test_dos_imagenes_del_mismo_traje_se_suman(self):
        a = self.imagen("oficial-web-a", UNIFORME)
        b = self.imagen("oficial-web-b", UNIFORME.replace("loafers", "brown_footwear"))
        self.assertLessEqual({"loafers", "brown_footwear", "black_skirt"}, self.ropa([a, b]))

    def test_una_sola_imagen(self):
        self.assertIn("sneakers", self.ropa([self.imagen("oficial-web-a", CALLE)]))

    def test_el_negro_cuenta_como_color(self):
        oficiales = ["black_hair, long_hair", "brown_hair, long_hair"]
        salida = el.etiquetas_comunes(oficiales + ["black_hair, long_hair"] * 8, "x", oficiales)
        self.assertIn("black_hair", salida)
        self.assertNotIn("brown_hair", salida)

    def test_con_mechas_quedan_los_dos_colores(self):
        textos = ["brown_hair, black_hair, two-tone_hair"] * 6
        self.assertLessEqual({"brown_hair", "black_hair"}, set(el.etiquetas_comunes(textos, "x", textos[:3])))

    def test_el_color_oficial_le_gana_al_fan_art(self):
        oficiales = ["purple_hair, purple_eyes"] * 2
        salida = el.etiquetas_comunes(oficiales + ["black_hair, red_eyes"] * 9, "x", oficiales)
        self.assertLessEqual({"purple_hair", "purple_eyes"}, set(salida))
        self.assertFalse({"black_hair", "red_eyes"} & set(salida))

    def test_los_rasgos_salen_de_la_imagen_del_traje_principal(self):
        calle, uniforme = self.imagen("oficial-web-a", CALLE), self.imagen("oficial-web-b", UNIFORME)
        fan = [self.imagen(f"danbooru-{i}", UNIFORME) for i in range(4)]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual([uniforme], el.refs_del_traje(self.o, [calle, uniforme, *fan]))
            otra = self.imagen("oficial-web-c", UNIFORME)
            self.assertEqual([uniforme, otra], el.refs_del_traje(self.o, [uniforme, otra, *fan]))

    def test_un_solo_largo_de_pelo(self):
        textos = ["medium_hair, blue_hair"] * 5 + ["medium_hair, long_hair, blue_hair"] * 6 + ["long_hair, blue_hair"] * 2
        salida = el.etiquetas_comunes(textos, "x")
        self.assertIn("medium_hair", salida)
        self.assertNotIn("long_hair", salida)

    def test_largo_y_muy_largo_no_se_contradicen(self):
        self.assertEqual(["long_hair", "very_long_hair"], el.un_largo_de_pelo(["long_hair", "very_long_hair"], []))

    def test_gestos_no_son_rasgos_ni_ropa(self):
        gestos = ["skirt_hold", "floating_hair", "v-shaped_eyebrows", "dress_lift", "adjusting_eyewear", "breasts"]
        rasgos, ropa = el.rasgos_y_ropa([*gestos, "black_hair", "black_skirt", "thick_eyebrows", "short_eyebrows",
                                         "medium_breasts"])
        self.assertEqual(["black_hair", "thick_eyebrows", "short_eyebrows", "medium_breasts"], rasgos)
        self.assertEqual(["black_skirt"], ropa)

    def test_lo_que_el_traje_deja_ver_va_con_la_ropa(self):
        rasgos, ropa = el.rasgos_y_ropa(["black_hair", "very_long_hair", "hair_bow", "petite", "medium_breasts", "navel",
                                         "see-through", "bare_shoulders", "armored_dress"])
        self.assertEqual(rasgos, ["black_hair", "very_long_hair", "hair_bow", "petite", "medium_breasts"])
        self.assertEqual(ropa, ["navel", "see-through", "bare_shoulders", "armored_dress"])

    def test_la_prenda_con_color_reemplaza_a_la_generica(self):
        _, ropa = el.rasgos_y_ropa(["pantyhose", "white_pantyhose", "pants", "blue_pants"])
        self.assertEqual(["white_pantyhose", "blue_pants"], ropa)


class FlorDelPelo(unittest.TestCase):
    def test_la_flor_lleva_su_color(self):
        con = ["1girl, hair_flower, red_flower"] * 9 + ["1girl, hair_flower"] * 27 + ["1girl, hair_flower, pink_flower"]
        r = el.flor_con_color(["brown_hair", "hair_flower"], con)
        self.assertEqual(r, ["brown_hair", "red hair flower"])
        self.assertIn("red hair flower", el.rasgos_y_ropa(r)[0])
        for dudoso in (["hair_flower, red_flower"], ["hair_flower, red_flower"] * 3 + ["hair_flower, pink_flower"] * 2, ["red_flower"] * 9):
            self.assertEqual(el.flor_con_color(["hair_flower"], dudoso), ["hair_flower"])


if __name__ == "__main__":
    unittest.main()
