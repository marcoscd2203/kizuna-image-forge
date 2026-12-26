"""Lo que la app de Android repara sola, corrido en la PC con sus propias clases."""
import subprocess
import tempfile
import unittest

from pruebas.test_apk_red import FUENTES, RAIZ, herramientas


class Reparar(unittest.TestCase):
    @unittest.skipUnless(herramientas(), "sin SDK de Android o JDK")
    def test_reparador(self):
        bin_, jar = herramientas()
        with tempfile.TemporaryDirectory() as d:
            op = dict(capture_output=True, text=True, encoding="utf-8", errors="replace",
                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            r = subprocess.run([bin_ / "javac.exe", "--release", "8", "-encoding", "UTF-8", "-nowarn", "-classpath", jar, "-d", d,
                                *(FUENTES / f"{n}.java" for n in ("Reparador", "Conexion", "Registro")),
                                *(RAIZ / f"pruebas/apk/{n}.java" for n in ("JSONObject", "JSONArray", "JSONException", "PruebaRed",
                                                                           "PruebaReparador"))], **op)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run([bin_ / "java.exe", "-cp", f"{d};{jar}", "studio.nuevo.PruebaReparador"], timeout=60, **op)
            self.assertIn("BIEN", r.stdout, r.stderr)

    def test_los_pedidos_que_cambian_algo_no_se_repiten(self):
        texto = (FUENTES / "ApiNativa.java").read_text(encoding="utf-8")
        corte = texto.index("if (cuerpo != null) { entregar(")
        self.assertLess(corte, texto.index("leer(ruta, null, null, espera)"))
        self.assertIn("Reparador.alAbrir(this)", (FUENTES / "Inicio.java").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
