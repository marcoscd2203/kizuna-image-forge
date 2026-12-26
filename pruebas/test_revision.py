"""Las correcciones que se hacían a mano después de entrenar (Takanashi Kiara y Hakos Baelz, 23-12-2026)."""
import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "entrenador")]
import entrenar_lora as el  # noqa: E402
import revision  # noqa: E402


class Pelo(unittest.TestCase):
    def test_una_prenda_no_borra_el_color_del_pelo(self):
        t = ["orange_hair", "green_hair", "gradient_hair", "green_bow", "green_choker"]
        self.assertIn("green_hair", el.sin_colores_repetidos(t))
        self.assertIn("green_hair", el.ordenar(["1girl", "solo", *t]))

    def test_la_mecha_que_ya_lo_nombra_si(self):
        self.assertNotIn("red_hair", el.sin_colores_repetidos(["white_hair", "red_hair", "streaked_hair", "red_streaks"]))
        self.assertNotIn("blue_hair", el.sin_colores_repetidos(["white_hair", "blue_hair", "colored_inner_hair", "blue inner hair"]))
        # Moona: violeta por fuera, rubia por dentro, con el rubio primero en la lista
        self.assertEqual(["purple_hair", "colored_inner_hair", "blonde inner hair"], el.sin_colores_repetidos(
            ["blonde_hair", "purple_hair", "colored_inner_hair", "blonde inner hair"]))
        self.assertEqual("purple", el.tono_de((128, 104, 190)))
        self.assertEqual("", el.tono_de((200, 200, 205)))
        moona = [{"blonde_hair", "purple_hair", "long_hair", "colored_inner_hair"}] * 3 + [{"blonde_hair", "purple_hair", "blue_hair"}]
        self.assertEqual("yellow", el.interior_por_descarte(moona, "purple"))
        self.assertEqual("", el.interior_por_descarte(moona, "red"))

    def test_el_segundo_color_va_en_las_puntas(self):
        rasgos, _ = el.rasgos_y_ropa(["long_hair", "orange_hair", "green_hair", "gradient_hair", "green_bow"])
        self.assertIn("(green hair tips:1.1)", rasgos)
        self.assertNotIn("green_hair", rasgos)
        self.assertEqual(el.puntas_con_color(["red_hair", "white_hair", "streaked_hair"]), ["red_hair", "white_hair", "streaked_hair"])


class Rasgos(unittest.TestCase):
    def test_sombreros_y_plumas_son_ropa_y_el_fuego_nada(self):
        rasgos, ropa = el.rasgos_y_ropa(["multiple_hats", "feathers", "fire", "feather_hair_ornament", "fox_ears"])
        self.assertEqual(rasgos, ["feather_hair_ornament", "fox_ears"])
        self.assertEqual(ropa, ["multiple_hats", "feathers"])

    def negados(self, oficial, fan):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            def imagen(nombre, texto):
                m = Path(d) / f"{nombre}.png"
                m.with_suffix(".txt").write_text("1girl, solo, white_background, " + texto, encoding="utf-8")
                return m
            muestras = [imagen("oficial-web-a", oficial), *(imagen(f"danbooru-{i}", fan) for i in range(4))]
            o = argparse.Namespace(disparador="x", base_texto="1girl", notas=[], etiquetas=["green_bow", "red_bow"])
            el.ficha_fiel(o, muestras)
            return o.ropa_negativo

    def test_el_mono_del_color_de_la_gargantilla_es_oficial(self):
        negados = self.negados("black_bow, green_choker, shirt", "green_bow, red_bow, shirt")
        self.assertNotIn("green_bow", negados)
        self.assertIn("red_bow", negados)


class Ojos(unittest.TestCase):
    def test_un_solo_color_tambien_con_gris(self):
        self.assertEqual(el.sin_ojos_repetidos(["blue_eyes", "closed_eyes", "grey_eyes"]), ["blue_eyes", "closed_eyes"])
        self.assertEqual(len(el.sin_ojos_repetidos(["blue_eyes", "grey_eyes", "heterochromia"])), 3)


