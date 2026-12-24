"""Medidas y proporciones compartidas por la biblioteca y el entrenador."""
import re

COPAS = "AA A B C D E F G H I J K".split()
ALTURA_PETITE, ALTURA_ALTA = 155, 168   # cm


def cuerpo_por_medidas(medidas):
    """Medidas oficiales (busto, cintura y cadera en cm y la copa) a etiquetas Danbooru del cuerpo: (positivas,
    negativo). Nibutani Shinka, 86-57-83 copa E: large_breasts y narrow_waist; sin cadera ancha ni muslos gruesos
    (la cadera es menor que el busto) y sin exagerar el pecho."""
    medidas = medidas if isinstance(medidas, dict) else {}
    copa = str(medidas.get("copa") or "").strip().upper()
    try:
        busto, cintura, cadera = (float(medidas.get(k) or 0) for k in ("busto", "cintura", "cadera"))
    except (TypeError, ValueError):
        busto = cintura = cadera = 0
    nivel = COPAS.index(copa) if copa in COPAS else -1
    # Sin copa: la diferencia busto-cintura da una idea. Ichinose Honami (95-61, copa F oficial) caía en «enorme»
    # con el corte viejo de 34 cm y la ficha salía con el busto exagerado (11-12-2026): hasta F es «large».
    if busto and cintura:
        diferencia = busto - cintura
        # Horikita 79-54 (25) y Kei 76-54 (22) son medianas; Ichinose 95-61 (34, copa F) grande
        por_diferencia = 1 if diferencia < 18 else 2 if diferencia < 21 else 3 if diferencia < 28 else 5 if diferencia < 37 else 8
        # una copa que no cuadra con las medidas es un error de lectura: Nico Yazawa, 74-57-79, salía «copa E» por un
        # «(E)» suelto de la wiki francesa (22-12-2026). Horikita (79-54, D) e Ichinose (95-61, F) quedan con la suya.
        origen = (medidas.get("origen") or {}).get("copa") or medidas.get("fuente", "")
        verificada = str(origen).lower().startswith(("hoja", "notas del usuario", "oficial ·", "ficha (el usuario)"))
        if nivel < 0 or (not verificada and abs(nivel - por_diferencia) >= 2):
            nivel = por_diferencia
    if nivel < 0 and busto:               # solo el busto (pocas wikis traen más): por centímetros
        nivel = 1 if busto < 76 else 2 if busto < 80 else 3 if busto < 83 else 5 if busto < 100 else 8
    # Como etiqueta Danbooru: AA plano, A-B chico, C-D mediano, E-G grande, H o más enorme. Horikita es B79 copa D
    # según la web oficial (you-zitsu.com) y se ve mediana; Ichinose, copa F, grande
    positivas, negativas = [], []
    if nivel >= 0:
        if nivel <= 2:
            positivas, negativas = ["flat_chest" if nivel == 0 else "small_breasts"], ["large_breasts", "huge_breasts", "gigantic_breasts"]
        elif nivel <= 4:
            positivas, negativas = ["medium_breasts"], ["large_breasts", "huge_breasts", "gigantic_breasts"]
        elif nivel <= 7:
            positivas, negativas = ["large_breasts"], ["flat_chest", "small_breasts", "huge_breasts", "gigantic_breasts"]
        else:
            positivas, negativas = ["huge_breasts"], ["flat_chest", "small_breasts", "gigantic_breasts"]
    if cintura and cintura <= 58:
        positivas.append("narrow_waist")
    # La altura oficial (pedido del 22-12-2026: «que las proporciones sean las correctas, basado en su diseño»): las
    # wikis casi siempre la traen aunque falten las tres medidas. Yukina, 155 cm, es petite (el usuario, 12-12-2026).
    try:
        altura = float(medidas.get("altura") or 0)
    except (TypeError, ValueError):
        altura = 0
    if 120 <= altura <= ALTURA_PETITE:
        positivas.append("petite")
        negativas.append("tall_female")
    elif altura >= ALTURA_ALTA:
        positivas.append("tall_female")
        negativas.append("petite")
    if cadera and busto:
        # cadera ancha de verdad (88 cm o más): Sakayanagi, 70-54-77, es menuda aunque la cadera pase al busto
        if cadera >= 88 and (cadera >= busto + 4 or (cintura and cadera - cintura >= 33)):
            positivas.append("wide_hips")
        else:
            negativas += ["wide_hips", "thick_thighs", "plump"]
    # Una estimación de vestuario no corrige rasgos que ya se conocen del diseño.
    aproximadas = set(medidas.get("estimadas") or [])
    previas = medidas.get("proporciones") or []
    if "busto" in aproximadas:
        talles = {"flat_chest", "small_breasts", "medium_breasts", "large_breasts", "huge_breasts"}
        anterior = next((t for t in previas if t in talles), None)
        if anterior:
            positivas = [anterior if t in talles else t for t in positivas]
    if "cadera" in aproximadas:
        positivas.extend(t for t in previas if t in {"wide_hips", "thick_thighs", "plump"} and t not in positivas)
    return positivas, ", ".join(t for t in dict.fromkeys(negativas) if t not in positivas)


CUERPO_DESCRIPCION = re.compile(r"^\(?(flat_chest|small_breasts|medium_breasts|large_breasts|huge_breasts|gigantic_breasts|"
                                r"narrow_waist|wide_hips|thick_thighs|curvy|plump|petite|tall_female)(:[\d.]+\))?$")


