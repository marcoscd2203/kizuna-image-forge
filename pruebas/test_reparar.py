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


class CadaArchivo(Base):
    """Cada archivo de datos, dañado de cada forma, sin copia y con copia: el puente nunca contesta 500 ni pierde fichas."""
    FORMAS = {"vacío": b"", "en cero": b"\0" * 90, "cortado": b'{"a": [1, ', "otra cosa": b"\xff\xfe<html>", "lista": b"[1, 2]",
              "número": b"7", "nulo": b"null"}
    NOMBRES = ("personajes.json", "movil.json", "crear.json", "lotes.json", "escena_personal.json", "vestimenta_agregada.json", "ajustes.json", "gemini.json",
               "autocontrol.json", "sin_guardar.json", "entrenamientos/cola.json", "entrenamientos/ajustes.json")
    RUTAS = ("/api/personajes", "/api/estado", "/api/escena", "/api/galeria", "/api/movil", "/api/entrenar/estado", "/api/info",
             "/api/reparar")

    def test_todas_las_formas(self):
        buenos = {n: (b"{}" if n != "personajes.json" else (self.datos / n).read_bytes()) for n in self.NOMBRES}
        (self.datos / "entrenamientos").mkdir(exist_ok=True)
        for forma, crudo in self.FORMAS.items():
            for n, bueno in buenos.items():
                (self.datos / n).write_bytes(bueno)
            reparar.revisar_datos(self.datos)
            for n in self.NOMBRES:
                if n == "personajes.json" and forma == "lista":
                    continue   # una lista es su forma sana
                (self.datos / n).write_bytes(crudo)
            reparar.antes_de_abrir(self.datos)
            for n, bueno in buenos.items():
                with self.subTest(forma=forma, archivo=n):
                    self.assertEqual((self.datos / n).read_bytes(), bueno)
            for n in self.NOMBRES[1:]:      # y dañado con el programa abierto, sin que haya pasado la revisión
                (self.datos / n).write_bytes(crudo)
            with bridge(port=0, library=Library(self.datos), discovery_port=0) as s:
                for ruta in self.RUTAS:
                    with self.subTest(forma=forma, ruta=ruta):
                        self.assertNotEqual(Puente.pedir(self, s.server_address[1], ruta)[0], 500)


class Arranque(Base):
    def test_la_ventana_que_no_abre_aparta_lo_que_se_rehace(self):
        (self.datos / "crear.json").write_text("{}", encoding="utf-8")
        ini = self.datos / "preferencias.ini"
        ini.write_text("[disposicion]\nventana=x\nbarra=y\n\n[movil]\ncodigo=1\n", encoding="utf-8")
        self.assertEqual(reparar.arranque_fallido(self.datos), 1)
        self.assertFalse((self.datos / "crear.json").exists())
        self.assertEqual(ini.read_text(encoding="utf-8"), "[movil]\ncodigo=1\n")
        self.assertEqual(reparar.arranque_fallido(self.datos), 2)
        self.assertTrue((self.datos / "personajes.json").is_file())
        import time
        self.assertEqual(reparar.arranque_fallido(self.datos, time.time() + 3600), 1)

    def test_el_mismo_error_en_cadena_se_anota_una_vez(self):
        r = reparar.Reparador(self.lib)
        with patch.object(reparar, "REPETIDOS", reparar.Repetidos()):
            for _ in range(411):
                try:
                    None.get("x")
                except AttributeError as error:
                    r.anotar("lista", error)
        self.assertEqual((self.datos / "errores.log").read_text(encoding="utf-8").count("Traceback"), 1)

    def test_una_direccion_rara_no_tumba_la_preparacion(self):
        import http.client
        from puente import medidas, personaje_web
        for modulo in (medidas, personaje_web):
            self.assertTrue(issubclass(http.client.InvalidURL, modulo.ERRORES))
            self.assertTrue(issubclass(http.client.IncompleteRead, modulo.ERRORES))

    def test_miniatura_a_medio_escribir(self):
        import os
        self.lib.thumbs.mkdir(parents=True, exist_ok=True)
        rota = self.lib.thumbs / "a.jpg"
        rota.write_bytes(b"")
        os.utime(rota, (1, 1))
        self.assertEqual(len(reparar.Reparador(self.lib).miniaturas()[0]), 1)
        self.assertFalse(rota.exists())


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

    def test_lee_por_que_cayo_y_aparta_el_complemento_culpable(self):
        comfy = self.datos / "ComfyUI"
        (comfy / "custom_nodes/NodoRoto").mkdir(parents=True)
        self.motor.ultimo = ("python", str(comfy / "main.py"))
        self.motor.log_path = self.datos / "comfyui.log"
        self.motor.log_path.write_text('Traceback (most recent call last):\n  File "X:\\ComfyUI\\custom_nodes\\NodoRoto\\a.py"\n'
                                       "ModuleNotFoundError: No module named 'x'\n", encoding="utf-8")
        primero = self.r.reparar()["reparado"][0]
        self.assertIn("componente", primero)
        self.assertTrue((comfy / "custom_nodes/NodoRoto").is_dir())             # primero, solo reiniciar
        self.assertIn("NodoRoto", self.r.reparar()["reparado"][0])              # no alcanzó: se escala
        self.assertTrue((comfy / "custom_nodes/NodoRoto.disabled").is_dir())

    def test_causas_del_motor(self):
        for texto, dicho in (("RuntimeError: Found no NVIDIA driver", "controlador"), ("OSError: [WinError 1455] x", "memoria"),
                             ("OSError: [Errno 28] No space left on device", "disco")):
            self.assertIn(dicho, reparar.diagnosticar_motor("Traceback (most recent call last)\n" + texto)[0])
        self.assertEqual(reparar.diagnosticar_motor("todo bien"), ("", ""))

    def test_imagenes_que_fallan_seguidas_reinician_el_motor(self):
        self.r.engine = SimpleNamespace(request=lambda *a: {"queue_running": []}, fallas_seguidas=2)
        self.motor.owns_process = lambda: True
        self.assertIn("limpio", self.r.reparar()["reparado"][0])
        self.assertEqual((self.motor.encendidos, self.motor.ultimo), (1, ("python", "main.py")))
        self.assertEqual(self.r.reparar()["reparado"], [])

    def test_lo_que_se_repite_se_dice_aun_despues_de_reiniciar(self):
        for _ in range(3):
            informe = reparar.Reparador(self.lib)
            (self.datos / "lotes.json").write_text("{", encoding="utf-8")
            informe = informe.reparar()
        self.assertIn("Pasó 3 veces", " ".join(informe["pendiente"]))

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


