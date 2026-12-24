"""Relevo del entrenador (modo --entrenador): sin ventana, sigue entrenando cuando el programa se cierra.

Al apagar el programa (botón de la PC o del celular) con un entrenamiento en curso o personajes en cola, queda este
proceso: termina el que corre, le arma la ficha, sigue con la cola y se cierra solo. Si el programa se vuelve a abrir
antes, le devuelve todo: el entrenamiento no se corta y la cola sigue donde estaba.
"""
import json
import os
import threading
import time
import traceback
import urllib.request
from pathlib import Path

from puente.procesos import PROTEGIDOS, cerrar_descendientes, marca_relevo, relevo_activo, terminar, vivo

PEDIDO = "relevo.devolver"
REVISAR = 1.0      # segundos entre vueltas
REINTENTAR = 30    # cada cuántos segundos se busca un entrenamiento cortado para retomarlo
ESPERA_FICHA = 600   # lo que se espera, al terminar, a que se acabe de revisar la última ficha


def motor_ocupado(puerto=8188):
    """¿ComfyUI está generando? Apagado, la placa está libre."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                f"http://127.0.0.1:{puerto}/queue", timeout=3) as respuesta:
            datos = json.loads(respuesta.read() or b"{}")
        return bool(datos.get("queue_running") or datos.get("queue_pending"))
    except (OSError, ValueError, AttributeError):
        return False


def programa_abierto():
    """¿Hay un programa que ya se ocupa del entrenador? Es el que dejó su PID en el pedido."""
    try:
        pid = int(marca_relevo().with_name(PEDIDO).read_text(encoding="utf-8"))
        return pid != os.getpid() and vivo(pid)
    except (OSError, ValueError):
        return False


def soltar():
    """El programa se cierra: desde acá, el entrenador es del relevo."""
    try:
        marca_relevo().with_name(PEDIDO).unlink()
    except OSError:
        pass


def recuperar(espera=20):
    """El programa se abre: deja dicho que el entrenador es suyo (también para un relevo que recién esté arrancando) y
    le pide al que haya que suelte la cola y el entrenamiento. True si había uno."""
    try:
        marca_relevo().parent.mkdir(parents=True, exist_ok=True)
        marca_relevo().with_name(PEDIDO).write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass
    activo = relevo_activo()
    if not activo:
        _devolver_cola()
        return False
    pid = int(activo["pid"])
    fin = time.monotonic() + espera
    while relevo_activo() and time.monotonic() < fin:
        time.sleep(0.2)
    if relevo_activo():   # colgado: se cierra solo él; la cola está en disco y el entrenamiento es otro proceso
        terminar(pid, 5)
    try:
        marca_relevo().unlink()
    except OSError:
        pass
    _devolver_cola()
    return True


def _devolver_cola():
    """La cola que se detuvo al apagar vuelve atrás de lo que haya quedado, antes de que el programa la lea."""
    from windows.entrenamiento import COLA_GUARDADA, escribir_json, leer_json
    jobs = marca_relevo().parent / "entrenamientos"
    guardada = jobs / COLA_GUARDADA
    try:
        espera = (leer_json(guardada) or {}).get("pendientes") or []
        if espera:
            cola = leer_json(jobs / "cola.json") or {}
            escribir_json(jobs / "cola.json", {**cola, "pendientes": [*(cola.get("pendientes") or []), *espera]})
        guardada.unlink(missing_ok=True)
    except (OSError, ValueError, AttributeError):
        traceback.print_exc()   # el archivo queda: se vuelve a intentar la próxima vez


def _anotar(entrenador):
    """Lo que el puente le muestra al celular mientras el programa está cerrado."""
    auto = entrenador.estado_auto()
    actual = auto.get("actual") or {}
    datos = {"pid": os.getpid(), "cola": len(auto.get("cola") or []),
             "nombre": str(actual.get("nombre") or actual.get("consulta") or ""), "etapa": str(actual.get("etapa") or "")}
    marca = marca_relevo()
    temporal = marca.with_suffix(".tmp")
    try:
        temporal.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        temporal.replace(marca)
    except OSError:
        pass   # el puente la está leyendo: se escribe en la próxima vuelta


def _fichas_en_revision():
    return any(h.name == "diseno-anime" and h.is_alive() for h in threading.enumerate())


def atender(entrenador, biblioteca, pausa=REVISAR):
    """Hasta que no quede nada por entrenar. Devuelve «terminado» o «devuelto» (el programa se volvió a abrir)."""
    ultimo_reintento, fin, fallos = 0.0, None, 0
    while True:
        if programa_abierto():
            entrenador.ceder()
            return "devuelto"
        entrenador.recoger_pedidos()
        _anotar(entrenador)
        entrenador.estado()   # cierra con su motivo un entrenamiento que se cortó sin dejar resultado
        try:
            entrenador.finalizar(biblioteca, lambda *a, **k: None)
            fallos = 0
        except Exception:  # noqa: BLE001 — una ficha que no se puede guardar no frena la cola
            fallos += 1
            if fallos == 1:
                traceback.print_exc()
        quieto = not (entrenador.auto or entrenador.hay_trabajo())
        if fallos >= 5 and not (entrenador.auto or entrenador.cola or entrenador.corriendo()):
            quieto = True   # la LoRA está guardada; el programa vuelve a intentar la ficha cuando se abra
        if quieto or time.monotonic() - ultimo_reintento > REINTENTAR:
            ultimo_reintento = time.monotonic()
            try:
                if entrenador.reintentar_cortado():
                    quieto = False
            except (OSError, ValueError):
                pass
        if not quieto:
            fin = None
        else:
            fin = fin or time.monotonic()
            if not _fichas_en_revision() or time.monotonic() - fin > ESPERA_FICHA:
                return "terminado"
        time.sleep(pausa)


def correr(data_dir, miniatura):
    """El modo --entrenador. Un solo relevo a la vez."""
    from PySide6.QtCore import QSettings
    from puente.biblioteca import Library
    from windows.entrenamiento import Entrenador
    if relevo_activo() or programa_abierto():
        return 0
    data_dir = Path(data_dir)
    marca_relevo().write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")

    def valor(clave):   # se llama desde varios hilos: un QSettings por lectura
        return QSettings(str(data_dir / "preferencias.ini"), QSettings.Format.IniFormat).value(clave, "", type=str)

    entrenador = None
    try:
        biblioteca = Library(data_dir, thumbnail=miniatura)
        entrenador = Entrenador(lambda: (valor("motor/python"), valor("motor/main")), motor_ocupado, data_dir,
                                lambda: valor("entrenar/carpeta"))
        atender(entrenador, biblioteca)
    finally:
        if entrenador is not None:
            pid = entrenador._pid_entrenando()[0]
            if pid:
                PROTEGIDOS.add(pid)
        cerrar_descendientes(os.getpid())   # búsquedas y descargas a medias; nunca el entrenamiento
        try:
            marca_relevo().unlink()
        except OSError:
            pass
    return 0
