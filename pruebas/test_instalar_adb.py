"""La PC instala la APK por la depuración inalámbrica: solo en el teléfono que lo pide y con el motivo si falla."""
import time
import unittest
from pathlib import Path

from puente.instalar_adb import ErrorAdb, InstaladorAdb, ip_de_la_red, puerto_de

RAIZ = Path(__file__).resolve().parents[1]
IP = "192.168.1.50"
SERVICIOS = ("List of discovered mdns services\n"
             "adb-otro\t_adb-tls-connect._tcp\t192.168.1.5:40001\n"
             "adb-abc\t_adb-tls-connect._tcp\t192.168.1.50:41234\n"
             "adb-abc\t_adb-tls-pairing._tcp\t192.168.1.50:37777\n")


class Falso:
    def __init__(self, **respuestas):
        self.pedidos, self.respuestas = [], {"mdns": SERVICIOS, "pair": "Successfully paired to x", "connect": "connected to x",
                                             "shell": "package:/data/app/base.apk", "install": "Success", **respuestas}

    def __call__(self, *args, limite=20):
        self.pedidos.append(args)
        return self.respuestas.get(args[2] if args[0] == "-s" else args[0], "")


class Instalar(unittest.TestCase):
    def test_solo_la_red_local(self):
        self.assertEqual(ip_de_la_red(IP), IP)
        for otra in ("127.0.0.1", "8.8.8.8", "remota", "100.100.1.1"):
            self.assertIsNone(ip_de_la_red(otra), otra)

    def test_puerto_del_telefono_que_pide(self):
        self.assertEqual(puerto_de(SERVICIOS, IP, "connect"), "41234")
        self.assertEqual(puerto_de(SERVICIOS, "192.168.1.5", "connect"), "40001")
        self.assertIsNone(puerto_de(SERVICIOS, "192.168.1.5", "pairing"))

    def test_instala_y_suelta(self):
        adb = Falso()
        InstaladorAdb(correr=adb, espera=0).instalar(IP, "x.apk")
        self.assertIn(("-s", IP + ":41234", "install", "-r", "x.apk"), adb.pedidos)
        self.assertEqual([p[0] for p in adb.pedidos[-2:]], ["disconnect", "kill-server"])

    def test_motivos(self):
        casos = ((Falso(mdns=""), "apagada"), (Falso(connect="failed to connect"), "vinculalo"), (Falso(shell=""), "no tiene la app"),
                 (Falso(install="Failure [INSTALL_FAILED_USER_RESTRICTED: x]"), "Instalar vía USB"),
                 (Falso(install="Failure [INSTALL_FAILED_OTRO]"), "INSTALL_FAILED_OTRO"))
        for adb, texto in casos:
            with self.assertRaisesRegex(ErrorAdb, texto):
                InstaladorAdb(correr=adb, espera=0).instalar(IP, "x.apk")
            self.assertEqual(adb.pedidos[-1], ("kill-server",))

    def test_vincular(self):
        adb = Falso()
        InstaladorAdb(correr=adb, espera=0).vincular(IP, "123456")
        self.assertIn(("pair", IP + ":37777", "123456"), adb.pedidos)
        for malo in ("", None, "12345", "12345a", "123456 & x"):
            with self.assertRaises(ErrorAdb):
                InstaladorAdb(correr=adb, espera=0).vincular(IP, malo)

    def test_estado_para_la_app(self):
        i = InstaladorAdb(correr=Falso(mdns=""), espera=0)
        self.assertEqual(i.estado(IP)["estado"], "libre")
        i.empezar(IP, "x.apk")
        for _ in range(100):
            if i.estado(IP)["estado"] != "instalando":
                break
            time.sleep(0.02)
        self.assertEqual(i.estado(IP)["estado"], "error")
        self.assertIn("apagada", i.estado(IP)["mensaje"])

    def test_apagada_por_defecto(self):
        java = RAIZ / "android/src/studio/nuevo"
        self.assertIn('!"por_pc".equals(clave)', (java / "Avisos.java").read_text(encoding="utf-8"))
        self.assertIn("Actualizador.unToque(app)", (java / "PorPC.java").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
