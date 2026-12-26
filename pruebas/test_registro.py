"""El lector de registros: la app manda el suyo a la PC y todo se lee con el código, sin claves a la vista."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from puente import registro  # noqa: E402
from puente.__main__ import bridge as serve  # noqa: E402
from puente.biblioteca import Library  # noqa: E402
from pruebas.test_apk_red import FUENTES, herramientas  # noqa: E402

CODIGO = "PRUEBA-7788"


class Lector(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def pedir(self, puerto, ruta, codigo=CODIGO, cuerpo=None):
        pedido = Request(f"http://127.0.0.1:{puerto}{ruta}", headers={"X-Studio-Key": codigo} if codigo else {},
                         data=json.dumps(cuerpo).encode() if cuerpo is not None else None)
        try:
            with urlopen(pedido, timeout=10) as r:
                return r.status, json.loads(r.read())
        except HTTPError as error:
            return error.code, {}

    def test_ida_y_vuelta_con_codigo(self):
        with serve(port=0, pairing_key=CODIGO, library=Library(self.d), log=self.d / "puente.log", discovery_port=None) as s:
            p = s.server_address[1]
            linea = "2026-12-26 03:00:00.000 pantalla galeria"
            self.assertEqual((200, 1), (lambda r: (r[0], r[1].get("lineas")))(
                self.pedir(p, "/api/registro/app", cuerpo={"equipo": "Pixel <8>", "texto": linea + "\n"})))
            self.assertEqual([linea + " [Pixel 8]"], self.pedir(p, "/api/registro?fuente=app")[1]["lineas"])
            self.assertEqual(set(registro.FUENTES), {f["id"] for f in self.pedir(p, "/api/registro")[1]["fuentes"]})
            for codigo in ("", "OTRO-1111"):
                self.assertEqual(401, self.pedir(p, "/api/registro?fuente=app", codigo)[0])
                self.assertEqual(401, self.pedir(p, "/api/registro/app", codigo, {"texto": "x"})[0])
            for fuera in ("../preferencias.ini", "preferencias.ini", "C:/Windows/win.ini"):
                self.assertEqual(404, self.pedir(p, "/api/registro?fuente=" + fuera)[0])
            self.assertEqual(400, self.pedir(p, "/api/registro/app", cuerpo={"texto": 5})[0])

    def test_sin_claves(self):
        (self.d / "errores.log").write_text(
            f"codigo {CODIGO}\nhttps://pc.tail12ab.ts.net:10000/x\nana@ejemplo.com\napi_key=abcdef123456\n"
            "Authorization: Bearer hf_abcdefghijkl\nlogin https://login.tailscale.com/a/123abc\nerror comun\n", encoding="utf-8")
        texto = "\n".join(registro.leer(self.d, "errores", codigo=CODIGO))
        for secreto in (CODIGO, "tail12ab", "ana@", "abcdef123456", "hf_abc", "123abc"):
            self.assertNotIn(secreto, texto)
        self.assertIn("error comun", texto)
        self.assertEqual([], registro.leer(self.d, "errores", buscar=CODIGO, codigo=CODIGO))

    def test_filtros_y_final_de_un_archivo_grande(self):
        with open(self.d / "comfyui.log", "w", encoding="utf-8") as f:
            f.writelines(f"linea {i} {'x' * 60}\n" for i in range(60_000))
        lineas = registro.leer(self.d, "motor", 3)
        self.assertEqual(["59997", "59998", "59999"], [x.split()[1] for x in lineas])
        (self.d / "puente.log").write_text("2026-12-26 01:00:00 a\n2026-12-26 02:00:00 b\n", encoding="utf-8")
        self.assertEqual(["2026-12-26 02:00:00 b"], registro.leer(self.d, "puente", desde="2026-12-26 01:30"))
        self.assertEqual([], registro.leer(self.d, "app"))

    def test_el_archivo_de_la_app_no_crece_sin_fin(self):
        for _ in range(8):
            registro.guardar_app(self.d, {"texto": "y" * 3900 + "\n" + ("z" * 3900 + "\n") * 45})
        self.assertLess((self.d / "app-movil.log").stat().st_size, registro.MAX_ARCHIVO + registro.MAX_ENVIO)
        self.assertTrue((self.d / "app-movil.anterior.log").is_file())

    @unittest.skipUnless(herramientas(), "sin SDK de Android o JDK")
    def test_la_app_guarda_sin_red_y_manda_al_volver(self):
        bin_, jar = herramientas()
        opciones = dict(capture_output=True, text=True, encoding="utf-8", errors="replace",
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        clases = self.d / "clases"
        clases.mkdir()
        r = subprocess.run([bin_ / "javac.exe", "--release", "8", "-encoding", "UTF-8", "-nowarn", "-classpath", jar, "-d", clases,
                            FUENTES / "Conexion.java", FUENTES / "Registro.java", FUENTES / "Reparador.java",
                            RAIZ / "pruebas/apk/JSONObject.java", RAIZ / "pruebas/apk/JSONArray.java", RAIZ / "pruebas/apk/JSONException.java",
                            RAIZ / "pruebas/apk/PruebaRed.java", RAIZ / "pruebas/apk/PruebaRegistro.java"], **opciones)
        self.assertEqual(0, r.returncode, r.stderr)
        with serve(port=0, pairing_key=CODIGO, library=Library(self.d), log=None, discovery_port=None) as s:
            r = subprocess.run([bin_ / "java.exe", "-cp", f"{clases};{jar}", "studio.nuevo.PruebaRegistro",
                                str(s.server_address[1]), CODIGO, self.d / "registro.txt"], timeout=60, **opciones)
        self.assertIn("BIEN", r.stdout, r.stderr)
        texto = "\n".join(registro.leer(self.d, "app"))
        self.assertIn("pantalla crear", texto)
        self.assertIn("CIERRE hilo main: java.lang.IllegalStateException: prueba", texto)
        self.assertIn("GET /api/personajes falló", texto)
        self.assertNotIn("secreto", texto)          # la consulta de la ruta no se anota
        self.assertEqual(1, texto.count("pantalla crear"), texto)


if __name__ == "__main__":
    unittest.main()
