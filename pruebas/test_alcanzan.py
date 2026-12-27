"""Cuándo se deja de buscar imágenes en la web general."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from windows.entrenamiento import alcanzan  # noqa: E402


@pytest.mark.parametrize("cantidad,conocido,basta", [(59, True, True), (54, True, True), (53, True, False), (59, False, False), (60, False, True)])
def test_alcanzan(cantidad, conocido, basta):
    assert alcanzan(cantidad, 60, conocido) is basta
