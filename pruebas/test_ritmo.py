"""El ritmo de aprendizaje: constante por defecto y, a pedido, suave al final."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import entrenar_lora as e  # noqa: E402


class Ritmo(unittest.TestCase):
    def test_constante_por_defecto(self):
        self.assertEqual({e.ritmo(p, 700, 0) for p in range(700)}, {1.0})

    def test_baja_solo_al_final(self):
        serie = [e.ritmo(p, 700, 0.5) for p in range(701)]
        self.assertEqual(set(serie[:351]), {1.0})
        self.assertEqual(serie, sorted(serie, reverse=True))
        self.assertAlmostEqual(serie[-1], 0.1)

    def test_cambia_el_optimizador(self):
        try:
            import torch
        except ImportError:
            self.skipTest("sin torch")
        from types import SimpleNamespace
        nodos = SimpleNamespace(_create_optimizer=lambda nombre, p, lr: torch.optim.AdamW(p, lr=lr))
        peso = torch.nn.Parameter(torch.ones(2))
        vistos = []
        with e.suavizar_final(nodos, SimpleNamespace(pasos=4, suavizar=0.5)):
            op = nodos._create_optimizer("AdamW", [peso], 0.01)
            for _ in range(4):
                peso.grad = torch.ones(2)
                op.step()
                vistos.append(round(op.param_groups[0]["lr"], 5))
        self.assertEqual(vistos, [0.01, 0.01, 0.01, 0.0055])

    def test_cuenta_el_tiempo_de_cada_fase(self):
        import contextlib
        import io
        from unittest import mock
        guardado = dict(e._fases)
        try:
            e._fases.update(clave="", desde=0.0, tiempos={})
            with mock.patch.object(e.time, "time", side_effect=[10, 15, 40, 42]), contextlib.redirect_stdout(io.StringIO()):
                e.fase("preparar"); e.fase("entrenar"); e.fase("entrenar", 1); e.fase("preparar")
            self.assertEqual(e._fases["tiempos"], {"preparar": 5, "entrenar": 27})
        finally:
            e._fases.clear()
            e._fases.update(guardado)


if __name__ == "__main__":
    unittest.main()
