"""La conexión por internet propia del puente: sin Tailscale instalado, guiada paso a paso y atada al puente."""
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from puente import conector
from puente.procesos import PROTEGIDOS, vivo
from windows import ajustes

# Se comporta como KizunaFunnel.exe: cuenta los pasos y vive hasta que le cierran la entrada.
FALSO = """import json, sys
for a in ({"estado": "entrar", "enlace": "https://login.tailscale.com/a/x"}, "no es un paso",
          {"estado": "activo", "url": "https://kizuna.ejemplo.ts.net", "vence": "2027-06-20T10:00:00Z"}):
    print(a if isinstance(a, str) else json.dumps(a), flush=True)
sys.stdin.read()
"""


def esperar(condicion, segundos=10):
    fin = time.monotonic() + segundos
    while not condicion() and time.monotonic() < fin:
        time.sleep(0.02)
    return condicion()


class Proceso(unittest.TestCase):
    def test_sigue_los_pasos_y_se_cierra(self):
        pasos = []
        with tempfile.TemporaryDirectory() as d:
            c = conector.Conector(Path(d) / "funnel", al_cambiar=lambda e: pasos.append(e["estado"]),
                                  comando=[sys.executable, "-c", FALSO])
            self.assertTrue(c.iniciar())
            self.assertTrue(esperar(lambda: c.url))
            self.assertEqual(c.url, "https://kizuna.ejemplo.ts.net")
            pid = c.proceso.pid
            self.assertIn(pid, PROTEGIDOS)      # «Apagar» desde el celular no lo cierra
            c.detener()
            self.assertFalse(vivo(pid))
            self.assertEqual(c.url, "")
        self.assertEqual(pasos, ["conectando", "entrar", "activo", "apagado"])

    def test_si_se_cae_vuelve_solo(self):
        with tempfile.TemporaryDirectory() as d:
            c = conector.Conector(d, comando=[sys.executable, "-c", FALSO])
            c.iniciar()
            self.assertTrue(esperar(lambda: c.url))
            primero = c.proceso.pid
            c.proceso.kill()
            self.assertTrue(esperar(lambda: not c.url, 5))
            self.assertTrue(esperar(lambda: c.url and c.proceso.pid != primero, 15))
            c.detener()


class Puente(unittest.TestCase):
    def test_el_enlace_para_entrar_no_sale_de_la_pc(self):
        import json
        import urllib.request
        from puente.__main__ import bridge
        from puente.biblioteca import Library
        escritorio = types.SimpleNamespace(internet=lambda: {"estado": "entrar", "enlace": "secreto"})
        with tempfile.TemporaryDirectory() as d, bridge(port=0, pairing_key="clave", library=Library(Path(d)),
                                                        desktop=escritorio, discovery_port=0) as servidor:
            for cabeceras, esperado in (({}, True), ({"X-Forwarded-For": "203.0.113.9"}, False)):
                pedido = urllib.request.Request(f"http://127.0.0.1:{servidor.server_port}/api/info",
                                                headers={"X-Studio-Key": "clave", **cabeceras})
                with urllib.request.urlopen(pedido, timeout=5) as r:
                    self.assertEqual("internet" in json.load(r), esperado)


