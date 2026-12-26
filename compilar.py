import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from zipfile import ZipFile
from windows.version import VERSION

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
# La app de PC instalada también lee esta carpeta: cada APK compilada se publica al celular sin reinstalar.
def datos_instalados():
    """La carpeta de datos del programa instalado: <carpeta del programa>\\datos desde 1.6.123; antes, LOCALAPPDATA."""
    try:
        import winreg
        clave = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{D050AA93-E558-4868-86BB-98495445D201}_is1"
        # Instalado como administrador la desinstalación queda en HKLM (también en la vista de 32 bits); si no, en HKCU.
        for raiz, vista in ((winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
                            (winreg.HKEY_CURRENT_USER, 0)):
            try:
                with winreg.OpenKey(raiz, clave, 0, winreg.KEY_READ | vista) as abierta:
                    carpeta = Path(winreg.QueryValueEx(abierta, "Inno Setup: App Path")[0]) / "datos"
                if carpeta.is_dir():
                    return carpeta
            except OSError:
                continue
    except ImportError:
        pass
    return Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "Anime Studio Nuevo"


PUBLICADA = datos_instalados() / "movil"
HERRAMIENTAS = Path(r"F:\Herramientas")

def default_sdk():
    found = os.getenv("ANDROID_HOME") or os.getenv("ANDROID_SDK_ROOT")
    if not found and (HERRAMIENTAS / "android-sdk").is_dir():
        found = HERRAMIENTAS / "android-sdk"
    return found

def default_jdk():
    found = os.getenv("JAVA_HOME")
    if not found:
        found = next((p for p in sorted((HERRAMIENTAS / "jdk").glob("jdk-*"), reverse=True)
                      if (p / "bin/javac.exe").is_file()), None)
    return found

def publish_apk():
    """Copia la APK a la carpeta que lee la app de PC instalada (JSON antes que APK)."""
    source = DIST / "android" / "KizunaImageForge.apk"
    PUBLICADA.mkdir(parents=True, exist_ok=True)
    temporary = PUBLICADA / "KizunaImageForge.apk.tmp"
    shutil.copy2(source, temporary)
    shutil.copy2(source.with_suffix(".json"), PUBLICADA / "KizunaImageForge.json")
    os.replace(temporary, PUBLICADA / "KizunaImageForge.apk")
    for viejo in ("AnimeStudioNuevo.apk", "AnimeStudioNuevo.json"):  # nombre hasta 1.6.40
        (PUBLICADA / viejo).unlink(missing_ok=True)
    print(f"APK publicada para el celular en {PUBLICADA}")

def apk_source_hash():
    """Huella de todo lo que entra en la APK: si cambia sin subir versionCode, los celulares no la reciben."""
    digest = hashlib.sha256()
    folder = ROOT / "android"
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        digest.update(path.relative_to(folder).as_posix().encode("utf-8") + b"\0")
        data = path.read_bytes()
        if path.suffix.lower() in (".java", ".xml", ".json", ".md", ".txt"):
            data = data.replace(b"\r\n", b"\n")   # el mismo código con CRLF o LF (según el worktree) es la misma APK
        digest.update(data)
    return digest.hexdigest()

def built_info():
    try:
        return json.loads((DIST / "android" / "KizunaImageForge.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}

def ensure_apk(sdk, jdk):
    """Un solo compilador: cada compilación de PC compila también la APK con el código actual,
    así el setup nunca lleva una APK vieja."""
    if not (sdk and jdk):
        raise SystemExit("No encuentro el SDK de Android o el JDK para compilar la APK: indicá --sdk y --jdk "
                         f"o dejalos en {HERRAMIENTAS}.")
    before = built_info()
    if apk_al_dia(before):
        print(f"APK {before.get('version')} ({before.get('codigo')}) sin cambios desde la última compilación: se reusa.")
        # por contenido: dos versiones seguidas pueden pesar lo mismo (les pasó a la 2.72 y la 2.73)
        publicada = PUBLICADA / "KizunaImageForge.apk"
        if not publicada.is_file() or publicada.read_bytes() != (DIST / "android" / "KizunaImageForge.apk").read_bytes():
            publish_apk()
        return
    android(sdk, jdk)
    after = built_info()
    if before.get("fuente") and before.get("fuente") != after.get("fuente") and before.get("codigo") == after.get("codigo"):
        print(f"AVISO: la APK cambió pero sigue con versionCode {after.get('codigo')}: "
              "los celulares que ya la tienen no la van a actualizar. Subí versionCode y versionName en "
              "android/AndroidManifest.xml.")

def apk_al_dia(info):
    """¿La APK de dist/ ya es la de este código? Mismo android/, mismo instructivo y mismo versionCode."""
    apk = DIST / "android" / "KizunaImageForge.apk"
    if not apk.is_file() or "--recompilar" in sys.argv:
        return False
    try:
        return (info.get("fuente") == apk_source_hash() and info.get("guia") == guia_hash()
                and int(info.get("codigo", -1)) == version_apk()[1])
    except (OSError, ValueError, AttributeError):
        return False

def guia_hash():
    """Huella del instructivo que va dentro de la APK (texto, capturas y versión de la PC)."""
    digest = hashlib.sha256(VERSION.encode())
    for path in sorted((ROOT / "instalador").glob("instructivo*")) + sorted((ROOT / "instalador" / "instructivo_img").glob("*")):
        if path.is_file():
            digest.update(path.name.encode() + b"\0" + path.read_bytes())
    logo = ROOT / "instalador" / "arte_completo" / "icono_250.png"
    if logo.is_file():
        digest.update(logo.read_bytes())
    return digest.hexdigest()

def enlazar(origen, destino):
    """Copia instantánea: enlace duro si están en el mismo disco (los archivos solo se leen); si no, copia."""
    destino = Path(destino)
    destino.unlink(missing_ok=True)
    try:
        os.link(origen, destino)
    except OSError:
        shutil.copy2(origen, destino)

@contextmanager
def etapa(nombre):
    """Muestra cuánto tardó cada parte de la compilación."""
    inicio = time.perf_counter()
    yield
    print(f"⏱ {nombre}: {time.perf_counter() - inicio:.1f} s", flush=True)

def run(*args):
    subprocess.run([str(arg) for arg in args], check=True, cwd=ROOT)

def compilar_conector():
    """La conexión por internet propia del puente (carpeta «conector», en Go). Se recompila solo si cambió. Con el exe
    van las licencias de las bibliotecas que lleva adentro."""
    fuente, destino = ROOT / "conector", DIST / "conector"
    digest = hashlib.sha256()
    for nombre in ("main.go", "go.mod", "go.sum"):
        digest.update((fuente / nombre).read_bytes().replace(b"\r\n", b"\n"))
    huella, exe = destino.parent / "conector.huella", destino / "KizunaFunnel.exe"
    if exe.is_file() and huella.is_file() and huella.read_text() == digest.hexdigest():
        return destino
    go = shutil.which("go") or r"C:\Program Files\Go\bin\go.exe"
    if not Path(go).is_file():
        raise SystemExit("Falta Go para compilar el conector (https://go.dev/dl).")
    shutil.rmtree(destino, ignore_errors=True)
    destino.mkdir(parents=True)
    entorno = dict(os.environ, CGO_ENABLED="0", GOOS="windows", GOARCH="amd64")
    subprocess.run([go, "build", "-trimpath", "-ldflags", "-s -w -H windowsgui", "-o", str(exe), "."],
                   check=True, cwd=fuente, env=entorno)
    modulos = subprocess.run([go, "list", "-deps", "-f", "{{with .Module}}{{.Path}}|{{.Dir}}{{end}}", "."], check=True,
                             cwd=fuente, env=entorno, capture_output=True, text=True, encoding="utf-8").stdout.split("\n")
    textos = [("Go", Path(go).parent.parent / "LICENSE")]
    for modulo in sorted({m for m in modulos if "|" in m and not m.startswith("kizuna/")}):
        nombre, carpeta = modulo.split("|", 1)
        textos += [(nombre, archivo) for archivo in sorted(Path(carpeta).iterdir())
                   if archivo.is_file() and archivo.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE", "PATENTS"))]
    (destino / "LICENCIAS.txt").write_text("\n\n".join(
        f"===== {nombre} · {archivo.name} =====\n{archivo.read_text(encoding='utf-8', errors='replace')}"
        for nombre, archivo in textos if archivo.is_file()), encoding="utf-8")
    huella.write_text(digest.hexdigest())
    return destino

def windows(sdk=None, jdk=None, con_zip=True):
    with etapa("APK"):
        ensure_apk(sdk, jdk)
    output = DIST / "windows"
    release = output / VERSION
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    version_file = build / "windows-version.txt"
    art = ROOT / "windows" / "arte"
    mobile = build / "movil"
    shutil.rmtree(mobile, ignore_errors=True)
    mobile.mkdir()
    apk = DIST / "android" / "KizunaImageForge.apk"
    if not apk.is_file() or not apk.with_suffix(".json").is_file():
        raise SystemExit("Falta la APK. Compilá antes con: python compilar.py android")
    enlazar(apk, mobile / "KizunaImageForge.apk")
    shutil.copy2(apk.with_suffix(".json"), mobile / "KizunaImageForge.json")
    numeric_version = tuple(map(int, VERSION.split("."))) + (0,)
    version_file.write_text(f"""VSVersionInfo(
    ffi=FixedFileInfo(filevers={numeric_version}, prodvers={numeric_version},
        mask=0x3f, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
    kids=[
        StringFileInfo([StringTable('0C0A04B0', [
            StringStruct('FileDescription', 'Kizuna Image Forge'),
            StringStruct('ProductName', 'Kizuna Image Forge'),
            StringStruct('FileVersion', '{VERSION}'),
            StringStruct('ProductVersion', '{VERSION}')
        ])]),
        VarFileInfo([VarStruct('Translation', [0x0c0a, 1200])])
    ]
)
""", encoding="utf-8")
    with etapa("Conector de internet (Go)"):
        conector = compilar_conector()
    # La carpeta de trabajo (build/windows) se conserva entre compilaciones: PyInstaller solo reanaliza lo que cambió.
    with etapa("Programa de PC (PyInstaller)"):
        run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--onedir", "--uac-admin",
            "--log-level", "WARN",
            "--name", "KizunaImageForge", "--paths", ROOT, "--distpath", release,
            "--workpath", build / "windows", "--specpath", build, "--version-file", version_file,
            "--icon", art / "icon.ico", "--add-data", f"{art};windows/arte",
            "--add-data", f"{mobile};windows/movil",
            "--add-data", f"{conector};conector",
            "--add-data", f"{ROOT / 'entrenador'};entrenador",
            "--add-data", f"{ROOT / 'android' / 'assets' / 'creditos.json'};windows",
            "--add-data", f"{build_guide().parent};windows/ayuda",
            ROOT / "windows" / "__main__.py")
    package = release / "KizunaImageForge"
    shutil.copy2(ROOT / "LEEME.md", package / "LEEME.md")
    zip_viejo = output / f"KizunaImageForge-{VERSION}-Windows.zip"
    zip_viejo.unlink(missing_ok=True)   # nunca un zip de otra compilación de la misma versión
    if con_zip:
        armar_zip()
    anotar_version("pc")

def armar_zip():
    """El zip portátil solo hace falta para la release de GitHub: compilando para esta PC no se arma."""
    output = DIST / "windows"
    with etapa("Zip portátil"):
        shutil.make_archive(str(output / f"KizunaImageForge-{VERSION}-Windows"), "zip",
                            root_dir=output / VERSION, base_dir="KizunaImageForge")

def build_guide():
    """build/ayuda/Instructivo.html: el instructivo con el logo y la versión, para el programa, la APK y el setup."""
    from windows.ayuda import armar
    faltan = []
    guide = armar(ROOT / "instalador" / "instructivo.html",
                  ROOT / "instalador" / "arte_completo" / "icono_250.png", VERSION, faltan)
    for name in faltan:
        print(f"AVISO: falta la captura instalador/instructivo_img/{name}; el instructivo muestra un recuadro "
              "de texto en su lugar.", flush=True)
    target = ROOT / "build" / "ayuda" / "Instructivo.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(guide, encoding="utf-8")
    return target

def find_iscc(iscc=None):
    if not iscc:
        iscc = shutil.which("ISCC.exe")
    if not iscc:
        for base in (os.getenv("LOCALAPPDATA"), os.getenv("ProgramFiles(x86)"), os.getenv("ProgramFiles")):
            if not base:
                continue
            root = Path(base)
            for folder in (root / "Programs", root):
                candidate = folder / "Inno Setup 6" / "ISCC.exe"
                if candidate.is_file():
                    iscc = candidate
                    break
            if iscc:
                break
    if not iscc:
        raise SystemExit("Instalá Inno Setup o indicá --iscc con la ruta a ISCC.exe.")
    return iscc

def stage_setup(fichas=None):
    """build/setup: las fichas de personajes (solo los retratos que usan), las LoRA propias y el instructivo de esta
    versión con el logo adentro. Nada de la configuración, la escena, la galería ni el motor de esta PC."""
    data_dir = datos_instalados()
    source = Path(fichas) if fichas else data_dir / "personajes.json"
    stage = ROOT / "build" / "setup"
    shutil.rmtree(stage, ignore_errors=True)
    portraits = stage / "fichas" / "retratos"
    portraits.mkdir(parents=True)
    # Créditos: página del setup antes de instalar y Creditos.txt en la carpeta del programa.
    sys.path.insert(0, str(ROOT))
    from windows import creditos
    (stage / "Creditos.txt").write_text(creditos.como_texto(version=VERSION), encoding="utf-8-sig")
    # LoRAs propias que viajan con el setup (fichas/loras): el programa las copia a la carpeta de LoRAs del motor
    # apenas se descarga. La ficha conserva la LoRA y su disparador.
    incluidas = ["Romelia-von-Graham.safetensors"]
    entries = [entry for entry in json.loads(source.read_text(encoding="utf-8")) if isinstance(entry, dict)]
    sub = Path("motor", "ComfyUI_windows_portable", "ComfyUI", "models", "loras")
    loras_dir = ROOT / sub if (ROOT / sub).is_dir() else data_dir.parent / sub   # en un worktree, el motor instalado
    (stage / "fichas" / "loras").mkdir()
    for name in incluidas:
        if not (loras_dir / name).is_file():
            raise SystemExit(f"Falta la LoRA {name} en {loras_dir}")
        enlazar(loras_dir / name, stage / "fichas" / "loras" / name)
    for entry in entries:
        entry.pop("creado", None)   # en una PC nueva no son «nuevas»: la marca es de las que se crean ahí
        image = source.parent / "retratos" / entry.get("retrato", "") if entry.get("retrato") else None
        if image and image.is_file():
            enlazar(image, portraits / image.name)
        else:
            entry["retrato"] = ""
    (stage / "fichas" / "personajes.json").write_text(json.dumps(entries, ensure_ascii=False, indent=1),
                                                      encoding="utf-8")
    catalog = lora_catalog(entries, loras_dir, incluidas)
    (stage / "fichas" / "loras.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.copy2(build_guide(), stage / "Instructivo.html")
    print(f"Setup: {len(entries)} fichas, {len(list(portraits.iterdir()))} retratos, "
          f"LoRAs: {', '.join(incluidas)}; catálogo para descargar: {len(catalog)} LoRA "
          f"({sum(item['tamano'] for item in catalog) / 1e9:.1f} GB)")


def lora_catalog(entries, loras_dir, incluidas):
    """De dónde bajar cada LoRA que usan las fichas (sale del .civitai.json de esta PC): en una PC nueva el asistente
    ofrece descargarlas. Solo descargas directas de Civitai, con tamaño y SHA-256 para verificarlas."""
    import re
    import urllib.parse
    users = {}
    for entry in entries:
        for lora in entry.get("loras") or []:
            if isinstance(lora, dict) and lora.get("nombre"):
                users.setdefault(lora["nombre"], []).append(entry.get("nombre", ""))
    catalog = []
    for name, characters in sorted(users.items()):
        archivo, meta_path = loras_dir / name, loras_dir / (name + ".civitai.json")
        if name in incluidas or not archivo.is_file() or not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        url = str(meta.get("download_url") or "")
        if not url:   # las bajadas con Express guardan la página: civitai.com/models/ID?modelVersionId=V
            page = urllib.parse.urlparse(str(meta.get("pagina") or ""))
            version = urllib.parse.parse_qs(page.query).get("modelVersionId", [""])[0]
            if page.hostname == "civitai.com" and version.isdigit():
                url = f"https://civitai.com/api/download/models/{version}"
        if not re.match(r"^https://civitai\.com/api/download/models/\d+", url):
            continue
        page = str(meta.get("pagina") or "")
        if not page and str(meta.get("model_id") or "").isdigit():
            page = f"https://civitai.com/models/{meta['model_id']}?modelVersionId={meta.get('version_id', '')}"
        catalog.append({"archivo": name, "descarga": url, "pagina": page, "sha256": str(meta.get("sha256") or "").lower(),
                        "tamano": archivo.stat().st_size, "nombre": str(meta.get("nombre") or meta.get("name") or name),
                        "base": str(meta.get("base_model") or ""), "fuente": "civitai", "tipo": "LORA",
                        "familia": "", "personajes": sorted(set(characters))})
    return catalog

MARCA_RAPIDO = ROOT / "build" / "setup-rapido.txt"

def setup(iscc, sdk=None, jdk=None, fichas=None, rapido=False):
    """El único setup (usuarios nuevos y actualizaciones): programa, APK, fichas, LoRA propias e instructivo.
    rapido: para instalar en esta PC (--sin-publicar): sin zip y con compresión rápida en varios hilos."""
    iscc = find_iscc(iscc)
    inicio = time.perf_counter()
    windows(sdk, jdk, con_zip=not rapido)
    with etapa("Fichas, LoRA e instructivo"):
        stage_setup(fichas)
    compilar_instalador(iscc, rapido)
    shutil.copy2(ROOT / "build" / "setup" / "Instructivo.html",
                 DIST / "windows" / f"KizunaImageForge-{VERSION}-Instructivo.html")
    print(f"⏱ Setup completo: {time.perf_counter() - inicio:.1f} s")

def compilar_instalador(iscc, rapido):
    with etapa("Instalador (Inno Setup" + (", compresión rápida)" if rapido else ")")):
        run(iscc, "/Q", f"/DAppVersion={VERSION}", *(["/DRapido"] if rapido else []),
            ROOT / "instalador" / "KizunaImageForge.iss")
    if rapido:
        MARCA_RAPIDO.write_text(VERSION, encoding="utf-8")
    else:
        MARCA_RAPIDO.unlink(missing_ok=True)

REPO = "marcoscd2203/kizuna-image-forge"

def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")

def release_notes():
    """instalador/notas/<versión>.md si existe; si no, los commits desde la release anterior."""
    custom = ROOT / "instalador" / "notas" / f"{VERSION}.md"
    if custom.exists():
        return custom.read_text(encoding="utf-8")
    git("fetch", "--tags", "--quiet", "origin")
    tags = [t for t in git("tag", "--list", "v*", "--sort=-v:refname").stdout.split() if t != f"v{VERSION}"]
    span = f"{tags[0]}..HEAD" if tags else "HEAD~20..HEAD"
    subjects = [s for s in git("log", "--no-merges", "--format=%s", span).stdout.splitlines()
                if s and not s.startswith("PENDIENTES")]
    lines = ["Un solo setup para usuarios nuevos y para actualizar: el programa, la app del celular, "
             "las fichas de personajes con retrato y el instructivo de esta versión.",
             "", "Los programas desde la 1.6.38 se actualizan solos a esta versión."]
    if subjects:
        lines += ["", f"Cambios desde la {tags[0][1:]}:" if tags else "Cambios:", *[f"- {s}" for s in subjects]]
    return "\n".join(lines) + "\n"

def publish_release():
    """Sube el setup a GitHub como release Latest: los programas instalados se actualizan solos con él."""
    gh = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
    if not Path(gh).exists():
        raise SystemExit("Falta GitHub CLI (gh) para publicar la release.")
    folder = DIST / "windows"
    # Un setup compilado para esta PC (rápido) se recomprime bien y se le arma el zip antes de subirlo.
    if MARCA_RAPIDO.is_file() and MARCA_RAPIDO.read_text(encoding="utf-8").strip() == VERSION \
            and (ROOT / "build" / "setup" / "fichas").is_dir():
        compilar_instalador(find_iscc(), rapido=False)
    if not (folder / f"KizunaImageForge-{VERSION}-Windows.zip").is_file() and (folder / VERSION / "KizunaImageForge").is_dir():
        armar_zip()
    files = [folder / f"KizunaImageForge-Setup-{VERSION}.exe", folder / f"KizunaImageForge-{VERSION}-Windows.zip",
             folder / f"KizunaImageForge-{VERSION}-Instructivo.html"]
    missing = [f.name for f in files if not f.exists()]
    if missing:
        raise SystemExit(f"Faltan archivos para publicar: {', '.join(missing)}. Compilá con «setup» primero.")
    # Los programas 1.6.38-1.6.40 (Anime Studio Nuevo) solo reconocen el setup con el nombre viejo: va una copia
    # idéntica con ese nombre para que también se actualicen solos.
    legacy = folder / f"AnimeStudioNuevo-Setup-{VERSION}.exe"
    legacy.unlink(missing_ok=True)
    try:
        os.link(files[0], legacy)
    except OSError:
        shutil.copy2(files[0], legacy)
    files.append(legacy)
    if git("status", "--porcelain", "--untracked-files=no").stdout.strip():
        print("Aviso: hay cambios sin commit; la release apunta al último commit.")
    pushed = git("push", "--quiet", "origin", "HEAD:main")
    if pushed.returncode:
        raise SystemExit(f"No pude subir el código a GitHub:\n{pushed.stderr}")
    commit = git("rev-parse", "HEAD").stdout.strip()
    tag = f"v{VERSION}"
    if subprocess.run([gh, "release", "view", tag, "-R", REPO], capture_output=True).returncode == 0:
        # Misma versión recompilada: reemplaza los archivos (el actualizador valida con el tamaño y SHA-256 nuevos).
        # Mientras se suben vuelve a borrador: si no, los programas la ven como Latest con el setup a medio subir
        # y la descarga «se corta» al tocar «Instalar ahora».
        # Si la subida falla, queda en borrador (oculta) hasta volver a publicar.
        run(gh, "release", "edit", tag, "-R", REPO, "--draft=true")
        run(gh, "release", "upload", tag, *files, "-R", REPO, "--clobber")
        run(gh, "release", "edit", tag, "-R", REPO, "--draft=false", "--latest")
    else:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as notes:
            notes.write(release_notes())
        try:
            # Primero como borrador con todos los archivos y recién después Latest: publicada antes de terminar de
            # subir el setup, los programas abiertos la veían, pedían el setup y la descarga «se cortaba» (404).
            run(gh, "release", "create", tag, *files, "-R", REPO, "--target", commit, "--draft",
                "--title", f"Kizuna Image Forge {VERSION}", "--notes-file", notes.name)
            run(gh, "release", "edit", tag, "-R", REPO, "--draft=false", "--latest")
        finally:
            os.unlink(notes.name)
    print(f"Release publicada: https://github.com/{REPO}/releases/tag/{tag}")
    signal_running_program()


def signal_running_program():
    """Le avisa al programa abierto en esta PC que busque la actualización ya, sin esperar la próxima consulta.
    Va por la tubería de instancia única (windows/__main__.py, listen_for_copies); los demás la ven en ≤10 min."""
    try:
        with open(r"\\.\pipe\AnimeStudioNuevo-instancia", "wb", buffering=0) as pipe:
            pipe.write(b"buscar-actualizacion")
    except OSError:
        print("El programa no está abierto en esta PC: verá la versión nueva al abrirse.")
    else:
        print("Aviso enviado al programa abierto: muestra la actualización en unos segundos.")

def instalar_local(esperar=600):
    """Instala en esta PC el setup recién compilado sin el permiso de Windows (UAC): lo deja en
    datos/actualizaciones/locales y le avisa al programa abierto (que corre como administrador), que lo instala cuando
    no hay generación ni entrenamiento. Si el programa está cerrado, lo abre su tarea programada (también
    administrador) y lo instala al arrancar. Espera a que la versión instalada sea esta (hasta «esperar» segundos)."""
    origen = DIST / "windows" / f"KizunaImageForge-Setup-{VERSION}.exe"
    if not origen.is_file():
        raise SystemExit(f"No está compilado el setup de la {VERSION}: corré antes «python compilar.py setup --sin-publicar».")
    instalada = version_pc_instalada()
    if instalada and _numeros(instalada) >= _numeros(VERSION):
        raise SystemExit(f"La PC ya tiene la {instalada}: no se instala la {VERSION} encima.")
    destino = datos_instalados() / "actualizaciones" / "locales"
    destino.mkdir(parents=True, exist_ok=True)
    temporal = destino / (origen.name + ".copiando")
    enlazar(origen, temporal)   # mismo disco: instantáneo en vez de copiar ~220 MB
    os.replace(temporal, destino / origen.name)   # el programa nunca ve un setup a medio copiar
    try:
        with open(r"\\.\pipe\AnimeStudioNuevo-instancia", "wb", buffering=0) as pipe:
            pipe.write(b"instalar-local")
        print(f"Setup {VERSION} entregado al programa abierto: lo instala sin UAC cuando la GPU esté libre.")
    except OSError:
        # Sin «Iniciar con Windows» no existe la tarea del programa: instala la del actualizador, sin abrirlo.
        for tarea in (r"\Kizuna Image Forge", r"\Kizuna Image Forge (actualizador)"):
            abierto = subprocess.run(["schtasks", "/Run", "/TN", tarea], capture_output=True, text=True,
                                     errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if abierto.returncode == 0:
                break
        if abierto.returncode != 0:
            raise SystemExit("El programa está cerrado y no se pudo abrir con su tarea programada: "
                             + (abierto.stderr or abierto.stdout).strip())
        print(f"El programa estaba cerrado: su tarea programada instala la {VERSION}.")
    if not esperar:
        return
    inicio = time.time()
    limite = inicio + esperar
    while time.time() < limite:
        time.sleep(2)
        if version_pc_instalada() == VERSION:
            print(f"Instalada la {VERSION} ({time.time() - inicio:.0f} s).")
            return
    print(f"Todavía no se instaló la {VERSION} (¿se está generando o entrenando?): el programa la instala al quedar libre.")

# Registro de versiones ------------------------------------------------------------------------------------------
# Varias sesiones (worktrees y ramas) compilan e instalan en la misma PC: el 9-12-2026 una instaló 1.6.124 / APK 2.46
# encima de la 1.6.125 / 2.47 de otra y la PC volvió a una versión vieja. Este registro vive en la carpeta .git común
# (la comparten todos los worktrees) y guarda la última versión compilada de cada app con su commit: antes de
# compilar se compara contra él, contra lo instalado en la PC y la APK publicada (y, al publicar, contra GitHub).

def _numeros(version):
    return tuple(int(n) for n in re.findall(r"\d+", str(version)))

def registro_versiones():
    comun = git("rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
    return Path(comun) / "kizuna-versiones.json" if comun else ROOT / "build" / "kizuna-versiones.json"

def leer_registro():
    try:
        return json.loads(registro_versiones().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}

def version_apk():
    manifest = (ROOT / "android/AndroidManifest.xml").read_text(encoding="utf-8")
    return (re.search(r'android:versionName="([^"]+)"', manifest).group(1),
            int(re.search(r'android:versionCode="(\d+)"', manifest).group(1)))

def version_pc_instalada():
    try:
        import winreg
    except ImportError:
        return None
    clave = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{D050AA93-E558-4868-86BB-98495445D201}_is1"
    for raiz, vista in ((winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
                        (winreg.HKEY_CURRENT_USER, 0)):
        try:
            with winreg.OpenKey(raiz, clave, 0, winreg.KEY_READ | vista) as abierta:
                return winreg.QueryValueEx(abierta, "DisplayVersion")[0]
        except OSError:
            continue
    return None

def _contiene(commit):
    """¿El código de este commit ya está en HEAD? (mismo commit o antepasado)."""
    return bool(commit) and git("merge-base", "--is-ancestor", commit, "HEAD").returncode == 0

def comprobar_versiones(apps, publicar=False):
    """Frena la compilación si pisaría una versión más nueva o el mismo número con otro código.
    apps: {"pc", "apk"}. Se salta con --forzar."""
    problemas = []
    registro = leer_registro()
    nombre_apk, codigo_apk = version_apk()
    actual = {"pc": (VERSION, _numeros(VERSION)), "apk": (nombre_apk, (codigo_apk,))}
    for app in apps:
        texto, numero = actual[app]
        ultima = registro.get(app)
        if not ultima:
            continue
        numero_ultimo = _numeros(ultima["version"]) if app == "pc" else (int(ultima.get("codigo", 0)),)
        donde = f"{ultima.get('rama', '?')} @ {ultima.get('commit', '?')[:8]} ({ultima.get('fecha', '?')})"
        if numero_ultimo > numero:
            problemas.append(f"{app.upper()}: la última compilada es {ultima['version']} desde {donde}; "
                             f"esta es {texto}, más vieja. Integrá esa rama y subí el número por encima.")
        elif not _contiene(ultima.get("commit")):
            if numero_ultimo == numero:
                problemas.append(f"{app.upper()}: {texto} ya se compiló desde otro código ({donde}). Mismo número con "
                                 "cambios distintos: integrá esa rama y subí el número.")
            else:
                print(f"AVISO {app.upper()}: la última compilada ({ultima['version']}, {donde}) no está en esta rama. "
                      "Revisá que sus cambios no se pierdan.")
    instalada = version_pc_instalada()
    if "pc" in apps:
        if instalada and _numeros(instalada) > actual["pc"][1]:
            problemas.append(f"PC: la instalada es {instalada} y esta es {VERSION}: el setup la bajaría de versión.")
    if "apk" in apps:
        try:
            publicada = json.loads((PUBLICADA / "KizunaImageForge.json").read_text(encoding="utf-8"))
            if int(publicada.get("codigo", 0)) > codigo_apk:
                problemas.append(f"APK: la publicada para el celular es {publicada.get('version')} (código "
                                 f"{publicada.get('codigo')}) y esta es {nombre_apk} ({codigo_apk}).")
        except (OSError, ValueError):
            pass
    if publicar:
        etiquetas = git("ls-remote", "--tags", "--refs", "origin", "v*").stdout.split()
        en_github = max((_numeros(e.rsplit("/v", 1)[-1]) for e in etiquetas if "/v" in e), default=())
        if en_github > actual["pc"][1]:
            problemas.append(f"GitHub ya tiene la release {'.'.join(map(str, en_github))}, más nueva que {VERSION}.")
    print(f"Versiones: PC {VERSION} · APK {nombre_apk} ({codigo_apk}) · instalada {instalada or '—'} · "
          f"registro {registro.get('pc', {}).get('version', '—')} / {registro.get('apk', {}).get('version', '—')} "
          f"({registro_versiones()})")
    if problemas:
        raise SystemExit("No compilo para no pisar otra versión:\n- " + "\n- ".join(problemas)
                         + "\n(Si es a propósito: --forzar.)")

def anotar_version(app):
    """Deja en el registro la versión recién compilada de esta app, con su commit y su rama."""
    registro = leer_registro()
    nombre_apk, codigo_apk = version_apk()
    entrada = {"version": VERSION if app == "pc" else nombre_apk,
               "commit": git("rev-parse", "HEAD").stdout.strip(),
               "rama": git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip(),
               "carpeta": str(ROOT),
               "sin_commit": bool(git("status", "--porcelain", "--untracked-files=no").stdout.strip()),
               "fecha": __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M")}
    if app == "apk":
        entrada["codigo"] = codigo_apk
    registro[app] = entrada
    registro.setdefault("historial", []).append({"app": app, **entrada})
    registro["historial"] = registro["historial"][-60:]
    destino = registro_versiones()
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix(".tmp")
    temporal.write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporal, destino)

def android(sdk, jdk):
    sdk, jdk = Path(sdk).resolve(), Path(jdk).resolve()
    tools = max((p for p in (sdk / "build-tools").iterdir() if
                 (p / "aapt2.exe").is_file() and (p / "lib/d8.jar").is_file()),
                key=lambda p: tuple(int(n) for n in p.name.split(".") if n.isdigit()))
    platform = max((p for p in (sdk / "platforms").glob("android-*") if
                    p.name[8:].isdigit() and (p / "android.jar").is_file()),
                   key=lambda p: int(p.name[8:]))
    jar = platform / "android.jar"
    java = jdk / "bin/java.exe"
    output = DIST / "android"
    output.mkdir(parents=True, exist_ok=True)
    key = ROOT / "build/android-dev.jks"
    key.parent.mkdir(exist_ok=True)
    if not key.exists():
        # En un worktree de git, la llave está en la carpeta principal: firmar con otra hace que el celular
        # rechace la actualización («conflicto con un paquete existente»).
        comun = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                               capture_output=True, text=True,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
        original = Path(comun).parent / "build/android-dev.jks" if comun else None
        if original and original.is_file() and original.resolve() != key.resolve():
            shutil.copy2(original, key)
    if not key.exists() and "--llave-nueva" not in sys.argv:
        raise SystemExit("No está la llave de firma build/android-dev.jks. Una llave nueva hace que el celular "
                         "no pueda actualizar la app: recuperala o compilá con --llave-nueva a propósito.")
    if not key.exists():
        run(jdk / "bin/keytool.exe", "-genkeypair", "-keystore", key, "-storepass",
            "android", "-keypass", "android", "-alias", "development", "-keyalg",
            "RSA", "-validity", "10000", "-dname", "CN=Anime Studio Nuevo Development")
    version, code = version_apk()
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        compiled = tmp / "res.zip"
        run(tools / "aapt2.exe", "compile", "--dir", ROOT / "android/res", "-o", compiled)
        assets = tmp / "assets"
        assets.mkdir()
        shutil.copy2(ROOT / "android/assets/logo.png", assets / "logo.png")
        shutil.copy2(ROOT / "android/assets/novedades.json", assets / "novedades.json")
        shutil.copy2(ROOT / "android/assets/creditos.json", assets / "creditos.json")
        shutil.copy2(build_guide(), assets / "instructivo.html")
        generated = tmp / "gen"
        generated.mkdir()
        unsigned = tmp / "unsigned.apk"
        run(tools / "aapt2.exe", "link", "-I", jar, "--manifest", ROOT / "android/AndroidManifest.xml",
            "-A", assets, "--java", generated, "-o", unsigned, compiled)
        classes = tmp / "classes"
        classes.mkdir()
        sources = sorted((ROOT / "android/src").rglob("*.java")) + sorted(generated.rglob("*.java"))
        # Sin información de depuración (d8 --release la descarta igual) y sin compilar clases implícitas de más.
        run(jdk / "bin/javac.exe", "--release", "8", "-encoding", "UTF-8", "-g:none", "-implicit:none", "-nowarn",
            "-classpath", jar, "-d", classes, *sources)
        run(java, "-XX:TieredStopAtLevel=1", "-cp", tools / "lib/d8.jar", "com.android.tools.r8.D8",
            "--release", "--lib", jar, "--min-api", "29", "--output", tmp, *classes.rglob("*.class"))
        with ZipFile(unsigned, "a") as archive:
            for dex in tmp.glob("classes*.dex"):
                archive.write(dex, dex.name)
        aligned = tmp / "aligned.apk"
        run(tools / "zipalign.exe", "-f", "4", unsigned, aligned)
        signed = tmp / "signed.apk"
        signer = tools / "lib/apksigner.jar"
        # zipalign ya alineó: apksigner firma sin rehacerlo y la verificación queda en el mismo paso (una JVM menos).
        run(java, "-XX:TieredStopAtLevel=1", "-jar", signer, "sign", "--ks", key, "--ks-pass", "pass:android",
            "--ks-key-alias", "development", "--alignment-preserved", "--out", signed, aligned)
        run(java, "-XX:TieredStopAtLevel=1", "-jar", signer, "verify", signed)
        shutil.copy2(signed, output / "KizunaImageForge.apk")
    (output / "KizunaImageForge.json").write_text(
        json.dumps({"version": version, "codigo": code, "paquete": "studio.nuevo", "fuente": apk_source_hash(),
                    "guia": guia_hash()}, ensure_ascii=False),
        encoding="utf-8")
    print(f"APK {version} (código {code}): {output / 'KizunaImageForge.apk'}")
    publish_apk()
    anotar_version("apk")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compilar Kizuna Image Forge")
    # «completo» queda como sinónimo de «setup»: hay un solo instalador.
    # «publicar» sube a GitHub el setup ya compilado de esta versión, sin recompilar.
    parser.add_argument("destino", choices=("windows", "setup", "completo", "android", "todo", "publicar", "instalar"),
                        default="todo", nargs="?")
    parser.add_argument("--llave-nueva", action="store_true", help="Crea una llave de firma nueva si falta (el celular no podrá actualizar).")
    parser.add_argument("--sin-publicar", action="store_true",
                        help="Compila el setup sin subirlo a GitHub (los programas instalados no se actualizan).")
    parser.add_argument("--instalar", action="store_true",
                        help="Con «setup»: al terminar, lo instala en esta PC sin UAC (igual que «compilar.py instalar»).")
    parser.add_argument("--iscc", help="Ruta a ISCC.exe para compilar el instalador de Windows.")
    parser.add_argument("--fichas", help="personajes.json que lleva el setup (por defecto, el de esta PC).")
    parser.add_argument("--recompilar", action="store_true",
                        help="Recompila la APK aunque no haya cambiado nada desde la última vez.")
    parser.add_argument("--forzar", action="store_true",
                        help="Compila aunque el registro de versiones diga que pisaría una versión más nueva o distinta.")
    parser.add_argument("--sdk", default=default_sdk())
    parser.add_argument("--jdk", default=default_jdk())
    args = parser.parse_args()
    if args.destino == "instalar":
        instalar_local()
        sys.exit(0)
    if args.destino != "publicar" and not (args.sdk and args.jdk):
        parser.error("Indica --sdk y --jdk o configura ANDROID_HOME y JAVA_HOME.")
    # Antes de nada: que no pise una versión más nueva ni repita un número con otro código (otra rama o sesión).
    if not args.forzar:
        comprobar_versiones({"apk"} if args.destino == "android" else {"pc"} if args.destino == "publicar" else {"pc", "apk"},
                            publicar=args.destino == "publicar" or (args.destino in ("setup", "completo") and not args.sin_publicar))
    # Un solo compilador: «windows», «todo» y «setup» compilan primero la APK y después la PC.
    if args.destino == "android":
        android(args.sdk, args.jdk)
    if args.destino in ("windows", "todo"):
        windows(args.sdk, args.jdk)
    if args.destino in ("setup", "completo"):
        setup(args.iscc, args.sdk, args.jdk, args.fichas, rapido=args.sin_publicar)
        if args.instalar:
            instalar_local()   # primero instalar y verificar; recién después subir
        if not args.sin_publicar:
            publish_release()
    if args.destino == "publicar":
        publish_release()
