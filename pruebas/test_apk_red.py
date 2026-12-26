"""La APK pasa de Wi-Fi a datos (y al revés) sin error: corre su Conexion.java en la PC con una red simulada."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import compilar  # noqa: E402

FUENTES = RAIZ / "android/src/studio/nuevo"


def herramientas():
    sdk, jdk = compilar.default_sdk(), compilar.default_jdk()
    jars = sorted(Path(sdk).glob("platforms/*/android.jar")) if sdk else []
    return (Path(jdk) / "bin", jars[-1]) if jdk and jars else None


class Red(unittest.TestCase):
    @unittest.skipUnless(herramientas(), "sin SDK de Android o JDK")
    def test_cambio_de_red(self):
        bin_, jar = herramientas()
        with tempfile.TemporaryDirectory() as d:
            opciones = dict(capture_output=True, text=True, encoding="utf-8", errors="replace",
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            r = subprocess.run([bin_ / "javac.exe", "--release", "8", "-encoding", "UTF-8", "-nowarn", "-classpath", jar,
                                "-d", d, FUENTES / "Conexion.java", RAIZ / "pruebas/apk/PruebaRed.java"], **opciones)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run([bin_ / "java.exe", "-cp", f"{d};{jar}", "studio.nuevo.PruebaRed"], timeout=60, **opciones)
            self.assertIn("BIEN", r.stdout, r.stderr)

    def test_lo_que_llega_tarde_no_cierra_la_app(self):
        """Los grupos de tareas que se cierran con la pantalla descartan lo que llega después (si no, Android cierra la app)."""
        for nombre in ("Inicio.java", "Imagenes.java"):
            texto = (FUENTES / nombre).read_text(encoding="utf-8")
            self.assertIn("shutdownNow()", texto)
            self.assertIn("ThreadPoolExecutor.DiscardPolicy()", texto, nombre)

    def test_cambiar_de_red_no_rearma_la_pantalla(self):
        texto = (FUENTES / "Inicio.java").read_text(encoding="utf-8")
        revisar = texto[texto.index("private void revisarRuta()"):texto.index("// Avisos ---")]
        self.assertIn("estudioNativo.redLista()", revisar)
        self.assertEqual(revisar.count("conectar()"), 1)      # solo desde la pantalla «Sin conexión»


if __name__ == "__main__":
    unittest.main()
