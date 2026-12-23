"""Reconocer personajes por parecido visual, también los poco conocidos que ningún etiquetador sabe nombrar.

Usa CCIP (deepghs/ccip_onnx): convierte una imagen en un vector y dos imágenes del mismo personaje quedan a
menos de UMBRAL de distancia, aunque sean de dibujantes distintos. La galería son los retratos oficiales de los
personajes de los animes más populares de AniList, que existen hasta para los secundarios: con un retrato basta.
Corre con el Python de ComfyUI.

Como módulo lo usa identificar_imagen.py. Como programa arma o completa la galería en segundo plano, de la serie
más popular a la menos, guardando cada tanto, así que se puede cortar y retomar:
  python galeria_ccip.py --herramientas <carpeta> [--hasta 2000]
"""
import argparse
import concurrent.futures as cf
import io
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

REPO = "deepghs/ccip_onnx"
VARIANTE = "ccip-caformer-24-randaug-pruned"
ANILIST = "https://graphql.anilist.co"
UA = {"User-Agent": "KizunaImageForge", "Content-Type": "application/json", "Accept": "application/json"}
POR_PAGINA = 50
POR_SERIE = 20
HASTA = 2000          # series de AniList, de la más popular a la menos
CONSULTA = """query($p:Int){Page(page:$p,perPage:%d){pageInfo{hasNextPage}
media(type:ANIME,sort:POPULARITY_DESC){id title{romaji english}
characters(perPage:%d,sort:[ROLE,RELEVANCE,ID]){edges{role node{id name{full native alternative} image{large}}}}}}}"""
CONSULTA = CONSULTA % (POR_PAGINA, POR_SERIE)


def carpeta_de(herramientas):
    return Path(herramientas) / "modelos" / "ccip"


def avisar(texto):
    print("ETAPA " + texto, flush=True)


