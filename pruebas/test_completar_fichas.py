import unittest
from completar_medidas import completar_ficha, CAMPOS


class Fichas(unittest.TestCase):
    def test_variante(self):
        e = dict(nombre="Hatsune Miku (Prueba)", medidas=dict(altura=158))
        m = completar_ficha(e, [])
        self.assertEqual([m[k] for k in CAMPOS], [74,55,78])
        self.assertEqual(m["altura"], 158)
        self.assertEqual(completar_ficha(e, []), m)

    def test_no_reemplazar_datos_confirmados(self):
        e = dict(nombre="Prueba", medidas=dict(altura=168, cintura=63))
        base = [dict(medidas=dict(busto=80+i,cintura=60,cadera=86,altura=160)) for i in range(5)]
        m = completar_ficha(e, base)
        self.assertEqual((m["altura"],m["cintura"]), (168,63))
        self.assertEqual(set(m["estimadas"]), {"busto","cadera"})
        self.assertEqual(completar_ficha(e, base), m)

    def test_entrenador_guarda_en_medidas(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from puente.biblioteca import Library
        from windows.entrenamiento import Entrenador
        with tempfile.TemporaryDirectory() as tmp, patch.object(Entrenador, "poner_retrato", return_value=True), patch.object(Entrenador, "diseno_del_anime"):
            ruta = Path(tmp)
            info = dict(carpeta=tmp, nombre="Prueba", ficha="nueva", archivo="prueba.safetensors", disparador="prueba")
            medidas = dict(altura=165, busto=85, cintura=60, cadera=89)
            for datos in (medidas, {"altura":165}):
                (ruta/"medidas.json").write_text(json.dumps(datos), encoding="utf8")
                resultado = Entrenador.asignar(info, Library(ruta), lambda: None)
                fichas = Library(ruta).characters()
                self.assertEqual(len(fichas), 1, resultado)
                info["ficha"] = fichas[0]["id"]
                for campo, valor in medidas.items():
                    self.assertEqual(fichas[0]["medidas"].get(campo), valor, resultado)
