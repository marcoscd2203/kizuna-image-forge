"""Procesos de Windows sin dependencias externas: quién usa un puerto, si un PID sigue vivo, cerrarlo.

Lo usa el motor para apagar un ComfyUI que no abrió este programa, y el puente para saber
si la PC está entrenando una LoRA (la GPU no alcanza para entrenar y generar a la vez).
"""
import json
import os
import re
import subprocess
import time
from pathlib import Path

ES_WINDOWS = os.name == "nt"
STILL_ACTIVE = 259
QUERY_LIMITED = 0x1000
TERMINATE = 0x0001
SYNCHRONIZE = 0x00100000


def _kernel():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    k.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                             ctypes.POINTER(wintypes.DWORD))
    k.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    return ctypes, wintypes, k


def vivo(pid):
    if not pid or pid <= 0:
        return False
    if not ES_WINDOWS:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    ctypes, wintypes, k = _kernel()
    h = k.OpenProcess(QUERY_LIMITED, False, pid)
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == STILL_ACTIVE
    finally:
        k.CloseHandle(h)


def creado(pid):
    """Cuándo arrancó ese proceso (segundos desde 1970), o 0 si no se puede saber."""
    if not ES_WINDOWS or not pid or pid <= 0:
        return 0.0
    ctypes, wintypes, k = _kernel()
    h = k.OpenProcess(QUERY_LIMITED, False, pid)
    if not h:
        return 0.0
    try:
        k.GetProcessTimes.argtypes = (wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4)
        tiempos = [wintypes.FILETIME() for _ in range(4)]
        if not k.GetProcessTimes(h, *map(ctypes.byref, tiempos)):
            return 0.0
        return ((tiempos[0].dwHighDateTime << 32) + tiempos[0].dwLowDateTime) / 1e7 - 11644473600
    finally:
        k.CloseHandle(h)


def sigue(pid, inicio=0):
    """¿Sigue vivo el proceso que empezó a trabajar en «inicio»? Al reiniciar, Windows le da el mismo número a otro
    programa: uno creado bastante después no es el entrenamiento (y no hay que esperarlo ni, menos, cerrarlo)."""
    if not vivo(pid):
        return False
    try:
        inicio = float(inicio or 0)
    except (TypeError, ValueError):
        inicio = 0
    return not inicio or creado(pid) <= inicio + 300


def sin_sesion():
    """True si este proceso corre en la sesión 0 de Windows: lo arrancó el encendido de la PC, sin que nadie iniciara
    sesión. Ahí las ventanas no se ven."""
    if not ES_WINDOWS:
        return False
    ctypes, wintypes, k = _kernel()
    sesion = wintypes.DWORD(1)
    return bool(k.ProcessIdToSessionId(wintypes.DWORD(os.getpid()), ctypes.byref(sesion))) and sesion.value == 0


def arranque_pc():
    """Cuándo arrancó Windows (segundos desde 1970), o 0 si no se puede saber."""
    if not ES_WINDOWS:
        return 0.0
    ctypes, _, k = _kernel()
    k.GetTickCount64.restype = ctypes.c_ulonglong
    return time.time() - k.GetTickCount64() / 1000


