"""Las claves vuelven solas de la copia cifrada, sin programas externos."""
import json
import sys

import pytest

from puente import boveda, reparar

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="cifrado de Windows")
GEMINI = json.dumps({"clave": "clave-de-prueba-ñ", "activo": True})


@pytest.fixture
def datos(tmp_path, monkeypatch):
    monkeypatch.setattr(boveda, "VUELTAS", 1000)
    monkeypatch.setattr(boveda, "_unidades", lambda: [tmp_path / "disco"])
    carpeta = tmp_path / "datos"
    carpeta.mkdir()
    (carpeta / "gemini.json").write_text(GEMINI, encoding="utf-8")
    (carpeta / "preferencias.ini").write_text("[crear]\nx=1\n\n[civitai]\nclave=token-de-prueba\n", encoding="utf-8")
    return carpeta


def test_no_se_lee_ni_se_abre_con_otra_clave_o_modificada(datos):
    boveda.crear(datos, "secreta")
    texto = (datos / boveda.ARCHIVO).read_text(encoding="utf-8")
    assert "prueba" not in texto and "secreta" not in texto
    assert boveda.abrir(texto, "secreta")["civitai"] == "clave=token-de-prueba"
    roto = json.loads(texto)
    roto["datos"] = ("B" if roto["datos"][0] == "A" else "A") + roto["datos"][1:]
    for prueba, clave in ((texto, "otra"), (json.dumps(roto), "secreta"), ("{}", "secreta")):
        with pytest.raises(boveda.BovedaError):
            boveda.abrir(prueba, clave)


def test_en_otra_pc_vuelven_solas_con_la_clave_en_una_unidad(datos, tmp_path):
    boveda.crear(datos, "secreta")
    for nombre in ("gemini.json", "preferencias.ini", boveda.RECORDADA):
        (datos / nombre).unlink()
    assert boveda.pide_clave(datos) and not boveda.revisar(datos)
    llave = tmp_path / "disco" / boveda.RECUPERACION
    llave.parent.mkdir(parents=True)
    llave.write_text("secreta\n", encoding="utf-8")
    boveda._vista.clear()
    assert len(reparar.revisar_datos(datos)) == 2
    assert (datos / "gemini.json").read_text(encoding="utf-8") == GEMINI
    assert "clave=token-de-prueba" in (datos / "preferencias.ini").read_text(encoding="utf-8")


def test_escrita_una_vez_queda_recordada(datos):
    boveda.crear(datos, "secreta")
    (datos / boveda.RECORDADA).unlink()
    (datos / "gemini.json").unlink()
    with pytest.raises(boveda.BovedaError):
        boveda.recuperar(datos, "mala")
    assert boveda.recuperar(datos, " secreta ") and not boveda.pide_clave(datos)


def test_una_clave_nueva_entra_y_una_borrada_no_vuelve(datos):
    boveda.crear(datos, "secreta")
    (datos / "gemini.json").write_text(json.dumps({"clave": "nueva"}), encoding="utf-8")
    boveda.revisar(datos)
    abrir = lambda: boveda.abrir((datos / boveda.ARCHIVO).read_text(encoding="utf-8"), "secreta")  # noqa: E731
    assert "nueva" in abrir()["gemini.json"]
    (datos / "gemini.json").write_text(json.dumps({"clave": "", "activo": False}), encoding="utf-8")
    assert not boveda.revisar(datos) and "gemini.json" not in abrir()


def test_sin_boveda_no_hace_nada(datos):
    antes = sorted(p.name for p in datos.iterdir())
    assert not boveda.revisar(datos) and sorted(p.name for p in datos.iterdir()) == antes
