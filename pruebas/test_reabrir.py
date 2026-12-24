"""Dos actualizaciones seguidas no dejan el programa cerrado (24-12-2026: 1.6.236 y, en el mismo segundo, 1.6.238)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from puente import procesos  # noqa: E402
from windows import actualizador  # noqa: E402


class Reabrir(unittest.TestCase):
    def correr(self, pasos, paso=1.0):
        """pasos: por segundo, (programa contesta, puente contesta, hay procesos). El último se repite."""
        reloj, lanzados = [0.0], []
        ahora = lambda: pasos[min(int(reloj[0]), len(pasos) - 1)]
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(actualizador, "frozen", lambda: True), \
                mock.patch.object(actualizador, "downloads_folder", lambda: Path(d)), \
                mock.patch.object(actualizador, "_en_transicion", lambda: ahora()[2]), \
                mock.patch.object(actualizador, "local_setup", lambda: ("9.9.9", Path("setup.exe"))), \
                mock.patch.object(actualizador, "run_setup", lambda s, abrir="", **k: lanzados.append(abrir)), \
                mock.patch.object(actualizador.time, "monotonic", lambda: reloj[0]), \
                mock.patch.object(actualizador.time, "sleep", lambda s: reloj.__setitem__(0, reloj[0] + s)):
            self.assertEqual(actualizador.headless(lambda: ahora()[0], lambda: ahora()[1]), 0)
        return lanzados, reloj[0]

    def test_el_programa_estaba_arrancando(self):
        self.assertEqual(self.correr([(False, False, True)] * 9 + [(True, True, True)])[0], [])

    def test_solo_el_puente_estaba_arrancando(self):
        self.assertEqual(self.correr([(False, False, True)] * 5 + [(False, True, True)])[0], ["puente"])

    def test_se_cerraba_para_instalar(self):
        # se cierra, tres segundos sin nadie, corre el setup y lo reabre
        pasos = [(False, False, True)] * 3 + [(False, False, False)] * 3 + [(False, False, True)] * 20 + [(True, True, True)]
        self.assertEqual(self.correr(pasos)[0], [])

    def test_cerrado_de_verdad_instala_enseguida_y_no_abre_nada(self):
        self.assertEqual(self.correr([(False, False, False)]), ([""], 0.0))

    def test_apagado_por_el_usuario_mientras_miraba(self):
        self.assertEqual(self.correr([(False, False, True)] * 4 + [(False, False, False)])[0], [""])

    def test_colgado_deja_el_puente(self):
        lanzados, tardo = self.correr([(False, False, True)])
        self.assertEqual(lanzados, ["puente"])
        self.assertLessEqual(tardo, 125)

    @unittest.skipUnless(sys.platform == "win32", "solo Windows")
    def test_ve_los_procesos_de_verdad(self):
        nombre = Path(sys.executable).name
        antes = set(procesos.con_nombre(nombre))
        hijo = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            self.assertIn(hijo.pid, set(procesos.con_nombre(nombre)) - antes)
        finally:
            hijo.communicate(b"\n", timeout=10)
        self.assertNotIn(hijo.pid, procesos.con_nombre(nombre))
        self.assertEqual(procesos.con_nombre("no-existe-este-programa"), [])


if __name__ == "__main__":
    unittest.main()
