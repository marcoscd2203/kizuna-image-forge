"""Búsqueda adicional por nombre y obra. No se envían notas, archivos ni retratos."""
import re
import unicodedata
from urllib.parse import urlsplit

from completar_medidas import CAMPOS, datos
from puente.gemini import resultados_web
from puente.medidas import leer_medidas
from puente.proporciones import combinar

OFICIALES = {"hololive.hololivepro.com", "lovelive-as.bushimo.jp", "you-zitsu.com",
             "kasaneteto.jp", "piapro.net", "pjsekai.sega.jp", "bang-dream.com",
             "idolmaster-official.jp", "lovelive-anime.jp", "toaru-project.com"}
EXCLUIR = re.compile(r"cosplay|costume|size chart|size guide|衣装|服装|サイズ表|doll|etsy|amazon|ebay|aliexpress|コスプレ|wig|talla[s]? |roleplay|cardex|fanfic|風俗|出勤|キャスト募集|escort|gravure|グラビア|model agency|talent agency", re.I)
CONSULTAS = ('{nombre} official character profile "BWH" measurements',
             '{nombre} 公式 プロフィール スリーサイズ', '{nombre} 三围 角色 设定')
APROX = ('{nombre} "bust" waist hips estimated character measurements -cosplay -costume',
         '{nombre} 推定 スリーサイズ -衣装', '{nombre} 쓰리사이즈 BWH 분석')


def clave(s):
    return ' '.join(re.findall(r'\w+', ''.join(c for c in unicodedata.normalize('NFKD', s.lower().replace('_',' '))
                                             if not unicodedata.combining(c))))


def extraer(nombre, serie, filas, nativo=""):
    identidad = clave(nombre.split('(')[0]).split()
    if not identidad:
        return {}
    candidatos = []
    for titulo, url, resumen in filas:
        if not url.startswith('https://') or EXCLUIR.search(titulo+' '+url+' '+resumen):
            continue
        palabras = clave(titulo).split()
        japones = bool(nativo and len(nativo)>=3 and nativo.replace(" ","") in titulo.replace(" ",""))
        if not japones and not all(t in palabras for t in identidad):
            continue
        contexto = clave(serie or (nombre.partition('(')[2])).split()
        if not japones and len(identidad)==1 and not any(len(t)>2 and t in clave(titulo+' '+resumen).split() for t in contexto):
            continue
        texto = unicodedata.normalize('NFKC', resumen).replace('・','/').replace('、','/')
        if re.search(r'\d\s*[~〜～]\s*\d|\d+\s*(?:inches|inch|")',texto,re.I):
            continue
        if len(re.findall(r'\d{2,3}\s*[-/–]\s*\d{2}\s*[-/–]\s*\d{2,3}|\bB\s*:?\d{2,3}',texto,re.I))>1:
            continue
        m = leer_medidas(texto)
        if not all(k in m for k in CAMPOS) or m['cintura']>=min(m['busto'],m['cadera']):
            continue
        oficial = (urlsplit(url).hostname or '').removeprefix('www.') in OFICIALES and not m.get('estimadas')
        trio = {k:m[k] for k in CAMPOS}
        if oficial:
            return dict(trio, fuente='Oficial · '+url)
        candidatos.append(dict(trio, estimadas=list(CAMPOS), fuente='Referencia secundaria · '+url))
    return candidatos[0] if candidatos else {}


def priorizar(*fuentes):
    """Dentro de una misma categoría gana el primer valor. Nunca reemplazar un dato manual por una inferencia."""
    partes = []
    for m in fuentes:
        if not isinstance(m,dict):
            continue
        for k in CAMPOS:
            if not m.get(k):
                continue
            f = (m.get('origen') or {}).get(k) or m.get('fuente') or 'ficha'
            aprox = k in (m.get('estimadas') or [])
            if aprox:
                nivel = 3 if 'http' in f or 'anilist' in f.lower() else 4
            elif 'usuario' in f.lower() or f=='ficha':
                nivel = 0
            else:
                nivel = 1 if f.startswith('Oficial') else 2
            partes.append((nivel,{k:m[k], 'fuente':f, 'estimadas':[k] if aprox else []}))
    return combinar(*(m for _,m in sorted(partes,key=lambda p:p[0])), *fuentes)


def ampliar(nombre, serie, previas, halladas, nativo=""):
    halladas = dict(halladas or {})
    aprox = set(halladas.get("estimadas") or [])
    for k in CAMPOS:
        origen = (halladas.get("origen") or {}).get(k) or halladas.get("fuente","")
        if halladas.get(k) and any(t in origen.lower() for t in ("anilist","danbooru","fandom","baidu","baike")):
            aprox.add(k)
    if aprox:
        halladas["estimadas"] = sorted(aprox)
    base = datos({'nombre':nombre})
    consulta = ' '.join((nombre,serie or '')).replace('_',' ').strip()[:150]
    if not consulta:
        return priorizar(previas,halladas)
    for preguntas in (CONSULTAS, APROX):
        try:
            if nativo and re.fullmatch(r"[\w ・ー]{3,60}",nativo):
                preguntas = (preguntas[0], preguntas[1].replace("{nombre}",nativo), preguntas[2])
            nuevas = extraer(nombre, serie, resultados_web(consulta, preguntas), nativo)
        except (ValueError, OSError, TypeError):
            nuevas = {}
        base = priorizar(base,nuevas)
        mejores = priorizar(previas,base,halladas)
        if all(k in base for k in CAMPOS) or all(k in mejores and k not in mejores.get("estimadas",[]) for k in CAMPOS):
            break
    return priorizar(previas,base,halladas)
