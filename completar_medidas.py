"""Completa fichas por nombre e id. Solo toca el campo medidas y permite revisar antes de guardar."""
import json
import re
import statistics
from pathlib import Path
from puente.escena import split, to_tag
from puente.proporciones import actualizar, combinar, cuerpo_por_medidas

CAMPOS = ('busto', 'cintura', 'cadera')
LL = 'https://lovelive-as.bushimo.jp/member/'
COTE = 'https://you-zitsu.com/1st/character/'
DAL = 'https://days366.com/title/16_04_38.html'
OFICIALES = {
    'Kasane Teto SV2': (73,54,88,'https://kasaneteto.jp/about/'),
    'Nico Yazawa': (74,57,79, LL+'nico/'),
    'Maki Nishikino': (78,56,83, LL+'maki/'),
    'Honoka Kōsaka': (78,58,82, LL+'honoka/'),
    'Dia Kurosawa': (80,57,80, LL+'dia/'),
    'Ruby Kurosawa': (76,56,79, LL+'ruby/'),
    'Riko Sakurauchi': (80,58,82, LL+'riko/'),
    'Chika Takami': (82,59,83, LL+'chika/'),
    'Ayase Eli': (88,60,84, LL+'eli/'),
    'Yuki Setsuna': (83,56,81, LL+'setsuna/'),
    'Osaka Shizuku': (80,58,83, LL+'shizuku/'),
    'Karuizawa Kei': (76,54,77,COTE),
    'Horikita Suzune': (79,54,79,COTE),
}
SECUNDARIAS = {
    'Rem (Re:Zero)': (83,54,86,'https://myfigurelist.com/character/658/Rem'),
    'Asuka Langley Soryu': (83,56,82,'https://myfigurelist.com/character/24/Asuka-Langley-Soryu'),
    'Aya Maruyama': (84,58,83,'https://myfigurelist.com/character/609/Aya-Maruyama'),
    'Chika Fujiwara': (88,58,88,'https://myfigurelist.com/character/40/Chika-Fujiwara'),
    'Usada Pekora': (85,58,86,'https://myfigurelist.com/figure/2149/figma-Hololive-Production-Usada-Pekora'),
    'Kitagawa Marin': (88,58,89,'https://myfigurelist.com/character/1734/Marin-Kitagawa'),
    'Konno Yuuki': (77,55,80,'https://myfigurelist.com/character/1308/Yuuki-Konno'),
    'Yoshiko Tsushima (Yohane)': (79,58,80,'https://www.ll-fans.jp/data/member/18'),
    'Mikoto Misaka': (78,56,79,'https://srw.m.wiki.cre.jp/wiki/御坂美琴'),
    'Louise de La Vallière': (76,53,75,'https://media.notify.moe/character/YGCNQriigc'),
    'Kurumi Tokisaki': (85,59,87,DAL),
    'Yatogami Tohka': (84,58,83,DAL),
    'Itsuka Kotori': (72,53,74,DAL),
    'Yuki Asuna SAO': (82,60,83,'https://ja.myfigurecollection.net/entry/36486'),
    'Nibutani Shinka': (86,57,83,'https://uniform.wingzero.tw/zh-TW/acg/works/18/characters/68'),
}
def cargar(p):
    return json.loads(p.read_text('utf8'))

def datos(e):
    nombre = e['nombre']
    m = e.get('medidas') or {}
    if nombre == 'Hoshimachi Suisei':
        m = combinar(dict(altura=160,fuente='https://hololive.hololivepro.com/en/talents/hoshimachi-suisei/'),m)
    registro = OFICIALES.get(nombre) or SECUNDARIAS.get(nombre)
    if registro:
        *valores,url = registro
        publicado = dict(zip(CAMPOS,valores))
        if nombre in OFICIALES:
            publicado['fuente'] = 'Oficial · '+url
            return combinar(publicado,m)
        publicado.update(estimadas=list(CAMPOS), fuente='Referencia secundaria · '+url)
        return combinar(m,publicado)
    return m

def estimar(e,m,base):
    tags = set(m.get('proporciones',[]))
    fuente = 'Estimación por proporciones y mediana de fichas afines'
    if re.search('55–63/38–45/65–73',e.get('notas','')) or (not tags and e['nombre'].startswith('Hatsune Miku')):
        valores = [59,42,69]
        fuente = 'Punto medio de los rangos de vestuario de las fichas de Miku'
    else:
        def distancia(ref):
            tipo = set(cuerpo_por_medidas(ref)[0])
            diferencia = len((tipo ^ tags) - {'petite','tall_female'})
            altura = abs(ref['altura']-m['altura']) if ref.get('altura') and m.get('altura') else 6
            return (diferencia,altura)
        vecinos = sorted(base,key=distancia)[:5]
        valores = [round(statistics.median(r[k] for r in vecinos)) for k in CAMPOS]
        b,w,h = valores
        if 'narrow_waist' in tags:
            w = min(w,58)
        elif tags:
            w = max(w,59)
        for tag,lo,hi in [('small_breasts',14,20),('medium_breasts',21,27),('large_breasts',28,36)]:
            if tag in tags:
                b = w+min(hi,max(lo,b-w))
        if 'flat_chest' in tags:
            b = w+12
        if not tags:
            fuente='Estimación de baja confianza · mediana de la biblioteca sin proporciones de referencia'
            b,w,h=[round(statistics.median(r[k] for r in base)) for k in CAMPOS]
        valores=[b,w,h]
    estimacion=dict(zip(CAMPOS,valores))
    estimacion.update(estimadas=list(CAMPOS),fuente=fuente)
    if 'flat_chest' in tags:
        estimacion.update(copa='AA',estimadas=[*CAMPOS,'copa'])
    return combinar(m,estimacion)

def completar(fichas):
    previas=[datos(e) for e in fichas]
    base=[m for m in previas if all(m.get(k) for k in CAMPOS) and not m.get('estimadas')]
    assert len(base)>=10
    for e,m in zip(fichas,previas):
        if not all(m.get(k) for k in CAMPOS):
            m=estimar(e,m,base)
        anterior = e.get("negativo", "")
        actualizar(e,m)
        if not set(e["medidas"]["proporciones"]).intersection(map(to_tag,split(anterior))):
            e["negativo"] = anterior
        else:
            e["negativo"] = ", ".join(t for t in split(anterior) if to_tag(t) not in e["medidas"]["proporciones"])
        assert e['medidas']['cintura'] < min(e['medidas']['busto'],e['medidas']['cadera'])
    return fichas

if __name__=='__main__':
    from collections import Counter
    import argparse
    args=argparse.ArgumentParser()
    args.add_argument("entrada",type=Path)
    args.add_argument("salida",type=Path)
    config=args.parse_args()
    if config.entrada.resolve()==config.salida.resolve():
        args.error('Usá una ruta de salida distinta para revisar las estimaciones.')
    fichas=completar(cargar(config.entrada))
    config.salida.write_text(json.dumps(fichas,indent=1,ensure_ascii=False),'utf8')
    print(Counter('oficial' if x['nombre'] in OFICIALES else 'secundaria' if x['nombre'] in SECUNDARIAS else 'estimada' if x['medidas'].get('estimadas') else 'previa' for x in fichas))
