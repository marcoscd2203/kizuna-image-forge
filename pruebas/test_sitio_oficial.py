"""Los trajes de la página oficial (pedido del 24-12-2026 con Momosuzu Nene)."""
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "entrenador")]
from puente import sitio_oficial as so  # noqa: E402


def dibujo():
    imagen = Image.new("RGBA", (600, 900), (0, 0, 0, 0))
    imagen.paste((200, 80, 40, 255), (100, 100, 500, 800))
    salida = io.BytesIO()
    imagen.save(salida, "PNG")
    return salida.getvalue()


class Pagina(unittest.TestCase):
    def test_direccion(self):
        self.assertEqual(so.direcciones("momosuzu_nene", "hololive")[0], so.BASE + "momosuzu-nene/")
        self.assertEqual(so.direcciones("ninomae_ina'nis", "hololive")[0], so.BASE + "ninomae-inanis/")
        self.assertEqual(so.direcciones("hatsune_miku", "vocaloid"), [])
        self.assertEqual(so.direcciones("shirakami_fubuki_(new_year)", "hololive"), [])

    def test_orden_y_solo_del_sitio(self):
        html = ('<img src="https://hololive.hololivepro.com/a/N_pr-img_01.webp"><img src="/a/N_pr-img_09.webp">'
                '<img src="https://hololive.hololivepro.com/a/N_pr-img_01.webp"><img src="https://otro.com/N_pr-img_02.webp">')
        self.assertEqual([u.rsplit("_", 1)[1] for u in so.ilustraciones(html)], ["01.webp", "09.webp"])

    def test_fondo_blanco_y_una_sola_vez(self):
        html = b'<img src="/a/N_pr-img_01.webp"><img src="/a/N_pr-img_02.webp">'
        with tempfile.TemporaryDirectory() as d, mock.patch.object(
                so, "_bajar", side_effect=lambda url, limite=0: html if url.endswith("/") else dibujo()) as bajar:
            archivos = so.bajar_trajes(d, "momosuzu_nene", "hololive")
            self.assertEqual([a.name for a in archivos], ["01.png", "02.png"])
            with Image.open(archivos[0]) as imagen:
                self.assertEqual(imagen.convert("RGB").getpixel((1, 1)), (255, 255, 255))
            veces = bajar.call_count
            self.assertEqual(len(so.bajar_trajes(d, "momosuzu_nene", "hololive")), 2)
            self.assertEqual(bajar.call_count, veces)

    def test_nombres(self):
        lineas, _ = so.con_nombres([("a", ["black_dress", "white_apron"], ["maid"]), ("b", ["blue_hakama"], ["kimono"]),
                                    ("c", ["yellow_kimono"], [])])
        self.assertEqual([l.split(":")[0] for l in lineas], ["Mucama", "Kimono", "Kimono amarillo"])


class TrajePrincipal(unittest.TestCase):
    def elegir(self, imagenes):
        import entrenar_lora as el
        with tempfile.TemporaryDirectory() as d:
            rutas = []
            for nombre, texto in imagenes:
                ruta = Path(d) / f"{nombre}.png"
                ruta.with_suffix(".txt").write_text(texto, encoding="utf-8")
                rutas.append(ruta)
            o = types.SimpleNamespace(disparador="x", base_texto="")
            fuente = [r for r in rutas if r.stem.startswith(("oficial-web-", "captura-"))]
            return [m.stem for m in el.un_solo_traje(o, fuente, rutas)[0]]

    def test_cada_traje_con_su_peinado(self):
        base = ["long_hair", "very_long_hair", "purple_hair"]
        self.assertEqual(["short_hair"], so.peinado(["short_hair", "purple_hair", "glasses"], base))
        self.assertEqual(["twin_braids", "hair_flower"], so.peinado(["long_hair", "braid", "twin_braids", "hair_flower"], base))
        self.assertEqual([], so.peinado(["absurdly_long_hair", "purple_hair"], base))
        lineas, _ = so.con_nombres([("a.png", ["kimono"], ["kimono", "long_hair", "ponytail"])], base)
        self.assertEqual(["Kimono: kimono, ponytail"], lineas)

    def test_el_peinado_del_traje_le_gana_al_de_la_ficha(self):
        from puente import escena
        ficha = "1girl, adult, purple hair, very long hair, purple eyes"
        def con(ropa):
            return escena.condition_scene(ficha, "", {"ropa": escena.CUSTOM_OUTFIT, escena.CUSTOM_KEY: ropa}, 1, "black_shirt", ficha)[0]
        self.assertNotIn("very long hair", con("purple_jacket, short_hair").replace("_", " "))
        self.assertIn("purple hair", con("purple_jacket, short_hair").replace("_", " "))
        self.assertIn("very long hair", con("purple_jacket").replace("_", " "))
        ficha += ", double bun, two side up"   # Nene con la cola al costado
        self.assertNotIn("two side up", con("green_jacket, side_ponytail").replace("_", " "))
        self.assertIn("two side up", con("green_jacket").replace("_", " "))

    def test_manda_la_pagina_oficial(self):
        self.assertEqual(self.elegir([("captura-1", "blue_jacket, blue_skirt, white_shirt"),
                                      ("captura-2", "blue_jacket, blue_skirt, white_shirt"),
                                      ("oficial-web-principal-01", "white_hoodie, black_shorts")]), ["oficial-web-principal-01"])

    def test_sin_mayoria_decide_el_dataset(self):
        otras = [(f"danbooru-{i}", "white_hoodie, black_shorts, blue_neckerchief") for i in range(12)]
        self.assertEqual(self.elegir([("captura-1", "blue_jacket, grey_skirt, white_shirt, white_gloves"),
                                      ("captura-2", "green_skirt, white_shirt, beret, white_gloves, black_pantyhose"),
                                      ("captura-3", "white_hoodie, black_shorts, blue_neckerchief"),
                                      ("captura-4", "red_kimono, obi"), ("captura-5", "wedding_dress, bridal_veil"),
                                      *otras]), ["captura-3"])


if __name__ == "__main__":
    unittest.main()
