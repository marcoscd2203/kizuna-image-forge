import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from puente.medidas_web import ampliar, extraer, CAMPOS
from windows.entrenamiento import Entrenador


class Referencias(unittest.TestCase):
    def test_rechaza_ropa_homonimos_y_tablas(self):
        for titulo in ('Ejemplo Uno cosplay','Ejemplo Dos','Ejemplo Uno 出勤'):
            self.assertFalse(extraer('Ejemplo Uno','',[(titulo,'https://example.com','BWH 80/60/90')]))
        self.assertFalse(extraer('Ejemplo Uno','',[('Ejemplo Uno','https://example.com','BWH 80/60/90 BWH 82/60/90')]))

    @patch('puente.medidas_web.resultados_web')
    def test_prioridad(self, buscar):
        buscar.return_value = [('Ejemplo Uno','https://example.com','BWH 80/60/90'),
                               ('試験一','https://you-zitsu.com/test','スリーサイズ：82・59・87')]
        m = ampliar('Ejemplo Uno','Serie',dict(cintura=57,fuente='Notas del usuario'),{},'試験一')
        self.assertEqual([m[k] for k in CAMPOS],[82,57,87])
        self.assertNotIn('estimadas',m)
        self.assertIn('Oficial',m['origen']['busto'])

    @patch('puente.medidas_web.resultados_web',side_effect=OSError())
    def test_sin_red(self, buscar):
        m = ampliar('Kagamine Rin','',{}, {})
        self.assertEqual([m[k] for k in CAMPOS],[75,61,88])
        self.assertEqual(set(m['estimadas']),set(CAMPOS))

    @patch('windows.entrenamiento.ESPERA_PERFIL',0)
    @patch('puente.perfil_web.perfil',return_value={})
    @patch('puente.medidas_web.resultados_web')
    def test_crear_y_reentrenar(self,buscar,perfil):
        t=object.__new__(Entrenador)
        t._etapa=t._leer_hojas=lambda *args,**kwargs: None
        t._ficha_con_gemini=lambda hallado,*a: hallado   # sin salir a internet
        buscar.side_effect=[[],[('Ejemplo Uno','https://example.com','三围：80/60/90')],
                            [('Ejemplo Uno','https://you-zitsu.com/character/','BWH 82-58-86')]]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'medidas.json'
            t._buscar_medidas(tmp,'Ejemplo Uno','Serie','')
            self.assertEqual(set(json.loads(p.read_text('utf8'))['estimadas']),set(CAMPOS))
            t._buscar_medidas(tmp,'Ejemplo Uno','Serie','')
            m=json.loads(p.read_text('utf8'))
            self.assertEqual([m[k] for k in CAMPOS],[82,58,86])
            self.assertNotIn('estimadas',m)
