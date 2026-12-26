"""El «© 2016 COVER Corp.» que las láminas oficiales contagian: se encuentra sobre cualquier piso y no se confunde."""
import importlib.util
import sys
import unittest
from pathlib import Path

HAY = all(importlib.util.find_spec(m) for m in ("cv2", "numpy", "PIL"))


@unittest.skipUnless(HAY, "sin OpenCV en este Python")
class LetrasConBorde(unittest.TestCase):
    def cajas(self, texto, piso=(196, 160, 120), letra="black", borde="white"):
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "entrenador"))
        from autocontrol import texto_en_bordes
        im = Image.new("RGB", (832, 1216), piso)
        d = ImageDraw.Draw(im)
        d.line((0, 1190, 832, 1170), fill=(90, 60, 40), width=2)   # la junta del piso no es texto
        if texto:
            d.text((630, 1184), texto, fill=letra, font=ImageFont.load_default(18), stroke_width=2, stroke_fill=borde)
        return texto_en_bordes(np.array(im))

    def test_encuentra_el_aviso(self):
        for piso in ((196, 160, 120), (120, 90, 160)):
            cajas = self.cajas("(c) 2016 COVER Corp", piso)
            self.assertEqual(len(cajas), 1)
            self.assertLessEqual(cajas[0][0], 640)
            self.assertGreaterEqual(cajas[0][2], 780)

    def test_piso_sin_texto(self):
        self.assertEqual(self.cajas(""), [])


if __name__ == "__main__":
    unittest.main()