campos = {"altura", "busto", "cintura", "cadera"}


def combinar(*fuentes):
    """Completa por campo. Conserva el origen de los valores que efectivamente se usaron."""
    datos, origen, estimadas = {}, {}, set()
    for m in fuentes:
        if not isinstance(m, dict):
            continue
        for k in ("altura", "busto", "cintura", "cadera", "copa"):
            v = m.get(k)
            estimada = k in (m.get("estimadas") or [])
            if not v or k in datos and (k not in estimadas or estimada):
                continue
            if k == "copa":
                if str(v).upper() not in COPAS:
                    continue
            elif not isinstance(v, (int, float)) or not 30 <= v <= 250:
                continue
            if estimada:
                estimadas.add(k)
            else:
                estimadas.discard(k)
            datos[k] = v
            origen[k] = (m.get("origen") or {}).get(k) or m.get("fuente") or "ficha"
        if m.get("proporciones") and "proporciones" not in datos:
            datos["proporciones"] = list(m["proporciones"])
    if estimadas:
        datos["estimadas"] = sorted(estimadas)
    if origen:
        datos["fuente"] = ", ".join(dict.fromkeys(origen.values()))
        if len(set(origen.values())) > 1:
            datos["origen"] = origen
    return datos


def rasgo(t):
    return t.strip().strip("()").split(":")[0].lower().replace(" ", "_")


TALLES = ("flat_chest", "small_breasts", "medium_breasts", "large_breasts", "huge_breasts", "gigantic_breasts")


def actualizar(entry, medidas, conservar=False):
    """conservar: reentrenar no cambia el talle que la ficha ya tenía si no hay una copa que lo diga. Louise (76-53)
    pasaba de «small» a «medium» por la sola diferencia entre busto y cintura."""
    m = combinar(medidas, entry.get("medidas"))
    talle = next((t for t in (entry.get("medidas") or {}).get("proporciones") or [] if t in TALLES), None)
    if conservar and talle and m.get("busto") and not m.get("copa"):   # el busto queda como estimado: manda el talle
        m["estimadas"] = sorted({*(m.get("estimadas") or []), "busto"})
        m["proporciones"] = [talle, *(t for t in m.get("proporciones") or [] if t not in TALLES)]
    positivas, negativo = cuerpo_por_medidas(m)
    grupos = []
    if m.get("altura"):
        grupos.append({"petite", "tall_female"})
    if m.get("busto") or m.get("copa"):
        grupos.append({"flat_chest", "small_breasts", "medium_breasts", "large_breasts", "huge_breasts", "gigantic_breasts"})
    if m.get("cintura"):
        grupos.append({"narrow_waist"})
    if m.get("cadera") and m.get("busto"):
        grupos.append({"wide_hips", "thick_thighs", "plump"})
    reemplazar = set().union(*grupos)
    if any(t in ("flat_chest", "small_breasts", "medium_breasts", "large_breasts", "huge_breasts")
           for t in m.get("proporciones", [])) and not (m.get("busto") or m.get("copa")):
        for t in m["proporciones"]:
            if t.endswith("_breasts") or t == "flat_chest":
                positivas.append(t)
                reemplazar.update({"flat_chest", "small_breasts", "medium_breasts", "large_breasts", "huge_breasts", "gigantic_breasts"})
                break
    for t in m.get("proporciones", []):
        if t not in reemplazar and CUERPO_DESCRIPCION.fullmatch(t):
            positivas.append(t)
    for clave in ("positivo", "danbooru", "negativo"):
        if not entry.get(clave) and clave == "danbooru":
            continue
        partes = [t.strip() for t in (entry.get(clave) or "").split(",") if t.strip()]
        cantidad = len(partes)
        poner = positivas if clave != "negativo" else [t for t in negativo.split(", ") if t]
        quitar = reemplazar | set(positivas) if clave == "negativo" else reemplazar
        partes = [t for t in partes if rasgo(t) not in quitar or rasgo(t) in poner]
        nuevos = [t for t in dict.fromkeys(poner) if t not in {rasgo(x) for x in partes}]
        i = next((i+1 for i,t in enumerate(partes) if rasgo(t) == "adult"), len(partes))
        if nuevos or len(partes) != cantidad:
            entry[clave] = ", ".join(partes[:i] + nuevos + partes[i:])
    m["proporciones"] = list(dict.fromkeys(rasgo(t) for t in entry.get("positivo", "").split(",")
                                           if CUERPO_DESCRIPCION.fullmatch(rasgo(t))))
    entry["medidas"] = m


def resumen(m):
    m = combinar(m)
    valores = [f"{k} {'≈' if k in m.get('estimadas', []) else ''}{m[k]} cm" for k in ("altura", "busto", "cintura", "cadera") if k in m]
    if m.get("copa"):
        valores.append("copa " + ("≈" if "copa" in m.get("estimadas", []) else "") + m["copa"])
    inferidas = [t for t in m.get("proporciones", []) if t not in cuerpo_por_medidas(m)[0]]
    texto = ", ".join(valores)
    if texto:
        texto += " · " + m["fuente"]
    if inferidas:
        texto += ("\n" if texto else "") + "Proporciones estimadas · " + ", ".join(inferidas)
    return texto or "Sin medidas disponibles"
