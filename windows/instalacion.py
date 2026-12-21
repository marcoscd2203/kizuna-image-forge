"""Instalación automática del motor (ComfyUI portable) y de los modelos Anima.

Descarga con reanudación (.part), verifica SHA-256 contra Hugging Face, reutiliza archivos idénticos que ya
estén en la PC y extrae ComfyUI con el tar de Windows (lee .7z). Sin Qt: el asistente lo corre en un hilo.

Uso por consola:  python -m windows.instalacion DESTINO [--sin-motor] [--traer CARPETA_MODELS]
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from threading import Event

AGENTE = "KizunaImageForge/1.5"
HF = "https://huggingface.co/circlestone-labs/Anima"
GITHUB = "https://api.github.com/repos/Comfy-Org/ComfyUI/releases/latest"
COMFY_RESPALDO = "https://github.com/Comfy-Org/ComfyUI/releases/download/v0.47.0/ComfyUI_windows_portable_{}.7z"
PORTABLE = "ComfyUI_windows_portable"
PERFIL = "kizuna_motor.json"   # en la raíz del motor: cómo se adaptó a la placa al instalarlo
TORCH_VIEJAS = "https://download.pytorch.org/whl/cu126"
# El motor trae PyTorch para CUDA 13, que ya no corre en Maxwell, Pascal ni Volta.
NVIDIA_VIEJA = re.compile(r"\bgtx\s*(?:7\d0|9\d0|10[5-8]0)|\bgt\s*(?:7\d0|10[0-3]0)|titan\s*(?:x|xp|v|black|z)\b|"
                          r"gtx\s*titan|quadro\s*[kmp]\d|\btesla\s*[kmpv]\d|\b[pv]100\b|\bmx\s*(?:1[1-5]0|2[35]0|3[35]0)\b")
# El motor AMD es para RDNA 3 y 4; estas no tienen ROCm en Windows y van en modo procesador.
AMD_VIEJA = re.compile(r"\brx\s*(?:4\d0|5\d0|5\d{3}|6\d{3}|vega)|\b(?:r[579]|hd)\s*\d|radeon\s*(?:\(tm\)\s*)?(?:vega|graphics)|"
                       r"radeon\s*pro\s*(?:w[56]\d{3}|wx)")
AMD_NUEVA = re.compile(r"\brx\s*[79]\d{3}|radeon\s*(?:pro\s*)?w7\d{3}|ai\s*pro|r9700|radeon\s*(?:\(tm\)\s*)?[78]\d0m|80[56]0s")

# (id, nombre, ruta en el repositorio de Anima o dirección completa, subcarpeta de models, obligatorio)
MODELOS = [
    ("anima_turbo", "Anima Turbo", "split_files/diffusion_models/anima-turbo-v1.2.safetensors", "diffusion_models", False),
    ("anima_lora", "Anima Base (para entrenar LoRA)",
     "split_files/diffusion_models/anima-base-v1.0.safetensors", "diffusion_models", False),
    ("anima_aesthetic", "Anima Aesthetic", "split_files/diffusion_models/anima-aesthetic-v1.1.safetensors",
     "diffusion_models", False),
    ("anima_texto", "Codificador de texto de Anima", "split_files/text_encoders/qwen_3_06b_base.safetensors",
     "text_encoders", True),
    ("anima_vae", "VAE de Anima", "split_files/vae/qwen_image_vae.safetensors", "vae", True),
    ("escalador", "Real-ESRGAN anime (2K y 4K)",
     "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth",
     "upscale_models", True),
]
# Se bajan siempre, pero sin ellos el programa funciona: si fallan, la instalación sigue y se reintentan después.
PRESCINDIBLES = {"escalador"}
# Los que no están en el repositorio de Anima, que informa los suyos (hashes_anima)
HASHES = {"escalador": "f872d837d3c90ed2e05227bed711af5671a6fd1c9f7d7e91c911a61f155e99da"}
TAMANOS = {"anima_turbo": 4_182_230_656, "anima_lora": 4_182_218_328, "anima_aesthetic": 4_182_230_656, "anima_texto": 1_192_135_096,
           "anima_vae": 253_806_246, "escalador": 17_938_799, "motor": 2_107_960_067}
# Carpetas que se traen de otra instalación (LoRA, checkpoints, ControlNet…)
TRAER = ("loras", "checkpoints", "controlnet", "diffusion_models", "text_encoders", "vae", "upscale_models",
         "embeddings", "clip_vision")


class InstalacionError(Exception):
    pass


class Cancelada(InstalacionError):
    pass


def gb(n):
    return f"{n / 1e9:.1f} GB".replace(".", ",")


def carpeta_predeterminada():
    from windows import rutas
    return rutas.motor_predeterminado()


def rutas_motor(destino):
    """(python, main) de una instalación hecha por este módulo."""
    raiz = Path(destino) / PORTABLE
    return raiz / "python_embeded" / "python.exe", raiz / "ComfyUI" / "main.py"


def motor_instalado(destino):
    python, main = rutas_motor(destino)
    return python.is_file() and main.is_file()


def carpeta_models(main):
    return Path(main).parent / "models"


def faltantes(models, elegidos):
    """Modelos elegidos (más los obligatorios) que no están en la carpeta models."""
    out = []
    for ident, nombre, ruta, sub, obligatorio in MODELOS:
        if not (obligatorio or ident in elegidos):
            continue
        archivo = Path(models) / sub / Path(ruta).name
        if archivo.is_file() and archivo.stat().st_size == TAMANOS[ident]:
            continue
        marca = {"anima_turbo": "turbo", "anima_aesthetic": "aesthetic"}.get(ident)
        carpeta = Path(models) / sub
        if marca and carpeta.is_dir() and any("anima" in f.name.lower() and marca in f.name.lower()
                                              for f in carpeta.glob("*.safetensors")):
            continue    # ya hay otra versión de ese modelo
        out.append(ident)
    return out


def placas():
    try:
        salida = subprocess.run(["powershell", "-NoProfile", "-Command",
                                 "(Get-CimInstance Win32_VideoController).Name -join ';'"],
                                capture_output=True, text=True, timeout=20,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        salida = ""
    return [n.strip() for n in salida.split(";") if n.strip()]


def perfil_gpu(nombres=None):
    """nvidia, nvidia_vieja, amd, procesador o intel. Solo se aparta de nvidia/amd si reconoce una placa vieja."""
    nombres = [n.lower() for n in (placas() if nombres is None else nombres)]
    nvidia = [n for n in nombres if "nvidia" in n or "geforce" in n or "quadro" in n]
    if nvidia or not nombres:
        return "nvidia_vieja" if nvidia and all(NVIDIA_VIEJA.search(n) for n in nvidia) else "nvidia"
    amd = [n for n in nombres if "radeon" in n or "amd" in n]
    if amd:
        return "procesador" if all(AMD_VIEJA.search(n) and not AMD_NUEVA.search(n) for n in amd) else "amd"
    if any("intel" in n and "arc" in n for n in nombres):
        return "intel"
    return "nvidia"


AVISO_PERFIL = {
    "nvidia_vieja": "Tu placa Nvidia es anterior a la serie GTX 16: ComfyUI quedó adaptado con PyTorch para CUDA 12.6. "
                    "Genera más lento que una RTX y entrenar LoRA tarda bastante más.",
    "procesador": "Tu placa AMD no es compatible con el motor de AMD: ComfyUI quedó en modo procesador. "
                  "Cada imagen tarda varios minutos y no se pueden entrenar LoRA.",
}
VARIANTE = {"nvidia": "nvidia", "nvidia_vieja": "nvidia", "procesador": "nvidia", "amd": "amd", "intel": "intel"}


def variante_gpu():
    """nvidia, amd o intel: qué ComfyUI portable bajar (nvidia si no se puede saber)."""
    return VARIANTE[perfil_gpu()]


def torch_cuda(python):
    """Versión de CUDA del PyTorch de ese motor, leída de torch/version.py ("" si no se sabe)."""
    try:
        texto = (Path(python).parent / "Lib" / "site-packages" / "torch" / "version.py").read_text(encoding="utf-8")
    except OSError:
        return ""
    encontrado = re.search(r"^cuda[^=]*=\s*'([^']+)'", texto, re.M)
    return encontrado.group(1) if encontrado else ""


def perfil_motor(python):
    """Perfil con que se instaló el motor de este python.exe ("" si no lo instaló este programa o es de antes)."""
    try:
        datos = json.loads((Path(python).parent.parent / PERFIL).read_text(encoding="utf-8"))
        return str(datos.get("perfil") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def _abrir(url, desde=0):
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    if desde:
        pedido.add_header("Range", f"bytes={desde}-")
    return urllib.request.urlopen(pedido, timeout=60)


def _json(url):
    with _abrir(url) as respuesta:
        return json.loads(respuesta.read().decode("utf-8"))


def url_motor(variante):
    try:
        for asset in _json(GITHUB).get("assets", []):
            if asset["name"] == f"{PORTABLE}_{variante}.7z":
                return asset["browser_download_url"], int(asset["size"])
    except Exception:
        pass
    return COMFY_RESPALDO.format(variante), TAMANOS["motor"]


def hashes_anima():
    """sha256 de cada archivo del repositorio (LFS), para verificar descargas y copias."""
    try:
        arbol = _json("https://huggingface.co/api/models/circlestone-labs/Anima/tree/main/split_files?recursive=true")
        return {item["path"]: (item.get("lfs") or {}).get("oid", "") for item in arbol if item.get("type") == "file"}
    except Exception:
        return {}


def sha256(archivo, cancelar, avance=None):
    h = hashlib.sha256()
    hecho = 0
    with open(archivo, "rb") as f:
        while bloque := f.read(4 << 20):
            if cancelar.is_set():
                raise Cancelada("Instalación cancelada.")
            h.update(bloque)
            hecho += len(bloque)
            if avance:
                avance(hecho)
    return h.hexdigest()


def descargar(url, destino, total, cancelar, avance, conexiones=6):
    """Descarga a destino.part y lo renombra al terminar. Los archivos grandes se bajan en segmentos
    paralelos (Hugging Face y GitHub limitan la velocidad por conexión); se puede reanudar."""
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".part")
    if total and total >= 64 << 20:
        _descargar_segmentos(url, parcial, total, cancelar, avance, conexiones)
    else:
        _descargar_simple(url, parcial, total, cancelar, avance)
    if total and parcial.stat().st_size != total:
        raise InstalacionError(f"La descarga de {destino.name} quedó incompleta. Volvé a intentar: sigue donde quedó.")
    os.replace(parcial, destino)
    parcial.with_name(parcial.name + ".json").unlink(missing_ok=True)


def _descargar_simple(url, parcial, total, cancelar, avance):
    hecho = parcial.stat().st_size if parcial.exists() else 0
    if total and hecho > total:
        parcial.unlink()
        hecho = 0
    for intento in range(4):
        try:
            with _abrir(url, hecho) as respuesta:
                if hecho and respuesta.status != 206:
                    hecho = 0
                total = total or hecho + int(respuesta.headers.get("Content-Length") or 0)
                with open(parcial, "ab" if hecho else "wb") as f:
                    while bloque := respuesta.read(1 << 20):
                        if cancelar.is_set():
                            raise Cancelada("Instalación cancelada.")
                        f.write(bloque)
                        hecho += len(bloque)
                        avance(hecho, total)
            return
        except Cancelada:
            raise
        except Exception as error:
            if intento == 3:
                raise InstalacionError(f"No se pudo descargar {parcial.name[:-5]}: {error}")
            hecho = parcial.stat().st_size if parcial.exists() else 0


def _descargar_segmentos(url, parcial, total, cancelar, avance, conexiones):
    import threading
    estado_archivo = parcial.with_name(parcial.name + ".json")
    segmentos = None
    if parcial.exists() and estado_archivo.exists():
        try:
            datos = json.loads(estado_archivo.read_text(encoding="utf-8"))
            if datos.get("total") == total:
                segmentos = [list(map(int, item)) for item in datos["segmentos"]]
        except (ValueError, KeyError, TypeError):
            segmentos = None
    if segmentos is None:
        # Una descarga anterior de una sola conexión: lo bajado al principio se conserva.
        previo = min(parcial.stat().st_size, total) if parcial.exists() else 0
        paso = -(-(total - previo) // conexiones)
        segmentos = [[inicio, min(inicio + paso, total), 0] for inicio in range(previo, total, paso)]
        with open(parcial, "r+b" if parcial.exists() else "wb") as f:
            f.truncate(total)
        if previo:
            segmentos.insert(0, [0, previo, previo])
    cerrojo = threading.Lock()
    errores = []

    def guardar():
        estado_archivo.write_text(json.dumps({"total": total, "segmentos": segmentos}), encoding="utf-8")

    def avisar():
        avance(sum(item[2] for item in segmentos), total)

    def bajar(segmento):
        """Baja un segmento. segmento[1] (el fin) puede achicarse mientras tanto si otro hilo le roba la mitad."""
        for intento in range(6):
            with cerrojo:
                inicio, hecho = segmento[0], segmento[2]
                fin = segmento[1]
            if inicio + hecho >= fin or cancelar.is_set():
                return True
            try:
                pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE,
                                                              "Range": f"bytes={inicio + hecho}-{fin - 1}"})
                with urllib.request.urlopen(pedido, timeout=60) as respuesta, open(parcial, "r+b") as f:
                    if respuesta.status != 206:
                        raise InstalacionError("El servidor no permite descargas por partes.")
                    f.seek(inicio + hecho)
                    ultimo = 0
                    while True:
                        if cancelar.is_set():
                            return True
                        with cerrojo:
                            falta = segmento[1] - segmento[0] - segmento[2]
                        if falta <= 0:
                            return True
                        bloque = respuesta.read(min(1 << 20, falta))
                        if not bloque:
                            break
                        with cerrojo:
                            bloque = bloque[:max(0, segmento[1] - segmento[0] - segmento[2])]
                            f.write(bloque)
                            segmento[2] += len(bloque)
                            if segmento[2] - ultimo >= 8 << 20:
                                ultimo = segmento[2]
                                f.flush()
                                guardar()
                            avisar()
            except InstalacionError as error:
                errores.append(str(error))
                return False
            except Exception as error:
                if intento == 5:
                    errores.append(f"No se pudo descargar {parcial.name[:-5]}: {error}")
                    return False
        return True

    def robar():
        """Parte en dos el segmento al que más le falta y devuelve la mitad nueva."""
        with cerrojo:
            atrasado = max(segmentos, key=lambda item: item[1] - item[0] - item[2])
            falta = atrasado[1] - atrasado[0] - atrasado[2]
            if falta < 16 << 20:
                return None
            medio = atrasado[0] + atrasado[2] + falta // 2
            nuevo = [medio, atrasado[1], 0]
            atrasado[1] = medio
            segmentos.append(nuevo)
            return nuevo

    def trabajador(segmento):
        segmento = segmento or robar()
        while segmento is not None and not errores:
            if not bajar(segmento):
                return
            segmento = robar()

    pendientes = [segmento for segmento in segmentos if segmento[0] + segmento[2] < segmento[1]]
    hilos = [threading.Thread(target=trabajador, daemon=True,
                              args=(pendientes[k] if k < len(pendientes) else None,))
             for k in range(max(conexiones, len(pendientes)))]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    with cerrojo:
        guardar()
    if cancelar.is_set():
        raise Cancelada("Instalación cancelada.")
    if errores:
        raise InstalacionError(errores[0])
    if any(item[0] + item[2] < item[1] for item in segmentos):
        raise InstalacionError(f"La descarga de {parcial.name[:-5]} quedó incompleta. Volvé a intentar: sigue donde quedó.")


def copiar(origen, destino, cancelar, avance):
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".part")
    total = Path(origen).stat().st_size
    hecho = 0
    with open(origen, "rb") as entrada, open(parcial, "wb") as salida:
        while bloque := entrada.read(8 << 20):
            if cancelar.is_set():
                salida.close()
                parcial.unlink(missing_ok=True)
                raise Cancelada("Instalación cancelada.")
            salida.write(bloque)
            hecho += len(bloque)
            avance(hecho, total)
    shutil.copystat(origen, parcial)
    os.replace(parcial, destino)


class Instalador:
    """Plan de instalación. avisar(texto, hecho, total) informa el progreso de la etapa actual."""

    def __init__(self, destino, motor=True, modelos=("anima_turbo", "anima_aesthetic"), traer=None,
                 buscar_en=(), avisar=None):
        self.destino = Path(destino)
        self.motor = motor
        self.modelos = set(modelos)
        self.traer = Path(traer) if traer else None
        self.buscar_en = [Path(p) for p in buscar_en if p]
        self.avisar = avisar or (lambda texto, hecho=0, total=0: None)
        self.cancelar = Event()

    def models(self):
        if self.motor or motor_instalado(self.destino):
            return carpeta_models(rutas_motor(self.destino)[1])
        return self.destino

    def correr(self):
        if self.motor and not motor_instalado(self.destino):
            self.instalar_motor()
        elif self.motor:
            self.adaptar_existente()
        models = self.models()
        hashes = hashes_anima()
        for ident, nombre, ruta, sub, obligatorio in MODELOS:
            if ident in faltantes(models, self.modelos):
                try:
                    self.instalar_modelo(nombre, ruta, Path(models) / sub / Path(ruta).name, TAMANOS[ident],
                                         HASHES.get(ident) or hashes.get(ruta, ""))
                except Cancelada:
                    raise
                except InstalacionError as error:
                    if ident not in PRESCINDIBLES:
                        raise
                    self.avisar(f"{nombre} quedó sin instalar: {error}")
        if self.traer and self.traer.resolve() != Path(models).resolve():
            self.traer_modelos(self.traer, Path(models))
        self.avisar("Listo.", 1, 1)
        return rutas_motor(self.destino) if (self.motor or motor_instalado(self.destino)) else None

    # Motor --------------------------------------------------------------------------
    def instalar_motor(self):
        self.destino.mkdir(parents=True, exist_ok=True)
        libre = shutil.disk_usage(self.destino).free
        if libre < 9e9:
            raise InstalacionError(f"Hay {gb(libre)} libres en {self.destino.anchor}. ComfyUI necesita unos 9 GB.")
        perfil = perfil_gpu()
        variante = VARIANTE[perfil]
        if perfil == "nvidia_vieja" and libre < 12e9:
            raise InstalacionError(f"Hay {gb(libre)} libres en {self.destino.anchor}. "
                                   "ComfyUI adaptado a tu placa necesita unos 12 GB.")
        url, total = url_motor(variante)
        archivo = self.destino / f"{PORTABLE}_{variante}.7z"
        if not (archivo.is_file() and archivo.stat().st_size == total):
            descargar(url, archivo, total, self.cancelar,
                      lambda h, t: self.avisar(f"Descargando ComfyUI ({variante})… {gb(h)} de {gb(t)}", h, t))
        self.avisar("Extrayendo ComfyUI… puede tardar unos minutos.", 0, 0)
        tar = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe"
        proceso = subprocess.run([str(tar if tar.is_file() else "tar"), "-xf", str(archivo), "-C", str(self.destino)],
                                 capture_output=True, text=True,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proceso.returncode != 0 or not motor_instalado(self.destino):
            raise InstalacionError("No se pudo extraer ComfyUI: " + (proceso.stderr.strip()[-300:] or "error de tar"))
        archivo.unlink(missing_ok=True)
        if perfil == "nvidia_vieja":
            self.torch_para_viejas()
        raiz = self.destino / PORTABLE
        (raiz / PERFIL).write_text(json.dumps({"perfil": perfil, "placas": placas()}, ensure_ascii=False),
                                   encoding="utf-8")

    def torch_para_viejas(self):
        """Cambia PyTorch (CUDA 13) por la misma versión para CUDA 12.6, que todavía corre en GTX 900/1000."""
        python = rutas_motor(self.destino)[0]
        paquetes = python.parent / "Lib" / "site-packages"
        fijos = []
        for nombre in ("torch", "torchvision", "torchaudio"):
            info = next(paquetes.glob(f"{nombre}-*.dist-info"), None)
            if info:
                fijos.append(f"{nombre}=={info.name[len(nombre) + 1:-len('.dist-info')].split('+')[0]}+cu126")
        base = [str(python), "-s", "-m", "pip", "install", "--no-deps", "--force-reinstall", "--no-cache-dir",
                "--disable-pip-version-check", "--no-warn-script-location", "--progress-bar", "off",
                "--index-url", TORCH_VIEJAS]
        registro = self.destino / PORTABLE / "adaptar_pytorch.log"
        for pedido in (fijos, [f.split("==")[0] for f in fijos]):
            self.avisar("Adaptando ComfyUI a tu placa: descargando PyTorch para CUDA 12.6 (unos 3 GB)…", 0, 0)
            with registro.open("w", encoding="utf-8", errors="replace") as log:   # archivo: un PIPE sin leer se llena
                proceso = subprocess.Popen(base + pedido, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                while proceso.poll() is None:
                    if self.cancelar.wait(1):
                        proceso.kill()
                        proceso.wait()
                        raise Cancelada("Instalación cancelada.")
            if proceso.returncode == 0 and torch_cuda(python) == "12.6":
                return
        salida = registro.read_text(encoding="utf-8", errors="replace").strip()
        raise InstalacionError("No se pudo adaptar PyTorch a tu placa: " + salida[-300:])

    def adaptar_existente(self):
        """Motor instalado antes de reconocer placas viejas: se adapta una vez, al reinstalar o completar."""
        python = rutas_motor(self.destino)[0]
        marca = python.parent.parent / PERFIL
        if marca.is_file():
            return
        perfil = perfil_gpu()
        if perfil not in ("nvidia_vieja", "procesador"):
            return   # placas de siempre: el motor queda como está, sin marca
        if perfil == "nvidia_vieja" and torch_cuda(python) != "12.6":
            self.torch_para_viejas()
        marca.write_text(json.dumps({"perfil": perfil, "placas": placas()}, ensure_ascii=False), encoding="utf-8")

    # Modelos ------------------------------------------------------------------------
    def buscar_local(self, nombre, tamano):
        for carpeta in self.buscar_en:
            if not carpeta.is_dir():
                continue
            for sub in ("diffusion_models", "unet", "text_encoders", "clip", "vae", "checkpoints", "upscale_models"):
                candidato = carpeta / sub / nombre
                if candidato.is_file() and candidato.stat().st_size == tamano:
                    return candidato
        return None

    def instalar_modelo(self, nombre, ruta, destino, tamano, esperado):
        libre = shutil.disk_usage(destino.parent if destino.parent.exists() else self.destino).free
        if libre < tamano + 5e8:
            raise InstalacionError(f"No hay espacio para {nombre}: hacen falta {gb(tamano)}.")
        local = self.buscar_local(destino.name, tamano)
        if local:
            copiar(local, destino, self.cancelar,
                   lambda h, t: self.avisar(f"Copiando {nombre} desde esta PC… {gb(h)} de {gb(t)}", h, t))
        else:
            url = ruta if ruta.startswith("https://") else f"{HF}/resolve/main/{ruta}?download=true"
            descargar(url, destino, tamano, self.cancelar,
                      lambda h, t: self.avisar(f"Descargando {nombre}… {gb(h)} de {gb(t)}", h, t))
        if esperado:
            real = sha256(destino, self.cancelar,
                          lambda h: self.avisar(f"Verificando {nombre}…", h, tamano))
            if real != esperado:
                destino.unlink(missing_ok=True)
                raise InstalacionError(f"{nombre} no pasó la verificación SHA-256. Se borró; volvé a intentar.")

    def traer_modelos(self, origen, models):
        archivos = []
        for sub in TRAER:
            carpeta = origen / sub
            if carpeta.is_dir():
                for archivo in carpeta.rglob("*"):
                    if archivo.is_file() and not archivo.name.startswith("put_") and archivo.suffix != ".part":
                        destino = models / sub / archivo.relative_to(carpeta)
                        if not (destino.is_file() and destino.stat().st_size == archivo.stat().st_size):
                            archivos.append((archivo, destino))
        total = sum(a.stat().st_size for a, _ in archivos)
        if total and shutil.disk_usage(models).free < total + 1e9:
            raise InstalacionError(f"No hay espacio para traer los modelos de la otra instalación ({gb(total)}).")
        base = 0
        for indice, (archivo, destino) in enumerate(archivos, 1):
            copiar(archivo, destino, self.cancelar,
                   lambda h, t: self.avisar(f"Trayendo LoRA y modelos ({indice} de {len(archivos)})… "
                                            f"{gb(base + h)} de {gb(total)}", base + h, total))
            base += archivo.stat().st_size


def main(argv):
    import argparse
    parser = argparse.ArgumentParser(description="Instala ComfyUI y los modelos Anima.")
    parser.add_argument("destino")
    parser.add_argument("--sin-motor", action="store_true")
    parser.add_argument("--traer", help="carpeta models de otra instalación para copiar LoRA y modelos")
    args = parser.parse_args(argv)
    ultimo = [""]

    def avisar(texto, hecho=0, total=0):
        clave = texto.split("…")[0]
        if clave != ultimo[0] or (total and hecho == total):
            print(texto, flush=True)
            ultimo[0] = clave

    traer = Path(args.traer) if args.traer else None
    instalador = Instalador(args.destino, motor=not args.sin_motor, traer=traer,
                            buscar_en=[traer] if traer else [], avisar=avisar)
    print(instalador.correr())


if __name__ == "__main__":
    main(sys.argv[1:])
