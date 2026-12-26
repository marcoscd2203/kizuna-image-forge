import unittest
from puente import escena


class Cafeteria(unittest.TestCase):
    def test_local_amueblado(self):
        for familia in ("anima", "checkpoint"):
            ficha = "1girl, solo, black hair, petite"
            opciones = {"fondo":"Cafetería", "camara":"Cuerpo completo", "pose":"De pie",
                        "ropa":"Casual · príncipe de Gales con minifalda"}
            p, n = escena.condition_scene(ficha, "", opciones, 789099840, character_text=ficha, family=familia)
            for tag in ("cafe", "indoors", "wooden tables", "espresso machine", "plaid miniskirt", "petite"):
                self.assertIn(tag, p)
            self.assertIn("patterned background", n)
            self.assertNotIn("plaid", n)

    def test_sin_efecto_en_otros_fondos(self):
        for op in ({}, {"fondo":"Fondo simple"}, {"fondo":"Habitación"}):
            p,n = escena.condition_scene("1girl, solo","",op,42)
            self.assertNotIn("espresso machine",p)
            if op.get("fondo") == "Habitación":
                self.assertIn("patterned background", n)
                self.assertIn("nightstand", p)
            else:
                self.assertNotIn("patterned background",n)