class Ccip:
    """El modelo: 384 px estirados, normalización CLIP; la distancia es (1 − coseno) / 2."""

    def __init__(self, carpeta, liviano=False):
        import onnxruntime as ort
        carpeta.mkdir(parents=True, exist_ok=True)
        modelo, metricas = carpeta / "model_feat.onnx", carpeta / "metrics.json"
        if not (modelo.is_file() and metricas.is_file()):
            avisar("Descargando el reconocedor de parecido CCIP (una sola vez, 150 MB)…")
            import shutil
            import tempfile
            from huggingface_hub import hf_hub_download
            with tempfile.TemporaryDirectory(dir=carpeta) as tmp:
                for archivo in (metricas, modelo):
                    shutil.move(hf_hub_download(REPO, f"{VARIANTE}/{archivo.name}", local_dir=tmp), archivo)
        self.umbral = float(json.loads(metricas.read_text(encoding="utf-8"))["threshold"])
        proveedores = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in ort.get_available_providers()]
        opciones = ort.SessionOptions()
        if liviano:   # armando la galería en segundo plano: la mitad de los núcleos, para no trabar la PC
            opciones.intra_op_num_threads = max(2, (os.cpu_count() or 4) // 2)
        from memoria_modelos import Sesion
        self.sesion = Sesion(ort.InferenceSession(str(modelo), opciones, providers=proveedores), modelo)

    def vectores(self, imagenes):
        """Vectores normalizados (float32) de una lista de imágenes PIL o arreglos RGB."""
        import numpy as np
        from PIL import Image
        lote = []
        for imagen in imagenes:
            if not isinstance(imagen, Image.Image):
                imagen = Image.fromarray(imagen)
            imagen = imagen.convert("RGB").resize((384, 384), Image.Resampling.BILINEAR)
            datos = (np.asarray(imagen, dtype=np.float32) / 255 - (0.48145466, 0.4578275, 0.40821073)) \
                / (0.26862954, 0.26130258, 0.27577711)
            lote.append(datos.transpose(2, 0, 1))
        salida = self.sesion.run(None, {self.sesion.get_inputs()[0].name: np.stack(lote).astype(np.float32)})[0]
        return salida / np.linalg.norm(salida, axis=1, keepdims=True)


class Galeria:
    """«galeria»: retratos de AniList (con id y nombre de AniList). «aprendidos»: imágenes verificadas de
    personajes con su etiqueta de Danbooru (los datasets que arma el programa y el banco de pruebas)."""

    def __init__(self, carpeta, nombre="galeria"):
        import numpy as np
        self.carpeta = carpeta
        self.indice_archivo = carpeta / f"{nombre}.json"
        self.vectores_archivo = carpeta / f"{nombre}.npy"
        self.indice = {"series": 0, "completa": False, "personajes": []}
        self.vectores = np.zeros((0, 768), dtype=np.float16)
        if self.indice_archivo.is_file() and self.vectores_archivo.is_file():
            try:
                indice = json.loads(self.indice_archivo.read_text(encoding="utf-8"))
                vectores = np.load(self.vectores_archivo)
                comun = min(len(vectores), len(indice["personajes"]))   # solo crece: si se leyó a mitad de
                indice["personajes"] = indice["personajes"][:comun]      # un guardado, la parte común vale
                self.indice, self.vectores = indice, vectores[:comun]
            except (OSError, ValueError, KeyError):
                pass

    def __len__(self):
        return len(self.indice["personajes"])

    def guardar(self):
        import numpy as np
        temporal = self.vectores_archivo.with_suffix(".tmp.npy")
        np.save(temporal, self.vectores)
        os.replace(temporal, self.vectores_archivo)
        temporal = self.indice_archivo.with_suffix(".tmp")
        temporal.write_text(json.dumps(self.indice, ensure_ascii=False), encoding="utf-8")
        os.replace(temporal, self.indice_archivo)

    def parecidos(self, vectores, cuantos=8):
        """Los personajes más parecidos a cualquiera de los vectores: [{id, nombre, ..., distancia}]."""
        import numpy as np
        if not len(self):
            return []
        distancias = ((1 - vectores.astype(np.float32) @ self.vectores.astype(np.float32).T) / 2).min(axis=0)
        salida = []
        for i in np.argsort(distancias)[:cuantos]:
            datos = dict(self.indice["personajes"][int(i)])
            datos["distancia"] = round(float(distancias[i]), 4)
            salida.append(datos)
        return salida


def parecidos(carpeta, vectores, cuantos=8):
    """Lo más parecido entre la galería y lo aprendido, un personaje una sola vez (su mejor distancia)."""
    juntos, vistos = [], set()
    for nombre in ("aprendidos", "galeria"):
        juntos += Galeria(carpeta, nombre).parecidos(vectores, cuantos * 4)
    salida = []
    for datos in sorted(juntos, key=lambda d: d["distancia"]):
        clave = datos.get("etiqueta") or datos.get("id")
        if clave not in vistos:
            vistos.add(clave)
            salida.append(datos)
    return salida[:cuantos]


POR_ETIQUETA = 16   # imágenes aprendidas por personaje: las más nuevas


def sin_intrusos(vectores, conocidos, umbral):
    """Quita las imágenes que no son del personaje: en las búsquedas por etiqueta (y más en Pinterest o Bing)
    se cuelan otros personajes de la serie, grupos recortados mal o fan-art que no se le parece. CCIP separa
    personajes y no trajes, así que una imagen buena queda cerca de la mayoría del grupo (lo nuevo más lo ya
    aprendido de esa etiqueta); la que tiene su distancia mediana al resto por encima del umbral del modelo es de
    otro personaje. Con menos de tres para comparar no se puede votar y pasan todas."""
    import numpy as np
    todos = np.concatenate([vectores, conocidos]).astype(np.float32) if len(conocidos) else vectores.astype(np.float32)
    if len(todos) < 3:
        return vectores
    distancias = (1 - todos @ todos.T) / 2
    np.fill_diagonal(distancias, np.nan)
    medianas = np.nanmedian(distancias, axis=1)[:len(vectores)]
    return vectores[medianas <= umbral]


def aprender(carpeta, ccip, etiqueta, nombre, serie, imagenes):
    """Suma imágenes verificadas de un personaje (su etiqueta de Danbooru) a lo aprendido."""
    import numpy as np
    vectores = ccip.vectores(imagenes).astype(np.float16)
    aprendidos = Galeria(carpeta, "aprendidos")
    viejos = [i for i, p in enumerate(aprendidos.indice["personajes"]) if p.get("etiqueta") == etiqueta]
    vectores = sin_intrusos(vectores, aprendidos.vectores[viejos], ccip.umbral)
    if not len(vectores):
        return 0
    sobran = set(viejos[:max(0, len(viejos) + len(vectores) - POR_ETIQUETA)])
    quedan = [i for i in range(len(aprendidos)) if i not in sobran]
    aprendidos.indice["personajes"] = [aprendidos.indice["personajes"][i] for i in quedan] +         [{"etiqueta": etiqueta, "nombre": nombre, "serie": serie} for _ in vectores][-POR_ETIQUETA:]
    aprendidos.vectores = np.concatenate([aprendidos.vectores[quedan], vectores[-POR_ETIQUETA:]])
    aprendidos.guardar()
    return len(vectores)


def anilist(pagina):
    pedido = urllib.request.Request(ANILIST, data=json.dumps({"query": CONSULTA, "variables": {"p": pagina}}).encode(),
                                    headers=UA)
    for intento in range(6):
        try:
            with urllib.request.urlopen(pedido, timeout=60) as respuesta:
                return json.load(respuesta)["data"]["Page"]
        except urllib.error.HTTPError as error:
            espera = int(error.headers.get("Retry-After") or 0) if error.code == 429 else 0
            time.sleep(max(espera, 5 * (intento + 1)))
        except (OSError, ValueError):
            time.sleep(5 * (intento + 1))
    raise OSError("AniList no responde")


def bajar(url):
    from PIL import Image
    for intento in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "KizunaImageForge"}),
                                        timeout=40) as respuesta:
                imagen = Image.open(io.BytesIO(respuesta.read()))
                imagen.load()
                return imagen
        except (OSError, ValueError):
            time.sleep(2 * (intento + 1))
    return None


