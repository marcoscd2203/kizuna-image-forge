"""Completa fichas por nombre e id. Solo toca el campo medidas y permite revisar antes de guardar."""
import json
import statistics
from pathlib import Path
from puente.escena import split, to_tag
from puente.proporciones import actualizar, combinar, cuerpo_por_medidas, CUERPO_DESCRIPCION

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
    'Nijika Ijichi (Bocchi the Rock!)': (72,55,75,'https://filmarks.com/animes/2459/3144/reviews/3261985'),
    'Chisato Nishikigi': (90, 59, 90, 'https://zundad.com/licoreco-chisato-bust/'),
    'Kanon Shibuya': (90, 59, 84, 'https://lovelivematocha.com/blog-entry-52770.html'),

    'Cissia': (67.2, 42.5, 77.1, 'https://ezer.dmqf.me/zzz_body_data.html'),
    'Megurine Luka': (84, 58, 84, 'https://blog.livedoor.jp/caitsiths/archives/2121120.html'),
    'Kagamine Rin': (75, 61, 88, 'https://blog.livedoor.jp/caitsiths/archives/2121120.html'),

    'Ruiko Saten': (79, 58, 80, 'https://srw.m.wiki.cre.jp/wiki/%E4%BD%90%E5%A4%A9%E6%B6%99%E5%AD%90'),
    'Kasumi Toyama': (86, 59, 93, 'https://m.dcinside.com/board/bang_dream/4959301'),
    'Tae Hanazono': (80, 61, 96, 'https://m.dcinside.com/board/bang_dream/4959301'),
    'Rimi Ushigome': (78, 56, 89, 'https://m.dcinside.com/board/bang_dream/4959301'),
    'Sāya Yamabuki': (88, 59, 94, 'https://m.dcinside.com/board/bang_dream/4959301'),
    'Arisa Ichigaya': (95, 58, 97, 'https://m.dcinside.com/board/bang_dream/4959301'),
    'Ran Mitake': (90, 58, 92, 'https://m.dcinside.com/board/bang_dream/4959727'),
    'Moca Aoba': (84, 58, 94, 'https://m.dcinside.com/board/bang_dream/4959727'),
    'Himari Uehara': (97, 61, 96, 'https://m.dcinside.com/board/bang_dream/4959727'),
    'Tomoe Udagawa': (83, 61, 95, 'https://m.dcinside.com/board/bang_dream/4959727'),
    'Tsugumi Hazawa': (81, 59, 90, 'https://m.dcinside.com/board/bang_dream/4959727'),
    'Hina Hikawa': (84, 58, 94, 'https://m.dcinside.com/board/bang_dream/4960633'),
    'Chisato Shirasagi': (80, 55, 94, 'https://m.dcinside.com/board/bang_dream/4960633'),
    'Maya Yamato': (90, 61, 97, 'https://m.dcinside.com/board/bang_dream/4960633'),
    'Eve Wakamiya': (89, 60, 93, 'https://m.dcinside.com/board/bang_dream/4960633'),
    'Sayo Hikawa': (77, 58, 96, 'https://m.dcinside.com/board/bang_dream/4960980'),
    'Ako Udagawa': (73, 53, 88, 'https://m.dcinside.com/board/bang_dream/4960980'),
    'Rinko Shirokane': (98, 59, 98, 'https://m.dcinside.com/board/bang_dream/4960980'),
    'Kokoro Tsurumaki': (88, 58, 94, 'https://m.dcinside.com/board/bang_dream/4961564'),
    'Hagumi Kitazawa': (76, 54, 94, 'https://m.dcinside.com/board/bang_dream/4961564'),
    'Kanon Matsubara': (86, 58, 96, 'https://m.dcinside.com/board/bang_dream/4961564'),
    'Mashiro Kurata': (88, 57, 95, 'https://m.dcinside.com/board/bang_dream/4962284'),
    'Tōko Kirigaya': (86, 58, 96, 'https://m.dcinside.com/board/bang_dream/4962284'),
    'Nanami Hiromachi': (84, 57, 95, 'https://m.dcinside.com/board/bang_dream/4962284'),
    'Tsukushi Futaba': (74, 53, 91, 'https://m.dcinside.com/board/bang_dream/4962284'),
    'Rui Yashio': (101, 62, 100, 'https://m.dcinside.com/board/bang_dream/4962284'),
    'Rei Wakana': (88, 61, 98, 'https://m.dcinside.com/board/bang_dream/4966512'),
    'Rokka Asahi': (79, 57, 94, 'https://m.dcinside.com/board/bang_dream/4966512'),
    'Masuki Satō': (87, 60, 99, 'https://m.dcinside.com/board/bang_dream/4966512'),
    'Reona Nyūbara': (78, 59, 94, 'https://m.dcinside.com/board/bang_dream/4966512'),
    'Chiyu Tamade': (69, 51, 81, 'https://m.dcinside.com/board/bang_dream/4966512'),
    'Tomori Takamatsu': (85, 56, 95, 'https://gall.dcinside.com/mgallery/board/view/?id=bang_dream&no=4974146'),
    'Anon Chihaya': (79, 58, 95, 'https://gall.dcinside.com/mgallery/board/view/?id=bang_dream&no=4974146'),
    'Rāna Kaname': (73, 54, 91, 'https://gall.dcinside.com/mgallery/board/view/?id=bang_dream&no=4974146'),
    'Soyo Nagasaki': (100, 59, 96, 'https://gall.dcinside.com/mgallery/board/view/?id=bang_dream&no=4974146'),
    'Emilia (Re:Zero)': (84, 57, 85, 'https://watchlistguide.com/archives/2366'),

    'Aqua (KonoSuba)': (83,56,83,'https://www.online-otaku.com/en/series/konosuba/aqua'),
    'Hoshimachi Suisei': (70,55,75,'https://imas.gamedbs.jp/cgss/card/detail/3871/3871'),
    'Moona Hoshinova': (96,66,103,'https://seesaawiki.jp/hololivetv/d/Moona%20Hoshinova'),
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

