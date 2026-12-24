"""Un entrenamiento que cortó un apagado de la PC se retoma solo al volver a abrir el programa."""
import json
import os
import subprocess
import sys
import time
from unittest.mock import patch

from pruebas.test_relevo import SIN_VENTANA, Base, entrenamiento, procesos, unittest


class Apagon(Base):
    def cortado(self, hace=600, pid=999999, **extra):
        """Un entrenamiento que quedó sin resultado."""
        job = self.jobs / "20260101-000000-Prueba"
        job.mkdir(exist_ok=True)
        inicio = time.time() - hace
        (job / "trabajo.json").write_text(json.dumps({
            "nombre": "Prueba", "archivo": "Prueba.safetensors", "carpeta": "", "pid": pid, "ficha": "auto:Prueba",
            "inicio": inicio, "procesado": False, "pedido": {"nombre": "Prueba"}, **extra}), encoding="utf-8")
        (job / "resultado.json").unlink(missing_ok=True)
        (self.jobs / "actual.json").write_text(json.dumps({"trabajo": str(job)}), encoding="utf-8")
        procesos.marca_entrenamiento().write_text(json.dumps({"pid": pid, "nombre": "Prueba", "inicio": inicio}), encoding="utf-8")
        return job

    def abrir(self, job, arranque):
        """Lo que hace el programa al abrirse. Devuelve (retomó, info del trabajo nuevo)."""
        e = self.entrenador()

        def iniciar(pedido):   # el trabajo nuevo, sin arrancar ComfyUI
            self.cortado(hace=0)

        with patch.object(entrenamiento, "arranque_pc", return_value=arranque), patch.object(e, "iniciar", side_effect=iniciar) as lanzar:
            e.estado()
            retomo = e.reintentar_cortado()
            self.assertEqual(retomo, lanzar.called)
        return retomo, json.loads((job / "trabajo.json").read_text(encoding="utf-8"))

    def test_apagon_se_retoma_y_no_gasta_el_intento(self):
        retomo, info = self.abrir(self.cortado(), time.time() - 60)
        self.assertTrue(retomo)
        self.assertEqual((info["reintentado"], info["apagones"]), (False, 1))

    def test_otro_apagon_tambien_y_a_los_dos_dias(self):
        job = self.cortado(hace=2 * 86400, reintentado=True, apagones=3)
        self.assertEqual(self.abrir(job, time.time() - 60)[1]["apagones"], 4)

    def test_tiene_limite(self):
        self.assertFalse(self.abrir(self.cortado(apagones=5), time.time() - 60)[0])

    def test_un_error_se_reintenta_una_sola_vez(self):
        antes = time.time() - 86400
        retomo, info = self.abrir(self.cortado(), antes)
        self.assertTrue(retomo and info["reintentado"])
        self.assertFalse(self.abrir(self.cortado(reintentado=True), antes)[0])

    def test_detenido_a_mano_no_se_retoma(self):
        job = self.cortado()
        (job / "resultado.json").write_text(json.dumps({"ok": False, "error": "Detenido por el usuario."}), encoding="utf-8")
        self.assertFalse(self.abrir(job, time.time() - 60)[0])

    @unittest.skipUnless(os.name == "nt", "números de proceso de Windows")
    def test_el_mismo_numero_en_otro_programa_no_es_el_entrenamiento(self):
        otro = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=SIN_VENTANA)
        self.addCleanup(otro.wait)
        self.addCleanup(otro.kill)
        self.assertTrue(procesos.sigue(otro.pid, time.time()))
        job = self.cortado(hace=3600, pid=otro.pid)
        self.assertFalse(self.entrenador().corriendo())
        self.assertFalse(self.entrenador().detener())   # y no lo cierra
        self.assertIsNone(otro.poll())
        self.assertTrue(self.abrir(job, time.time() - 60)[0])

    def test_arranque(self):
        self.assertLess(procesos.arranque_pc(), time.time())


if __name__ == "__main__":
    unittest.main()
