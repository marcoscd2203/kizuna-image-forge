"""El autocontrol corrige el lugar, la ropa y los personajes repetidos sin cambiar lo que se pidió."""
import importlib.util
import json
from pathlib import Path

from puente import autocontrol, png

RUTA = Path(__file__).resolve().parents[1] / "entrenador" / "autocontrol.py"
_spec = importlib.util.spec_from_file_location("control_motor", RUTA)
motor = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(motor)

PEDIDO = "1girl, solo, aqua hair, (red dress:1.2), white gloves, forest, standing"
SANA = {"dress": 0.9, "red_dress": 0.8, "gloves": 0.9, "forest": 0.9, "aqua_hair": 0.9}


def fallas(generales, positivo=PEDIDO, caras=((0, 0, 90, 90),)):
    return motor.evaluar(generales, list(caras), autocontrol.esperado([], positivo))


def test_una_imagen_buena_no_se_toca():
    assert fallas(SANA) == []


def test_ve_el_fondo_vacio_la_ropa_que_falta_y_la_copia_sin_cara():
    assert [f["tipo"] for f in fallas({**SANA, "forest": 0.01, "white_background": 0.9})] == ["fondo"]
    assert fallas({**SANA, "forest": 0.01}) == []   # el etiquetador no lo nombra, pero hay un fondo dibujado
    assert [f["tipo"] for f in fallas({"forest": 0.9})] == ["vestuario"]
    assert [f["tipo"] for f in fallas({**SANA, "2girls": 0.8})] == ["clon"]
    assert fallas({**SANA, "2girls": 0.8}, PEDIDO.replace("1girl, solo", "2girls")) == []


def test_de_cerca_no_se_exige_ropa_ni_lugar():
    assert fallas({"aqua_hair": 0.9}, PEDIDO + ", close-up") == []


def test_lo_sexual_queda_afuera():
    for texto in ("nude", "lingerie", "see-through shirt", "(no_panties:1.2)"):
        assert autocontrol.pedido(f"{PEDIDO}, {texto}") == {}


def test_corregir_conserva_todo_lo_pedido():
    grafo = {"1": {"class_type": "CLIPTextEncode", "inputs": {"text": PEDIDO}},
             "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "blurry"}},
             "3": {"class_type": "KSampler", "inputs": {"seed": 5, "cfg": 1.0, "positive": ["1", 0], "negative": ["2", 0]}}}
    malas = fallas({"white_background": 0.9, "2girls": 0.9})
    assert {f["tipo"] for f in malas} == {"clon", "fondo", "vestuario"}
    nuevo = motor.corregir(grafo, malas, 0)
    texto = nuevo["1"]["inputs"]["text"]
    assert motor.conserva_lo_pedido(PEDIDO, texto) and "forest:1.25" in texto and "red dress:1.45" in texto
    assert "simple background" in nuevo["2"]["inputs"]["text"] and "blurry" in nuevo["2"]["inputs"]["text"]
    assert nuevo["3"]["inputs"]["seed"] != 5 and grafo["1"]["inputs"]["text"] == PEDIDO
    assert not motor.conserva_lo_pedido(PEDIDO, texto.replace("standing", "sitting"))


def test_lo_de_una_escena_no_se_le_pega_al_personaje(tmp_path):
    ruta = tmp_path / "autocontrol.json"
    ruta.write_text(json.dumps({"Miku": {"imagenes": 5, "fallas": {"fondo:forest": 5, "vestuario:red_dress": 5}}}), encoding="utf-8")
    assert autocontrol.aprendido(ruta, "Miku") == ([], [])


def test_cuenta_lo_que_corrigio():
    assert png.correcciones(json.dumps({"fallas": ["fondo", "clon"], "quedan": ["clon"]})) == ["el fondo"]
    assert png.correcciones("roto") == [] and png.correcciones(None) == []
