"""Corre en la placa, con el PyTorch de ComfyUI, los modelos ONNX que miran las imágenes (CCIP, etiquetador WD, separador).

El onnxruntime instalado solo usa el procesador: revisar las 963 escenas de la web oficial de Karuizawa Kei llevó 25 minutos
con la placa libre (26-12-2026). Acá se lee el archivo .onnx y se ejecutan las mismas operaciones con los mismos pesos, sin instalar
nada. Una operación que no está en la lista, falta de memoria o un entrenamiento en curso: sigue el procesador, como siempre."""
import json
import os
import struct
from pathlib import Path

LIBRE_MINIMO = 2 * 1024 ** 3   # memoria de video libre para usarla: nunca se le saca a ComfyUI ni al entrenamiento


# Lectura del archivo (protobuf) ----------------------------------------------------------------
def _varint(b, i):
    r = s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 127) << s
        s += 7
        if c < 128:
            return r, i


def _campos(b):
    i, n = 0, len(b)
    while i < n:
        clave, i = _varint(b, i)
        tipo = clave & 7
        if tipo == 0:
            v, i = _varint(b, i)
        elif tipo == 2:
            largo, i = _varint(b, i)
            v = b[i:i + largo]
            i += largo
        elif tipo in (1, 5):
            largo = 8 if tipo == 1 else 4
            v = b[i:i + largo]
            i += largo
        else:
            raise ValueError("archivo ONNX desconocido")
        yield clave >> 3, v


def _con_signo(v):
    return v - (1 << 64) if v >= 1 << 63 else v


def _enteros(v):
    if isinstance(v, int):
        return [_con_signo(v)]
    salida, i = [], 0
    while i < len(v):
        x, i = _varint(v, i)
        salida.append(_con_signo(x))
    return salida


def _tensor(b):
    import numpy as np
    dims, tipo, crudo, sueltos, nombre = [], 1, None, [], ""
    for k, v in _campos(b):
        if k == 1:
            dims += _enteros(v)
        elif k == 2:
            tipo = v
        elif k == 4:
            sueltos += struct.unpack(f"<{len(v) // 4}f", v)
        elif k in (5, 7):
            sueltos += _enteros(v)
        elif k == 8:
            nombre = bytes(v).decode()
        elif k == 9:
            crudo = v
        elif k in (13, 14) and v:
            raise ValueError("pesos en otro archivo")
    clase = {1: np.float32, 6: np.int32, 7: np.int64, 9: np.bool_, 10: np.float16, 11: np.float64}[tipo]
    datos = np.frombuffer(crudo, dtype=clase) if crudo is not None else np.array(sueltos, dtype=clase)
    return nombre, datos.reshape(dims).copy()


def _atributo(b):
    c, floats, ints = {}, [], []
    for k, v in _campos(b):
        if k == 7:
            floats += struct.unpack(f"<{len(v) // 4}f", v)
        elif k == 8:
            ints += _enteros(v)
        else:
            c[k] = v
    nombre, tipo = bytes(c[1]).decode(), c.get(20)
    valor = {1: lambda: struct.unpack("<f", c[2])[0], 2: lambda: _con_signo(c.get(3, 0)), 3: lambda: bytes(c.get(4, b"")).decode(),
             4: lambda: _tensor(c[5])[1], 5: lambda: _grafo(c[6]), 6: lambda: floats, 7: lambda: ints}[tipo]()
    return nombre, valor


def _grafo(b):
    nodos, pesos, entradas, salidas = [], {}, [], []
    for k, v in _campos(b):
        if k == 1:
            ent, sal, op, at = [], [], "", {}
            for k2, v2 in _campos(v):
                if k2 == 1:
                    ent.append(bytes(v2).decode())
                elif k2 == 2:
                    sal.append(bytes(v2).decode())
                elif k2 == 4:
                    op = bytes(v2).decode()
                elif k2 == 5:
                    nombre, valor = _atributo(v2)
                    at[nombre] = valor
            nodos.append((op, ent, sal, at))
        elif k == 5:
            nombre, valor = _tensor(v)
            pesos[nombre] = valor
        elif k in (11, 12):
            (entradas if k == 11 else salidas).append(bytes(dict(_campos(v))[1]).decode())
    return {"nodos": nodos, "pesos": pesos, "entradas": [e for e in entradas if e not in pesos], "salidas": salidas}


