"""El autocontrol ya abierto (puente/ayudante.py) y el retoque de caras con los pasos justos."""
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "entrenador")]

from puente.ayudante import Ayudante  # noqa: E402
import retocar_caras as rc  # noqa: E402

FALSO = """
import json, sys
for linea in sys.stdin:
    p = json.loads(linea)
    if p["argumentos"] == ["morir"]:
        sys.exit(1)
    print("DETALLE: ruido", flush=True)
    print(json.dumps({"listo": p["id"]}), flush=True)
"""


def esperar(tarea, limite=15):
    fin = time.time() + limite
    while tarea.poll() is None and time.time() < fin:
        time.sleep(0.05)
    return tarea.poll()


def abrir(tmp_path, texto=FALSO):
    script = tmp_path / "falso.py"
    script.write_text(texto, encoding="utf-8")
    a = Ayudante()
    assert a.preparar(sys.executable, script, tmp_path, tmp_path)
    return a


def test_atiende_varias_con_un_solo_proceso(tmp_path):
    a = abrir(tmp_path)
    try:
        pid = a.process.pid
        assert [esperar(a.pedir([str(i)])) for i in range(3)] == [0, 0, 0]
        assert a.preparar(sys.executable, tmp_path / "falso.py", tmp_path, tmp_path) and a.process.pid == pid
    finally:
        a.cerrar()


def test_si_se_cae_la_imagen_no_queda_esperando(tmp_path):
    a = abrir(tmp_path)
    assert esperar(a.pedir(["morir"])) == 0
    a.process.wait(5)
    assert a.pedir(["otra"]) is None   # comfy.py abre entonces un proceso por imagen


def test_sin_abrir_no_atiende():
    assert Ayudante().pedir(["x"]) is None


def test_se_cierra_con_el_programa(tmp_path):
    (tmp_path / "herramientas").mkdir()
    a = Ayudante()
    assert a.preparar(sys.executable, RAIZ / "entrenador" / "autocontrol.py", tmp_path / "herramientas", tmp_path)
    a.process.stdin.close()
    assert a.process.wait(20) == 0


def test_se_cierra_si_empieza_un_entrenamiento(tmp_path):
    (tmp_path / "herramientas").mkdir()
    (tmp_path / "entrenando.json").write_text("{}", encoding="utf-8")
    a = Ayudante()
    assert a.preparar(sys.executable, RAIZ / "entrenador" / "autocontrol.py", tmp_path / "herramientas", tmp_path)
    assert a.process.wait(20) == 0


def grafo(pasos, cfg):
    return {"1": {"class_type": "VAELoader", "inputs": {}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "1girl, full body"}},
            "5": {"class_type": "KSampler", "inputs": {"steps": pasos, "cfg": cfg, "seed": 1, "positive": ["2", 0]}},
            "6": {"class_type": "VAEDecode", "inputs": {}}}


def test_retoque_con_los_pasos_justos():
    pasos = lambda p, cfg: rc.grafo_cerca(grafo(p, cfg), "x.png")["5"]["inputs"]["steps"]  # noqa: E731
    assert pasos(10, 1.0) == 6 and pasos(20, 1.0) == 12
    assert pasos(4, 1.0) == 4      # nunca más que los pedidos
    assert pasos(30, 4.0) == 30    # solo en Turbo
