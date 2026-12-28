"""Los objetivos que tiene que cumplir el entrenador con cada personaje, revisados todos juntos al terminar.

Pedido del 26-12-2026: fidelidad del personaje y de cada traje, trajes alternativos, proporciones, estilo del anime, personalidad,
rutina y todo lo que ya se venía pidiendo por separado. Cada uno tenía su código, pero nadie miraba si al final se habían
cumplido. Queda en objetivos.json, dentro de la carpeta del entrenamiento.

    python -m windows.objetivos            los últimos diez entrenamientos
"""
import json
import re
import sys
from pathlib import Path

FIDELIDAD, DETALLES, ROPA, PROPORCION = 0.12, 0.90, 0.60, 0.12
PRENDA = re.compile(r"(?:^|_)(dress|shirt|t-shirt|blouse|skirt|miniskirt|shorts|pants|jacket|coat|blazer|cardigan|sweater|sweater_vest|vest|hoodie|"
                    r"kimono|yukata|obi|hakama|apron|swimsuit|bikini|leotard|bodysuit|gloves|boots|shoes|loafers|sandals|heels|sneakers|"
                    r"footwear|socks|kneehighs|thighhighs|pantyhose|leggings|suit|uniform|serafuku|corset|cape|hat|necktie|bowtie|"
                    r"bow|ribbon|neckerchief|scarf|belt|choker|armor|top|tank_top|camisole|sash|headdress)$")
COLOR = re.compile(r"^(?:light_|dark_)?(black|white|grey|gray|brown|beige|navy|silver|gold|red|orange|yellow|green|aqua|blue|purple|pink)_")
PELO = re.compile(r"hair|twintails|ponytail|braid|bun\b|updo|bangs|ahoge|sidelocks")
OJOS = re.compile(r"(^|_)eyes$")


def _claves(texto):
    return [re.sub(r"^\(+|(?::[\d.]+)?\)+$", "", t.strip()).strip().lower().replace(" ", "_") for t in str(texto or "").split(",") if t.strip()]


def traje_flojo(linea):
    """Por qué esa línea de traje no alcanza para dibujarlo fiel, o «»."""
    claves = _claves(linea.partition(":")[2])
    prendas = {t for t in claves if PRENDA.search(t)}
    if len(prendas) < 4:
        return f"solo {len(prendas)} prendas"
    if sum(bool(COLOR.search(t)) for t in prendas) < 2:
        return "sin colores"
    return ""


def con_expresiones(ficha):
    """Las escritas en «Expresiones ·» o las que la app deduce de su personalidad al generar (puente/personalidad.py)."""
    from puente.personalidad import has_personality
    return has_personality(ficha)