def ruta(pid):
    """Ruta completa del ejecutable del proceso, o "" si no se puede leer."""
    if not ES_WINDOWS or not pid:
        return ""
    ctypes, wintypes, k = _kernel()
    h = k.OpenProcess(QUERY_LIMITED, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        return buf.value if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
    finally:
        k.CloseHandle(h)


def tiempo_cpu(pid):
    """Segundos de procesador que lleva usados, o -1 si no se puede leer. Si no crece, el proceso está parado."""
    if not ES_WINDOWS or not pid:
        return -1.0
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    k.GetProcessTimes.argtypes = (wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4)
    h = k.OpenProcess(0x1000, False, int(pid))
    if not h:
        return -1.0
    try:
        t = [wintypes.FILETIME() for _ in range(4)]
        if not k.GetProcessTimes(h, *map(ctypes.byref, t)):
            return -1.0
        return sum((x.dwHighDateTime << 32) + x.dwLowDateTime for x in t[2:]) / 1e7
    finally:
        k.CloseHandle(h)


def terminar(pid, espera=5.0):
    """Cierra el proceso y espera a que termine. True si ya no está vivo."""
    if not ES_WINDOWS:
        try:
            os.kill(pid, 15)
        except OSError:
            pass
    else:
        ctypes, wintypes, k = _kernel()
        h = k.OpenProcess(TERMINATE | SYNCHRONIZE | QUERY_LIMITED, False, pid)
        if not h:
            return not vivo(pid)
        try:
            k.TerminateProcess(h, 1)
            k.WaitForSingleObject(h, int(espera * 1000))
        finally:
            k.CloseHandle(h)
    fin = time.monotonic() + espera
    while vivo(pid) and time.monotonic() < fin:
        time.sleep(0.1)
    return not vivo(pid)


def pid_en_puerto(puerto):
    """PID que escucha en 127.0.0.1/0.0.0.0:puerto (TCP), o 0."""
    if not ES_WINDOWS:
        return 0
    try:
        salida = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=10,
                                creationflags=subprocess.CREATE_NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    for linea in salida.splitlines():
        partes = linea.split()
        if len(partes) >= 5 and partes[0] == "TCP" and partes[3].upper() in ("LISTENING", "ESCUCHANDO") \
                and partes[1].rsplit(":", 1)[-1] == str(puerto):
            try:
                return int(partes[4])
            except ValueError:
                pass
    return 0


def _procesos():
    """[(pid, padre, ejecutable)] de todo lo que corre en la PC."""
    if not ES_WINDOWS:
        return []
    import ctypes
    from ctypes import wintypes

    class Entrada(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    k.Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entrada))
    k.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entrada))
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    foto = k.CreateToolhelp32Snapshot(0x2, 0)
    if not foto or foto == wintypes.HANDLE(-1).value:
        return []
    lista = []
    try:
        e = Entrada()
        e.dwSize = ctypes.sizeof(Entrada)
        ok = k.Process32FirstW(foto, ctypes.byref(e))
        while ok:
            lista.append((e.th32ProcessID, e.th32ParentProcessID, e.szExeFile))
            ok = k.Process32NextW(foto, ctypes.byref(e))
    finally:
        k.CloseHandle(foto)
    return lista


def con_nombre(*prefijos):
    """Los pid (sin contar este proceso) cuyo ejecutable empieza con alguno de esos nombres."""
    prefijos = tuple(p.lower() for p in prefijos)
    return [pid for pid, _, nombre in _procesos() if pid != os.getpid() and nombre.lower().startswith(prefijos)]


def descendientes(pid):
    """PIDs de todos los procesos que cuelgan de pid (hijos, nietos…), los más profundos primero."""
    if not ES_WINDOWS or not pid:
        return []
    hijos = {}
    for propio, padre, _ in _procesos():
        if propio != padre:
            hijos.setdefault(padre, []).append(propio)
    orden, vistos = [], {pid}

    def bajar(padre):
        for hijo in hijos.get(padre, []):
            if hijo not in vistos:
                vistos.add(hijo)
                bajar(hijo)
                orden.append(hijo)

    bajar(pid)
    return orden


PROTEGIDOS = set()   # pids que el apagado no cierra: el vigilante que instala la actualización y lo que abra


def cerrar_descendientes(pid, saltear=("explorer.exe",)):
    """Cierra todo lo que abrió pid (salvo el Explorador que abre «Mostrar en carpeta» y los PROTEGIDOS con lo que
    abrieron: el 11-12-2026 el apagado mataba al vigilante de la actualización y el setup nunca arrancaba)."""
    cerrados = 0
    protegidos = set(PROTEGIDOS)
    for p in list(PROTEGIDOS):
        protegidos.update(descendientes(p))
    for hijo in descendientes(pid):
        if Path(ruta(hijo)).name.lower() in saltear or hijo in protegidos:
            continue
        if vivo(hijo) and terminar(hijo, 3):
            cerrados += 1
    return cerrados


