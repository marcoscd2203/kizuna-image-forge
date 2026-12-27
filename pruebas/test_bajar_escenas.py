"""Las escenas oficiales se bajan de a diez, en orden; las de Danbooru, nunca más de cuatro a la vez."""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import capturas_oficiales as c  # noqa: E402


def medir(monkeypatch, url):
    ahora, maximo, llave = [0], [0], threading.Lock()

    def lento(u):
        with llave:
            ahora[0] += 1
            maximo[0] = max(maximo[0], ahora[0])
        time.sleep(0.03)
        with llave:
            ahora[0] -= 1
        return u
    monkeypatch.setattr(c, "_bajar", lento)
    urls = [url + str(i) for i in range(30)]
    assert list(c.adelantar(urls, c.bajar)) == [(u, u) for u in urls]
    return maximo[0]


def test_web_oficial_de_a_diez(monkeypatch):
    assert 4 < medir(monkeypatch, "https://anime.example/") <= 10


def test_danbooru_de_a_cuatro(monkeypatch):
    assert medir(monkeypatch, "https://cdn.donmai.us/") <= 4
