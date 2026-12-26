"""La reparación automática con fallas provocadas en cada función (pedido del 26-12-2026)."""
import json
import struct
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from puente import reparar
from puente.__main__ import bridge
from puente.biblioteca import Library
from puente.comfy import Comfy, EngineError


def lora(ruta, cortada=False):
    cabeza = json.dumps({"a": {"dtype": "U8", "shape": [64], "data_offsets": [0, 64]}}).encode()
    crudo = struct.pack("<Q", len(cabeza)) + cabeza + b"x" * 64
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(crudo[:-20] if cortada else crudo)


class MotorFalso:
    def __init__(self):
        self.estado, self.ultimo, self.closed, self.encendidos = "fallo", ("python", "main.py"), False, 0

    def status(self, online):
        return self.estado

    def start(self, *a):
        self.encendidos += 1
        self.ultimo = a

    def stop(self):
        self.ultimo = None


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.datos = Path(self.tmp.name)
        self.lib = Library(self.datos)
        self.ficha = self.lib.save_character({"nombre": "Mariya", "positivo": "adult", "loras": [{"nombre": "m.safetensors", "fuerza": 0.8}]})
        p = patch.object(reparar.Reparador, "entrenando", return_value=False)
        self.entrenando = p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)


class Datos(Base):
    def test_fichas_en_cero_tras_un_corte_de_luz(self):
        reparar.revisar_datos(self.datos)
        largo = (self.datos / "personajes.json").stat().st_size
        (self.datos / "personajes.json").write_bytes(b"\0" * largo)
        otra = Library(self.datos)
        self.assertEqual([c["nombre"] for c in otra.characters()], ["Mariya"])
        self.assertTrue(list((self.datos / "respaldo-auto/dañados").glob("*personajes.json")))

    def test_sin_copia_no_se_pisan_las_fichas(self):
        (self.datos / "personajes.json").write_text('[{"nombre": "Ma', encoding="utf-8")
        otra = Library(self.datos)
        with self.assertRaises(Exception):
            otra.save_character({"nombre": "Nueva"})
        self.assertIn('"Ma', (self.datos / "personajes.json").read_text(encoding="utf-8"))

    def test_el_codigo_del_celular_sobrevive(self):
        ini = self.datos / "preferencias.ini"
        ini.write_text("[movil]\ncodigo=1\n", encoding="utf-8")
        reparar.antes_de_abrir(self.datos)
        ini.write_bytes(b"\0" * 18)
        reparar.antes_de_abrir(self.datos)
        self.assertEqual(ini.read_text(encoding="utf-8"), "[movil]\ncodigo=1\n")

    def test_lo_que_se_rehace_solo_empieza_de_nuevo_y_lo_sano_no_se_toca(self):
        (self.datos / "lotes.json").write_text("{", encoding="utf-8")
        (self.datos / "crear.json").write_text('{"version": 3}', encoding="utf-8")
        self.assertEqual(len(reparar.revisar_datos(self.datos)), 1)
        self.assertFalse((self.datos / "lotes.json").exists())
        self.assertEqual((self.datos / "crear.json").read_text(encoding="utf-8"), '{"version": 3}')
        self.assertEqual(reparar.revisar_datos(self.datos), [])

    def test_si_faltan_de_golpe_muchas_fichas_queda_la_copia_grande(self):
        for n in range(5):
            self.lib.save_character({"nombre": f"P{n}"})
        reparar.revisar_datos(self.datos)
        self.lib.save_characters([self.ficha])
        reparar.revisar_datos(self.datos)
        self.assertTrue((self.datos / "respaldo-auto/buenos/personajes-6-fichas.json").is_file())


class Motor(Base):
    def setUp(self):
        super().setUp()
        self.motor = MotorFalso()
        self.r = reparar.Reparador(self.lib, SimpleNamespace(request=self.caido), self.motor)

    def caido(self, *a, **k):
        raise EngineError("ComfyUI no responde en la PC.")

    def test_se_cayo_y_vuelve_pero_no_sin_fin(self):
        for _ in range(5):
            informe = self.r.reparar()
        self.assertEqual(self.motor.encendidos, reparar.INTENTOS)
        self.assertTrue(informe["pendiente"])

    def test_el_que_apago_el_usuario_queda_apagado(self):
        self.motor.ultimo = None
        self.r.reparar()
        self.assertEqual(self.motor.encendidos, 0)

    def test_no_se_toca_mientras_entrena(self):
        self.entrenando.return_value = True
        self.r.reparar(a_fondo=True)
        self.assertEqual(self.motor.encendidos, 0)

    def test_trabado_se_reinicia_solo_despues_de_la_espera(self):
        self.motor.estado = "iniciando"
        self.r.reparar()
        self.assertEqual(self.motor.encendidos, 0)
        self.r._mudo_desde -= reparar.MOTOR_TRABADO + 1
        self.r.reparar()
        self.assertEqual((self.motor.encendidos, self.motor.ultimo), (1, ("python", "main.py")))


