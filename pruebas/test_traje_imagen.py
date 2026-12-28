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
                uno, dos = (t.agregar_a_vestimenta(foto(), etiquetas(*x), "Prueba de playa")
                            for x in (("white_shirt", "blue_skirt", "sandals"), ("red_shirt", "black_pants", "boots")))
            self.assertEqual((uno["traje"], dos["traje"], uno["nombre"]), ("Prueba de playa", "Prueba de playa 2", ""))
            self.assertEqual(escena.SCENE_OPTIONS["ropa"][1]["Prueba de playa"], "white shirt, blue skirt, sandals")
            self.assertEqual(self.lib.character(self.ficha["id"])["trajes"], self.ficha["trajes"])
        finally:
            if antes:
                escena.use_custom_file(antes)
            else:
                escena._set_added({}); escena._apply_custom({})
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


def votos(**tags):
    """votos(blue_dress={"cintura": (0.8, 0.8)}) → la respuesta de identificar_imagen.py --prendas: (WD, Camie) por vista."""
    return {"vistas": ["imagen", "personaje", "torso", "cintura", "piernas"], "personajes": 1,
            "votos": {t: {v: {"wd": wd, "camie": camie} for v, (wd, camie) in vistas.items()} for t, vistas in tags.items()}}


class DecidirSolo(unittest.TestCase):
    """Sin Gemini decide el entrenador, y cuenta qué hizo con cada prenda (pedido del 27-12-2026)."""

    def decidir(self, **tags):
        van, _, motivos = t.decidir(votos(**tags)["votos"])
        return van, motivos

    def test_un_recorte_no_inventa_un_vestido(self):
        van, motivos = self.decidir(blue_dress={"cintura": (0.7, 0.81)}, skirt={"imagen": (0.8, 0.9)}, pants={"piernas": (0, 0.85)})
        self.assertEqual(van, ["skirt"])
        self.assertIn("poca seguridad", motivos["blue_dress"])

    def test_de_cerca_aparece_lo_chico(self):
        van, _ = self.decidir(brown_belt={"torso": (0, 0.8), "imagen": (0, 0.49)}, hat={"cintura": (0, 0.8)})
        self.assertEqual(van, ["brown_belt"])   # el gorro no puede estar en la cintura

    def test_color_contradiccion_y_botas(self):
        van, motivos = self.decidir(jacket={"imagen": (0.9, 0)}, black_jacket={"imagen": (0.3, 0)}, red_jacket={"imagen": (0.1, 0)},
                                    long_sleeves={"imagen": (0.9, 0)}, short_sleeves={"imagen": (0.4, 0)},
                                    thigh_boots={"imagen": (0.95, 0)}, black_thighhighs={"imagen": (0.6, 0)},
                                    brown_belt={"imagen": (0.9, 0)}, red_belt={"imagen": (0.5, 0)})
        self.assertEqual(set(van), {"jacket", "black_jacket", "long_sleeves", "thigh_boots", "brown_belt"})
        self.assertIn("brown belt", motivos["red_belt"])

    def test_el_mono_del_pelo_no_es_del_traje(self):
        van, motivos = self.decidir(ribbon={"imagen": (0.3, 0.72)}, blue_ribbon={"imagen": (0, 0.62)}, hair_ribbon={"imagen": (0.3, 0.72)})
        self.assertEqual((van, motivos["blue_ribbon"]), ([], t.DEL_PELO))
        van, _ = self.decidir(ribbon={"imagen": (0.6, 0.8)}, neck_ribbon={"imagen": (0.7, 0.8)}, hair_ribbon={"imagen": (0.5, 0.72)})
        self.assertEqual(set(van), {"ribbon", "neck_ribbon"})

    def test_nombre_que_describe(self):
        self.assertEqual(t.describir(["pink_shirt", "white_skirt", "miniskirt"]), "Falda blanca y camisa rosa")
        self.assertEqual(t.describir(["red_dress"]), "Vestido rojo")
        self.assertEqual(t.describir(["sandals"]), "")


