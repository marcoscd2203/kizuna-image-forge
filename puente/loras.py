"""Familia de cada LoRA según sus metadatos: Civitai (.civitai.json) o la cabecera del safetensors."""
import json
import re
import struct
from pathlib import Path

from puente.perfiles import lora_family

ANIMA = ("anima",)
SDXL = ("illustrious", "noobai", "sdxl", "pony", "sd_xl", "stable-diffusion-xl")
SD15 = ("sd 1.5", "sd1.5", "sd_v1", "stable-diffusion-v1", "sd 1.4")
NAMES = {"anima": "Anima", "checkpoint": "WAI / Illustrious", "sd15": "SD 1.5", "": "Sin datos"}

_cache = {}


def classify(text):
    text = (text or "").lower()
    if any(mark in text for mark in ANIMA):
        return "anima"
    if any(mark in text for mark in SDXL):
        return "checkpoint"
    if any(mark in text for mark in SD15):
        return "sd15"
    return ""


def family_of(folder, name):
    """'anima', 'checkpoint' (Illustrious/NoobAI/SDXL), 'sd15' o '' si no se sabe."""
    path = Path(folder) / name if folder else None
    if path is None or not path.is_file():
        return lora_family(name)
    stamp = path.stat().st_mtime
    key = str(path).lower()
    if key in _cache and _cache[key][0] == stamp:
        return _cache[key][1]
    family = ""
    sidecar = path.with_name(path.name + ".civitai.json")
    try:
        if sidecar.is_file():
            data = json.loads(sidecar.read_text(encoding="utf-8"))
            family = classify(data.get("base_model") or data.get("baseModel"))
    except (OSError, ValueError):
        pass
    if not family and path.suffix.lower() == ".safetensors":
        try:
            with open(path, "rb") as file:
                size = struct.unpack("<Q", file.read(8))[0]
                if size < 50_000_000:
                    meta = json.loads(file.read(size)).get("__metadata__", {})
                    family = classify(" ".join(str(meta.get(field, "")) for field in (
                        "modelspec.architecture", "ss_base_model_version", "ss_sd_model_name")))
        except (OSError, ValueError, struct.error):
            pass
    family = family or lora_family(name)
    _cache[key] = (stamp, family)
    return family


def header(path):
    """Los metadatos de un .safetensors (disparador, modelo base, imágenes…); {} si no tiene o no se puede leer."""
    try:
        with open(path, "rb") as file:
            size = struct.unpack("<Q", file.read(8))[0]
            meta = json.loads(file.read(size)).get("__metadata__", {}) if size < 50_000_000 else {}
        return meta if isinstance(meta, dict) else {}
    except (OSError, ValueError, AttributeError, struct.error):
        return {}


# Etiquetas de presentación que un LoRA entrenado con sprites o fichas de personaje trae en casi todas sus imágenes
# (fondo gris liso, «character sprite»): con un fondo o lugar de Escena empujan a un sprite de pie sobre gris.
PRESENTATION = {"simple background", "grey background", "gray background", "white background", "transparent background",
                "gradient background", "character sprite", "game character art", "reference sheet", "turnaround",
                "character sheet", "multiple views", "official art", "promotional art"}
_counts = {}


# LoRA bajadas de la web, con el traje adentro y sin medir: con más fuerza lo dibujan encima de la ropa pedida (26-12-2026).
ROPA_MEDIDA = {"Anima-vs-MM2025Miku02.safetensors": 0.16, "Anima-vs-GracefulSEKAIMk01.safetensors": 0.16,
               "Anima-vs-SenbonZakuraMiku03-000100.safetensors": 0.16}


def fuerza_cambios(folder, name, que="ropa"):
    """Hasta qué fuerza la LoRA deja cambiarle la «ropa» o el «diseno» (pelo) al personaje, medido al entrenarla
    (entrenador/obediencia.py). None si no se midió o si no lo deja con ninguna."""
    if not folder or not name:
        return None
    path = Path(folder) / name
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    key = (que, str(path))
    if key in _cache and _cache[key][0] == stamp:
        return _cache[key][1]
    value = None
    try:
        with path.open("rb") as file:
            size = int.from_bytes(file.read(8), "little")
            if size < 50_000_000:
                number = float(json.loads(file.read(size)).get("__metadata__", {}).get("kif_fuerza_" + que) or 0)
                value = number if 0.2 <= number <= 1.5 else None
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    if value is None and que == "ropa":
        value = ROPA_MEDIDA.get(Path(name).name)
    _cache[key] = (stamp, value)
    return value


def _tag_counts(folder, name):
    """(imágenes, {etiqueta: veces}) del entrenamiento del LoRA según su ss_tag_frequency; (0, {}) sin datos."""
    path = Path(folder) / name if folder else None
    if path is None or not path.is_file() or path.suffix.lower() != ".safetensors":
        return 0, {}
    key, stamp = str(path).lower(), path.stat().st_mtime
    if key in _counts and _counts[key][0] == stamp:
        return _counts[key][1]
    found = (0, {})
    try:
        with open(path, "rb") as file:
            size = struct.unpack("<Q", file.read(8))[0]
            if size < 50_000_000:
                meta = json.loads(file.read(size)).get("__metadata__", {})
                folders = json.loads(meta.get("ss_tag_frequency") or "{}")
                total = sum(int(info.get("img_count", 0)) for info in json.loads(meta.get("ss_dataset_dirs") or "{}").values())
                counts = {}
                for tags in folders.values():
                    for tag, count in tags.items():
                        tag = tag.strip().lower().replace("_", " ")
                        counts[tag] = counts.get(tag, 0) + int(count)
                found = (total or max(counts.values(), default=0), counts)
    except (OSError, ValueError, TypeError, AttributeError, struct.error):
        found = (0, {})
    _counts[key] = (stamp, found)
    return found


def training_bias(folder, name, share=0.8):
    """Etiquetas de PRESENTATION presentes en al menos el 80 % de las imágenes de entrenamiento del LoRA."""
    total, counts = _tag_counts(folder, name)
    if not total:
        return ()
    return tuple(sorted(tag for tag, count in counts.items() if tag in PRESENTATION and count >= share * total))


# Ropa en las etiquetas de entrenamiento: si casi ninguna imagen la nombra, el traje quedó dentro del trigger
# («mkmm25» = Miku con el traje de Magical Mirai 2025) y el LoRA lo dibuja aunque Escena pida otra ropa o desnuda.
CLOTHING = re.compile(r"\b(?:dress|skirt|shirt|t-shirt|jacket|coat|uniform|sleeves?|gloves?|boots?|shoes?|socks?|"
                      r"thighhighs|pantyhose|legwear|shorts|pants|bikini|swimsuit|leotard|bodysuit|kimono|hoodie|"
                      r"sweater|vest|necktie|bowtie|collar|bra|panties|armor|cape|hat|headwear|clothes|outfit|"
                      r"costume|apron|nude|naked)\b")


def baked_outfit(folder, name, share=0.3):
    """True si el LoRA se entrenó sin nombrar la ropa (ninguna prenda en el 30 % de sus imágenes)."""
    total, counts = _tag_counts(folder, name)
    if not total or not counts:
        return False
    return not any(count >= share * total and CLOTHING.search(tag) for tag, count in counts.items())


def compatible(family, model_family):
    return family in ("", model_family)
