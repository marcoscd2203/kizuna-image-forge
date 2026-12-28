"""Mide, sin reentrenar, hasta qué fuerza cada LoRA de Anima ya hecha deja cambiarle el diseño (obediencia.py).

uso: python medir_loras.py --comfy <carpeta de main.py> --datos <carpeta datos> [--solo Nombre] [--minutos 60] [--listar]
Saltea las medidas y las que no son de Anima. Frena si empieza un entrenamiento o se generan imágenes.
"""
import argparse
import gc
import json
import os
import sys
import time
import types
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # el Python del motor no suma la carpeta del script

TURBO = "anima-turbo-v1.1.safetensors"


def ocupado(datos, puerto):
    if (datos / "entrenando.json").exists():
        return True
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/queue", timeout=5) as r:
            cola = json.load(r)
        return bool(cola["queue_running"] or cola["queue_pending"])
    except (OSError, ValueError, KeyError):
        return False


def pendientes(datos, loras, solo="", rehacer=False):
    """[(ficha, archivo, fuerza)] de Anima sin medir. Una LoRA que usan dos fichas se mide una vez."""
    import obediencia
    fichas = json.loads((datos / "personajes.json").read_text(encoding="utf-8-sig"))
    salida, vistas = [], set()
    for f in fichas:
        for item in (f.get("loras") or [])[:1]:   # la primera es la del personaje
            archivo = loras / str(item.get("nombre") or "")
            if archivo in vistas or not archivo.is_file() or solo and solo.lower() not in f["nombre"].lower():
                continue
            vistas.add(archivo)
            try:
                _, cabeza = obediencia._cabecera(archivo)
            except (OSError, ValueError):
                continue
            if any(k.startswith("diffusion_model.blocks.") for k in cabeza) and (rehacer or not obediencia.leer(archivo)):
                salida.append((f, archivo, float(item.get("fuerza") or 1.0)))
    return salida


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--comfy", required=True)
    a.add_argument("--datos", required=True)
    a.add_argument("--solo", default="")
    a.add_argument("--minutos", type=float, default=60)
    a.add_argument("--puerto", type=int, default=8188)
    a.add_argument("--rehacer", action="store_true", help="medir también las ya medidas")
    a.add_argument("--listar", action="store_true")
    o = a.parse_args()
    datos, comfy = Path(o.datos).resolve(), Path(o.comfy).resolve()
    lista = pendientes(datos, comfy / "models" / "loras", o.solo, o.rehacer)
    print(f"{len(lista)} LoRA sin medir: " + ", ".join(f["nombre"] for f, _, _ in lista), flush=True)
    if o.listar or not lista:
        return
    if ocupado(datos, o.puerto):
        print("La placa está ocupada: no se mide nada.", flush=True)
        return
    os.environ["KIF_DATOS"] = str(datos)
    sys.argv = [sys.argv[0]]
    sys.path.insert(0, str(comfy))
    os.chdir(comfy)
    import torch
    import comfy.model_management as memoria
    import comfy.sd
    import comfy.utils
    import nodes
    import entrenar_lora as el
    import obediencia
    wd = el.etiquetador_wd(types.SimpleNamespace(trabajo=str(datos / "entrenamientos" / "medir")))
    fin = time.time() + o.minutos * 60
    with el.pintar_rapido(), torch.inference_mode():
        clip = nodes.CLIPLoader().load_clip("qwen_3_06b_base.safetensors")[0]
        base = nodes.UNETLoader().load_unet(TURBO, "default")[0]
        vae = nodes.VAELoader().load_vae("qwen_image_vae.safetensors")[0]

        def codificar(texto):
            return nodes.CLIPTextEncode().encode(clip, el.para_anima(texto))[0]
        negativo = codificar("worst quality, low quality")
        for ficha, archivo, fuerza in lista:
            if time.time() > fin or ocupado(datos, o.puerto):
                print("Se frena acá: se acabó el tiempo o la placa está ocupada.", flush=True)
                break
            partes = [t.strip() for t in ficha["positivo"].split(",") if t.strip()]
            sujeto = next((t for t in partes if t.lower() in ("1girl", "1boy", "1other")), "1girl")
            rasgos = [t for t in partes if t.lower() not in ("1girl", "1boy", "1other", "adult", "solo")]
            pruebas = obediencia.pruebas(rasgos, [t.strip() for t in ficha["ropa"].split(",") if t.strip()])
            textos = [codificar(f"masterpiece, best quality, score_7, {sujeto}, solo, adult, " + ", ".join(p[1])) for p in pruebas]
            lora, cache = comfy.utils.load_torch_file(str(archivo), safe_load=True), {}

            def pintar(f, i):
                if f not in cache:
                    cache.clear()
                    cache[f] = comfy.sd.load_lora_for_models(base, None, lora, f, 0)[0]
                latente = {"samples": torch.zeros([1, 16, 152, 104], device=memoria.intermediate_device())}
                salida = vae.decode(nodes.common_ksampler(cache[f], 11 + i, 10, 1.0, "er_sde", "simple", textos[i], negativo,
                                                          latente, denoise=1.0)[0]["samples"])
                while salida.ndim > 4:
                    salida = salida.reshape(-1, *salida.shape[-3:])
                return (salida[0].clamp(0, 1) * 255).round().to(torch.uint8).cpu().numpy()
            try:
                valor = obediencia.medir(pintar, wd, pruebas, fuerza, lambda t: None)
                cache.clear()
                lora = None
                gc.collect()
                fecha = archivo.stat()
                obediencia.guardar(archivo, valor)
                os.utime(archivo, ns=(fecha.st_atime_ns, fecha.st_mtime_ns + 1_000_000))   # la fecha de entrenada no cambia
                el.comprimir(archivo)
                print(f"{ficha['nombre']}: {obediencia.en_palabras(valor)} (la ficha usa {fuerza:.2f})", flush=True)
            except Exception as error:  # noqa: BLE001 — una LoRA rara no frena a las demás
                print(f"{ficha['nombre']}: no se pudo medir ({type(error).__name__}: {str(error)[:120]})", flush=True)


if __name__ == "__main__":
    main()