def leer(ruta):
    b = memoryview(Path(ruta).read_bytes())
    return next(_grafo(v) for k, v in _campos(b) if k == 7)


# Las operaciones --------------------------------------------------------------------------------
def _lista(x):
    return [int(v) for v in x.reshape(-1).tolist()]


def _rellenos(at, x, nucleo, pasos, dilata):
    auto = at.get("auto_pad", "NOTSET")
    if auto in ("NOTSET", ""):
        return list(at.get("pads") or [0] * 4)
    if auto == "VALID":
        return [0] * 4
    antes, despues = [], []
    for lado, k, s, d in zip(x.shape[2:], nucleo, pasos, dilata):
        total = max(0, (-(-lado // s) - 1) * s + (k - 1) * d + 1 - lado)
        antes.append(total // 2 if auto == "SAME_UPPER" else total - total // 2)
        despues.append(total - antes[-1])
    return antes + despues


def _operaciones():
    import torch
    import torch.nn.functional as f

    def reducir(x, ejes=None, *, at):
        ejes = _lista(ejes) if ejes is not None else at.get("axes")
        return x.mean(dim=ejes or list(range(x.dim())), keepdim=bool(at.get("keepdims", 1)))

    def conv(x, w, b=None, *, at):
        nucleo, pasos, dilata = list(w.shape[2:]), at.get("strides", [1, 1]), at.get("dilations", [1, 1])
        p = _rellenos(at, x, nucleo, pasos, dilata)
        if p[:2] != p[2:]:
            x, p = f.pad(x, (p[1], p[3], p[0], p[2])), [0, 0]
        return f.conv2d(x, w, b, pasos, p[:2], dilata, at.get("group", 1))

    def maxpool(x, *, at):
        nucleo, pasos = at["kernel_shape"], at.get("strides", [1, 1])
        p = _rellenos(at, x, nucleo, pasos, [1, 1])
        if p[:2] != p[2:]:
            x, p = f.pad(x, (p[1], p[3], p[0], p[2]), value=float("-inf")), [0, 0]
        return f.max_pool2d(x, nucleo, pasos, p[:2], ceil_mode=bool(at.get("ceil_mode", 0)))

    def reshape(x, forma, *, at):
        forma = _lista(forma)
        return x.reshape([x.shape[i] if v == 0 and not at.get("allowzero") else v for i, v in enumerate(forma)])

    def partir(x, partes=None, *, at):
        eje = at.get("axis", 0)
        partes = _lista(partes) if partes is not None else at.get("split")
        return torch.split(x, partes or x.shape[eje] // at["_salidas"], dim=eje)

    def tajada(x, desde, hasta, ejes=None, pasos=None, *, at):
        desde, hasta = _lista(desde), _lista(hasta)
        ejes = _lista(ejes) if ejes is not None else range(len(desde))
        indice = [slice(None)] * x.dim()
        for i, a, b, s in zip(ejes, desde, hasta, _lista(pasos) if pasos is not None else [1] * len(desde)):
            if s < 1:
                raise ValueError("Slice al revés")
            indice[i] = slice(a, b, s)
        return x[tuple(indice)]

    def juntar(x, i, *, at):
        eje = at.get("axis", 0) % x.dim()
        i = i.to(x.device).long()
        i = torch.where(i < 0, i + x.shape[eje], i)
        return x.index_select(eje, i.reshape(-1)).reshape((*x.shape[:eje], *i.shape, *x.shape[eje + 1:]))

    def forma(x, *, at):
        return torch.tensor(list(x.shape)[at.get("start", 0):at.get("end")], dtype=torch.int64)

    def expandir(x, ejes=None, *, at):
        ejes = _lista(ejes) if ejes is not None else at["axes"]
        for e in sorted(e % (x.dim() + len(ejes)) for e in ejes):
            x = x.unsqueeze(e)
        return x

    def apretar(x, ejes=None, *, at):
        ejes = _lista(ejes) if ejes is not None else at.get("axes")
        return x.squeeze(tuple(ejes)) if ejes else x.squeeze()

    def gemm(a, b, c=None, *, at):
        r = at.get("alpha", 1.0) * (a.T if at.get("transA") else a) @ (b.T if at.get("transB") else b)
        return r if c is None else r + at.get("beta", 1.0) * c

    def norma(x, w, b=None, *, at):
        eje = at.get("axis", -1) % x.dim()
        return f.layer_norm(x, x.shape[eje:], w, b, at.get("epsilon", 1e-5))

    def agrandar(x, _roi=None, escalas=None, tamano=None, *, at):
        if at.get("mode") != "linear" or at.get("coordinate_transformation_mode") not in ("half_pixel", "pytorch_half_pixel"):
            raise ValueError("Resize sin equivalente")
        if tamano is not None:
            return f.interpolate(x, size=_lista(tamano)[2:], mode="bilinear", align_corners=False)
        e = [float(v) for v in escalas.reshape(-1).tolist()][2:]
        return f.interpolate(x, scale_factor=e, mode="bilinear", align_corners=False, recompute_scale_factor=False)

    def constante(forma, *, at):
        valor = at.get("value")
        valor = torch.zeros(1) if valor is None else torch.from_numpy(valor)
        return torch.full(_lista(forma), valor.reshape(-1)[0].item(), dtype=valor.dtype)

    def sumar_ejes(x, ejes=None, *, at):
        ejes = _lista(ejes) if ejes is not None else at.get("axes")
        if not ejes and at.get("noop_with_empty_axes"):
            return x
        return x.sum(dim=ejes or list(range(x.dim())), keepdim=bool(at.get("keepdims", 1)))

    def mayores(x, k, *, at):
        return torch.topk(x, _lista(k)[0], dim=at.get("axis", -1), largest=bool(at.get("largest", 1)), sorted=bool(at.get("sorted", 1)))

    def resto(a, b, *, at):
        return torch.fmod(a, b) if at.get("fmod") else torch.remainder(a, b)

    def repartir(x, i, nuevos, *, at):
        if at.get("reduction", "none") != "none":
            raise ValueError("ScatterElements que acumula")
        eje = at.get("axis", 0) % x.dim()
        i = i.long()
        return x.scatter(eje, torch.where(i < 0, i + x.shape[eje], i), nuevos)

    tipos = {1: torch.float32, 6: torch.int32, 7: torch.int64, 9: torch.bool, 10: torch.float16, 11: torch.float64}

    def dividir(a, b, *, at):
        return a / b if a.is_floating_point() else torch.div(a, b, rounding_mode="trunc")
    return {
        "Add": lambda a, b, at: a + b, "Sub": lambda a, b, at: a - b, "Mul": lambda a, b, at: a * b, "Div": dividir,
        "Pow": lambda a, b, at: torch.pow(a, b), "Sqrt": lambda a, at: a.sqrt(), "MatMul": lambda a, b, at: a @ b,
        "Relu": lambda a, at: a.relu(), "Tanh": lambda a, at: a.tanh(), "Sigmoid": lambda a, at: a.sigmoid(),
        "Softmax": lambda a, at: a.softmax(at.get("axis", -1)), "Equal": lambda a, b, at: a == b,
        "Transpose": lambda a, at: a.permute(at["perm"]), "Cast": lambda a, at: a.to(tipos[at["to"]]),
        "Concat": lambda *a, at: torch.cat(a, dim=at["axis"]), "Identity": lambda a, at: a,
        "Constant": lambda at: torch.from_numpy(at["value"]) if "value" in at else torch.tensor(at.get("value_int", at.get("value_float"))),
        "ReduceMean": reducir, "Conv": conv, "MaxPool": maxpool, "Reshape": reshape, "Split": partir, "Slice": tajada, "Gather": juntar,
        "Shape": forma, "Unsqueeze": expandir, "Squeeze": apretar, "Gemm": gemm, "LayerNormalization": norma, "Resize": agrandar,
        "Erf": lambda a, at: torch.erf(a), "Where": lambda c, a, b, at: torch.where(c, a, b), "ConstantOfShape": constante,
        "Expand": lambda x, forma, at: x.expand(torch.broadcast_shapes(tuple(x.shape), tuple(_lista(forma)))),
        "ReduceSum": sumar_ejes, "TopK": mayores, "Mod": resto, "ScatterElements": repartir,
    }


class Modelo:
    """El modelo entero en la placa. correr(arreglo de numpy) → lista de arreglos, igual que onnxruntime."""

    def __init__(self, ruta, donde="cuda"):
        import torch
        self.torch, self.donde = torch, donde
        self.grafo = leer(ruta)
        self.ops = _operaciones()
        faltan = {n[0] for n in self.grafo["nodos"]} - set(self.ops) - {"If"}
        if faltan or len(self.grafo["entradas"]) != 1:
            raise ValueError("operaciones sin equivalente: " + ", ".join(sorted(faltan)))
        # los enteros son formas y posiciones: se quedan en el procesador, que es donde se leen
        self.pesos = {n: self._poner(torch.from_numpy(v)) for n, v in self.grafo["pesos"].items()}
        self.usos = {}
        for i, (_, ent, _, at) in enumerate(self.grafo["nodos"]):
            for e in ent + [x for g in at.values() if isinstance(g, dict) for n in g["nodos"] for x in n[1]]:
                self.usos[e] = i

    def _poner(self, t):
        return t.to(self.donde) if t.is_floating_point() and t.dim() else t

    def _andar(self, grafo, valores, soltar=None):
        torch = self.torch
        for i, (op, ent, sal, at) in enumerate(grafo["nodos"]):
            if op == "If":
                rama = at["then_branch" if bool(valores[ent[0]]) else "else_branch"]
                propios = {**valores, **{n: self._poner(torch.from_numpy(v)) for n, v in rama["pesos"].items()}}
                r = self._andar(rama, propios)
            else:
                args = [valores[e] if e else None for e in ent]
                en_placa = any(a is not None and a.device.type == self.donde for a in args)
                if en_placa and op in ("Add", "Sub", "Mul", "Div", "Pow", "Concat", "MatMul", "Where", "Equal", "Mod", "ScatterElements"):
                    args = [a.to(self.donde) for a in args]
                r = self.ops[op](*args, at={**at, "_salidas": len(sal)} if op == "Split" else at)
                r = list(r) if isinstance(r, (tuple, list)) else [r]
            valores.update(zip(sal, r))
            if soltar:
                for e in ent:
                    if soltar.get(e) == i and e not in self.pesos and e not in grafo["salidas"]:
                        valores.pop(e, None)
        return [valores[s] for s in grafo["salidas"]]

    def correr(self, dato):
        # sin el redondeo rápido de las convoluciones (TF32): las mismas decisiones que el procesador
        with self.torch.inference_mode(), self.torch.backends.cudnn.flags(enabled=True, allow_tf32=False):
            entrada = self.torch.from_numpy(dato).to(self.donde)
            r = self._andar(self.grafo, {**self.pesos, self.grafo["entradas"][0]: entrada}, self.usos)
            return [x.cpu().numpy() for x in r]


# Cuándo se usa ----------------------------------------------------------------------------------
_turno = {"mio": False}


def turno(mio):
    """El entrenador avisa cuándo la placa le sobra (al preparar y al medir) y cuándo no (al entrenar y al pintar). La marca de
    «entrenando» es suya: sin esto se bloqueaba solo y toda su preparación iba por el procesador (Shizuku, 26-12-2026: 211 de
    943 segundos). Al terminar el turno se suelta la memoria de video de todos los modelos abiertos."""
    _turno["mio"] = bool(mio)
    import memoria_modelos
    memoria_modelos.soltar_todas()   # también al empezar el turno: así vuelven a intentar la placa


def ocupada(herramientas):
    marca = Path(herramientas).parent / "entrenando.json"
    if not marca.exists():
        return False
    if _turno["mio"]:
        try:
            return json.loads(marca.read_text(encoding="utf-8")).get("pid") != os.getpid()
        except (OSError, ValueError, AttributeError):
            pass
    return True


def abrir(ruta, herramientas):
    """El modelo en la placa, o None si conviene el procesador."""
    if os.environ.get("KIF_SIN_PLACA") == "1" or ocupada(herramientas):
        return None
    try:
        import torch
        if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0] < LIBRE_MINIMO:
            return None
        return Modelo(ruta)
    except Exception as error:  # noqa: BLE001 — la placa es una ayuda: sin ella sigue el procesador
        print(f"DETALLE: el modelo {Path(ruta).name} sigue en el procesador ({type(error).__name__}: {error}).", flush=True)
        return None
