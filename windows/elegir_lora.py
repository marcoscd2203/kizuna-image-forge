"""Elegir entre la LoRA nueva y la anterior de un personaje reentrenado (pedido del 23-12-2026).

El entrenador compara las dos y deja puesta la que mide más fiel, pero la última palabra es del usuario: ve las dos
muestras (misma escena y semilla) y elige. Se puede cambiar de idea: ninguna de las dos se borra al elegir.
"""
import json
import os
import re
import shutil
import urllib.request
from pathlib import Path

CUALES = ("nueva", "anterior")


def _leer(ruta):
    try:
        datos = json.loads(Path(ruta).read_text(encoding="utf-8-sig"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def _escribir(ruta, datos):
    ruta = Path(ruta)
    parcial = ruta.with_suffix(".elegir")
    parcial.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(parcial, ruta)


def _fuerza_nueva(job, result):
    medida = (result.get("contra_anterior") or {}).get("fuerza_nueva")
    if medida:
        return float(medida)
    if not result.get("conservada") and result.get("fuerza"):
        return float(result["fuerza"])
    try:   # trabajos de antes de guardarla: la dice el registro
        halladas = re.findall(r"Muestra guardada a fuerza (\d\.\d+)", (job / "registro.log").read_text(encoding="utf-8", errors="replace"))
    except OSError:
        halladas = []
    # la última es la de la anterior, que se prueba al final a su propia fuerza
    return float(halladas[-2] if len(halladas) > 1 else halladas[0]) if halladas else 0.9


def comparacion(job, carpeta_loras, ultimo=True):
    """{'puesta', 'recomendada', 'nueva': {...}, 'anterior': {...}} o None si no hay dos para elegir."""
    job = Path(job)
    info, result = _leer(job / "trabajo.json"), _leer(job / "resultado.json")
    contra = result.get("contra_anterior")
    if not (ultimo and result.get("ok") and info.get("procesado") and isinstance(contra, dict)):
        return None
    puesta = result.get("elegida") or ("anterior" if result.get("conservada") else "nueva")
    activa = Path(carpeta_loras) / str(info.get("archivo") or "")
    guardada = job / "comparar" / "nueva" / activa.name
    copias = {"anterior": Path(str((info.get("pedido") or {}).get("anterior") or "")),
              "nueva": guardada if guardada.is_file() or puesta != "nueva" else activa}
    if not activa.is_file() or not all(c.is_file() for c in copias.values()) \
            or not all((job / "comparar" / c / "muestra.png").is_file() for c in CUALES):
        return None
    fuerzas = {"nueva": _fuerza_nueva(job, result), "anterior": float((info.get("pedido") or {}).get("fuerza_anterior") or 0.9)}
    return {"puesta": puesta, "recomendada": "anterior" if result.get("conservada") else "nueva",
            **{c: {"archivo": str(copias[c]), "fuerza": round(fuerzas[c], 2), "medida": contra.get(c)} for c in CUALES}}


def _copiar(origen, destino):
    destino = Path(destino)
    parcial = destino.with_suffix(destino.suffix + ".parcial")
    try:
        shutil.copy2(origen, parcial)
        os.replace(parcial, destino)
    finally:
        parcial.unlink(missing_ok=True)


def liberar_motor(puerto=8188):
    """ComfyUI recuerda la LoRA por su nombre: sin esto seguiría dibujando con la otra."""
    try:
        cuerpo = json.dumps({"unload_models": True, "free_memory": True}).encode()
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{puerto}/free", cuerpo,
                                                      {"Content-Type": "application/json"}), timeout=5).read()
    except OSError:
        pass   # apagado: al prender la lee de nuevo


def elegir(job, carpeta_loras, library, cual, ultimo=True, liberar=liberar_motor):
    """Pone la LoRA elegida en su lugar y su fuerza en las fichas que la usan. Devuelve la comparación al día."""
    if cual not in CUALES:
        raise ValueError("Elegí la LoRA nueva o la anterior.")
    job = Path(job)
    datos = comparacion(job, carpeta_loras, ultimo)
    if not datos:
        raise ValueError("Ya no están las dos LoRA de ese entrenamiento para elegir.")
    result = _leer(job / "resultado.json")
    activa = Path(carpeta_loras) / _leer(job / "trabajo.json")["archivo"]
    if datos["puesta"] != cual:
        guardada = job / "comparar" / "nueva" / activa.name
        try:
            if cual == "anterior" and not guardada.is_file():
                _copiar(activa, guardada)   # la nueva solo estaba puesta: primero se guarda
            _copiar(datos[cual]["archivo"], activa)
        except OSError as error:
            raise ValueError("No se pudo cambiar la LoRA: puede estar en uso. Probá cuando termine la generación.") from error
        liberar()
        _copiar(job / "comparar" / cual / "muestra.png", job / "muestra.png")
    for entry in library.characters():
        if any(x.get("nombre") == activa.name for x in entry.get("loras") or []):
            entry = {**entry, "loras": [{**x, "fuerza": datos[cual]["fuerza"]} if x.get("nombre") == activa.name else x
                                        for x in entry["loras"]]}
            library.save_character(entry)
    _escribir(job / "resultado.json", {**result, "elegida": cual, "fuerza": datos[cual]["fuerza"], "muestra": "muestra.png",
                                       "contra_anterior": {**result["contra_anterior"], "fuerza_nueva": datos["nueva"]["fuerza"]}})
    return comparacion(job, carpeta_loras, ultimo)
