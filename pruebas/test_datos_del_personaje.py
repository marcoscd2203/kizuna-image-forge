"""Los datos de un personaje: web oficial, wiki de fans y Gemini como ayuda (pedido del 26-12-2026)."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "entrenador")]

from puente import ficha_gemini, fuentes_extra, gemini, medidas, perfil_web  # noqa: E402

PORTADA = '<a href="/chara/index.html">CHARACTER</a>'
INDICE = '<a href="/chara/alisa.html"><img alt="アリサ"></a><a href="/chara/mariya.html"><img alt="マリヤ"></a><p>公式サイトのメニュー</p>'
MARIYA = INDICE + '<h2>マリヤ</h2><p>いつもはふわふわとした天然っぽい言動が目立つが、優しく包容力に溢れたお姉さん。身長：160cm</p><img src="/img/mariya_stand.png">'
ALISA = INDICE + '<h2>アリサ</h2><p>孤高のお姫様。成績優秀なハーフの女の子で、とにかく負けず嫌いな性格。</p><img src="/img/alisa_stand.png">'
WEB = {"https://x.jp/": PORTADA, "https://x.jp/chara/index.html": INDICE, "https://x.jp/chara/mariya.html": MARIYA,
       "https://x.jp/chara/alisa.html": ALISA}


def pagina(url, timeout=0):
    if url not in WEB:
        raise OSError("404")
    return WEB[url], url


class DatosDelPersonaje(unittest.TestCase):
    def test_la_ficha_oficial_sale_de_su_propia_pagina(self):
        with patch.object(fuentes_extra, "_page", side_effect=pagina):
            texto = fuentes_extra.official_profile("https://x.jp/", ["Mariya Kujou"], "マリヤ")
        self.assertIn("包容力", texto)
        self.assertNotIn("孤高", texto)
        self.assertNotIn("メニュー", texto)
        self.assertEqual(medidas.leer_medidas(texto).get("altura"), 160)
        self.assertEqual(set(perfil_web.rasgos(texto)), {"despreocupada", "amable", "cariñosa"})

    def test_las_imagenes_oficiales_son_las_suyas(self):
        with patch.object(fuentes_extra, "_page", side_effect=pagina), patch.object(fuentes_extra, "_text", side_effect=OSError):
            filas = str(fuentes_extra.official_images("https://x.jp/", ["Mariya Kujou"], "マリヤ"))
        self.assertIn("mariya_stand.png", filas)
        self.assertNotIn("alisa_stand.png", filas)

    def test_otra_romanizacion_es_el_mismo_personaje(self):
        palabras = {"mariya", "mikhailovna", "kujou"}
        self.assertTrue(medidas._mismo_nombre(palabras, "Maria Mikhailovna Kujou"))
        self.assertFalse(medidas._mismo_nombre(palabras, "Alisa Mikhailovna Kujou"))
        self.assertFalse(medidas._mismo_nombre({"akemi", "kujou"}, "Alisa Kujou"))
        self.assertEqual(medidas._subdominios(["Alya Sometimes Hides Her Feelings in Russian", "Roshidere"])[0], "roshidere")

    def test_un_numero_de_gemini_vale_solo_si_esta_en_una_pagina(self):
        datos = {"medidas": {"altura": 160, "busto": 88}}
        m = ficha_gemini.comprobar(datos, [("https://x.fandom.com/wiki/Mariya", "Mariya. Height 160 cm (5'3)")])
        self.assertEqual(m["altura"], 160)
        self.assertNotIn("busto", m)            # ninguna página lo dice: se descarta
        self.assertNotIn("estimadas", m)
        otra = ficha_gemini.comprobar(datos, [("https://blog.example.org/m", "Mariya. Height 160 cm")])
        self.assertEqual(otra["estimadas"], ["altura"])   # publicada, pero ni oficial ni wiki: aproximada

    def test_lo_que_dice_gemini_se_compara_con_la_wiki(self):
        respuesta = {"content": {"parts": [{"text": '{"nombres": ["Mariya Kujou"], "wiki": "https://x.fandom.com/wiki/Mariya", "altura": 160, '
                     '"busto": 99, "personalidad": ["amable", "cruel"], "detalles": ["mole_under_eye", "fang"], "trajes_anime": '
                     '["Kimono: pink_kimono, obi", "Pirata: eyepatch, tricorne"]}'}]}}
        wiki = "Mariya Kujou. Height: 160 cm. She is kind. She has a mole under her eye and wears a pink kimono with an obi."
        with patch.object(gemini, "resultados_web", return_value=[]), patch.object(gemini, "_pedir", return_value=respuesta), \
                patch.object(ficha_gemini, "_pagina_fandom", return_value=(wiki, "https://x.fandom.com/wiki/Mariya")), \
                patch.object(ficha_gemini, "_pagina", return_value=""):
            h = ficha_gemini.completar({"oficial": "https://x.jp/"}, "Mariya Kujou", "Y")
        self.assertEqual(h["medidas"]["altura"], 160)
        self.assertNotIn("busto", h["medidas"])
        self.assertEqual(h["detalles"], ["mole_under_eye"])
        self.assertEqual(h["trajes_anime"], ["Kimono: pink_kimono, obi"])
        self.assertNotIn("cruel", h["personalidad"].lower())
        self.assertIn("amable", h["personalidad"].lower())

    def test_gemini_no_pisa_lo_publicado_ni_inventa_colores(self):
        respuesta = {"content": {"parts": [{"text": '{"nombres": [], "altura": 175, "personalidad": ["amable"], "sitio_oficial": '
                     '"no es una web", "detalles": ["pink eyes", "blonde hair", "large breasts", "side braid"]}'}]}}
        previo = {"medidas": {"altura": 160, "fuente": "Oficial · https://x.jp/"}, "personalidad": "Dulce.", "fuentes": []}
        with patch.object(gemini, "resultados_web", return_value=[]), patch.object(gemini, "_pedir", return_value=respuesta):
            hecho = ficha_gemini.completar(previo, "X", "Y")
        self.assertEqual(hecho["medidas"]["altura"], 160)
        self.assertNotIn("detalles", hecho)     # sin una página que lo diga, nada de Gemini entra
        self.assertNotIn("amable", hecho["personalidad"].lower())
        self.assertTrue(hecho["personalidad"].startswith("Dulce"))


class RestosDelTraje(unittest.TestCase):
    """La fuerza para cambiar de ropa: tiene que irse el traje propio, no solo aparecer el nuevo."""

    class WD:
        nombres = ["blue_dress", "red_bow", "jacket"]

        def probabilidades(self, imagen):
            return imagen

    def medir(self, tabla):
        import obediencia
        prueba = ("ropa", [], [{"blue_dress"}], ["red_bow"])
        return obediencia.medir(lambda f, i: tabla.get(f, (0.9, 0.0, 0.0)), self.WD(), [prueba], 1.0, lambda t: None)["ropa"]

    def test_baja_hasta_que_se_va_el_mono(self):
        con_mono = (0.9, 0.8, 0.0)
        self.assertEqual(self.medir({1.0: con_mono, 0.85: con_mono}), 0.7)

    def test_si_no_se_va_nunca_queda_la_primera_que_muestra_el_cambio(self):
        self.assertEqual(self.medir({f: (0.9, 0.8, 0.0) for f in (1.0, .85, .7, .6, .5, .4, .3, .16)}), 1.0)

    def test_sin_verse_el_cambio_sigue_en_cero(self):
        self.assertEqual(self.medir({f: (0.0, 0.0, 0.0) for f in (1.0, .85, .7, .6, .5, .4, .3, .16)}), 0.0)


if __name__ == "__main__":
    unittest.main()
