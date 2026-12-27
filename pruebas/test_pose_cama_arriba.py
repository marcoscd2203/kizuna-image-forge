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
                for etiqueta in ("on bed", "on back", "legs up", "legs apart", "full body", "arms at sides", "both hands resting flat on the mattress", "palms down"):
                    self.assertIn(etiqueta, positivo)
                    self.assertNotIn(etiqueta, negativo)
                self.assertNotIn("on floor", positivo)

    def test_prioridad_gesto_explicito(self):
        ficha = "1girl, solo, adult, black hair"
        op = {"pose": "Acostada en la cama con las piernas abiertas hacia arriba"}
        for familia in ("anima", "checkpoint"):
            p, _ = escena.condition_scene(ficha + ", waving", "", op, 43, character_text=ficha, family=familia)
            self.assertIn("waving", p)
            self.assertNotIn("arms at sides", p)
            self.assertNotIn("palms down", p)
            self.assertIn("on bed", p)

    def test_dos_estiramientos(self):
        alta = "Acostada en la cama sosteniendo las piernas elevadas en V"
        baja = "Acostada en la cama con rodillas en V y pies apoyados en el colchón"
        for familia in ("anima", "checkpoint"):
            for pose in (alta, baja):
                op = dict(pose=pose, fondo="Habitación", camara="Cuerpo completo de perfil")
                p, n = escena.condition_scene("1girl, solo, adult", "", op, 193744, family=familia)
                for tag in ("on bed", "on back", "hands on own shins"):
                    self.assertIn(tag,p)
                self.assertEqual("legs up" in p, pose==alta)
                self.assertEqual("feet flat on the mattress" in p, pose==baja)
                self.assertNotIn("arms at sides",p)
