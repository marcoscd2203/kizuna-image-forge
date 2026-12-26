"""Reentrenar no puede perder ni el personaje ni la vestimenta (pedido del 26-12-2026), aunque el puntaje junto mejore."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import entrenar_lora as e  # noqa: E402


def diseno(detalles=.95, traje=4.0, proporcion=.02):
    return {"detalles": detalles, "traje": traje, "proporcion": proporcion}


class NoPierde(unittest.TestCase):
    def test_igual_o_mejor_no_pierde_nada(self):
        self.assertEqual(e.que_pierde((.05, .9, diseno()), (.05, .9, diseno())), [])
        self.assertEqual(e.que_pierde((.03, 1.0, diseno(.98, 3.0)), (.12, .6, diseno(.8, 9.0))), [])

    def test_mejor_cara_y_peor_ropa_pierde_la_ropa(self):
        self.assertEqual(e.que_pierde((.01, .5, diseno()), (.06, .95, diseno())), ["prendas del traje"])
        self.assertEqual(e.que_pierde((.01, .9, diseno(traje=9.0)), (.06, .9, diseno())), ["los colores del traje"])

    def test_mejor_ropa_y_peor_cara_pierde_el_personaje(self):
        self.assertEqual(e.que_pierde((.2, 1.0, None), (.05, .7, None)), ["el parecido del personaje"])

    def test_cuerpo_y_detalles(self):
        self.assertEqual(e.que_pierde((.05, .9, diseno(detalles=.7, proporcion=-.3)), (.05, .9, diseno())),
                         ["detalles del diseño", "las proporciones"])

    def test_dentro_de_lo_fiel_no_es_perder(self):
        self.assertEqual(e.que_pierde((.10, .82, diseno(.91, 6.0, .1)), (.02, 1.0, diseno(1.0, 3.0, .0))), [])

    def test_sin_medidas_no_acusa(self):
        self.assertEqual(e.que_pierde((.05, None, None), (.05, .9, diseno())), [])


if __name__ == "__main__":
    unittest.main()
