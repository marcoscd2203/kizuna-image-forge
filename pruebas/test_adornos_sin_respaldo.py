"""Ani (26-12-2026): la ficha y la prueba pedían cadena, collar y cruces que solo el etiquetador veía, y no el corsé ni las cintas."""
import argparse
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "entrenador"))
import entrenar_lora as e  # noqa: E402

TRAJE = {"black_dress", "off-shoulder_dress", "black_gloves", "fishnet_thighhighs", "frills", "puffy_sleeves"}
LAMINAS = [TRAJE | {"chain", "collar", "black_shirt"}, TRAJE | {"cross_earrings"}, set(TRAJE), TRAJE | {"choker"}]


class Adornos(unittest.TestCase):
    def test_un_adorno_de_una_sola_lamina_no_es_suyo(self):
        resto = [set(TRAJE) for _ in range(20)]
        self.assertEqual(e.adornos_sin_respaldo(LAMINAS, resto), ["chain", "collar", "cross_earrings"])

    def test_si_los_demas_lo_dibujan_queda(self):
        resto = [TRAJE | {"cross_earrings", "chain"} for _ in range(20)]
        self.assertEqual(e.adornos_sin_respaldo(LAMINAS, resto), ["collar"])

    def test_otro_traje_o_pocas_imagenes_no_opinan(self):
        self.assertEqual(e.adornos_sin_respaldo(LAMINAS, [{"kimono", "obi", "sandals"}] * 20), [])
        self.assertEqual(e.adornos_sin_respaldo(LAMINAS, [set(TRAJE)] * 5), [])
        self.assertEqual(e.adornos_sin_respaldo(LAMINAS[:2], [set(TRAJE)] * 20), [])

    def test_el_cuello_de_la_ropa_no_es_un_collar(self):
        laminas = [TRAJE | {"sailor_collar", "white_collar"}, TRAJE, TRAJE]
        self.assertEqual(e.adornos_sin_respaldo(laminas, [set(TRAJE)] * 20), [])

    def test_lo_que_la_gente_etiqueta_se_suma(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            muestras = []

            def suma(nombre, etiquetas):
                m = Path(d) / nombre
                m.with_suffix(".txt").write_text(", ".join(sorted(etiquetas)), encoding="utf-8")
                muestras.append(m)
            for i, x in enumerate(LAMINAS):
                suma(f"referencia-usuario-{i}.png", x)
            for i in range(12):
                suma(f"danbooru-{i}.png", TRAJE | ({"corset", "arm_ribbon"} if i < 8 else {"black_bow"}))
            ropa = e.ropa_del_diseno(argparse.Namespace(disparador="x", base_texto="1girl", notas=[]), muestras)
        self.assertIn("corset", ropa)
        self.assertIn("arm_ribbon", ropa)
        self.assertNotIn("black_bow", ropa)
        self.assertNotIn("black_shirt", ropa)   # es el mismo vestido visto en un busto

    def test_el_traje_de_playa_del_usuario_no_se_mezcla(self):
        uniforme = "white_shirt, collared_shirt, green_skirt, plaid_skirt, pink_belt, black_bowtie, choker"
        playa = "white_shirt, collared_shirt, red_bikini, sarong, crop_top, choker, see-through_shirt"
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            muestras = []
            for i, x in enumerate((playa, uniforme, uniforme)):
                m = Path(d) / f"referencia-usuario-{i}.png"
                m.with_suffix(".txt").write_text(x, encoding="utf-8")
                muestras.append(m)
            ropa = e.ropa_del_diseno(argparse.Namespace(disparador="x", base_texto="1girl", notas=[]), muestras)
        self.assertIn("green_skirt", ropa)
        for t in ("red_bikini", "sarong", "crop_top", "see-through_shirt"):
            self.assertNotIn(t, ropa)


if __name__ == "__main__":
    unittest.main()
