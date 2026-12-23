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
            with patch("puente.perfil_web.perfil", return_value={"medidas":{"busto":82,"cintura":58,"cadera":84}}):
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
