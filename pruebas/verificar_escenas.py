"""Prueba de integración de las opciones de escena y el filtro final por ficha sin generar imágenes."""
import json
from pathlib import Path
from functools import lru_cache
from puente import escena as sc
from puente.proporciones import actualizar
from puente.refinador import character_prompt

def verificar(archivo,personal):
    sc.use_custom_file(personal)
    fichas=json.loads(Path(archivo).read_text('utf8'))
    opciones=[{k:n} for k,v in sc.SCENE_OPTIONS.items() for n in v[1]]
    sc.to_tag=lru_cache(32768)(sc.to_tag)
    def figura(texto):
        return {t for t in map(sc.to_tag,sc.split(texto)) if sc.FIGURE_TAG.fullmatch(t)}
    perfiles=[]
    for e in fichas:
        c=dict(e)
        actualizar(c,c['medidas'])
        esperadas=figura(c['positivo'])
        assert set(e['medidas']['proporciones'])<=esperadas and esperadas,(e['nombre'],esperadas)
        assert not esperadas.intersection(figura(e['negativo'])), e['nombre']
        perfiles.append((e['id'],', '.join(sorted(esperadas)),esperadas))
    n=0
    for familia in ('anima','checkpoint'):
        for op in opciones:
            # Escena solo distingue combinaciones de proporciones. Probamos cada
            # combinación una vez por opción y motor, con un sujeto de control.
            probadas = {}
            for ident,perfil,esperadas in perfiles:
                if perfil not in probadas:
                    t='adult, ejemplo, '+perfil
                    p,neg=sc.condition_scene(t,'',op,42,character_text=t,family=familia)
                    assert figura(p)==esperadas and not figura(neg)&esperadas,(op,ident)
                    probadas[perfil]=(', '.join(figura(p)),', '.join(figura(neg)))
                pos,contra=sc.respetar_figuras(*probadas[perfil],[perfil])
                assert figura(pos)==esperadas and not figura(contra)&esperadas,(op,ident)
                n+=1
        for e in fichas:
            t=character_prompt(e,familia)
            p,neg=sc.condition_scene(t,e['negativo'],{'ropa':'Casual','pose':'De pie'},42,character_text=t,family=familia)
            pos,contra=sc.respetar_figuras(p,neg,[e['positivo']])
            assert figura(pos)==figura(e['positivo']) and not figura(contra)&figura(pos),e['nombre']
    print(len(fichas),len(opciones),n,'cruces correctos')

if __name__=='__main__':
    import sys
    verificar(*sys.argv[1:])
