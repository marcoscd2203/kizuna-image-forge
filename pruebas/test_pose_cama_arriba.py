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
                for tag in ("on bed", "on back", "arms at sides" if pose==baja else "hands on own thighs"):
                    self.assertIn(tag,p)
                self.assertEqual("legs up" in p, pose==alta)
                self.assertIn("holding feet", n)
                self.assertIn("grabbing ankles", n)
                self.assertEqual("both feet planted flat on the mattress" in p, pose==baja)
                if pose == baja:
                    self.assertIn("angled symmetrically outward", p)
                    self.assertIn("each foot directly beneath its knee", p)
                    self.assertIn("raised feet", n)
                    self.assertIn("knees together", n)
                    self.assertIn("both knees bent equally at right angles", p)
                    self.assertIn("knees aligned at the same height", p)
                    self.assertIn("knees apart", p)
                    self.assertIn("knees pointing outward to opposite sides", p)
                    self.assertIn("both knees raised equally and widely separated", p)
                    self.assertNotIn("knees together", p)
                    self.assertIn("one knee up", n)
                    self.assertIn("palms down", p)
                    self.assertIn("hands on knees", n)
                    self.assertIn("crossed ankles", n)
                    self.assertIn("peace sign", n)
                    self.assertNotRegex(p, r"(?i)\bv\b|peace sign")
                else:
                    self.assertNotIn("arms at sides", p)

    def test_sorteo_y_elecciones(self):
        import random
        for n in escena.ESTIRAMIENTOS_CAMA:
            azar = escena.RANDOM_ANY
            op = dict(pose=n, fondo=azar, camara=azar, contexto=azar)
            for i in range(30):
                res = escena.resolve_random(op, random.Random(i))
                self.assertIn(res["camara"], escena.CAMARAS_CAMA)
                self.assertIn(res["contexto"], escena.CONTEXTOS_CAMA)
                self.assertTrue(escena.cabe("on bed", escena._scene_text("fondo", res["fondo"])))
            op = dict(pose=n, fondo="Playa", camara="Cuerpo completo de perfil", ropa="Pijama")
            self.assertEqual(op, escena.resolve_random(op, random.Random(1)))
            ficha = "1girl, solo, adult"
            p,_ = escena.condition_scene(ficha+", waving", "",op,42,character_text=ficha)
            for tag in ("on bed","window","beach","profile","pajamas","waving"):
                self.assertIn(tag,p)
            self.assertNotIn("hands on own",p)