def construir(herramientas, hasta=HASTA):
    import numpy as np
    carpeta = carpeta_de(herramientas)
    ccip = Ccip(carpeta, liviano=True)
    galeria = Galeria(carpeta)
    vistos = {p["id"] for p in galeria.indice["personajes"]}
    pagina = galeria.indice["series"] // POR_PAGINA + 1
    with cf.ThreadPoolExecutor(8) as hilos:
        while galeria.indice["series"] < hasta:
            datos = anilist(pagina)
            nuevos = []
            for serie in datos["media"]:
                titulo = serie["title"]["romaji"] or serie["title"]["english"] or ""
                for borde in serie["characters"]["edges"]:
                    nodo = borde["node"]
                    url = (nodo.get("image") or {}).get("large") or ""
                    if nodo["id"] in vistos or not url or "default" in url.rsplit("/", 1)[-1]:
                        continue
                    vistos.add(nodo["id"])
                    nombre = nodo["name"]
                    nuevos.append(({"id": nodo["id"], "nombre": nombre["full"] or "", "nativo": nombre["native"] or "",
                                    "otros": [a for a in nombre.get("alternative") or [] if a][:3],
                                    "serie": titulo, "serie_en": serie["title"]["english"] or "",
                                    "rol": borde["role"]}, url))
            imagenes = list(hilos.map(lambda n: bajar(n[1]), nuevos))
            listos = [(n, im) for (n, _), im in zip(nuevos, imagenes) if im is not None]
            for i in range(0, len(listos), 16):
                lote = listos[i:i + 16]
                vectores = ccip.vectores([im for _, im in lote]).astype(np.float16)
                galeria.vectores = np.concatenate([galeria.vectores, vectores])
                galeria.indice["personajes"] += [n for n, _ in lote]
            galeria.indice["series"] += len(datos["media"])
            galeria.indice["completa"] = not datos["pageInfo"]["hasNextPage"]
            galeria.guardar()
            avisar(f"Galería de parecidos: {galeria.indice['series']} series, {len(galeria)} personajes")
            if galeria.indice["completa"]:
                break
            pagina += 1
            time.sleep(2.5)   # AniList pide no más de 30 pedidos por minuto
    galeria.indice["hasta"] = hasta
    galeria.guardar()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--herramientas", required=True)
    parser.add_argument("--hasta", type=int, default=HASTA)
    parser.add_argument("--aprender", help="carpeta de imágenes verificadas de un personaje")
    parser.add_argument("--etiqueta", default="")
    parser.add_argument("--nombre", default="")
    parser.add_argument("--serie", default="")
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import video_dataset as vd
    if args.aprender:
        vd.preparar_librerias(Path(args.herramientas) / "lib")
        from PIL import Image
        # Lo más fiel primero (18-12-2026): fotogramas del video y capturas del anime, después lo oficial y al final el
        # fan art; antes entraban las 16 primeras por orden alfabético («captura-», «danbooru-»…).
        def prioridad(p):
            nombre = p.stem.lower()
            return (0 if nombre.startswith(("video-", "captura-", "oficial-anime", "oficial-web-")) else
                    1 if nombre.startswith(("oficial-", "referencia-")) else 2, nombre)
        archivos = sorted((p for p in Path(args.aprender).iterdir()
                           if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and not p.stem.lower().startswith("hoja")),
                          key=prioridad)[:POR_ETIQUETA * 2]
        # Con el segmentador, cada imagen se recorta a su figura mayor: el fondo y otra persona no entran al vector.
        try:
            import segmentar
            segmentador = segmentar.Segmentador(segmentar.carpeta_de(args.herramientas), liviano=True)
        except Exception:  # noqa: BLE001 — sin el modelo se aprende la imagen entera, como antes
            segmentador = None
        imagenes = []
        for archivo in archivos:
            try:
                with Image.open(archivo) as imagen:
                    rgb = imagen.convert("RGB")
            except OSError:
                continue
            if segmentador is not None:
                try:
                    import numpy as np
                    datos = segmentar.analizar(segmentador.mascara(rgb))
                    if datos["figuras"] != 1:
                        continue   # sin figura o con otra persona: no se sabe cuál es, no se aprende
                    rgb = Image.fromarray(segmentar.recortar(np.asarray(rgb), datos["cajas"][0]))
                except Exception:  # noqa: BLE001
                    pass
            imagenes.append(rgb)
            if len(imagenes) >= POR_ETIQUETA:
                break
        cuantas = aprender(carpeta_de(args.herramientas), Ccip(carpeta_de(args.herramientas), liviano=True),
                           args.etiqueta, args.nombre, args.serie, imagenes) if imagenes and args.etiqueta else 0
        print("RESULTADO " + json.dumps({"ok": bool(cuantas), "aprendidas": cuantas}), flush=True)
        return
    carpeta = carpeta_de(args.herramientas)
    carpeta.mkdir(parents=True, exist_ok=True)
    candado = open(carpeta / "armando.lock", "a+b")   # una sola galería armándose a la vez
    try:
        import msvcrt
        candado.seek(0)
        msvcrt.locking(candado.fileno(), msvcrt.LK_NBLCK, 1)
    except ImportError:
        pass
    except OSError:
        print("RESULTADO " + json.dumps({"ok": False, "error": "Ya se está armando la galería."}), flush=True)
        return
    vd.preparar_librerias(Path(args.herramientas) / "lib")
    construir(args.herramientas, args.hasta)
    print("RESULTADO " + json.dumps({"ok": True}), flush=True)


if __name__ == "__main__":
    main()