def revisar(ficha, resultado, medida_lora=None):
    """[(objetivo, True / False / None sin medir, detalle)] en orden de importancia."""
    r, notas = resultado or {}, str(ficha.get("notas") or "")
    positivo, ropa = _claves(ficha.get("positivo")), _claves(ficha.get("ropa"))
    diseno, medidas = r.get("diseno_fiel") or {}, ficha.get("medidas") or {}
    trajes = [l for l in str(ficha.get("trajes") or "").splitlines() if ":" in l]
    otros = [l for l in trajes if _claves(l.partition(":")[2]) != ropa]
    flojos = [f"{l.partition(':')[0].strip()} ({m})" for l, m in ((l, traje_flojo(l)) for l in otros) if m]
    cerca, detalles, proporcion = r.get("fidelidad"), diseno.get("detalles"), diseno.get("proporcion")
    cubre, sobran, probados = r.get("ropa_fiel"), r.get("sobran") or [], r.get("trajes_fieles")
    faltan_medidas = [m for m in ("altura", "busto", "cintura", "cadera") if not medidas.get(m)]
    lineas = {n: any(l.strip().startswith(n) for l in notas.splitlines()) for n in ("Personalidad", "Rutina")}
    pruebas = {n.strip().casefold(): v for n, v in (probados or {}).items()}
    nombres = [l.partition(":")[0].strip() for l in otros]
    pendientes = [n for n in nombres if pruebas.get(n.casefold()) is None]
    fallidos = [n for n in nombres if pruebas.get(n.casefold()) is False]
    fieles = False if fallidos else None if pendientes or not nombres else True
    detalle = ". ".join(m for m in (
        "Fallaron: " + ", ".join(fallidos) if fallidos else "",
        "Sin comparar: " + ", ".join(pendientes) if pendientes else "") if m)
    return [
        ("fidelidad del personaje", None if cerca is None else cerca <= FIDELIDAD and (detalles is None or detalles >= DETALLES),
         f"distancia {cerca}" + (f", detalles {detalles:.0%}" if detalles is not None else "")),
        ("traje original fiel", None if cubre is None else cubre >= ROPA and not sobran,
         (f"se ve el {cubre:.0%}" if cubre is not None else "sin medir") + (f", sobra {', '.join(sobran)}" if sobran else "")),
        ("trajes alternativos", bool(otros), f"{len(otros)} en la ficha"),
        ("trajes alternativos completos", None if not otros else not flojos, ", ".join(flojos) or "con prendas y colores"),
        ("trajes alternativos fieles", fieles, detalle or ("todos" if nombres else "sin alternativas")),
        ("medidas", not faltan_medidas, "falta " + ", ".join(faltan_medidas) if faltan_medidas else str(medidas.get("fuente") or "")[:80]),
        ("proporciones", None if proporcion is None else abs(proporcion) <= PROPORCION, f"{proporcion:+.0%}" if proporcion is not None else "sin medir"),
        ("estilo del anime", any("coloring" in t or "screencap" in t for t in positivo), ""),
        ("pelo y ojos", any(PELO.search(t) for t in positivo) and any(OJOS.search(t) for t in positivo), ""),
        ("personalidad", lineas["Personalidad"], ""), ("expresiones", con_expresiones(ficha), ""), ("rutina", lineas["Rutina"], ""),
        ("la ropa no queda fija", not (sin := [t for t in positivo if PRENDA.search(t) and not PELO.search(t) and t not in ("hair_bow", "hair_ribbon")
                                               and t in ropa]), ", ".join(sin)),
        ("probado con otra ropa", bool(r.get("pruebas")), ""),
        ("deja cambiar la ropa", None if not medida_lora else bool(medida_lora.get("ropa")), ""),
        ("retrato", bool(ficha.get("retrato")), ""),
    ]


def en_palabras(revision):
    mal = [f"{n} ({d})" if d else n for n, bien, d in revision if bien is False]
    bien, medidos = sum(b is True for _, b, _ in revision), sum(b is not None for _, b, _ in revision)
    pendientes = [n for n, b, _ in revision if b is None]
    resumen = f"{bien} de {medidos} objetivos cumplidos" + (f". Falta: {'; '.join(mal)}." if mal else ".")
    return resumen + (f" Sin verificar: {', '.join(pendientes)}." if pendientes else "")


def guardar(ficha, trabajo, modelos=None):
    """Escribe objetivos.json en la carpeta del entrenamiento y devuelve el resumen."""
    trabajo = Path(trabajo)
    resultado = json.loads((trabajo / "resultado.json").read_text(encoding="utf-8"))
    cambios = resultado.get("fuerza_cambios")
    revision = revisar(ficha, resultado, cambios)
    resumen = en_palabras(revision)
    (trabajo / "objetivos.json").write_text(json.dumps(
        {"resumen": resumen, "objetivos": [{"objetivo": n, "cumple": b, "detalle": d} for n, b, d in revision]},
        ensure_ascii=False, indent=1), encoding="utf-8")
    return resumen


def main():
    datos = Path(sys.argv[1] if len(sys.argv) > 1 else "F:/Kizuna Image Forge/datos")
    fichas = json.loads((datos / "personajes.json").read_text(encoding="utf-8"))
    cuenta, vistos = {}, set()
    for trabajo in sorted((datos / "entrenamientos").glob("2*-*"), reverse=True)[:60]:
        try:
            resultado = json.loads((trabajo / "resultado.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        ficha = next((f for f in fichas if any(l.get("nombre") == resultado.get("archivo") for l in f.get("loras") or [])), None)
        if not ficha or ficha["id"] in vistos or not resultado.get("ok"):
            continue
        vistos.add(ficha["id"])
        revision = revisar(ficha, resultado, resultado.get("fuerza_cambios"))
        for nombre, bien, _ in revision:
            cuenta.setdefault(nombre, []).append(bien)
        if len(vistos) <= 10:
            print(f"{ficha['nombre']}: {en_palabras(revision)}")
    print(f"\n{len(vistos)} personajes:")
    for nombre, lista in cuenta.items():
        print(f"  {nombre:32} cumple {lista.count(True):3}  falla {lista.count(False):3}  sin medir {lista.count(None):3}")


if __name__ == "__main__":
    main()