ALTURAS = {
    'Akita Neru': (150, 'https://anilist.co/character/16490/Neru-Akita'),
    'Alisa Mikhailovna Kujou': (170, 'https://www.wotpack.ru/en/vse-personazhi-alja-inogda-koketnichaet-so-mnoj-po-russki-imena-rost-vozrast-i-znaki-zodiaka/'),
    'Amelia Watson': (150, 'https://hololive.hololivepro.com/en/talents/watson-amelia/'),
    'Anon Chihaya': (160, 'https://anilist.co/character/302094'),
    'Aqua (KonoSuba)': (158, 'https://www.online-otaku.com/en/series/konosuba/aqua'),
    'Asuka Langley Soryu': (157, 'https://mechabay.com/asuka-langley-soryu'),
    'Ayase Eli': (162, 'https://lovelive-as.bushimo.jp/member/eli/'),
    'Chika Fujiwara': (154, 'https://www.anime.com/characters/chika-fujiwara'),
    'Chisato Nishikigi': (162, 'https://en.wikipedia.org/wiki/Chisato_Nishikigi'),
    'Chiyu Tamade': (140, 'https://anilist.co/character/136986/Chiyu-Tamade'),
    'Chofu Noriko': (153, 'https://www.lovelive-anime.jp/lovehigh/member/?m=0'),
    'Inugami Korone': (156, 'https://hololive.hololivepro.com/en/talents/inugami-korone/'),
    'Nakiri Ayame': (152, 'https://hololive.hololivepro.com/en/talents/nakiri-ayame/'),
    'Cissia': (156, 'https://wiki.hoyolab.com/pc/zzz/entry/1039?lang=id-id'),
    'Emilia (Re:Zero)': (164, 'https://www.anime.com/characters/emilia-2'),
    'Frieren': (142, 'https://chara-height.com/frieren/'),
    'GUMI': (157, 'https://cassiotaku.wordpress.com/2012/03/27/idol-info-vocaloid-profile-age-height-etc/'),
    'Graceful SEKAI Dress': (158, 'https://piapro.net/intl/en_character.html'),
    'Hakos Baelz': (149, 'https://hololive.hololivepro.com/en/talents/hakos-baelz/'),
    'Hitori Gotou (Bocchi the Rock!)': (156, 'https://www.anime.com/characters/hitori-gotou'),
    'Honoka Kōsaka': (157, 'https://lovelive-as-global.com/member/honoka/'),
    'Hoshimachi Suisei': (160, 'https://hololive.hololivepro.com/en/talents/hoshimachi-suisei'),
    'IA': (155, 'https://www.vocaloidnews.net/ia-6th-one-3rd-anniversary-special-talk-live-news-roundup/'),
    'Ikuyo Kita (Bocchi the Rock!)': (158, 'https://anibase.net/en/character/lNpY1/Ikuyo-Kita'),
    'Iroha Tamaki': (156, 'https://wiki.puella-magi.net/Iroha_Tamaki_%28Anime%29'),
    'Juufuutei Raden': (159, 'https://hololive.hololivepro.com/en/talents/juufuutei-raden/'),
    'Kagamine Rin': (152, 'https://www.colorfulstage.com/characters/virtualsinger/rin/'),
    'Kaguya Shinomiya': (158, 'https://anilist.co/character/120649/Shinomiya-Kaguya'),
    'Kanon Shibuya': (159, 'https://www.animecharactersdatabase.com/characters.php?id=109586'),
    'Karuizawa Kei': (154, 'https://you-zitsu.com/1st/character/'),
    'Kasane Teto SV2': (159.5, 'https://voca.wiki/%E9%87%8D%E9%9F%B3Teto'),
    'Kikuri Hiroi (Bocchi the Rock!)': (158, 'https://anibase.net/en/character/1qrN4/Kikuri-Hiroi'),
    'Kitagawa Marin': (164, 'https://www.animecharactersdatabase.com/characters.php?id=115747'),
    'Konno Yuuki': (152, 'https://myfigurelist.com/character/1308/Yuuki-Konno'),
    'MEIKO': (167, 'https://colorfulstage.com/characters/virtualsinger/meiko/'),
    'Maki Nishikino': (161, 'https://lovelive-as-global.com/member/maki/'),
    'Masuki Satō': (170, 'https://anibase.net/en/character/mR7J1/Masuki-Sat%C5%8D'),
    'Megumin': (148, 'https://anibase.net/en/character/lyZGm/Megumin'),
    'Megurine Luka': (162, 'https://www.colorfulstage.com/characters/virtualsinger/luka/'),
    'Miyako Fuji': (155, 'https://anilist.co/character/374187/Miyako-Fuji'),
    'Momosuzu Nene': (159, 'https://hololive.hololivepro.com/en/talents/momosuzu-nene'),
    'Moona Hoshinova': (165, 'https://hololive.hololivepro.com/en/talents/moona-hoshinova/'),
    'Mutsumi Wakaba': (153, 'https://www.erepublik.com/en/article/2796856'),
    'Nibutani Shinka': (165, 'https://anibase.net/en/character/lrOyg/Shinka-Nibutani'),
    'Nico Yazawa': (154, 'https://www.animecharactersdatabase.com/characters.php?id=56654'),
    'Nijika Ijichi (Bocchi the Rock!)': (154, 'https://anibase.net/en/character/mprx4/Nijika-Ijichi'),
    "Ninomae Ina'nis": (157, 'https://hololive.hololivepro.com/en/talents/ninomae-inanis'),
    'Nonoka Miyanaga': (161, 'https://anilist.co/character/374186/Nonoka-Miyanaga'),
    'Nyamu Yūtenji': (164, 'https://haneoka.org/jp/id/characters/9/'),
    'Osaka Shizuku': (157, 'https://lovelive-as-global.com/member/shizuku/'),
    'PA-san (Bocchi the Rock!)': (162, 'https://myanibase.com/en/character/289055/pa-san-289055'),
    'Ram (Re:Zero)': (154, 'https://myanibase.com/en/character/88576/ram-88576'),
    'Raphtalia': (168, 'https://www.anime.com/characters/raphtalia'),
    'Rem (Re:Zero)': (154, 'https://www.anime.com/characters/rem-1'),
    'Reona Nyūbara': (162, 'https://anilist.co/character/136985/Reona-Nyubara'),
    'Ryo Yamada (Bocchi the Rock!)': (163, 'https://mywaifulist.moe/waifu/ryo-yamada'),
    'Rāna Kaname': (150, 'https://wiki.xygg.de/en/g/sirius/ch/3'),
    'Sakiko Togawa': (155, 'https://anilist.co/character/312796/Sakiko-Togawa'),
    'Sakura Miko': (152, 'https://hololive.hololivepro.com/en/talents/sakuramiko/'),
    'Seika Ijichi (Bocchi the Rock!)': (166, 'https://www.anime-private.com/characters/seika-ijichi'),
    'Shana': (141, 'https://anibase.net/en/character/4MdrA/Shana'),
    'Shirakami Fubuki': (155, 'https://hololive.hololivepro.com/en/talents/shirakami-fubuki'),
    'Soyo Nagasaki': (162, 'https://www.gacha.gg/bang-dream-our-notes/members/soyo-nagasaki'),
    'Sāya Yamabuki': (157, 'https://www.erepublik.com/en/article/2794357'),
    'Takanashi Kiara': (165, 'https://hololive.hololivepro.com/en/talents/takanashi-kiara/'),
    'Taki Shiina': (156, 'https://www.gacha.gg/bang-dream-our-notes/members/taki-shiina'),
    'Takina Inoue': (160, 'https://mywaifulist.moe/waifu/takina-inoue'),
    'Tomori Takamatsu': (155, 'https://haneoka.org/intl/en/characters/1/?return=%2Fintl%2Fen%2Fcharacters%2F'),
    'Tōko Kirigaya': (164, 'https://www.namu.moe/w/%ED%82%A4%EB%A6%AC%EA%B0%80%EC%95%BC%20%ED%86%A0%EC%9A%B0%EC%BD%94'),
    'Uika Misumi': (160, 'https://anilist.co/character/312797/Uika-Misumi'),
    'Umiri Yahata': (158, 'https://www.gacha.gg/bang-dream-our-notes/members/umiri-yahata'),
    'Weiss Schnee': (160, 'https://www.animecharactersdatabase.com/characters.php?id=89047'),
    'Yatogami Tohka': (155, 'https://www.animecharactersdatabase.com/characters.php?dice=&id=54651'),
    'Yuki Asuna SAO': (168, 'https://es.wikipedia.org/wiki/Asuna_%28Sword_Art_Online%29'),
}

