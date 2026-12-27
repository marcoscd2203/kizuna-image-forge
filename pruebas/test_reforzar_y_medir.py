"""Antes del segundo intento, la muestra con las prendas que faltaban reforzadas (caso real: Ani, 26-12-2026)."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import entrenar_lora as e  # noqa: E402


@pytest.fixture
def ani(tmp_path, monkeypatch):
    """Una LoRA cuya muestra trae la mitad del traje; con lo que falta reforzado trae «ropa» y queda a «distancia»."""
    def armar(ropa=0.9, distancia=0.05, falla=False):
        o = SimpleNamespace(etiquetas=["blonde_hair", "black_dress", "belt", "lace_choker"], base_texto="1girl", disparador="ani", notas=[],
                            faltan=[], pasos=700, semilla=1, sin_muestra=False, familia="anima", salida=str(tmp_path / "Ani.safetensors"))
        Path(o.salida).write_bytes(b"lora")
        (tmp_path / "muestra.png").write_bytes(b"primera")
        hecho = {"pintadas": 0, "entrenadas": 0}

        def pintar(prueba, destino):
            hecho["pintadas"] += 1
            if falla:
                raise RuntimeError("sin memoria")
            assert "(belt:1.2)" in e.prompt_muestra(prueba) and prueba.una_sola == 0.7
            Path(destino).write_bytes(b"reforzada")

        def cubre(prueba, trabajo):
            reforzada = (trabajo / "muestra.png").read_bytes() == b"reforzada"
            prueba.faltan = [] if reforzada else ["belt", "lace_choker"]
            prueba.paleta = {"reforzar": []}
            return ropa if reforzada else 0.5

        def entrenar(_):
            hecho["entrenadas"] += 1
            raise RuntimeError("no hace falta entrenar en la prueba")

        monkeypatch.setattr(e, "fase", lambda *a: None)
        monkeypatch.setattr(e, "generar_muestra", pintar)
        monkeypatch.setattr(e, "cobertura_ropa", cubre)
        monkeypatch.setattr(e, "fidelidad", lambda _, t: distancia if (t / "muestra.png").read_bytes() == b"reforzada" else 0.061)
        monkeypatch.setattr(e, "diseno_muestra", lambda *_: None)
        monkeypatch.setattr(e, "cuerpo_muestra", lambda *_: None)
        monkeypatch.setattr(e, "entrenar_con_reintentos", entrenar)
        resultado = {"fuerza": 0.7, "pasos": 700, "rasgos": ["blonde_hair"], "ropa": ["black_dress", "belt", "lace_choker"], "negativo": ""}
        e.autocontrol(o, tmp_path, resultado)
        return o, resultado, hecho, (tmp_path / "muestra.png").read_bytes()
    return armar


def test_con_lo_que_falta_reforzado_no_se_vuelve_a_entrenar(ani):
    o, resultado, hecho, muestra = ani()
    assert hecho == {"pintadas": 1, "entrenadas": 0}
    assert muestra == b"reforzada" and resultado["ropa_fiel"] == 0.9 and resultado["fidelidad"] == 0.05
    assert resultado["ropa"] == ["black_dress", "(belt:1.2)", "(lace_choker:1.2)"]   # la ficha pide lo que se probó
    assert not hasattr(o, "una_sola")


@pytest.mark.parametrize("caso", [{"ropa": 0.4}, {"distancia": 0.2}, {"falla": True}])
def test_si_no_mejora_sigue_el_segundo_intento(ani, caso):
    _, resultado, hecho, muestra = ani(**caso)
    assert hecho["entrenadas"] == 1 and muestra == b"primera"
    assert resultado["fidelidad"] == 0.061 and resultado["ropa_fiel"] == 0.5


def test_mejora_pero_no_alcanza(ani):
    _, resultado, hecho, muestra = ani(ropa=0.55)
    assert hecho["entrenadas"] == 1 and muestra == b"reforzada" and resultado["ropa_fiel"] == 0.55