class Loras(Base):
    def test_cortada_vuelve_de_la_copia_del_entrenador(self):
        carpeta = self.datos / "loras"
        lora(carpeta / "m.safetensors", cortada=True)
        self.lib.carpeta_loras = lambda: carpeta
        r = reparar.Reparador(self.lib, SimpleNamespace())
        self.assertIn("dañada", r.loras()[1][0])
        lora(self.datos / "entrenamientos/respaldos/m-20261224-000000.safetensors")
        self.assertEqual(len(r.loras()[0]), 1)
        self.assertTrue(reparar.lora_sana(carpeta / "m.safetensors"))
        self.assertTrue((carpeta / "m.safetensors.dañada").is_file())
        self.assertEqual(r.loras(), ([], []))


class RetratosYRuta(Base):
    def test_un_retrato_perdido_o_en_cero_vuelve(self):
        self.lib.save_portrait(self.ficha["id"], b"\x89PNG\r\n\x1a\n" + b"x" * 40)
        r = reparar.Reparador(self.lib)
        self.assertEqual(r.retratos(), ([], []))
        ruta = self.lib.portrait_path(self.lib.characters()[0])
        for danar in (lambda: ruta.write_bytes(b"\0" * 48), ruta.unlink):
            danar()
            self.assertEqual(len(r.retratos()[0]), 1)
            self.assertTrue(ruta.read_bytes().startswith(b"\x89PNG"))

    def test_el_motor_que_cambio_de_carpeta_se_encuentra(self):
        guardado = {"motor/main": str(self.datos / "no/main.py")}
        prefs = SimpleNamespace(value=lambda c, d="": guardado.get(c, d), setValue=guardado.__setitem__)
        r = reparar.Reparador(self.lib, desktop=SimpleNamespace(preferences=prefs))
        with patch("windows.deteccion.bundled_installs", return_value=[("p.exe", "m.py")]):
            self.assertEqual(len(r.ruta_del_motor()[0]), 1)
        self.assertEqual(guardado, {"motor/python": "p.exe", "motor/main": "m.py"})


class Generar(unittest.TestCase):
    def correr(self, tipo, mensaje):
        c, viejo, nuevo, pedidos = Comfy(), str(uuid4()), str(uuid4()), []
        c.job = {"id": viejo, "ids": [viejo], "estado": "en_cola", "imagenes": [None], "fin": [None], "quitados": [],
                 "cancelado": False, "indice": None, "semillas": [1]}

        def pedir(ruta, cuerpo=None, **k):
            pedidos.append(ruta)
            if ruta == "/queue":
                return {}
            if ruta == "/prompt":
                return {"prompt_id": nuevo}
            ident = ruta.rsplit("/", 1)[1]
            return {ident: {"prompt": [1, ident, {"g": 1}, {}, []], "outputs": {}, "status": {"messages": [
                ["execution_error", {"exception_type": tipo, "exception_message": mensaje}]]}}} if "history" in ruta else {}
        c.request = pedir
        return [c.state() for _ in range(3)][-1], pedidos

    def test_sin_memoria_se_libera_y_se_repite_una_vez(self):
        estado, pedidos = self.correr("OutOfMemoryError", "Allocation on device")
        self.assertEqual((pedidos.count("/free"), pedidos.count("/prompt")), (1, 1))
        self.assertEqual(estado["estado"], "error")
        self.assertIn("memoria", estado["motivo"])

    def test_un_modelo_danado_no_se_repite(self):
        estado, pedidos = self.correr("SafetensorError", "Error while deserializing header")
        self.assertNotIn("/prompt", pedidos)
        self.assertIn("LoRA", estado["motivo"])


class Puente(Base):
    def pedir(self, puerto, ruta, cuerpo=None):
        r = urllib.request.Request(f"http://127.0.0.1:{puerto}{ruta}", None if cuerpo is None else json.dumps(cuerpo).encode(),
                                   {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=10) as x:
                return x.status, json.loads(x.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_un_error_inesperado_se_contesta_se_anota_y_se_reintenta(self):
        veces = []

        def falla(yo, ruta):
            veces.append(ruta)
            if len(veces) == 1:
                raise KeyError("de golpe")
            yo.respond(200, {"ok": True})
        with bridge(port=0, library=self.lib, discovery_port=0) as s, patch("puente.__main__.Handler.handle_get", falla):
            self.assertEqual(self.pedir(s.server_address[1], "/api/x"), (200, {"ok": True}))
        self.assertIn("de golpe", (self.datos / "errores.log").read_text(encoding="utf-8"))

    def test_boton_reparar_todo(self):
        (self.datos / "lotes.json").write_text("{", encoding="utf-8")
        with bridge(port=0, library=self.lib, discovery_port=0) as s:
            (self.datos / "lotes.json").write_text("{", encoding="utf-8")
            codigo, r = self.pedir(s.server_address[1], "/api/reparar", {"a_fondo": True})
        self.assertEqual(codigo, 200)
        self.assertIn("lotes.json", " ".join(r["reparado"]))

    def test_una_revision_que_falla_no_frena_a_las_demas(self):
        r = reparar.Reparador(self.lib)
        (self.datos / "lotes.json").write_text("{", encoding="utf-8")
        with patch.object(r, "motor_vivo", side_effect=RuntimeError("x"), __name__="motor_vivo"):
            self.assertEqual(len(r.reparar()["reparado"]), 1)


if __name__ == "__main__":
    unittest.main()
