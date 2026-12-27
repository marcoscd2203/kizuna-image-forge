"""Accesorios que la LoRA inventó: están en la muestra y en ninguna lámina (Ani, 26-12-2026)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import entrenar_lora as e  # noqa: E402

ESCRITAS = {"black_dress", "lace_choker", "black_gloves", "belt"}


def test_lo_inventado_se_encuentra():
    vistas = {"chain": 0.8, "cross": 0.7, "black_gloves": 0.9, "black_belt": 0.9, "black_dress": 0.99}
    assert e.prendas_de_mas(vistas, [{"chain": 0.02}, {"cross": 0.1}], ESCRITAS) == ["chain", "cross"]


def test_no_sobra_lo_que_alguna_lamina_muestra_aunque_sea_dudoso():
    assert e.prendas_de_mas({"cross_earrings": 0.8}, [{}, {"hoop_earrings": 0.2}], ESCRITAS) == []


def test_ni_lo_dudoso_ni_lo_que_no_es_accesorio():
    vistas = {"chain": 0.4, "skirt": 0.9, "high_heels": 0.9, "hair_bell": 0.9, "red_belt": 0.9}
    assert e.prendas_de_mas(vistas, [{}], ESCRITAS) == []


def test_el_vendaje_de_color_es_del_traje():
    rasgos, ropa = e.rasgos_y_ropa(["blonde_hair", "black_bandages", "single_arm_wrap", "bandages", "white_shirt"])
    assert "black_bandages" in ropa and "single_arm_wrap" in ropa and "bandages" in rasgos
