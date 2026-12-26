"""La capa directa del entrenador da lo mismo que la de siempre: salida, gradientes y con bloques recalculados."""
import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
from capa_directa import LinealConLora  # noqa: E402

F = torch.nn.functional


def caso(tipo):
    torch.manual_seed(3)
    return (torch.randn(2, 7, 24, dtype=tipo), torch.randn(4, 24, dtype=torch.float32), torch.randn(16, 4, dtype=torch.float32),
            torch.randn(16, 24, dtype=tipo))


def comun(x, abajo, arriba, base, escala):
    return F.linear(x, base) + F.linear(F.linear(x, abajo.to(x.dtype)), arriba.to(x.dtype)) * escala


@pytest.mark.parametrize("tipo,margen", [(torch.float32, 1e-4), (torch.bfloat16, 0.06)])
@pytest.mark.parametrize("recalcular", [False, True])
def test_igual_que_la_comun(tipo, margen, recalcular):
    from torch.utils.checkpoint import checkpoint
    salidas = []
    for cuenta in (comun, LinealConLora.apply):
        x, abajo, arriba, base = caso(tipo)
        for t in (x, abajo, arriba):
            t.requires_grad_(True)
        y = checkpoint(cuenta, x, abajo, arriba, base, 0.25, use_reentrant=False) if recalcular else cuenta(x, abajo, arriba, base, 0.25)
        (y.float() ** 2).mean().backward()
        salidas.append([t.detach().float() for t in (y, x.grad, abajo.grad, arriba.grad)])
        assert abajo.grad.dtype == arriba.grad.dtype == torch.float32
    for a, b in zip(*salidas):
        assert (a - b).norm() <= margen * a.norm()


def test_derivada_exacta():
    x, abajo, arriba, base = (t.double() for t in caso(torch.float32))
    for t in (x, abajo, arriba):
        t.requires_grad_(True)
    assert torch.autograd.gradcheck(lambda *t: LinealConLora.apply(*t, base, 0.25), (x, abajo, arriba))
