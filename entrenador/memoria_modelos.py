"""Memoria de los modelos que miran las imágenes (separador de fondo, etiquetador, CCIP, caras).

La preparación del dataset, el primer intento y el segundo pasan las mismas imágenes por los mismos modelos en el
procesador: el segundo intento de Suou Yuki tardó dos minutos y medio en rehacer lo que ya estaba (23-12-2026). Acá se
guarda la salida de cada entrada, idéntica byte a byte, en datos/herramientas/memoria. Si algo falla, se calcula.
"""
import hashlib
import os
import time
import weakref
import zlib
from pathlib import Path

TOPE = 200 * 1024 ** 2   # lo más viejo sale al pasarlo
_revisadas = set()
_abiertas = weakref.WeakSet()


def soltar_todas():
    """Ningún modelo de estos se queda en la memoria de video: lo pide el entrenador antes de entrenar y de pintar."""
    for sesion in list(_abiertas):
        if sesion._placa is not None:
            sesion._soltar_placa()
        sesion._probada = False   # en el próximo turno puede volver a la placa


def _recortar(carpeta):
    """Una vez por proceso: si pasa el tope, borra lo que hace más que no se usa."""
    if str(carpeta) in _revisadas:
        return
    _revisadas.add(str(carpeta))
    try:
        archivos = sorted(((e.stat().st_mtime, e.stat().st_size, e.path) for e in os.scandir(carpeta) if e.is_file()), reverse=True)
    except OSError:
        return
    suma = 0
    for _, peso, ruta in archivos:
        suma += peso
        if suma > TOPE * 0.8:
            try:
                os.unlink(ruta)
            except OSError:
                pass


class Sesion:
    """Una sesión de onnxruntime que recuerda. Se usa igual: run, get_inputs, get_providers."""

    def __init__(self, sesion, modelo, salida=0):
        """salida: cuál de las salidas del modelo se usa (y se recuerda); run devuelve solo esa."""
        self._sesion, self._salida = sesion, salida
        self._modelo, self._placa, self._probada = Path(modelo), None, False
        _abiertas.add(self)
        modelo = Path(modelo)
        self._marca = f"{modelo.name}:{modelo.stat().st_size}".encode()
        raiz = next((p for p in modelo.parents if p.name == "herramientas"), None)
        self._herramientas = raiz
        self._carpeta = raiz / "memoria" if raiz and os.environ.get("KIF_SIN_MEMORIA") != "1" else None
        if self._carpeta:
            try:
                self._carpeta.mkdir(exist_ok=True)
                _recortar(self._carpeta)
            except OSError:
                self._carpeta = None

    def __getattr__(self, nombre):
        return getattr(self._sesion, nombre)

    def _ruta(self, dato):
        import numpy as np
        h = hashlib.blake2b(self._marca + str((dato.shape, dato.dtype.str)).encode(), digest_size=16)
        h.update(np.ascontiguousarray(dato).data)
        return self._carpeta / h.hexdigest()

    def _calcular(self, nombre, lote):
        """En la placa si está libre (entrenador/onnx_placa.py: mismas decisiones, de 4 a 30 veces más rápido); si no, en el procesador."""
        if self._herramientas is not None:
            import onnx_placa
            if self._placa is not None and onnx_placa.ocupada(self._herramientas):
                self._soltar_placa()   # empezó un entrenamiento: la memoria de video es suya
            if not self._probada:
                self._probada = True
                self._placa = onnx_placa.abrir(self._modelo, self._herramientas)
            if self._placa is not None:
                try:
                    return self._placa.correr(lote)
                except Exception as error:  # noqa: BLE001 — sin memoria de video sigue el procesador
                    print(f"DETALLE: {self._modelo.name} pasa al procesador ({type(error).__name__}).", flush=True)
                    self._soltar_placa()
        return self._sesion.run(None, {nombre: lote})

    def _soltar_placa(self):
        self._placa = None
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass

    def _leer(self, ruta):
        import numpy as np
        try:
            cabeza, cuerpo = ruta.read_bytes().split(b"\n", 1)
            tipo, *forma = cabeza.decode().split()
            salida = np.frombuffer(zlib.decompress(cuerpo), dtype=tipo).reshape([int(n) for n in forma]).copy()
            if time.time() - ruta.stat().st_mtime > 86400:
                os.utime(ruta)   # la usada queda; la vieja sale primero
            return salida
        except (OSError, ValueError, zlib.error, TypeError):
            return None

    def _guardar(self, ruta, salida):
        parcial = ruta.with_name(f"{ruta.name}.{os.getpid()}")
        try:
            parcial.write_bytes(f"{salida.dtype.str} {' '.join(map(str, salida.shape))}\n".encode()
                                + zlib.compress(salida.tobytes(), 1))
            os.replace(parcial, ruta)
        except OSError:
            parcial.unlink(missing_ok=True)

    def run(self, nombres, entradas, *resto):
        """Solo con una entrada y todas las salidas por defecto (así se usan acá); lo demás va directo al modelo."""
        import numpy as np
        if nombres is not None or len(entradas) != 1 or resto:
            return self._sesion.run(nombres, entradas, *resto)
        (nombre, lote), = entradas.items()
        if self._carpeta is None:
            return [self._calcular(nombre, lote)[self._salida]] if self._salida else self._calcular(nombre, lote)
        rutas = [self._ruta(lote[i:i + 1]) for i in range(len(lote))]
        salidas = [self._leer(r) for r in rutas]
        faltan = [i for i, s in enumerate(salidas) if s is None]
        if faltan:
            nuevas = self._calcular(nombre, lote[faltan] if len(faltan) < len(lote) else lote)
            nuevas = nuevas[self._salida:self._salida + 1] if self._salida else nuevas
            if len(nuevas[0]) != len(faltan):
                return nuevas if len(faltan) == len(lote) else self._sesion.run(None, entradas)
            for j, i in enumerate(faltan):
                salidas[i] = nuevas[0][j:j + 1]
                self._guardar(rutas[i], salidas[i])
        return [np.concatenate(salidas)]
