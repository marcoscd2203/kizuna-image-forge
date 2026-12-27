"""Los modelos que miran imágenes, en la placa: mismo resultado, y nunca durante un entrenamiento."""
import os
import json
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import capturas_oficiales as c  # noqa: E402
import memoria_modelos  # noqa: E402
import onnx_placa  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None
try:
    import torch
except ImportError:
    torch = None


def varint(n):
    s = b""
    while n > 127:
        s, n = s + bytes([n & 127 | 128]), n >> 7
    return s + bytes([n])


def campo(k, v):
    return varint(k << 3) + varint(v) if isinstance(v, int) else varint(k << 3 | 2) + varint(len(v)) + v


def modelo_chico():
    """salida = relu(entrada · 2 − 1)"""
    def peso(nombre, x):
        return campo(5, campo(1, 1) + campo(2, 1) + campo(8, nombre) + campo(9, struct.pack("<f", x)))

    def nodo(op, ent, sal):
        return campo(1, b"".join(campo(1, e) for e in ent) + campo(2, sal) + campo(4, op))
    grafo = (nodo(b"Mul", [b"x", b"dos"], b"a") + nodo(b"Sub", [b"a", b"uno"], b"b") + nodo(b"Relu", [b"b"], b"y")
             + peso(b"dos", 2.0) + peso(b"uno", 1.0) + campo(11, campo(1, b"x")) + campo(12, campo(1, b"y")))
    return campo(8, campo(2, 14)) + campo(7, grafo)


class SesionFalsa:
    def __init__(self):
        self.veces = 0

    def run(self, nombres, entradas):
        self.veces += 1
        return [next(iter(entradas.values())) + 1]


