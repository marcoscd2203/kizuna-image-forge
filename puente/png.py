"""Lectura de los metadatos que ComfyUI guarda dentro del PNG, sin dependencias externas."""
import json
import struct
import zlib
from pathlib import Path

SIGNATURE = b"\x89PNG\r\n\x1a\n"


def text_chunks(path, limit=8_000_000):
    """{clave: texto} de los bloques tEXt, zTXt e iTXt del PNG."""
    found = {}
    try:
        with open(path, "rb") as file:
            if file.read(8) != SIGNATURE:
                return found
            while True:
                header = file.read(8)
                if len(header) < 8:
                    break
                length, kind = struct.unpack(">I4s", header)
                if kind == b"IEND":
                    break
                if kind not in (b"tEXt", b"zTXt", b"iTXt") or length > limit:
                    file.seek(length + 4, 1)
                    continue
                data = file.read(length)
                file.seek(4, 1)
                try:
                    if kind == b"tEXt":
                        key, _, value = data.partition(b"\0")
                        found[key.decode("latin-1")] = value.decode("latin-1")
                    elif kind == b"zTXt":
                        key, _, rest = data.partition(b"\0")
                        found[key.decode("latin-1")] = zlib.decompress(rest[1:]).decode("latin-1")
                    else:
                        key, _, rest = data.partition(b"\0")
                        compressed, rest = rest[0], rest[2:]
                        _, _, rest = rest.partition(b"\0")
                        _, _, value = rest.partition(b"\0")
                        found[key.decode("latin-1")] = (zlib.decompress(value) if compressed else value).decode("utf-8")
                except (ValueError, zlib.error, IndexError):
                    continue
    except OSError:
        pass
    return found


def size(path):
    """(ancho, alto) de un PNG o None."""
    try:
        with open(path, "rb") as file:
            head = file.read(24)
        if head[:8] == SIGNATURE and head[12:16] == b"IHDR":
            return struct.unpack(">II", head[16:24])
    except OSError:
        pass
    return None


def text_of(graph, link, side):
    """Sigue un enlace de conditioning hasta el CLIPTextEncode, también a través de ControlNet."""
    for _ in range(12):
        if not isinstance(link, list) or str(link[0]) not in graph:
            return ""
        node = graph[str(link[0])]
        inputs = node.get("inputs", {})
        if "text" in inputs and isinstance(inputs["text"], str):
            return inputs["text"]
        link = inputs.get(side) if side in inputs else inputs.get("conditioning")
    return ""


CORREGIDO = {"fondo": "el fondo", "vestuario": "la vestimenta", "clon": "un personaje repetido", "encuadre": "el encuadre",
             "texto": "una firma o texto", "peinado": "el peinado", "prohibida": "una prenda de más", "dos_colores": "el color del pelo",
             **dict.fromkeys(("pelo", "tono", "retrato_pelo"), "el color del pelo"),
             **dict.fromkeys(("ojos", "tono_ojos", "retrato_ojos"), "el color de los ojos")}


def correcciones(texto):
    """Lo que el autocontrol arregló en esta imagen, para mostrarlo: lo que falló al principio y ya no queda."""
    try:
        datos = json.loads(texto or "{}")
        return list(dict.fromkeys(CORREGIDO[t] for t in datos.get("fallas", []) if t in CORREGIDO and t not in datos.get("quedan", [])))
    except (ValueError, AttributeError, TypeError):
        return []


def metadata(path):
    """Semilla, pasos, CFG, modelo, LoRA, ControlNet y prompts del workflow de ComfyUI."""
    chunks = text_chunks(path)
    text = chunks.get("prompt")
    if not text:
        return {}
    try:
        graph = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(graph, dict):
        return {}
    info = {}
    control = {}
    for node in graph.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs", {})
        kind = node.get("class_type", "")
        if (node.get("_meta") or {}).get("title") == "nitidez":   # la segunda pasada: no es otra LoRA ni otro muestreo
            info["nitidez"] = True
            continue
        if kind.startswith("KSampler"):
            info.update(semilla=inputs.get("seed", inputs.get("noise_seed")), pasos=inputs.get("steps"),
                        cfg=inputs.get("cfg"), sampler=inputs.get("sampler_name"),
                        scheduler=inputs.get("scheduler"))
            info["positivo"] = text_of(graph, inputs.get("positive"), "positive")
            info["negativo"] = text_of(graph, inputs.get("negative"), "negative")
        elif kind in ("UNETLoader", "CheckpointLoaderSimple"):
            info["modelo"] = inputs.get("unet_name") or inputs.get("ckpt_name")
        elif kind.startswith("LoraLoader"):
            info.setdefault("loras", []).append(f'{Path(str(inputs.get("lora_name"))).stem} {inputs.get("strength_model", "")}'.strip())
            info.setdefault("lora_lista", []).append({"nombre": inputs.get("lora_name"),
                                                      "fuerza": inputs.get("strength_model", 1.0)})
        elif kind == "EmptyLatentImage":
            info.update(ancho=inputs.get("width"), alto=inputs.get("height"))
        elif kind == "ControlNetLoader":
            control["modelo"] = inputs.get("control_net_name")
        elif kind.startswith("ControlNetApply"):
            control.update(fuerza=inputs.get("strength"), inicio=inputs.get("start_percent", 0.0),
                           fin=inputs.get("end_percent", 1.0))
        elif kind == "Canny":
            control.update(bajo=inputs.get("low_threshold"), alto=inputs.get("high_threshold"))
    if control.get("modelo"):
        info["controlnet"] = control
    fixed = correcciones(chunks.get("autocontrol"))
    if info and fixed:
        info["correcciones"] = fixed
    return info
