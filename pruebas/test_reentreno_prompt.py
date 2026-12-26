"""Al reentrenar, el prompt de la ficha se rehace con la ropa nueva y los trajes con nombre viejo se ordenan."""
import ast
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from puente import danbooru
from puente.etiquetas import with_rating
from puente.imagenes_web import renombrar_viejos
from windows import entrenamiento
from windows.entrenamiento import Entrenador


class Biblioteca:
    def __init__(self, entry):
        self.entry = entry

    def characters(self):
        return [self.entry]

    def character(self, ident):
        return dict(self.entry)

    def save_character(self, entry):
        self.entry = entry
        return entry

    def portrait_path(self, entry):
        return "retrato.png"


class Reentreno(unittest.TestCase):
    def asignar(self, ropa_nueva, danbooru_viejo):
        ficha = {"id": "a", "nombre": "Alisa", "identidad": "", "negativo": "", "trajes": "", "notas": "",
                 "positivo": "1girl, adult, alisa, white_hair", "ropa": "grey_jacket", "ropa_negativo": "",
                 "danbooru": danbooru_viejo, "loras": [{"nombre": "Alisa.safetensors", "fuerza": 0.45}]}
        biblio = Biblioteca(ficha)
        with tempfile.TemporaryDirectory() as tmp:
            info = {"ficha": "a", "archivo": "Alisa.safetensors", "fuerza": 0.4, "disparador": "alisa", "nombre": "Alisa",
                    "carpeta": tmp, "rasgos": ["white_hair"], "ropa": ropa_nueva}
            (Path(tmp) / "medidas.json").write_text('{"altura": 170}', encoding="utf8")
            with mock.patch.object(danbooru, "build", lambda name, *t, **k: (danbooru.offline(*t), [])), \
                    mock.patch("puente.imagenes_web.character_source", lambda *_: None), \
                    mock.patch.object(Entrenador, "diseno_del_anime"), \
                    mock.patch.object(Entrenador, "poner_retrato", return_value=True):
                mensaje = Entrenador.asignar(info, biblio, lambda: None)
        self.assertIn("Asignada", mensaje)
        return biblio.entry

    def yuki(self, rasgos, identidad=""):
        ficha = {"id": "a", "nombre": "Yuki", "identidad": "", "negativo": "", "trajes": "", "notas": "", "ropa": "white_shirt",
                 "positivo": "1girl, adult, yuki, blonde hair, (aqua eyes:1.3), (side braid:1.2)", "ropa_negativo": "",
                 "danbooru": "", "medidas": {"altura": 157}, "loras": [{"nombre": "Yuki.safetensors", "fuerza": 0.45}]}
        biblio = Biblioteca(ficha)
        with tempfile.TemporaryDirectory() as tmp:
            info = {"ficha": "a", "archivo": "Yuki.safetensors", "fuerza": 0.5, "disparador": "yuki", "nombre": "Yuki", "carpeta": tmp,
                    "rasgos": rasgos, "ropa": ["grey_sweater", "white_shirt"], "identidad": identidad, "negativo": "large_breasts"}
            with mock.patch.object(danbooru, "build", lambda name, *t, **k: (danbooru.offline(*t), [])), \
                    mock.patch("puente.imagenes_web.character_source", lambda *_: None), \
                    mock.patch.object(Entrenador, "diseno_del_anime"), \
                    mock.patch.object(Entrenador, "poner_retrato", return_value=True):
                Entrenador.asignar(info, biblio, lambda: None)
        return biblio.entry

    def test_otro_que_se_llama_igual_no_cambia_la_ficha(self):
        entry = self.yuki(["grey_hair", "grey_eyes", "short_hair", "male_focus"])
        for bien in ("blonde hair", "aqua eyes", "side braid"):
            self.assertIn(bien, entry["positivo"])
        for mal in ("grey", "male_focus"):
            self.assertNotIn(mal, entry["positivo"])
        self.assertEqual((entry["ropa"], entry["negativo"], entry["medidas"]), ("white_shirt", "", {"altura": 157}))

    def test_con_su_etiqueta_el_color_medido_sigue_mandando(self):
        entry = self.yuki(["light_brown_hair", "(blue_eyes:1.3)"], "yuki_(animates)")
        self.assertIn("blue_eyes", entry["positivo"])
        self.assertNotIn("aqua eyes", entry["positivo"])

    def test_el_prompt_sigue_a_la_ropa_nueva(self):
        entry = self.asignar(["grey_jacket", "red_bowtie"], "adult, alisa, white hair, grey jacket, red bow, wing collar")
        self.assertIn("tall", entry["positivo"])   # la medida que hacía pasar el prompt por editado a mano
        self.assertIn("red bowtie", entry["danbooru"])
        tags = [t.strip() for t in entry["danbooru"].split(",")]
        self.assertNotIn("red bow", tags)
        self.assertNotIn("wing collar", tags)


class Gestos(unittest.TestCase):
    def test_acomodarse_el_pelo_no_es_un_rasgo(self):
        fuente = (Path(__file__).parent.parent / "entrenador" / "entrenar_lora.py").read_text(encoding="utf8")
        nodo = next(n for n in ast.parse(fuente).body
                    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "GESTO")
        gesto = eval(ast.unparse(nodo.value), {"re": re})
        self.assertTrue(gesto.search("tucking hair") and gesto.search("hair tucking"))
        self.assertFalse(gesto.search("white hair") or gesto.search("hair ribbon"))


class Clasificacion(unittest.TestCase):
    def test_una_trenza_no_es_un_corpino(self):
        for inocente in ("braid", "(single braid:1.2)", "twin_braids", "silver bracelet"):
            self.assertIn("general", with_rating(["1girl", inocente]), inocente)
        for explicita in ("bra", "black_bra", "(white bra:1.2)", "panties", "nude"):
            self.assertNotIn("general", with_rating(["1girl", explicita]), explicita)


class TrajesViejos(unittest.TestCase):
    def test_nombres_de_etiqueta(self):
        viejos = "Baseball cap: baseball_cap, green_jacket, hat\nApron: apron, nurse_cap\nVerano: swimsuit, ribbon"
        self.assertEqual(renombrar_viejos(viejos),
                         "Casual con chaqueta: baseball_cap, green_jacket, hat\nDelantal: apron, nurse_cap\nVerano: swimsuit, ribbon")

    def test_repetido_o_accesorio_se_va(self):
        self.assertEqual(renombrar_viejos("Apron: apron, hat\nDelantal: apron, frills\nEarrings: earrings"),
                         "Delantal: apron, frills")

    def test_lo_demas_no_cambia(self):
        lista = "Kimono: kimono, obi\nGala de invierno: dress, coat\nIdol: idol, skirt"
        self.assertEqual(renombrar_viejos(lista), lista)


if __name__ == "__main__":
    unittest.main()
