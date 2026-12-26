"""Las capas que entrena la LoRA, calculadas de una sola vez (26-12-2026).

El modo «bypass» de ComfyUI pasa cada capa por su mecanismo genérico (mover pesos entre memorias, flujos, autocast) y, para
volver hacia atrás, autograd guarda por cada capa una copia del peso convertido: unos 140 MB por bloque que solo sirven para
repetir una multiplicación. Acá la capa y su LoRA son una sola operación con su derivada escrita a mano: el peso se convierte
de nuevo al volver, no se guarda, y entran más bloques en la memoria de video. La cuenta es la misma.
"""
import torch
import torch.nn.functional as F
from torch.autograd.function import once_differentiable


class LinealConLora(torch.autograd.Function):
    """y = x·W + escala·(x·abajo)·arriba. W está congelado; solo llevan gradiente x, abajo y arriba."""

    @staticmethod
    def forward(ctx, x, abajo, arriba, base, escala):
        ctx.base, ctx.escala = base, escala
        h = F.linear(x, abajo.to(x.dtype))
        y = F.linear(x, base.to(x.dtype))
        y.add_(F.linear(h, arriba.to(x.dtype)), alpha=escala)
        ctx.save_for_backward(x, h, abajo, arriba)
        return y

    @staticmethod
    @once_differentiable
    def backward(ctx, g):
        x, h, abajo, arriba = ctx.saved_tensors
        t = x.dtype
        gh = F.linear(g, arriba.to(t).t()) * ctx.escala
        gx = None
        if ctx.needs_input_grad[0]:
            gx = F.linear(g, ctx.base.to(t).t())
            gx.add_(F.linear(gh, abajo.to(t).t()))
        g_abajo = gh.reshape(-1, gh.shape[-1]).t() @ x.reshape(-1, x.shape[-1])
        g_arriba = (g.reshape(-1, g.shape[-1]).t() @ h.reshape(-1, h.shape[-1])) * ctx.escala
        return gx, g_abajo.to(abajo.dtype), g_arriba.to(arriba.dtype), None, None


def sirve(gancho):
    """Solo las capas densas sin sesgo ni pesos envueltos, con una LoRA común; el resto sigue por el camino de ComfyUI."""
    m, a = gancho.module, gancho.adapter
    peso = getattr(m, "weight", None)
    return (isinstance(m, torch.nn.Linear) and peso is not None and type(peso) in (torch.Tensor, torch.nn.Parameter)
            and peso.ndim == 2 and getattr(m, "bias", None) is None
            and not getattr(m, "weight_function", None) and type(a).__name__ == "LoraDiff"
            and getattr(a, "lora_mid", None) is None)


def activar(bypass, dispositivo, tipo_calculo=torch.bfloat16, tipo_guardado=None):
    """Parche para BypassForwardHook.inject. tipo_guardado: cómo queda el peso congelado en la placa (None, como está)."""
    from unittest.mock import patch
    inyectar = bypass.BypassForwardHook.inject
    cuenta = {"directas": 0, "comunes": 0}

    def inject(self):
        if self.original_forward is not None or not sirve(self):
            cuenta["comunes"] += self.original_forward is None
            return inyectar(self)
        inyectar(self)
        base = self.module.weight.detach()
        base = base.to(device=dispositivo, dtype=tipo_guardado or base.dtype)
        a = self.adapter
        abajo, arriba = a.lora_down.weight, a.lora_up.weight
        escala = float(a.alpha) / a.rank * float(getattr(a, "multiplier", 1.0))

        def directa(x, *_, **__):
            return LinealConLora.apply(x.to(tipo_calculo), abajo, arriba, base, escala)

        self.module.forward = directa
        cuenta["directas"] += 1
    return patch.object(bypass.BypassForwardHook, "inject", inject), cuenta