def datos(e):
    nombre = e['nombre']
    m = e.get('medidas') or {}
    if nombre in ALTURAS and (not m.get('altura') or 'altura' in m.get('estimadas', [])):
        altura, url = ALTURAS[nombre]
        oficial = any(host in url for host in ('hololivepro.com/', 'piapro.net/', 'you-zitsu.com/', 'colorfulstage.com/', 'lovelive-as', 'lovelive-anime.jp/', 'hoyolab.com/'))
        if oficial or not m.get('altura'):
            m = combinar(dict(altura=altura, fuente='Oficial · '+url if oficial else url,
                              estimadas=[] if oficial else ['altura']), m)
    if nombre=='Hatsune Miku' or nombre.startswith('Hatsune Miku ') or e.get('id')=='90fd253eeefe':
        return combinar(dict(busto=74,cintura=55,cadera=78,fuente='Notas del usuario'),m)
    if nombre=='Yatogami Tenka' and 'baike.baidu.com' in m.get('fuente',''):
        m = dict(m, estimadas=sorted(set(m.get('estimadas',[])) | set(CAMPOS)))
    if nombre == 'Azuma Yachiho':
        m = combinar(dict(busto=80, estimadas=['busto'],
                           fuente='Referencia secundaria · https://w.atwiki.jp/aniwotawiki/pages/47199.html'), m)
    registro = OFICIALES.get(nombre) or SECUNDARIAS.get(nombre)
    if registro:
        *valores,url = registro
        publicado = dict(zip(CAMPOS,valores))
        if nombre in OFICIALES:
            if 'usuario' in str(m.get('fuente','')).lower():
                return combinar(m,publicado)
            publicado['fuente'] = 'Oficial · '+url
            return combinar(publicado,m)
        tipo = ('Estimación visual de fans · baja confianza' if any(x in url for x in ('dcinside.com','zundad.com','lovelivematocha.com','filmarks.com')) else
                  'Puntos medios redondeados de 82–85, 56–58 y 83–86' if 'watchlistguide.com' in url else
                  'Modelo 3D NPC' if 'ezer.dmqf.me' in url else
                  'Cálculo por altura y peso' if 'livedoor.jp' in url else 'Referencia secundaria')
        publicado.update(estimadas=list(CAMPOS), fuente=tipo+' · '+url)
        return combinar(publicado,m)
    return m

