"""De cuerpo entero, los detalles del ojo no van: dibujaban una cara gigante detrás del personaje."""
import unittest

from puente.autocontrol import cuerpo_entero

POS = "1girl, (blue eyes:1.15), (deep blue eyes:1.2), star in eye, long eyelashes, eye reflection, (full body:1.3)"


class CuerpoEntero(unittest.TestCase):
    def test_saca_los_detalles_y_pone_un_lugar(self):
        self.assertEqual(cuerpo_entero(POS, lugar=False), "1girl, (blue eyes:1.15), (full body:1.3), indoors")

    def test_respeta_el_lugar_elegido(self):
        self.assertNotIn("indoors", cuerpo_entero(POS + ", beach"))
        self.assertNotIn("indoors", cuerpo_entero(POS + ", white background", lugar=False))

    def test_lo_escrito_a_mano_queda(self):
        self.assertIn("star in eye", cuerpo_entero(POS, ["star in eye"]))

    def test_otros_encuadres_no_cambian(self):
        cerca = POS.replace("full body", "upper body")
        self.assertEqual(cuerpo_entero(cerca, lugar=False), cerca)


if __name__ == "__main__":
    unittest.main()
