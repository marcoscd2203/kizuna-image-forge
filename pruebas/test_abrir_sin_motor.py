"""La APK abre el programa de PC con el motor o solo el programa (pedido del 24-12-2026)."""
import json
import os
import sys
import tempfile
import types
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class Abrir(unittest.TestCase):
    def test_el_puente_pasa_lo_elegido(self):
        from puente.__main__ import bridge
        from puente.biblioteca import Library
        pedidos = []
        escritorio = types.SimpleNamespace(open_desktop=lambda start_motor=False: pedidos.append(start_motor))
        with tempfile.TemporaryDirectory() as d, bridge(port=0, pairing_key="clave-de-prueba", library=Library(Path(d)),
                                                        desktop=escritorio, discovery_port=0) as servidor:
            for cuerpo in ({"accion": "abrir"}, {"accion": "abrir", "motor": True}):
                pedido = urllib.request.Request(f"http://127.0.0.1:{servidor.server_port}/api/movil/pc",
                                                json.dumps(cuerpo).encode(), {"X-Studio-Key": "clave-de-prueba",
                                                                               "Content-Type": "application/json"})
                with urllib.request.urlopen(pedido, timeout=5) as r:
                    self.assertTrue(json.load(r)["abriendo"])
        self.assertEqual(pedidos, [False, True])

    def test_apagar_solo_el_motor(self):
        from puente.__main__ import bridge
        from puente.biblioteca import Library
        pedidos = []
        escritorio = types.SimpleNamespace(motor_request=lambda *a: pedidos.append(a))
        with tempfile.TemporaryDirectory() as d, bridge(port=0, pairing_key="clave-de-prueba", library=Library(Path(d)),
                                                        desktop=escritorio, discovery_port=0) as servidor:
            for cuerpo in ({"accion": "apagar", "solo_motor": True}, {"accion": "apagar"}, {"accion": "apagar", "puente": True}):
                pedido = urllib.request.Request(f"http://127.0.0.1:{servidor.server_port}/api/movil/motor",
                                                json.dumps(cuerpo).encode(), {"X-Studio-Key": "clave-de-prueba",
                                                                               "Content-Type": "application/json"})
                urllib.request.urlopen(pedido, timeout=5).close()
        self.assertEqual(pedidos, [("apagar_motor", "seguir"), ("apagar", "seguir"), ("apagar_todo", "seguir")])

    def test_solo_el_programa_no_pide_el_motor(self):
        from windows import __main__ as w
        clase = next(c for c in vars(w).values() if isinstance(c, type) and "open_desktop" in vars(c))
        for motor, esperado in ((False, ["--bandeja"]), (True, ["--bandeja", "--motor"])):
            with mock.patch.object(w, "launch_self") as lanzar:
                clase.open_desktop(types.SimpleNamespace(opening=-100.0), start_motor=motor)
            self.assertEqual(list(lanzar.call_args.args), esperado)


if __name__ == "__main__":
    unittest.main()