class Informe(TrajeDeImagen):
    NAO = ("pink_shirt", "sleeveless_shirt", "white_skirt", "skirt", "miniskirt", "sandals", "bracelet", "frills")

    def sumar(self, *tags, avisar=None):
        with patch.object(gemini, "ve_imagenes", return_value=False):
            return t.agregar(self.lib, self.ficha["id"], foto(), etiquetas(*tags), avisar=avisar)

    def test_dice_que_paso_con_cada_prenda_y_muestra_los_pasos(self):
        pasos = []
        r = self.sumar(*self.NAO, avisar=pasos.append)
        filas = {f["etiqueta"]: f for f in r["informe"]}
        self.assertTrue(filas["pink_shirt"]["agregada"] and filas["pink_shirt"]["motivo"])
        self.assertEqual((filas["skirt"]["agregada"], filas["skirt"]["dentro"]), (False, "white_skirt"))
        self.assertEqual({f for f in filas if filas[f]["agregada"]}, set(r["prendas"].split(", ")))
        self.assertEqual(pasos, r["pasos"])
        self.assertTrue(any("Sin Gemini" in p["texto"] for p in pasos))
        self.assertIn("comprobado", pasos[-2]["texto"])
        self.assertEqual(r["opcion"], "Traje alternativo 2")   # el 1 es el kimono que ya tenía
        self.assertIn("«Traje alternativo 2»", pasos[-1]["texto"])
        self.assertIn(r["traje"], r["donde"])
        self.assertTrue(r["gemini_estado"])

    def test_agregada_es_lo_que_quedo_guardado(self):
        original = self.lib.save_character
        with patch.object(self.lib, "save_character",
                          side_effect=lambda f: original({**f, "trajes": f["trajes"].replace(", sandals", "")})):
            r = self.sumar(*self.NAO)
        fila = next(f for f in r["informe"] if f["etiqueta"] == "sandals")
        self.assertEqual((fila["agregada"], fila["motivo"]), (False, "no quedó guardada"))

    def test_gemini_caido_se_dice(self):
        with patch.object(gemini, "ve_imagenes", return_value=True), patch.object(gemini, "ver", side_effect=gemini.GeminiError("sin cupo")):
            r = t.agregar(self.lib, self.ficha["id"], foto(), etiquetas(*self.NAO))
        self.assertIn("sin cupo", r["gemini_estado"])
        self.assertTrue(any("sin cupo" in p["texto"] and p["estado"] == "aviso" for p in r["pasos"]))

    def test_gemini_saturado_se_reintenta(self):
        lleno = gemini.GeminiError("lleno")
        lleno.codigo = 503
        fila = {"titulo": "Verano", "arriba": ["pink_shirt"], "abajo": ["layered_skirt"]}
        with patch.object(gemini, "ve_imagenes", return_value=True), patch.object(gemini, "ver", side_effect=[lleno, fila]), \
                patch.object(t, "ESPERA_GEMINI", 0), patch.object(gemini_vision, "validas", return_value={"pink_shirt", "layered_skirt"}):
            self.assertTrue(t.agregar(self.lib, self.ficha["id"], foto(), etiquetas(*self.NAO))["gemini"])

    def test_si_existe_no_se_repite(self):
        uno = self.sumar(*self.NAO)
        antes = self.lib.character(self.ficha["id"])["trajes"]
        dos = self.sumar(*self.NAO)
        self.assertEqual((uno["resultado"], dos["resultado"], dos["traje"]), ("nuevo", "existe", uno["traje"]))
        self.assertEqual(self.lib.character(self.ficha["id"])["trajes"], antes)
        self.assertFalse(any(f["agregada"] for f in dos["informe"]))

    def test_uno_incompleto_se_mejora_sin_perder_nada(self):
        pobre = "Mi conjunto: shirt, white_skirt, miniskirt, sandals, bracelet, frills, ribbon"
        self.lib.save_character({**self.ficha, "trajes": "Kimono: pink_kimono, obi\n" + pobre})
        r = self.sumar(*self.NAO)
        lineas = self.lib.character(self.ficha["id"])["trajes"].splitlines()
        self.assertEqual((r["resultado"], r["traje"], len(lineas), lineas[0]), ("mejorado", "Mi conjunto", 2, "Kimono: pink_kimono, obi"))
        self.assertLessEqual({"pink_shirt", "sleeveless_shirt", "ribbon", "white_skirt"}, set(lineas[1].partition(": ")[2].split(", ")))

    def test_otro_color_es_otro_traje(self):
        self.assertEqual(t.parecido(["red_shirt", "white_skirt", "sandals", "frills", "belt"], {
            "Otro": "blue shirt, white skirt, sandals, frills, belt"})[0], "")
        self.assertEqual(t.parecido(["red_shirt", "white_skirt", "sandals"], {"Corto": "shirt, skirt"})[0], "")

    def test_vestimenta_mejora_solo_lo_del_usuario(self):
        from puente import escena
        antes = escena.CUSTOM_STATE["path"]
        escena.use_custom_file(Path(self.tmp.name) / "escena_personal.json")
        try:
            escena.save_option("ropa", "Conjunto con falda 2", "shirt, white skirt, miniskirt, sandals, bracelet, frills")
            total = len(escena.SCENE_OPTIONS["ropa"][1])
            with patch.object(gemini, "ve_imagenes", return_value=False):
                uno, dos = (t.agregar_a_vestimenta(foto(), etiquetas(*self.NAO)) for _ in range(2))
            self.assertEqual((uno["resultado"], uno["traje"], dos["resultado"]), ("mejorado", "Conjunto con falda 2", "existe"))
            self.assertEqual(uno["opcion"], "Conjunto con falda 2")
            self.assertIn("pink shirt", escena.SCENE_OPTIONS["ropa"][1]["Conjunto con falda 2"])
            self.assertEqual(len(escena.SCENE_OPTIONS["ropa"][1]), total)
        finally:
            if antes:
                escena.use_custom_file(antes)
            else:
                escena._set_added({}); escena._apply_custom({})
                escena.CUSTOM_STATE["path"] = None

    def test_sin_ropa_igual_cuenta_que_vio(self):
        with self.assertRaises(t.TrajeError) as error:
            self.sumar("smile", "sandals")
        self.assertFalse(any(f["agregada"] for f in error.exception.informe))
        self.assertEqual(error.exception.pasos[-1]["estado"], "error")

    def test_ventana_del_proceso(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtWidgets import QApplication
        except ImportError:
            self.skipTest("sin PySide6")
        from PySide6.QtGui import QPixmap
        from windows.traje_dialogo import TrajeDialog
        QApplication.instance() or QApplication([])

        class Estudio:
            def request(self, ruta, listo, **_):
                self.ruta = ruta
                listo(True, {"pasos": [{"s": 1, "texto": "Mirando <la> imagen", "estado": "ok"}]})
        estudio = Estudio()
        ventana = TrajeDialog(None, estudio, "Mariya", QPixmap())
        ventana.preguntar()
        self.assertIn(ventana.seguimiento, estudio.ruta)
        self.assertIn("Mirando &lt;la&gt; imagen", ventana.pasos.text())
        ventana.terminar(True, {"ok": True, **self.sumar(*self.NAO)})
        self.assertTrue(ventana.estado.text().startswith("Prenda agregada"))
        self.assertIn("Traje alternativo 2", ventana.opcion.text())
        self.assertEqual(ventana.prendas.topLevelItemCount(), 2)
        ventana.terminar(False, {"error": "sin motor"})
        self.assertIn("sin motor", ventana.estado.text())


if __name__ == "__main__":
    unittest.main()