def congelar(pid, pausar=True):
    """Pausa (o reanuda) el proceso y todo lo que abrió: deja de usar la GPU y el procesador y, al reanudar, sigue
    en el mismo punto. La VRAM que tenía queda ocupada mientras tanto. True si pudo con el proceso principal."""
    if not pid or not vivo(pid):
        return False
    if not ES_WINDOWS:
        try:
            os.kill(pid, 19 if pausar else 18)   # SIGSTOP / SIGCONT
            return True
        except OSError:
            return False
    ctypes, wintypes, k = _kernel()
    nt = ctypes.WinDLL("ntdll")
    accion = nt.NtSuspendProcess if pausar else nt.NtResumeProcess
    accion.argtypes = (wintypes.HANDLE,)
    hecho = False
    for actual in [pid, *descendientes(pid)]:
        h = k.OpenProcess(0x0800, False, actual)   # PROCESS_SUSPEND_RESUME
        if not h:
            continue
        try:
            if accion(h) == 0 and actual == pid:
                hecho = True
        finally:
            k.CloseHandle(h)
    return hecho


# Entrenamiento de LoRA --------------------------------------------------------------------------

def marca_entrenamiento():
    base = os.environ.get("KIF_DATOS") or Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "Anime Studio Nuevo"
    return Path(base) / "entrenando.json"


def memoria_disponible():
    """GB que Windows todavía puede reservar (RAM más archivo de paginación), o None si no se puede saber."""
    if os.name != "nt":
        return None
    import ctypes

    class Estado(ctypes.Structure):
        _fields_ = [("largo", ctypes.c_ulong), ("carga", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("ram", "ram_libre", "reserva", "reserva_libre", "virtual", "virtual_libre", "extra")]
    datos = Estado(largo=ctypes.sizeof(Estado))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(datos)):
        return None
    return round(datos.reserva_libre / 1024 ** 3, 1)


def marca_relevo():
    return marca_entrenamiento().with_name("relevo.json")


