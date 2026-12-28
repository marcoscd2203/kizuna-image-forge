"""Los trajes alternativos se completan con su lámina oficial, se pintan y se comparan con ella."""
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "entrenador")]
import trajes_fieles as t  # noqa: E402
from windows import objetivos  # noqa: E402
from windows.entrenamiento import Entrenador  # noqa: E402


def prenda(x):
    return bool(re.search(r"dress|apron|headdress|shoes|socks|skirt|shirt", x))


def color(x):
    return next((c for c in ("black", "white", "red") if x.startswith(c + "_")), "")


def test_completa_colores_y_prendas_sin_contradecir():
    lamina = {"black_dress": 0.9, "white_apron": 0.8, "red_shoes": 0.7, "white_skirt": 0.3, "smile": 0.99, "red_dress": 0.65}
    assert t.completar(["dress", "apron", "maid"], lamina, prenda, color) == ["black_dress", "white_apron", "maid", "red_shoes"]
    assert t.completar(["white_dress"], {"black_dress": 0.9}, prenda, color) == ["white_dress"]   # el color ya escrito manda


def revisar(segunda):
    pedidos = []
    lamina = {"black_dress": 0.9, "white_apron": 0.9, "red_shoes": 0.8, "maid_headdress": 0.8}

    def pintar(lista):
        pedidos.append(lista)
        return [{"black_dress": 0.9, "white_apron": 0.9} if len(pedidos) == 1 else segunda for _ in lista]
    salida, imagenes = t.revisar({"Mucama": (lamina, ["black_dress", "white_apron", "maid_headdress"])}, lambda px: px, pintar, prenda, color,
                                 lambda _: None)
    return salida["Mucama"], pedidos


def test_lo_que_falta_se_refuerza_y_queda_si_mejora():
    traje, pedidos = revisar({"black_dress": 0.9, "white_apron": 0.9, "red_shoes": 0.5, "maid_headdress": 0.6})
    assert traje["fiel"] and traje["cubre"] == 1 and len(pedidos) == 2
    assert "(red_shoes:1.2)" in traje["prendas"] and "(maid_headdress:1.2)" in traje["prendas"]


def test_si_no_mejora_queda_sin_peso():
    traje, _ = revisar({"black_dress": 0.9})
    assert traje["fiel"] is False and traje["cubre"] == 0.5 and not any("(" in x for x in traje["prendas"])


def test_lee_solo_los_que_tienen_lamina(tmp_path):
    (tmp_path / t.CARPETA).mkdir()
    (tmp_path / t.CARPETA / "a.jpg").write_bytes(b"x")
    (tmp_path / t.CARPETA / "indice.json").write_text(json.dumps({"Mucama": "a.jpg", "Verano": "perdida.jpg"}), encoding="utf-8")
    (tmp_path / "trajes.txt").write_text("Mucama: maid, black_dress\nVerano: hat\nKimono: kimono\n", encoding="utf-8")
    assert list(t.leer(tmp_path)) == ["Mucama"] and t.leer(tmp_path / "nada") == {}


def test_la_ficha_recibe_las_prendas_probadas():
    assert Entrenador.trajes_medidos("Mucama: dress\nKimono: kimono", {"Mucama": {"prendas": ["black_dress", "(apron:1.2)"]}}) \
        == "Mucama: black_dress, (apron:1.2)\nKimono: kimono"


def test_objetivos():
    ficha = {"positivo": "anime_coloring, blue_eyes, long_hair", "ropa": "white_shirt", "trajes": "Mucama: dress, apron",
             "notas": "Personalidad — Alegre y tímida.\nRutina · reading", "medidas": {"altura": 159, "busto": 82, "cintura": 58, "cadera": 84},
             "retrato": "x.png"}
    revision = {n: bien for n, bien, _ in objetivos.revisar(ficha, {"fidelidad": 0.02, "ropa_fiel": 0.9, "sobran": ["cross"], "pruebas": ["a"],
                                                                    "trajes_fieles": {"Mucama": False}, "diseno_fiel": {"detalles": 0.95, "proporcion": 0.2}})}
    assert [n for n, bien in revision.items() if bien is False] == ["traje original fiel", "trajes alternativos completos", "trajes alternativos fieles",
                                                                    "proporciones"]
    assert revision["expresiones"] and revision["fidelidad del personaje"] and revision["deja cambiar la ropa"] is None


def test_no_contradice_el_color_ni_toma_objetos():
    assert t.con_peso(["red_socks", "dress"], ["white_socks", "socks", "dress", "white_apron"], color) \
        == ["red_socks", "(dress:1.2)", "(white_apron:1.2)"]
    assert t.comparar({"holding_ball": 0.9, "black_dress": 0.9, "red_shoes": 0.9}, {"black_dress": 0.9, "red_shoes": 0.9},
                      lambda x: True) == (1.0, [])


def test_informe_solo_aprueba_alternativos_comparados():
    from windows.objetivos import revisar, en_palabras
    ficha = {"trajes": "Gala: red_dress\nViaje: coat"}
    for datos, esperado in [({}, None), ({"Gala": True}, None), ({"Viaje": False}, False),
                            ({"Gala": True, "viaje": True}, True)]:
        revision = revisar(ficha, {"trajes_fieles": datos})
        assert next(b for n, b, _ in revision if n == "trajes alternativos fieles") is esperado
        if esperado is None:
            assert "trajes alternativos fieles" in en_palabras(revision).split("Sin verificar: ")[1]