class Entrenamiento(Base):
    def test_trabado_se_corta_y_uno_que_trabaja_no(self):
        carpeta = self.datos / "entrenamientos/2x"
        carpeta.mkdir(parents=True)
        (carpeta / "registro.log").write_text("x", encoding="utf-8")
        marca = {"pid": 7, "nombre": "M", "log": str(carpeta / "registro.log")}
        r = reparar.Reparador(self.lib)
        with patch("puente.procesos.entrenamiento_activo", return_value=marca), patch("puente.procesos.terminar", return_value=True) as fin, \
                patch("puente.procesos.tiempo_cpu", side_effect=[10, 90, 90.5, 90.6]):
            r.entrenamiento()
            r._entreno = (*r._entreno[:3], r._entreno[3] - reparar.ENTRENO_TRABADO - 1)
            self.assertEqual(r.entrenamiento(), ([], []))       # usó el procesador: trabaja
            self.assertEqual(r.entrenamiento(), ([], []))       # quieto, pero recién
            r._entreno = (*r._entreno[:3], r._entreno[3] - reparar.ENTRENO_TRABADO - 1)
            self.assertIn("se retoma", r.entrenamiento()[0][0])
        fin.assert_called_once_with(7)

    def test_el_procesador_se_mide(self):
        import os
        from puente.procesos import tiempo_cpu
        self.assertGreater(tiempo_cpu(os.getpid()), 0)

    def test_un_modelo_cortado_se_avisa(self):
        comfy = self.datos / "ComfyUI"
        lora(comfy / "models/vae/bien.safetensors")
        lora(comfy / "models/vae/mal.safetensors", cortada=True)
        (comfy / "main.py").write_text("", encoding="utf-8")
        r = reparar.Reparador(self.lib, SimpleNamespace(motor_paths=lambda: ("p", str(comfy / "main.py"))))
        self.assertEqual(len(r.modelos()[1]), 1)
        self.assertIn("mal.safetensors", r.modelos()[1][0])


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

    def test_el_puente_que_se_detuvo_vuelve_a_atender(self):
        with bridge(port=0, library=self.lib, discovery_port=0) as s:
            puerto = s.server_address[1]
            s.shutdown()                                   # murió el hilo que atiende
            s.reparador._puente[2]["servidor"].join(5)
            self.assertIn("volvió a atender", s.reparador.puente_vivo()[0][0])
            self.assertEqual(self.pedir(puerto, "/api/reparar")[0], 200)
            with patch.object(reparar.Reparador, "_contesta", return_value=False), patch.object(reparar.time, "sleep"):
                self.assertIn("se reinició", s.reparador.puente_vivo()[0][0])   # colgado: puerto nuevo, misma dirección
            self.assertEqual(s.server_address[1], puerto)
            self.assertEqual(self.pedir(puerto, "/api/reparar")[0], 200)
            self.assertEqual(s.reparador.puente_vivo(), ([], []))

    def test_la_conexion_por_internet_trabada_se_reinicia(self):
        pasos = []
        conector = SimpleNamespace(querido=True, estado={"estado": "error"}, detener=lambda: pasos.append("no"), iniciar=lambda: pasos.append("si"))
        r = reparar.Reparador(self.lib)
        r.conector = conector
        with patch.object(r, "_hay_internet", return_value=False) as red:
            r.conexion_internet()
            r._conector_mal -= reparar.CADA
            r.conexion_internet()
            self.assertEqual(pasos, [])                    # sin internet en la casa no es culpa suya
            red.return_value = True
            self.assertEqual(len(r.conexion_internet()[0]), 1)
            self.assertEqual(pasos, ["no", "si"])
            conector.estado = {"estado": "esperando", "enlace": "x"}
            self.assertEqual((r.conexion_internet()[0], pasos), ([], ["no", "si"]))
            conector.estado, r._url_vista = {"estado": "activo", "url": "https://x"}, -9999
            with patch.object(r, "_abre", return_value=True):
                self.assertEqual(r.conexion_internet(), ([], []))

    def test_la_conexion_por_internet_se_prueba_por_la_direccion_publica(self):
        # 27-12-2026: con Tailscale en la PC el nombre daba la dirección interna y se reiniciaba cada 21 minutos.
        abre, url = reparar.Reparador._abre, "https://kizuna.ejemplo.ts.net"
        with patch.object(reparar.Reparador, "_entra", side_effect=lambda host, ip, puerto: ip == "2.2.2.2") as entra:
            with patch.object(reparar.Reparador, "_publicas", return_value=["1.1.1.1", "2.2.2.2"]):
                self.assertTrue(abre(url))
            self.assertEqual(entra.call_args.args, ("kizuna.ejemplo.ts.net", "2.2.2.2", 443))
            with patch.object(reparar.Reparador, "_publicas", return_value=["1.1.1.1"]):
                self.assertFalse(abre(url))                # publicada y no contesta: caída de verdad
            with patch.object(reparar.Reparador, "_publicas", return_value=[]):
                self.assertFalse(abre(url))                # el nombre ya no está en internet
            with patch.object(reparar.Reparador, "_publicas", return_value=None):
                self.assertTrue(abre(url))                 # no se pudo preguntar: no se da por caída

    def test_las_direcciones_publicas_salen_de_afuera(self):
        import io
        import urllib.request
        bien = b'{"Status":0,"Answer":[{"type":5,"data":"otro."},{"type":1,"data":"2.2.2.2"}]}'
        publicas = reparar.Reparador._publicas
        for respuestas, esperado in (([bien, bien], ["2.2.2.2"]), ([OSError(), bien], ["2.2.2.2"]),
                                     ([b'{"Status":3}', OSError()], []), ([b'{"Status":2}', b"<html>"], None),
                                     ([OSError(), OSError()], None)):
            efectos = [r if isinstance(r, Exception) else io.BytesIO(r) for r in respuestas]
            with patch.object(urllib.request, "urlopen", side_effect=efectos):
                self.assertEqual(publicas("kizuna.ejemplo.ts.net"), esperado)

    def test_el_guardian_del_puente_solo(self):
        from windows import guardian
        texto = guardian.script(1, self.datos, self.datos / "t.log", "C:/k.exe", solo_puente=True)
        self.assertIn("--solo-puente", texto)
        self.assertNotIn("schtasks", texto)
        self.assertIn("relanza el puente", texto)
        self.assertIn("schtasks", guardian.script(1, self.datos, self.datos / "t.log", "C:/k.exe"))

    def test_una_revision_que_falla_no_frena_a_las_demas(self):
        r = reparar.Reparador(self.lib)
        (self.datos / "lotes.json").write_text("{", encoding="utf-8")
        with patch.object(r, "motor_vivo", side_effect=RuntimeError("x"), __name__="motor_vivo"):
            self.assertEqual(len(r.reparar()["reparado"]), 1)


if __name__ == "__main__":
    unittest.main()
