"""El botón de encendido de la PC: verde con el motor encendido, azul con el programa abierto y el motor apagado."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication

from windows.__main__ import PowerButton

app = QApplication.instance() or QApplication([])


class Boton(unittest.TestCase):
    def test_colores(self):
        b = PowerButton()
        self.assertEqual(b.color, b.BLUE)       # recién abierto
        for estado, color in ((dict(running=True), b.GREEN), (dict(running=False), b.BLUE),
                              (dict(running=False, failed=True), b.RED)):
            b.set_running(animate=False, **estado)
            self.assertEqual(b.color, color)

    def test_mezcla_por_el_lado_corto(self):
        b = PowerButton()
        for desde, hasta, tonos in ((b.BLUE, b.RED, range(210, 361)), (b.BLUE, b.GREEN, range(135, 220)),
                                    (b.GREEN, b.RED, range(0, 145))):
            b.fade_from, b.fade_target = desde, hasta
            for t in range(11):
                b._blend(t / 10)
                tono = b.color.hsvHue()
                self.assertTrue(tono in tonos or (tono == 0 and 360 in tonos), (desde.name(), hasta.name(), t, tono))

    def test_apagar_termina_en_rojo_desde_cualquier_color(self):
        for prendido in (True, False):
            b = PowerButton()
            b.set_running(prendido, animate=False)
            b.start_shutdown(lambda: None)
            b.animation.setCurrentTime(b.animation.duration())
            self.assertEqual(b.color.name(), b.RED.name())
            b.set_running(True)                 # el estado que llega después ya no lo cambia
            self.assertEqual(b.fade_target, b.RED)


if __name__ == "__main__":
    unittest.main()
