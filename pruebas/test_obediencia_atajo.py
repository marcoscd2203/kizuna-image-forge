"""Después de la fuerza más alta se mira la más baja: menos imágenes y el mismo resultado que bajando de a una."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import obediencia  # noqa: E402

LISTA = [("ropa", [], [{"red_dress"}], ["white_bow", "vest"]), ("diseno", [], [{"pink_hair"}])]


class Wd:
    nombres = ["red_dress", "pink_hair", "white_bow", "vest"]

    @staticmethod
    def probabilidades(pixeles):
        return pixeles


def medir(ropa, pelo, elegida=1.0, mono=(), vest=()):
    """ropa y pelo: desde qué fuerza para abajo se ve el cambio (0 = nunca); mono y vest: fuerzas donde siguen puestos."""
    pintadas = []

    def pintar(fuerza, i):
        pintadas.append((fuerza, i))
        return [0.9 * (fuerza <= ropa), 0.9 * (fuerza <= pelo), 0.9 * (fuerza in mono), 0.9 * (fuerza in vest)]
    return obediencia.medir(pintar, Wd, LISTA, elegida, lambda _: None), pintadas


TODAS = (1.0, 0.85, 0.7, 0.6, 0.5, 0.4, 0.3, 0.16)


def test_como_pekora():   # 14 imágenes antes
    medidas, pintadas = medir(1.0, 0, mono=TODAS)
    assert medidas == {"ropa": 1.0, "diseno": 0.0} and len(pintadas) == 4


@pytest.mark.parametrize("ropa", [1.0, 0.85, 0.6, 0.4, 0])
@pytest.mark.parametrize("pelo", [1.0, 0.7, 0.4, 0])
@pytest.mark.parametrize("elegida", [1.0, 0.7, 0.4])
def test_mismo_resultado_que_de_a_una(ropa, pelo, elegida):
    medidas, pintadas = medir(ropa, pelo, elegida)
    serie = [elegida, *(f for f in obediencia.FUERZAS if f < elegida - 0.04)]
    assert medidas == {n: next((f for f in serie if f <= tope), 0.0) for n, tope in (("ropa", ropa), ("diseno", pelo))}
    assert len(pintadas) == len(set(pintadas))   # ninguna imagen dos veces


def test_la_prenda_que_se_va_abajo_se_busca():
    assert medir(1.0, 1.0, mono=(1.0, 0.85))[0]["ropa"] == 0.7
    assert medir(1.0, 1.0, mono=TODAS, vest=(1.0, 0.85))[0]["ropa"] == 0.7   # con todas queda algo: la que deja menos
