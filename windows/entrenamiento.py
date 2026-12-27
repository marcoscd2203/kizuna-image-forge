"""Núcleo del entrenador de LoRA, compartido por la página «Entrenar LoRA» y el puente (celular).

Todo lo que hace se puede llamar desde cualquier hilo, salvo `finalizar`, que toca la interfaz y
corre en el temporizador de la página de PC. El trabajo en curso se recuerda en entrenamientos/actual.json.
"""
import copy
import hashlib
import json
import os
import re
from collections import Counter
import unicodedata
import uuid
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from http.client import HTTPException
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from puente.procesos import (congelar, entrenamiento_activo, fase_entrenamiento, marca_entrenamiento, memoria_disponible,
                             progreso_entrenamiento, terminar, arranque_pc, sigue)
from puente.proporciones import (COPAS, ALTURA_PETITE, ALTURA_ALTA, CUERPO_DESCRIPCION,
                                 cuerpo_por_medidas, combinar, actualizar, campos)
from windows.deteccion import models_folder

EXTENSIONES = (".png", ".jpg", ".jpeg", ".webp")
VIDEOS = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v")
# Las fases de «Crear desde video» que ven la PC y el celular (las 1-5 las informa entrenador/video_dataset.py).
FASES_VIDEO = ("Herramientas", "Descarga del video", "Análisis de fotogramas", "Elección del personaje",
               "Dataset", "Entrenamiento")
VIDEO_VISIBLE = 30 * 60   # segundos que el proceso del último video sigue a la vista después de terminar
MAXIMO_DISENO = 12   # imágenes del diseño que se pueden pasar con un pedido
# Se entrenan sobre Anima Base y se usan con Turbo: comparado con Snow Miku 2027 (18-12-2026), la LoRA hecha sobre
# Turbo se ensucia desde 0,9 y la de Base copia los adornos del traje y aguanta 1,0.
BASE = "anima-base-v1.0.safetensors"
# Para qué modelo se entrena (pedido del 21-12-2026): una LoRA de Anima no sirve en WAI ni al revés. «ambas» hace las dos
# en el mismo entrenamiento, con el mismo dataset, y quedan en la misma ficha.
DESTINOS = (("ambas", "Anima + WAI (las dos)"), ("anima", "Anima"), ("checkpoint", "WAI / Illustrious"))
SUFIJO_WAI = "-WAI"
MINIMO = 4
RANGOS = (4, 8, 16, 32)
RESOLUCIONES = (384, 448, 512, 640)
# El automático entrena a 640 px: a 448 la cara de un cuerpo entero queda en unos 40 px y la LoRA no la aprende
# (el entrenador activa «Ahorrar VRAM» solo si la placa tiene menos de 12 GB).
RESOLUCION_AUTO = 512   # con los recortes de detalle rinde más que 640 y entra sin «Ahorrar VRAM»
PERDIDA = re.compile(r"loss=([0-9.]+)")
DISPARADOR = re.compile(r"[\w .()-]{2,40}")
NOMBRE_DATASET = re.compile(r"[\w][\w .()-]{0,59}")
FIRMAS = ((b"\x89PNG\r\n\x1a\n", ".png"), (b"\xff\xd8\xff", ".jpg"))


def prompt_danbooru(entry, previa=None):
    """Campo «Danbooru» de una ficha del entrenador: con Anima reemplaza al positivo y la ropa, así que lleva
    personaje y serie de Danbooru (nakiri_ayame, hololive), el ancla de edad, rasgos, ropa y el disparador.

    Las LoRA del entrenador son de Anima, así que el disparador se conserva. Sin conexión queda la versión
    sin consultar (mismas etiquetas, ancla primero); una edición a mano se respeta si no cambió la identidad.
    """
    from puente import danbooru
    actual = str(entry.get("danbooru") or "").strip()
    prompt, _descartadas = danbooru.auto(entry, previa, {"anima"})
    prompt = prompt or danbooru.offline(entry.get("positivo", ""), entry.get("ropa", ""))
    if prompt == actual:
        return prompt  # editado a mano o sin cambios: no se toca
    try:
        from puente.imagenes_web import character_source
        if entry.get("identidad"):   # la elegida al entrenar: «Laila» a secas es la de Queen's Blade
            personaje, serie = (danbooru.split(entry["identidad"]) + [""])[:2]
        else:
            personaje, serie, _rasgos = character_source(entry.get("nombre", "")) or ("", "", ())
    except Exception:  # noqa: BLE001 — sin conexión o sin coincidencia: queda lo armado
        return prompt
    partes = [p.strip() for p in prompt.split(",") if p.strip()]
    tiene = {danbooru.to_tag(p) for p in partes}
    identidad = [danbooru.to_prompt(t) for t in (personaje, serie) if t and t not in tiene]
    if not identidad:
        return prompt
    # personaje y serie primero, como los arma build; la serie va detrás del personaje si este ya estaba
    if personaje in tiene:
        i = next(i for i, p in enumerate(partes) if danbooru.to_tag(p) == personaje) + 1
        partes[i:i] = identidad
    else:
        partes = identidad + partes
    return ", ".join(partes)


ESPERA_REINTENTO = 180   # segundos hasta volver a probar la preparación de un personaje que falló


class Existe(ValueError):
    """La LoRA ya existe: hace falta confirmar el reemplazo."""


def script_entrenador(nombre="entrenar_lora.py"):
    raiz = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return raiz / "entrenador" / nombre


def es_video(texto):
    """Un enlace http(s) o un archivo de video de esta PC."""
    texto = str(texto or "").strip()
    return bool(re.match(r"https?://\S+$", texto)) or (len(texto) > 3 and Path(texto).is_file()
                                                       and Path(texto).suffix.lower() in VIDEOS)


def nombre_archivo(nombre):
    limpio = re.sub(r"[^A-Za-z0-9._-]+", "-", nombre.strip()).strip("-.") or "LoRA"
    return limpio[:80] + ".safetensors"


