"""Personaje express: búsqueda y descarga de LoRA y modelos en Civitai, Hugging Face y LoRA AI.

Solo usa la biblioteca estándar para que sirva al escritorio y al puente del celular.
Los textos de las fuentes son datos de terceros: la interfaz los muestra siempre como texto plano.
"""
import hashlib
import json
import math
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

AGENT = "KizunaImageForge"
CIVITAI = "https://civitai.com/api/v1/models"
CIVITAI_PAGE = "https://civitai.com/models/{id}?modelVersionId={version}"
HF = "https://huggingface.co"
LORAAI = "https://loraai.io/api/loras"
SEARCH_PAGES = {
    "civitai": "https://civitai.com/search/models?query={}",
    "huggingface": "https://huggingface.co/models?other=lora&search={}",
    "tensorart": "https://tensor.art/search?keyword={}",
    "loraai": "https://loraai.io/es/loras?q={}",
}
SOURCES = {"civitai": "Civitai", "huggingface": "Hugging Face", "loraai": "LoRA AI", "tensorart": "Tensor.Art"}
KINDS = ("LORA", "Checkpoint")
# Valores de baseModel de Civitai que sirven en la app.
CIVITAI_BASES = ("Anima",)
DOWNLOAD_HOSTS = ("civitai.com", "huggingface.co")
IMAGE_HOSTS = ("image.civitai.com",)
EXTENSIONS = (".safetensors", ".sft")
SIDECAR = ".civitai.json"
IMAGE_LIMIT = 15_000_000
LORA_LIMIT = 2_000_000_000
MAX_TAGS = 40


class ExpressError(Exception):
    pass