@unittest.skipUnless(np, "sin numpy")
class EnLaPlaca(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.h = Path(self.tmp.name) / "herramientas"
        (self.h / "modelos").mkdir(parents=True)
        self.onnx = self.h / "modelos" / "m.onnx"
        self.onnx.write_bytes(modelo_chico())

    def test_lee_el_archivo(self):
        g = onnx_placa.leer(self.onnx)
        self.assertEqual(([n[0] for n in g["nodos"]], g["entradas"], g["salidas"]), (["Mul", "Sub", "Relu"], ["x"], ["y"]))

    @unittest.skipUnless(torch, "sin PyTorch")
    def test_calcula_igual(self):
        r = onnx_placa.Modelo(self.onnx, "cpu").correr(np.array([[0.0, 1.0, 3.0]], dtype=np.float32))
        self.assertEqual(r[0].tolist(), [[0.0, 1.0, 5.0]])

    @unittest.skipUnless(torch, "sin PyTorch")
    def test_las_operaciones_de_camie(self):
        o, t = onnx_placa._operaciones(), torch.tensor
        self.assertEqual(o["ConstantOfShape"](t([2]), at={"value": np.array([7], dtype=np.int64)}).tolist(), [7, 7])
        self.assertEqual(o["Expand"](t([[1.0], [2.0]]), t([1, 2]), at={}).tolist(), [[1, 1], [2, 2]])
        self.assertEqual(o["ReduceSum"](t([[1.0, 2.0]]), t([1]), at={"keepdims": 0}).tolist(), [3])
        self.assertEqual([x.tolist() for x in o["TopK"](t([1.0, 5.0, 3.0]), t([2]), at={})], [[5, 3], [1, 2]])
        self.assertEqual(o["Mod"](t([-1]), t([3]), at={}).tolist(), [2])
        self.assertEqual(o["ScatterElements"](t([0.0, 0.0, 0.0]), t([-1]), t([9.0]), at={}).tolist(), [0, 0, 9])

    def test_un_modelo_con_varias_salidas(self):
        placa = mock.Mock()
        placa.correr.return_value = [np.zeros((1, 1), dtype=np.float32), np.full((1, 1), 4, dtype=np.float32)]
        with mock.patch.object(onnx_placa, "abrir", return_value=placa):
            s = memoria_modelos.Sesion(SesionFalsa(), self.onnx, salida=1)
            dato = {"x": np.zeros((1, 2), dtype=np.float32)}
            self.assertEqual([s.run(None, dato)[0].tolist() for _ in "ab"], [[[4.0]], [[4.0]]])
        self.assertEqual(placa.correr.call_count, 1)   # la segunda vez, de la memoria

    def test_con_un_entrenamiento_no_se_usa(self):
        (self.h.parent / "entrenando.json").write_text("{}")
        self.assertIsNone(onnx_placa.abrir(self.onnx, self.h))

    def test_el_entrenador_usa_la_placa_en_su_turno_y_la_suelta(self):
        self.addCleanup(onnx_placa.turno, False)
        marca = self.h.parent / "entrenando.json"
        marca.write_text(json.dumps({"pid": os.getpid()}))
        placa, normal = mock.Mock(), SesionFalsa()
        placa.correr.return_value = [np.zeros((1, 2), dtype=np.float32)]
        with mock.patch.object(onnx_placa, "abrir", side_effect=lambda _, h: None if onnx_placa.ocupada(h) else placa):
            s = memoria_modelos.Sesion(normal, self.onnx)
            onnx_placa.turno(True)
            s.run(None, {"x": np.zeros((1, 2), dtype=np.float32)})
            self.assertEqual((placa.correr.call_count, normal.veces), (1, 0))
            onnx_placa.turno(False)   # empieza a entrenar: no queda nada en la memoria de video
            self.assertIsNone(s._placa)
            s.run(None, {"x": np.ones((1, 2), dtype=np.float32)})
            self.assertEqual((placa.correr.call_count, normal.veces), (1, 1))
            onnx_placa.turno(True)    # al medir la muestra vuelve
            s.run(None, {"x": np.full((1, 2), 2, dtype=np.float32)})
            self.assertEqual((placa.correr.call_count, normal.veces), (2, 1))
        marca.write_text(json.dumps({"pid": os.getpid() + 1}))   # el entrenamiento es de otro proceso
        self.assertTrue(onnx_placa.ocupada(self.h))

    def test_si_empieza_un_entrenamiento_se_suelta(self):
        placa, normal = mock.Mock(), SesionFalsa()
        placa.correr.return_value = [np.zeros((1, 2), dtype=np.float32)]
        with mock.patch.object(onnx_placa, "abrir", return_value=placa):
            s = memoria_modelos.Sesion(normal, self.onnx)
            s.run(None, {"x": np.zeros((1, 2), dtype=np.float32)})
            self.assertEqual((placa.correr.call_count, normal.veces), (1, 0))
            (self.h.parent / "entrenando.json").write_text("{}")
            s.run(None, {"x": np.ones((1, 2), dtype=np.float32)})
        self.assertEqual((placa.correr.call_count, normal.veces), (1, 1))

    def test_sin_memoria_de_video_sigue_el_procesador(self):
        placa, normal = mock.Mock(), SesionFalsa()
        placa.correr.side_effect = RuntimeError("CUDA out of memory")
        with mock.patch.object(onnx_placa, "abrir", return_value=placa):
            r = memoria_modelos.Sesion(normal, self.onnx).run(None, {"x": np.zeros((1, 2), dtype=np.float32)})
        self.assertEqual((r[0].tolist(), normal.veces), ([[1.0, 1.0]], 1))


class Adelantar(unittest.TestCase):
    def test_mismo_orden_y_sin_llenar_la_memoria(self):
        candado, vivos, tope = threading.Lock(), [0], [0]

        def hacer(n):
            with candado:
                vivos[0] += 1
                tope[0] = max(tope[0], vivos[0])
            time.sleep(0.002 * (n % 3))
            return n * 2
        salida = []
        for n, r in c.adelantar(range(40), hacer, 4, 8):
            with candado:
                vivos[0] -= 1
            salida.append((n, r))
        self.assertEqual(salida, [(n, n * 2) for n in range(40)])
        self.assertLessEqual(tope[0], 9)


if __name__ == "__main__":
    unittest.main()
