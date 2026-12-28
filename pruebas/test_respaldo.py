"""Respaldo en GitHub contra un GitHub de mentira: sube lo nuevo o distinto, saltea lo idéntico y restaura lo que falta."""
import base64
import hashlib
import json
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from puente import boveda, escena, respaldo


def lora(relleno):
    cabeza = json.dumps({"a": {"dtype": "U8", "shape": [len(relleno)], "data_offsets": [0, len(relleno)]}}).encode()
    return struct.pack("<Q", len(cabeza)) + cabeza + relleno


class Falso:
    def __init__(self):
        self.privado, self.assets, self.archivos, self.subidas, self.proximo = True, {}, {}, 0, 1
        self.fuga, self.cortar = False, False
        yo = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def dar(self, codigo, datos=None, crudo=None, **cab):
                cuerpo = crudo if crudo is not None else json.dumps(datos or {}).encode()
                self.send_response(codigo)
                for k, v in cab.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            def todo(self):
                u = urlsplit(self.path)
                partes, m = u.path.strip("/").split("/"), self.command
                cuerpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if partes[0] == "descarga":
                    yo.fuga |= bool(self.headers.get("Authorization"))
                    datos = yo.assets[int(partes[1])]["datos"]
                    return self.dar(200, crudo=datos[:-1] if yo.cortar else datos)
                if self.headers.get("Authorization") != "Bearer t0ken":
                    return self.dar(401)
                if u.path == "/user":
                    return self.dar(200, {"login": "alguien"})
                resto = partes[3:]
                if not resto:
                    return self.dar(200, {"private": yo.privado})
                if resto[0] == "contents":
                    ruta = "/".join(resto[1:])
                    if m == "PUT":
                        yo.archivos[ruta] = base64.b64decode(json.loads(cuerpo)["content"])
                        return self.dar(200)
                    if ruta not in yo.archivos:
                        return self.dar(404)
                    return self.dar(200, {"content": base64.b64encode(yo.archivos[ruta]).decode(), "sha": "x"})
                if resto[1:2] == ["tags"]:
                    return self.dar(200, {"id": 7})
                if resto[1] == "assets":
                    n = int(resto[2])
                    if m == "DELETE":
                        del yo.assets[n]
                        return self.dar(204)
                    if m == "PATCH":
                        yo.assets[n].update(json.loads(cuerpo))
                        return self.dar(200)
                    return self.dar(302, Location=f"/descarga/{n}")
                if m == "POST":
                    q = parse_qs(u.query)
                    yo.subidas += 1
                    return self.dar(201, yo.vista(yo.poner(q["name"][0], cuerpo, q["label"][0])))
                pagina = int(parse_qs(u.query)["page"][0])
                self.dar(200, [yo.vista(n) for n in sorted(yo.assets)][(pagina - 1) * 100:pagina * 100])
            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = todo
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.servidor.server_port}"

    def poner(self, nombre, datos, etiqueta=None, estado="uploaded"):
        n, self.proximo = self.proximo, self.proximo + 1
        self.assets[n] = {"name": nombre, "label": etiqueta, "datos": datos, "state": estado}
        return n

    def vista(self, n):
        a = self.assets[n]
        return {"id": n, "name": a["name"], "label": a["label"], "state": a["state"], "size": len(a["datos"]),
                "digest": "sha256:" + hashlib.sha256(a["datos"]).hexdigest()}

    def hay(self):
        return {a["label"] or a["name"]: a["datos"] for a in self.assets.values()}


@pytest.fixture
def todo(tmp_path, monkeypatch):
    falso = Falso()
    monkeypatch.setattr(respaldo, "API", falso.url)
    monkeypatch.setattr(respaldo, "SUBIDAS", falso.url)
    monkeypatch.setattr(respaldo, "token", lambda datos: "t0ken")
    monkeypatch.setattr(boveda, "VUELTAS", 1000)
    monkeypatch.setattr(boveda, "_unidades", lambda: [])
    datos, loras = tmp_path / "datos", tmp_path / "loras"
    datos.mkdir()
    loras.mkdir()
    yield falso, datos, loras, respaldo.Respaldo()
    falso.servidor.shutdown()
    falso.servidor.server_close()