class _SafeRedirect(HTTPRedirectHandler):
    """Sigue redirecciones sin llevar la clave de Civitai a otros dominios (CDN de descargas)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urlparse(newurl).hostname != urlparse(req.full_url).hostname:
            new.remove_header("Authorization")
        return new


_opener = build_opener(_SafeRedirect)


def _host_allowed(url, hosts):
    host = (urlparse(url).hostname or "").lower()
    return urlparse(url).scheme == "https" and any(host == item or host.endswith("." + item) for item in hosts)


def _open(url, key="", timeout=20):
    headers = {"User-Agent": AGENT, "Accept": "application/json, */*"}
    if key and _host_allowed(url, ("civitai.com",)):
        headers["Authorization"] = f"Bearer {key}"
    return _opener.open(Request(url, headers=headers), timeout=timeout)


def _json(url, params=None, key="", timeout=20):
    if params:
        url += "?" + urlencode(params, doseq=True)
    try:
        with _open(url, key, timeout) as response:
            return json.loads(response.read(8_000_000))
    except HTTPError as error:
        if error.code in (401, 403) and "civitai" in url:
            raise ExpressError("Civitai rechazó la clave de API. Revisala en Ajustes.") from error
        raise ExpressError(f"{_site(url)} respondió con un error ({error.code}).") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ExpressError(f"No se pudo conectar con {_site(url)}.") from error
    except ValueError as error:
        raise ExpressError(f"{_site(url)} devolvió una respuesta inválida.") from error


def _site(url):
    host = urlparse(url).hostname or ""
    return next((name for key, name in (("civitai", "Civitai"), ("huggingface", "Hugging Face"),
                                         ("loraai", "LoRA AI"), ("tensor", "Tensor.Art")) if key in host), host)


def _text(value, limit=300):
    """Texto de terceros: sin caracteres de control y con largo acotado."""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(value or "")).strip()
    return text[:limit]


def _words(text):
    return set(re.findall(r"[^\W_]+", str(text).casefold()))


def family_of_base(base):
    base = str(base or "").lower()
    if "anima" in base:
        return "anima"
    return ""


def search_page(source, query):
    return SEARCH_PAGES[source].format(quote(query.strip()))


# Civitai ---------------------------------------------------------------------------
def _civitai_results(model, kind, family, source="civitai"):
    """Una entrada por familia compatible: la versión más nueva de cada base."""
    results, seen = [], set()
    for version in model.get("modelVersions") or []:
        base = str(version.get("baseModel", ""))
        fam = family_of_base(base)
        if not fam or (family and fam != family) or fam in seen:
            continue
        files = [item for item in version.get("files") or []
                 if item.get("type") == "Model" and str(item.get("name", "")).lower().endswith(EXTENSIONS)]
        chosen = next((item for item in files if item.get("primary")), files[0] if files else None)
        if not chosen or not _host_allowed(str(chosen.get("downloadUrl", "")), ("civitai.com",)):
            continue
        seen.add(fam)
        images = [str(image.get("url")) for image in version.get("images") or []
                  if image.get("type", "image") == "image"
                  and _host_allowed(str(image.get("url", "")), IMAGE_HOSTS)]
        results.append({
            "fuente": source, "id": f"civitai:{version.get('id')}", "nombre": _text(model.get("name"), 160),
            "autor": _text((model.get("creator") or {}).get("username"), 80),
            "version": _text(version.get("name"), 80), "base": _text(base, 60), "familia": fam, "tipo": kind,
            "archivo": _text(Path(str(chosen["name"])).name, 180),
            "tamano": int(float(chosen.get("sizeKB") or 0) * 1024),
            "sha256": str((chosen.get("hashes") or {}).get("SHA256", "")).lower(),
            "descarga": str(chosen["downloadUrl"]),
            "pagina": CIVITAI_PAGE.format(id=int(model["id"]), version=int(version["id"])),
            "activacion": [_text(word, 6000) for word in version.get("trainedWords") or [] if _text(word)],
            "imagenes": images[:12],
            "descargas": int((model.get("stats") or {}).get("downloadCount") or 0),
            "valoracion": int((model.get("stats") or {}).get("thumbsUpCount") or 0),
        })
    return results


def search_civitai(query, kind="LORA", family="", key="", limit=20):
    params = [("types", kind), ("limit", str(limit)), ("nsfw", "true"), ("baseModels", list(CIVITAI_BASES))]
    if query.strip():
        params.append(("query", query.strip()))
    else:
        params.append(("sort", "Most Downloaded"))
    data = _json(CIVITAI, params, key)
    results = []
    for model in data.get("items") or []:
        if not str(model.get("id", "")).isdigit():
            continue
        results.extend(_civitai_results(model, kind, family))
    return results


def civitai_model(model_id, kind="LORA", family="", key="", source="civitai"):
    model = _json(f"{CIVITAI}/{int(model_id)}", key=key)
    if str(model.get("type", "")).upper() != kind.upper():
        return []
    return _civitai_results(model, kind, family, source)


# Hugging Face ------------------------------------------------------------------------
REPO = re.compile(r"[\w][\w.-]*/[\w][\w.-]*", re.ASCII)
SHA = re.compile(r"[a-f0-9]{40}")


def _hf_base(model):
    card = model.get("cardData") or {}
    declared = card.get("base_model") or []
    if isinstance(declared, str):
        declared = [declared]
    bases = [str(item).lower() for item in declared]
    bases += [tag.lower() for tag in model.get("tags") or [] if str(tag).startswith("base_model:")]
    joined = " ".join(bases)
    if "anima" in joined:
        return "Anima"
    return "Otro" if bases else ""


def _hf_results(model, query, family):
    repo, revision = str(model.get("id", "")), str(model.get("sha", ""))
    if not REPO.fullmatch(repo) or not SHA.fullmatch(revision):
        return []
    if model.get("private") or model.get("gated") or model.get("disabled"):
        return []
    base = _hf_base(model)
    fam = family_of_base(base)
    if base == "Otro" or (family and fam and fam != family):
        return []
    card = model.get("cardData") or {}
    activation = card.get("instance_prompt") or ""
    words = _words(query)
    results = []
    for entry in model.get("siblings") or []:
        path = str(entry.get("rfilename", ""))
        if not path.lower().endswith(EXTENSIONS) or "\\" in path or any(part in ("", ".", "..") for part in path.split("/")):
            continue
        if words and len(model.get("siblings") or []) > 3 and not words & _words(f"{repo} {path}"):
            continue
        results.append({
            "fuente": "huggingface", "id": f"hf:{repo}:{path}", "nombre": _text(f"{repo} · {Path(path).stem}", 160),
            "autor": _text(repo.split("/")[0], 80), "version": revision[:7], "base": base or "Sin datos",
            "familia": fam, "tipo": "LORA", "archivo": _text(Path(path).name, 180), "tamano": int(entry.get("size") or 0),
            "sha256": "", "descarga": f"{HF}/{repo}/resolve/{revision}/{quote(path)}",
            "pagina": f"{HF}/{repo}/blob/{revision}/{quote(path)}", "repo": repo, "revision": revision, "ruta": path,
            "activacion": [_text(activation, 2000)] if activation else [], "imagenes": [],
            "descargas": int(model.get("downloads") or 0),
        })
    return results[:6]


def search_huggingface(query, kind="LORA", family="", limit=25):
    if kind != "LORA" or not query.strip():
        return []
    variants = {query.strip(), query.strip().replace(" ", "-"), query.strip().replace(" ", "_")}
    models, seen = [], set()
    for text in variants:
        for model in _json(f"{HF}/api/models", {"search": text, "filter": "lora", "full": "true",
                                                 "cardData": "true", "limit": limit}):
            if model.get("id") not in seen:
                seen.add(model.get("id"))
                models.append(model)
    results = []
    for model in models:
        results.extend(_hf_results(model, query, family))
    return results


def _hf_resolve(result):
    """SHA-256 y tamaño publicados por Hugging Face, para verificar la descarga."""
    model = _json(f"{HF}/api/models/{result['repo']}/revision/{result['revision']}", {"blobs": "true"})
    for entry in model.get("siblings") or []:
        if entry.get("rfilename") == result["ruta"]:
            lfs = entry.get("lfs") or {}
            digest = str(lfs.get("sha256") or "").lower()
            if re.fullmatch(r"[a-f0-9]{64}", digest):
                return digest, int(entry.get("size") or lfs.get("size") or 0)
    raise ExpressError("Hugging Face no publica un archivo verificable para esa LoRA.")


# LoRA AI -----------------------------------------------------------------------------
def search_loraai(query, kind="LORA", family="", key="", limit=6):
    """LoRA AI no publica archivos propios: solo se usan las entradas que enlazan a Civitai."""
    if kind != "LORA" or not query.strip():
        return []
    data = _json(LORAAI, {"q": query.strip()})
    results = []
    for item in (data.get("data") or [])[:limit]:
        model_id = item.get("civitai_id") if isinstance(item, dict) else None
        if isinstance(model_id, int) or (isinstance(model_id, str) and model_id.isdigit()):
            try:
                results.extend(civitai_model(int(model_id), kind, family, key, source="loraai"))
            except ExpressError:
                continue
    return results


def search(query, sources=("civitai",), kind="LORA", family="", key=""):
    """Busca en las fuentes elegidas. Devuelve (resultados, errores por fuente)."""
    if kind not in KINDS:
        raise ExpressError("Tipo de modelo inválido.")
    functions = {"civitai": lambda: search_civitai(query, kind, family, key),
                 "huggingface": lambda: search_huggingface(query, kind, family),
                 "loraai": lambda: search_loraai(query, kind, family, key)}
    results, errors, seen = [], {}, set()
    for source in sources:
        if source not in functions:
            continue
        try:
            found = functions[source]()
        except ExpressError as error:
            errors[source] = str(error)
            continue
        for item in found:
            if item["id"] not in seen:
                seen.add(item["id"])
                results.append(item)
    return recommend(results, query), errors


# Recomendación -----------------------------------------------------------------------
PACK = re.compile(r"\b(pack|collection|characters|girls|multi|all)\b|\bx\d+\b")
VARIANT = {"inverse", "inverted", "alter", "alt", "lingerie", "swimsuit", "bikini", "collabo", "nsfw", "nude",
           "cosplay", "genderswap", "older", "younger", "child", "loli", "chibi", "pregnant", "maid"}


def _score(result, name, series):
    """Qué tan fiel y confiable promete ser la LoRA para ese personaje. Devuelve (puntaje, motivos)."""
    title = _words(f"{result['nombre']} {result.get('version', '')}")
    activation = _words(" ".join(result.get("activacion") or []))
    score, reasons = 0.0, []
    if name and name <= title:
        score += 4
        reasons.append("es ese personaje")
    elif name and name <= activation:
        score += 2
        reasons.append("lo nombra en la activación")
    elif name & (title | activation):
        score += 1
    elif name:
        score -= 4
    if series and series & title:
        score += 0.5
    if PACK.search(result["nombre"].casefold()):
        score -= 3          # paquete de varios personajes: cada uno sale menos parecido
    if (title & VARIANT) - name - series:
        score -= 1.5        # variante (traje de baño, versión inversa, colaboración): no es el diseño base
    if result.get("familia") == "anima":
        score += 2
        reasons.append("hecha para Anima")
    tags = [tag for chunk in result.get("activacion") or [] for tag in chunk.split(",") if tag.strip()]
    if len(tags) >= 4:
        score += 1
        reasons.append("trae rasgos y traje")
    elif tags:
        score += 0.5
    if result["fuente"] == "huggingface":
        score -= 1          # sin vistas previas ni estadísticas comparables
    downloads, likes = result.get("descargas", 0), result.get("valoracion", 0)
    score += math.log10(downloads + 1) + 0.7 * math.log10(likes + 1)
    if downloads:
        reasons.append(f"{downloads:,} descargas".replace(",", "."))
    return score, reasons


def recommend(results, query):
    """Ordena de la más recomendada a la menos y marca la primera («recomendada» y su «motivo»)."""
    query = str(query or "")
    base, _, rest = query.partition("(")
    name, series = _words(base), _words(rest)
    scored = []
    for result in results:
        score, reasons = _score(result, name, series)
        result["puntaje"] = round(score, 2)
        result["recomendada"] = False
        result["motivo"] = ", ".join(reasons)
        scored.append((score, result))
    scored.sort(key=lambda item: -item[0])
    ordered = [result for _score_, result in scored]
    if ordered and ordered[0]["puntaje"] > 0:
        ordered[0]["recomendada"] = True
    return ordered


# Descargas ---------------------------------------------------------------------------
def safe_filename(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(str(name)).name).strip(" .")
    if not name.lower().endswith(EXTENSIONS) or len(name) > 180:
        raise ExpressError("El archivo del modelo tiene un nombre inválido.")
    return name


def target_folder(result, models_dir):
    sub = "loras" if result["tipo"] == "LORA" else "diffusion_models"
    return Path(models_dir) / sub


def installed(result, models_dir):
    path = target_folder(result, models_dir) / safe_filename(result["archivo"])
    return path if path.is_file() else None


def download(result, models_dir, key="", progress=None, cancel=None):
    """Descarga y verifica el archivo; deja al lado un .civitai.json con su base y su fuente."""
    if not models_dir or not Path(models_dir).is_dir():
        raise ExpressError("No se encontró la carpeta models de ComfyUI. Configurá el motor primero.")
    url = str(result.get("descarga", ""))
    if not _host_allowed(url, DOWNLOAD_HOSTS):
        raise ExpressError("La descarga no viene de Civitai ni de Hugging Face.")
    expected, size = result.get("sha256", ""), int(result.get("tamano") or 0)
    if result["fuente"] == "huggingface":
        expected, size = _hf_resolve(result)
    if result["tipo"] == "LORA" and size > LORA_LIMIT:
        raise ExpressError("El archivo pesa más de 2 GB: no parece una LoRA. Se canceló la descarga.")
    folder = target_folder(result, models_dir)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / safe_filename(result["archivo"])
    if not target.is_file():
        partial = target.with_name(target.name + ".part")
        digest = hashlib.sha256()
        try:
            with _open(url, key, timeout=60) as response, open(partial, "wb") as out:
                total = int(response.headers.get("Content-Length") or size or 0)
                done = 0
                while True:
                    if cancel is not None and cancel.is_set():
                        raise ExpressError("Descarga cancelada.")
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
        except HTTPError as error:
            partial.unlink(missing_ok=True)
            if error.code in (401, 403) and "civitai" in url:
                raise ExpressError("Civitai pide la clave de API para descargar este archivo. Cargala en Ajustes.") from error
            raise ExpressError(f"La descarga falló ({error.code}).") from error
        except (URLError, TimeoutError, OSError) as error:
            partial.unlink(missing_ok=True)
            raise ExpressError("Se cortó la descarga. Probá de nuevo.") from error
        except ExpressError:
            partial.unlink(missing_ok=True)
            raise
        if expected and digest.hexdigest() != expected.lower():
            partial.unlink(missing_ok=True)
            raise ExpressError("El archivo descargado no coincide con el SHA-256 publicado. Se descartó.")
        partial.replace(target)
    meta = {"base_model": result.get("base", ""), "fuente": SOURCES.get(result["fuente"], result["fuente"]),
            "nombre": result.get("nombre", ""), "version": result.get("version", ""), "autor": result.get("autor", ""),
            "pagina": result.get("pagina", ""), "activacion": result.get("activacion", []), "sha256": expected}
    target.with_name(target.name + SIDECAR).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def sized(url, width):
    """Pide al CDN de Civitai la imagen ya reducida (…/width=N/…) en vez del original."""
    return re.sub(r"/(original=true|width=\d+)/", f"/width={int(width)}/", url, count=1)


def image(url, width=None):
    """Imagen de vista previa (solo del CDN de imágenes de Civitai)."""
    if not _host_allowed(url, IMAGE_HOSTS):
        raise ExpressError("Imagen de origen no permitido.")
    if width:
        url = sized(url, width)
    try:
        with _open(url, timeout=30) as response:
            data = response.read(IMAGE_LIMIT + 1)
    except (HTTPError, URLError, TimeoutError, OSError) as error:
        raise ExpressError("No se pudo descargar la imagen.") from error
    if len(data) > IMAGE_LIMIT:
        raise ExpressError("La imagen es demasiado grande.")
    return data


# Ficha -------------------------------------------------------------------------------
def _split_tags(text):
    tags = []
    for part in re.split(r",", re.sub(r"[()\[\]{}]", ",", text)):
        tag = re.sub(r":\s*-?\d+(\.\d+)?\s*$", "", part).strip(" .\n\t")
        if tag and len(tag) <= 80:
            tags.append(tag)
    return tags


def _unique(tags):
    seen, out = set(), []
    for tag in tags:
        if tag.casefold() not in seen:
            seen.add(tag.casefold())
            out.append(tag)
    return out[:MAX_TAGS]


def _is_outfit(tag):
    return bool(re.search(r"(^|[\s_])outfit$", tag.casefold()))


# Prenda principal de un traje, según su última palabra («armored dress» y «purple dress» son el mismo vestido).
GARMENT_KINDS = {"dress": "dress", "gown": "dress", "sundress": "dress", "uniform": "uniform", "serafuku": "uniform",
                 "blazer": "uniform", "kimono": "kimono", "yukata": "kimono", "hakama": "kimono",
                 "bodysuit": "bodysuit", "plugsuit": "bodysuit", "leotard": "leotard", "armor": "armor",
                 "bikini": "swimsuit", "swimsuit": "swimsuit", "pajamas": "sleepwear", "nightgown": "sleepwear",
                 "maid": "maid", "tracksuit": "sport", "gym": "sport"}


def _garment_kinds(tag):
    """Tipos de prenda principal que nombra una etiqueta («roswaal mansion maid uniform» → maid y uniform)."""
    words = re.split(r"[\s_]+", re.sub(r"\(.*?\)|:[\d.]+", "", tag.casefold()).strip(" ()"))
    return {GARMENT_KINDS[w] for w in words if w in GARMENT_KINDS}


def _first_outfit(tags):
    """Solo el primer traje: corta donde empieza el segundo: «… outfit», o una prenda principal de otro tipo
    (fluxis de Tohka trae el vestido acorazado y el uniforme en la misma parte, sin decir «outfit»)."""
    kept, outfits, kinds = [], 0, set()
    for tag in tags:
        if _is_outfit(tag):
            outfits += 1
            if outfits > 1:
                break
        current = _garment_kinds(tag)
        if current and kinds and not current & kinds and not outfits:
            break
        kinds = kinds or current
        kept.append(tag)
    return kept


def split_activation(activation, query=""):
    """(identidad, ropa) a partir de las palabras de activación.

    Los paquetes de varios personajes se agrupan entre paréntesis: se usa el grupo que nombra al
    buscado y el siguiente como su ropa. Si la activación viene en partes, la primera que lo nombra
    es la identidad y la que sigue, su primer traje.
    """
    words = _words(query)
    groups = re.findall(r"\(([^()]*)\)", ", ".join(activation))
    chunks = groups if len(groups) > 1 else [chunk for chunk in activation if chunk.strip()]
    if not chunks:
        return "", ""
    index = next((i for i, chunk in enumerate(chunks) if words and words <= _words(chunk)), 0)
    ident = _split_tags(chunks[index])
    outfit = _split_tags(chunks[index + 1]) if index + 1 < len(chunks) else []
    # Si la identidad trae también los trajes (todo en una sola parte), se separan.
    marker = next((i for i, tag in enumerate(ident) if i and _is_outfit(tag)), None)
    if marker is None and not outfit:   # todo en una parte sin «outfit»: la ropa empieza en la primera prenda
        marker = next((i for i, tag in enumerate(ident) if i and _garment_kinds(tag)), None)
    if marker is not None:
        ident, outfit = ident[:marker], ident[marker:] + outfit
    return ", ".join(_unique(ident)), ", ".join(_unique(_first_outfit(outfit)))


def identity(activation, query=""):
    return split_activation(activation, query)[0]


COLORS = ("aqua|black|blonde|blue|brown|green|grey|gray|light_blue|light_brown|light_green|light_purple|orange|"
          "pink|purple|red|silver|white|yellow|dark_blue|dark_green|dark_red")
TRAIT_GROUPS = (re.compile(rf"^({COLORS})_hair$"), re.compile(rf"^({COLORS})_eyes$"),
                re.compile(r"^(very_long|long|medium|short|very_short|absurdly_long)_hair$"),
                re.compile(r"^(ponytail|high_ponytail|side_ponytail|twintails|low_twintails|single_braid|twin_braids|"
                           r"braid|hair_bun|double_bun|bob_cut)$"))


def _tag(text):
    return re.sub(r"[\s_]+", "_", re.sub(r"^\(|:[\d.]+\)$|\)$", "", text.strip())).casefold()


def with_traits(positive, name):
    """Suma siempre a la identidad las etiquetas de Danbooru del personaje: su etiqueta, la serie y los rasgos
    de pelo y ojos que más se repiten. Lo que la página de la LoRA ya trae manda: un rasgo de Danbooru no entra
    si la activación ya dice otro del mismo tipo (otro color de pelo, otro largo, otro peinado).

    Sin ellas, una activación que es solo la palabra clave («sysdeep_marin») no le da a Escena nada que
    reemplazar o sostener y la LoRA hace lo que quiere. También se asegura el sujeto y el ancla de edad adulta.
    """
    tags = _split_tags(positive)
    try:
        from puente import refinador
        found = refinador.web_character(name)
    except Exception:
        found = None
    extra = []
    if found:
        tag, series, traits = found
        have = {_tag(t) for t in tags}
        subject = [t for t in traits if t in ("1girl", "1boy")]
        extra = subject[:1] if not have & {"1girl", "1boy", "1other"} else []
        extra += [t for t in (tag, series) if t]
        for trait in traits:
            if trait in ("1girl", "1boy"):
                continue
            group = next((g for g in TRAIT_GROUPS if g.match(trait)), None)
            if group and any(group.match(h) for h in have):
                continue
            extra.append(trait)
    words = {_tag(t) for t in tags + extra}
    if not words & {"adult", "mature_female", "mature_male"}:
        extra.append("adult")
    if not tags and not found:
        return positive
    return ", ".join(_unique(tags + [t.replace("_", " ") for t in extra]))


def draft(result, name="", query=""):
    """Ficha borrador: nombre, identidad, LoRA y notas con la fuente."""
    lora = [{"nombre": safe_filename(result["archivo"]), "fuerza": 0.8}] if result["tipo"] == "LORA" else []
    notes = [f"LoRA — {SOURCES.get(result['fuente'], result['fuente'])} · {result['base']} · {result['pagina']}"]
    if result.get("autor"):
        notes.append(f"Autor: {result['autor']}")
    if result.get("activacion"):
        notes.append("Activación: " + _text(" ".join(result["activacion"]), 1500))
    title = query.strip().title() if query.strip() and query.strip() == query.strip().lower() else query.strip()
    positive, outfit = split_activation(result.get("activacion", []), query or name)
    positive = with_traits(positive, query or name or result["nombre"])
    # La ropa es solo el traje: lo que repite la identidad (palabra clave, color de pelo y ojos) se queda arriba.
    have = {_tag(tag) for tag in _split_tags(positive)}
    outfit = ", ".join(tag for tag in _split_tags(outfit)
                       if _tag(tag) not in have and not any(group.match(_tag(tag)) for group in TRAIT_GROUPS[:2]))
    return {"nombre": _text(name or title or result["nombre"], 80), "positivo": positive, "ropa": outfit,
            "negativo": "", "ropa_negativo": "", "loras": lora, "notas": "\n".join(notes)}
