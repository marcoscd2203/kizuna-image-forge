"""El entrenador sigue con el programa cerrado: cola cedida sin perder ni repetir pedidos, relevo que termina y se cierra."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from puente import procesos  # noqa: E402
from windows import entrenamiento, relevo  # noqa: E402

SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FALSO = """import json,sys,time
from pathlib import Path
time.sleep(float(sys.argv[2])); Path(sys.argv[1],'resultado.json').write_text(json.dumps({'ok':True,'fuerza':.8,'rasgos':['black_hair'],'ropa':['dress']}))"""


def esperar(condicion, segundos=15):
    fin = time.monotonic() + segundos
    while not condicion() and time.monotonic() < fin:
        time.sleep(.05)
    return condicion()


class Base(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(carpeta.cleanup)
        self.datos = Path(carpeta.name)
        entorno = patch.dict(os.environ, {"KIF_DATOS": str(self.datos)})
        entorno.start()
        self.addCleanup(entorno.stop)
        self.jobs = self.datos / "entrenamientos"
        self.jobs.mkdir()

    def entrenador(self):
        return entrenamiento.Entrenador(lambda: ("", ""), lambda: False, self.datos)

    def cola(self):
        return [t["consulta"] for t in json.loads((self.jobs / "cola.json").read_text(encoding="utf-8"))["pendientes"]]

    def entrenando(self, segundos=60, nombre="Prueba"):
        """Un entrenamiento de mentira: un proceso aparte que al rato deja su resultado, como el de verdad."""
        job = self.jobs / "20260101-000000-Prueba"
        job.mkdir()
        p = subprocess.Popen([sys.executable, "-c", FALSO, str(job), str(segundos)], creationflags=SIN_VENTANA)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        (job / "trabajo.json").write_text(json.dumps({
            "nombre": nombre, "archivo": "Prueba.safetensors", "disparador": "prueba", "carpeta": "", "pid": p.pid,
            "ficha": "auto:" + nombre, "inicio": time.time(), "procesado": False}), encoding="utf-8")
        (self.jobs / "actual.json").write_text(json.dumps({"trabajo": str(job)}), encoding="utf-8")
        procesos.marca_entrenamiento().write_text(json.dumps({"pid": p.pid, "nombre": nombre}), encoding="utf-8")
        return job, p


class Pedidos(Base):
    def test_se_suman_sin_reiniciar_ni_repetir(self):
        t = self.entrenador()
        t.cola = [{"consulta": "Momosuzu Nene [momosuzu_nene]"}]
        t.hilo = threading.current_thread()   # hay un personaje preparándose: la cola no arranca acá
        for nombre in ("Houshou Marine [houshou_marine]", "Momosuzu Nene [momosuzu_nene]", "x"):
            entrenamiento.pedir(self.datos, nombre)
        with patch.object(t, "problema_motor", return_value=""):
            self.assertEqual(1, t.recoger_pedidos())
            self.assertEqual(0, t.recoger_pedidos())
        self.assertEqual(["Momosuzu Nene [momosuzu_nene]", "Houshou Marine [houshou_marine]"], self.cola())
        self.assertEqual("anima", t.cola[-1]["destino"])
        quedan = list((self.jobs / entrenamiento.PEDIDOS).iterdir())
        self.assertEqual([".rechazado"], [p.suffix for p in quedan])   # «x»: nombre demasiado corto
        self.assertIn("nombre", json.loads(quedan[0].read_text(encoding="utf-8"))["motivo"])

    def test_cerrandose_no_los_toca(self):
        t = self.entrenador()
        pedido = entrenamiento.pedir(self.datos, "Houshou Marine [houshou_marine]")
        t.cedido = True
        self.assertEqual(0, t.recoger_pedidos())
        self.assertTrue(pedido.exists())


class Velocidad(Base):
    @unittest.skipUnless(os.name == "nt" and 8 <= (os.cpu_count() or 0) <= 64, "solo Windows con 8 hilos o más")
    def test_la_preparacion_le_cede_el_procesador_al_entrenamiento(self):
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32")
        k.GetPriorityClass.argtypes = (wintypes.HANDLE,)
        k.GetProcessAffinityMask.argtypes = (wintypes.HANDLE, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t))
        for activo, prioridad in ((None, 0x4000), ({"pid": 1}, 0x40)):   # por debajo de lo normal; inactiva
            with patch.object(entrenamiento, "entrenamiento_activo", return_value=activo):
                p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"],
                                     creationflags=entrenamiento.en_segundo_plano())
                try:
                    self.assertEqual(bool(activo), entrenamiento.ceder_nucleos(p))
                    self.assertEqual(prioridad, k.GetPriorityClass(int(p._handle)))
                    propia, todas = ctypes.c_size_t(), ctypes.c_size_t()
                    k.GetProcessAffinityMask(int(p._handle), ctypes.byref(propia), ctypes.byref(todas))
                    self.assertEqual(0 if activo else 15, propia.value & 15)   # los primeros cuatro hilos
                    if activo:   # le queda un tercio del procesador
                        self.assertEqual(max(2, os.cpu_count() // 3), bin(propia.value).count("1"))
                finally:
                    p.kill()
                    p.wait()


class Cola(Base):
    def test_ceder_guarda_el_que_se_preparaba_y_los_que_esperan(self):
        t = self.entrenador()
        adentro = threading.Event()

        def preparar(tarea):
            adentro.set()
            while True:
                t._revisar()
                time.sleep(.02)
        with patch.object(t, "_automatico", preparar), patch.object(t, "problema_motor", return_value=""):
            t.encolar("Uno", 10)
            self.assertTrue(adentro.wait(5))
            t.encolar("Dos", 10)
            self.assertEqual((True, 0), t.ceder())
            self.assertTrue(esperar(lambda: not t.hilo.is_alive()))
            self.assertEqual(["Uno", "Dos"], self.cola())   # ni cancelado ni perdido al frenar el hilo
            with self.assertRaises(ValueError):
                t.encolar("Tres", 10)

    def test_el_que_ya_entrena_no_se_vuelve_a_pedir(self):
        t = self.entrenador()
        t.tarea = {"consulta": "Uno", "origen": "pc", "destino": "anima"}
        with patch.object(t, "carpeta_loras", return_value=self.datos), patch.object(t, "iniciar"):
            t._entrenar_auto(t.tarea, self.datos, "Uno", "", "", 5)
        t.ceder()
        self.assertFalse((self.jobs / "cola.json").exists() and self.cola())

    def con_cola(self):
        """Uno entrenando, otro preparándose y otro esperando."""
        _, entreno = self.entrenando(60)
        t = self.entrenador()
        t.tarea, t.cola = {"consulta": "Dos"}, [{"consulta": "Tres"}]
        return t, entreno

    def test_detener_el_actual_sigue_con_la_cola(self):
        t, entreno = self.con_cola()
        self.assertEqual((True, 0), t.ceder("actual"))
        self.assertTrue(esperar(lambda: entreno.poll() is not None))
        self.assertEqual(["Dos", "Tres"], self.cola())

    def test_detener_el_que_se_preparaba(self):
        t = self.entrenador()
        t.tarea, t.cola = {"consulta": "Dos"}, [{"consulta": "Tres"}]
        self.assertEqual((True, 0), t.ceder("actual"))
        self.assertEqual(["Tres"], self.cola())

    def test_detener_la_cola_termina_el_actual_y_la_devuelve_al_abrir(self):
        t, entreno = self.con_cola()
        self.assertEqual((True, entreno.pid), t.ceder("cola"))
        self.assertIsNone(entreno.poll())
        self.assertFalse((self.jobs / "cola.json").exists() and self.cola())   # el relevo no la ve
        relevo.recuperar()
        self.assertEqual(["Dos", "Tres"], self.cola())
        self.assertFalse((self.jobs / entrenamiento.COLA_GUARDADA).exists())

    def test_detener_todo_guarda_la_cola_y_no_deja_relevo(self):
        t, entreno = self.con_cola()
        self.assertEqual((False, 0), t.ceder("todo"))
        self.assertTrue(esperar(lambda: entreno.poll() is not None))
        self.assertEqual(["Dos", "Tres"], self.cola())

    def test_opciones_al_apagar(self):
        modos = lambda *a: [m for m, _ in entrenamiento.opciones_al_apagar(*a)]  # noqa: E731
        self.assertEqual(["seguir", "actual", "cola", "todo"], modos(True, 2))
        self.assertEqual(["seguir", "todo"], modos(True, 0))
        self.assertEqual(["seguir", "todo"], modos(False, 1))
        self.assertEqual([], modos(False, 0))

    def test_sin_trabajo_no_hay_relevo(self):
        self.assertEqual((False, 0), self.entrenador().ceder())


class Corte(Base):
    def test_dice_cuando_falto_memoria(self):
        motivo = entrenamiento.Entrenador._motivo_corte
        self.assertIn("sin memoria", motivo({"memoria_disponible": 6.2}, "Cargando anima-base-v1.0…"))
        self.assertIn("sin memoria", motivo({}, "RuntimeError: not enough memory: you tried to allocate"))
        for info, texto in (({"memoria_disponible": 20}, "Cargando"), ({}, "Cargando"),
                            ({"memoria_disponible": 6}, "Training LoRA:  28% | 280/1000"),
                            ({"memoria_disponible": 6}, "Traceback\nSyntaxError: expected ':'")):
            self.assertIn("Mirá el registro", motivo(info, texto))

    def test_mide_la_memoria(self):
        self.assertTrue(os.name != "nt" or procesos.memoria_disponible() > 0)


class Relevo(Base):
    def lanzar(self):
        p = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "windows", "--entrenador"], cwd=RAIZ,
                             creationflags=SIN_VENTANA, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def test_termina_arma_la_ficha_y_se_cierra_solo(self):
        with patch.dict(os.environ, {"HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9"}):
            job, _ = self.entrenando(6)
            p = self.lanzar()
            self.assertTrue(esperar(procesos.relevo_activo), "no arrancó")
            salida = p.communicate(timeout=60)[0].decode("utf-8", "replace")
        self.assertEqual(0, p.returncode, salida)
        self.assertTrue(json.loads((job / "trabajo.json").read_text(encoding="utf-8"))["procesado"], salida)
        fichas = json.loads((self.datos / "personajes.json").read_text(encoding="utf-8"))
        ficha = next(f for f in fichas if f["nombre"] == "Prueba")
        self.assertEqual([{"nombre": "Prueba.safetensors", "fuerza": .8}], ficha["loras"])
        self.assertFalse(procesos.marca_relevo().exists())

    def test_al_abrir_el_programa_devuelve_sin_cortar(self):
        _, entreno = self.entrenando(60)
        p = self.lanzar()
        self.assertTrue(esperar(procesos.relevo_activo), "no arrancó")
        self.assertTrue(relevo.recuperar())
        self.assertEqual(0, p.wait(10))
        self.assertIsNone(entreno.poll())
        self.assertTrue(self.entrenador().corriendo())   # el programa lo adopta

    def test_un_programa_abierto_no_deja_arrancar_otro(self):
        _, entreno = self.entrenando(60)
        relevo.recuperar()   # este proceso hace de programa abierto
        self.assertEqual(0, self.lanzar().wait(20))
        self.assertIsNone(entreno.poll())


class Apagado(Base):
    def apagar(self, **opciones):
        from PySide6.QtWidgets import QApplication
        from windows.__main__ import StudioWindow
        app = QApplication.instance() or QApplication([])
        _, entreno = self.entrenando(60)
        ventana = StudioWindow()
        ventana.trainer, salidas = self.entrenador(), []
        with patch.object(ventana, "exit_studio", lambda **k: salidas.append(k)):
            ventana.shutdown_softly(keep_bridge=True, **opciones)
            esperar(lambda: app.processEvents() or salidas)
        self.assertTrue(salidas)
        return ventana, entreno

    def test_apagar_deja_vivo_el_entrenamiento(self):
        ventana, entreno = self.apagar()   # el entrenamiento es hijo de este proceso, como en el programa
        self.assertIsNone(entreno.poll())
        self.assertTrue(ventana.keep_training)

    def test_actualizar_lo_corta(self):
        ventana, entreno = self.apagar(training="todo")
        self.assertTrue(esperar(lambda: entreno.poll() is not None))
        self.assertFalse(ventana.keep_training)


if __name__ == "__main__":
    unittest.main()
