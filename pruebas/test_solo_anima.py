"""Se quitó WAI (27-12-2026): solo Anima, sin perder nada de lo guardado cuando se podían usar los dos."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from puente import express  # noqa: E402
from puente.biblioteca import Library  # noqa: E402
from puente.comfy import Comfy, workflow  # noqa: E402
from puente.perfiles import PROFILES, lora_family  # noqa: E402
from windows import entrenamiento  # noqa: E402

WAI = "WAI-Nsfw-Illustrious-17.safetensors"
CARPETAS = {"/models/diffusion_models": ["anima-turbo-v1.1.safetensors", "anima-base-v1.0.safetensors"],
            "/models/checkpoints": [WAI], "/models/text_encoders": ["qwen_3_06b_base.safetensors"],
            "/models/vae": ["qwen_image_vae.safetensors"]}


class CargaDeLaApk(unittest.TestCase):
    def test_cada_espera_cuenta_los_pedidos_que_hace(self):
        """La 2.91 esperaba tres respuestas y pedía dos: Crear quedaba sin modelos y sin poder generar."""
        java = (Path(__file__).resolve().parents[1] / "android/src/studio/nuevo/EstudioNativo.java").read_text(encoding="utf8")
        cuerpo = java.split("void cargarModelos(", 1)[1].split("\n    }\n", 1)[0]
        self.assertEqual(int(cuerpo.split("new Espera(", 1)[1].split(",", 1)[0]), cuerpo.count("api.get("))


class SoloAnima(unittest.TestCase):
    def test_el_modelo_wai_instalado_no_aparece(self):
        motor = Comfy()
        with mock.patch.object(motor, "request", side_effect=lambda ruta, *a, **k: CARPETAS[ruta]):
            modelos = motor.models()
        self.assertEqual(["anima-turbo-v1.1.safetensors", "anima-base-v1.0.safetensors"], [m["nombre"] for m in modelos])
        self.assertEqual({"anima"}, {m["familia"] for m in modelos})
        self.assertEqual({"anima"}, {p["familia"] for p in PROFILES.values()})

    def test_la_imagen_se_arma_con_anima(self):
        nodos = workflow({"nombre": "anima-turbo-v1.1.safetensors", "familia": "anima"}, "1girl", "", 832, 1216)
        tipos = {n["class_type"] for n in nodos.values()}
        self.assertIn("UNETLoader", tipos)
        self.assertFalse(tipos & {"CheckpointLoaderSimple", "ControlNetLoader"})
        for nodo in nodos.values():   # ningún enlace a un nodo que ya no está
            for valor in nodo["inputs"].values():
                if isinstance(valor, list) and len(valor) == 2 and isinstance(valor[0], str):
                    self.assertIn(valor[0], nodos)

    def test_la_ficha_conserva_sus_lora_al_guardar(self):
        with tempfile.TemporaryDirectory() as carpeta:
            loras = [{"nombre": "Alina-Clover.safetensors", "fuerza": 1.0}, {"nombre": "Alina-Clover-WAI.safetensors", "fuerza": 1.0}]
            vieja = {"id": "a1", "nombre": "Alina", "positivo": "1girl", "loras": loras, "illustrious": "",
                     "medidas": {"busto": 80, "cintura": 56, "cadera": 82, "altura": 158}}
            Path(carpeta, "personajes.json").write_text(json.dumps([vieja]), encoding="utf-8")
            biblioteca = Library(Path(carpeta))
            ficha = biblioteca.save_character(dict(biblioteca.character("a1"), notas="x", illustrious="de una APK vieja"))
            self.assertEqual(loras, ficha["loras"])
            self.assertNotIn("illustrious", ficha)

    def test_la_lora_de_wai_se_reconoce_por_el_nombre(self):
        self.assertEqual("checkpoint", lora_family("Alina-Clover-WAI.safetensors"))
        self.assertEqual("", lora_family("Alina-Clover.safetensors"))
        self.assertEqual("", lora_family("Kawai-Kanata.safetensors"))

    def test_express_solo_trae_anima(self):
        self.assertEqual("anima", express.family_of_base("Anima"))
        self.assertEqual("", express.family_of_base("Illustrious"))
        self.assertEqual("Otro", express._hf_base({"tags": ["base_model:OnomaAI/Illustrious-xl"]}))

    def test_un_pedido_viejo_se_entrena_para_anima(self):
        t = object.__new__(entrenamiento.Entrenador)
        for pedido in ("ambas", "checkpoint", "anima", None):
            self.assertEqual("anima", t.destino(pedido))
        self.assertEqual(["anima"], [d["valor"] for d in t.destinos()])
        with self.assertRaises(ValueError):
            t.guardar_destino("ambas")


if __name__ == "__main__":
    unittest.main()
