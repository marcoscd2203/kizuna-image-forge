"""La app de Android se actualiza sola y vuelve al instalador de un toque si el teléfono no la deja."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from pruebas.test_apk_red import FUENTES, RAIZ, herramientas


class Silenciosa(unittest.TestCase):
    @unittest.skipUnless(herramientas(), "sin SDK de Android o JDK")
    def test_camino(self):
        bin_, jar = herramientas()
        fuente = (FUENTES / "Silenciosa.java").read_text(encoding="utf-8")
        inicio = fuente.index("    static final String CLASICO")
        funcion = fuente[inicio:fuente.index("\n", inicio)] + fuente[fuente.index("    static String camino"):fuente.index("    static boolean enCurso")]
        with tempfile.TemporaryDirectory() as d:
            solo = Path(d) / "Silenciosa.java"   # la decisión no usa Android: se corre tal cual está en la app
            solo.write_text("package studio.nuevo; final class Silenciosa {\n" + funcion + "}\n", encoding="utf-8")
            op = dict(capture_output=True, text=True, encoding="utf-8", errors="replace",
                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            r = subprocess.run([bin_ / "javac.exe", "--release", "8", "-encoding", "UTF-8", "-nowarn", "-d", d, solo,
                                RAIZ / "pruebas/apk/PruebaSilenciosa.java"], **op)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run([bin_ / "java.exe", "-cp", d, "studio.nuevo.PruebaSilenciosa"], timeout=60, **op)
            self.assertIn("BIEN", r.stdout, r.stderr)

    def test_lo_que_android_exige(self):
        manifiesto = (RAIZ / "android/AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertIn("UPDATE_PACKAGES_WITHOUT_USER_ACTION", manifiesto)   # sin esto Android siempre pregunta
        self.assertIn("studio.nuevo.Silenciosa", manifiesto)
        fuente = (FUENTES / "Silenciosa.java").read_text(encoding="utf-8")
        for parte in ("USER_ACTION_NOT_REQUIRED", "FLAG_MUTABLE", "abandonSession", "pasarAUnToque", "reintentarSola"):
            self.assertIn(parte, fuente)

    def test_segundo_plano_en_cada_marca(self):
        manifiesto = (RAIZ / "android/AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertIn("REQUEST_IGNORE_BATTERY_OPTIMIZATIONS", manifiesto)
        fuente = (FUENTES / "SegundoPlano.java").read_text(encoding="utf-8")
        for marca in ("xiaomi", "poco", "infinix", "tecno", "huawei", "honor", "oppo", "realme", "oneplus", "vivo", "asus"):
            self.assertRegex(fuente, rf'\{{"[a-z ]*\b{marca}\b')
        self.assertIn("ACTION_APPLICATION_DETAILS_SETTINGS", fuente)   # las demás: la ficha de la app


if __name__ == "__main__":
    unittest.main()
