"""Las imágenes y descripciones repetidas del dataset se codifican una sola vez, en el mismo orden."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import entrenar_lora as e  # noqa: E402


class Imagen:
    def __init__(self, donde, alto=512):
        self.donde, self.shape = donde, (1, alto, 512, 3)

    def data_ptr(self):
        return self.donde


class Falso:
    def __init__(self):
        self.pedidos = []

    def encode(self, imagen):
        self.pedidos.append(imagen.donde)
        return f"latente {imagen.donde}"

    def tokenize(self, texto):
        return ["ficha", texto]

    def encode_from_tokens_scheduled(self, fichas):
        self.pedidos.append(fichas[1])
        return [[fichas[1], {}]]


def test_vae():
    falso = Falso()
    vae = e.VaeUnaVez(falso)
    assert [vae.encode(Imagen(n)) for n in (1, 2, 1, 1)] == ["latente 1", "latente 2", "latente 1", "latente 1"]
    assert falso.pedidos == [1, 2]


def test_textos():
    falso = Falso()
    clip = e.ClipUnaVez(falso)
    assert [clip.encode_from_tokens_scheduled(clip.tokenize(t))[0][0] for t in ("a", "b", "a")] == ["a", "b", "a"]
    assert falso.pedidos == ["a", "b"]
