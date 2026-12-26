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

    def test_ninguna_zona_se_pierde(self):
        prendas = ("belt black_choker black_jacket black_pantyhose blue_skirt boots brown_boots earrings jacket long_sleeves "
                   "necklace open_jacket pleated_skirt shirt white_shirt").split()
        tags = [t.strip() for t in linea(" ".join(prendas)).split(":")[1].split(",")]
        for hace_falta in ("black_jacket", "white_shirt", "blue_skirt", "pleated_skirt", "black_pantyhose", "brown_boots", "belt"):
            self.assertIn(hace_falta, tags)
        for repetida in ("jacket", "shirt", "boots"):
            self.assertNotIn(repetida, tags)
        self.assertIn("blue_jeans", linea("white_jacket blue_jeans white_shirt"))
        self.assertLess(linea("dress_shirt miniskirt").index("dress_shirt"), 40)

    def test_reentrenar_reemplaza_lo_recortado(self):
        viejo = "Casual con chaqueta: " + ", ".join(sorted("choker earrings jacket open_jacket pom_pom_earrings red_choker red_ribbon "
                                                           "ribbon spaghetti_strap white_jacket".split()))
        nuevo = "Casual con chaqueta: white_jacket, blue_skirt, red_choker"
        self.assertEqual(merge_outfits(viejo, [nuevo]), nuevo)
        self.assertEqual(merge_outfits(viejo, ["Casual con chaqueta: white_jacket, choker"]), viejo)
        suyo = "Casual con chaqueta: red_jacket, jeans"
        self.assertEqual(merge_outfits(suyo, [nuevo]), suyo)

    def test_el_original_es_el_que_mas_usa_en_el_anime(self):
        from puente import imagenes_web as w
        def foto(i, tags, meta=""):
            return {"id": i, "tag_string_general": tags, "tag_string_character": "x", "tag_string_copyright": "o",
                    "tag_string_meta": meta, "tag_string_artist": ""}
        anime = [foto(i, "solo school_uniform white_shirt black_skirt", "anime_screenshot") for i in range(4)]
        fan = [foto(100 + i, "solo maid maid_apron black_dress") for i in range(20)]
        main, otros = w.traje_habitual(anime + fan)
        self.assertEqual(main, "Uniforme escolar")
        self.assertEqual(otros, {f["id"] for f in fan})

    def test_un_disfraz_de_fan_art_no_es_casual(self):
        from unittest.mock import patch
        from puente import imagenes_web as w
        def foto(i, tags, puntos, meta=""):
            return {"id": i, "rating": "g", "score": puntos, "tag_string_general": tags, "tag_string_character": "x",
                    "tag_string_copyright": "obra", "tag_string_meta": meta}
        fotos = [foto(1, "solo strapless_leotard white_jacket fishnet_pantyhose playboy_bunny", 900),
                 foto(2, "solo white_jacket shirt", 500), foto(3, "solo white_jacket blue_skirt white_shirt full_body", 20),
                 foto(4, "solo green_jacket brown_skirt white_shirt", 10, "official_art")]
        with patch.object(w, "_get", side_effect=lambda *_a, **_k: fotos):
            lineas = w.outfit_catalog("x", "obra", pages=1)
        self.assertEqual(lineas, ["Casual con chaqueta: green_jacket, white_shirt, brown_skirt"])

    def test_gemini_mira_los_alternativos(self):
        import tempfile
        from unittest.mock import patch
        from PIL import Image
        from puente import gemini_vision as g
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "trajes.txt").write_text("Casual con chaqueta: white_jacket, choker, red_bow\nKimono: kimono, obi\n", encoding="utf-8")
            Image.new("RGB", (64, 64)).save(d / "danbooru-1.png")
            (d / "danbooru-1.txt").write_text("1girl, white jacket, choker, red bow", encoding="utf-8")
            fila = {"t": 1, "mismo_traje": True, "abrigo": ["white_jacket"], "abajo": ["blue_skirt", "inventada_skirt"],
                    "calzado": ["white_footwear"], "cuello": ["red_choker"], "otros": ["hair_ribbon"], "equivocadas": ["red_bow"]}
            with patch.object(g.gemini, "ver", return_value={"trajes": [fila]}) as ver, \
                    patch.object(g, "validas", side_effect=lambda listas: {t for x in listas for t in x or [] if "inventada" not in t}):
                self.assertEqual(g.revisar_alternativos(d, "Prueba"), ["Casual con chaqueta"])
                self.assertEqual(g.revisar_alternativos(d, "Prueba"), [])   # no gasta otra consulta
                self.assertEqual(ver.call_count, 1)
            casual, kimono = (d / "trajes.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(kimono, "Kimono: kimono, obi")
            for t in ("white_jacket", "blue_skirt", "white_footwear", "red_choker"):
                self.assertIn(t, casual)
            for t in ("red_bow", "inventada", "hair"):
                self.assertNotIn(t, casual)


class ReentrenoConserva(unittest.TestCase):
    def test_los_trajes_que_ya_tenia_quedan(self):
        from windows.entrenamiento import Entrenador
        r = Entrenador.con_trajes_propios("Traje original: white_dress, fur_scarf\nVestido: blue_dress, frills",
                                          "Prisionera: prison_clothes, striped_clothes, chain\nVestido: red_dress, belt")
        self.assertEqual([x.split(":")[0] for x in r.splitlines()], ["Traje original", "Vestido", "Prisionera"])
        r = Entrenador.con_trajes_propios("Traje original: white_dress\nVestido 3: prison_clothes, striped_clothes, chain, cuffs",
                                          "Prisionera: x_(prisoner), prison_clothes, striped_clothes, chain")
        self.assertEqual(r.splitlines()[1], "Prisionera: prison_clothes, striped_clothes, chain, cuffs")

    def test_el_color_vecino_del_ojo_no_se_prohibe(self):
        from puente.diseno_anime import con_ojos
        r = con_ojos({"positivo": "1girl, red_eyes", "negativo": "text"}, [("orange_eyes", 1.2)])
        self.assertNotIn("red_eyes", r["negativo"] + r["positivo"])
        self.assertIn("blue_eyes", con_ojos({"positivo": "1girl, blue_eyes", "negativo": ""}, [("orange_eyes", 1.2)])["negativo"])

class TrajeOficialSinNombre(unittest.TestCase):
    FICHA = {"identidad": "nakiri_ayame, hololive", "loras": [{"nombre": "a.safetensors", "fuerza": 0.8}]}

    def test_saca_el_nombre_y_deja_el_disparador(self):
        from puente.escena import sin_nombre_en_traje_oficial as f
        pos = "1girl, nakiri ayame, nakiri ayame (1st costume), hololive, nakiriayame, (official alternate costume:1.4), (miko:1.4)"
        self.assertEqual(f(pos, self.FICHA), "1girl, hololive, nakiriayame, (miko:1.4)")

    def test_no_toca_lo_demas(self):
        from puente.escena import sin_nombre_en_traje_oficial as f
        normal = "1girl, nakiri ayame, nakiriayame, (black kimono:1.2)"
        self.assertEqual(f(normal, self.FICHA), normal)
        oficial = "1girl, nakiri ayame, (official alternate costume:1.4)"
        self.assertEqual(f(oficial, {**self.FICHA, "loras": []}), oficial)      # sin LoRA el nombre es lo único que hay
        self.assertEqual(f(oficial, {**self.FICHA, "identidad": ""}), oficial)

    def test_el_entrenador_la_agrega(self):
        from puente.sitio_oficial import con_nombres
        lineas, _ = con_nombres([("a", ["miko", "red_skirt"], ["official_alternate_costume"])])
        self.assertEqual(lineas, ["Miko: official_alternate_costume, miko, red_skirt"])


class FormaYFanArt(unittest.TestCase):
    def carpeta(self, con_alas):
        import tempfile
        c = Path(tempfile.mkdtemp())
        for i in range(20):
            (c / f"{i}.png").write_bytes(b"x")
            (c / f"{i}.txt").write_text("1girl, hoodie" + (", angel_wings, halo" if i < con_alas else ""), encoding="utf-8")
        return c

    def test_las_alas_ocasionales_van_a_una_forma(self):
        from windows.entrenamiento import Entrenador
        rasgos = ["blonde_hair", "angel_wings", "(halo:1.1)"]
        fijos, forma = Entrenador.forma_ocasional(rasgos, ["pink_hoodie"], self.carpeta(3))
        self.assertEqual(fijos, ["blonde_hair"])
        self.assertEqual(forma, "Forma de ángel: pink_hoodie, angel_wings, (halo:1.1)")
        self.assertEqual(Entrenador.forma_ocasional(rasgos, [], self.carpeta(18)), (rasgos, ""))
        self.assertEqual(Entrenador.forma_ocasional(rasgos, [], ""), (rasgos, ""))

    def test_sin_mallas_ni_prendas_sueltas(self):
        from windows.entrenamiento import Entrenador
        self.assertEqual(Entrenador.trajes_del_anime(
            "Uniforme escolar: bikini, bow, school_uniform\nVerano: bikini, bikini_skirt, swimsuit\nCasual: bow, hood\n"
            "Invierno casual: white_sweater, brown_shorts, long_sleeves"),
            "Invierno casual: white_sweater, brown_shorts, long_sleeves")


class NombresOficiales(unittest.TestCase):
    def test_distingue_por_lo_que_se_ve(self):
        from puente.sitio_oficial import con_nombres
        lineas, _ = con_nombres([(str(i), p.split(), []) for i, p in enumerate((
            "white_shirt red_jacket track_pants track_jacket", "white_kimono pink_theme boots",
            "white_jacket epaulettes beret", "red_kimono obi", "white_kimono miko red_skirt", "black_jacket black_skirt",
            "white_jacket white_skirt", "see-through panties pajamas slippers"))])
        self.assertEqual([l.split(":")[0] for l in lineas], ["Deportivo", "Kimono rosa", "Uniforme militar", "Kimono rojo",
                         "Miko", "Casual con chaqueta negra", "Casual con chaqueta blanca", "Pijama"])
        self.assertEqual(lineas[-1], "Pijama: pajamas, slippers")

    def test_mismo_color_se_numera(self):
        from puente.sitio_oficial import con_nombres
        lineas, nombres = con_nombres([("a", ["red_kimono"], []), ("b", ["red_kimono", "obi"], [])])
        self.assertEqual(list(nombres.values()), ["Kimono rojo", "Kimono rojo 2"])



if __name__ == "__main__":
    unittest.main()
