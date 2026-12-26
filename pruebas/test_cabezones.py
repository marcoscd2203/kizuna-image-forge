"""Los dibujos de cabeza grande y cuerpo chico no entran al entrenamiento (Vignette, 26-12-2026)."""
import argparse
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import entrenar_lora as e  # noqa: E402


class Caras:
    """Detector de mentira: la cara ocupa el ancho del dibujo que se pintó."""
    def caras(self, rgb):
        ancho = int((rgb[60] < 128).any(1).sum())
        return [(100, 50, ancho / 1.28, ancho / 1.28)]


class Cabezones(unittest.TestCase):
    def quedan(self, casos):
        with tempfile.TemporaryDirectory() as tmp:
            muestras = []
            for nombre, texto, cara in casos:
                pixeles = np.full((700, 500, 3), 255, np.uint8)
                pixeles[50:650, 100:100 + cara] = 40   # 600 de alto
                m = Path(tmp) / f"{nombre}.png"
                Image.fromarray(pixeles).save(m)
                m.with_suffix(".txt").write_text(texto, encoding="utf-8")
                muestras.append(m)
            o = argparse.Namespace(notas=[])
            return [m.stem for m in e.sin_cabezones(muestras, o, Caras())], o.notas

    def test_saca_los_cabezones(self):
        parado = "1girl, full_body, standing"
        quedan, notas = self.quedan([("danbooru-1", parado, 100), ("danbooru-2", parado, 200), ("danbooru-3", "1girl, chibi", 90),
                                     ("danbooru-4", "1girl, full_body, sitting", 200), ("danbooru-5", parado, 120),
                                     ("referencia-usuario-1", parado, 200)])
        self.assertEqual(quedan, ["danbooru-1", "danbooru-4", "danbooru-5", "referencia-usuario-1"])
        self.assertEqual(len(notas), 1)

    def test_si_son_mayoria_es_su_diseno(self):
        self.assertEqual(len(self.quedan([("danbooru-1", "1girl, chibi", 90), ("danbooru-2", "1girl, chibi", 90),
                                          ("danbooru-3", "1girl", 90)])[0]), 3)


if __name__ == "__main__":
    unittest.main()