def sugerir_disparador(nombre):
    """Igual que el celular: minúsculas sin acentos, solo letras y números, hasta 24 caracteres."""
    plano = unicodedata.normalize("NFD", str(nombre or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", plano)[:24]


def nombre_personaje(etiqueta):
    """hoshimachi_suisei → Hoshimachi Suisei; rem_(re:zero) → Rem."""
    # el año de una versión queda: yuki_miku_(2027) → Yuki Miku 2027 (no pisa la ficha de otra Snow Miku)
    limpio = re.sub(r"_\((?!\d{4}\))[^()]*\)", "", str(etiqueta or ""))
    limpio = limpio.replace("(", "").replace(")", "").replace("_", " ").strip()
    return " ".join(palabra[:1].upper() + palabra[1:] for palabra in limpio.split())[:80] or "Personaje"


def unir_etiquetas(*textos):
    vistas, salida = set(), []
    for texto in textos:
        for etiqueta in str(texto or "").split(","):
            etiqueta = etiqueta.strip()
            if etiqueta and etiqueta.lower() not in vistas:
                vistas.add(etiqueta.lower())
                salida.append(etiqueta)
    return ", ".join(salida)


# Calidad y defectos genéricos: ya están en el negativo global de cada motor. Repetidos en la ficha solo la alargan.
CALIDAD_NEGATIVA = re.compile(r"^(worst|low|normal|bad|lowest) quality$|^score [1-6]( up)?$|^(lowres|blurry|jpeg artifacts|"
                              r"bad anatomy|bad hands|extra digits?|fewer digits|missing fingers|signature|watermark|"
                              r"username|artist name|text|logo|error|cropped|ugly|deformed|old|oldest|early)$")


def sin_calidad(negativo):
    return ", ".join(t for t in (x.strip() for x in str(negativo or "").split(","))
                     if t and not CALIDAD_NEGATIVA.match(re.sub(r":[\d.]+$", "", t.strip("() ")).replace("_", " ").lower()))


def nombre_desde_carpeta(carpeta):
    nombre = re.sub(r"[_-]+", " ", Path(str(carpeta or "")).name).strip()
    return nombre[:1].upper() + nombre[1:] if nombre else "LoRA"


PASOS_MINIMOS = 500   # menos que esto la LoRA sale floja (el parecido no llega a fijarse)


CANTIDAD_IMAGENES = 40      # imágenes por personaje si nunca se eligió otra: buen parecido en unos 15 minutos
CANTIDAD_MINIMA, CANTIDAD_MAXIMA = 15, 80
CANTIDAD_VIDEO = 60         # fotogramas de un video: fijo, no sigue a la cantidad elegida


def limitar_cantidad(cantidad):
    try:
        return max(CANTIDAD_MINIMA, min(CANTIDAD_MAXIMA, int(cantidad)))
    except (TypeError, ValueError):
        return CANTIDAD_IMAGENES


PASOS_DISENO = 700   # con imágenes del usuario: el ruedo y los adornos recién se copian bien con estos pasos


def pasos_sugeridos(cantidad):
    return int(round(max(PASOS_MINIMOS, min(1500, cantidad * 13)) / 50) * 50)


def minutos_estimados(pasos, resolucion):
    factor = {384: 0.8, 448: 1.0, 512: 0.95, 640: 2.0}.get(resolucion, 1.0)
    return round(pasos * factor / 60 + 3)


def leer_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def escribir_json(path, datos):
    Path(path).write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")


# Preparar al siguiente ocupaba casi los 6 núcleos y el entrenamiento, que depende de un solo hilo para darle trabajo a la
# placa, pasaba de 0,77 a 1,0-1,4 s por paso con la placa al 45 % (Moona con Nene en la cola, 24-12-2026).
# Medido el 26-12-2026 con 12 hilos: preparar con 8 → 1,11 s por paso y 1,66 s por imagen; con 4 → 0,79 y 1,13; con 2 → 0,63 y
# 2,02. Un tercio es más rápido para los dos: con más hilos se pelean por los mismos núcleos.
def hilos_del_entrenamiento(hilos):
    return hilos - max(2, hilos // 3)


def en_segundo_plano():
    """Banderas de los procesos que preparan imágenes: sin ventana y cediéndole el procesador al entrenamiento."""
    if os.name != "nt":
        return 0
    return subprocess.CREATE_NO_WINDOW | (subprocess.IDLE_PRIORITY_CLASS if entrenamiento_activo()
                                          else subprocess.BELOW_NORMAL_PRIORITY_CLASS)


def ceder_nucleos(proceso):
    """Con un entrenamiento en curso, le deja libres los primeros hilos del procesador. Devuelve si limitó el proceso."""
    hilos = os.cpu_count() or 0
    if os.name != "nt" or not 8 <= hilos <= 64 or not entrenamiento_activo():
        return False
    import ctypes
    from ctypes import wintypes
    poner = ctypes.WinDLL("kernel32", use_last_error=True).SetProcessAffinityMask
    poner.argtypes, poner.restype = (wintypes.HANDLE, ctypes.c_size_t), wintypes.BOOL
    mascara = ((1 << hilos) - 1) & ~((1 << hilos_del_entrenamiento(hilos)) - 1)
    return bool(poner(int(proceso._handle), mascara))


def alcanzan(cantidad, meta, conocido):
    """¿Se deja de buscar imágenes? A Ayumu (26-12-2026) le faltaba 1 de 60 y se salió a bajar otras 60 de la web, que es lo
    menos fiel que hay. Con Danbooru sabiendo quién es, nueve de cada diez alcanzan."""
    return cantidad >= (meta * 0.9 if conocido else meta)


def pedir(data_dir, consulta, destino="anima"):
    """Pide un personaje sin tocar la cola del programa abierto: lo suma él solo a los pocos segundos (o al abrirse)."""
    carpeta = Path(data_dir) / "entrenamientos" / PEDIDOS
    carpeta.mkdir(parents=True, exist_ok=True)
    hora = time.time_ns()
    while (carpeta / f"{hora}.json").exists():   # el reloj de Windows avanza a saltos: dos pedidos seguidos se pisaban
        hora += 1
    pedido = carpeta / f"{hora}.json"
    temporal = pedido.with_suffix(".tmp")
    escribir_json(temporal, {"consulta": consulta, "destino": destino})
    temporal.replace(pedido)   # nunca se lee a medio escribir
    return pedido


def imagenes(carpeta):
    try:
        return sorted(p for p in Path(carpeta).iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONES)
    except OSError:
        return []


def descripcion(imagen):
    txt = Path(imagen).with_suffix(".txt")
    try:
        return txt.read_text(encoding="utf-8-sig").strip() if txt.is_file() else ""
    except OSError:
        return ""


def guardar_descripcion(imagen, texto):
    texto = " ".join(str(texto or "").replace("\n", ", ").split())
    txt = Path(imagen).with_suffix(".txt")
    if texto:
        txt.write_text(texto, encoding="utf-8")
    elif txt.is_file():
        txt.unlink()
    return texto


def cola(path, tamano=6000):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - tamano))
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def lineas_registro(texto, cuantas=14):
    lineas = [parte.strip() for trozo in texto.split("\n") for parte in trozo.split("\r")[-1:] if parte.strip()]
    return [linea for linea in lineas
            if not linea.startswith(("WARNING: You are using", "warnings.warn", "FASE {"))][-cuantas:]


def tipo_imagen(datos):
    for firma, tipo in FIRMAS:
        if datos.startswith(firma):
            return tipo
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return ".webp"
    return None


def recorte_retrato(path, lado=512):
    """PNG cuadrado de la parte de arriba de una imagen vertical (cabeza y torso), como el retrato de una ficha.
    b"" si no se puede leer."""
    from PySide6.QtCore import QBuffer, QIODevice, QRect, QSize, Qt
    from PySide6.QtGui import QImageReader
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid():
        return b""
    ancho, alto = size.width(), size.height()
    if alto > ancho * 1.15:   # de cuerpo entero: el cuadrado de arriba, con un margen sobre la cabeza
        lado_recorte = ancho
        reader.setClipRect(QRect(0, min(int(alto * 0.02), alto - lado_recorte), lado_recorte, lado_recorte))
        size = QSize(lado_recorte, lado_recorte)
    if size.width() > lado or size.height() > lado:
        reader.setScaledSize(size.scaled(QSize(lado, lado), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        return b""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def mismo_pedido(a, b):
    """«Horikita Suzune» y «Horikita Suzune (Youkoso…)» son el mismo personaje en la cola."""
    def nombre(texto):
        return " ".join(re.sub(r"\s*\(.*?\)\s*", " ", str(texto or "").replace("_", " ")).lower().split())
    a, b = str(a or "").strip().lower(), str(b or "").strip().lower()
    return a == b or (nombre(a) == nombre(b) and ("(" not in a or "(" not in b or a == b))


MEDIDAS_NOTA = re.compile(r"^.*(?:medidas|busto corregido).*$", re.IGNORECASE | re.MULTILINE)


def medidas_de_notas(notas):
    """{busto, cintura, cadera[, altura]} de la última línea de las notas que trae medidas del usuario, o {}. Las
    líneas que escribe la revisión automática («Medidas oficiales revisadas») no cuentan."""
    for linea in reversed(MEDIDAS_NOTA.findall(str(notas or ""))):
        if "revisadas" in linea.lower() or "usuario" not in linea.lower():
            continue
        tres = re.search(r"\b(\d{2,3})-(\d{2,3})-(\d{2,3})\b", linea)
        if not tres:
            continue
        busto, cintura, cadera = (int(x) for x in tres.groups())
        if not (60 <= busto <= 130 and 40 <= cintura <= 90 and 60 <= cadera <= 130):
            continue
        salida = {"busto": busto, "cintura": cintura, "cadera": cadera}
        altura = re.search(r"\b(1[2-9]\d)\s*cm\b", linea)
        if altura:
            salida["altura"] = int(altura.group(1))
        return salida
    return {}


COLOR_RASGO = re.compile(r"^(?:light_|dark_)?(?:black|brown|blonde|red|orange|pink|purple|blue|aqua|green|white|grey|"
                         r"gray|silver|yellow|gold|amber)_(?:hair|eyes)$")
PEINADO_RASGO = re.compile(r"(^|_)(twintails|braids?|ponytail|buns?|hair_rings|drills?|one_side_up|two_side_up|"
                           r"hime_cut|bob_cut|odango|updo)($|_)")
TALLES = ("flat_chest", "small_breasts", "medium_breasts", "large_breasts", "huge_breasts")


def cuerpo_por_escaneo(carpeta):
    """Sin medidas oficiales: el pecho que ve el escaneo en las imágenes del diseño original (las «oficial-» y
    «referencia-»; el fan art no cuenta, exagera). (positivas, negativo) o ([], "") si no hay oficiales escaneadas."""
    datos = leer_json(Path(carpeta) / "escaneo.json") or {}
    votos = Counter()
    for archivo, cuerpo in (datos.get("_cuerpo") or {}).items():
        if archivo.lower().startswith(("oficial-", "referencia-")):
            votos.update(t for t in cuerpo if t in TALLES)
    if not votos:
        return [], ""
    talle = votos.most_common(1)[0][0]
    return cuerpo_por_medidas({"copa": {"flat_chest": "AA", "small_breasts": "A", "medium_breasts": "C",
                                        "large_breasts": "E", "huge_breasts": "G"}[talle]})


def aplicar_medidas(carpeta):
    """El cuerpo de cada descripción del dataset sale de las medidas oficiales («medidas.json», del usuario o
    buscadas en internet) o, sin ellas, de lo que ve el escaneo en las imágenes oficiales; nunca del voto del fan
    art. Devuelve el negativo del cuerpo ("" si no hay ni medidas ni oficiales escaneadas)."""
    carpeta = Path(carpeta)
    medidas = leer_json(carpeta / "medidas.json") if (carpeta / "medidas.json").is_file() else None
    hoja = leer_json(carpeta / "ficha-usuario.json") if (carpeta / "ficha-usuario.json").is_file() else None
    if isinstance(hoja, dict) and isinstance(hoja.get("medidas"), dict) and hoja["medidas"]:
        medidas = combinar(dict(hoja["medidas"], fuente="hoja del usuario"), medidas)   # las de la hoja que pasó el usuario mandan sobre las de la web
    positivas, negativo = cuerpo_por_medidas(medidas) if medidas else cuerpo_por_escaneo(carpeta)
    if medidas and not any(medidas.get(k) for k in ("busto", "copa", "cintura")):
        # solo la altura: el busto sale de lo que ve el escaneo en las imágenes oficiales
        del_escaneo, negativo_escaneo = cuerpo_por_escaneo(carpeta)
        positivas = del_escaneo + [t for t in positivas if t not in del_escaneo]
        negativo = ", ".join(dict.fromkeys(t.strip() for t in f"{negativo_escaneo}, {negativo}".split(",") if t.strip()))
    if medidas and not any(t in TALLES for t in positivas):
        positivas += [t for t in medidas.get("proporciones", []) if t in TALLES]
    if not medidas and not positivas:
        return ""
    medidas = dict(medidas or {}, proporciones=positivas)
    escribir_json(carpeta / "medidas.json", medidas)
    for txt in carpeta.glob("*.txt"):
        if txt.name == "trajes.txt":
            continue
        original = txt.read_text(encoding="utf-8-sig")
        ficha = {"positivo": original}
        actualizar(ficha, medidas)
        if ficha["positivo"] != original:
            txt.write_text(ficha["positivo"], encoding="utf-8")
    return negativo


COLORES_HOJA = "black|white|grey|gray|silver|brown|blonde|red|orange|yellow|green|aqua|blue|purple|pink"
ROPA_HOJA_COMPLETA = 6  # prendas que tiene que traer una hoja leída por OCR para reemplazar a la ropa aprendida


# Lo que es de este personaje a la vista y tiene que salir de las imágenes del diseño, no de una ficha vieja
RASGO_VISIBLE = re.compile(r"(_ears|_hair|_eyes|_ornament|_bangs|^bangs|hairclip|hairband|ahoge|twintails|ponytail|braid|"
                           r"_bun|tail$|horns?$|wings$|halo|fangs?$|^mole|^wand$|^staff$|^holding_|^sidelocks|two_side_up)")


def con_diseno(carpeta):
    """¿El dataset tiene imágenes del diseño que pasó el usuario?"""
    carpeta = Path(str(carpeta or ""))
    return bool(str(carpeta) != "." and carpeta.is_dir() and (
        any(carpeta.glob("referencia-usuario-*")) or any(carpeta.glob("referencia-hoja-*"))))


class Cancelado(Exception):
    """El usuario canceló el personaje automático que se estaba preparando."""


# adornos chicos del traje, los que el etiquetador pierde en la imagen entera (como ADORNO en entrenar_lora.py)
ADORNO_ROPA = re.compile(r"(?:^|_)(?:brooch|pendant|gem|bell|necklace|choker|buckle|o-ring_belt|chest_jewel|medal|tassel|"
                         r"belt_pouch|epaulettes|aiguillette)$")


NOCHE, QUIETA_NOCHE, POR_NOCHE = (1, 7), 20 * 60, 3   # renovar solas las LoRA viejas: horario, PC sin usar y cuántas


def segundos_sin_usar():
    """Hace cuánto que nadie toca el mouse ni el teclado. 0 si no se sabe."""
    if os.name != "nt":
        return 0
    import ctypes

    class Ultima(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    dato = Ultima(ctypes.sizeof(Ultima), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(dato)):
        return 0
    return ((ctypes.windll.kernel32.GetTickCount() - dato.dwTime) & 0xFFFFFFFF) / 1000


def hay_internet():
    import socket
    for servidor in ("1.1.1.1", "8.8.8.8"):
        try:
            socket.create_connection((servidor, 443), 4).close()
            return True
        except OSError:
            continue
    return False


MEMORIA_ENTRENAR = 14   # GB que reserva el entrenador de Anima al cargar (medido el 23-12-2026: pico de 13,8)
MODOS_AL_APAGAR = ("seguir", "actual", "cola", "todo")
PEDIDOS = "agregar"   # carpeta: cada .json es un personaje pedido desde afuera, con el programa abierto o cerrado
COLA_GUARDADA = "cola-guardada.json"   # la cola detenida al apagar: vuelve cuando se abre el programa


def opciones_al_apagar(en_curso, esperan):
    """[(modo, texto)] para el diálogo de apagado, según haya algo en curso y cuántos esperen."""
    if en_curso and esperan:
        return [("seguir", "Seguir entrenando hasta terminar la cola"),
                ("actual", "Detener el que está en curso y seguir con la cola"),
                ("cola", "Terminar el que está en curso y detener la cola"),
                ("todo", "Detener todo")]
    if en_curso:
        return [("seguir", "Seguir con el entrenamiento"), ("todo", "Detener el entrenamiento")]
    return [("seguir", "Seguir con la cola"), ("todo", "Detener la cola")] if esperan else []

ESPERA_PERFIL = 20   # segundos antes de volver a buscar el perfil si no contestó ningún sitio


class Entrenador:
    def __init__(self, paths, busy, data_dir, carpeta_pc=lambda: ""):
        self.paths = paths            # () -> (python, main); se puede llamar desde cualquier hilo
        self.busy = busy              # () -> True si hay una generación en curso
        self.carpeta_pc = carpeta_pc  # () -> carpeta elegida en la página de PC
        self.jobs = Path(data_dir) / "entrenamientos"
        self.datasets = Path(data_dir) / "datasets"
        self.puntero = self.jobs / "actual.json"
        self.lock = threading.RLock()
        self.process = None
        self.proceso_galeria = None   # el que arma la galería de parecidos (entrenador/galeria_ccip.py)
        self.cerrojo_galeria = threading.Lock()   # dos identificaciones a la vez no lanzan dos armados
        self.cola = []           # personajes pedidos en modo automático, en espera
        self.auto = None         # el que se está preparando ahora: consulta, nombre, etapa
        self.auto_ultimo = None  # cómo terminó el último pedido automático
        self.auto_fallos = []    # preparaciones que no llegaron a entrenar, para avisar al celular
        self.hilo = None
        self.cancelar_auto = False  # pide cortar la preparación del personaje automático en curso
        self.cedido = False         # la cola quedó en disco para otro proceso (el relevo o el programa): acá no se toca más
        self.tarea = None           # el pedido de self.auto tal como se encoló, para guardarlo
        self.pausa = None           # time.time() desde que está en pausa (entrenamiento congelado y cola quieta)
        self.revisados = False      # ya se buscaron entrenamientos terminados que quedaron sin ficha
        self.subproceso = 0         # PID del que arma el dataset automático (otras fuentes, video), para pausarlo
        # La cola se guarda en disco: una actualización o un reinicio del programa no la pierde. El pedido que se
        # estaba preparando vuelve al principio (el dataset ya descargado se reutiliza); si ya arrancó a entrenar,
        # terminó como pedido y lo sigue el entrenamiento.
        self.archivo_cola = self.jobs / "cola.json"
        self.archivo_ajustes = self.jobs / "ajustes.json"   # lo que se recuerda entre usos (cantidad de imágenes)
        self._retomar_cola()

    # Cuántas imágenes junta cada personaje (nombre, imagen, serie o video): la elige la PC o el celular y se recuerda
    def cantidad_imagenes(self):
        try:
            return limitar_cantidad((leer_json(self.archivo_ajustes) or {}).get("cantidad_imagenes"))
        except (OSError, ValueError, AttributeError):
            return CANTIDAD_IMAGENES

    def guardar_cantidad(self, cantidad):
        cantidad = limitar_cantidad(cantidad)
        with self.lock:
            try:
                ajustes = leer_json(self.archivo_ajustes) or {}
                if ajustes.get("cantidad_imagenes") != cantidad:
                    self.archivo_ajustes.parent.mkdir(parents=True, exist_ok=True)
                    escribir_json(self.archivo_ajustes, {**ajustes, "cantidad_imagenes": cantidad})
            except OSError:
                pass
        return cantidad

    def _guardar_cola(self):
        with self.lock:
            if self.cedido:
                return
            pendientes = ([self.tarea] if self.tarea else []) + self.cola
            ultimo = {k: v for k, v in (self.auto_ultimo or {}).items() if k != "video"} or None
            fallos = list(self.auto_fallos)
            try:
                if pendientes or ultimo or fallos:
                    self.archivo_cola.parent.mkdir(parents=True, exist_ok=True)
                    escribir_json(self.archivo_cola, {"pendientes": pendientes, "ultimo": ultimo, "fallos": fallos})
                elif self.archivo_cola.exists():
                    self.archivo_cola.unlink()
            except OSError:
                pass

    def _retomar_cola(self):
        guardado = leer_json(self.archivo_cola) or {}
        pendientes = [t for t in guardado.get("pendientes") or []
                      if isinstance(t, dict) and str(t.get("consulta") or "").strip()]
        if isinstance(guardado.get("ultimo"), dict):
            self.auto_ultimo = guardado["ultimo"]
        self.auto_fallos = [f for f in guardado.get("fallos") or [] if isinstance(f, dict) and f.get("id")][-10:]
        if not pendientes:
            return
        for tarea in pendientes:
            tarea.setdefault("cantidad", CANTIDAD_IMAGENES)
            tarea.setdefault("origen", "pc")
            tarea.setdefault("destino", "anima")   # pedido hecho antes de que se pudiera elegir
            tarea["retomado"] = True
        self.cola = pendientes
        # unos segundos para que arranquen el motor y el puente antes de buscar y descargar
        self.hilo = threading.Timer(20, self._trabajar_cola)
        self.hilo.name, self.hilo.daemon = "lora-automatica", True
        self.hilo.start()

    # Retrato elegido antes de entrenar: la ficha se crea (o se actualiza) con esa imagen ------------
    def guardar_retrato(self, datos):
        """Guarda la imagen (PNG, JPEG o WebP) que va a ser el retrato de la ficha y devuelve su nombre, para
        pasarlo como «retrato» a iniciar() o encolar()."""
        datos = bytes(datos or b"")
        tipo = (".png" if datos[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg" if datos[:3] == b"\xff\xd8\xff"
                else ".webp" if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP" else "")
        if not tipo:
            raise ValueError("El retrato tiene que ser PNG, JPEG o WebP.")
        carpeta = self.jobs / "retratos"
        carpeta.mkdir(parents=True, exist_ok=True)
        for viejo in carpeta.iterdir():   # los de pedidos de hace más de un mes ya no los usa nadie
            try:
                if time.time() - viejo.stat().st_mtime > 30 * 86400:
                    viejo.unlink()
            except OSError:
                pass
        nombre = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}{tipo}"
        (carpeta / nombre).write_bytes(datos)
        return nombre

    def retrato(self, nombre):
        """Ruta del retrato guardado con guardar_retrato(), o None (también si el nombre no es uno de esos)."""
        nombre = Path(str(nombre or "")).name
        path = self.jobs / "retratos" / nombre
        return path if nombre and path.is_file() else None

    def _sumar_diseno(self, tarea, carpeta):
        """Las imágenes del diseño que pasó el usuario (guardadas con guardar_retrato) entran al dataset como
        «referencia-usuario-…»: mandan sobre todo lo demás. Una hoja con varias vistas la separa después
        entrenador/capturas_oficiales.py."""
        sumadas = 0
        for nombre in tarea.get("diseno") or []:
            origen = self.retrato(nombre)
            if origen is None:
                continue
            datos = origen.read_bytes()
            huella = hashlib.md5(datos).hexdigest()[:10]
            if any(carpeta.glob(f"referencia-usuario-{huella}.*")) or any(carpeta.glob(f"hojas/referencia-usuario-{huella}.*")):
                continue
            (carpeta / f"referencia-usuario-{huella}{origen.suffix}").write_bytes(datos)
            sumadas += 1
        if sumadas:
            self._etapa(f"{sumadas} imagen{'' if sumadas == 1 else 'es'} tuya{'' if sumadas == 1 else 's'} del diseño: "
                        "mandan en el entrenamiento.")

    # Trabajo actual ------------------------------------------------------------------------------
    def trabajo(self):
        datos = leer_json(self.puntero) or {}
        path = Path(datos.get("trabajo") or "")
        return path if datos.get("trabajo") and path.is_dir() else None

    def adoptar(self, path):
        """Migra el puntero viejo (preferencia de la página) al archivo compartido."""
        if path and not self.puntero.exists() and Path(path).is_dir():
            self.jobs.mkdir(parents=True, exist_ok=True)
            escribir_json(self.puntero, {"trabajo": str(path)})

    def carpeta_loras(self):
        folder = models_folder(self.paths()[1])
        return folder / "loras" if folder else None

    # Para qué modelo entrena: se elige en la PC o el celular y se recuerda ------------------------------
    def modelo_wai(self):
        """El checkpoint Illustrious instalado sobre el que se entrena la LoRA de WAI, o ''."""
        models = models_folder(self.paths()[1] or "")
        try:
            archivos = sorted(p.name for p in (models / "checkpoints").glob("*.safetensors")) if models else []
        except OSError:
            archivos = []
        return next((a for a in archivos if "wai" in a.lower()),
                    next((a for a in archivos if "illustrious" in a.lower()), ""))

    def destino(self, pedido=None):
        """«ambas», «anima» o «checkpoint». Sin pedido, el último elegido; la primera vez, Anima (la mitad de tiempo)."""
        validos = {clave for clave, _ in DESTINOS}
        if pedido in validos:
            return pedido
        try:
            guardado = (leer_json(self.archivo_ajustes) or {}).get("destino")
        except (OSError, ValueError, AttributeError):
            guardado = None
        if not self.modelo_wai():
            return "anima"
        return guardado if guardado in validos else "anima"

    def guardar_destino(self, destino):
        destino = str(destino or "")
        if destino not in {clave for clave, _ in DESTINOS}:
            raise ValueError("Elegí Anima, WAI o las dos.")
        if destino != "anima" and not self.modelo_wai():
            raise ValueError("Falta el modelo WAI / Illustrious en models/checkpoints de ComfyUI.")
        with self.lock:
            ajustes = leer_json(self.archivo_ajustes) or {}
            if ajustes.get("destino") != destino:
                self.archivo_ajustes.parent.mkdir(parents=True, exist_ok=True)
                escribir_json(self.archivo_ajustes, {**ajustes, "destino": destino})
        return destino

    def destinos(self):
        """Las opciones del selector, con las que se pueden usar en esta PC."""
        wai = bool(self.modelo_wai())
        return [{"valor": clave, "texto": texto, "disponible": wai or clave == "anima"} for clave, texto in DESTINOS]

    def problema_motor(self, destino=None):
        python, main = self.paths()
        if not (python and main and Path(python).is_file() and Path(main).is_file()):
            return "Configurá ComfyUI en Motor y modelos."
        from windows import instalacion
        if instalacion.perfil_motor(python) == "procesador":
            return ("Tu placa de video no es compatible con el entrenamiento: ComfyUI se instaló en modo procesador. "
                    "Entrenar LoRA necesita una placa Nvidia.")
        models = models_folder(main)
        destino = self.destino(destino)
        if destino != "anima" and not self.modelo_wai():
            return "Falta el modelo WAI / Illustrious en models/checkpoints de ComfyUI."
        if destino != "checkpoint" and (not models or not (models / "diffusion_models" / BASE).is_file()):
            return (f"Falta {BASE} en models/diffusion_models de ComfyUI "
                    "(el modo Automático lo descarga solo).")
        if not script_entrenador().is_file():
            return "Falta el entrenador del programa. Reinstalá Kizuna Image Forge."
        return ""

    def problemas(self, carpeta, nombre, disparador, destino=None):
        problema = self.problema_motor(destino)
        if problema:
            return problema
        minimo = 1 if carpeta and con_diseno(carpeta) else MINIMO
        if len(imagenes(carpeta)) < minimo if carpeta else True:
            return f"Elegí un dataset con al menos {minimo} imágenes."
        if str(disparador or "").strip() and not DISPARADOR.fullmatch(str(disparador).strip()):
            return "El disparador tiene que ser una palabra o frase corta (letras, números, guiones)."
        return ""

    def corriendo(self):
        if entrenamiento_activo() or (self.process is not None and self.process.poll() is None):
            return True
        job = self.trabajo()
        info = leer_json(job / "trabajo.json") if job else None
        return bool(info and not (job / "resultado.json").exists() and sigue(int(info.get("pid") or 0), info.get("inicio")))

    @staticmethod
    def _comprobar_personaje(carpeta, nombre, espera=12, etiqueta=""):
        """Antes de cada entrenamiento, nuevo o repetido: los rasgos no humanos que el etiquetador vio por error
        (puente/anatomia.py) y el estilo del anime de origen, el mismo que lleva la ficha, para que la muestra, el retrato
        y la fuerza se prueben con él. Lo que no llega a tiempo queda vacío y se entrena como antes."""
        hallado = {"rasgos_falsos": [], "rasgos_confirmados": [], "estilo": ""}

        def rasgos():
            from puente import anatomia
            falsos, confirmados = anatomia.revisar(carpeta, nombre, **({"personaje": lambda _n: etiqueta} if etiqueta else {}))
            hallado.update(rasgos_falsos=falsos, rasgos_confirmados=confirmados)

        def estilo():
            from puente.diseno_anime import ESTILO, es_de_anime
            if es_de_anime(nombre):
                hallado["estilo"] = ", ".join(ESTILO)

        def seguro(tarea):
            try:
                tarea()
            except Exception:  # noqa: BLE001 — sin conexión o con un dataset raro se entrena igual
                pass
        hilos = [threading.Thread(target=seguro, args=(t,), daemon=True) for t in (rasgos, estilo)]
        limite = time.time() + espera
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(max(0.0, limite - time.time()))
        return dict(hallado)

    def iniciar(self, o):
        """o: carpeta, nombre, disparador, base, pasos, rango, lr, resolucion, descarga, ficha, fuerza,
        reemplazar, origen, destino. Devuelve la info del trabajo; ValueError con el motivo si no se puede."""
        from puente import gemini
        with self.lock:
            if self.corriendo():
                raise ValueError("Ya hay un entrenamiento en curso.")
            if self.pausa:
                raise ValueError("Los entrenamientos están en pausa: tocá «Reanudar» antes de empezar otro.")
            carpeta = str(o.get("carpeta") or "")
            # Lo que quede vacío se completa solo: nombre de la carpeta, disparador del nombre, pasos por cantidad.
            nombre = str(o.get("nombre") or "").strip()[:80] or nombre_desde_carpeta(carpeta)
            disparador = str(o.get("disparador") or "").strip() or sugerir_disparador(nombre)
            if len(disparador) < 2:
                disparador = "personaje" + sugerir_disparador(Path(carpeta).name)[:12] or "personaje"
            destino = self.destino(o.get("destino"))
            problema = self.problemas(carpeta, nombre, disparador, destino)
            if problema:
                raise ValueError(problema)
            if self.busy():
                raise ValueError("Esperá a que termine la generación en curso.")
            try:
                pasos = int(o.get("pasos") or 0) or max(pasos_sugeridos(len(imagenes(carpeta))),
                                                        PASOS_DISENO if con_diseno(carpeta) else 0)
                pasos = max(PASOS_MINIMOS, min(5000, pasos))
                rango = int(o.get("rango") or 16)
                lr = max(0.00001, min(0.001, float(o.get("lr") or 0.00012)))
                resolucion = int(o.get("resolucion") or 448)
                fuerza = round(max(0.1, min(1.5, float(o.get("fuerza") or 1.0))), 2)
            except (TypeError, ValueError):
                raise ValueError("Ajustes inválidos.") from None
            if rango not in RANGOS or resolucion not in RESOLUCIONES:
                raise ValueError("Ajustes inválidos.")
            filename = nombre_archivo(nombre)
            target = self.carpeta_loras() / filename
            target_wai = target.with_name(target.stem + SUFIJO_WAI + target.suffix)
            existentes = [t.name for t in ([target] if destino == "anima" else [target_wai] if destino == "checkpoint"
                                           else [target, target_wai]) if t.exists()]
            if existentes and not o.get("reemplazar"):
                raise Existe(f"Ya existe {' y '.join(existentes)}. ¿Reemplazar cuando termine?")
            if destino == "checkpoint":
                filename = target_wai.name
            if o.get("ficha") and not o.get("preparado"):
                # solo lo ya guardado: buscar en la web acá dejaba la ventana esperando (la preparación sí busca)
                self._medidas_de_ficha(carpeta, {"ficha": {"id": o["ficha"]}})
                o = dict(o, negativo=aplicar_medidas(carpeta) or o.get("negativo"))
            job = self.jobs / f"{time.strftime('%Y%m%d-%H%M%S')}-{Path(filename).stem}"
            job.mkdir(parents=True, exist_ok=True)
            log = job / "registro.log"
            info = {"nombre": nombre, "archivo": filename, "disparador": disparador, "carpeta": carpeta,
                    "ficha": str(o.get("ficha") or ""), "fuerza": fuerza, "pasos": pasos,
                    "rango": rango, "resolucion": resolucion, "inicio": time.time(), "procesado": False, "origen": str(o.get("origen") or "pc"),
                    "negativo_web": str(o.get("negativo") or "")[:400], "reemplaza": str(o.get("reemplaza") or ""),
                    "retrato_nuevo": bool(o.get("retrato_nuevo")), "destino": destino,
                    "identidad": str(o.get("etiqueta") or ""),
                    "pedido": {k: v for k, v in o.items() if isinstance(v, (str, int, float, bool, type(None)))},
                    "gemini": o["gemini"] if "gemini" in o else gemini.pedido_de_entrenar()}
            retrato = self.retrato(o.get("retrato"))
            if retrato:
                info["retrato"] = str(retrato)   # el retrato que eligió el usuario para la ficha
            info.update(self._comprobar_personaje(carpeta, nombre, etiqueta=info["identidad"].split(",")[0].strip()))
            escribir_json(job / "trabajo.json", info)
            python, main = self.paths()
            comfy = str(Path(main).parent)
            args = [python, "-s", "-X", "utf8", "-u", str(script_entrenador()),
                    "--comfy", comfy, "--dataset", carpeta, "--salida", str(target),
                    "--trabajo", str(job), "--nombre", nombre, "--disparador", disparador,
                    "--base-texto", str(o.get("base") or "").strip() or "1girl, solo",
                    "--pasos", str(pasos), "--rango", str(rango), "--lr", f"{lr:.6f}",
                    "--resolucion", str(resolucion), "--fuerza", str(fuerza),
                    "--marca", str(marca_entrenamiento()), "--log", str(log), "--modelo-base", BASE]
            if destino != "anima":
                args += ["--familia", destino, "--modelo-wai", self.modelo_wai(), "--salida-wai", str(target_wai),
                         "--identidad", str(o.get("identidad") or "") or self._identidad(nombre)]
            if o.get("anterior"):
                args += ["--anterior", str(o["anterior"]), "--fuerza-anterior", str(o.get("fuerza_anterior") or 0.9)]
            if o.get("retrato_ficha"):
                args += ["--retrato-ficha", str(o["retrato_ficha"])]
            if info["estilo"]:
                args += ["--estilo", info["estilo"]]
            if info["rasgos_falsos"]:
                args += ["--rasgos-falsos", ",".join(info["rasgos_falsos"])]
            if o.get("descarga"):
                args.append("--descarga")
            env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
            memoria = memoria_disponible()   # si se corta, dice si fue por falta de memoria
            try:
                with log.open("wb") as out:
                    banderas = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
                                | subprocess.ABOVE_NORMAL_PRIORITY_CLASS) if os.name == "nt" else 0

                    def abrir(extra=0):
                        return subprocess.Popen(args, cwd=comfy, stdin=subprocess.DEVNULL, stdout=out,
                                                stderr=subprocess.STDOUT, env=env, creationflags=banderas | extra)
                    try:
                        # fuera del grupo (job) de la tarea programada que abrió el programa: si no, Windows lo mata al cerrarse
                        self.process = abrir(0x01000000 if os.name == "nt" else 0)
                    except OSError:
                        self.process = abrir()   # el grupo no deja salir
            except OSError as error:
                raise ValueError(f"No se pudo iniciar el entrenamiento. {error}") from None
            info["pid"] = self.process.pid
            info["memoria_disponible"] = memoria
            escribir_json(job / "trabajo.json", info)
            escribir_json(self.puntero, {"trabajo": str(job)})
            return info

    @staticmethod
    def _identidad(nombre, espera=12):
        """«itsuka kotori, date a live»: cómo se llaman el personaje y su serie en Danbooru. WAI ya los conoce, y con
        ellos en las descripciones la LoRA corrige a ese personaje en vez de aprenderlo de cero. '' sin conexión."""
        hallado = []

        def buscar():
            try:
                from puente import danbooru
                from puente.imagenes_web import character_source
                personaje, serie, _rasgos = character_source(nombre) or ("", "", ())
                hallado.extend(danbooru.to_prompt(t).replace("\\", "") for t in (personaje, serie) if t)
            except Exception:  # noqa: BLE001 — sin conexión o personaje sin etiqueta: va solo el disparador
                pass
        hilo = threading.Thread(target=buscar, daemon=True)
        hilo.start()
        hilo.join(espera)
        return ", ".join(hallado)

    # Automático: del nombre del personaje a la LoRA y la ficha -------------------------------------
    def encolar(self, consulta, cantidad=None, origen="pc", retrato="", video="", retrato_nuevo=False, diseno=(), ficha=None,
                gemini=None, desde_hoja=False, destino=None):
        """Suma un personaje a la cola automática: ficha oficial, dataset, entrenamiento y ficha del programa.
        Con video (enlace o archivo), el dataset sale de sus fotogramas y el nombre es opcional.
        cantidad: imágenes del dataset; sin ella, la última elegida (40 la primera vez), y la que llega queda
        recordada para el próximo pedido. Un video siempre saca 60 fotogramas y no cambia la recordada.
        gemini: «Entrenar con Gemini» para este personaje; None, la opción guardada en Entrenar.
        desde_hoja: parte de la ficha de diseño del usuario (en «diseno»): de ahí salen las vistas, los rasgos y la ropa, y
        el arte oficial la corrige.
        destino: «anima», «checkpoint» (WAI) o «ambas»; None, lo último elegido.
        Devuelve el estado automático; ValueError con el motivo si no se puede."""
        from puente import gemini as servicio
        from puente.refinador import chosen_tag
        gemini = servicio.pedido_de_entrenar() if gemini is None else bool(gemini)
        nombre, elegida = chosen_tag(consulta)   # «Nombre [etiqueta]» de la lista de nombres: la etiqueta queda entera
        consulta = " ".join(nombre.replace("_", " ").split())[:100] + (f" [{elegida}]" if elegida else "")
        video = str(video or "").strip()
        if video and not es_video(video):
            raise ValueError("Pegá el enlace del video (https://…) o elegí un archivo de video.")
        if video and not consulta:
            consulta = "Video " + time.strftime("%H:%M:%S")   # el nombre sale del personaje que reconozca
        if len(consulta) < 2:
            raise ValueError("Escribí el nombre del personaje.")
        if desde_hoja and not any(self.retrato(d) for d in diseno or ()):
            raise ValueError("Elegí la imagen de la ficha de diseño del personaje.")
        destino = self.destino(destino)
        problema = self.problema_motor(destino)
        if problema and not problema.startswith("Falta " + BASE):   # ese modelo lo descarga asegurar_modelo
            raise ValueError(problema)
        if video:
            cantidad = CANTIDAD_VIDEO
        else:
            cantidad = self.cantidad_imagenes() if cantidad in (None, "", 0) else self.guardar_cantidad(cantidad)
        if video and not script_entrenador("video_dataset.py").is_file():
            raise ValueError("Falta el módulo de video del entrenador. Reinstalá Kizuna Image Forge.")
        with self.lock:
            if self.cedido:
                raise ValueError("El programa se está cerrando: pedilo cuando vuelva a abrir.")
            pedidos = [c["consulta"] for c in self.cola] + ([self.auto["consulta"]] if self.auto else [])
            if any(mismo_pedido(consulta, p) for p in pedidos):
                raise ValueError(f"«{consulta}» ya está en la cola.")
            self.cola.append({"consulta": consulta, "cantidad": cantidad, "origen": origen, "video": video,
                              "retrato": self.retrato(retrato) and Path(str(retrato)).name or "",
                              "retrato_nuevo": bool(retrato_nuevo), "gemini": gemini, "destino": destino,
                              "fotos": self._fotos_de(consulta),
                              "diseno": [Path(str(d)).name for d in diseno or () if self.retrato(d)][:MAXIMO_DISENO],
                              **({"desde_hoja": True} if desde_hoja else {}),
                              **({"ficha": dict(ficha)} if ficha else {})})
            self._guardar_cola()
            if not (self.hilo and self.hilo.is_alive()):
                self.hilo = threading.Thread(target=self._trabajar_cola, name="lora-automatica", daemon=True)
                self.hilo.start()
            return self.estado_auto()

    def recoger_pedidos(self):
        """Suma a la cola lo pedido desde afuera (pedir), en orden. El que no se puede sumar queda como «.rechazado» con su
        motivo; el repetido se descarta. Devuelve cuántos entraron."""
        sumados = 0
        for archivo in sorted((self.jobs / PEDIDOS).glob("*.json")):
            if self.cedido:
                break   # se está cerrando: lo toma el que siga
            pedido = leer_json(archivo)
            try:
                if not isinstance(pedido, dict):
                    raise ValueError("El pedido no se puede leer.")
                consulta = str(pedido.get("consulta") or "")
                with self.lock:
                    en_cola = [c["consulta"] for c in self.cola] + ([self.auto["consulta"]] if self.auto else [])
                if not any(mismo_pedido(consulta, c) for c in en_cola):
                    self.encolar(consulta, destino=pedido.get("destino") or "anima")
                    sumados += 1
                archivo.unlink()
            except ValueError as error:
                if self.cedido:
                    break
                try:
                    escribir_json(archivo, {**(pedido if isinstance(pedido, dict) else {}), "motivo": str(error)})
                    archivo.replace(archivo.with_suffix(".rechazado"))
                except OSError:
                    pass
            except OSError:
                pass   # tomado por el antivirus o a medio borrar: en la próxima vuelta se descarta por repetido
        return sumados

    def vigilar_pedidos(self, cada=10):
        """Con el programa abierto: revisa la carpeta de pedidos sin ocupar la interfaz."""
        def vigilar():
            time.sleep(25)   # primero se retoma la cola que quedó del cierre anterior
            while not self.cedido:
                try:
                    self.recoger_pedidos()
                except Exception:  # noqa: BLE001 — un pedido malo no deja de atender a los demás
                    traceback.print_exc()
                time.sleep(cada)
        threading.Thread(target=vigilar, name="pedidos-de-entrenar", daemon=True).start()

    def _recordar_foto(self, datos, personajes):
        """La foto con que se identificó a un personaje: si después se pide una versión suya que Danbooru no tiene, esa
        foto es su diseño (la hoja de Candy Cookie Chocolate Miku se mandó por «Desde una foto» y se perdía)."""
        nombres = [str(p.get("nombre") or "") for p in personajes or [] if p.get("nombre")][:4]
        if not nombres:
            return
        try:
            archivo = self.guardar_retrato(datos)
        except (OSError, ValueError):
            return
        self.identificadas = [*getattr(self, "identificadas", []), (time.time(), archivo, nombres)][-12:]

    def _fotos_de(self, consulta):
        """Las fotos identificadas en las últimas dos horas que pueden ser de este pedido: el nombre reconocido
        comparte una palabra con lo escrito. Solo se usan si es una versión y no se pasaron imágenes del diseño."""
        from puente.refinador import plain
        palabras = {w for w in re.split(r"[\s_():]+", plain(consulta)) if len(w) > 2}
        return [archivo for hora, archivo, nombres in getattr(self, "identificadas", [])
                if time.time() - hora < 7200
                and palabras & {w for n in nombres for w in re.split(r"[\s_():]+", plain(n)) if len(w) > 2}][-1:]

    def reentrenables(self, library):
        """Las fichas cuya LoRA se entrenó con este programa: {id, nombre, archivo, fuerza, disparador, antigua}.
        antigua: hecha antes del 18-12-2026, sobre Turbo y con los colores inflados; esas van primero."""
        from puente.loras import header
        carpeta = self.carpeta_loras()
        lista = []
        for entry in library.characters() if carpeta else ():
            for lora in entry.get("loras") or []:
                archivo = str(lora.get("nombre") or "")
                meta = header(carpeta / archivo) if archivo.endswith(".safetensors") else {}
                if archivo.endswith(SUFIJO_WAI + ".safetensors") and any(
                        str(x.get("nombre") or "") == archivo.replace(SUFIJO_WAI + ".", ".") for x in entry["loras"]):
                    continue   # la nombra la de Anima, su pareja
                if str(meta.get("modelspec.architecture") or "").endswith("/lora") and meta.get("trigger_word") and "training_images" in meta:
                    retrato = library.portrait_path(entry)
                    lista.append({"id": entry["id"], "nombre": entry["nombre"], "archivo": archivo,
                                  "fuerza": float(lora.get("fuerza") or 0), "disparador": meta["trigger_word"],
                                  "antigua": "turbo" in str(meta.get("ss_base_model_version")).lower(),
                                  "retrato_v": int(retrato.stat().st_mtime) if retrato else 0})
                    break
        return sorted(lista, key=lambda f: (not f["antigua"], f["nombre"].lower()))

    def reentrenar(self, library, ident, cantidad=None, origen="pc", retrato="", retrato_nuevo=False, diseno=(),
                   gemini=None, destino=None):
        """Manda a la cola la LoRA de una ficha que ya existe. La ficha se conserva: cambian la LoRA y su fuerza."""
        ficha = next((f for f in self.reentrenables(library) if f["id"] == ident), None)
        if not ficha:
            raise ValueError("Esa ficha no tiene una LoRA entrenada con este programa.")
        entry = library.character(ident)
        # su etiqueta de Danbooru encabeza el campo «danbooru» y no está entre los rasgos: con ella no se confunde
        primera = str(entry.get("danbooru") or "").split(",")[0].strip().lower().replace(" ", "_")
        rasgos = {t.strip().strip("()").split(":")[0].strip().lower().replace(" ", "_")
                  for t in str(entry.get("positivo") or "").split(",")}
        consulta = ficha["nombre"]
        if re.fullmatch(r"[a-z0-9_():'!.-]{3,80}", primera) and primera not in rasgos and primera != ficha["disparador"]:
            consulta += f" [{primera}]"
        return self.encolar(consulta, cantidad, origen, retrato, retrato_nuevo=retrato_nuevo, diseno=diseno, gemini=gemini, destino=destino,
                            ficha={**{k: ficha[k] for k in ("id", "nombre", "archivo", "disparador")},
                                   "positivo": str(entry.get("positivo") or ""),
                                   "retrato": str(library.portrait_path(entry) or "")})

    def quitar_de_cola(self, consulta, borrar=False):
        """Saca un personaje de la cola automática. Si es el que se está preparando (o esperando la GPU), corta
        solo esa preparación: el entrenamiento que corre sigue. Con borrar, también se borran las imágenes que
        bajó esta vez (la carpeta del dataset si la creó él; si ya existía, solo las nuevas)."""
        consulta = str(consulta or "").strip()
        with self.lock:
            antes = len(self.cola)
            self.cola = [c for c in self.cola if c["consulta"].lower() != consulta.lower()]
            quitado = len(self.cola) < antes
            self._guardar_cola()
            if not quitado and self.auto and self.auto.get("consulta", "").lower() == consulta.lower():
                self.cancelar_auto = True
                self.auto["borrar"] = bool(borrar)
                self.auto["etapa"] = "Cancelando…"
                quitado = True
            if not quitado:
                raise ValueError(f"«{consulta}» ya no está en la cola.")
            return self.estado_auto()

    def _borrar_preparado(self, auto):
        """Al cancelar con «borrar»: las imágenes que bajó este pedido (nunca las que ya estaban)."""
        carpeta = Path(auto.get("carpeta") or "")
        if not auto.get("carpeta") or not carpeta.is_dir() or carpeta.parent != self.datasets:
            return
        previas = set(auto.get("previas") or [])
        if not previas:
            shutil.rmtree(carpeta, ignore_errors=True)
            return
        for archivo in carpeta.iterdir():
            if archivo.is_file() and archivo.name not in previas:
                archivo.unlink(missing_ok=True)

    def estado_auto(self):
        from puente import gemini
        with self.lock:
            return {"actual": copy.deepcopy(self.auto) if self.auto else None,
                    "cola": [c["consulta"] + (" (del video)" if c.get("video") else "")
                             + (" (con retrato)" if c.get("retrato") else "")
                             + (f" ({len(c['diseno'])} del diseño)" if c.get("diseno") else "") for c in self.cola],
                    "pedidos": [c["consulta"] for c in self.cola],
                    "ultimo": self.auto_ultimo, "pausado": bool(self.pausa),
                    "fallos": copy.deepcopy(self.auto_fallos),
                    "cantidad_imagenes": self.cantidad_imagenes(),
                    "destino": self.destino(), "destinos": self.destinos(), "gemini": gemini.entrena(),
                    "gemini_disponible": gemini.disponible()}

    def _revisar(self, esperar=True):
        # En pausa, la preparación automática (búsqueda, descargas) se queda acá hasta que se reanude o se cancele.
        # Nunca con self.lock tomado: la pausa se levanta desde otro hilo.
        while esperar and self.pausa and not self.cancelar_auto:
            time.sleep(0.5)
        if self.cancelar_auto:
            raise Cancelado()

    def _etapa(self, texto, **extra):
        self._revisar()
        with self.lock:
            if self.auto is not None:
                if texto and texto != self.auto.get("etapa"):
                    # el registro con hora que muestran la PC y el celular mientras prepara
                    pasado = int(time.time() - float(self.auto.get("inicio") or time.time()))
                    self.auto["registro"] = (self.auto.get("registro", [])
                                             + [f"{pasado // 60}:{pasado % 60:02d}  {texto}"])[-40:]
                self.auto.update(etapa=texto, **extra)

    @staticmethod
    def _linea(video, texto):
        pasado = int(time.time() - video["inicio"])
        video["detalle"] = (video["detalle"] + [f"{pasado // 60}:{pasado % 60:02d}  {texto}"])[-60:]

    def _video(self, linea=None, **cambios):
        """Avance de «Crear desde video»: fase, porcentaje, segundos que faltan y una línea más del registro."""
        with self.lock:
            video = (self.auto or {}).get("video")
            if video is None:
                return
            video.update(cambios)
            if linea:
                self._linea(video, linea)

    def vista_video(self, running, fase=None, restante_min=None, nombre_activo=""):
        """El proceso del video en curso (o del último, un rato) para la barra y el registro de PC y celular."""
        with self.lock:
            actual = self.auto if self.auto and self.auto.get("video") else None
            ultimo = self.auto_ultimo if (self.auto_ultimo or {}).get("video") else None
            esperando = next((c for c in self.cola if c.get("video")), None)
            if not actual and esperando:
                # Recién pegado y detrás de otro pedido: ya se muestra, esperando su turno.
                antes = (self.auto or {}).get("nombre") or "el pedido en curso"
                return {"nombre": esperando["consulta"] if not esperando["consulta"].startswith("Video ") else "",
                        "fases": list(FASES_VIDEO), "fase": 1, "pct": 0, "restante": None, "estado": "en cola",
                        "accion": f"En cola: empieza cuando termine «{antes}».",
                        "detalle": [f"0:00  Video recibido: {esperando['video']}"]}
            if not actual and not (ultimo and (time.time() - ultimo["hora"] < VIDEO_VISIBLE
                                               or (running and nombre_activo == ultimo.get("nombre")))):
                return None
            fuente = actual or ultimo
            video = copy.deepcopy(fuente["video"])
        salida = {"nombre": fuente.get("nombre") or "", "fases": list(FASES_VIDEO), "fase": video.get("fase", 1),
                  "pct": video.get("pct", 0), "restante": video.get("restante"), "detalle": video["detalle"],
                  "accion": (actual or {}).get("etapa") or "", "estado": "en curso"}
        if actual:
            return salida
        if not ultimo.get("ok"):
            salida.update(estado="error", accion=ultimo.get("mensaje") or "")
        elif running and nombre_activo == ultimo.get("nombre"):
            salida.update(fase=6, pct=(fase or {}).get("pct", 0),
                          restante=restante_min * 60 if restante_min else None,
                          accion=(fase["texto"] if fase
                                  else "Preparando el entrenamiento…"))
        else:
            salida.update(fase=6, pct=100, restante=None, estado="terminado",
                          accion="Entrenamiento terminado. Mirá el resultado abajo.")
        return salida

    def _trabajar_cola(self):
        while True:
            with self.lock:
                if self.cedido:
                    self.auto = self.tarea = None
                    return
                if not self.cola:
                    self.auto = self.tarea = None
                    self._guardar_cola()
                    return
                tarea = self.tarea = self.cola.pop(0)
                self.cancelar_auto = False
                primera = ("Retomando después del reinicio del programa…" if tarea.get("retomado")
                           else "Empezando…")
                self.auto = {"consulta": tarea["consulta"], "nombre": tarea["consulta"], "etapa": primera,
                             "inicio": time.time(), "registro": [f"0:00  {primera}"]}
                if tarea.get("video"):
                    origen = tarea["video"] if tarea["video"].lower().startswith("http") else Path(tarea["video"]).name
                    self.auto["video"] = {"fase": 1, "pct": 0, "restante": None, "inicio": time.time(),
                                          "detalle": [f"0:00  Video recibido: {origen}"]}
            try:
                from puente import gemini
                with gemini.para_entrenar(tarea.get("gemini")):   # «Entrenar con Gemini» de este pedido
                    mensaje = self._automatico(tarea)
                ultimo = {"consulta": tarea["consulta"], "ok": True, "mensaje": mensaje}
            except Cancelado:
                borrar = bool(self.auto and self.auto.get("borrar"))
                if borrar:
                    self._borrar_preparado(self.auto)
                ultimo = {"consulta": tarea["consulta"], "ok": False, "cancelado": True,
                          "mensaje": f"«{tarea['consulta']}» cancelado" + (" y sus imágenes borradas." if borrar else ".")}
            except Exception as error:  # noqa: BLE001 — se informa y la cola sigue con el próximo
                # sin internet o con un error que no es del pedido: vuelve a la cola y se prueba otra vez, hasta tres
                if tarea.get("intentos", 0) < 2 and (not isinstance(error, ValueError) or not hay_internet()):
                    tarea = {**tarea, "intentos": tarea.get("intentos", 0) + 1}
                    with self.lock:
                        self.cola.append(tarea)
                        self.tarea = None
                        self._guardar_cola()
                        self.auto["registro"] = (self.auto.get("registro") or [])[-39:] + [f"Falló ({error}): reintento en un rato."]
                        self.auto["etapa"] = f"Sin respuesta de internet: reintento solo («{tarea['consulta']}»)…"
                    for _ in range(ESPERA_REINTENTO if len(self.cola) == 1 else 1):   # con otros en la cola, siguen ellos
                        if self.cancelar_auto:
                            break
                        time.sleep(1)
                    if self.cancelar_auto:
                        with self.lock:
                            self.cola = [t for t in self.cola if t is not tarea]
                    continue
                ultimo = {"consulta": tarea["consulta"], "ok": False, "mensaje": str(error) or type(error).__name__}
            with self.lock:
                self.auto_ultimo = {**ultimo, "hora": time.time()}
                if not ultimo["ok"] and not ultimo.get("cancelado"):
                    # El celular avisa una vez por cada uno (p. ej. «No encontré imágenes de…»).
                    hora = self.auto_ultimo["hora"]
                    self.auto_fallos = (self.auto_fallos + [{
                        "id": f"prep-{hora:.3f}", "nombre": (self.auto or {}).get("nombre") or tarea["consulta"],
                        "mensaje": ultimo["mensaje"], "hora": hora}])[-10:]
                if self.auto and self.auto.get("video"):
                    video = self.auto["video"]
                    if not ultimo["ok"]:
                        self._linea(video, ("✗ " + ultimo["mensaje"]))
                    self.auto_ultimo.update(nombre=self.auto.get("nombre"), video=video)
                self.tarea = None
                self._guardar_cola()

    def identificar(self, datos, progreso=None):
        """Quién es el personaje de una imagen, con dos partes que trabajan a la vez: en esta PC los etiquetadores WD
        y Camie (entrenador/identificar_imagen.py, con el Python del motor) y en internet iqdb y trace.moe
        (windows/identificar_web.py). Después Danbooru confirma a cada candidato con su perfil de rasgos y, si
        la serie quedó clara, ordena a todos sus personajes. Devuelve personajes con su confianza, series y
        rasgos, y «seguro» si el primero se puede usar sin que nadie lo elija. progreso(texto, fase) cuenta cada
        etapa (1 recibida, 2 etiquetadores, 3 mirando la imagen, 4 galería, 5 internet y Danbooru) para el celular."""
        def avisar(texto, fase):
            if progreso:
                try:
                    progreso(texto, fase)
                except Exception:  # noqa: BLE001 — el aviso nunca corta la identificación
                    pass
        from windows import identificar_web
        if not datos or len(datos) < 64:
            raise ValueError("La imagen está vacía.")
        python = self.paths()[0]
        if not python or not Path(python).is_file():
            raise ValueError("Para identificar imágenes hace falta el motor ComfyUI instalado.")
        script = script_entrenador("identificar_imagen.py")
        if not script.is_file():
            raise ValueError("Falta el identificador de imágenes: reinstalá el programa.")
        avisar(f"La PC recibió la imagen ({max(1, len(datos) // 1024)} KB)", 1)
        armando = self._galeria(python)
        if armando:
            avisar("La galería de parecidos se está armando en segundo plano (la primera vez tarda unas horas)", 1)
        temporal = self.jobs.parent / "herramientas" / f"_identificar-{uuid.uuid4().hex[:8]}.img"
        temporal.parent.mkdir(parents=True, exist_ok=True)
        temporal.write_bytes(datos)
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        web = identificar_web.buscar_imagen(datos)   # internet arranca ya, a la par del etiquetador local
        avisar("Buscando la imagen en internet (iqdb y trace.moe) a la par", 1)
        avisar("Cargando los etiquetadores de anime (WD y Camie)…", 2)
        salida = []
        try:
            proceso = subprocess.Popen(
                [python, "-s", "-X", "utf8", "-u", str(script), "--imagen", str(temporal),
                 "--herramientas", str(self.jobs.parent / "herramientas")],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, text=True,
                encoding="utf-8", errors="replace",
                creationflags=en_segundo_plano())
            reloj = threading.Timer(900, proceso.kill)
            reloj.daemon = True
            reloj.start()
            try:
                fase = 2
                for linea in proceso.stdout:
                    linea = linea.rstrip("\r\n")
                    salida.append(linea)
                    if not linea.startswith("ETAPA:"):
                        continue
                    texto = linea[6:].strip()
                    minuscula = texto.lower()
                    if "galería" in minuscula:
                        fase = 4
                    elif "mirando" in minuscula or "personajes" in minuscula:
                        fase = 3
                    avisar(texto, fase)
                proceso.wait()
            finally:
                reloj.cancel()
            if proceso.returncode and not any(l.startswith("RESULTADO ") for l in salida):
                raise ValueError("el identificador tardó demasiado o se cerró")
        except (OSError, ValueError) as error:
            raise ValueError(f"No se pudo identificar la imagen. {error}") from None
        finally:
            try:
                temporal.unlink(missing_ok=True)
            except OSError:   # el antivirus todavía la tiene abierta: queda en herramientas, no corta el resultado
                pass
        resultado = None
        for linea in salida:
            if linea.startswith("RESULTADO "):
                try:
                    resultado = json.loads(linea[10:])
                except ValueError:
                    pass
        if not resultado or not resultado.get("ok"):
            ultimas = " ".join(l for l in salida[-2:] if l.strip())
            raise ValueError((resultado or {}).get("error") or ultimas or "No se pudo identificar la imagen.")
        locales = [p.get("nombre") for p in resultado.get("personajes") or []][:3]
        figuras = len(resultado.get("figuras") or [])
        avisar(("Etiquetadores: " + ", ".join(locales) if locales else "Los etiquetadores no reconocieron a nadie")
               + (f" · {figuras} personajes en la imagen" if figuras > 1 else ""), 4)
        avisar("Esperando la búsqueda en internet…", 5)
        busqueda = web()
        series_web = [a.get("titulo") for a in busqueda.get("anime") or [] if a.get("titulo")]
        avisar(f"Internet: iqdb {len(busqueda.get('iqdb') or [])} parecidas"
               + (" · trace.moe: " + ", ".join(series_web[:2]) if series_web else " · trace.moe sin serie"), 5)
        avisar("Confirmando cada candidato con su perfil de Danbooru…", 5)
        resultado["anime"] = busqueda.get("anime") or []
        try:
            personajes, series, _ = identificar_web.combinar(
                resultado, busqueda, cache=self.jobs.parent / "herramientas" / "identificar_cache.json")
        except (OSError, ValueError):   # sin internet quedan los candidatos del etiquetador local
            personajes, series = resultado["personajes"], []
        resultado["personajes"] = personajes
        resultado["series"] = list(dict.fromkeys(series + list(resultado.get("series") or [])))[:3]
        resultado["seguro"] = identificar_web.es_seguro(personajes)
        self._recordar_foto(datos, personajes)
        resultado["galeria_armando"] = armando
        # varios personajes en la misma imagen: cada figura con su propia lista, confirmada igual que la imagen
        # entera (sin iqdb, que mira la imagen completa; la serie de trace.moe y del etiquetador sí ayuda)
        for figura in resultado.get("figuras") or []:
            figura["umbral"] = resultado.get("umbral")
            figura["series_prob"] = resultado.get("series_prob") or {}
            try:
                propios, _, _ = identificar_web.combinar(
                    figura, {"anime": resultado["anime"]},
                    cache=self.jobs.parent / "herramientas" / "identificar_cache.json")
            except (OSError, ValueError):
                propios = figura["personajes"]
            figura["personajes"] = propios
            for clave in ("etiquetas", "series_prob", "parecidos", "umbral"):
                figura.pop(clave, None)
        identificar_web.asignar_figuras(resultado.get("figuras") or [])
        for figura in resultado.get("figuras") or []:
            # una figura que perdió su primero contra otra más segura no se usa sola sin preguntar
            figura["seguro"] = identificar_web.es_seguro(figura["personajes"]) and not figura.pop("reasignada", False)
        for clave in ("etiquetas", "series_prob", "parecidos", "umbral"):
            resultado.pop(clave, None)
        primero = (resultado.get("personajes") or [{}])[0]
        avisar(("Listo: " + primero.get("nombre", "") + f" ({round(100 * float(primero.get('prob') or 0))} %)"
                + (" · seguro" if resultado["seguro"] else " · hay que elegir")) if primero.get("nombre")
               else "Listo: no se reconoció al personaje", 6)
        return resultado

    def etiquetar(self, datos):
        """Las etiquetas Danbooru en inglés de cualquier imagen (entrenador/identificar_imagen.py --solo-etiquetas,
        con WD y Camie en esta PC, sin internet): {"etiquetas": [{etiqueta, prob, tipo}], "texto": "1girl, solo, …"}."""
        if not datos or len(datos) < 64:
            raise ValueError("La imagen está vacía.")
        python = self.paths()[0]
        if not python or not Path(python).is_file():
            raise ValueError("Para etiquetar imágenes hace falta el motor ComfyUI instalado.")
        script = script_entrenador("identificar_imagen.py")
        if not script.is_file():
            raise ValueError("Falta el etiquetador de imágenes: reinstalá el programa.")
        herramientas = self.jobs.parent / "herramientas"
        temporal = herramientas / f"_etiquetar-{uuid.uuid4().hex[:8]}.img"
        temporal.parent.mkdir(parents=True, exist_ok=True)
        temporal.write_bytes(datos)
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        try:
            proceso = subprocess.run(
                [python, "-s", "-X", "utf8", "-u", str(script), "--solo-etiquetas", "--imagen", str(temporal),
                 "--herramientas", str(herramientas)],
                stdin=subprocess.DEVNULL, capture_output=True, env=env, text=True, encoding="utf-8",
                errors="replace", timeout=900,
                creationflags=en_segundo_plano())
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ValueError(f"No se pudo etiquetar la imagen. {error}") from None
        finally:
            try:
                temporal.unlink(missing_ok=True)
            except OSError:
                pass
        resultado = None
        for linea in proceso.stdout.splitlines():
            if linea.startswith("RESULTADO "):
                try:
                    resultado = json.loads(linea[10:])
                except ValueError:
                    pass
        if not resultado or not resultado.get("ok"):
            ultimas = " ".join(l for l in proceso.stdout.splitlines()[-2:] if l.strip())
            raise ValueError((resultado or {}).get("error") or ultimas or "No se pudo etiquetar la imagen.")
        resultado.pop("imagen", None)
        return resultado

    def _galeria(self, python):
        """La galería de parecidos (entrenador/galeria_ccip.py: retratos de AniList para reconocer a los personajes
        que los etiquetadores no conocen) se arma sola en segundo plano, con prioridad baja, la primera vez que se
        identifica una imagen; si el programa se cierra a la mitad, sigue la próxima. True mientras se arma."""
        with self.cerrojo_galeria:
            return self._lanzar_galeria(python)

    def _lanzar_galeria(self, python):
        if self.proceso_galeria and self.proceso_galeria.poll() is None:
            return True
        script = script_entrenador("galeria_ccip.py")
        herramientas = self.jobs.parent / "herramientas"
        try:
            datos = json.loads((herramientas / "modelos" / "ccip" / "galeria.json").read_text(encoding="utf-8"))
            if datos.get("completa") or (datos.get("hasta") and datos.get("series", 0) >= datos["hasta"]):
                return False
        except (OSError, ValueError):
            pass
        if not script.is_file():
            return False
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        try:
            self.proceso_galeria = subprocess.Popen(
                [python, "-s", "-X", "utf8", "-u", str(script), "--herramientas", str(herramientas)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env,
                creationflags=(subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
                if os.name == "nt" else 0)
        except OSError:
            return False
        return True

    def asegurar_modelo(self, destino="anima"):
        """Descarga Anima Base (el modelo sobre el que se entrenan las LoRA de Anima) si el motor no lo tiene."""
        if destino == "checkpoint":
            return
        models = models_folder(self.paths()[1] or "")
        if not models or (models / "diffusion_models" / BASE).is_file():
            return
        from windows import instalacion

        def avisar(texto, hecho=0, total=0):
            self._etapa(texto + (f" ({hecho * 100 // total}%)" if total else ""))
        try:
            instalacion.Instalador(models, motor=False, modelos=("anima_lora",), avisar=avisar).correr()
        except instalacion.InstalacionError as error:
            raise ValueError(f"No se pudo descargar {BASE}: {error}") from None

    def _automatico(self, tarea):
        if tarea.get("video"):
            return self._desde_video(tarea)
        from puente.imagenes_web import WebImagesError, base_description, save_outfits, search_images
        from puente.refinador import chosen_tag, current_tag
        nombre, elegida = chosen_tag(tarea["consulta"])
        vigente = current_tag(elegida) if elegida else ""
        if vigente != elegida:   # una etiqueta vieja está vacía: la ficha quedaba sin traje oficial
            tarea["consulta"] = f"{nombre} [{vigente}]"
        consulta = tarea["consulta"]
        self.asegurar_modelo(tarea.get("destino"))
        self._etapa(f"Buscando en internet la ficha oficial de «{consulta}»…")
        try:
            info = base_description(consulta)
        except WebImagesError:
            info = {}   # Danbooru no lo encuentra: se busca en las otras fuentes
        self._gemini(consulta)
        if not info:
            from puente.nombres import resolver
            hallada = resolver(consulta)   # Gemini sabe cómo lo llama Danbooru
            if hallada:
                consulta = hallada
                self._etapa(f"Gemini lo encontró: «{consulta}». Buscando su ficha oficial…")
                try:
                    info = base_description(consulta)
                except WebImagesError:
                    info = {}
        from puente.nombres import faltan, general
        from puente.refinador import chosen_tag, year_of
        escrito, elegida = chosen_tag(consulta)
        # una versión que Danbooru no conoce: lo hallado es el personaje en general y no cubre lo que se escribió
        pedido = escrito if not tarea.get("ficha") else tarea["ficha"]["nombre"]
        con_hoja = bool(tarea.get("diseno") or tarea.get("fotos"))
        etiqueta = elegida or info.get("personaje") or (general(pedido) if con_hoja and not year_of(pedido) else "")
        version = faltan(pedido, etiqueta, info.get("serie") or "", con_parentesis=con_hoja) if etiqueta else []
        if version and not con_hoja and tarea.get("ficha"):
            con_hoja = con_diseno(self.datasets / self._carpeta_de(pedido))   # el reentreno de una versión ya hecha
        if version and con_hoja:
            return self._version(tarea, pedido, etiqueta, version)
        if tarea.get("desde_hoja"):
            return self._version(tarea, pedido, etiqueta, [], consulta, info.get("serie") or "")
        if version and not chosen_tag(tarea["consulta"])[1]:
            raise ValueError(self._sin_version(pedido, etiqueta, version))
        if elegida or (info.get("descripcion") and year_of(info.get("personaje"))):
            nombre = escrito   # una versión elegida o con año: la ficha se llama como la escribió el usuario
        elif info.get("descripcion"):
            nombre = nombre_personaje(info["personaje"])
        else:
            from puente.fuentes_extra import resolve
            nombre = resolve(consulta)["nombre"] or consulta   # «Genesis (Tensei Goblin…)» → «Genesis»
        if tarea.get("ficha"):
            nombre = tarea["ficha"]["nombre"]   # reentreno: la misma ficha, aunque Danbooru la llame de otro modo
        carpeta = self._abrir_carpeta(nombre)
        self._sumar_diseno(tarea, carpeta)
        self._diseno_oficial(carpeta, nombre, consulta, info.get("personaje") or "")
        actuales = imagenes(carpeta)
        # el entrenador deja solo el fan art casi igual al diseño (CCIP): se juntan más candidatas que las pedidas
        meta = min(80, round(tarea["cantidad"] * 1.5))
        if info.get("descripcion") and len(actuales) < meta:
            self._etapa(f"Descargando imágenes del diseño original de «{nombre}»…", nombre=nombre)

            def agregar(archivo, datos, texto):
                self._revisar()
                guardado = self.agregar(carpeta.name, archivo, datos)
                guardar_descripcion(carpeta / guardado, texto)
                return guardado
            try:
                hallado = search_images(consulta, meta - len(actuales), agregar,
                                        [p.name for p in actuales])
                save_outfits(carpeta, hallado.get("trajes"), hallado.get("laminas"))
            except WebImagesError:
                pass
        self._revisar()
        cantidad = len(imagenes(carpeta))
        base = info.get("descripcion") or ""
        extra = {}
        # Faltan para la meta (40 por defecto): Safebooru, Konachan, Yande.re, la web y Pinterest, etiquetadas con
        # WD. De la web pasa una de cada cuatro, así que si no alcanza se busca otra vez con las páginas siguientes y
        # otras frases (hasta tres rondas); las que ya están en la carpeta no se repiten.
        from puente.mismo_personaje import busqueda
        self._apartar_ajenas(tarea, carpeta, nombre, bool(info.get("personaje")))
        cantidad = len(imagenes(carpeta))
        for ronda in range(3):
            if alcanzan(cantidad, meta, bool(info.get("personaje"))):
                break
            self._etapa(f"Hay {cantidad} de {meta} imágenes: buscando más de «{nombre}» en otras "
                        f"fuentes{f' (ronda {ronda + 1})' if ronda else ''}…", nombre=nombre)
            try:
                nuevo = self.otras_fuentes(consulta, carpeta, meta - cantidad,
                                           info.get("personaje", "") or extra.get("etiqueta", ""),
                                           info.get("serie", ""), avisar=self._etapa, automatico=True, ronda=ronda,
                                           rasgos="" if info.get("personaje") or not ronda
                                           else busqueda((tarea.get("ficha") or {}).get("positivo")))
            except ValueError:
                if ronda == 0 and cantidad < 12:
                    raise
                break
            extra = {**nuevo, "base": extra.get("base") or nuevo.get("base"),
                     "personaje": extra.get("personaje") or nuevo.get("personaje")}
            base = base or extra.get("base") or ""
            if not info.get("descripcion") and extra.get("personaje"):
                # la web trajo al personaje general y no a la versión escrita: antes se entrenaba ese, con su nombre
                version = faltan(pedido, extra["personaje"], extra.get("serie") or "", con_parentesis=False) if not elegida else []
                if version:
                    if self.auto:
                        self._borrar_preparado(self.auto)
                    raise ValueError(self._sin_version(pedido, extra["personaje"], version))
                if not tarea.get("ficha"):   # la web a veces cree que es otro: al reentrenar manda la ficha
                    nombre = nombre_personaje(extra["personaje"])
            # al reentrenar, lo que no es de la ficha no cuenta: se sigue buscando hasta juntar imágenes suyas
            self._apartar_ajenas(tarea, carpeta, nombre, bool(info.get("personaje")))
            antes, cantidad = cantidad, len(imagenes(carpeta))
            if cantidad == antes and ronda:
                break   # la web ya no da nada nuevo
        self._capturas_oficiales(carpeta, nombre, consulta, info.get("personaje") or extra.get("personaje") or "",
                                 info.get("serie") or "")
        self._apartar_ajenas(tarea, carpeta, nombre, bool(info.get("personaje")))
        cantidad = len(imagenes(carpeta))
        if cantidad < 12 and tarea.get("ficha") and (carpeta / "otro-personaje").is_dir() and not con_diseno(carpeta):
            raise ValueError(f"No reentrené a «{nombre}»: casi todo lo que aparece en internet es de otro personaje con el mismo nombre. "
                             "Su LoRA y su ficha quedaron como estaban. Pasá imágenes suyas en «Imágenes del diseño» y pedilo otra vez.")
        if cantidad < 12:
            raise ValueError(f"Solo se encontraron {cantidad} imágenes fieles de «{nombre}» en Danbooru, Safebooru, "
                             "Konachan, Yande.re, la web y Pinterest; hacen falta 12. Si el nombre se repite en otras obras, "
                             "probá con la serie entre paréntesis, «Nombre (Serie)», o elegilo con «Por serie».")
        self._buscar_medidas(carpeta, nombre, info.get("serie") or "", info.get("personaje") or extra.get("personaje") or "")
        self._medidas_de_ficha(carpeta, tarea)
        self._filtrar_gemini(carpeta, nombre)
        cantidad = len(imagenes(carpeta))
        self._escanear(carpeta, nombre)
        self._etiquetas_gemini(carpeta, nombre)
        self._trajes_vistos(carpeta, nombre)
        negativo = aplicar_medidas(carpeta) or info.get("negativo") or ""
        self._aprender(carpeta, info.get("personaje") or extra.get("personaje"), nombre, info.get("serie") or "")
        suya = elegida or info.get("personaje") or extra.get("personaje") or ""
        serie = info.get("serie") or extra.get("serie") or ""
        self._entrenar_auto(tarea, carpeta, nombre, base or "1girl, adult, solo", negativo, cantidad,
                            ", ".join(t for t in (suya, serie) if t))
        return f"«{nombre}»: {cantidad} imágenes del diseño original, entrenamiento iniciado."

    @staticmethod
    def _carpeta_de(nombre):
        return re.sub(r"[^\w .()-]+", "", nombre).strip(" .")[:60] or "personaje"

    def _abrir_carpeta(self, nombre):
        """La carpeta del dataset, anotada en el estado con lo que ya tenía (cancelar no borra eso)."""
        carpeta = self.datasets / self._carpeta_de(nombre)
        with self.lock:
            if self.auto is not None:
                self.auto["carpeta"] = str(carpeta)
                self.auto["previas"] = [p.name for p in carpeta.iterdir()] if carpeta.is_dir() else []
        carpeta.mkdir(parents=True, exist_ok=True)
        return carpeta

    @staticmethod
    def _sin_version(pedido, etiqueta, version):
        return (f"No entrené «{pedido}»: en internet solo aparece {nombre_personaje(etiqueta)} en general, sin la versión "
                f"«{' '.join(version)}». Pasá su hoja o sus imágenes en «Imágenes del diseño» y pedila otra vez.")

    def _version(self, tarea, nombre, etiqueta, version, consulta="", serie=""):
        """Una versión que Danbooru no conoce, con la hoja o las imágenes que pasó el usuario (pedido del 19-12-2026:
        con «Hatsune Miku Candy Cookie Chocolate» entrenó a la Miku original). El diseño es solo el del usuario: lo de
        internet entra si lleva ese mismo traje (entrenador/capturas_oficiales.MismoTraje y, con Gemini, su ojo), y
        la ficha y la LoRA son propias: la del personaje general no se toca.
        Sin version es «Desde una ficha de diseño» (21-12-2026): el mismo camino para el personaje de siempre, sumando su
        arte oficial y las escenas del anime, que corrigen a la ficha donde no coinciden."""
        from puente import fuentes_extra
        from puente.refinador import chosen_tag
        nombre = chosen_tag(nombre)[0]
        if version:
            consulta, etiqueta_oficial = nombre, ""
            self._etapa(f"«{nombre}» es una versión de {nombre_personaje(etiqueta)} que Danbooru no tiene: mandan tus "
                        "imágenes del diseño.", nombre=nombre)
        else:
            consulta, etiqueta_oficial = consulta or nombre, etiqueta
            self._etapa(f"«{nombre}» se arma desde tu ficha de diseño, comparada con su arte oficial.", nombre=nombre)
        carpeta = self._abrir_carpeta(nombre)
        if not tarea.get("diseno") and tarea.get("fotos"):
            self._etapa("Uso como diseño la foto con la que identificaste al personaje.", nombre=nombre)
        self._sumar_diseno({**tarea, "diseno": tarea.get("diseno") or tarea.get("fotos")}, carpeta)
        if not con_diseno(carpeta):
            raise ValueError(self._sin_version(nombre, etiqueta, version))
        self._diseno_oficial(carpeta, nombre, consulta, etiqueta_oficial)
        try:
            filas, _usadas = fuentes_extra.image_urls(nombre, "", "", 40)
            self.paginas_diseno = list(dict.fromkeys(
                [f["url"] for f in filas if isinstance(f, dict) and f.get("url")][:120] + self.paginas_diseno))[:260]
        except (OSError, ValueError, KeyError, TypeError, HTTPException):
            pass
        self._revisar()
        self._capturas_oficiales(carpeta, nombre, consulta, etiqueta_oficial, serie)
        self._buscar_medidas(carpeta, nombre, serie, etiqueta_oficial)
        self._medidas_de_ficha(carpeta, tarea)
        self._filtrar_gemini(carpeta, nombre, True)
        self._escanear(carpeta, nombre)
        self._etiquetas_gemini(carpeta, nombre)
        self._trajes_vistos(carpeta, nombre)
        cantidad = len(imagenes(carpeta))
        if not cantidad:
            raise ValueError(f"No pude separar al personaje en tus imágenes de «{nombre}». Probá con una donde se vea de "
                             "cuerpo entero y sin texto encima.")
        self._entrenar_auto(tarea, carpeta, nombre, "1girl, adult, solo", aplicar_medidas(carpeta) or "", cantidad)
        return f"«{nombre}»: {cantidad} imágenes de tu diseño, entrenamiento iniciado."

    def _filtrar_gemini(self, carpeta, nombre, version=False):
        """Gemini revisa lo que juntó el algoritmo contra el diseño (puente/gemini_vision.filtrar); después el
        entrenador vuelve a filtrar por parecido. Apagado o si falla, queda lo del algoritmo."""
        from puente import gemini, gemini_vision
        if not gemini.ve_imagenes():
            return
        self._etapa(f"Gemini compara las imágenes de «{nombre}» con su diseño…", nombre=nombre)
        try:
            hecho = gemini_vision.filtrar(carpeta, nombre, version)
        except (gemini.GeminiError, OSError, ValueError, TypeError, AttributeError) as error:
            self._etapa(f"Filtro solo con el algoritmo: {error}", nombre=nombre)
            return
        if hecho["miradas"]:
            self._etapa(f"Gemini miró {hecho['miradas']} imágenes y apartó {hecho['apartadas']} que no son este diseño.",
                        nombre=nombre)

    def _diseno_oficial(self, carpeta, nombre, consulta, etiqueta):
        """Antes que nada, el diseño original de esta versión exacta: las imágenes que señala la wiki de Danbooru, el
        arte oficial con su autor, y las páginas oficiales (las de ese arte, las del buscador y las que halle Gemini).
        Las imágenes entran como «oficial-web-»; las de las páginas pasan después por CCIP contra ellas."""
        from puente import fuentes_extra, gemini
        self.paginas_diseno = []
        self._etapa(f"Buscando el diseño oficial de «{nombre}» en sus webs oficiales…", nombre=nombre)
        guardadas, paginas = 0, []
        try:
            filas, paginas = fuentes_extra.design_sources(etiqueta)
            for fila in filas:
                archivo = fila["id"] + Path(urlsplit(fila["url"]).path).suffix.lower()
                if (carpeta / archivo).exists():
                    continue
                self._revisar()
                try:
                    datos = urlopen(Request(fuentes_extra.web_address(fila["url"]), headers={"User-Agent": fuentes_extra.AGENT}),
                                    timeout=40).read(40_000_000)
                except (OSError, HTTPException):
                    continue
                self.agregar(carpeta.name, archivo, datos)
                guardadas += 1
            from puente.nombres import sinonimos
            nombres = sinonimos(consulta, etiqueta)
            if gemini.activo():
                try:
                    hallado = gemini.buscar(consulta.split(" [")[0])
                    paginas += [*(hallado.get("paginas") or []), *(hallado.get("fuentes") or [])]
                except gemini.GeminiError:
                    pass
            paginas += fuentes_extra.related_pages(sorted(nombres, key=str.isascii) or [nombre])
            for pagina in list(dict.fromkeys(paginas))[:14]:
                self._revisar()
                self.paginas_diseno += fuentes_extra.page_images(pagina)
            self.paginas_diseno = list(dict.fromkeys(self.paginas_diseno))[:260]
        except (OSError, ValueError, KeyError, TypeError, HTTPException):
            pass   # sin internet o con una web rara se sigue con lo que haya
        sitios = list(dict.fromkeys(urlsplit(p).hostname or "" for p in paginas))
        self._etapa(f"Diseño oficial de «{nombre}»: {guardadas} imágenes nuevas y {len(self.paginas_diseno)} por revisar"
                    + (f" de {', '.join(sitios[:4])}" if sitios else "") + ".", nombre=nombre)

    def _sitio_oficial(self, carpeta, nombre, etiqueta, serie):
        """La página oficial de la talento (puente/sitio_oficial.py, hoy hololive): su traje principal entra como
        referencia del diseño, los alternativos como imágenes fieles, cada uno con su ropa descrita, y todos quedan en
        «trajes-hoja.json» para la ficha. Si algo falla, se entrena con lo demás."""
        from puente import sitio_oficial
        try:
            if not sitio_oficial.direcciones(etiqueta, serie) or (carpeta / "trajes-hoja.json").is_file():
                return
            self._etapa(f"Buscando los trajes oficiales de «{nombre}» en su página…", nombre=nombre)
            if not sitio_oficial.bajar_trajes(carpeta, etiqueta, serie):
                return
            python, script = self.paths()[0], script_entrenador("trajes_hoja.py")
            env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
            proceso = subprocess.run([python, "-s", "-X", "utf8", "-u", str(script), "--carpeta", str(carpeta),
                                      "--herramientas", str(self.jobs.parent / "herramientas"), "--oficiales"],
                                     stdin=subprocess.DEVNULL, capture_output=True, env=env, text=True,
                                     encoding="utf-8", errors="replace", timeout=300,
                                     creationflags=en_segundo_plano())
            salida = next((l[10:] for l in proceso.stdout.splitlines() if l.startswith("RESULTADO ")), "{}")
            filas = json.loads(salida).get("oficiales") or []
            if not filas:
                return
            otros = [(f["archivo"], f["prendas"], f["etiquetas"]) for f in filas if not f["principal"] and f["prendas"]]
            lineas, _ = sitio_oficial.con_nombres(
                otros, next((f["etiquetas"] for f in filas if f["principal"]), ()))
            for fila in filas:
                archivo = ("oficial-web-principal-" if fila["principal"] else "captura-oficial-traje-") + fila["archivo"]
                if (carpeta / archivo).exists():
                    continue
                guardado = self.agregar(carpeta.name, archivo,
                                        (carpeta / sitio_oficial.CARPETA / fila["archivo"]).read_bytes())
                guardar_descripcion(carpeta / guardado, ", ".join(dict.fromkeys(["1girl", "solo", *fila["etiquetas"]])))
            if lineas:
                (carpeta / "trajes-hoja.json").write_text(json.dumps(
                    {"oficial": True, "lineas": lineas}, ensure_ascii=False, indent=1), encoding="utf-8")
                self._etapa(f"Trajes oficiales de «{nombre}»: " + " · ".join(l.split(":")[0] for l in lineas), nombre=nombre)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            pass

    def _capturas_oficiales(self, carpeta, nombre, consulta, etiqueta, serie):
        """Escenas del anime de la web oficial (historia, episodios, especiales de cada temporada): el entrenador
        (capturas_oficiales.py) recorta cada figura y guarda solo las del personaje, comparadas con CCIP contra sus
        imágenes oficiales. Son el trazo y los colores exactos del anime. Si la carpeta no tiene todavía imágenes
        oficiales del personaje, primero baja sus fichas de la web. Si algo falla, se sigue con lo que había."""
        self._sitio_oficial(Path(carpeta), nombre, etiqueta, serie)
        from puente.refinador import year_of
        python, script = self.paths()[0], script_entrenador("capturas_oficiales.py")
        if not python or not Path(python).is_file() or not script.is_file():
            return
        sitio, hallado = "", {}
        try:
            from puente.fuentes_extra import official_images, official_site, official_stills, resolve, resolve_for
            hallado = resolve_for(consulta, etiqueta, serie)
            if not hallado.get("nombres"):
                hallado = resolve(consulta)   # con la etiqueta de booru ya conocida, resolve_for a veces no da nada
            sitio = official_site(hallado.get("series") or [serie or hallado.get("serie", "")])
            # las fichas oficiales de cada temporada, siempre (el filtro de texto de la búsqueda descartaba la de
            # Horikita de pelo largo por la frase en japonés; el entrenador recorta el texto o la aparta él mismo)
            if sitio and hallado.get("nombres"):
                filas = official_images(sitio, hallado["nombres"], hallado.get("nativo", ""))
                urls = [f["url"] if isinstance(f, dict) else str(f) for f in filas]
                grandes = {u.replace("_th.", ".") for u in urls}
                for url in [u for u in urls if not ("_th." in u and u.replace("_th.", ".") in grandes)][:8]:
                    extension = Path(urlsplit(url).path).suffix.lower() or ".png"
                    archivo = "oficial-web-" + hashlib.md5(url.encode()).hexdigest()[:10] + extension
                    if (carpeta / archivo).exists():
                        continue
                    try:
                        datos = urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20).read()
                    except OSError:
                        continue
                    self.agregar(carpeta.name, archivo, datos)
            escenas = official_stills(sitio) if sitio else []
        except Exception:  # noqa: BLE001 — sin la web oficial se entrena con lo que hay
            escenas = []
        # las hojas de personaje (del usuario y las oficiales de Danbooru): de cada figura y cara del diseño original
        # sale una imagen más, con el mismo filtro de parecido que las escenas de la web oficial
        try:
            from puente.hoja_personaje import hojas_web
            hojas_web(carpeta, etiqueta)
        except Exception:  # noqa: BLE001
            pass
        hojas = [p.resolve().as_uri() for p in sorted((Path(carpeta) / "hojas").glob("*"))
                 if p.suffix.lower() in EXTENSIONES] if (Path(carpeta) / "hojas").is_dir() else []
        videos = self._video_oficial(carpeta, nombre, sitio, hallado) if not year_of(etiqueta) else []
        # un secundario casi no tiene dibujos a solas (Laila: 1 de 25): se lo recorta de los dibujos con otros
        if etiqueta and not year_of(etiqueta) and len(imagenes(carpeta)) < 30:
            try:
                from puente.fuentes_extra import danbooru_groups
                escenas = danbooru_groups(etiqueta) + list(escenas or [])
            except (OSError, ValueError):
                pass
        escenas = videos + list(escenas or [])
        escenas = hojas + list(getattr(self, "paginas_diseno", None) or []) + list(escenas or [])
        if not escenas and not con_diseno(carpeta):   # sin escenas igual se separan las vistas de la hoja del usuario
            return
        self._etapa(f"Buscando a «{nombre}» en {len(escenas)} escenas de la web oficial del anime…", nombre=nombre)
        lista = self.jobs.parent / "herramientas" / "capturas-urls.json"
        escribir_json(lista, escenas)
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        try:
            proceso = subprocess.Popen([python, "-s", "-X", "utf8", "-u", str(script), "--herramientas",
                                        str(self.jobs.parent / "herramientas"), "--carpeta", str(carpeta),
                                        "--urls", str(lista),
                                        *(["--version"] if year_of(etiqueta) else [])],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       env=env, text=True, encoding="utf-8", errors="replace",
                                       creationflags=en_segundo_plano())
        except OSError:
            return
        self.subproceso = proceso.pid
        ceder_nucleos(proceso)
        try:
            for linea in proceso.stdout:
                if self.cancelar_auto:
                    terminar(proceso.pid, 5)
                    raise Cancelado()
                if linea.startswith("ETAPA: "):
                    self._etapa(linea[7:].strip(), nombre=nombre)
            proceso.wait()
        finally:
            self.subproceso = 0
            shutil.rmtree(self._carpeta_videos(), ignore_errors=True)

    def _carpeta_videos(self):
        return self.jobs.parent / "herramientas" / "video-oficial"

    def _video_oficial(self, carpeta, nombre, sitio, hallado):
        """Fotogramas del video oficial del personaje y de los avances de cada episodio, para el que tiene pocas imágenes: un secundario casi no sale en
        las escenas de la web ni tiene dibujos a solas (Laila juntaba 6 de las 12 que hacen falta), pero su anime suele
        tener un video de presentación suyo. Pasan por el mismo filtro de parecido y de traje que las escenas."""
        if not sitio or not hallado.get("nativo") or len(imagenes(carpeta)) >= 30:
            return []
        from puente.fuentes_extra import episode_videos, official_videos
        destino, salida = self._carpeta_videos(), []
        shutil.rmtree(destino, ignore_errors=True)
        try:
            enlaces = official_videos(sitio, hallado.get("nombres") or [], hallado["nativo"])
            enlaces = list(dict.fromkeys(enlaces + episode_videos(sitio)))
        except (OSError, ValueError):
            return []
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        for i, enlace in enumerate(enlaces):
            parte = destino / f"web-{i}"
            destino.mkdir(parents=True, exist_ok=True)
            self._etapa(f"Mirando los videos oficiales del anime de «{nombre}»… {i + 1} de {len(enlaces)}", nombre=nombre)
            try:
                proceso = subprocess.Popen([self.paths()[0], "-s", "-X", "utf8", "-u",
                                            str(script_entrenador("video_dataset.py")), "--url", enlace,
                                            "--salida", str(parte), "--herramientas",
                                            str(self.jobs.parent / "herramientas"), "--crudo"],
                                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                           env=env, text=True, encoding="utf-8", errors="replace",
                                           creationflags=en_segundo_plano())
            except OSError:
                break
            self.subproceso = proceso.pid
            ceder_nucleos(proceso)
            try:
                for linea in proceso.stdout:
                    if self.cancelar_auto:
                        terminar(proceso.pid, 5)
                        raise Cancelado()
                proceso.wait()
            finally:
                self.subproceso = 0
            if parte.is_dir():
                salida += [p.resolve().as_uri() for p in sorted(parte.iterdir()) if p.suffix.lower() in EXTENSIONES]
        return salida

    def _medidas_de_ficha(self, carpeta, tarea):
        """En un reentreno, las medidas que el usuario escribió en las notas de la ficha («Medidas oficiales (dadas por
        el usuario…): 155 cm, 80-56-84») mandan sobre las de la web en «medidas.json». Alina Clover (22-12-2026): sus
        medidas estaban en la ficha y el entrenador solo encontró la altura."""
        ident = str((tarea.get("ficha") or {}).get("id") or "")
        if not ident:
            return
        fichas = leer_json(self.jobs.parent / "personajes.json") or []
        entry = next((f for f in fichas if isinstance(f, dict) and f.get("id") == ident), None)
        medidas = combinar(dict(medidas_de_notas((entry or {}).get("notas") or ""), fuente="ficha (el usuario)"),
                           (entry or {}).get("medidas"))
        if not medidas:
            return
        destino = Path(carpeta) / "medidas.json"
        previas = leer_json(destino) if destino.is_file() else {}
        previas = previas if isinstance(previas, dict) else {}
        juntas = combinar(medidas, previas)
        if juntas != previas:
            escribir_json(destino, juntas)
            self._etapa("Medidas de la ficha: " + ", ".join(f"{k} {v}" for k, v in medidas.items()) + ".")

    def _apartar_ajenas(self, tarea, carpeta, nombre, segura=False):
        """Al reentrenar manda la ficha que ya existe: lo juntado que la contradice es de otro que se llama igual y se aparta
        (queda en «otro-personaje», no se borra). Si con el resto no alcanza, no se entrena."""
        from puente.mismo_personaje import ajenas
        ficha = str((tarea.get("ficha") or {}).get("positivo") or "")
        if not ficha:
            return
        textos = {}
        for imagen in imagenes(carpeta):
            archivo = imagen.with_suffix(".txt")
            if not imagen.name.lower().startswith("referencia-") and archivo.is_file():   # las del usuario mandan
                textos[imagen.name] = archivo.read_text(encoding="utf-8-sig", errors="replace")
        otras = ajenas(ficha, textos, segura)
        if not otras:
            return
        aparte = Path(carpeta) / "otro-personaje"
        aparte.mkdir(exist_ok=True)
        for nombre_imagen in otras:
            for archivo in (Path(carpeta) / nombre_imagen, (Path(carpeta) / nombre_imagen).with_suffix(".txt")):
                if archivo.is_file():
                    archivo.replace(aparte / archivo.name)
        self._etapa(f"Aparté {len(otras)} imágenes que no son de la ficha «{nombre}»; quedan {len(imagenes(carpeta))}.", nombre=nombre)

    def _buscar_medidas(self, carpeta, nombre, serie, etiqueta):
        """Busca por nombre y serie al entrenar y reentrenar. Conserva datos manuales por campo."""
        from puente.medidas_web import ampliar, priorizar
        destino, de_perfil = Path(carpeta) / "medidas.json", Path(carpeta) / "perfil.json"
        self._leer_hojas(carpeta, nombre, etiqueta)
        previo = leer_json(de_perfil) if de_perfil.is_file() else None
        previo = previo if isinstance(previo, dict) else {}
        locales = leer_json(destino) if destino.is_file() else {}
        guardadas = priorizar(locales, previo.get("medidas"))
        self._etapa(f"Buscando medidas de «{nombre}» en perfiles oficiales, bases de personajes y referencias web…",
                    nombre=nombre)
        hallado = {}
        if not (previo.get("personalidad") and previo.get("rutina") and campos <= guardadas.keys()
                and not guardadas.get("estimadas")):
            try:
                from puente.perfil_web import perfil
                hallado = perfil(nombre, serie, etiqueta) or {}
                if not hallado.get("fuentes") or hallado.get("frenado") and not (hallado.get("personalidad") and hallado.get("rutina")):
                    # AniList y las wikis frenan un rato a quien pregunta seguido, y la ficha quedaba sin carácter ni rutina
                    # sin que nadie se enterara
                    time.sleep(ESPERA_PERFIL * (3 if hallado.get("frenado") else 1))
                    otra = perfil(nombre, serie, etiqueta) or {}
                    hallado = {**hallado, **{k: v for k, v in otra.items() if v}}
            except Exception:
                pass  # la búsqueda adicional y el catálogo funcionan aun si falla el proveedor de perfiles
            hallado = self._ficha_con_gemini(hallado, nombre, serie)
        hallado["medidas"] = ampliar(nombre, serie, guardadas, hallado.get("medidas"), hallado.get("nativo"))
        from puente.perfil_web import completar_linea
        for campo in ("personalidad", "rutina"):   # lo que ya se sabía queda; de lo nuevo, solo lo que faltaba
            if previo.get(campo):
                hallado[campo] = completar_linea(previo[campo], hallado.get(campo) or "") if hallado.get(campo) \
                    else previo[campo]
        hallado["fuentes"] = hallado.get("fuentes") or previo.get("fuentes") or ""
        medidas = hallado.get("medidas") or {}
        escribir_json(de_perfil, {k: hallado.get(k) or "" for k in ("personalidad", "rutina", "fuentes", "medidas")}
                      | {k: hallado.get(k) or previo.get(k) for k in ("oficial", "detalles", "trajes_anime", "serie_completa")
                         if hallado.get(k) or previo.get(k)})
        if hallado.get("personalidad") or hallado.get("rutina"):
            self._etapa(f"Perfil de «{nombre}»: " + " · ".join(
                x for x in (hallado.get("personalidad"), hallado.get("rutina")) if x), nombre=nombre)
        faltan = [t for t, k in (("su personalidad", "personalidad"), ("su rutina", "rutina")) if not hallado.get(k)]
        if faltan:
            self._etapa(f"De «{nombre}» no hay publicado {' ni '.join(faltan)}: se puede escribir en las notas de su ficha.", nombre=nombre)
        if medidas and medidas != locales:
            escribir_json(destino, medidas)
            self._etapa(f"Medidas de «{nombre}»: " + ", ".join(f"{k} {v}" for k, v in medidas.items() if k != "fuente")
                        + f" ({medidas.get('fuente', '')}).", nombre=nombre)

    def _ficha_con_gemini(self, hallado, nombre, serie):
        """Gemini busca la serie, su web oficial y los datos que falten (puente/ficha_gemini.py). El entrenador ya buscó
        solo: apagado, sin cupo o si falla, sigue con lo suyo."""
        from puente import ficha_gemini, gemini
        if not (gemini.activo() and gemini.responde()):
            return hallado
        self._etapa(f"Gemini ayuda a buscar la web oficial, las medidas y los detalles de «{nombre}»…", nombre=nombre)
        try:
            hallado = ficha_gemini.completar(hallado, nombre, serie)
            cuenta = hallado.pop("gemini", None)
            if cuenta:
                self._etapa(f"Gemini dio {cuenta['dichos']} datos de «{nombre}»: {cuenta['confirmados']} figuran en la web oficial o la "
                            "wiki y se usan; el resto se descarta.", nombre=nombre)
            return hallado
        except Exception as error:  # noqa: BLE001 — es una ayuda: nunca frena la preparación
            self._etapa(f"Los datos de «{nombre}» siguen sin Gemini: {error}", nombre=nombre)
            return hallado

    def _leer_hojas(self, carpeta, nombre, etiqueta=""):
        """Las hojas de personaje del dataset («hojas/»; una imagen «hoja*» suelta en el dataset se pasa ahí para
        que no se entrene) se leen con el OCR de Windows y arman «ficha-usuario.json» (puente/hoja_personaje.py),
        que manda en la ficha. Una ficha escrita a mano no se pisa."""
        carpeta = Path(carpeta)
        sueltas = [p for p in imagenes(carpeta) if p.stem.lower().startswith(("hoja", "ficha", "character_sheet",
                                                                              "character-sheet", "reference_sheet"))]
        if sueltas:
            (carpeta / "hojas").mkdir(exist_ok=True)
            for hoja in sueltas:
                try:
                    hoja.replace(carpeta / "hojas" / hoja.name)
                    hoja.with_suffix(".txt").unlink(missing_ok=True)
                except OSError:
                    pass
        if etiqueta:
            self._etapa(f"Buscando hojas de personaje de «{nombre}» en la web…", nombre=nombre)
            try:
                from puente.hoja_personaje import hojas_web
                halladas = hojas_web(carpeta, etiqueta)
                if halladas:
                    self._etapa(f"Hojas de «{nombre}» en la web: {len(halladas)}.", nombre=nombre)
            except Exception:  # noqa: BLE001 — sin hojas de la web se sigue con las que haya
                pass
        if not (carpeta / "hojas").is_dir() or not any(p.suffix.lower() in EXTENSIONES
                                                        for p in (carpeta / "hojas").iterdir()):
            return
        self._etapa(f"Leyendo las hojas de personaje de «{nombre}»…", nombre=nombre)
        try:
            from puente.hoja_personaje import leer_hojas
            ficha = leer_hojas(carpeta)
        except Exception:  # noqa: BLE001 — sin la hoja se entrena con lo que había
            return
        if ficha:
            self._etapa(f"Hoja de «{nombre}»: " + " · ".join(x for x in (ficha.get("positivo"), ficha.get("ropa")) if x),
                        nombre=nombre)
        from puente import gemini, gemini_vision
        if gemini.ve_imagenes():   # Gemini lee la hoja entera; el OCR queda de respaldo
            try:
                leida = gemini_vision.leer_hoja(carpeta, nombre)
                if leida:
                    self._etapa("Gemini leyó la hoja: " + ", ".join(leida["rasgos"] + leida["ropa"]), nombre=nombre)
            except (gemini.GeminiError, OSError, ValueError, TypeError, AttributeError) as error:
                self._etapa(f"La hoja queda como la leyó el OCR: {error}", nombre=nombre)
        self._trajes_de_hojas(carpeta, nombre)

    def completar_colores(self, library):
        """Fichas sin color de pelo o de ojos: se leen de su retrato (entrenador/colores_retrato.py, etiquetador
        WD en el Python del motor) y se suman con puente/mejorar_fichas. Una vez por ficha, en segundo plano."""
        from puente import mejorar_fichas
        lista = mejorar_fichas.sin_colores(library)
        python, script = self.paths()[0], script_entrenador("colores_retrato.py")
        if not lista or not python or not Path(python).is_file() or not script.is_file():
            return {}
        archivo = self.jobs.parent / "colores_retrato.tmp.json"
        archivo.write_text(json.dumps(lista, ensure_ascii=False), encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        try:
            proceso = subprocess.run([python, "-s", "-X", "utf8", "-u", str(script), "--lista", str(archivo),
                                      "--herramientas", str(self.jobs.parent / "herramientas")],
                                     stdin=subprocess.DEVNULL, capture_output=True, env=env, text=True,
                                     encoding="utf-8", errors="replace", timeout=900,
                                     creationflags=en_segundo_plano())
        except (OSError, subprocess.TimeoutExpired):
            return {}
        finally:
            archivo.unlink(missing_ok=True)
        for linea in proceso.stdout.splitlines():
            if linea.startswith("RESULTADO "):
                try:
                    colores = json.loads(linea[10:])
                except ValueError:
                    return {}
                if "error" in colores:
                    return {}
                return mejorar_fichas.mejorar_biblioteca(library, colores)
        return {}

    def _trajes_de_hojas(self, carpeta, nombre):
        """Los trajes alternativos de la hoja: el OCR ubica cada imagen de la sección «Trajes alternativos»
        (puente/hoja_personaje.guardar_trajes_hoja) y entrenador/trajes_hoja.py, con el Python del motor, la etiqueta
        con WD. Quedan en «trajes-hoja.json» y mandan sobre los trajes del dataset al asignar la ficha."""
        try:
            from puente.hoja_personaje import guardar_trajes_hoja
            datos = guardar_trajes_hoja(carpeta)
        except Exception:  # noqa: BLE001 — sin trajes de la hoja quedan los del dataset
            return
        python, script = self.paths()[0], script_entrenador("trajes_hoja.py")
        if not datos.get("trajes") or datos.get("lineas") or not python or not Path(python).is_file() \
                or not script.is_file():
            return
        self._etapa(f"Leyendo los trajes alternativos de la hoja de «{nombre}»…", nombre=nombre)
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        try:
            proceso = subprocess.run([python, "-s", "-X", "utf8", "-u", str(script), "--carpeta", str(carpeta),
                                      "--herramientas", str(self.jobs.parent / "herramientas")],
                                     stdin=subprocess.DEVNULL, capture_output=True, env=env, text=True,
                                     encoding="utf-8", errors="replace", timeout=600,
                                     creationflags=en_segundo_plano())
        except (OSError, subprocess.TimeoutExpired):
            return
        for linea in proceso.stdout.splitlines():
            if linea.startswith("RESULTADO "):
                try:
                    trajes = json.loads(linea[10:]).get("trajes") or []
                except ValueError:
                    trajes = []
                if trajes:
                    self._etapa(f"Trajes de la hoja de «{nombre}»: " + " · ".join(t.split(":")[0] for t in trajes),
                                nombre=nombre)

    def _escanear(self, carpeta, nombre):
        """Escaneo a fondo (WD + Camie, la imagen entera y las caras) de cada imagen del dataset: suma a su .txt lo
        que ve y la descripción no tenía. Así el entrenador arma sus propias etiquetas desde las imágenes, sobre
        todo de las del diseño original (las «oficial-», que pesan ×3). Si falla, se entrena con lo que había."""
        python, script = self.paths()[0], script_entrenador("identificar_imagen.py")
        if not python or not Path(python).is_file() or not script.is_file():
            return
        self._etapa(f"Escaneando a fondo las imágenes de «{nombre}» para armar sus etiquetas…", nombre=nombre)
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        try:
            proceso = subprocess.Popen([python, "-s", "-X", "utf8", "-u", str(script), "--herramientas",
                                        str(self.jobs.parent / "herramientas"), "--carpeta", str(carpeta)],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       env=env, text=True, encoding="utf-8", errors="replace",
                                       creationflags=en_segundo_plano())
        except OSError:
            return
        self.subproceso = proceso.pid
        ceder_nucleos(proceso)
        try:
            for linea in proceso.stdout:
                if self.cancelar_auto:
                    terminar(proceso.pid, 5)
                    raise Cancelado()
                if linea.startswith("ETAPA: "):
                    self._etapa(linea[7:].strip(), nombre=nombre)
            proceso.wait()
        finally:
            self.subproceso = 0

    def _trajes_vistos(self, carpeta, nombre):
        """Los trajes alternativos que ya se ven en las imágenes bajadas, a la lista de trajes de la ficha."""
        try:
            from puente.imagenes_web import outfits_in_dataset, save_outfits
            trajes = outfits_in_dataset(carpeta)
            if trajes:
                save_outfits(carpeta, trajes)
                self._etapa(f"Otros trajes de «{nombre}»: " + " · ".join(t.split(":")[0] for t in trajes) + ".", nombre=nombre)
        except (OSError, ValueError):
            pass   # la ficha queda con los que halló Danbooru
        from puente import gemini, gemini_vision
        if not gemini.ve_imagenes():
            return
        try:
            corregidos = gemini_vision.revisar_alternativos(carpeta, nombre)
        except (gemini.GeminiError, OSError, ValueError, TypeError, AttributeError) as error:
            self._etapa(f"Trajes alternativos sin la ayuda de Gemini: {error}", nombre=nombre)
            return
        if corregidos:
            self._etapa(f"Gemini completó los trajes alternativos de «{nombre}»: {', '.join(corregidos)}.", nombre=nombre)

    def _etiquetas_gemini(self, carpeta, nombre):
        """Gemini mira las imágenes del diseño original y completa sus etiquetas (puente/gemini_vision). De ahí salen
        la ropa y los rasgos de la ficha. Sin clave, apagado o si falla, quedan las del escaneo local."""
        from puente import gemini, gemini_vision
        if not gemini.ve_imagenes():
            return
        self._etapa(f"Gemini mira el diseño de «{nombre}» para afinar sus etiquetas…", nombre=nombre)
        try:
            hecho = gemini_vision.etiquetar(carpeta, nombre)
        except (gemini.GeminiError, OSError, ValueError, TypeError, AttributeError) as error:
            self._etapa(f"Etiquetas sin la ayuda de Gemini: {error}", nombre=nombre)
            return
        if hecho["imagenes"]:
            self._etapa(f"Gemini revisó {hecho['imagenes']} imágenes del diseño: sumó {len(hecho['sumadas'])} etiquetas"
                        + (f" ({', '.join(hecho['sumadas'][:8])})" if hecho["sumadas"] else "")
                        + (f" y sacó {', '.join(hecho['sacadas'][:5])}" if hecho["sacadas"] else "") + ".", nombre=nombre)
        try:
            traje = gemini_vision.revisar_traje(carpeta, nombre)
        except (gemini.GeminiError, OSError, ValueError, TypeError, AttributeError):
            return   # el entrenador igual controla el calzado y los moños por su cuenta
        if traje["sumadas"] or traje["sacadas"]:
            self._etapa("Traje revisado contra el arte oficial: " + "; ".join(
                f"{que} {', '.join(traje[campo][:6])}" for que, campo in (("sumó", "sumadas"), ("sacó", "sacadas"))
                if traje[campo]) + ".", nombre=nombre)

    def _aprender(self, carpeta, etiqueta, nombre, serie):
        """Cada dataset armado le enseña al identificador cómo se ve ese personaje (galería «aprendidos» de
        entrenador/galeria_ccip.py): la próxima imagen suya se reconoce aunque los etiquetadores no lo conozcan.
        En segundo plano y con prioridad baja; si falla, el entrenamiento sigue igual."""
        etiqueta = str(etiqueta or "").strip().replace(" ", "_")
        python, script = self.paths()[0], script_entrenador("galeria_ccip.py")
        if not etiqueta or not python or not Path(python).is_file() or not script.is_file():
            return
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        try:
            subprocess.Popen([python, "-s", "-X", "utf8", "-u", str(script), "--herramientas",
                              str(self.jobs.parent / "herramientas"), "--aprender", str(carpeta),
                              "--etiqueta", etiqueta, "--nombre", nombre, "--serie", serie],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env,
                             creationflags=(subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
                             if os.name == "nt" else 0)
        except OSError:
            pass

    def otras_fuentes(self, consulta, carpeta, cantidad, personaje="", serie="", avisar=None, automatico=False,
                      ronda=0, rasgos=""):
        """Suma a la carpeta imágenes de Safebooru, Konachan, Yande.re, la web (Bing) y Pinterest, etiquetadas y
        filtradas por el etiquetador WD (entrenador/imagenes_dataset.py, con el Python del motor).

        personaje/serie: lo que encontró Danbooru, si encontró algo. Devuelve {'cantidad', 'archivos',
        'personaje', 'fuentes', 'base'}."""
        from puente import fuentes_extra
        avisar = avisar or (lambda texto: None)
        carpeta = Path(carpeta)
        if not personaje:
            hallado = fuentes_extra.booru_tag(consulta)
            personaje = hallado[0] if hallado else ""
        resuelto = fuentes_extra.resolve_for(consulta, personaje, serie)
        serie = serie or resuelto["serie"]
        avisar(f"Buscando «{consulta}» en Safebooru, Konachan, Yande.re, la web y Pinterest…")
        urls, usadas = fuentes_extra.image_urls(consulta, personaje, serie, max(10, cantidad), ronda, **({"rasgos": rasgos} if rasgos else {}))
        if not urls:
            raise ValueError(f"No encontré imágenes de «{consulta}» en ninguna fuente (o no hay conexión a internet). "
                             "Probá con la serie entre paréntesis, «Nombre (Serie)», o elegilo con «Por serie».")
        python = self.paths()[0]
        if not python or not Path(python).is_file():
            raise ValueError("Para buscar en otras fuentes hace falta el motor instalado (el etiquetador corre ahí).")
        pedido = self.jobs / f"pedido-imagenes-{uuid.uuid4().hex[:8]}.json"
        self.jobs.mkdir(parents=True, exist_ok=True)
        pedido.write_text(json.dumps({"urls": urls, "personaje": personaje,
                                      "consulta": (resuelto["nombres"] or [resuelto["nombre"]])[0],
                                      "referencias": [resuelto["imagen"]] if resuelto["imagen"] else [],
                                      "cantidad": cantidad, "existentes": [p.name for p in [*imagenes(carpeta), *(
                                          imagenes(carpeta / "otro-personaje") if (carpeta / "otro-personaje").is_dir() else ())]]},
                                     ensure_ascii=False), encoding="utf-8")
        args = [python, "-s", "-X", "utf8", "-u", str(script_entrenador("imagenes_dataset.py")),
                "--pedido", str(pedido), "--salida", str(carpeta),
                "--herramientas", str(self.jobs.parent / "herramientas")]
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        resultado, registro = None, []
        try:
            proceso = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, env=env, text=True, encoding="utf-8",
                                       errors="replace",
                                       creationflags=en_segundo_plano())
            self.subproceso = proceso.pid
            ceder_nucleos(proceso)
            etapa = ""
            for linea in proceso.stdout:
                linea = linea.strip()
                if automatico and self.cancelar_auto:
                    terminar(proceso.pid, 5)
                    raise Cancelado()
                if linea.startswith("ETAPA: "):
                    etapa = linea[7:]
                    avisar(etapa)
                elif linea.startswith("AVANCE "):
                    try:
                        avisar(f"{etapa} ({int(json.loads(linea[7:])['pct'])}%)")
                    except (ValueError, KeyError, TypeError):
                        pass
                elif linea.startswith("RESULTADO "):
                    resultado = json.loads(linea[10:])
                elif linea and not linea.startswith("DETALLE: "):
                    registro = (registro + [linea])[-6:]
            proceso.wait()
        except OSError as error:
            raise ValueError(f"No se pudo abrir el etiquetador. {error}") from None
        finally:
            self.subproceso = 0
            pedido.unlink(missing_ok=True)
        if not resultado or not resultado.get("ok"):
            motivo = (resultado or {}).get("error") or " ".join(registro[-2:]) or "falló el etiquetado"
            raise ValueError(f"Otras fuentes: {motivo}")
        nombres = {"safebooru": "Safebooru", "konachan": "Konachan", "yandere": "Yande.re", "web": "Web (Bing)",
                   "pinterest": "Pinterest", "oficial": "Web oficial de la obra"}
        resultado["fuentes"] = [f"{nombres.get(f, f)}: {n} imagen{'' if n == 1 else 'es'}" for f, n in resultado.get("fuentes", {}).items()]
        resultado["consultadas"] = usadas
        resultado["etiqueta"] = personaje
        return resultado

    def _desde_video(self, tarea):
        """Del video al dataset (entrenador/video_dataset.py, con el Python del motor) y de ahí al entrenamiento,
        igual que el automático por nombre."""
        self.asegurar_modelo(tarea.get("destino"))
        pedido = tarea["consulta"] if not tarea["consulta"].startswith("Video ") else ""
        provisorio = self.datasets / f"_video-{uuid.uuid4().hex[:8]}"
        python = self.paths()[0]
        args = [python, "-s", "-X", "utf8", "-u", str(script_entrenador("video_dataset.py")),
                "--url", tarea["video"], "--salida", str(provisorio),
                "--herramientas", str(self.jobs.parent / "herramientas"), "--personaje", pedido,
                "--cantidad", str(CANTIDAD_VIDEO)]
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        self._etapa("Preparando el video…")
        self._video("Abriendo el analizador de video…")
        resultado, registro = None, []
        try:
            proceso = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, env=env, text=True, encoding="utf-8",
                                       errors="replace",
                                       creationflags=en_segundo_plano())
        except OSError as error:
            raise ValueError(f"No se pudo abrir el video. {error}") from None
        self.subproceso = proceso.pid
        ceder_nucleos(proceso)
        try:
            for linea in proceso.stdout:
                linea = linea.strip()
                if self.cancelar_auto:
                    terminar(proceso.pid, 5)
                    raise Cancelado()
                if linea.startswith("ETAPA: "):
                    self._etapa(linea[7:])
                elif linea.startswith("AVANCE "):
                    try:
                        datos = json.loads(linea[7:])
                        self._video(fase=int(datos["fase"]), pct=float(datos["pct"]), restante=datos.get("restante"))
                    except (ValueError, KeyError, TypeError):
                        pass
                elif linea.startswith("DETALLE: "):
                    self._video(linea[9:])
                elif linea.startswith("RESULTADO "):
                    resultado = json.loads(linea[10:])
                elif linea:
                    registro = (registro + [linea])[-6:]
            proceso.wait()
            if not resultado or not resultado.get("ok"):
                motivo = (resultado or {}).get("error") or " ".join(registro[-2:]) or "falló la preparación"
                raise ValueError(f"Video: {motivo}")
            # Sin nombre escrito, el personaje que reconoció el etiquetador con «(video)»: así no pisa la LoRA ni
            # la ficha que ya tenga ese personaje con su traje de siempre.
            if pedido:
                from puente.refinador import chosen_tag
                nombre = chosen_tag(pedido)[0]   # sin la etiqueta elegida entre corchetes
            elif resultado.get("personaje"):
                nombre = nombre_personaje(resultado["personaje"]) + " (video)"
            else:
                nombre = (resultado.get("titulo") or "Personaje del video")[:60]
            self._etapa(f"{resultado.get('cantidad')} fotogramas de «{nombre}» listos.", nombre=nombre)
            self._video(f"✓ Dataset de «{nombre}» listo: {resultado.get('cantidad')} fotogramas.",
                        fase=6, pct=0, restante=None)
            carpeta = self.datasets / ((re.sub(r"[^\w .()-]+", "", nombre).strip(" .")[:60] or "personaje")
                                       + ("" if nombre.endswith("(video)") else " (video)"))
            if carpeta.exists():
                shutil.rmtree(carpeta)
            provisorio.rename(carpeta)
            self._sumar_diseno(tarea, carpeta)
        finally:
            self.subproceso = 0
            if provisorio.exists():
                shutil.rmtree(provisorio, ignore_errors=True)
        base, negativo = resultado.get("base") or "1girl, solo", ""
        consulta = pedido or str(resultado.get("personaje") or "").strip()
        if consulta:
            try:
                base, negativo = self._sumar_oficial(carpeta, consulta, nombre, len(imagenes(carpeta)), base)
            except Cancelado:
                raise
            except Exception as error:  # noqa: BLE001 — sin lo oficial se entrena solo con el video
                self._video(f"No se pudo sumar lo oficial ({error}): se entrena solo con el video.")
        cantidad = len(imagenes(carpeta))
        self._video(f"Carpeta del dataset: {carpeta.name} (se puede revisar y corregir en «Dataset»).")
        self._entrenar_auto(tarea, carpeta, nombre, base, negativo, cantidad)
        self._video("✓ Entrenamiento iniciado: el avance sigue en esta misma barra.")
        return f"«{nombre}»: {cantidad} fotogramas del video, entrenamiento iniciado."

    def _gemini(self, consulta):
        """Con clave de Gemini: busca en Google al personaje antes de bajar nada y deja a la vista qué aportó. Los
        nombres, búsquedas y páginas los usan después las otras fuentes (puente/fuentes_extra)."""
        from puente import gemini
        from puente.refinador import chosen_tag
        if not gemini.activo():
            return
        self._etapa(f"Gemini busca en internet a «{chosen_tag(consulta)[0]}»…")
        try:
            hallado = gemini.buscar(chosen_tag(consulta)[0])
        except gemini.GeminiError as error:
            self._etapa(f"Sin la ayuda de Gemini: {error}")
            return
        self._etapa(f"Gemini aportó {len(hallado['nombres'])} nombres, {len(hallado['busquedas'])} búsquedas y "
                    f"{len(hallado['paginas']) or len(hallado['fuentes'])} páginas.")

    def _sumar_oficial(self, carpeta, consulta, nombre, fotogramas, base):
        """El video y lo oficial juntos (pedido del 18-12-2026: «que compare con las fichas oficiales, que trabaje
        con las dos cosas, y con imágenes oficiales de internet, Pinterest o cualquier fuente»). Al dataset del video
        se suman las imágenes del diseño original (Danbooru: arte oficial y fan art fiel), la web oficial de la obra
        y las otras fuentes (Pinterest, la web…), los trajes oficiales, las medidas, la personalidad y el escaneo a
        fondo, igual que en el automático por nombre. A lo sumo la mitad de los fotogramas, para que mande el
        video; el entrenador deja del fan art solo lo casi igual (CCIP contra el video y lo oficial) y recorta a
        la figura del personaje las imágenes con otra persona. Devuelve (base, negativo del cuerpo)."""
        from puente.imagenes_web import WebImagesError, base_description, save_outfits, search_images
        self._gemini(consulta)
        self._video(f"Sumando lo oficial de «{consulta}»: ficha, arte oficial, trajes y medidas…")
        try:
            info = base_description(consulta)
        except WebImagesError:
            info = {}
        etiqueta = info.get("personaje") or (consulta.replace(" ", "_") if "_" in consulta else "")
        serie = info.get("serie") or ""
        meta = max(8, fotogramas // 2)
        antes = len(imagenes(carpeta))

        def agregar(archivo, datos, texto):
            self._revisar()
            guardado = self.agregar(carpeta.name, archivo, datos)
            guardar_descripcion(carpeta / guardado, texto)
            return guardado
        if info.get("descripcion"):
            try:
                hallado = search_images(consulta, meta, agregar, [p.name for p in imagenes(carpeta)])
                save_outfits(carpeta, hallado.get("trajes"), hallado.get("laminas"))
            except WebImagesError:
                pass
        sumadas = len(imagenes(carpeta)) - antes
        if sumadas < meta:
            try:
                self.otras_fuentes(consulta, carpeta, meta - sumadas, etiqueta, serie, avisar=self._etapa,
                                   automatico=True)
            except ValueError:
                pass
        self._capturas_oficiales(carpeta, nombre, consulta, etiqueta, serie)
        self._video(f"✓ {len(imagenes(carpeta)) - antes} imágenes oficiales y fieles sumadas a los fotogramas.")
        self._buscar_medidas(carpeta, nombre, serie, etiqueta)
        self._escanear(carpeta, nombre)
        self._etiquetas_gemini(carpeta, nombre)
        self._trajes_vistos(carpeta, nombre)
        negativo = aplicar_medidas(carpeta) or info.get("negativo") or ""
        self._aprender(carpeta, etiqueta, nombre, serie)
        return (base if base.strip() not in ("", "1girl, solo") else info.get("descripcion") or base), negativo

    def _entrenar_auto(self, tarea, carpeta, nombre, base, negativo, cantidad, etiqueta=""):
        """Espera la GPU, respalda la LoRA anterior y entrena con la ficha automática del personaje."""
        # La GPU: espera a que termine el entrenamiento o la generación en curso y a que se asigne su ficha.
        desde = time.time()
        while True:
            job = self.trabajo()
            info_job = leer_json(job / "trabajo.json") if job else None
            resultado = leer_json(job / "resultado.json") if job else None
            pendiente = bool(info_job and resultado and resultado.get("ok") and not info_job.get("procesado")
                             and time.time() - desde < 120)
            if self.corriendo():
                self._etapa(f"{cantidad} imágenes listas · en cola hasta que termine el entrenamiento en curso…")
            elif self.busy():
                self._etapa(f"{cantidad} imágenes listas · en cola hasta que termine la generación en curso…")
            elif pendiente:
                self._etapa("Guardando la ficha del entrenamiento anterior…")
            else:
                break
            for _ in range(8):
                self._revisar()   # cancelado (o pausado) mientras espera la GPU
                time.sleep(0.5)
        # quién es en Danbooru: la etiqueta elegida o hallada al buscarlo (nunca otra vez por el nombre solo)
        etiqueta = etiqueta or str((tarea.get("ficha") or {}).get("identidad") or "")
        anterior = ("", 0.0)
        principal = self.carpeta_loras() / nombre_archivo(nombre)
        for archivo in (principal, principal.with_name(principal.stem + SUFIJO_WAI + principal.suffix)):
            if not archivo.exists():
                continue
            respaldo = self.jobs / "respaldos"
            respaldo.mkdir(parents=True, exist_ok=True)
            copia = respaldo / f"{archivo.stem}-{time.strftime('%Y%m%d-%H%M%S')}{archivo.suffix}"
            shutil.copy2(archivo, copia)
            if archivo == principal and not tarea.get("diseno"):   # con un diseño nuevo del usuario, la nueva manda
                anterior = (str(copia), self._fuerza_en_ficha(archivo.name))
        if self.destino(tarea.get("destino")) == "anima":
            identidad = ""
        elif etiqueta:
            from puente import danbooru
            identidad = ", ".join(danbooru.to_prompt(t).replace("\\", "") for t in danbooru.split(etiqueta))
        else:
            identidad = self._identidad(nombre)
        self._etapa(f"Entrenando «{nombre}»…")
        while True:
            self._revisar()   # en pausa espera acá, sin el lock
            with self.lock:
                if self.pausa:   # pausado justo antes de arrancar: vuelve a esperar
                    continue
                self._revisar(esperar=False)   # cancelado justo antes de arrancar: no entrena
                ficha = tarea.get("ficha") or {}
                self.iniciar({"carpeta": str(carpeta), "nombre": nombre, "base": base,
                              "disparador": ficha.get("disparador"), "reemplaza": ficha.get("archivo"),
                              "gemini": tarea.get("gemini"), "destino": tarea.get("destino"), "identidad": identidad,
                              "etiqueta": etiqueta, "preparado": True,
                              "retrato_ficha": "" if etiqueta else ficha.get("retrato") or "",
                              "anterior": anterior[0] if anterior[1] else "", "fuerza_anterior": anterior[1],
                              "ficha": ficha.get("id") or "auto:" + nombre, "negativo": negativo, "resolucion": RESOLUCION_AUTO,
                              "reemplazar": True, "origen": tarea["origen"], "retrato": tarea.get("retrato") or "",
                              "retrato_nuevo": bool(tarea.get("retrato_nuevo"))})
                self.tarea = None   # ya es un entrenamiento: si el programa se cierra ahora, no se vuelve a pedir
                self._guardar_cola()
                break

    def _fuerza_en_ficha(self, archivo):
        """La fuerza con que una ficha usa esa LoRA, o 0 si ninguna la usa."""
        for entry in leer_json(self.jobs.parent / "personajes.json") or []:
            for lora in (entry.get("loras") or []) if isinstance(entry, dict) else []:
                if lora.get("nombre") == archivo:
                    return float(lora.get("fuerza") or 0)
        return 0.0

    # Sin ayuda de nadie: lo que se corta se retoma y, de noche, las LoRA viejas se renuevan ------------
    APAGONES = 5
    DEFINITIVOS = ("Detenido por el usuario", "hacen falta al menos", "no es Anima", "no es SDXL")

    def reintentar_cortado(self):
        """Un entrenamiento que falló o se cortó arranca otra vez solo. Por un error, una vez y en el día; si lo cortó un
        apagado o reinicio de la PC no es culpa del entrenamiento: hasta APAGONES veces y durante una semana. Las imágenes
        ya están: no se vuelve a buscar nada. Devuelve True si lo dejó en marcha."""
        with self.lock:
            job = self.trabajo()
            info = leer_json(job / "trabajo.json") if job else None
            result = leer_json(job / "resultado.json") if job else None
            if not info or not result or result.get("ok") or not info.get("pedido"):
                return False
            apagon, apagones = result.get("apagon") is True, int(info.get("apagones") or 0)
            if apagones >= self.APAGONES if apagon else info.get("reintentado"):
                return False
            if any(t in str(result.get("error")) for t in self.DEFINITIVOS) or time.time() - float(info.get("inicio") or 0) > (7 if apagon else 1) * 86400:
                return False
            if self.corriendo() or self.busy() or self.pausa:
                return False
            antes = dict(info)
            info["reintentado"] = True
            escribir_json(job / "trabajo.json", info)
            pedido = {**info["pedido"], "reemplazar": True}
            if "pérdida infinita" in str(result.get("error")):
                pedido["lr"] = 0.00007
            try:
                self.iniciar(pedido)
            except ValueError:
                return False
            job = self.trabajo()
            nuevo = leer_json(job / "trabajo.json") or {}
            # un error, una sola vez: el próximo no insiste. Los apagones se cuentan aparte y no gastan ese intento
            escribir_json(job / "trabajo.json", {**nuevo, "reintentado": bool(antes.get("reintentado")) if apagon else True,
                                                 "apagones": apagones + 1 if apagon else apagones})
            return True

    def mejora_sola(self, valor=None):
        """«Renovar solas las LoRA viejas»: el ajuste guardado o, con un valor, lo guarda."""
        ajustes = leer_json(self.archivo_ajustes) or {}
        if valor is None:
            return ajustes.get("mejorar_solas") is True
        with self.lock:
            self.archivo_ajustes.parent.mkdir(parents=True, exist_ok=True)
            escribir_json(self.archivo_ajustes, {**ajustes, "mejorar_solas": bool(valor)})
        return bool(valor)

    def mejorar_solas(self, library, hora=None, quieto=None):
        """De noche y con la PC sin usar, manda a la cola una LoRA hecha con el entrenador viejo, hasta tres por noche. El
        entrenador compara y se queda con la mejor de las dos. Devuelve el nombre o ''."""
        hora = time.localtime().tm_hour if hora is None else hora
        if not NOCHE[0] <= hora < NOCHE[1] or not self.mejora_sola():
            return ""
        if (segundos_sin_usar() if quieto is None else quieto) < QUIETA_NOCHE:
            return ""
        with self.lock:
            if self.cola or self.auto or self.pausa or self.corriendo() or self.busy():
                return ""
            ajustes = leer_json(self.archivo_ajustes) or {}
            hechas = {k: v for k, v in (ajustes.get("renovadas") or {}).items() if isinstance(v, (int, float))}
            if sum(time.time() - v < 14 * 3600 for v in hechas.values()) >= POR_NOCHE:
                return ""
            ficha = next((f for f in self.reentrenables(library) if f["antigua"] and f["id"] not in hechas), None)
            if not ficha:
                return ""
            escribir_json(self.archivo_ajustes, {**ajustes, "renovadas": {**hechas, ficha["id"]: time.time()}})
        self.reentrenar(library, ficha["id"], destino="anima")
        return ficha["nombre"]

    def _pid_entrenando(self):
        active = entrenamiento_activo()
        job = self.trabajo()
        info = leer_json(job / "trabajo.json") if job else None
        pid = int((active or {}).get("pid") or 0)
        if not pid and self.process is not None and self.process.poll() is None:
            pid = self.process.pid
        if not pid and info and not (job / "resultado.json").exists() and sigue(int(info.get("pid") or 0), info.get("inicio")):
            pid = int(info["pid"])
        return pid, job, info

    def pausar(self, pausar=True):
        """Pausa o reanuda todo: congela el entrenamiento en curso (deja de usar la GPU y el procesador; la VRAM
        queda ocupada y al reanudar sigue en el mismo paso), frena la preparación del personaje automático y no
        arranca nada de la cola. El tiempo en pausa no cuenta para el tiempo restante."""
        with self.lock:
            if bool(pausar) == bool(self.pausa):
                return self.estado_pausa()
            pid, job, info = self._pid_entrenando()
            if not pid and self.auto is None and not self.cola:
                return {"ok": False, "pausado": False, "error": "No hay ningún entrenamiento para pausar."}
            ahora = time.time()
            for actual in (pid, self.subproceso):
                if actual:
                    congelar(actual, bool(pausar))
            if pid and info is not None:
                if pausar:
                    info["pausado"] = ahora
                else:
                    info["pausa_total"] = float(info.get("pausa_total") or 0) + ahora - float(info.pop("pausado", ahora))
                escribir_json(job / "trabajo.json", info)
            self.pausa = ahora if pausar else None
            return self.estado_pausa()

    def estado_pausa(self):
        return {"ok": True, "pausado": bool(self.pausa), "automatico": self.estado_auto()}

    @staticmethod
    def _motivo_corte(info, texto):
        """Por qué se cerró sin dejar resultado. Sin memoria, Windows lo mata mientras carga el modelo y no queda nada escrito."""
        memoria = info.get("memoria_disponible")
        if any(t in texto for t in ("MemoryError", "not enough memory", "os error 1455", "WinError 1455")) or (
                isinstance(memoria, (int, float)) and memoria < MEMORIA_ENTRENAR
                and "Training LoRA:" not in texto and "Traceback" not in texto and "Error:" not in texto):
            return ("Windows se quedó sin memoria al cargar el modelo"
                    + (f" (había {memoria:g} GB disponibles y hacen falta unos {MEMORIA_ENTRENAR})" if memoria is not None else "")
                    + ". Cerrá juegos u otros programas pesados y volvé a intentar.")
        return "El entrenador se cerró sin terminar. Mirá el registro."

    @staticmethod
    def _sin_terminar(job, motivo):
        """El resultado de un trabajo cortado: si iba por la segunda LoRA (WAI), la de Anima ya estaba lista y vale."""
        parcial = leer_json(job / "resultado-anima.json")
        if isinstance(parcial, dict) and parcial.get("ok"):
            return {**parcial, "wai": {"ok": False, "error": motivo},
                    "notas": [*(parcial.get("notas") or []), f"Se cortó en la LoRA de WAI ({motivo.rstrip('.')}): queda la de Anima."]}
        return {"ok": False, "error": motivo}

    def detener(self):
        with self.lock:
            active = entrenamiento_activo()
            job = self.trabajo()
            info = leer_json(job / "trabajo.json") if job else None
            pid = int((active or {}).get("pid") or 0)
            if not pid and self.process is not None and self.process.poll() is None:
                pid = self.process.pid
            if not pid and info and sigue(int(info.get("pid") or 0), info.get("inicio")):
                pid = int(info["pid"])
            if not pid:
                return False
            terminar(pid, 10)
            if job and not (job / "resultado.json").exists():
                escribir_json(job / "resultado.json", self._sin_terminar(job, "Detenido por el usuario."))
            try:
                marca_entrenamiento().unlink()
            except OSError:
                pass
            return True

    def hay_trabajo(self):
        """¿Queda algo por hacer: un entrenamiento, uno terminado sin ficha, un personaje preparándose o la cola?"""
        with self.lock:
            if self.corriendo() or self.tarea or self.cola:
                return True
            job = self.trabajo()
            info = leer_json(job / "trabajo.json") if job else None
            result = leer_json(job / "resultado.json") if job else None
            return bool(info and result and result.get("ok") and not info.get("procesado"))

    def ceder(self, modo="seguir"):
        """Deja la cola en disco para otro proceso y no la toca más. El personaje que se estaba preparando vuelve al
        principio (sus imágenes ya descargadas se reutilizan). Lo elegido al apagar (MODOS_AL_APAGAR):

        «seguir»: el entrenamiento en curso sigue, porque es un proceso aparte, y después la cola.
        «actual»: se corta el que está en curso (o el que se preparaba, si no hay ninguno) y sigue la cola.
        «cola»: se termina el que está en curso; el resto queda guardado hasta que se abra el programa.
        «todo»: se corta el entrenamiento y la cola queda guardada hasta que se abra el programa.

        Devuelve (queda trabajo para el relevo, PID del entrenamiento que sigue o 0)."""
        with self.lock:
            if self.pausa:
                self.pausar(False)   # congelado no terminaría nunca
            if modo in ("actual", "todo"):
                detenido = self.detener()
                if modo == "actual" and not detenido:
                    self.tarea = None
            elif modo == "cola":
                espera = list(self.cola)
                if self.corriendo() and self.tarea:
                    espera.insert(0, self.tarea)
                    self.tarea = None
                if espera:
                    self.jobs.mkdir(parents=True, exist_ok=True)
                    escribir_json(self.jobs / COLA_GUARDADA, {"pendientes": espera})
                self.cola = []
            pendiente = modo != "todo" and self.hay_trabajo()
            self._guardar_cola()
            self.cedido = self.cancelar_auto = True
            self.cola = []
            return pendiente, self._pid_entrenando()[0]

    def cancelar(self, todos=False):
        """Cancelar en curso: corta el entrenamiento que corre o, si no hay ninguno, el personaje automático que
        se está preparando (la cola sigue con el próximo). Con todos, además vacía la cola y corta ambos."""
        with self.lock:
            quitados = len(self.cola) if todos else 0
            if todos:
                self.cola = []
                self._guardar_cola()
            if self.pausa:
                self.pausar(False)   # se reanuda para que el proceso pueda cerrarse y la cola no quede quieta
            detenido = self.detener()
            preparacion = self.auto is not None and (todos or not detenido)
            if preparacion:
                self.cancelar_auto = True
                self.auto["etapa"] = "Cancelando…"
            return {"ok": bool(detenido or preparacion or quitados), "detenido": detenido,
                    "preparacion": preparacion, "quitados": quitados, "automatico": self.estado_auto()}

    def _ultimo_de(self, job):
        """¿Es el último entrenamiento terminado de esa LoRA? Solo en ese se puede elegir entre la nueva y la anterior."""
        archivo = (leer_json(job / "trabajo.json") or {}).get("archivo")
        for otro in self.jobs.glob("*/trabajo.json"):
            if otro.parent.name > job.name and (leer_json(otro) or {}).get("archivo") == archivo \
                    and (leer_json(otro.parent / "resultado.json") or {}).get("ok"):
                return False
        return True

    def _trabajo_de(self, carpeta):
        nombre = Path(str(carpeta or "")).name
        job = self.jobs / nombre
        return job if nombre and nombre == str(carpeta) and job.is_dir() else None

    def comparacion(self, carpeta=None):
        """La LoRA nueva y la anterior de un reentrenamiento, para elegir (windows/elegir_lora.py), o None."""
        from windows import elegir_lora
        job = self._trabajo_de(carpeta) if carpeta else self.trabajo()
        if not job or not (leer_json(job / "resultado.json") or {}).get("contra_anterior"):
            return None
        return elegir_lora.comparacion(job, self.carpeta_loras(), self._ultimo_de(job))

    def elegir_lora(self, library, carpeta, cual):
        """Deja puesta la LoRA «nueva» o la «anterior» de ese entrenamiento."""
        from windows import elegir_lora
        job = self._trabajo_de(carpeta)
        if not job:
            raise ValueError("Ese entrenamiento ya no está.")
        with self.lock:
            archivo = (leer_json(job / "trabajo.json") or {}).get("archivo")
            activo = self.trabajo()
            if self.corriendo() and activo and (leer_json(activo / "trabajo.json") or {}).get("archivo") == archivo:
                raise ValueError("Ese personaje se está entrenando ahora: elegí cuando termine.")
            # con otro entrenamiento en curso el motor no se toca: está usando la placa, y al terminar la libera él
            opciones = {"liberar": lambda: None} if self.corriendo() else {}
            return elegir_lora.elegir(job, self.carpeta_loras(), library, cual, self._ultimo_de(job), **opciones)

    def muestra_de(self, carpeta, cual):
        """La muestra de la LoRA nueva o de la anterior de ese entrenamiento."""
        job = self._trabajo_de(carpeta)
        foto = job / "comparar" / cual / "muestra.png" if job and cual in ("nueva", "anterior") else None
        return foto if foto and foto.is_file() else None

    def muestra(self, carpeta=None):
        """Ruta de la imagen de muestra del último trabajo (o del de esa carpeta), si terminó bien y la generó."""
        job = self.trabajo()
        if carpeta and str(carpeta).endswith("@wai"):
            nombre = Path(str(carpeta)[:-4]).name
            foto = self.jobs / nombre / "wai" / "muestra.png"
            return foto if nombre and nombre == str(carpeta)[:-4] and foto.is_file() else None
        if carpeta and "@prueba-" in str(carpeta):   # el personaje con otra ropa (entrenador/revision.py)
            nombre, cual = str(carpeta).split("@", 1)
            foto = self.jobs / nombre / f"{cual}.png"
            return foto if re.fullmatch(r"prueba-[a-z0-9-]+", cual) and nombre == Path(nombre).name and foto.is_file() else None
        if carpeta:
            nombre = Path(str(carpeta)).name
            job = self.jobs / nombre if nombre and nombre == str(carpeta) and (self.jobs / nombre).is_dir() else None
        result = leer_json(job / "resultado.json") if job else None
        if result and result.get("ok") and result.get("muestra") and (job / result["muestra"]).is_file():
            return job / result["muestra"]
        return None

    def muestras(self, limite=60):
        """Las imágenes de prueba de las LoRA entrenadas, de la más nueva a la más vieja: una por trabajo que
        terminó bien y la generó. «id» es la carpeta del trabajo (sirve para muestra(id))."""
        salida = []
        try:
            carpetas = sorted((d for d in self.jobs.iterdir() if d.is_dir()), key=lambda d: d.name, reverse=True)
        except OSError:
            return salida
        for job in carpetas:
            if len(salida) >= limite:
                break
            result = leer_json(job / "resultado.json")
            if not (isinstance(result, dict) and result.get("ok") and result.get("muestra")
                    and (job / result["muestra"]).is_file()):
                continue
            info = leer_json(job / "trabajo.json") or {}
            try:
                hora = (job / result["muestra"]).stat().st_mtime
            except OSError:
                hora = 0
            salida.append({"id": job.name, "nombre": info.get("nombre") or job.name, "archivo": result.get("archivo", ""),
                           "fuerza": result.get("fuerza") or info.get("fuerza"), "pasos": result.get("pasos"),
                           "imagenes": result.get("imagenes"), "hora": hora,
                           "prompt": result.get("prompt_muestra", "")})
            if result.get("contra_anterior"):
                elegible = self.comparacion(job.name)
                if elegible:
                    salida[-1]["comparacion"] = {k: v if isinstance(v, str) else {"fuerza": v["fuerza"], "medida": v["medida"]}
                                                 for k, v in elegible.items()}
            propia = {k: v for k, v in salida[-1].items() if k not in ("comparacion", "prompt")}
            for archivo in result.get("pruebas") or []:
                cual = Path(str(archivo)).stem
                if (job / f"{cual}.png").is_file():
                    salida.append({**propia, "id": f"{job.name}@{cual}", "prompt": "",
                                   "nombre": f"{propia['nombre']} · {cual.removeprefix('prueba-').replace('-', ' ')}"})
            wai = result.get("wai") or {}
            if wai.get("ok") and wai.get("muestra") and (job / "wai" / wai["muestra"]).is_file():
                salida.append({**propia, "id": job.name + "@wai", "nombre": propia["nombre"] + " · WAI",
                               "archivo": wai.get("archivo", ""), "fuerza": wai.get("fuerza"), "pasos": wai.get("pasos"),
                               "imagenes": wai.get("imagenes"), "prompt": wai.get("prompt_muestra", "")})
        return salida

    def estado(self):
        """Lo que muestran la página de PC y el celular."""
        # Primero si corre y después el resultado: al revés, si el entrenador terminaba justo en el medio, se leía
        # «sin resultado» + «no corre» y se pisaba la LoRA recién terminada con un error (le pasó a Nia Liston).
        running = self.corriendo()
        active = entrenamiento_activo()
        job = self.trabajo()
        info = leer_json(job / "trabajo.json") if job else None
        result = leer_json(job / "resultado.json") if job else None
        texto = cola(job / "registro.log") if job else ""
        mine = bool(active and info and int(active.get("pid") or 0) == int(info.get("pid") or -1))
        if info and not result and not running and not (job / "resultado.json").exists():
            pid = int(info.get("pid") or 0)
            if not (pid and sigue(pid, info.get("inicio"))):   # el proceso puede seguir escribiendo: solo si de verdad terminó
                apagon = float(info.get("inicio") or 0) < arranque_pc()
                result = self._sin_terminar(job, "Se apagó o se reinició la PC a mitad del entrenamiento." if apagon
                                            else self._motivo_corte(info, texto))
                if apagon and not result.get("ok"):
                    result["apagon"] = True
                escribir_json(job / "resultado.json", result)
        salida = {"corriendo": running, "pausado": bool(self.pausa), "trabajo": info,
                  "resultado": None if running else result,
                  "automatico": self.estado_auto(),
                  "registro": lineas_registro(texto) if texto and (not running or mine or not active) else [],
                  "problema": self.problema_motor()}
        if result and result.get("muestra") and job and (job / result["muestra"]).is_file():
            salida["muestra"] = True
        if running:
            salida["nombre"] = (active or {}).get("nombre") or (info or {}).get("nombre") or "LoRA"
            fase = fase_entrenamiento(active) if active else None
            if fase:
                salida["fase"] = fase
            # Antes y después de los pasos (calibración) las barras de ComfyUI no son el entrenamiento.
            progreso = progreso_entrenamiento(active) if active and (not fase or fase["clave"] == "entrenar") else None
            if progreso:
                paso, total = progreso
                perdidas = PERDIDA.findall(texto) if mine else []
                transcurrido = time.time() - float((active or {}).get("inicio") or time.time())
                if fase and fase.get("inicio"):   # segunda LoRA del mismo trabajo: su ritmo se cuenta desde sus pasos
                    transcurrido = time.time() - float(fase["inicio"])
                elif mine:   # el tiempo en pausa no cuenta para el ritmo
                    transcurrido -= float(info.get("pausa_total") or 0)
                    if info.get("pausado"):
                        transcurrido -= time.time() - float(info["pausado"])
                salida.update(paso=paso, total=total, perdida=perdidas[-1] if perdidas else None,
                              transcurrido_s=round(max(0.0, transcurrido)))
                if paso > 10:
                    ritmo = paso / max(1.0, transcurrido)
                    salida["restante_min"] = max(1, round((total - paso) / max(ritmo, 0.01) / 60))
                    salida["seg_por_paso"] = round(1 / max(ritmo, 0.001), 2)
            elif fase and fase["clave"] in ("guardar", "calibrar", "muestra"):
                salida["terminando"] = True
            else:
                salida["preparando"] = True
        salida["video"] = self.vista_video(running, salida.get("fase"), salida.get("restante_min"),
                                           salida.get("nombre") or "")
        return salida

    def finalizar(self, library, load_catalog):
        """Si el trabajo terminó bien y no se procesó, asigna la LoRA a la ficha. Solo en el hilo de la interfaz.
        Una vez por sesión revisa también los de las últimas 24 h: si el programa se cerró mientras entrenaba y la
        cola siguió con otro, esa LoRA quedaba sin ficha."""
        if not self.revisados:
            self.revisados = True
            actual = self.trabajo()
            try:
                viejos = sorted(p for p in self.jobs.iterdir() if p.is_dir() and p != actual
                                and time.time() - p.stat().st_mtime < 86400)
            except OSError:
                viejos = []
            for job in viejos:
                try:
                    self._finalizar(job, library, load_catalog)
                except Exception:  # noqa: BLE001 — uno roto no frena a los demás ni a la interfaz
                    pass
        self._finalizar(self.trabajo(), library, load_catalog)

    @staticmethod
    def _medido_wai(result):
        """Lo que el entrenador midió en la muestra de WAI (prendas de otro color, busto) como ajuste de la ficha."""
        paleta, cuerpo = result.get("paleta") or {}, result.get("cuerpo") or {}
        ajuste = {"reforzar": [*(paleta.get("reforzar") or []), *([cuerpo["reforzar"]] if cuerpo.get("reforzar") else [])],
                  "negativo": list(cuerpo.get("negar") or []), "negativo_ropa": list(paleta.get("negar") or [])}
        return {campo: lista for campo, lista in ajuste.items() if lista}

    def _finalizar(self, job, library, load_catalog):
        info = leer_json(job / "trabajo.json") if job else None
        result = leer_json(job / "resultado.json") if job else None
        if not (info and result and result.get("ok")) or info.get("procesado"):
            return
        info["trabajo_dir"], info["etiquetas"] = str(job), result.get("etiquetas") or []
        info["rasgos"], info["ropa"] = result.get("rasgos") or [], result.get("ropa") or []
        info["ropa_negativo"] = result.get("ropa_negativo") or []
        info["negativo"] = sin_calidad(unir_etiquetas(info.get("negativo_web"), result.get("negativo")))
        info["expresion"] = result.get("expresion") or []
        info["paleta"] = result.get("paleta") or {}
        info["trajes_medidos"] = result.get("trajes") or {}
        if isinstance(result.get("fuerza"), (int, float)):
            info["fuerza"] = round(float(result["fuerza"]), 2)  # la calibrada, no la máxima pedida
        wai = result.get("wai") or {}
        if result.get("familia") == "checkpoint":
            info["familia"] = "checkpoint"
            info["wai_medido"] = self._medido_wai(result)
        elif wai.get("ok") and wai.get("archivo"):
            info["wai_medido"] = self._medido_wai(wai)
            info["wai"] = {"nombre": wai["archivo"], "fuerza": round(float(wai.get("fuerza") or 0.9), 2)}
        info["asignacion"] = self.asignar(info, library, load_catalog)
        info["procesado"] = True
        escribir_json(job / "trabajo.json", info)

    @staticmethod
    def poner_retrato(library, ident, info):
        """Pone en la ficha el retrato elegido antes de entrenar. True si lo puso."""
        path = Path(str(info.get("retrato") or ""))
        if not info.get("retrato") or not path.is_file():
            return False
        try:
            library.save_portrait(ident, library.thumbnail(path, 512, "png"))
        except Exception:  # noqa: BLE001 — imagen dañada: queda el retrato de siempre
            return False
        return True

    @staticmethod
    def respaldar_retrato(library, entry):
        """Copia el retrato actual a retratos/anteriores antes de reemplazarlo por el que pinta el entrenador."""
        actual = library.portrait_path(entry)
        if actual:
            anteriores = actual.parent / "anteriores"
            anteriores.mkdir(parents=True, exist_ok=True)
            shutil.copy2(actual, anteriores / f"{actual.stem}-{time.strftime('%Y%m%d-%H%M%S')}{actual.suffix}")

    @staticmethod
    def retrato_automatico(library, ident, info):
        """Sin retrato elegido: el retrato que pintó el entrenador con la LoRA (de cerca, en cuadrado y enmarcado);
        si no lo hay, la muestra o la primera foto del dataset recortada a la parte de arriba. True si lo puso."""
        trabajo = Path(info.get("trabajo_dir", ""))
        if (trabajo / "retrato.png").is_file():
            try:
                library.save_portrait(ident, (trabajo / "retrato.png").read_bytes())
                return True
            except Exception:  # noqa: BLE001 — dañado: sigue con la muestra
                pass
        muestra = trabajo / "muestra.png"
        fotos = [muestra] if muestra.is_file() else (imagenes(info.get("carpeta", "")) if info.get("carpeta") else [])
        for foto in fotos[:3]:
            try:
                datos = recorte_retrato(foto) or library.thumbnail(foto, 512, "png")
                library.save_portrait(ident, datos)
                return True
            except Exception:  # noqa: BLE001 — imagen dañada: se prueba la siguiente
                continue
        return False

    @staticmethod
    def ficha_usuario(info):
        """La ficha que pasó el usuario («ficha-usuario.json» en el dataset: positivo, ropa, ropa_negativo, negativo,
        medidas, personalidad, rutina; armada desde su hoja de personaje). Manda sobre lo que deduce el
        entrenador y sobre la web. {} si no hay."""
        carpeta = str(info.get("carpeta") or "")
        archivo = Path(carpeta) / "ficha-usuario.json" if carpeta else None
        datos = leer_json(archivo) if archivo and archivo.is_file() else None
        return datos if isinstance(datos, dict) else {}

    @staticmethod
    def completar_hoja(hoja, entry):
        """Una hoja leída sola por el OCR suma a lo que aprendió el entrenador, no lo reemplaza: de la de Snow Miku 2027
        leyó «slender, ahoge, ojos rosas» y «falda, mocasines, broche», y eso pisaba todo el diseño. El color de ojos y
        de pelo que se vio en las referencias vale más que el leído, y la ropa de la hoja reemplaza a la aprendida solo si
        viene completa. La escrita a mano (sin «hoja leída» en «fuente») manda como siempre."""
        if not str(hoja.get("fuente") or "").startswith("hoja leída"):
            return hoja
        lista = lambda texto: [t.strip() for t in str(texto or "").split(",") if t.strip()]  # noqa: E731
        limpia = lambda t: t.strip("()").split(":")[0].strip().lower().replace(" ", "_")  # noqa: E731
        color = lambda t: next((parte for parte in ("eyes", "hair")  # noqa: E731
                                if re.fullmatch(rf"(?:light_|dark_)?({COLORES_HOJA})_{parte}", limpia(t))), "")
        salida = dict(hoja)
        propios, leidos = lista(entry.get("positivo")), lista(hoja.get("positivo"))
        if propios and leidos:
            vistos, colores = {limpia(t) for t in propios}, {color(t) for t in propios} - {""}
            salida["positivo"] = ", ".join(propios + [t for t in leidos if limpia(t) not in vistos and color(t) not in colores])
        ropa, leida = lista(entry.get("ropa")), lista(hoja.get("ropa"))
        if ropa and str(hoja.get("fuente")).startswith("hoja leída con Gemini"):
            # lo de la hoja completa lo aprendido, no lo reemplaza: de Candy Cookie Chocolate Miku Gemini dejó afuera
            # las botas y la pluma. Un vestido no entra si lo aprendido es una falda.
            vistas = {limpia(t) for t in ropa}
            falda = any(t.endswith("skirt") for t in vistas) and not any(t.endswith("dress") for t in vistas)
            salida["ropa"] = ", ".join(ropa + [t for t in leida if limpia(t) not in vistas
                                               and not (falda and limpia(t).endswith("dress"))])
        elif ropa and len(leida) < max(ROPA_HOJA_COMPLETA, len(ropa) * 0.6):
            salida["ropa"] = ""
        return salida

    @staticmethod
    def aplicar_ficha_usuario(entry, info, trigger):
        """Pasa a la ficha lo que trae la ficha del usuario. El disparador y el ancla de edad quedan siempre
        al principio del positivo."""
        hoja = Entrenador.ficha_usuario(info)
        if not hoja:
            return entry
        hoja = Entrenador.completar_hoja(hoja, entry)
        if str(hoja.get("positivo") or "").strip():
            tags = [t.strip() for t in str(hoja["positivo"]).split(",") if t.strip()]
            fijos = [t for t in ("1girl", "adult", trigger) if t.lower() not in {x.lower() for x in tags}]
            negativo_cuerpo = ""
            if isinstance(hoja.get("medidas"), dict) and hoja["medidas"] and \
                    not any(CUERPO_DESCRIPCION.match(t.strip("()").split(":")[0].replace(" ", "_").lower()) and "breast" in t
                            for t in tags):
                positivas, negativo_cuerpo = cuerpo_por_medidas(hoja["medidas"])   # el talle sale de sus medidas
                tags = [t for t in tags if not CUERPO_DESCRIPCION.match(t.strip("()").split(":")[0].replace(" ", "_").lower())
                        or t in positivas] + [t for t in positivas if t not in tags]
            entry["positivo"] = ", ".join(dict.fromkeys(fijos + tags))
            if negativo_cuerpo and not str(hoja.get("negativo") or "").strip():
                entry["negativo"] = unir_etiquetas(", ".join(
                    t for t in str(entry.get("negativo") or "").split(",")
                    if t.strip() and not CUERPO_DESCRIPCION.match(t.strip().replace(" ", "_").lower())), negativo_cuerpo)
        for campo in ("ropa", "ropa_negativo", "negativo"):
            if str(hoja.get(campo) or "").strip():
                entry[campo] = str(hoja[campo]).strip()
        if hoja.get("personalidad") or hoja.get("rutina"):
            from puente.perfil_web import sumar_a_notas   # la primera vez entera; después solo lo que falte
            entry["notas"] = sumar_a_notas(entry.get("notas"), hoja)
        return entry

    @staticmethod
    def con_trajes_propios(trajes, propios):
        """Los trajes nuevos más los que la ficha ya tenía y no volvieron a salir: con hoja de personaje, la lista se
        rehacía entera y Pekora perdió su kimono de Año Nuevo y el de prisionera (26-12-2026)."""
        from puente.imagenes_web import merge_outfits, renombrar_viejos
        prendas = lambda l: {t.strip().lower().replace(" ", "_") for t in l.partition(":")[2].split(",") if t.strip() and "_(" not in t}
        lineas = [l for l in str(trajes or "").splitlines() if l.strip()]
        nombres = {l.split(":")[0].strip().lower() for l in lineas}
        for propio in renombrar_viejos(propios).splitlines():
            nombre, suyas = propio.split(":")[0].strip(), prendas(propio)
            if not suyas or nombre.lower() in nombres:
                continue
            igual = max(range(1, len(lineas)), key=lambda i: len(suyas & prendas(lineas[i])), default=None)
            if igual is not None and len(suyas & prendas(lineas[igual])) >= 0.6 * len(suyas):
                # el mismo traje, ahora más completo: conserva el nombre que ya tenía («Prisionera», no «Vestido 3»)
                lineas[igual] = f"{nombre}: {lineas[igual].partition(':')[2].strip()}"
            else:
                lineas = merge_outfits("\n".join(lineas), [propio]).splitlines()
            nombres = {l.split(":")[0].strip().lower() for l in lineas}
        return "\n".join(lineas)

    # Lo que un personaje muestra solo a veces (Gabriel salía con las alas y la aureola en cada imagen, 26-12-2026)
    FORMA = re.compile(r"^(?:(?:\w+_)?wings|(?:\w+_)?halo|feathers|falling_feathers)$")
    SIEMPRE = 0.35       # en menos de esta parte de las imágenes, es una forma y no un rasgo
    MINIMO_IMAGENES = 15

    @staticmethod
    def forma_ocasional(rasgos, ropa, carpeta):
        """(rasgos sin las alas o la aureola que casi nunca muestra, línea del traje con esa forma o «»)."""
        base = lambda t: str(t).strip().strip("()").split(":")[0].strip().lower().replace(" ", "_")  # noqa: E731
        textos = []
        for archivo in Path(carpeta or "sin-carpeta").glob("*.txt"):
            if any(archivo.with_suffix(ext).is_file() for ext in (".png", ".jpg", ".jpeg", ".webp")):
                textos.append({base(t) for t in archivo.read_text(encoding="utf-8", errors="replace").split(",")})
        propios = [t for t in rasgos if Entrenador.FORMA.search(base(t))]
        if len(textos) < Entrenador.MINIMO_IMAGENES or not propios:
            return list(rasgos), ""
        if any(sum(base(t) in x for x in textos) >= Entrenador.SIEMPRE * len(textos) for t in propios):
            return list(rasgos), ""      # alguna está casi siempre: son de su diseño (Kanata)
        nombre = "Forma de ángel" if any("halo" in base(t) or "angel" in base(t) for t in propios) else "Con alas"
        return [t for t in rasgos if t not in propios], f"{nombre}: {', '.join([*(ropa or []), *propios])}"

    @staticmethod
    def trajes_del_anime(trajes):
        """Sin página oficial los trajes salen de las etiquetas de Danbooru: fuera las mallas y los disfraces de fan art,
        y los que quedaron con una o dos prendas sueltas."""
        from puente.imagenes_web import DISFRAZ
        fuera = re.compile(r"bikini|swimsuit|bra$|panties|underwear|lingerie")
        lineas = []
        for linea in str(trajes or "").splitlines():
            nombre, _, tags = linea.partition(":")
            prendas = [t.strip() for t in tags.split(",") if t.strip()]
            limpias = [t for t in prendas if not fuera.search(t) and not DISFRAZ.search(t)]
            if nombre.strip() not in ("Verano", "Conejita") and len(limpias) >= 3 and len(limpias) == len(prendas):
                lineas.append(f"{nombre.strip()}: {', '.join(limpias)}")
        return "\n".join(lineas)

    @staticmethod
    def trajes_medidos(trajes, medidos):
        """Cada traje con las prendas que el entrenador completó mirando su lámina oficial y probó pintándolo."""
        lineas = []
        for linea in str(trajes or "").splitlines():
            prendas = ((medidos or {}).get(linea.partition(":")[0].strip()) or {}).get("prendas")
            lineas.append(f"{linea.partition(':')[0].strip()}: {', '.join(prendas)}" if prendas else linea)
        return "\n".join(lineas)

    @staticmethod
    def trajes_de_ficha(entry, info):
        """Los trajes alternativos que quedan en la ficha. Con hoja de personaje mandan los de su sección «Trajes
        alternativos» («trajes-hoja.json»): los del dataset traían armaduras y enfermeras de fan art. El primero es
        siempre el traje original completo (la ropa de la ficha), y de cada traje se sacan los rasgos del personaje
        (la cinta del pelo no es una prenda). Sin hoja, un traje del dataset con el nombre del original se arma con
        la ropa completa de la ficha (el «Uniforme escolar» de Horikita era el de verano, sin blazer)."""
        ropa = str(entry.get("ropa") or "").strip()
        rasgos = {t.strip().strip("()").split(":")[0].strip().lower().replace(" ", "_")
                  for t in str(entry.get("positivo") or "").split(",")}
        original = ("Uniforme escolar" if "school_uniform" in ropa.replace(" ", "_") else "Traje original") if ropa else ""
        carpeta = str(info.get("carpeta") or "")
        hoja = leer_json(Path(carpeta) / "trajes-hoja.json") if carpeta and (Path(carpeta) / "trajes-hoja.json").is_file() \
            else None
        lineas = (hoja or {}).get("lineas") if isinstance(hoja, dict) else None
        if lineas:
            nuevas = [f"{original}: {ropa}"] if original else []
            for linea in lineas:
                nombre, _, tags = str(linea).partition(":")
                if nombre.strip() == "Uniforme" and original:
                    continue   # el uniforme completo ya es el primero
                tags = [t.strip() for t in tags.split(",") if t.strip() and t.strip().lower().replace(" ", "_") not in rasgos]
                if tags:
                    nuevas.append(f"{nombre.strip()}: {', '.join(tags)}")
            entry["trajes"] = "\n".join(nuevas)
            return entry
        if original:
            lineas = str(entry.get("trajes") or "").splitlines()
            entry["trajes"] = "\n".join(f"{original}: {ropa}" if l.split(":", 1)[0].strip().lower() == original.lower()
                                        else l for l in lineas)
        return entry

    @staticmethod
    def notas_con_perfil(notas, info):
        """Las notas con la personalidad y la rutina del perfil web del dataset, si la ficha no las tiene."""
        carpeta = str(info.get("carpeta") or "")
        hallado = leer_json(Path(carpeta) / "perfil.json") if carpeta and (Path(carpeta) / "perfil.json").is_file() else None
        if not hallado:
            return str(notas or "")
        from puente.perfil_web import sumar_a_notas
        return sumar_a_notas(notas, hallado)

    @staticmethod
    def diseno_del_anime(library, ident, info, nueva=False):
        """Al crear o actualizar la ficha: el diseño, el estilo y la paleta del anime de donde viene el personaje
        (puente/diseno_anime), con la paleta que el entrenador midió en la muestra. En segundo plano: consulta
        Danbooru y AniList."""
        def revisar():
            time.sleep(5)   # después de que la asignación termine de guardar la ficha y el retrato
            solo_wai = info.get("familia") == "checkpoint"
            try:
                from puente.diseno_anime import revisar_ficha
                if nueva or not solo_wai:   # sumarle la LoRA de WAI a una ficha no le cambia nada de Anima
                    revisar_ficha(library, ident, info.get("paleta"))
            except Exception:  # noqa: BLE001 — la ficha queda como la armó el entrenador
                pass
            # después y en el mismo hilo: los dos guardan la ficha
            try:
                from puente import gemini, gemini_vision
                entry = library.character(ident)
                with gemini.para_entrenar(info.get("gemini")):
                    mirar = entry and not solo_wai and gemini.ve_imagenes() and info.get("carpeta") and info.get("trabajo_dir")
                    if mirar:
                        revisada, cambios = gemini_vision.revisar_muestra(entry, info["carpeta"], info["trabajo_dir"],
                                                                             info.get("rasgos_confirmados") or ())
                if mirar:
                    actual = library.character(ident)   # tarda: si la ficha se editó mientras tanto, manda esa edición
                    if actual == entry and revisada != entry:
                        if cambios:
                            revisada["danbooru"] = prompt_danbooru(revisada, entry)
                        library.save_character(revisada)
            except Exception:  # noqa: BLE001 — sin Gemini la ficha queda como estaba
                pass
            # y la muestra de WAI, aparte: lo que corrige queda solo en la parte de WAI de la ficha
            try:
                from puente import gemini, gemini_vision
                trabajo = Path(info.get("trabajo_dir") or "")
                muestra = trabajo / ("muestra.png" if solo_wai else "wai/muestra.png")
                if not (info.get("trabajo_dir") and info.get("carpeta") and (solo_wai or info.get("wai")) and muestra.is_file()):
                    return
                with gemini.para_entrenar(info.get("gemini")):
                    if not gemini.ve_imagenes():
                        return
                    entry = library.character(ident)
                    ajuste = gemini_vision.revisar_wai(entry, info["carpeta"], muestra, info.get("rasgos_confirmados") or ())
                entry = library.character(ident)
                if entry and ajuste:
                    entry["illustrious_ajuste"] = ajuste
                    library.save_character(entry)
            except Exception:  # noqa: BLE001 — queda la parte de WAI automática
                pass

        def revisar_todo():
            revisar()
            try:   # con la ficha terminada: qué objetivos cumplió y cuáles no (windows/objetivos.py)
                from windows import objetivos
                entry = library.character(ident)
                if entry and info.get("trabajo_dir") and info.get("familia") != "checkpoint":
                    objetivos.guardar(entry, info["trabajo_dir"])
            except Exception:  # noqa: BLE001 — es un informe: la ficha y la LoRA ya están
                pass
        threading.Thread(target=revisar_todo, name="diseno-anime", daemon=True).start()

    @staticmethod
    def ficha_intacta(entry, info):
        """La ropa de la ficha es, tal cual, la que le puso un entrenamiento anterior de la misma LoRA."""
        ropa = {t.strip().lower() for t in str(entry.get("ropa") or "").split(",") if t.strip()}
        actual = Path(str(info.get("trabajo_dir") or ""))
        if not ropa or not info.get("trabajo_dir"):
            return False
        for archivo in actual.parent.glob("*/trabajo.json"):
            previo = (leer_json(archivo) or {}) if archivo.parent != actual else {}
            if previo.get("archivo") == info.get("archivo") and previo.get("procesado") \
                    and {str(t).strip().lower() for t in previo.get("ropa") or []} == ropa:
                return True
        return False

    @staticmethod
    def ficha_corregida(entry, info):
        """La LoRA ya se entrenó antes y la ropa de la ficha no es la que escribió ninguno de esos entrenamientos: alguien
        la corrigió. Sin entrenamientos anteriores a la vista no se sabe, y no cuenta como corregida."""
        actual = Path(str(info.get("trabajo_dir") or ""))
        base = lambda t: str(t).strip().strip("()").split(":")[0].strip().lower().replace(" ", "_")  # noqa: E731
        ropa = {base(t) for t in str(entry.get("ropa") or "").split(",") if t.strip()}
        if not ropa or not info.get("trabajo_dir"):
            return False
        hubo = False
        for archivo in actual.parent.glob("*/trabajo.json"):
            previo = (leer_json(archivo) or {}) if archivo.parent != actual else {}
            if previo.get("archivo") != info.get("archivo") or not previo.get("procesado") or not previo.get("ropa"):
                continue
            hubo = True
            escrita = {base(t) for t in previo["ropa"]}
            if ropa in (escrita, escrita - {base(t) for t in previo.get("ropa_negativo") or []}):
                return False
        return hubo

    @staticmethod
    def adornos_a_mano(entry, info):
        """Los adornos chicos que alguien sumó a la ropa de la ficha y ningún entrenamiento de esa LoRA había escrito: el
        etiquetador no los ve, así que la ropa nueva no los trae (Alina Clover perdía blue_gem y o-ring_belt)."""
        actual = Path(str(info.get("trabajo_dir") or ""))
        base = lambda t: str(t).strip().strip("()").split(":")[0].strip().lower().replace(" ", "_")  # noqa: E731
        escritos, previos = {base(t) for t in [*(info.get("ropa") or []), *(info.get("ropa_negativo") or [])]}, 0
        if not actual.name:
            return []
        for archivo in actual.parent.glob("*/trabajo.json"):
            previo = (leer_json(archivo) or {}) if archivo.parent != actual else {}
            if previo.get("archivo") == info.get("archivo") and previo.get("procesado"):
                previos += 1
                escritos |= {base(t) for t in previo.get("ropa") or []}
        if not previos:
            return []   # sin el entrenamiento anterior no se sabe qué es a mano
        return [t.strip() for t in str(entry.get("ropa") or "").split(",")
                if ADORNO_ROPA.search(base(t)) and base(t) not in escritos]

    @staticmethod
    def asignar(info, library, load_catalog):
        load_catalog()
        carpeta = info.get("carpeta")
        medidas = leer_json(Path(carpeta) / "medidas.json") if carpeta else {}
        target = info.get("ficha")
        if not target:
            return ""
        if target.startswith("auto:"):
            # modo automático: la ficha con el mismo nombre del personaje, o una nueva
            buscado = sugerir_disparador(target[5:])
            target = next((e["id"] for e in library.characters()
                           if sugerir_disparador(e["nombre"]) == buscado), "nueva")
        lora = {"nombre": info["archivo"], "fuerza": info.get("fuerza", 0.9)}
        nuevas = [lora] + ([dict(info["wai"])] if info.get("wai") else [])   # la de Anima y la de WAI
        solo_wai = info.get("familia") == "checkpoint"
        hechas = "LoRA de WAI entrenada" if solo_wai else "LoRA de Anima y de WAI entrenadas" if info.get("wai") \
            else "LoRA de Anima entrenada"
        trigger = info["disparador"]
        etiquetas = info.get("etiquetas") or []
        # trajes alternativos que aparecieron en las imágenes: se suman a la lista de Escena de la ficha
        from puente.imagenes_web import merge_outfits, read_outfits, renombrar_viejos
        trajes = Entrenador.trajes_medidos(Entrenador.trajes_del_anime(read_outfits(info.get("carpeta"))), info.get("trajes_medidos"))
        try:
            if target == "nueva":
                # rasgos fijos en el positivo y la ropa aparte: las opciones de escena reemplazan la ropa y el
                # personaje sigue reconocible (el disparador solo no lo reproduce)
                # al final, la expresión por defecto (la del arte oficial): Escena la cambia al elegir otra
                fijos, forma = Entrenador.forma_ocasional(info.get("rasgos") or [], info.get("ropa"), carpeta)
                rasgos = ", ".join(dict.fromkeys(["1girl", "adult", trigger, *fijos,
                                                  *(info.get("expresion") or [])]))
                entry = {
                    "nombre": info["nombre"], "positivo": rasgos, "ropa": ", ".join(info.get("ropa") or []),
                    "negativo": info.get("negativo", ""), "trajes": trajes,
                    "identidad": info.get("identidad") or "",
                    "ropa_negativo": ", ".join(info.get("ropa_negativo") or []),
                    "loras": nuevas, "illustrious_ajuste": info.get("wai_medido") or {},
                    "notas": f"{hechas} en esta PC. Activación · {trigger}."
                             + (f" Etiquetas del dataset · {', '.join(etiquetas)}." if etiquetas else "")}
                entry["notas"] = Entrenador.notas_con_perfil(entry["notas"], info)
                entry = Entrenador.aplicar_ficha_usuario(entry, info, trigger)
                entry = Entrenador.trajes_de_ficha(entry, info)
                if forma:
                    entry["trajes"] = "\n".join(l for l in (str(entry.get("trajes") or "").strip(), forma) if l)
                actualizar(entry, medidas)
                entry["danbooru"] = prompt_danbooru(entry)
                entry = library.save_character(entry)
                Entrenador.diseno_del_anime(library, entry["id"], info, nueva=True)
                if not Entrenador.poner_retrato(library, entry["id"], info):
                    Entrenador.retrato_automatico(library, entry["id"], info)
                return f"Ficha nueva «{entry['nombre']}» creada."
            entry = library.character(target)
            if not entry:
                return "La ficha elegida ya no existe."
            previa = dict(entry)
            if info.get("identidad"):
                entry["identidad"] = info["identidad"]
            if solo_wai:
                # la ficha ya existe: se le suma (o renueva) la LoRA de WAI. Sus rasgos, su ropa, su retrato y su LoRA de
                # Anima no cambian; lo que WAI necesite distinto va en su propio ajuste (gemini_vision.revisar_wai)
                entry["loras"] = [x for x in entry["loras"] if x["nombre"] != lora["nombre"]] + [lora]
                entry["illustrious_ajuste"] = info.get("wai_medido") or {}
                actualizar(entry, medidas)
                library.save_character(entry)
                Entrenador.diseno_del_anime(library, entry["id"], info)
                return f"LoRA de WAI sumada a la ficha «{entry['nombre']}»."
            if info.get("wai"):
                entry["illustrious_ajuste"] = info.get("wai_medido") or {}   # lo de la LoRA anterior ya no vale
            # reentreno de la misma LoRA: la ficha ya está ajustada a mano (ojos, joyas, traje); solo cambia
            # la fuerza calibrada, se suman trajes y el negativo del cuerpo. Rehacer el positivo la desarmaba.
            # «Karuizawa-Kei-v3» se reentrena como «Karuizawa-Kei»: la nueva ocupa su lugar, no se suman
            suyas = {lora["nombre"], info.get("reemplaza") or lora["nombre"]}
            reentreno = any(item["nombre"] in suyas for item in entry["loras"])
            if str(info.get("reemplaza") or "").endswith(SUFIJO_WAI + ".safetensors"):
                suyas = {lora["nombre"]}   # su LoRA de WAI no la reemplaza la de Anima: quedan las dos
            loras = [item for item in entry["loras"] if item["nombre"] not in suyas | {x["nombre"] for x in nuevas}]
            entry["loras"] = (loras + nuevas)[-6:]   # hasta 4 de Anima como siempre, más las de WAI
            # misma regla que la ficha nueva: cara y pelo fijos en el positivo, el traje solo en «ropa» (Escena
            # la reemplaza). Sin esto una ficha vieja deja el traje oficial pegado en cualquier escena.
            # salvo que nadie la haya tocado: si su ropa es la que escribió un entrenamiento anterior, manda la nueva
            # las imágenes del diseño que pasó el usuario mandan sobre la ficha anterior
            disenada = reentreno and bool(info.get("rasgos")) and con_diseno(info.get("carpeta"))
            # sin etiqueta de Danbooru ni imágenes del usuario nada prueba que lo hallado sea suyo: manda la ficha
            # (Yuki de Animates, rubia, quedó de pelo y ojos grises por un chico que se llama igual)
            from puente.mismo_personaje import es_otro
            sin_prueba = reentreno and not disenada and not info.get("identidad")
            manda_ficha = sin_prueba and bool(es_otro(entry.get("positivo"), ", ".join(info.get("rasgos") or [])))
            # corregida a mano después de un entrenamiento anterior: manda la ficha, aunque haya imágenes del usuario
            # (a Yuki de Animates le puso «bikini» y «cleavage», de su foto de playa, y le sacó la trenza)
            if disenada and Entrenador.ficha_corregida(entry, info):
                disenada, sin_prueba, manda_ficha = False, True, True
            intacta = reentreno and not manda_ficha and (disenada or Entrenador.ficha_intacta(entry, info))
            def pelada(t):   # «(neck_ribbon:1.2)», reforzada por el entrenador, es la misma prenda que «neck ribbon»
                return t.strip().strip("()").split(":")[0].strip().lower().replace(" ", "_")
            del_traje = set() if reentreno else {pelada(t) for t in info.get("ropa") or []}
            tags = [t.strip() for t in str(entry.get("positivo") or "").split(",") if t.strip()]
            sacadas = [t for t in tags if pelada(t) in del_traje]
            tags = [t for t in tags if pelada(t) not in del_traje]
            # «(blue_eyes:1.3)» del entrenador reemplaza al «blue_eyes» suelto que ya tenía la ficha
            reforzadas = {r.strip("()").rsplit(":", 1)[0].lower() for r in info.get("rasgos") or [] if r.startswith("(")}
            if not reentreno:
                tags = [t for t in tags if t.lower() not in reforzadas]
            if disenada:
                # Snow Miku 2027 arrastraba «animal_ears» (el conejo) y «wand» de un entrenamiento viejo
                nuevos = {r.strip("()").split(":")[0].lower() for r in info["rasgos"]}
                base = lambda t: t.strip("()").split(":")[0].strip().lower().replace(" ", "_")  # noqa: E731
                tags = [t for t in tags if base(t) in nuevos or not RASGO_VISIBLE.search(base(t))]
            vistos = {t.lower() for t in tags}
            if trigger.lower() not in vistos:
                tags.insert(0, trigger)
            # lo que la ficha ya tenía como ropa no vuelve como rasgo: el broche de Louise («pentagram») traía la capa con
            # cualquier vestimenta
            en_ropa = {pelada(t) for t in str(entry.get("ropa") or "").split(",")}
            propios = [t for t in info.get("rasgos") or [] if pelada(t) not in en_ropa]
            if not reentreno:
                tags += [t for t in propios if t.lower() not in vistos and t.lower() != trigger.lower()]
            if intacta:
                vistos = {t.strip("()").split(":")[0].lower() for t in tags}
                tags += [t for t in propios if t.strip("()").split(":")[0].lower() not in vistos]
            from puente.escena import DEFAULT_EXPRESSIONS
            if not reentreno and not any(t.lower().replace(" ", "_") in DEFAULT_EXPRESSIONS for t in tags):
                tags += info.get("expresion") or []  # sin expresión propia, la del arte oficial
            # un traje completo (porrista, kimono…) nunca es un rasgo: sale del positivo aunque sea un reentreno
            # (Nibutani Shinka quedaba de porrista en cualquier escena); va a la lista de trajes
            from puente.imagenes_web import outfit_title
            tags = [t for t in tags if not outfit_title({t.strip("()").split(":")[0].replace(" ", "_").lower()})
                    and not t.lower().startswith("pom_pom")]
            # el color de pelo y de ojos del entrenamiento nuevo manda: la ficha vieja de Azuma Himari tenía
            # «aqua_hair, green_hair, dark_blue_hair» y salía de azul puro
            for sufijo in () if sin_prueba else ("_hair", "_eyes"):
                nuevo = next((r for r in info.get("rasgos") or [] if COLOR_RASGO.match(r.strip("()").split(":")[0].lower())
                              and r.strip("()").split(":")[0].lower().endswith(sufijo)), "")
                if nuevo:
                    viejos = [i for i, t in enumerate(tags) if COLOR_RASGO.match(t.strip("()").split(":")[0].lower().replace(" ", "_"))
                              and t.strip("()").split(":")[0].lower().replace(" ", "_").endswith(sufijo)]
                    donde = viejos[0] if viejos else len(tags)
                    tags = [t for i, t in enumerate(tags) if i not in viejos]
                    tags.insert(min(donde, len(tags)), nuevo)
            # el peinado nuevo también manda: «double_bun» junto a «hair_rings» le armaba rodetes a Himari
            nuevos_peinados = [r for r in info.get("rasgos") or [] if PEINADO_RASGO.search(r.strip("()").split(":")[0].lower())]
            if nuevos_peinados and not sin_prueba:
                viejos = [i for i, t in enumerate(tags) if PEINADO_RASGO.search(t.strip("()").split(":")[0].lower().replace(" ", "_"))]
                donde = viejos[0] if viejos else len(tags)
                tags = [t for i, t in enumerate(tags) if i not in viejos]
                tags[min(donde, len(tags)):min(donde, len(tags))] = [r for r in nuevos_peinados if r not in tags]
            entry["positivo"] = ", ".join(dict.fromkeys(tags))
            # la ropa nueva más completa que la de la ficha (que solo la contiene): la del diseño original detallada
            vieja = {pelada(t) for t in str(entry.get("ropa") or "").split(",") if t.strip()}
            nueva = [t for t in info.get("ropa") or [] if t.strip()]
            if nueva and not manda_ficha and (intacta or vieja < {pelada(t) for t in nueva}):
                entry["ropa"] = ", ".join(nueva + Entrenador.adornos_a_mano(entry, info))
            if sacadas:
                entry["ropa"] = unir_etiquetas(entry.get("ropa") or ", ".join(info.get("ropa") or []),
                                               ", ".join(sacadas))
            if info.get("negativo") and not manda_ficha:
                # la contextura del diseño original: sin esto la ficha vieja puede seguir pidiendo otro cuerpo
                fijos = {t.strip().lower() for t in entry["positivo"].split(",")}
                entry["negativo"] = unir_etiquetas(entry.get("negativo"), ", ".join(
                    t for t in info["negativo"].split(",") if t.strip().lower() not in fijos))
            if not str(entry.get("ropa") or "").strip() and info.get("ropa"):
                entry["ropa"] = ", ".join(info["ropa"])
            if info.get("ropa_negativo") and not manda_ficha:
                # lo que el fan art repite y el diseño original contradice: fuera de la ropa, al negativo de ropa
                fuera = {t.strip().lower().replace(" ", "_") for t in info["ropa_negativo"]}
                entry["ropa"] = ", ".join(t.strip() for t in str(entry.get("ropa") or "").split(",")
                                          if t.strip() and t.strip().lower().replace(" ", "_").strip("()").split(":")[0] not in fuera)
                entry["ropa_negativo"] = unir_etiquetas(entry.get("ropa_negativo"), ", ".join(info["ropa_negativo"]))
            propios = str(entry.get("trajes") or "")   # los que la ficha ya tenía: reentrenar suma trajes, no los cambia
            if trajes:
                entry["trajes"] = merge_outfits(renombrar_viejos(entry.get("trajes")), trajes.splitlines())
            entry["notas"] = Entrenador.notas_con_perfil(entry.get("notas"), info)
            entry = Entrenador.aplicar_ficha_usuario(entry, info, trigger)
            entry = Entrenador.trajes_de_ficha(entry, info)
            entry["trajes"] = Entrenador.con_trajes_propios(entry.get("trajes"), propios)
            # reentreno: la ficha vieja los puede traer de un entrenamiento anterior; lo que escribió el usuario queda
            from puente.anatomia import clave, sin_falsos
            escritos = {clave(t) for t in str((Entrenador.ficha_usuario(info) or {}).get("positivo") or "").split(",")}
            falsos = [t for t in info.get("rasgos_falsos") or [] if t not in escritos and not manda_ficha]
            if falsos:
                entry["positivo"] = sin_falsos(entry["positivo"], falsos)
                entry["negativo"] = unir_etiquetas(entry.get("negativo"), ", ".join(falsos))
            from puente.medidas_web import priorizar
            if not (manda_ficha and entry.get("medidas")):
                actualizar(entry, priorizar(entry.get("medidas"), medidas), conservar=True)
            # lo que «actualizar» le sumó al prompt no es una edición a mano: con «tall_female» de más se lo tomaba por
            # una, y el prompt de Alisa conservó el traje viejo («red bow» en cualquier vestimenta)
            entry["danbooru"] = prompt_danbooru(entry, {**previa, "danbooru": entry.get("danbooru") or ""})
            if falsos:
                entry["danbooru"] = sin_falsos(entry["danbooru"], falsos)
            library.save_character(entry)
            Entrenador.diseno_del_anime(library, entry["id"], info)
            # el que elegiste antes de entrenar; si no, el que pintó el entrenador cuando la ficha no tenía retrato o
            # se pidió «Retrato nuevo en fichas existentes» (el anterior queda en retratos/anteriores)
            elegido = bool(info.get("retrato")) and Path(str(info["retrato"])).is_file()
            if elegido or info.get("retrato_nuevo"):
                Entrenador.respaldar_retrato(library, entry)
            if not Entrenador.poner_retrato(library, entry["id"], info) and (
                    info.get("retrato_nuevo") or not library.portrait_path(entry)):
                Entrenador.retrato_automatico(library, entry["id"], info)
            return f"Asignada a la ficha «{entry['nombre']}»."
        except Exception as error:  # noqa: BLE001 — la LoRA ya está guardada; solo falló la ficha
            return f"No se pudo asignar a la ficha: {error}"

    # Datasets (celular) ------------------------------------------------------------------------
    def lista_datasets(self):
        salida = []
        if self.datasets.is_dir():
            for carpeta in sorted((p for p in self.datasets.iterdir() if p.is_dir()), key=lambda p: p.name.lower()):
                fotos = imagenes(carpeta)
                salida.append({"id": carpeta.name, "nombre": carpeta.name, "imagenes": len(fotos),
                               "descritas": sum(1 for f in fotos if f.with_suffix(".txt").is_file()),
                               "origen": "celular"})
        pc = self.carpeta_pc()
        if pc and Path(pc).is_dir():
            fotos = imagenes(pc)
            salida.append({"id": "pc", "nombre": Path(pc).name, "imagenes": len(fotos),
                           "descritas": sum(1 for f in fotos if f.with_suffix(".txt").is_file()),
                           "origen": "pc"})
        return salida

    def carpeta(self, ident, crear=False):
        ident = str(ident or "").strip()
        if ident == "pc":
            pc = self.carpeta_pc()
            if not pc or not Path(pc).is_dir():
                raise ValueError("La carpeta elegida en la PC ya no existe.")
            return Path(pc)
        if not NOMBRE_DATASET.fullmatch(ident) or ident.endswith("."):
            raise ValueError("Nombre de dataset inválido (letras, números, espacios y guiones).")
        carpeta = self.datasets / ident
        if crear:
            carpeta.mkdir(parents=True, exist_ok=True)
        elif not carpeta.is_dir():
            raise ValueError("Ese dataset ya no existe.")
        return carpeta

    def imagen(self, ident, archivo):
        carpeta = self.carpeta(ident)
        path = next((p for p in imagenes(carpeta) if p.name == str(archivo)), None)
        if path is None:
            raise ValueError("La imagen ya no está en el dataset.")
        return path

    def contenido(self, ident):
        carpeta = self.carpeta(ident)
        return [{"archivo": p.name, "descripcion": descripcion(p), "v": int(p.stat().st_mtime)}
                for p in imagenes(carpeta)]

    def agregar(self, ident, nombre, datos):
        tipo = tipo_imagen(datos)
        if not tipo:
            raise ValueError("La imagen tiene que ser PNG, JPEG o WebP.")
        carpeta = self.carpeta(ident, crear=True)
        base = re.sub(r"[^\w.-]+", "-", Path(str(nombre or "")).stem).strip("-.")[:60] or time.strftime("%Y%m%d-%H%M%S")
        destino = carpeta / f"{base}{tipo}"
        n = 2
        while destino.exists() or destino.with_suffix(".txt").exists():
            destino = carpeta / f"{base}-{n}{tipo}"
            n += 1
        destino.write_bytes(datos)
        return destino.name

    def borrar(self, ident, archivo=""):
        if archivo:
            path = self.imagen(ident, archivo)
            path.unlink()
            path.with_suffix(".txt").unlink(missing_ok=True)
            return
        if ident == "pc":
            raise ValueError("La carpeta de la PC se borra desde el Explorador.")
        shutil.rmtree(self.carpeta(ident))

    def en_uso(self):
        """Carpetas de dataset que no se pueden borrar ahora: la del entrenamiento en curso y la que arma el modo
        automático."""
        usadas = set()
        job = self.trabajo() if self.corriendo() else None
        info = leer_json(job / "trabajo.json") if job else None
        if info and info.get("carpeta"):
            usadas.add(Path(info["carpeta"]).name.lower())
        if self.auto:
            usadas.add(str(self.auto.get("nombre") or "").lower())
        return usadas

    def borrar_varios(self, idents):
        """Borra varios datasets de una vez (los ya usados). Salta la carpeta de la PC y los que estén en uso.
        Devuelve (borrados, [motivos de los que no])."""
        borrados, fallidos = 0, []
        usadas = self.en_uso()
        for ident in dict.fromkeys(str(i or "").strip() for i in idents or ()):
            if not ident:
                continue
            if ident.lower() in usadas:
                fallidos.append(f"{ident}: se está usando ahora")
                continue
            try:
                self.borrar(ident)
                borrados += 1
            except (OSError, ValueError) as error:
                fallidos.append(f"{ident}: {error}")
        return borrados, fallidos