def esperar(s):
    for _ in range(400):
        if not s.ocupado():
            return s.estado()
        time.sleep(0.02)
    raise AssertionError("no terminó")


def test_sube_lo_nuevo_y_lo_distinto_y_saltea_lo_identico(todo):
    gh, datos, loras, s = todo
    (loras / "Igual.safetensors").write_bytes(lora(b"igual"))
    (loras / "Reentrenada.safetensors").write_bytes(lora(b"nueva version"))
    (loras / "Miku (voc)∞.safetensors").write_bytes(lora(b"miku"))
    (loras / "Civi.safetensors").write_bytes(lora(b"civi"))
    (loras / "Civi.safetensors.civitai.json").write_text("{}")
    (loras / "Cortada.safetensors").write_bytes(lora(b"cortada")[:-2])
    gh.poner("Igual.safetensors", lora(b"igual"))
    gh.poner("Reentrenada.safetensors", lora(b"vieja"))
    gh.poner("Cortada.safetensors", lora(b"cortada"))
    gh.poner("resto", b"xx", estado="starter")
    assert s.subir(datos, loras)
    fin = esperar(s)
    assert fin["estado"] == "listo", fin
    assert gh.subidas == 2 and "Se subieron 2 LoRA" in fin["texto"] and "1 están dañadas" in fin["texto"]
    assert gh.hay() == {"Igual.safetensors": lora(b"igual"), "Reentrenada.safetensors": lora(b"nueva version"),
                        "Miku (voc)∞.safetensors": lora(b"miku"), "Cortada.safetensors": lora(b"cortada")}
    assert not any(a["name"].startswith(respaldo.TEMPORAL) for a in gh.assets.values())
    s.subir(datos, loras)
    assert "no se subió ninguna" in esperar(s)["texto"] and gh.subidas == 2
    s.subir(datos, loras, con_civitai=True)
    esperar(s)
    assert gh.subidas == 3 and "Civi.safetensors" in gh.hay()


def test_nada_sale_si_el_repositorio_no_es_privado(todo):
    gh, datos, loras, s = todo
    gh.privado = False
    (loras / "A.safetensors").write_bytes(lora(b"a"))
    s.subir(datos, loras)
    assert esperar(s)["estado"] == "error" and not gh.assets and not gh.archivos


def test_restaura_lo_que_falta_y_no_toca_lo_demas(todo, monkeypatch):
    gh, datos, loras, s = todo
    vieja = lora(b"vieja")
    huella = hashlib.sha256(lora(b"miku")).hexdigest()
    gh.archivos["loras.json"] = json.dumps([{"archivo": "Miku (voc).safetensors", "sha256": huella}]).encode()
    gh.poner("Miku.voc.safetensors", lora(b"miku"))   # subida antes de que existiera la etiqueta
    gh.poner("Otra.safetensors", vieja, "Otra.safetensors")
    gh.poner("mala", b"x", "../afuera.safetensors")
    (loras / "Otra.safetensors").write_bytes(lora(b"la de esta PC"))
    s.restaurar(datos, loras)
    assert "Se restauraron 1" in esperar(s)["texto"]
    assert (loras / "Miku (voc).safetensors").read_bytes() == lora(b"miku") and not gh.fuga
    assert (loras / "Otra.safetensors").read_bytes() == lora(b"la de esta PC")
    papelera = []
    monkeypatch.setattr("windows.limpieza.a_papelera", lambda p: papelera.append(p.name) or p.unlink() or True)
    s.restaurar(datos, loras, reemplazar=True)
    esperar(s)
    assert (loras / "Otra.safetensors").read_bytes() == vieja and papelera == ["Otra.safetensors"]
    assert sorted(p.name for p in loras.iterdir()) == ["Miku (voc).safetensors", "Otra.safetensors"]


def test_una_descarga_cortada_no_queda(todo):
    gh, datos, loras, s = todo
    gh.poner("A.safetensors", lora(b"aaaa"), "A.safetensors")
    gh.cortar = True
    s.restaurar(datos, loras)
    fin = esperar(s)
    assert "1 no se pudieron" in fin["texto"] and fin["avisos"] and not list(loras.iterdir())