class Guia(unittest.TestCase):
    def conexion(self, externo=None):
        guardado = {}
        prefs = types.SimpleNamespace(value=lambda k, d=None, type=None: guardado.get(k, d),
                                      setValue=guardado.__setitem__, sync=lambda: None,
                                      remove=lambda k: guardado.pop(k, None))
        studio = types.SimpleNamespace(state_changed=types.SimpleNamespace(connect=lambda f: None))
        c = ajustes.Connection(studio, prefs, lambda: None)
        c.conector = types.SimpleNamespace(disponible=lambda: True, iniciar=mock.Mock(), detener=mock.Mock(),
                                           estado={"estado": "apagado"})
        c.tailscale_cli = lambda: "tailscale.exe" if externo else None
        c._funnel_info = lambda: externo or {}
        return c, guardado

    def test_sin_tailscale_se_activa_y_abre_cada_enlace_una_vez(self):
        c, guardado = self.conexion()
        with mock.patch.object(ajustes.QDesktopServices, "openUrl") as abrir:
            c.funnel_changed.emit(c.funnel_info())
            self.assertEqual(c.funnel_botones(c.funnel_last)[0], ("Activar Funnel HTTPS", True))
            c.funnel_principal()
            c.conector.iniciar.assert_called_once()
            self.assertTrue(guardado[conector.PREFERENCIA])
            for _ in range(2):
                c._conector_cambio({"estado": "entrar", "enlace": "https://login.tailscale.com/a/x"})
            c._conector_cambio({"estado": "permiso", "enlace": "https://login.tailscale.com/f/y"})
            self.assertEqual(abrir.call_count, 2)
            c._conector_cambio({"estado": "activo", "url": "https://kizuna.ejemplo.ts.net"})
        self.assertEqual(c.funnel_url, "https://kizuna.ejemplo.ts.net")
        self.assertEqual(c.funnel_botones(c.funnel_last), (("Desactivar Funnel HTTPS", True), ""))

    def test_marcado_en_el_instalador_se_guia_solo(self):
        c, guardado = self.conexion()
        guardado["funnel/configurar"] = c.guiar = c.propio = True
        c.conector.estado = {"estado": "entrar", "enlace": "https://login.tailscale.com/a/x"}   # ya esperaba
        with mock.patch.object(ajustes.QDesktopServices, "openUrl") as abrir:
            c.guiar_ahora()
            c.guiar_ahora()
            for _ in range(2):   # ya activa, abre una vez la página para quitar el vencimiento
                c._conector_cambio({"estado": "activo", "url": "https://x", "vence": "2027-06-20T10:00:00Z",
                                    "enlace": "https://login.tailscale.com/admin/machines/100.64.0.1"})
        self.assertEqual(abrir.call_count, 2)
        self.assertNotIn("funnel/configurar", guardado)

    def test_al_abrir_el_programa_no_se_abre_el_navegador_solo(self):
        c, _ = self.conexion()
        c.propio = True
        with mock.patch.object(ajustes.QDesktopServices, "openUrl") as abrir:
            c._conector_cambio({"estado": "entrar", "enlace": "https://login.tailscale.com/a/x"})
        abrir.assert_not_called()
        self.assertEqual(c.funnel_botones(c.funnel_last), (("Abrir la página de Tailscale", True), "Cancelar"))

    def test_quien_usa_tailscale_no_pierde_su_direccion_al_pasarse(self):
        externo = {"available": True, "enabled": True, "url": "https://pc.ejemplo.ts.net:10000", "message": "Activo."}
        c, _ = self.conexion(externo)
        c.funnel_changed.emit(c.funnel_info())
        self.assertEqual(c.funnel_botones(c.funnel_last), (("Usar la conexión propia", True), "Desactivar"))
        c.funnel_principal()
        for paso in ("entrar", "certificado", "propagando"):
            c._conector_cambio({"estado": paso})
            self.assertEqual(c.funnel_url, externo["url"])     # hasta que la propia se vea en internet
        c._conector_cambio({"estado": "activo", "url": "https://kizuna.ejemplo.ts.net"})
        self.assertEqual(c.funnel_url, "https://kizuna.ejemplo.ts.net")

    def test_avisa_el_vencimiento(self):
        con = conector.informe({"estado": "activo", "url": "https://x", "vence": "2027-06-20T10:00:00Z"})
        self.assertIn("20/06/2027", con["message"])
        self.assertEqual(ajustes.Connection.funnel_botones(con)[1], "Quitar vencimiento")
        self.assertNotIn("vence el", conector.informe({"estado": "activo", "url": "https://x"})["message"])


if __name__ == "__main__":
    unittest.main()
