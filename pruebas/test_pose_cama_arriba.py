import unittest
from puente import escena


class PoseCama(unittest.TestCase):
    def test_piernas_elevadas(self):
        nombre = "Acostada en la cama con las piernas abiertas hacia arriba"
        anterior = "Acostada en la cama con las piernas separadas"
        poses = escena.BASE_OPTIONS["pose"]
        self.assertNotEqual(poses[nombre], poses[anterior])
        for familia in ("anima", "checkpoint"):
            for fondo in ("Habitación", None):
                opciones = {"pose": nombre, "camara": "Cuerpo completo"}
                if fondo:
                    opciones["fondo"] = fondo
                ficha = "1girl, solo, adult, black hair"
                positivo, negativo = escena.condition_scene(ficha, "", opciones, 42, character_text=ficha, family=familia)
                for etiqueta in ("on bed", "on back", "legs up", "legs apart", "full body"):
                    self.assertIn(etiqueta, positivo)
                    self.assertNotIn(etiqueta, negativo)
                self.assertNotIn("on floor", positivo)
