"""AniList siempre contesta algo: solo vale si es el personaje buscado."""
import json
import unittest
from unittest import mock

from puente import medidas, perfil_web
from puente.medidas import es_el_mismo

EREN = {"full": "Eren Yeager", "native": "エレン・イェーガー", "alternative": ["Eren Jaeger"]}
TITAN = ["Shingeki no Kyojin", "Attack on Titan"]


class MismoPersonaje(unittest.TestCase):
    def test_los_que_no_son(self):
        self.assertFalse(es_el_mismo("Ani", "xai_(company)", EREN, TITAN))
        self.assertFalse(es_el_mismo("Yuki (Animates)", "Animates", {"full": "Yuki Souma"}, ["Fruits Basket"]))
        self.assertFalse(es_el_mismo("Yuki", "", {"full": "Yuki Souma"}, ["Fruits Basket"]))

    def test_los_que_si(self):
        self.assertTrue(es_el_mismo("Karuizawa Kei", "youkoso_jitsuryoku_shijou_shugi_no_kyoushitsu_e", {"full": "Kei Karuizawa"},
                                    ["Youkoso Jitsuryoku Shijou Shugi no Kyoushitsu e"]))
        self.assertTrue(es_el_mismo("Rem", "Re:Zero", {"full": "Rem"}, ["Re:ZERO -Starting Life in Another World-"]))
        self.assertTrue(es_el_mismo("Raphiel Shiraha Ainsworth", "", {"full": "Raphiel Shiraha Ainsworth"}, []))
        self.assertTrue(es_el_mismo("Rana Kaname", "", {"full": "Rāna Kaname"}, []))

    def test_las_medidas_y_el_perfil_no_lo_usan(self):
        respuesta = json.dumps({"data": {"Character": {"name": EREN, "description": "He is impulsive. Height: 183 cm",
                                                       "media": {"nodes": [{"title": {"english": TITAN[1]}, "synonyms": []}]}}}})
        with mock.patch.object(medidas, "_pedir", return_value=respuesta):
            self.assertEqual(medidas._anilist("Ani", "xai_(company)"), ({}, [], ""))
        pedidas = []

        def wikis(titulos):
            pedidas.append(list(titulos))
            return []

        def pedir(url, *a, **k):
            if "anilist" in url:
                return respuesta
            raise OSError("sin red")
        with mock.patch.object(perfil_web, "_pedir", side_effect=pedir), mock.patch.object(perfil_web, "_wikis_fandom", side_effect=wikis), \
                mock.patch.object(perfil_web, "_otras_wikis", return_value=[]), mock.patch.object(perfil_web, "_de_wikipedia", return_value=("", "")), \
                mock.patch("puente.fuentes_extra.resolve", side_effect=OSError("sin red")):
            self.assertEqual(perfil_web.textos("Ani", "xai_(company)"), [])
        self.assertEqual(pedidas, [["xai (company)"]])


if __name__ == "__main__":
    unittest.main()
