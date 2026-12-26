"""Carácter y rutina de la ficha al crear o reentrenar (pedido del 26-12-2026): Gabriel, Raphiel y las hololive quedaban sin
nada, y a Sajuna le tocaba «jardinería» por la serie que le gusta, «Flower Princess»."""
import unittest
from unittest import mock

from puente import medidas, perfil_web as w
from puente.personalidad import profile

GABRIEL = """== Personality ==
Originally, Gabriel was a prodigy angel. She had a polite and diligent personality. When she discovered an online MMORPG, her behavior changed. As a Fallen Angel, Gabriel became sarcastic, uncaring, and lazy.

During cooking class, she buys food she wants to eat."""


class Caracter(unittest.TestCase):
    def test_como_era_antes_no_cuenta(self):
        self.assertEqual(set(w.rasgos(GABRIEL)), {"sarcástica", "perezosa"})

    def test_el_antes_pegado_a_la_ficha_tampoco(self):
        self.assertEqual(set(w.rasgos("occupation: Student Originally, she was polite. Now she is lazy.")), {"perezosa"})

    def test_lo_que_la_distingue_va_primero(self):
        self.assertEqual(w.rasgos("She is kind, polite and loyal, but sadistic.")[0], "burlona")

    def test_sin_antes_no_se_pierde_nada(self):
        self.assertEqual(set(w.rasgos("She is kind and shy. She is loyal.")), {"amable", "tímida", "leal"})

    def test_la_rutina_es_lo_que_hace(self):
        self.assertEqual(w.rutina(GABRIEL), ["playing games, handheld game console"])
        self.assertEqual(w.rutina("She loves the Flower Princess Blaze series."), [])
        self.assertIn("cooking, holding ladle, apron", w.rutina("She enjoys cooking for her friends."))

    def test_los_rasgos_nuevos_se_ven_en_la_cara(self):
        for rasgo in ("Perezosa.", "Burlona."):
            self.assertTrue(profile({"notas": "Personalidad — " + rasgo})[3], rasgo)
        self.assertFalse(profile({"notas": "Personalidad — Extravagante."})[3])

    def test_adivina_la_wiki_abreviada(self):
        self.assertIn("gabdro", medidas._subdominios(["Gabriel DropOut"]))

    def test_un_nombre_suelto_no_toma_el_caracter_de_otra(self):
        with mock.patch.object(w, "textos", return_value=[("AniList", "", "She is shy.")]), \
                mock.patch.object(w._medidas, "buscar", return_value={}):
            self.assertEqual(w.perfil("Yuki")["personalidad"], "")
            self.assertEqual(w.perfil("Yuki", "animates")["personalidad"], "Tímida.")
            self.assertEqual(w.perfil("Yuki Nagato")["personalidad"], "Tímida.")

    def leer(self, paginas, serie, titulo=""):
        usadas = []

        def pagina(base, nombre):
            sub = base.split("//")[1].split(".")[0]
            if base.count("/") > 3:
                return "", ""
            usadas.append(sub)
            return paginas.get(sub, ""), base
        with mock.patch.object(w, "_pedir", side_effect=OSError), mock.patch.object(w, "_baike", return_value=("", "")), \
                mock.patch("puente.fuentes_extra.resolve", side_effect=OSError), mock.patch.object(w, "_pagina_fandom", pagina), \
                mock.patch.object(w, "_wikis_fandom", lambda t: (s for s in medidas._subdominios(t) if s in paginas)):
            return w.textos("X Y", serie), usadas

    def test_si_una_wiki_esta_vacia_lee_la_otra(self):
        salida, _ = self.leer({"gabriel": "== Personality ==\nTBA", "gabdro": GABRIEL}, "gabriel_dropout")
        self.assertEqual(set(w.rasgos("\n".join(p for _, _, p in salida))), {"sarcástica", "perezosa"})

    def test_con_la_primera_alcanza_si_dice_su_caracter(self):
        _, usadas = self.leer({"gabriel": GABRIEL, "gabdro": GABRIEL}, "gabriel_dropout")
        self.assertEqual(usadas, ["gabriel"])

    def test_las_vtubers_tienen_su_wiki(self):
        salida, _ = self.leer({"virtualyoutuber": "== Personality ==\nShe is playful."}, "hololive")
        self.assertEqual(w.rasgos(salida[0][2]), ["juguetona"])

    def entrenar(self, *respuestas):
        """Lo que queda en perfil.json, cuántas veces buscó y lo que avisó."""
        import json
        import tempfile
        from pathlib import Path
        from windows.entrenamiento import Entrenador
        t, avisos = object.__new__(Entrenador), []
        t._etapa, t._leer_hojas = (lambda texto, **k: avisos.append(texto)), (lambda *a, **k: None)
        t._ficha_con_gemini = lambda hallado, *a: hallado
        with tempfile.TemporaryDirectory() as d, mock.patch("windows.entrenamiento.ESPERA_PERFIL", 0), \
                mock.patch("puente.medidas_web.resultados_web", return_value=[]), \
                mock.patch.object(w, "perfil", side_effect=list(respuestas)) as buscar:
            t._buscar_medidas(d, "X Y", "", "")
            return json.loads((Path(d) / "perfil.json").read_text(encoding="utf-8")), buscar.call_count, " ".join(avisos)

    def test_si_nadie_contesta_vuelve_a_buscar(self):
        lleno = {"personalidad": "Perezosa.", "rutina": "sleeping", "fuentes": ["AniList"], "medidas": {}}
        perfil, veces, avisos = self.entrenar({"fuentes": []}, lleno)
        self.assertEqual((perfil["personalidad"], perfil["rutina"], veces), ("Perezosa.", "sleeping", 2))
        self.assertNotIn("no hay publicado", avisos)

    def test_si_la_wiki_lo_freno_vuelve_y_no_pierde_lo_hallado(self):
        a_medias = {"fuentes": ["Danbooru"], "frenado": True, "rutina": "sleeping"}
        perfil, veces, _ = self.entrenar(a_medias, {"fuentes": ["wiki"], "personalidad": "Burlona.", "rutina": ""})
        self.assertEqual((perfil["personalidad"], perfil["rutina"], veces), ("Burlona.", "sleeping", 2))

    def test_un_429_se_nota(self):
        from urllib.error import HTTPError
        frenos = medidas.FRENOS[0]
        with mock.patch.object(medidas, "_pedir_directo", side_effect=HTTPError("u", 429, "x", {}, None)):
            self.assertRaises(HTTPError, medidas._pedir, "https://ejemplo.invalid")
        self.assertEqual(medidas.FRENOS[0], frenos + 1)

    def test_si_contestaron_y_no_dicen_nada_avisa(self):
        perfil, veces, avisos = self.entrenar({"fuentes": ["AniList"], "rutina": "sleeping"})
        self.assertEqual((perfil["personalidad"], veces), ("", 1))
        self.assertIn("no hay publicado su personalidad:", avisos)


if __name__ == "__main__":
    unittest.main()
