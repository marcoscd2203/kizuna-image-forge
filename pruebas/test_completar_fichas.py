import unittest
from completar_medidas import completar_ficha, CAMPOS


class Fichas(unittest.TestCase):
    def test_variante(self):
        e = dict(nombre="Hatsune Miku (Prueba)", medidas=dict(altura=158))
        m = completar_ficha(e, [])
        self.assertEqual([m[k] for k in CAMPOS], [74,55,78])
        self.assertEqual(m["altura"], 158)
        self.assertEqual(completar_ficha(e, []), m)

    def test_no_reemplazar_datos_confirmados(self):
        e = dict(nombre="Prueba", medidas=dict(altura=168, cintura=63))
        base = [dict(medidas=dict(busto=80+i,cintura=60,cadera=86,altura=160)) for i in range(5)]
        m = completar_ficha(e, base)
        self.assertEqual((m["altura"],m["cintura"]), (168,63))
        self.assertEqual(set(m["estimadas"]), {"busto","cadera"})
        self.assertEqual(completar_ficha(e, base), m)
