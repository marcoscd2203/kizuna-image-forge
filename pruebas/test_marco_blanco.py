import ast
from pathlib import Path

import numpy as np

FUENTE = Path(__file__).resolve().parents[1] / "entrenador" / "entrenar_lora.py"


def _funcion():   # sin importar el entrenador entero, que carga la placa
    arbol = ast.parse(FUENTE.read_text(encoding="utf8"))
    nodo = next(n for n in arbol.body if isinstance(n, ast.FunctionDef) and n.name == "marco_blanco")
    espacio = {"np": np}
    exec(compile(ast.Module([nodo], []), "marco", "exec"), espacio)
    return espacio["marco_blanco"]


def test_marco_franja_y_escena_limpia():
    marco = _funcion()
    escena = np.full((1216, 832, 3), 110, np.uint8)
    assert not marco(escena)
    entero = escena.copy()
    entero[:60] = entero[-60:] = 255
    entero[:, :40] = entero[:, -40:] = 255
    assert marco(entero) and marco(entero.astype(np.float32) / 255)
    franja = escena.copy()
    franja[:20] = 255
    assert marco(franja)
    ventana = escena.copy()
    ventana[:200, :100] = 255   # una sola esquina clara es una ventana, no un marco
    assert not marco(ventana)
    assert not marco(np.full((1216, 832, 3), 255, np.uint8))   # fondo liso: lo mide «plano»
