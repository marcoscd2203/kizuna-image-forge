"""Cuándo vale la pena el segundo intento: medidas reales de entrenamientos de diciembre de 2026."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import entrenar_lora as e  # noqa: E402


@pytest.mark.parametrize("nombre,distancia,detalles,traje,proporcion,salta", [
    ("Nakiri Ayame", 0.010, 0.98, 7.8, -0.06, True),       # el segundo intento la dejó en 8,0
    ("Alina Clover", 0.035, 0.912, 7.1, -0.11, True),      # el segundo no mejoró
    ("Nao Tomori", 0.045, 0.917, 7.0, 0.01, True),         # el segundo empeoró: 0,061
    ("Laila", 0.068, 0.94, 7.1, 0.04, False),              # bajó a 0,019: se sigue haciendo
    ("Gabriel", 0.148, 0.92, 8.2, 0.12, False),
    ("Louise", 0.033, 0.88, 11.1, -0.16, False),
    ("Nene", 0.038, 0.82, 10.9, -0.54, False),
    ("Moona", 0.023, 0.87, 4.8, -0.02, False),             # fallan los detalles, y el segundo los mejoró
])
def test_solo_falla_el_color(nombre, distancia, detalles, traje, proporcion, salta):
    assert e.solo_falla_el_color(distancia, {"detalles": detalles, "traje": traje, "proporcion": proporcion}) is salta


def test_sin_diseno_medido():
    assert not e.solo_falla_el_color(0.01, None)
