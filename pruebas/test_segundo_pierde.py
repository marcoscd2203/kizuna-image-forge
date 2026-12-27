"""Si el segundo intento pierde, se sabe con la muestra y el retrato: sus pruebas con otra ropa no se pintan."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import entrenar_lora as e  # noqa: E402


@pytest.fixture
def intento(tmp_path, monkeypatch):
    def armar(segunda, compara=True):
        o = SimpleNamespace(etiquetas=["blonde_hair"], base_texto="1girl", disparador="x", notas=[], faltan=[], pasos=700, semilla=1,
                            sin_muestra=False, familia="anima", salida=str(tmp_path / "X.safetensors"))
        Path(o.salida).write_bytes(b"uno")
        (tmp_path / "muestra.png").write_bytes(b"uno")
        hecho = {"medidas": 0, "sirve": None}

        def distancia(_, t):
            hecho["medidas"] += 1
            return segunda if (t / "muestra.png").read_bytes() == b"dos" else 0.2

        def entrenar(_):
            Path(o.salida).write_bytes(b"dos")
            return {"pasos": 400}

        def pintar(o, trabajo, resultado):
            (trabajo / "muestra.png").write_bytes(b"dos")
            if compara:   # lo que hace _generar_muestra apenas está el retrato
                hecho["sirve"] = o.comparar()

        for nombre, falsa in {"fase": lambda *a: None, "fidelidad": distancia, "cobertura_ropa": lambda *_: 0.9,
                              "diseno_muestra": lambda *_: None, "cuerpo_muestra": lambda *_: None, "completar": lambda *_: None,
                              "anotar_paleta": lambda *_: None, "anotar_faltantes": lambda *_: None, "anotar_cuerpo": lambda *_: None,
                              "entrenar_con_reintentos": entrenar, "muestra_y_retrato": pintar}.items():
            monkeypatch.setattr(e, nombre, falsa)
        resultado = {"pasos": 700, "fuerza": 1.0}
        e.autocontrol(o, tmp_path, resultado)
        return o, hecho, resultado
    return armar


def test_pierde_y_vuelve_el_primero(intento):
    o, hecho, resultado = intento(0.3)
    assert hecho["sirve"] is False and hecho["medidas"] == 2   # una por intento: no se mide dos veces lo mismo
    assert Path(o.salida).read_bytes() == b"uno" and resultado["pasos"] == 700


@pytest.mark.parametrize("compara", [True, False])   # False: falló antes del retrato y se mide al final
def test_gana_el_segundo(intento, compara):
    o, hecho, resultado = intento(0.05, compara)
    assert hecho["medidas"] == 2 and resultado["fidelidad"] == 0.05 and resultado["pasos"] == 1100
    assert Path(o.salida).read_bytes() == b"dos" and o.comparar is None
