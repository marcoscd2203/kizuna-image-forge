"""El puente móvil arranca con la PC, sin iniciar sesión en Windows, y al iniciarla le deja el lugar al de siempre."""
import os
import sys
import tempfile
import threading
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from windows import __main__ as w
from windows import ajustes

CLAVE = "clave-de-prueba"


class Tareas(unittest.TestCase):
    def correr(self, activo, existentes=None):
        """Devuelve (resultado, {tarea creada: xml}, [borradas]) sin tocar las tareas de Windows."""
        existentes, creadas, borradas = existentes or {}, {}, []

        def falso(*args):
            nombre = args[2]
            if args[0] == "/Query":
                return types.SimpleNamespace(returncode=0 if nombre in existentes else 1, stdout=existentes.get(nombre, ""))
            if args[0] == "/Delete":
                borradas.append(nombre)
            else:
                creadas[nombre] = Path(args[4]).read_text(encoding="utf-16")
            return types.SimpleNamespace(returncode=0, stdout="")
        preferencias = types.SimpleNamespace(value=lambda *a, **k: activo)
        with mock.patch.object(ajustes, "_schtasks", falso):
            return ajustes.ensure_bridge_start(preferencias), creadas, borradas

    def test_crea_las_dos(self):
        ok, creadas, _ = self.correr(True)
        self.assertTrue(ok)
        self.assertEqual(set(creadas), {ajustes.BRIDGE_TASK_NAME, ajustes.BOOT_TASK_NAME})
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        raiz = ET.fromstring(creadas[ajustes.BOOT_TASK_NAME].split("?>", 1)[1])
        self.assertIsNotNone(raiz.find(".//t:BootTrigger", ns))
        self.assertEqual(raiz.find(".//t:LogonType", ns).text, "S4U")
        self.assertIn("--encendido", raiz.find(".//t:Arguments", ns).text)
        consulta = ET.fromstring(raiz.find(".//t:Subscription", ns).text)   # el filtro de eventos también es XML
        self.assertIn("EventID=7002", consulta.find(".//Select").text)

    def test_no_repite_y_arregla_la_que_no_sirve(self):
        _, creadas, _ = self.correr(True)
        self.assertEqual(self.correr(True, creadas)[1], {})
        creadas[ajustes.BOOT_TASK_NAME] = creadas[ajustes.BOOT_TASK_NAME].replace("S4U", "InteractiveToken")
        self.assertEqual(set(self.correr(True, creadas)[1]), {ajustes.BOOT_TASK_NAME})

    def test_desactivado_borra_las_dos(self):
        _, creadas, _ = self.correr(True)
        ok, nuevas, borradas = self.correr(False, creadas)
        self.assertTrue(ok)
        self.assertEqual((nuevas, set(borradas)), ({}, {ajustes.BRIDGE_TASK_NAME, ajustes.BOOT_TASK_NAME}))


class Relevo(unittest.TestCase):
    def puente(self, carpeta, **datos):
        from puente.__main__ import bridge
        from puente.biblioteca import Library
        cerrado = threading.Event()
        escritorio = types.SimpleNamespace(bridge_only=True, close_bridge=cerrado.set, **datos)
        return cerrado, bridge(port=0, pairing_key=CLAVE, library=Library(Path(carpeta)), desktop=escritorio,
                               discovery_port=0)

    def test_el_de_sin_sesion_deja_el_lugar(self):
        with tempfile.TemporaryDirectory() as d:
            cerrado, contexto = self.puente(d, sin_sesion=True)
            with contexto as servidor, mock.patch.object(w, "wait_port_free"):
                w.take_over_boot_bridge(CLAVE, servidor.server_port)
            self.assertTrue(cerrado.is_set())

    def test_el_de_la_sesion_no_se_toca(self):
        with tempfile.TemporaryDirectory() as d:
            cerrado, contexto = self.puente(d, sin_sesion=False)
            with contexto as servidor:
                self.assertFalse(w.take_over_boot_bridge(CLAVE, servidor.server_port))
            self.assertFalse(cerrado.is_set())

    def test_espera_si_esta_generando(self):
        estados = [{"sin_sesion": True, "motor": True, "trabajo": {"estado": "generando"}}] * 2 + [
            {"sin_sesion": True, "motor": True, "trabajo": {"estado": "terminado"}}]
        with mock.patch.object(w, "bridge_state", side_effect=estados) as estado, \
                mock.patch.object(w, "release_bridge_only") as cerrar:
            self.assertTrue(w.take_over_boot_bridge(CLAVE, pause=0))   # tenía el motor encendido
        self.assertEqual((estado.call_count, cerrar.call_count), (3, 1))


class SinSesion(unittest.TestCase):
    def test_enciende_el_motor_sin_abrir_ventanas(self):
        encendido = threading.Event()
        puente = types.SimpleNamespace(sin_sesion=True, opening=-100.0, start_engine=encendido.set)
        with mock.patch.object(w, "launch_self") as lanzar:
            w.BridgeOnly.open_desktop(puente, start_motor=True)
            self.assertTrue(encendido.wait(5))
        lanzar.assert_not_called()

    def test_esta_prueba_corre_con_sesion(self):
        from puente.procesos import sin_sesion
        self.assertFalse(sin_sesion())


if __name__ == "__main__":
    unittest.main()