@pytest.fixture
def opciones(todo):
    antes = escena.CUSTOM_STATE["path"]
    escena.use_custom_file(todo[1] / "escena_personal.json")
    yield todo
    if antes:
        escena.use_custom_file(antes)
    else:
        escena.CUSTOM_STATE["path"] = None
        escena._set_added({})
        escena._apply_custom({})


def test_escena_va_y_vuelve_sin_pisar_lo_de_la_pc(opciones):
    gh, datos, loras, s = opciones
    escena.save_option("fondo", "Mi balcón", "balcony, night")
    escena.save_outfit("Mi traje", "red dress, bow")
    s.subir(datos, loras, loras=False)
    assert "opciones de Escena" in esperar(s)["texto"] and gh.subidas == 0
    escena.delete_option("fondo", "Mi balcón")
    escena._write_added({"Mi traje": "blue dress", "Otro": "hat"})
    s.restaurar_escena(datos)
    fin = esperar(s)
    assert "Volvieron 1" in fin["texto"] and "1 tienen otro texto" in fin["texto"], fin
    assert escena.CUSTOM_STATE["data"]["fondo"]["Mi balcón"] == "balcony, night"
    assert escena.ADDED_OUTFITS == {"Mi traje": "blue dress", "Otro": "hat"}
    s.restaurar_escena(datos, reemplazar=True)
    esperar(s)
    assert escena.ADDED_OUTFITS == {"Mi traje": "red dress, bow", "Otro": "hat"}


def test_opciones_vacias_no_borran_la_copia(todo):
    gh, datos, loras, s = todo
    gh.archivos["datos/vestimenta_agregada.json"] = b'{"Mi traje": "red dress"}'
    for texto in ("{}", "{roto"):
        (datos / "vestimenta_agregada.json").write_text(texto)
        s.subir(datos, loras, loras=False)
        assert "se conservó" in esperar(s)["texto"]
    assert b"red dress" in gh.archivos["datos/vestimenta_agregada.json"]


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="cifrado de Windows")
def test_la_clave_de_gemini_vuelve_y_no_viaja_en_claro(todo):
    gh, datos, loras, s = todo
    (datos / "gemini.json").write_text(json.dumps({"clave": "la-buena", "activo": True}))
    boveda.crear(datos, "secreta")
    s.subir(datos, loras, loras=False)
    esperar(s)
    assert b"la-buena" not in gh.archivos[respaldo.BOVEDA] and b"secreta" not in gh.archivos[respaldo.BOVEDA]
    (datos / "gemini.json").write_text(json.dumps({"clave": "", "activo": False, "imagenes": False}))
    boveda.revisar(datos)
    s.subir(datos, loras, loras=False)   # sin clave en la PC: la copia buena no se pisa
    assert "tiene una que falta" in esperar(s)["texto"]
    for nombre in (boveda.ARCHIVO, boveda.RECORDADA):   # otra PC
        (datos / nombre).unlink()
    s.restaurar_claves(datos)
    assert "clave de recuperación" in esperar(s)["error"]
    s.restaurar_claves(datos, "otra")
    assert "no abre" in esperar(s)["error"]
    s.restaurar_claves(datos, "secreta")
    assert esperar(s)["estado"] == "listo"
    vuelta = json.loads((datos / "gemini.json").read_text(encoding="utf-8"))
    assert vuelta["clave"] == "la-buena" and vuelta["imagenes"] is False
    assert "la-buena" not in json.dumps(s.estado())


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="cifrado de Windows")
def test_el_token_guardado_queda_cifrado(tmp_path):
    respaldo.guardar_token(tmp_path, " ghp_prueba ")
    assert b"ghp_prueba" not in (tmp_path / respaldo.LLAVE).read_bytes() and respaldo.token(tmp_path) == "ghp_prueba"
    respaldo.guardar_token(tmp_path, "")
    assert not (tmp_path / respaldo.LLAVE).exists()
