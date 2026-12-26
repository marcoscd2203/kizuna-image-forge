import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from puente.biblioteca import Library
from puente.medidas import leer_medidas
from puente.proporciones import actualizar, combinar, resumen
from windows.entrenamiento import aplicar_medidas, Entrenador


class Pruebas(unittest.TestCase):
    def test_precision(self):
        m = leer_medidas("Height: ~161 cm\nMeasurements: approx. 82-58-84")
        self.assertIn("≈161", resumen(m))
        datos = combinar(m, {"altura": 162})
        self.assertEqual(datos["altura"], 162)
        self.assertNotIn("altura", datos["estimadas"])

    def test_biblioteca(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp))
            e = {"nombre": "Prueba", "positivo": "adult, blue hair, petite", "ropa": "dress"}
            actualizar(e, {"altura": 175})
            guardada = lib.save_character(e)
            guardada.pop("medidas")
            lib.save_character(guardada)
            actual = Library(Path(tmp)).character(guardada["id"])
            self.assertEqual(actual["medidas"]["altura"], 175)
            self.assertEqual(actual["positivo"], "adult, tall_female, blue hair")
            self.assertEqual(actual["ropa"], "dress")

    def test_entrenar(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp)
            archivo = ruta / "medidas.json"
            archivo.write_text('{"altura":175}')
            txt = ruta / "uno.txt"
            txt.write_text("solo, petite, blue_hair, dress")
            perfil = {"personalidad":"a", "rutina":"b", "medidas":{"altura":150}}
            (ruta / "perfil.json").write_text(json.dumps(perfil))
            entrenador = object.__new__(Entrenador)
            entrenador._etapa = entrenador._leer_hojas = lambda *a, **kw: None
            entrenador._ficha_con_gemini = lambda hallado, *a: hallado   # sin salir a internet
            with patch("windows.entrenamiento.ESPERA_PERFIL", 0), patch("puente.medidas_web.resultados_web",return_value=[]), patch("puente.perfil_web.perfil", return_value={"medidas":{"busto":82,"cintura":58,"cadera":84}}):
                entrenador._buscar_medidas(ruta, "Prueba", "", "")
            aplicar_medidas(ruta)
            antes = txt.read_text()
            aplicar_medidas(ruta)
            self.assertEqual(txt.read_text(), antes)
            self.assertIn("tall_female", antes)
            self.assertIn("narrow_waist", antes)
            self.assertIn("dress", antes)
            self.assertEqual(json.loads(archivo.read_text())["altura"], 175)
    def test_escena(self):
        from puente.escena import condition_scene, respetar_figuras
        original = "adult, personaje_a, (tall_female:1.2), blue_hair"
        for familia in ("anima", "checkpoint"):
            pos, neg = condition_scene(original + ", petite", "tall_female", {"ropa":"Abrigo de invierno"},
                                       42, character_text=original, family=familia)
            self.assertIn("(tall_female:1.2)", pos)
            self.assertNotIn("petite", pos)
            self.assertNotIn("tall_female", neg)
        pos, neg = respetar_figuras("personaje_a, personaje_b, muscular", "petite, tall_female",
                                    [original, "adult, personaje_b, petite"])
        self.assertEqual(pos, "personaje_a, (tall_female:1.2), personaje_b, petite")
        self.assertFalse(neg)

    def test_prioridad_de_la_hoja(self):
        e = {"positivo":"adult, slender, medium_breasts", "negativo":"large_breasts"}
        actualizar(e,dict(busto=83,cintura=55,cadera=84,copa='C',fuente='Hoja de personaje'))
        self.assertIn('medium_breasts',e['positivo'])
        self.assertNotIn('large_breasts',e['positivo'])

    def test_estimacion_no_borra_diseno(self):
        e = {"positivo":"adult, small_breasts, thick_thighs"}
        actualizar(e,dict(busto=80,cintura=55,cadera=84,estimadas=['busto','cintura','cadera'],
                          proporciones=['small_breasts','thick_thighs']))
        for tag in ['small_breasts','thick_thighs']:
            self.assertIn(tag,e['positivo'])
            self.assertNotIn(tag,e['negativo'])
        actualizar(e,dict(busto=86,cintura=56,cadera=86,fuente='Oficial · prueba'))
        self.assertIn('large_breasts',e['positivo'])
        self.assertNotIn('estimadas',e['medidas'])

    def test_lo_escrito_a_mano_manda(self):
        from puente.escena import condition_scene, respetar_figuras
        ficha = "adult, personaje_a, petite, medium_breasts, blue_hair"
        for familia in ("anima", "checkpoint"):
            for pedido, quedan, salen in (("(muscular_female:1.1)", ("muscular_female", "petite", "medium_breasts"), ()),
                                          ("(thick_thighs:1.1)", ("thick_thighs", "petite"), ()),
                                          ("(tall_female:1.1)", ("tall_female", "medium_breasts"), ("petite",)),
                                          ("(large_breasts:1.4)", ("large_breasts", "petite"), ("medium_breasts",))):
                pos, neg = condition_scene(ficha + ", " + pedido, pedido.strip("()").split(":")[0], {"fondo": "Playa"}, 42,
                                           character_text=ficha, family=familia, figura_a_mano=[pedido])
                pos, neg = respetar_figuras(pos, neg, [ficha], [pedido])   # como en comfy: dos pasadas
                tags = [t.strip().strip("()").split(":")[0].replace(" ", "_") for t in pos.split(",")]
                for t in quedan:
                    self.assertEqual(tags.count(t), 1, (familia, pedido, t, pos))
                for t in salen:
                    self.assertNotIn(t, tags)
                self.assertNotIn(quedan[0], neg)
        # con dos personajes no se sabe de quién es: cada uno conserva lo suyo y lo escrito queda
        pos, _ = respetar_figuras("personaje_a, personaje_b, tall_female", "", ["personaje_a, petite", "personaje_b"],
                                  ["tall_female"])
        self.assertIn("petite", pos)
        self.assertIn("tall_female", pos)