class Etiqueta(unittest.TestCase):
    def test_una_etiqueta_vacia_pasa_a_la_vigente(self):
        from unittest import mock
        from puente import refinador
        cuentas = {"watson_amelia": 7570, "shirakami_fubuki": 16696}

        def get(url, params, **_):
            if "aliases" in url:
                return []
            return [{"name": params["search[name]"], "post_count": cuentas.get(params["search[name]"], 0)}]
        with mock.patch.object(refinador, "_get", get):
            self.assertEqual(refinador.current_tag("amelia_watson"), "watson_amelia")
            self.assertEqual(refinador.current_tag("shirakami_fubuki"), "shirakami_fubuki")
            self.assertEqual(refinador.current_tag("nadie_asi"), "nadie_asi")
        with mock.patch.object(refinador, "_get", side_effect=OSError):
            self.assertEqual(refinador.current_tag("amelia_watson"), "amelia_watson")

    def test_el_gorro_y_el_reloj_de_amelia_son_ropa(self):
        traje = ["deerstalker", "pocket_watch", "brown_capelet"]
        self.assertEqual(el.rasgos_y_ropa(["bob_cut", "magnifying_glass", *traje]), (["bob_cut"], traje))


class Etiquetador:
    nombres = ["mouse_ears", "mouse_tail", "red_hair"]

    def probabilidades(self, imagen):
        return imagen


class Revision(unittest.TestCase):
    RASGOS = ["medium_breasts", "mouse_ears", "mouse_tail", "red_hair", "(blue_eyes:1.3)"]

    def correr(self, pintar):
        return revision.revisar(pintar, Etiquetador(), self.RASGOS, lambda t: None)

    def test_sin_perdidas_no_toca_nada(self):
        imagenes, refuerzo = self.correr(lambda r: [[.9, .9, .9]] * 3)
        self.assertEqual((len(imagenes), refuerzo), (3, []))

    def test_refuerza_lo_que_se_pierde_y_mejora(self):
        _, refuerzo = self.correr(lambda r: [[.9, .8 if "(mouse_tail:1.2)" in r else .1, .9]] * 3)
        self.assertEqual(refuerzo, ["mouse_tail"])
        con = revision.con_peso(self.RASGOS, refuerzo)
        self.assertIn("(mouse_tail:1.2)", con)
        self.assertEqual(revision.sin_peso(con, refuerzo), self.RASGOS)

    def test_si_no_mejora_o_pierde_otro_queda_como_estaba(self):
        self.assertEqual(self.correr(lambda r: [[.9, .1, .9]] * 3)[1], [])
        self.assertEqual(self.correr(lambda r: [[.1, .8, .9] if "(mouse_tail:1.2)" in r else [.9, .1, .9]] * 3)[1], [])


class Listado(unittest.TestCase):
    def test_las_pruebas_se_listan_y_se_abren(self):
        from windows.entrenamiento import Entrenador
        with tempfile.TemporaryDirectory() as d:
            job = Path(d) / "20261224-baelz"
            job.mkdir()
            for n in ("muestra.png", "prueba-casual-1.png"):
                (job / n).write_bytes(b"x")
            (job / "trabajo.json").write_text(json.dumps({"nombre": "Baelz"}), encoding="utf-8")
            (job / "resultado.json").write_text(json.dumps({"ok": True, "muestra": "muestra.png", "pruebas": ["prueba-casual-1.png"]}), encoding="utf-8")
            t = Entrenador.__new__(Entrenador)
            t.jobs, t.trabajo = Path(d), lambda: job
            t.comparacion = lambda n: None
            lista = t.muestras()
            self.assertEqual([p["nombre"] for p in lista], ["Baelz", "Baelz · casual 1"])
            self.assertEqual(t.muestra(lista[1]["id"]), job / "prueba-casual-1.png")
            self.assertIsNone(t.muestra("..@prueba-casual-1"))
            self.assertIsNone(t.muestra("20261224-baelz@prueba-../x"))


if __name__ == "__main__":
    unittest.main()
