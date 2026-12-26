"""Reentrenar no puede cambiar a un personaje por otro que se llama igual (Yuki, 26-12-2026)."""
import tempfile
import unittest
from pathlib import Path

from puente.mismo_personaje import ajenas, busqueda, es_otro
from windows.entrenamiento import Entrenador, imagenes

YUKI = "1girl, solo, adult, (aqua eyes:1.3), blonde hair, (long hair:1.1), (pink hair ribbon:1.2)"
CHICO = "1boy, male_focus, grey_hair, grey_eyes, short_hair"
ELLA = "1girl, blonde_hair, blue_eyes, braid"


class MismoPersonaje(unittest.TestCase):
    def test_reconoce_al_otro(self):
        self.assertTrue(es_otro(YUKI, CHICO))
        self.assertTrue(es_otro(YUKI, "1girl, black_hair"))
        self.assertFalse(es_otro(YUKI, ELLA))

    def test_asami_pelirroja_no_entra_en_yuki(self):
        # aparece en la cuenta oficial de Yuki, pero es otra (pedido del 26-12-2026)
        asami = "1girl, solo, red_hair, long_hair, yellow_eyes, blue_flower"
        self.assertEqual(ajenas(YUKI, {"asami": asami, **{str(i): ELLA for i in range(9)}}), ["asami"])

    def test_un_color_vecino_no_es_otro(self):
        self.assertFalse(es_otro(YUKI, "1girl, light_brown_hair"))
        self.assertFalse(es_otro("1girl, (dark purple hair:1.1)", "1girl, black_hair"))
        self.assertFalse(es_otro("1girl, black_hair, (red_inner_hair:1.1)", "1girl, red_hair"))

    def test_sin_datos_no_acusa(self):
        self.assertIsNone(es_otro(YUKI, "1girl, hat, dress"))
        self.assertIsNone(es_otro("1girl, dress", ELLA))

    def test_manda_la_ficha_salvo_que_la_etiqueta_pruebe_quien_es(self):
        mitad = {f"e{i}": ELLA for i in range(5)} | {f"o{i}": CHICO for i in range(5)}
        self.assertEqual(len(ajenas(YUKI, mitad)), 5)   # el caso real: 30 de 60
        self.assertEqual(len(ajenas(YUKI, mitad, segura=True)), 5)
        self.assertEqual(ajenas(YUKI, {str(i): CHICO for i in range(8)} | {"x": ELLA}, segura=True), [])

    def test_busca_con_los_rasgos_de_la_ficha(self):
        self.assertEqual(busqueda(YUKI + ", (side braid:1.2)"), "blonde hair side braid")
        self.assertEqual(busqueda(""), "")

    def carpeta(self, d, otros, suyas, del_usuario=0):
        for i, texto in enumerate([CHICO] * otros + [ELLA] * suyas):
            (Path(d) / f"web-{i:02}.png").write_bytes(b"x")
            (Path(d) / f"web-{i:02}.txt").write_text(texto, encoding="utf-8")
        for i in range(del_usuario):
            (Path(d) / f"referencia-usuario-{i}.png").write_bytes(b"x")
            (Path(d) / f"referencia-usuario-{i}.txt").write_text(CHICO, encoding="utf-8")

    def probar(self, d, ficha=YUKI):
        t = object.__new__(Entrenador)
        t._etapa = lambda *a, **k: None
        t._apartar_ajenas({"ficha": {"positivo": ficha}} if ficha else {}, d, "Yuki")
        return len(imagenes(Path(d)))

    def test_no_entrena_a_otro_y_no_borra_nada(self):
        with tempfile.TemporaryDirectory() as d:
            self.carpeta(d, 30, 3)
            self.assertEqual(self.probar(d), 3)
            self.assertEqual(len(imagenes(Path(d) / "otro-personaje")), 30)

    def test_con_las_suyas_alcanza(self):
        with tempfile.TemporaryDirectory() as d:
            self.carpeta(d, 30, 14)
            self.assertEqual(self.probar(d), 14)

    def test_las_del_usuario_nunca_se_apartan(self):
        with tempfile.TemporaryDirectory() as d:
            self.carpeta(d, 30, 13, del_usuario=2)
            self.assertEqual(self.probar(d), 15)

    def test_un_personaje_nuevo_no_se_toca(self):
        with tempfile.TemporaryDirectory() as d:
            self.carpeta(d, 30, 0)
            self.assertEqual(self.probar(d, ficha=""), 30)


if __name__ == "__main__":
    unittest.main()