def estimar(e,m,base):
    tags = set(m.get('proporciones',[]))
    fuente = 'Estimación local por altura y proporciones · baja confianza'
    if not any(t.endswith('_breasts') or t=='flat_chest' for t in tags):
        tags.update(t for t in cuerpo_por_medidas(m)[0] if t.endswith('_breasts') or t=='flat_chest')
    con_altura = [r for r in base if r.get('altura') and 'altura' not in r.get('estimadas', [])]
    ajustar = bool(m.get('altura') and len(con_altura)>=5)
    if ajustar:
        base = con_altura
    def distancia(ref):
        tipo = set(cuerpo_por_medidas(ref)[0])
        diferencia = len((tipo ^ tags) - {'petite','tall_female','narrow_waist'})
        altura = abs(ref['altura']-m['altura']) if ref.get('altura') and m.get('altura') else 6
        return (diferencia,altura)
    vecinos = sorted(base,key=distancia)[:5]
    def escala(r):
        # Promediar la medida original con la ajustada proporcionalmente a la altura.
        return (1 + m['altura']/r['altura'])/2 if ajustar else 1
    valores = [round(statistics.median(r[k]*escala(r) for r in vecinos)) for k in CAMPOS]
    b,w,h = valores
    if 'narrow_waist' in tags:
        w = min(w,58)
    elif tags:
        w = max(w,59)
    w = m.get('cintura') or w
    for tag,lo,hi in [('small_breasts',14,20),('medium_breasts',21,27),('large_breasts',28,36)]:
        if tag in tags:
            if m.get('busto') and not m.get('cintura'):
                w = min(m['busto']-lo,max(m['busto']-hi,w))
            b = w+min(hi,max(lo,b-w))
    if 'flat_chest' in tags:
        b = w+12
    if not tags and not ajustar:
        fuente='Estimación de baja confianza · mediana de la biblioteca sin proporciones de referencia'
        b,w,h=[round(statistics.median(r[k] for r in base)) for k in CAMPOS]
    valores=[b,w,h]
    estimacion=dict(zip(CAMPOS,valores))
    estimacion.update(estimadas=list(CAMPOS),fuente=fuente)
    if 'flat_chest' in tags:
        estimacion.update(copa='AA',estimadas=[*CAMPOS,'copa'])
    return combinar(m,estimacion)