def relevo_activo():
    """El proceso que sigue entrenando con el programa cerrado (windows/relevo.py): {"pid", "nombre", "etapa", "cola"} o None."""
    try:
        datos = json.loads(marca_relevo().read_text(encoding="utf-8"))
        return datos if vivo(int(datos.get("pid") or 0)) else None
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def entrenamiento_activo():
    """Datos del entrenamiento en curso ({"pid", "nombre", "inicio"}) o None.

    Una marca de un proceso que ya no existe (se cortó la luz, se cerró a la fuerza) se borra sola.
    """
    marca = marca_entrenamiento()
    try:
        datos = json.loads(marca.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(datos, dict) or not sigue(int(datos.get("pid") or 0), datos.get("inicio")):
        try:
            marca.unlink()
        except OSError:
            pass
        return None
    return datos


def _resultado_trabajo(trabajo):
    archivo = trabajo / "resultado.json"
    try:
        resultado = json.loads(archivo.read_text(encoding="utf-8"))
        fin = archivo.stat().st_mtime
    except (OSError, ValueError):
        return None
    if not isinstance(resultado, dict):
        return None
    try:
        info = json.loads((trabajo / "trabajo.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        info = {}
    muestra = resultado.get("muestra")
    return {"id": f"{trabajo.name}-{int(fin)}", "nombre": str((info or {}).get("nombre") or "")[:80],
            "ok": bool(resultado.get("ok")), "error": str(resultado.get("error") or "")[:160],
            "muestra": bool(muestra and (trabajo / str(muestra)).is_file()), "fin": int(fin),
            "carpeta": trabajo.name}


def entrenamiento_terminado(data_dir):
    """Cómo terminó el último entrenamiento ({"id", "nombre", "ok", "error", "muestra", "fin"}), o None.

    Sale del puntero que deja el entrenador (entrenamientos/actual.json) y del resultado.json de ese trabajo;
    el celular lo usa para avisar «LoRA lista» aunque no estuviera mirando cuando terminó.
    """
    try:
        puntero = json.loads((Path(data_dir) / "entrenamientos" / "actual.json").read_text(encoding="utf-8"))
        trabajo = Path(puntero.get("trabajo") or "")
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    return _resultado_trabajo(trabajo) if trabajo.name else None


def entrenamientos_terminados(data_dir, horas=24, limite=10):
    """Los entrenamientos que terminaron en las últimas horas, el más nuevo primero.

    Con varios personajes en cola el puntero ya apunta al siguiente cuando el celular consulta: por eso se
    revisan las carpetas de trabajo (se llaman por fecha) y no solo la actual.
    """
    raiz = Path(data_dir) / "entrenamientos"
    try:
        carpetas = sorted((c for c in raiz.iterdir() if c.is_dir()), key=lambda c: c.name, reverse=True)
    except OSError:
        return []
    limite_fin = time.time() - horas * 3600
    salida = []
    for carpeta in carpetas[:limite * 3]:
        datos = _resultado_trabajo(carpeta)
        if datos and datos["fin"] >= limite_fin:
            salida.append(datos)
    salida.sort(key=lambda d: d["fin"], reverse=True)
    return salida[:limite]


PASO = re.compile(rb"(\d+)/(\d+) \[")


def progreso_entrenamiento(datos):
    """(paso, total) leído del final del registro del entrenamiento, o None si no se puede saber."""
    registro = (datos or {}).get("log")
    if not registro:
        return None
    try:
        with open(registro, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 2048))
            cola = f.read()
    except OSError:
        return None
    pasos = PASO.findall(cola)
    if not pasos:
        return None
    paso, total = (int(n) for n in pasos[-1])
    # Al reanudar (--resume) la barra de sd-scripts vuelve a contar desde 0 con el mismo total:
    # se suma el paso del estado guardado, que lanzar.py anota en la marca.
    try:
        previo = max(0, int(datos.get("paso_inicial") or 0))
    except (TypeError, ValueError):
        previo = 0
    return (min(paso + previo, total), total) if 0 < total else None


FASE = re.compile(rb"FASE (\{[^\r\n]*\})")
_fases_vistas = {}  # registro -> última fase leída (durante el entrenamiento la barra de pasos la tapa en la cola)


def fase_entrenamiento(datos):
    """En qué fase va el entrenamiento del programa (entrenar_lora.py) y su % total, o None si no lo anota.

    {"clave", "n", "de", "texto", "pct"}: la barra cubre antes (dataset, imágenes, codificar, cargar), los pasos y
    después (guardar, calibrar la fuerza, muestra). En la fase «entrenar» el avance sale de los pasos.
    """
    registro = (datos or {}).get("log")
    if not registro:
        return None
    try:
        with open(registro, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 65536))
            cola = f.read()
    except OSError:
        return None
    ultima = None
    for coincidencia in FASE.finditer(cola):
        ultima = coincidencia
    fase = None
    if ultima:
        try:
            fase = json.loads(ultima.group(1).decode("utf-8", "replace"))
        except ValueError:
            fase = None
    if isinstance(fase, dict):
        if len(_fases_vistas) > 20:
            _fases_vistas.clear()
        _fases_vistas[registro] = fase
    else:
        fase = _fases_vistas.get(registro)
    if not isinstance(fase, dict):
        return None
    try:
        desde, hasta = float(fase.get("desde", 0)), float(fase.get("hasta", 100))
        fraccion = float(fase.get("fraccion") or 0)
    except (TypeError, ValueError):
        return None
    salida = {"clave": str(fase.get("clave") or ""), "n": int(fase.get("n") or 0), "de": int(fase.get("de") or 0),
              "texto": str(fase.get("texto") or "")[:160]}
    if salida["clave"] == "entrenar":
        progreso = progreso_entrenamiento(datos)
        if progreso:
            fraccion = progreso[0] / progreso[1]
            modelo = next((m for m in ("Anima · ", "WAI · ") if salida["texto"].startswith(m)), "")   # dos LoRA en un trabajo
            salida["texto"] = f"{modelo}Entrenando la LoRA · paso {progreso[0]} de {progreso[1]}"
        if isinstance(fase.get("inicio"), (int, float)):
            salida["inicio"] = fase["inicio"]
    salida["pct"] = round(max(0.0, min(100.0, desde + (hasta - desde) * fraccion)), 1)
    return salida
