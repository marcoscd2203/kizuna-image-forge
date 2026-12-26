import random
import unittest
from functools import lru_cache
from unittest.mock import patch
from puente import escena as e


class Fondos(unittest.TestCase):
    def test_catalogo_en_ambos_motores(self):
        opciones = e.BASE_OPTIONS["fondo"]
        self.assertFalse(set(e.DETALLES_FONDO) - opciones.keys())
        ficha = "1girl, solo, black hair, petite"
        with patch.object(e, "to_tag", lru_cache(32768)(e.to_tag)):
            for familia in ("anima", "checkpoint"):
                for nombre in opciones:
                    op = dict(fondo=nombre, pose="De pie", camara="Cuerpo completo",
                              ropa="Casual · príncipe de Gales con minifalda")
                    p, n = e.condition_scene(ficha, "", op, 32, character_text=ficha, family=familia)
                    if nombre in e.DETALLES_FONDO:
                        esperado = e.to_danbooru(e.DETALLES_FONDO[nombre], familia)
                        tags = set(map(e.to_tag, e.split(p)))
                        self.assertTrue(tags.intersection(map(e.to_tag,e.split(esperado))), nombre)
                        self.assertIn("grey_glen_plaid_miniskirt",tags,nombre)
                        self.assertIn("petite",tags,nombre)
                        self.assertIn("patterned background",n,nombre)
                    if nombre in ("Estudio","Fondo simple","Estudio de fotografía"):
                        self.assertNotIn("patterned background",n,nombre)

    def test_sorteos(self):
        grupos = e.RANDOM_CHOICES.keys() & e.BASE_OPTIONS["fondo"].keys()
        for grupo in grupos:
            for seed in range(12):
                op = e.resolve_random({"fondo":grupo}, random.Random(seed))
                self.assertIn(op["fondo"],e.RANDOM_CHOICES[grupo])
                self.assertIn(op["fondo"],e.FONDOS_CON_ENTORNO)
                self.assertEqual(e.resolve_random(op,random.Random(seed+1)),op)

    def test_ventanas(self):
        for nombre in ("Aula al atardecer","Casa de campo · Sala con ventana a la nieve","Nave espacial"):
            self.assertTrue(e.indoor_scene({"fondo":nombre}))
        self.assertFalse(e.indoor_scene({"fondo":"Playa"}))

    def test_personalizado(self):
        anterior = e.CUSTOM_STATE["data"]
        try:
            e._apply_custom({"fondo":{"Aula":"pink patterned background"}})
            p,n = e.condition_scene("1girl, solo","",{"fondo":"Aula"},42)
            self.assertIn("pink patterned background",p)
            self.assertNotIn("blackboard",p)
            self.assertNotIn("patterned background",n)
        finally:
            e._apply_custom(anterior)