def completar(fichas):
    referencias = [dict(medidas=datos(e)) for e in fichas]
    for e in fichas:
        m=completar_ficha(e,referencias)
        anterior = e.get("negativo", "")
        actualizar(e,m)
        if not set(e["medidas"]["proporciones"]).intersection(map(to_tag,split(anterior))):
            e["negativo"] = anterior
        else:
            e["negativo"] = ", ".join(t for t in split(anterior) if to_tag(t) not in e["medidas"]["proporciones"])
        if all(m.get(k) for k in CAMPOS):
            assert m['cintura'] < min(m['busto'],m['cadera'])
    return fichas

def completar_ficha(entry, biblioteca):
    """Después de la búsqueda web, completar únicamente los campos que faltan."""
    m = dict(datos(entry))
    if not m.get("proporciones"):
        m["proporciones"] = [to_tag(t) for t in split(entry.get("positivo","")) if CUERPO_DESCRIPCION.fullmatch(to_tag(t))]
    if not all(m.get(k) for k in (*CAMPOS, "altura")):
        # No duplicar variantes del mismo diseño. Desempatar por nombre, no por orden de creación.
        unicas = {}
        for otra in sorted(biblioteca, key=lambda x:x.get("nombre","")):
            r = otra.get("medidas") or {}
            if otra is entry or not all(r.get(k) for k in CAMPOS) or set(CAMPOS).intersection(r.get("estimadas") or []):
                continue
            unicas.setdefault(tuple(r.get(k) for k in (*CAMPOS,"altura")), r)
        base = list(unicas.values())
        if len(base) >= 5 and not all(m.get(k) for k in CAMPOS):
            m = estimar(entry,m,base)
        if not m.get("altura") and all(m.get(k) for k in CAMPOS):
            vecinos = sorted((r for r in base if r.get("altura") and "altura" not in r.get("estimadas",[])),
                              key=lambda r: sum(abs(r[k]-m[k]) for k in CAMPOS))[:5]
            if len(vecinos)==5:
                talla = statistics.median(r["altura"] for r in vecinos)
                m = combinar(m, dict(altura=talla, estimadas=["altura"],
                             fuente="Estimación de baja confianza · mediana de altura de cinco fichas con contornos similares"))
    if not m.get("proporciones"):
        m.pop("proporciones", None)
    entry["medidas"] = m
    return m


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
