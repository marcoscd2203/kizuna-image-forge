import re
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from hashlib import sha256
from hmac import compare_digest, new as hmac_new
import gzip
import hashlib
import json
import mimetypes
import os
import queue
import socket
import sys
import time
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import parse_qs, urlsplit

from puente.retrato_ficha import TrabajoRetratos
from puente.biblioteca import Library, LibraryError, image_kind
from puente.comfy import Comfy, EngineError
from puente.escena import (FORMATS, ICONS as SCENE_ICONS, LOCKED_OPTIONS, RANDOM_ANY, SCENE_OPTIONS, custom_summary,
                           delete_option, option_kind, refresh_custom, restore_options, save_option, shuffle_once, valid_scene)
from puente.express import ExpressError
from puente.express_movil import ExpressMovil
from puente import danbooru, gemini_refinar, personaje_web, registro
from puente.loras import family_of
from puente.perfiles import PROFILES, SAMPLERS, SCHEDULERS, SIZES
from puente.procesos import (relevo_activo, entrenamiento_activo, entrenamiento_terminado, entrenamientos_terminados,
                             fase_entrenamiento, progreso_entrenamiento)
from puente.refinador import character_suggestions, ficha_named, plain, suggestion_detail
from puente.reparar import Reparador
from puente.refinador import _web_design as web_design
from puente.imagenes_web import WebImagesError, base_description, reference_links, save_outfits, search_images
mimetypes.add_type("image/webp", ".webp")

JSON_LIMIT = 262_144
IMAGE_LIMIT = 30_000_000
COOKIE = "asn_sesion"


class Handler(BaseHTTPRequestHandler):
    # HTTP/1.1: la conexión queda abierta entre pedidos (sin otro saludo TCP por cada miniatura en el Wi‑Fi).
    protocol_version = "HTTP/1.1"
    # Conexión ociosa: se cierra sola pasado este tiempo.
    timeout = 45
    body_read = False

    def log_request(self, code="-", size="-"):
        """Registro corto para diagnosticar al celular: hora, IP, método, ruta (sin consulta) y resultado."""
        log = getattr(self.server, "log_path", None)
        if log:
            try:
                path = Path(log)
                if path.exists() and path.stat().st_size > 1_000_000:
                    path.replace(path.with_suffix(".anterior.log"))
                route = urlsplit(self.path).path if hasattr(self, "path") else "-"
                with open(path, "a", encoding="utf-8") as out:
                    out.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {self.address() if hasattr(self, 'headers') else self.client_address[0]} "
                              f"{getattr(self, 'command', '-')} {route} {code}\n")
            except OSError:
                pass
        super().log_request(code, size)

    def log_message(self, format, *args):
        if sys.stderr is None:
            return
        try:
            super().log_message(format, *args)
        except (OSError, ValueError):
            pass

    # Rutas -------------------------------------------------------------------------
    def send_response(self, *args, **kwargs):
        self.contestado = True
        super().send_response(*args, **kwargs)

    def inesperado(self, error, otra_vez=None):
        """Un error que nadie esperaba: antes la conexión se cortaba sin respuesta. Se anota, se repara y, si era una
        lectura, se prueba una vez más."""
        reparador = getattr(self.server, "reparador", None)
        if reparador:
            reparador.fallo(f"{self.command} {self.route}", error)
        if self.contestado:
            self.close_connection = True
            return
        if otra_vez:
            try:
                return otra_vez()
            except (EngineError, LibraryError) as conocido:
                return self.respond(conocido.status, {"error": str(conocido)})
            except Exception:  # noqa: BLE001
                if self.contestado:
                    self.close_connection = True
                    return
        self.respond(500, {"error": "Algo falló en la PC. Ya quedó anotado y se revisó solo: probá de nuevo."})

    def parse(self):
        self.body_read = False
        self.contestado = False
        parts = urlsplit(self.path)
        self.route = parts.path.rstrip("/") or "/"
        self.query = {key: values[-1] for key, values in parse_qs(parts.query).items()}

    def do_GET(self):
        self.parse()
        route = self.route
        if route == "/api/ping":
            self.respond(200, {"app": "anime-studio-nuevo", "nombre": socket.gethostname()})
            return
        if route in ("/", "/apk"):
            self.serve_apk(route == "/apk")
            return
        if not self.authorized():
            return
        try:
            self.handle_get(route)
        except EngineError as error:
            self.respond(error.status, {"error": str(error)})
        except LibraryError as error:
            self.respond(error.status, {"error": str(error)})
        except ExpressError as error:
            self.respond(400, {"error": str(error)})
        except ConnectionError:   # el celular cerró la conexión a mitad de la respuesta
            self.close_connection = True
        except OSError as error:
            if self.contestado:
                self.close_connection = True
                return
            if getattr(self.server, "reparador", None):
                self.server.reparador.fallo(f"GET {route}", error)
            self.respond(500, {"error": "No se pudo leer el archivo en la PC."})
        except Exception as error:  # noqa: BLE001
            self.inesperado(error, lambda: self.handle_get(route))

    def handle_get(self, route):
        server = self.server
        engine = server.engine
        library = server.library
        if route == "/api/estado":
            self.respond(200, self.status())
        elif route == "/api/limpieza":
            from windows import limpieza
            self.respond(200, {**limpieza.SERVICIO.estado(),
                               **limpieza.ajustes(getattr(server.desktop, "preferences", None))})
        elif route == "/api/respaldo":
            from puente import respaldo
            self.respond(200, respaldo.SERVICIO.estado())
        elif route == "/api/info":
            self.respond(200, self.info())
        elif route == "/api/reparar":   # lo último que reparó, sin revisar de nuevo
            self.respond(200, server.reparador.informe)
        elif route == "/api/registro":
            carpeta, fuente = library.data_dir, self.query.get("fuente", "")
            if not fuente:
                self.respond(200, {"fuentes": registro.lista(carpeta)})
            elif fuente not in registro.FUENTES:
                self.respond(404, {"error": "No existe ese registro."})
            else:
                self.respond(200, {"fuente": fuente, "lineas": registro.leer(
                    carpeta, fuente, self.query.get("lineas", 200), self.query.get("buscar", ""),
                    self.query.get("desde", ""), server.pairing_key or "")})
        elif route == "/api/modelos":
            models = engine.models()
            if server.desktop and getattr(server.desktop, "model_settings", None):
                for model in models:
                    try:
                        model["ajustes"] = server.desktop.model_settings(model)
                    except Exception:
                        pass
            self.respond(200, {"modelos": models})
        elif route == "/api/loras":
            names = engine.request("/models/loras")
            folder = self.loras_folder()
            self.respond(200, {"loras": names, "familias": {name: family_of(folder, name) for name in names}})
        elif route == "/api/controlnet":
            self.respond(200, {"modelos": []})   # ControlNet salió con WAI; las APK de antes lo siguen pidiendo
        elif route == "/api/escena/sortear":
            self.respond(200, {"opciones": shuffle_once()})
        elif route == "/api/escena":
            refresh_custom()
            summary = custom_summary()
            self.respond(200, {"formatos": [{"id": key, "nombre": name} for key, name in FORMATS.items()],
                               "aleatorio": RANDOM_ANY,
                               "opciones": [{"id": key, "nombre": label, "icono": SCENE_ICONS.get(key, "•"),
                                             "valores": list(options),
                                             "etiquetas": list(options.values()),
                                             "propias": [name for name in options if option_kind(key, name)],
                                             "fijas": [name for name in options if name in LOCKED_OPTIONS],
                                             "cambiadas": summary.get(key, {}).get("cambiadas", 0)}
                                            for key, (label, options) in SCENE_OPTIONS.items()]})
        elif route == "/api/perfiles":
            self.respond(200, {"perfiles": PROFILES, "samplers": SAMPLERS, "schedulers": SCHEDULERS,
                               "tamanos": [dict(id=key, nombre=name, ancho=width, alto=height)
                                           for key, name, width, height in SIZES]})
        elif route == "/api/imagen":
            index = str(self.query.get("i", ""))
            data = engine.image(int(index) if index.isdigit() else None, self.query.get("id") or None)
            kind = "image/png"
            if self.query.get("t") in ("vista", "mini"):
                # Para mirar en el celular alcanza un JPEG: pesa varias veces menos que el PNG original
                # (guardar y compartir siguen pidiendo el PNG sin «t=…»). «mini» es la tira del lote.
                preview = library.preview(data, 360 if self.query.get("t") == "mini" else 1600)
                if preview:
                    data, kind = preview, "image/jpeg"
            # Con id la imagen no cambia nunca: el celular la guarda en caché (tira del lote).
            self.send_payload(200, data, kind, cache=bool(self.query.get("id")))
        elif route == "/api/personajes":
            entries = library.characters()
            for entry in entries:
                path = library.portrait_path(entry)
                entry["retrato_v"] = int(path.stat().st_mtime) if path else 0
            self.respond(200, {"personajes": entries})
        elif route == "/api/sugerencias":
            # Autocompletado de nombres de personaje: fichas propias primero, después Danbooru, Civitai, Google y AniList.
            words = plain(self.query.get("q", "")).replace(":", " ").split()
            found, seen = [], set()
            for entry in library.characters() if words else []:
                key = plain(entry.get("nombre", ""))
                if key and key not in seen and all(word in key for word in words):
                    seen.add(key)
                    found.append({"nombre": entry["nombre"], "detalle": "tu ficha"})
            if self.query.get("web", "1") != "0":
                for row in character_suggestions(" ".join(words), 10):
                    if plain(row["nombre"]) not in seen:
                        seen.add(plain(row["nombre"]))
                        found.append({"nombre": row["nombre"], "detalle": suggestion_detail(row)})
            self.respond(200, {"q": self.query.get("q", ""), "personajes": found[:10]})
        elif route == "/api/retrato":
            entry = library.character(self.query.get("id", ""))
            path = library.portrait_path(entry)
            if not path:
                self.respond(404, {"error": "La ficha no tiene retrato."})
                return
            side = 256 if self.query.get("t") == "chico" else 512
            webp = self.query.get("f") == "webp"
            data = library.portrait_thumb(entry, path, side, "webp" if webp else "jpg")
            self.send_payload(200, data, "image/webp" if webp and data[:4] == b"RIFF" else "image/jpeg", cache=True)
        elif route == "/api/galeria":
            folder = self.query.get("carpeta")
            try:
                start = max(0, int(self.query.get("desde", "0")))
                count = max(1, min(200, int(self.query.get("cantidad", "60"))))
            except ValueError:
                raise LibraryError("Parámetros de galería inválidos.")
            self.respond(200, library.gallery(folder, self.query.get("q", ""), self.query.get("favoritos") == "1",
                                              start, count))
        elif route == "/api/galeria/info":
            self.respond(200, library.info(self.query.get("ruta", "")))
        elif route in ("/api/galeria/miniatura", "/api/papelera/miniatura"):
            path = library.resolve(self.query.get("ruta", ""), trash=route.startswith("/api/papelera"))
            self.send_payload(200, library.thumbnail(path, 360, "jpg"), "image/jpeg", cache=True)
        elif route == "/api/galeria/archivo":
            path = library.resolve(self.query.get("ruta", ""))
            if self.query.get("t") == "vista":
                self.send_payload(200, library.thumbnail(path, 1600, "jpg"), "image/jpeg", cache=True)
            else:
                self.send_file(path, self.query.get("descargar") == "1")
        elif route == "/api/galeria/papelera":
            self.respond(200, {"imagenes": library.trash_items()})
        elif route == "/api/galeria/sin_guardar_borrado":
            self.respond(200, {"horas": library.unsaved_cleanup()})
        elif route == "/api/express/estado":
            self.respond(200, server.express.state())
        elif route == "/api/express/imagen":
            try:
                width = max(64, min(768, int(self.query.get("w", "320"))))
            except ValueError:
                width = 320
            data = express_image(self.query.get("url", ""), width)
            kind = {".png": "image/png", ".webp": "image/webp"}.get(image_kind(data) or "", "image/jpeg")
            self.send_payload(200, data, kind, cache=True)
        elif route == "/api/retratos/estado":
            self.respond(200, server.retratos.estado())
        elif route == "/api/retratos/imagen":
            data = server.retratos.imagen(self.query.get("id", ""), self.query.get("n", "0"))
            self.send_payload(200, data, "image/png")
        elif route == "/api/crear/sesion":
            self.respond(200, library.create_session())
        elif route == "/api/movil":
            data = library.mobile()
            self.respond(200, {"prompts": data["prompts"], "escenas": data["escenas"],
                               "favoritos": len(data["favoritos"])})
        elif route == "/api/gemini":
            from puente import gemini
            self.respond(200, gemini.estado())
        elif route.startswith("/api/entrenar/"):
            self.training(route, None)
        else:
            self.respond(404, {"error": "Ruta desconocida"})

    def do_POST(self):
        self.parse()
        if not self.authorized():
            self.drain()
            return
        try:
            self.handle_post(self.route)
        except EngineError as error:
            self.respond(error.status, {"error": str(error)})
        except LibraryError as error:
            self.respond(error.status, {"error": str(error)})
        except ExpressError as error:
            self.respond(400, {"error": str(error)})
        except ConnectionError:
            # el celular cerró la conexión mientras se le mandaba la respuesta (la app pasó a segundo plano): no
            # hay a quién contestar. Antes se intentaba un 500 «No se pudo guardar» que quedaba en el registro
            # pegado al 200 del mismo pedido.
            self.close_connection = True
        except OSError as error:
            if getattr(self.server, "reparador", None):
                self.server.reparador.fallo(f"POST {self.route}", error)
            self.respond(500, {"error": "No se pudo guardar en la PC."})
        except ValueError as error:  # opciones de Escena inválidas (nombre repetido, vacío…)
            self.respond(400, {"error": str(error)})
        except Exception as error:  # noqa: BLE001 — sin repetir: el pedido pudo quedar hecho a medias
            self.inesperado(error)

    def handle_post(self, route):
        server = self.server
        engine = server.engine
        library = server.library
        if route == "/api/sesion":
            self.read_settings(optional=True)
            token = session_token(server.pairing_key)
            self.respond(200, {"ok": True, "pc": socket.gethostname()},
                         [("Set-Cookie", f"{COOKIE}={token}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict")])
        elif route == "/api/reparar":
            a_fondo = self.read_settings(optional=True).get("a_fondo") is True
            self.respond(200, server.reparador.reparar("pedido por el usuario" if a_fondo else "pedido por la app", a_fondo))
        elif route == "/api/registro/app":
            self.respond(200, {"ok": True, "lineas": registro.guardar_app(library.data_dir, self.read_settings())})
        elif route == "/api/generar":
            body = self.read_settings()
            if body.get("temporal") is True:
                library.purge_unsaved()  # solo si el usuario activó el borrado automático
            self.respond(202, server.reparador.generar(body))
        elif route == "/api/prompt/refinar":
            body = self.read_settings()
            text = body.get("texto", "")
            selected = body.get("personajes_prompt", "")
            if not isinstance(text, str) or not text.strip() or len(text) > 4000 or not isinstance(selected, str):
                raise EngineError("Escribí un concepto o un prompt para refinar.", 400)
            family = body.get("familia") if body.get("familia") == "anima" else ""
            if not family and isinstance(body.get("modelo"), str):
                try:
                    family = next((PROFILES[m["perfil"]]["familia"] for m in engine.models()
                                   if m["nombre"] == body["modelo"]), "")
                except Exception:
                    family = ""
            result = gemini_refinar.refinar(text, family or "anima", library.characters(), selected, web=body.get("web", True) is not False)
            self.respond(200, {**result, "familia": family or "anima"})
        elif route == "/api/prompt/personaje":
            # El campo «Personaje» de Crear: si hay ficha, cuál es; si no, el prompt con el personaje armado desde Danbooru.
            body = self.read_settings()
            name, text, selected = (body.get(key, "") for key in ("nombre", "texto", "personajes_prompt"))
            if (not isinstance(name, str) or not name.strip() or len(name) > 200 or not isinstance(text, str)
                    or len(text) > 4000 or not isinstance(selected, str) or len(selected) > 4000):
                raise EngineError("Escribí el nombre del personaje.", 400)
            entry = ficha_named(name, library.characters())
            if entry:
                self.respond(200, {"ficha": entry["id"], "nombre": entry["nombre"]})
                return
            found = web_design(name.strip())
            if not found:
                raise EngineError(f"No encontré a «{name.strip()}» en internet. Probá con la serie: «Nombre (Serie)».", 404)
            self.respond(200, {"ficha": "", "nombre": found["nombre"], "etiqueta": found["etiqueta"],
                               "positivo": personaje_web.sumar(text, found, selected)})
        elif route == "/api/limpieza/ajustes":
            from windows import limpieza
            body = self.read_settings(optional=True) or {}
            preferences = getattr(server.desktop, "preferences", None)
            if preferences is None:
                raise EngineError("Los ajustes de limpieza se cambian con el programa de PC abierto.", 409)
            self.respond(200, {**limpieza.SERVICIO.estado(), **limpieza.guardar_ajustes(preferences, body)})
            desktop_refresh = getattr(server.desktop, "cleanup_settings_changed", None)
            if desktop_refresh is not None:
                desktop_refresh.emit()
        elif route in ("/api/limpieza/analizar", "/api/limpieza/limpiar"):
            from windows import limpieza
            body = self.read_settings(optional=True) or {}
            datos = library.data_dir
            try:
                galeria = library.root()
            except LibraryError:
                galeria = None
            _, comfy, loras = limpieza.rutas(server.desktop, galeria)
            if route.endswith("analizar"):
                keep = [limpieza.modelo_elegido(getattr(server.desktop, "preferences", None))]
                limpieza.SERVICIO.analizar(datos, galeria, comfy, loras, keep)
            else:
                claves = body.get("claves")
                if not isinstance(claves, list) or not all(isinstance(c, str) for c in claves) or not claves:
                    raise EngineError("Elegí qué limpiar.", 400)
                if not limpieza.SERVICIO.limpiar(claves, datos, comfy):
                    raise EngineError("Ya se está limpiando, o hay que volver a analizar.", 409)
            self.respond(202, {**limpieza.SERVICIO.estado(),
                               **limpieza.ajustes(getattr(server.desktop, "preferences", None))})
        elif route.startswith("/api/respaldo/"):
            from puente import respaldo
            cuerpo, servicio = self.read_settings(optional=True) or {}, respaldo.SERVICIO
            datos, loras, accion = library.data_dir, library._carpeta_loras(), route.rsplit("/", 1)[1]
            if accion in ("comparar", "subir", "restaurar") and not loras:
                raise EngineError("Todavía no está configurado el motor: no sé cuál es la carpeta de LoRA.", 409)
            reemplazar = cuerpo.get("reemplazar") is True
            if accion == "detener":
                servicio.detener()
            elif accion not in ("comparar", "subir", "restaurar", "restaurar_escena", "restaurar_claves"):
                self.respond(404, {"error": "Ruta desconocida"})
                return
            elif not (servicio.comparar(datos, loras) if accion == "comparar" else
                      servicio.subir(datos, loras, cuerpo.get("civitai") is True, cuerpo.get("loras") is not False)
                      if accion == "subir" else
                      servicio.restaurar(datos, loras, reemplazar) if accion == "restaurar" else
                      servicio.restaurar_escena(datos, reemplazar) if accion == "restaurar_escena" else
                      servicio.restaurar_claves(datos)):
                raise EngineError("Ya hay un respaldo en marcha: esperá a que termine.", 409)
            self.respond(202, servicio.estado())
        elif route == "/api/detener":
            self.read_settings(optional=True)
            self.respond(200, engine.stop())
        elif route == "/api/personajes/guardar":
            self.respond(200, {"ficha": library.save_character(self.auto_tags(self.read_settings().get("ficha")))})
        elif route == "/api/personajes/borrar":
            library.delete_character(str(self.read_settings().get("id", "")))
            self.respond(200, {"ok": True})
        elif route == "/api/personajes/duplicar":
            self.respond(200, {"ficha": library.duplicate_character(str(self.read_settings().get("id", "")))})
        elif route == "/api/personajes/retrato":
            data = self.read_body(8_000_000)
            self.respond(200, {"ficha": library.save_portrait(self.query.get("id", ""), data)})
        elif route == "/api/retratos/pintar":
            body = self.read_settings()
            ids = body.get("ids", [])
            if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
                raise EngineError("Lista de fichas inválida.", 400)
            modelo = body.get("modelo") if isinstance(body.get("modelo"), str) else ""
            self.respond(200, server.retratos.empezar(ids, body.get("cantidad", 2), modelo))
        elif route == "/api/retratos/cancelar":
            self.read_settings(optional=True)
            self.respond(200, server.retratos.cancelar())
        elif route == "/api/retratos/guardar":
            body = self.read_settings()
            self.respond(200, {"ficha": server.retratos.guardar(str(body.get("id", "")), body.get("n", 0))})
        elif route == "/api/personajes/retrato-galeria":
            body = self.read_settings()
            self.respond(200, {"ficha": library.portrait_from_gallery(str(body.get("id", "")), body.get("ruta", ""))})
        elif route == "/api/galeria/favorito":
            body = self.read_settings()
            library.set_favorite(body.get("ruta", ""), bool(body.get("valor", True)))
            self.respond(200, {"ok": True})
        elif route == "/api/gemini":
            # clave y uso de Gemini desde el celular; la clave se comprueba con Google y nunca se devuelve
            from puente import gemini
            body = self.read_settings()
            nueva = body.get("clave")
            if nueva is not None:
                nueva = str(nueva).strip()[:200]
                if nueva:
                    try:
                        gemini.probar(nueva)
                    except gemini.GeminiError as error:
                        raise EngineError(str(error), 400) from error
                gemini.guardar(nueva, bool(nueva))
            elif "activo" in body:
                gemini.guardar(gemini.clave(), body.get("activo") is True)
            if "imagenes" in body:
                gemini.guardar_imagenes(body.get("imagenes") is True)
            if "entrenar" in body:
                gemini.guardar_entrenar(body.get("entrenar") is True)
            if "pulir" in body:
                gemini.guardar_pulir(body.get("pulir") is True)
            self.respond(200, gemini.estado())
        elif route.startswith("/api/entrenar/"):
            self.training(route, True)
        elif route == "/api/galeria/borrar_todo":
            body = self.read_settings()
            folder = body.get("carpeta")
            if folder is not None and not isinstance(folder, str):
                raise LibraryError("Carpeta inválida.")
            self.respond(200, {"movidas": library.trash_all(folder)})
        elif route in ("/api/galeria/borrar", "/api/galeria/restaurar", "/api/galeria/vaciar", "/api/galeria/mover"):
            body = self.read_settings()
            paths = body.get("rutas", [])
            if not isinstance(paths, list) or len(paths) > 500 or not all(isinstance(item, str) for item in paths):
                raise LibraryError("Lista de imágenes inválida.")
            if route.endswith("/borrar"):
                moved = library.trash(paths)
                self.respond(200, {"movidas": len(moved), "papelera": moved})
            elif route.endswith("/restaurar"):
                self.respond(200, {"restauradas": library.restore(paths)})
            elif route.endswith("/vaciar"):
                self.respond(200, {"borradas": library.empty_trash(paths or None)})
            else:
                self.respond(200, {"rutas": library.move(paths, body.get("carpeta", ""))})
        elif route == "/api/galeria/sin_guardar_borrado":
            hours = library.set_unsaved_cleanup(self.read_settings().get("horas"))
            library.purge_unsaved()
            self.respond(200, {"horas": hours})
        elif route == "/api/galeria/guardar":
            # Guardar: lo de «Sin guardar» pasa a la galería (rutas de la galería o la imagen de un lote).
            body = self.read_settings()
            paths = body.get("rutas")
            if paths is None:
                index = body.get("indice")
                index = index if type(index) is int and index >= 0 else None
                job_id = body.get("id") if isinstance(body.get("id"), str) else None
                paths = [engine.gallery_path(job_id, index)]
            if not isinstance(paths, list) or len(paths) > 500 or not all(isinstance(item, str) for item in paths):
                raise LibraryError("Lista de imágenes inválida.")
            moved = library.keep(paths)
            if hasattr(engine, "relocate"):
                engine.relocate(moved)
            self.respond(200, {"rutas": [moved[item] for item in paths]})
        elif route == "/api/galeria/copia":
            data = self.read_body(IMAGE_LIMIT)
            self.respond(200, {"ruta": library.save_copy(self.query.get("ruta", ""), data)})
        elif route == "/api/express/buscar":
            self.respond(200, server.express.search(self.read_settings()))
        elif route == "/api/express/crear":
            self.respond(202, server.express.start(self.read_settings()))
        elif route == "/api/express/cancelar":
            self.read_settings(optional=True)
            self.respond(200, server.express.stop())
        elif route == "/api/express/retrato":
            body = self.read_settings()
            self.respond(200, {"ficha": server.express.portrait(body.get("id", ""), body.get("url", ""))})
        elif route == "/api/modelos/ajustes":
            body = self.read_settings()
            name = str(body.get("nombre", ""))
            model = next((item for item in engine.models() if item["nombre"] == name), None)
            if model is None:
                raise EngineError("Ese modelo no está en el motor.", 400)
            if not server.desktop or not getattr(server.desktop, "save_model_settings", None):
                raise EngineError("La configuración por modelo se guarda desde la app de la PC.", 400)
            values = None if body.get("ajustes") is None else model_values(body.get("ajustes"))
            self.respond(200, {"ajustes": server.desktop.save_model_settings(model, values)})
        elif route == "/api/crear/sesion":
            body = self.read_settings()
            self.respond(200, library.save_create_session(body.get("sesion"), body.get("autor") or "movil"))
        elif route == "/api/movil/prompt":
            self.respond(200, {"prompt": library.save_prompt(self.read_settings())})
        elif route == "/api/movil/prompt/importar":
            self.respond(200, library.import_prompts(self.read_settings().get("contenido")))
        elif route == "/api/movil/prompt/borrar":
            library.delete_prompt(str(self.read_settings().get("id", "")))
            self.respond(200, {"ok": True})
        elif route == "/api/movil/escena":
            self.respond(200, {"escena": library.save_scene(self.read_settings(), valid_scene)})
        elif route == "/api/escena/opcion":
            body = self.read_settings()
            name = save_option(str(body.get("categoria", "")), body.get("nombre"), body.get("texto"),
                               body.get("anterior") or "")
            self.respond(200, {"nombre": name})
        elif route == "/api/escena/opcion/borrar":
            body = self.read_settings()
            delete_option(str(body.get("categoria", "")), str(body.get("nombre", "")))
            self.respond(200, {"ok": True})
        elif route == "/api/escena/restaurar":
            restore_options(str(self.read_settings().get("categoria", "")))
            self.respond(200, {"ok": True})
        elif route == "/api/movil/escena/borrar":
            library.delete_scene(str(self.read_settings().get("id", "")))
            self.respond(200, {"ok": True})
        elif route == "/api/movil/motor":
            body = self.read_settings()
            action = body.get("accion")
            desktop = server.desktop
            if action not in ("iniciar", "apagar") or not desktop or not getattr(desktop, "motor_request", None):
                raise EngineError("La PC no permite administrar el motor desde el celular.", 400)
            # «puente»: el celular marcó «Apagar también el puente móvil»
            # «entrenador»: qué hacer con el entrenamiento en curso y la cola; una APK anterior no lo manda y sigue todo
            training = body.get("entrenador")
            if action == "apagar" and body.get("solo_motor") is True:
                desktop.motor_request("apagar_motor", "seguir")   # el programa queda abierto (pedido del 24-12-2026)
                self.respond(202, {"ok": True})
                return
            desktop.motor_request("apagar_todo" if action == "apagar" and body.get("puente") is True else action,
                                  training if training in ("actual", "cola", "todo") else "seguir")
            self.respond(202, {"ok": True})
        elif route == "/api/movil/pc":
            # Con el programa de PC cerrado, el celular lo vuelve a abrir (queda en la bandeja).
            opener = getattr(server.desktop, "open_desktop", None)
            body = self.read_settings()
            if body.get("accion") != "abrir":
                raise EngineError("Acción desconocida.", 400)
            if opener:
                opener(start_motor=bool(body.get("motor")))
            self.respond(202, {"ok": True, "abriendo": bool(opener)})
        elif route == "/api/puente/cerrar":
            # Solo desde la propia PC: el programa de escritorio le pide al puente suelto que le deje el puerto.
            close = getattr(server.desktop, "close_bridge", None)
            if not self.local() or not close:
                raise EngineError("Este puente no se cierra desde afuera.", 403)
            self.respond(200, {"ok": True})
            close()
        elif route in ("/api/motor/iniciar", "/api/motor/apagar"):
            if not self.local() or not server.motor:
                raise EngineError("El motor se administra desde el escritorio.", 403)
            if route.endswith("/iniciar"):
                settings = self.read_settings()
                python, main = settings.get("python"), settings.get("main")
                if not isinstance(python, str) or not isinstance(main, str):
                    raise EngineError("Configuración de ComfyUI inválida.", 400)
                server.motor.start(python, main)
            else:
                self.read_settings(optional=True)
                server.motor.stop()
            self.respond(200, {"ok": True})
        else:
            self.drain()
            self.respond(404, {"error": "Ruta desconocida"})

    # Entrenar LoRA desde el celular ------------------------------------------------------
    def training(self, route, post):
        """Rutas /api/entrenar/*: datasets en la PC, descripciones, iniciar y detener."""
        trainer = getattr(self.server.desktop, "trainer", None)
        if trainer is None:
            if post:
                self.drain()
            raise EngineError("El entrenador sigue solo con el programa cerrado. Abrí el programa de PC para verlo, "
                              "cancelarlo o pedir otro." if relevo_activo() else
                              "Para entrenar tiene que estar abierto el programa de PC.", 409)
        action = route.rsplit("/", 1)[1]
        query = self.query
        try:
            if not post:
                if action == "estado":
                    self.respond(200, {**trainer.estado(), "datasets": trainer.lista_datasets()})
                elif action == "dataset":
                    self.respond(200, {"id": query.get("id", ""), "imagenes": trainer.contenido(query.get("id", ""))})
                elif action == "miniatura":
                    path = trainer.imagen(query.get("id", ""), query.get("archivo", ""))
                    side = 768 if query.get("t") == "grande" else 256
                    self.send_payload(200, self.server.library.thumbnail(path, side, "jpg"), "image/jpeg", cache=True)
                elif action == "foto":
                    # miniatura de un personaje de la lista por serie o de nombres (solo del CDN de AniList o Danbooru)
                    from puente.fuentes_extra import character_image
                    try:
                        self.send_payload(200, character_image(query.get("url", "")), "image/jpeg", cache=True)
                    except (OSError, ValueError) as error:
                        self.respond(404, {"error": str(error) or "No se pudo bajar la imagen."})
                elif action == "identificacion":
                    # lo que halló una identificación pedida con ?id=: el celular lo busca si se cerró mientras tanto
                    marcas = self.server.__dict__.setdefault("identificaciones", {})
                    marca = marcas.get(query.get("id", ""))
                    self.respond(200, {**marca, "pasos": list(marca.get("pasos") or [])} if marca
                                 else {"estado": "desconocido"})
                elif action == "trajeavance":
                    # los pasos de «Agregar un traje» que está en curso, para mostrarlos mientras la PC lee
                    avance = self.server.__dict__.get("trajes_en_curso", {}).get(query.get("seguimiento", ""))
                    self.respond(200, {"pasos": list(avance["pasos"]) if avance else []})
                elif action == "reentrenables":
                    self.respond(200, {"fichas": trainer.reentrenables(self.server.library)})
                elif action == "muestras":
                    self.respond(200, {"muestras": trainer.muestras()})
                elif action == "muestra":
                    path = trainer.muestra_de(query.get("id"), query["cual"]) if query.get("cual") \
                        else trainer.muestra(query.get("id") or None)
                    if not path:
                        self.respond(404, {"error": "No hay imagen de muestra."})
                    else:
                        self.send_payload(200, self.server.library.thumbnail(path, 768, "jpg"), "image/jpeg")
                else:
                    self.respond(404, {"error": "Ruta desconocida"})
                return
            if action == "subir":
                data = self.read_body(IMAGE_LIMIT)
                self.respond(200, {"archivo": trainer.agregar(query.get("id", ""), query.get("nombre", ""), data)})
                return
            if action == "etiquetar":
                self.respond(200, {"ok": True, **trainer.etiquetar(self.read_body(IMAGE_LIMIT))})
                return
            if action == "traje":
                # un traje de una imagen a la lista de la ficha, sin reentrenar, o con ?destino=vestimenta a Vestimenta,
                # para cualquier personaje (windows/traje_imagen.py)
                # Con ?seguimiento= cada paso se puede ir pidiendo en …/trajeavance mientras se espera la respuesta.
                from windows.traje_imagen import TrajeError, agregar, agregar_a_vestimenta
                datos, titulo = self.read_body(IMAGE_LIMIT), str(query.get("titulo", ""))
                marca = re.sub(r"[^0-9a-f]", "", str(query.get("seguimiento", "")))[:32]
                avances = self.server.__dict__.setdefault("trajes_en_curso", {})
                for vieja in [m for m, a in list(avances.items()) if time.time() - a["hora"] > 1800]:
                    avances.pop(vieja, None)
                pasos = []
                if marca:
                    avances[marca] = {"hora": time.time(), "pasos": pasos}

                def leer_prendas(imagen):
                    return trainer.etiquetar_prendas(imagen, lambda texto: pasos.append(
                        {"s": round(time.time() - inicio, 1), "texto": texto, "estado": "ok"}))
                inicio = time.time()
                try:
                    if query.get("destino") == "vestimenta":
                        hecho = agregar_a_vestimenta(datos, leer_prendas, titulo, pasos.append)
                    else:
                        hecho = agregar(self.server.library, str(query.get("id", "")), datos, leer_prendas, titulo, pasos.append)
                except TrajeError as error:   # no se agregó, pero se muestra qué vio y dónde se cortó
                    self.respond(200, {"ok": False, "error": str(error), "pasos": pasos, "informe": error.informe})
                    return
                self.respond(200, {"ok": True, **hecho, "pasos": pasos})
                return
            if action == "identificar":
                # quién es el personaje de una imagen (etiquetadores en la PC e internet a la vez). Con ?id= la PC
                # recuerda el resultado (2 h): si el celular cerró la app mientras tanto, lo pide al volver.
                ident = re.sub(r"[^0-9a-f]", "", str(query.get("id", "")))[:32]
                data = self.read_body(IMAGE_LIMIT)
                marcas = self.server.__dict__.setdefault("identificaciones", {})
                ahora = time.time()
                for clave in [c for c, m in list(marcas.items()) if ahora - m.get("hora", 0) > 7200]:
                    marcas.pop(clave, None)
                pasos = []

                def progreso(texto, fase):
                    # cada etapa con sus segundos: el celular la pide con …/identificacion?id= mientras espera
                    pasos.append({"s": round(time.time() - ahora, 1), "texto": str(texto), "fase": int(fase)})
                    if ident and ident in marcas:
                        marcas[ident]["fase"] = int(fase)

                if ident:
                    marcas[ident] = {"estado": "pendiente", "hora": ahora, "pasos": pasos, "fase": 1}
                try:
                    resultado = trainer.identificar(data, progreso)
                except Exception as error:
                    if ident:
                        marcas[ident] = {"estado": "error", "error": str(error) or "No se pudo identificar.", "hora": time.time(),
                                         "pasos": pasos}
                    raise
                if ident:
                    marcas[ident] = {"estado": "listo", "resultado": resultado, "hora": time.time(), "pasos": pasos}
                self.respond(200, resultado)
                return
            if action == "retrato":
                # retrato elegido antes de entrenar: su nombre va como «retrato» en «auto» o «iniciar»
                self.respond(200, {"retrato": trainer.guardar_retrato(self.read_body(IMAGE_LIMIT))})
                return
            body = self.read_settings(optional=True)
            ident = str(body.get("id", ""))
            if action == "crear":
                trainer.carpeta(ident, crear=True)
                self.respond(200, {"datasets": trainer.lista_datasets()})
            elif action == "web":
                # Dataset desde cero: imágenes del personaje en internet, cada una con su descripción.
                if not ident:
                    ident = re.sub(r"[^\w -]+", "", str(body.get("consulta", ""))).strip()[:60]
                trainer.carpeta(ident, crear=True)
                existing = [item["archivo"] for item in trainer.contenido(ident)]

                def add(name, data, text):
                    saved = trainer.agregar(ident, name, data)
                    guardar_texto(trainer.imagen(ident, saved), text)
                    return saved
                query = body.get("consulta", "") or ident
                wanted = max(1, min(80, int(body.get("cantidad") or trainer.cantidad_imagenes())))
                try:
                    result = search_images(query, wanted, add, existing)
                    save_outfits(trainer.carpeta(ident), result.get("trajes"), result.get("laminas"))
                except WebImagesError as error:
                    result, missing = None, error
                # Danbooru no lo encuentra o da pocas: Safebooru, Konachan, Yande.re, la web y Pinterest
                if result is None or result.get("agregadas", 0) < max(10, wanted // 2):
                    have = result.get("agregadas", 0) if result else 0
                    try:
                        extra = trainer.otras_fuentes(query, trainer.carpeta(ident), wanted - have,
                                                      (result or {}).get("personaje", ""),
                                                      (result or {}).get("serie", ""))
                    except ValueError as error:
                        if result is None:
                            raise EngineError(f"{missing} Tampoco en otras fuentes: {error}", 400) from error
                        extra = None
                    if extra:
                        base = result or {"personaje": extra.get("personaje") or extra.get("etiqueta") or query,
                                          "serie": "", "omitidas": 0, "disponibles": 0, "traje": "",
                                          "fuentes": [], "trajes": [], "archivos": [],
                                          **reference_links(extra.get("etiqueta") or query, "")}
                        result = {**base, "agregadas": have + extra.get("cantidad", 0),
                                  "archivos": [*base.get("archivos", []), *extra.get("archivos", [])],
                                  "fuentes": [*base.get("fuentes", []), *extra.get("fuentes", [])],
                                  "otras_fuentes": extra.get("consultadas", [])}
                self.respond(200, {**result, "id": ident, "datasets": trainer.lista_datasets()})
            elif action == "cantidad":
                # cuántas imágenes junta cada personaje; se recuerda para la PC y el celular
                self.respond(200, {"ok": True, "cantidad_imagenes": trainer.guardar_cantidad(body.get("cantidad"))})
            elif action == "elegir":
                # la LoRA nueva o la anterior de un reentrenamiento
                self.respond(200, {"ok": True, "comparacion": trainer.elegir_lora(self.server.library, ident,
                                                                                    str(body.get("cual", "")))})
            elif action == "destino":
                # solo Anima: queda para las APK de antes, que tienen el selector
                self.respond(200, {"ok": True, "destino": trainer.guardar_destino(body.get("destino"))})
            elif action == "auto":
                # Automático: del nombre del personaje (o del enlace de un video) a la LoRA entrenada y su ficha, en cola.
                self.respond(200, trainer.encolar(body.get("consulta", ""), body.get("cantidad"), "celular",
                                                  str(body.get("retrato", "")), video=str(body.get("video", "")),
                                                  retrato_nuevo=bool(body.get("retrato_nuevo")),
                                                  destino=body.get("destino"),
                                                  gemini=body.get("gemini") if isinstance(body.get("gemini"), bool) else None,
                                                  desde_hoja=body.get("desde_hoja") is True,
                                                  diseno=body.get("diseno") if isinstance(body.get("diseno"), list) else ()))
            elif action == "reentrenar":
                # otra vez la LoRA de una ficha que ya existe, con el entrenador actual
                self.respond(200, trainer.reentrenar(
                    self.server.library, ident, body.get("cantidad"), "celular", str(body.get("retrato", "")),
                    retrato_nuevo=bool(body.get("retrato_nuevo")), destino=body.get("destino"),
                    gemini=body.get("gemini") if isinstance(body.get("gemini"), bool) else None,
                    diseno=body.get("diseno") if isinstance(body.get("diseno"), list) else ()))
            elif action == "serie":
                # los personajes de una obra, para elegir a cuál crearle la LoRA
                from puente.fuentes_extra import series_characters
                try:
                    found = series_characters(str(body.get("consulta", ""))[:100])
                except (OSError, ValueError) as error:
                    raise EngineError("No se pudo consultar la lista de personajes (AniList).", 502) from error
                if not found["personajes"]:
                    raise EngineError(f"No encontré la serie «{body.get('consulta', '')}». Probá con el título en "
                                      "japonés romanizado o en inglés.", 404)
                self.respond(200, found)
            elif action == "nombres":
                # cómo llaman en internet a lo escrito, para elegir la versión exacta antes de entrenar
                from puente.nombres import buscar_opciones
                consulta = " ".join(str(body.get("consulta", "")).split())[:100]
                if len(consulta) < 2:
                    raise EngineError("Escribí el nombre del personaje.", 400)
                self.respond(200, buscar_opciones(consulta))
            elif action == "quitar":
                self.respond(200, trainer.quitar_de_cola(body.get("consulta", ""), body.get("borrar") is True))
            elif action == "rasgos":
                # Descripción base del personaje desde internet, a partir de su nombre.
                try:
                    self.respond(200, base_description(body.get("consulta", "")))
                except WebImagesError as error:
                    raise EngineError(str(error), 400) from error
            elif action == "descripcion":
                path = trainer.imagen(ident, body.get("archivo", ""))
                self.respond(200, {"descripcion": guardar_texto(path, body.get("texto", ""))})
            elif action == "borrar" and isinstance(body.get("ids"), list):   # varios datasets marcados
                borrados, fallidos = trainer.borrar_varios(body["ids"])
                self.respond(200, {"ok": True, "borrados": borrados, "fallidos": fallidos,
                                   "datasets": trainer.lista_datasets()})
            elif action == "borrar":
                trainer.borrar(ident, str(body.get("archivo", "")))
                self.respond(200, {"ok": True, "datasets": trainer.lista_datasets()})
            elif action == "iniciar":
                options = {**body, "carpeta": str(trainer.carpeta(ident)), "origen": "celular"}
                try:
                    info = trainer.iniciar(options)
                except ValueError as error:
                    if type(error).__name__ == "Existe":
                        self.respond(409, {"error": str(error), "codigo": "existe"})
                        return
                    raise
                self.respond(200, {"trabajo": info})
            elif action == "detener":
                self.respond(200, {"ok": trainer.detener()})
            elif action in ("pausar", "reanudar"):
                # Pausa todo (entrenamiento congelado, preparación automática y cola quietas) o lo reanuda.
                self.respond(200, trainer.pausar(action == "pausar"))
            elif action == "cancelar":
                # Cancelar en curso (entrenamiento o preparación automática) o, con «todos», también la cola.
                self.respond(200, trainer.cancelar(body.get("todos") is True))
            else:
                self.respond(404, {"error": "Ruta desconocida"})
        except ValueError as error:
            raise EngineError(str(error), 400) from error

    # Datos -------------------------------------------------------------------------
    def status(self):
        server = self.server
        engine = server.engine
        with engine.lock:
            status = {"puente": True, "motor": False, "cambios": server.changes,
                      "solo_puente": bool(getattr(server.desktop, "bridge_only", False)),
                      # lo arrancó el encendido de la PC: al iniciar sesión, le deja el lugar al puente de siempre
                      "sin_sesion": bool(getattr(server.desktop, "sin_sesion", False)),
                      # ¿queda el puente al apagar? (un puente suelto siempre sigue, salvo que se apague también)
                      "segundo_plano": bool(background()) if (background := getattr(
                          server.desktop, "background", None)) else True}
            apk = apk_info(current_apk(server))
            if apk:
                status["apk_codigo"] = apk["codigo"]
            try:
                status["trabajo"] = engine.state()
                if status["trabajo"].get("estado") not in ("en_cola", "generando", "cancelando"):
                    engine.request("/queue", timeout=1.5)   # sin lote activo, state() no consulta ComfyUI
            except EngineError:
                pass
            else:
                status["motor"] = True
            if server.motor:
                status["modo_motor"] = server.motor.status(status["motor"])
        training = entrenamiento_activo()
        if training:
            status["entrenando"] = {"nombre": str(training.get("nombre", ""))[:80]}
            progress = progreso_entrenamiento(training)
            if progress:
                status["entrenando"].update(paso=progress[0], total=progress[1])
            phase = fase_entrenamiento(training)
            if phase:
                status["entrenando"]["fase"] = {"texto": str(phase.get("texto") or "")[:120], "pct": phase.get("pct")}
        else:
            done = entrenamiento_terminado(server.library.data_dir)
            if done:
                status["entreno_terminado"] = done
        # Para los avisos del celular: cada entrenamiento que terminó (aunque haya otro corriendo) y la preparación.
        status["entrenos_terminados"] = entrenamientos_terminados(server.library.data_dir)
        trainer = getattr(server.desktop, "trainer", None)
        if trainer is not None:
            try:
                auto = trainer.estado_auto()
            except Exception:
                auto = None
            if auto:
                actual, queue = auto.get("actual"), auto.get("cola") or []
                if actual and not training:
                    prep = {"nombre": str(actual.get("nombre") or actual.get("consulta") or "")[:80],
                            "etapa": str(actual.get("etapa") or "")[:120], "pausado": bool(auto.get("pausado"))}
                    video = actual.get("video") or {}
                    if isinstance(video, dict) and video.get("pct") is not None:
                        prep["pct"] = video.get("pct")
                    status["preparando_lora"] = prep
                if queue:
                    status["cola_loras"] = len(queue)
                # Preparaciones que no llegaron a entrenar (sin imágenes, sin conexión…), de las últimas 6 horas.
                limite = time.time() - 6 * 3600
                status["preparaciones_fallidas"] = [
                    {"id": str(f.get("id")), "nombre": str(f.get("nombre") or "")[:80],
                     "mensaje": str(f.get("mensaje") or "")[:300], "fin": int(f.get("hora") or 0)}
                    for f in reversed(auto.get("fallos") or []) if (f.get("hora") or 0) >= limite]
        elif getattr(server.desktop, "bridge_only", False):
            relevo = relevo_activo()   # el programa está cerrado y el entrenador sigue solo
            if relevo:
                if relevo.get("nombre") and not training:
                    status["preparando_lora"] = {"nombre": str(relevo["nombre"])[:80], "pausado": False,
                                                 "etapa": str(relevo.get("etapa") or "")[:120]}
                if relevo.get("cola"):
                    status["cola_loras"] = int(relevo["cola"])
        if self.local():
            now = time.time()
            with server.guard:
                status["clientes"] = [dict(ip=ip, hace=round(now - seen))
                                      for ip, seen in sorted(server.clients.items(), key=lambda item: -item[1])]
        return status

    def info(self):
        server = self.server
        desktop = server.desktop
        apk = apk_info(current_apk(server))
        addresses = []
        if desktop and getattr(desktop, "addresses", None):
            try:
                addresses = desktop.addresses()
            except Exception:
                addresses = []
        # El paso de la conexión propia (con su enlace para entrar) se cuenta solo a la propia PC.
        internet = getattr(desktop, "internet", None) if self.local() else None
        return {**({"internet": internet()} if internet else {}),
                "app": "anime-studio-nuevo", "pc": socket.gethostname(),
                "version_pc": getattr(desktop, "version", "") if desktop else "",
                "apk": apk, "direcciones": addresses, "remota": self.remote_url(),
                "motor_remoto": bool(desktop and getattr(desktop, "motor_request", None)),
                "apagar_solo_motor": bool(desktop and getattr(desktop, "motor_request", None)),
                "solo_puente": bool(getattr(desktop, "bridge_only", False)),
                "sin_guardar_horas": self.server.library.unsaved_cleanup()}

    def remote_url(self):
        desktop = self.server.desktop
        try:
            return str(desktop.remote_url() or "") if desktop and getattr(desktop, "remote_url", None) else ""
        except Exception:
            return ""

    def auto_tags(self, entry):
        """Prompt Danbooru (Anima) armado solo desde identidad y ropa, según las familias de sus LoRA."""
        if not isinstance(entry, dict):
            return entry
        previous = self.server.library.character(str(entry.get("id") or "")) if entry.get("id") else None
        folder = self.loras_folder()
        families = {family_of(folder, str(item.get("nombre", ""))) for item in entry.get("loras") or []
                    if isinstance(item, dict)}
        entry = dict(entry)
        entry["danbooru"], _dropped = danbooru.auto(entry, previous, families - {""})
        return entry

    def loras_folder(self):
        desktop = self.server.desktop
        if desktop and getattr(desktop, "loras_folder", None):
            try:
                return desktop.loras_folder()
            except Exception:
                return None
        return None

    # Cuerpo de las solicitudes --------------------------------------------------------
    def read_body(self, limit):
        self.connection.settimeout(30)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        self.body_read = True
        if not 0 < length <= limit:
            self.close_connection = True
            raise EngineError("Solicitud inválida o demasiado grande.", 413 if length > limit else 400)
        try:
            data = b""
            while len(data) < length:
                chunk = self.rfile.read(min(1_048_576, length - len(data)))
                if not chunk:
                    raise OSError
                data += chunk
            return data
        except OSError as error:
            self.close_connection = True
            raise EngineError("Solicitud inválida.", 400) from error

    def read_settings(self, optional=False):
        if optional and int(self.headers.get("Content-Length", "0") or 0) == 0:
            return {}
        try:
            settings = json.loads(self.read_body(JSON_LIMIT))
        except ValueError as error:
            raise EngineError("Solicitud inválida.", 400) from error
        if not isinstance(settings, dict):
            raise EngineError("Solicitud inválida.", 400)
        return settings

    def drain(self):
        self.body_read = True
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            length = 0
        if 0 < length <= IMAGE_LIMIT:
            try:
                self.connection.settimeout(10)
                remaining = length
                while remaining:
                    chunk = self.rfile.read(min(1_048_576, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            except OSError:
                self.close_connection = True
        elif length:
            self.close_connection = True

    # Seguridad -----------------------------------------------------------------------
    def proxied(self):
        """Pedido reenviado por Tailscale (serve o Funnel): llega desde 127.0.0.1 pero viene de afuera."""
        return any(self.headers.get(name) for name in
                   ("X-Forwarded-For", "Tailscale-Funnel-Request", "Tailscale-User-Login", "Forwarded"))

    def local(self):
        """Solo la propia PC, nunca un pedido reenviado desde internet o la tailnet."""
        return self.client_address[0] == "127.0.0.1" and not self.proxied()

    def address(self):
        """IP real del cliente; detrás de Tailscale, la última de X-Forwarded-For (la que agrega el proxy)."""
        address = self.client_address[0]
        if address == "127.0.0.1" and self.proxied():
            forwarded = [part.strip() for part in self.headers.get("X-Forwarded-For", "").split(",") if part.strip()]
            return forwarded[-1] if forwarded else "remota"
        return address

    def authorized(self):
        key = self.server.pairing_key
        address = self.address()
        if not key:
            return True
        now = time.time()
        with self.server.guard:
            failures, since = self.server.failures.get(address, (0, now))
            if now - since > LOCKOUT_SECONDS:
                failures, since = 0, now
            locked = failures >= MAX_FAILURES
        if locked:
            self.respond(429, {"error": "Demasiados intentos con un código incorrecto. Esperá unos minutos."})
            return False
        supplied = self.headers.get("X-Studio-Key", "").strip().encode("latin-1", "replace")
        valid = bool(supplied) and compare_digest(supplied, key.encode("ascii"))
        if not supplied:
            cookie = self.cookie(COOKIE)
            valid = bool(cookie) and compare_digest(cookie.encode("latin-1", "replace"),
                                                    session_token(key).encode("ascii"))
        if valid:
            if not self.local():
                with self.server.guard:
                    self.server.clients[address] = now
                    self.server.failures.pop(address, None)
            return True
        if supplied and not self.local():
            with self.server.guard:
                self.server.failures[address] = (failures + 1, since)
        self.respond(401, {"error": "Código de vinculación incorrecto"}, headers=(("X-Studio-Codigo", "rechazado"),))
        return False

    def cookie(self, name):
        for part in self.headers.get("Cookie", "").split(";"):
            key, _, value = part.strip().partition("=")
            if key == name:
                return value
        return ""

    # Respuestas ----------------------------------------------------------------------
    def serve_apk(self, download):
        apk = current_apk(self.server)
        if not apk or not Path(apk).is_file():
            self.send_payload(404, PAGE.format(body="<p>La APK no está incluida en esta instalación.</p>").encode(),
                              "text/html; charset=utf-8")
            return
        if not download:
            info = apk_info(apk)
            size = info["bytes"]
            size = f"{size / 1_048_576:.1f} MB" if size >= 1_048_576 else f"{max(1, size // 1024)} KB"
            version = f" {info['version']}" if info.get("version") else ""
            body = (f'<p>Instalá la app en este teléfono y volvé a la PC para terminar la vinculación.</p>'
                    f'<a class="b" href="/apk">Descargar Kizuna Image Forge{version} ({size})</a>'
                    '<p class="m">Si Android pregunta, permití instalar apps desde el navegador.</p>')
            self.send_payload(200, PAGE.format(body=body).encode(), "text/html; charset=utf-8")
            return
        self.send_file(Path(apk), True, "application/vnd.android.package-archive", "KizunaImageForge.apk")

    def send_file(self, path, download=False, kind=None, name=None):
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", kind or mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{name or path.name}"')
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with open(path, "rb") as file:
            while chunk := file.read(1_048_576):
                self.wfile.write(chunk)

    def respond(self, status, data, headers=()):
        self.send_payload(status, json.dumps(data).encode(), "application/json", headers=headers)

    def send_payload(self, status, payload, content_type, cache=False, headers=(), revalidate=False):
        query = getattr(self, "query", None) or {}
        # Con versión en la dirección (v=… o id+índice) el contenido no cambia nunca: el celular lo guarda un año.
        versioned = bool(query.get("v")) or bool(query.get("id") and str(query.get("i", "")).isdigit())
        # Lo que se lee con GET lleva ETag: si el celular ya tiene esa versión, recibe un 304 sin cuerpo.
        etag = None
        if status == 200 and self.command == "GET" and not (cache and versioned) and getattr(self, "route", "") != "/api/estado":
            etag = '"' + hashlib.blake2b(payload, digest_size=12).hexdigest() + '"'
            revalidate = revalidate or not cache
        if cache:
            control = "private, max-age=31536000, immutable" if versioned else "private, max-age=3600"
        else:
            control = "private, no-cache" if revalidate else "no-store"
        if etag and etag in (self.headers.get("If-None-Match") or ""):
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", control)
            self.send_header("Vary", "Accept-Encoding")
            self.end_headers()
            return
        self.send_response(status)
        if self.command == "POST" and not self.body_read and (self.headers.get("Content-Length") or "0") != "0":
            # Quedó un cuerpo sin leer: no se puede reutilizar la conexión.
            self.send_header("Connection", "close")
        self.send_header("Content-Type", content_type)
        # Texto y JSON grandes van comprimidos: menos datos por Wi-Fi y menos radio encendida en el celular.
        if len(payload) > 1400 and compressible(content_type) and "gzip" in (self.headers.get("Accept-Encoding") or ""):
            payload = gzip_bytes(payload)
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", control)
        if etag:
            self.send_header("ETag", etag)
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)


_gzip = {}


def compressible(content_type):
    kind = content_type.split(";")[0].strip()
    return kind.startswith("text/") or kind in ("application/json", "application/javascript", "image/svg+xml")


def gzip_bytes(payload):
    """Comprime con gzip; los archivos estáticos (mismo contenido) se comprimen una sola vez."""
    if len(payload) > 8192:
        digest = hashlib.sha1(payload).digest()
        hit = _gzip.get(digest)
        if hit is None:
            hit = gzip.compress(payload, compresslevel=6, mtime=0)
            if len(_gzip) > 64:
                _gzip.clear()
            _gzip[digest] = hit
        return hit
    return gzip.compress(payload, compresslevel=5, mtime=0)


def session_token(key):
    return hmac_new(key.encode("ascii"), b"anime-studio-nuevo/sesion-movil", sha256).hexdigest()[:40]


_apk_cache = {}


def current_apk(server):
    """La APK a publicar; si el escritorio pasó una función, se vuelve a elegir en cada pedido."""
    apk = server.apk
    return apk() if callable(apk) else apk


def model_values(data):
    """Valida la configuración de un modelo que manda el celular."""
    if not isinstance(data, dict):
        raise EngineError("Configuración inválida.", 400)
    try:
        values = dict(pasos=int(data["pasos"]), cfg=float(data["cfg"]), sampler=str(data["sampler"]),
                      scheduler=str(data["scheduler"]), tamano=str(data.get("tamano", "retrato")),
                      calidad=bool(data.get("calidad", True)),
                      clasificacion=bool(data.get("clasificacion", True)), negativo=str(data.get("negativo", ""))[:2000].strip())
    except (KeyError, TypeError, ValueError):
        raise EngineError("Configuración inválida.", 400)
    if not (1 <= values["pasos"] <= 150 and 0 <= values["cfg"] <= 30 and values["sampler"] in SAMPLERS
            and values["scheduler"] in SCHEDULERS and values["tamano"] in {item[0] for item in SIZES}):
        raise EngineError("Configuración fuera de rango.", 400)
    return values


def guardar_texto(path, texto):
    texto = " ".join(str(texto or "").replace(chr(10), ", ").split())[:4000]
    txt = Path(path).with_suffix(".txt")
    if texto:
        txt.write_text(texto, encoding="utf-8")
    elif txt.is_file():
        txt.unlink()
    return texto


def desktop_value(desktop, name):
    function = getattr(desktop, name, None) if desktop else None
    try:
        return function() if function else None
    except Exception:
        return None


def express_image(url, width):
    from puente.express import image
    return image(url, width)


def apk_info(apk):
    """Versión y huella de la APK incluida; la versión sale del JSON que deja el compilador."""
    if not apk or not Path(apk).is_file():
        return None
    path = Path(apk)
    stamp = (str(path), path.stat().st_mtime_ns)
    if stamp not in _apk_cache:
        digest = sha256(path.read_bytes()).hexdigest()
        info = {"bytes": path.stat().st_size, "sha256": digest, "version": "", "codigo": 0}
        try:
            data = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
            info.update(version=str(data.get("version", "")), codigo=int(data.get("codigo", 0)))
        except (OSError, ValueError, TypeError):
            pass
        _apk_cache.clear()
        _apk_cache[stamp] = info
    return dict(_apk_cache[stamp])


def discovery(port, http_port, stop):
    """Responde a la búsqueda de la APK en la red local con el nombre de la PC y el puerto."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("0.0.0.0", port))
        sock.settimeout(0.5)
    except OSError:
        return
    answer = json.dumps({"app": "anime-studio-nuevo", "nombre": socket.gethostname(),
                         "puerto": http_port}).encode()
    with sock:
        while not stop():
            try:
                data, address = sock.recvfrom(256)
            except socket.timeout:
                continue
            except OSError:
                return
            if data.strip() == DISCOVERY_QUESTION:
                try:
                    sock.sendto(answer, address)
                except OSError:
                    pass


class ExclusiveServer(ThreadingHTTPServer):
    """Falla si otra copia ya usa el puerto (en Windows SO_REUSEADDR permitiría compartirlo).

    Atiende con hilos fijos que no terminan nunca: ThreadingHTTPServer abría y cerraba un hilo por conexión
    (el celular consulta /api/estado sin parar) y el programa se cerraba con access violation en ntdll
    (RtlFreeHeap dentro de LdrShutdownThread) al terminar uno de esos hilos (volcado del 12-12 06:20)."""
    allow_reuse_address = False
    daemon_threads = True

    def process_request(self, request, client_address):
        with self._pool_lock:
            if self._pool_idle:
                self._pool_idle -= 1
            else:
                Thread(target=self._pool_worker, daemon=True, name="puente-http").start()
        self._pool_queue.put((request, client_address))

    def _pool_worker(self):
        while True:
            request, client_address = self._pool_queue.get()
            try:
                self.finish_request(request, client_address)
            except Exception:
                self.handle_error(request, client_address)
            finally:
                self.shutdown_request(request)
            with self._pool_lock:
                self._pool_idle += 1

    def server_bind(self):
        self._pool_queue = queue.SimpleQueue()
        self._pool_lock = Lock()
        self._pool_idle = 0
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def motor_paths(desktop):
    """(python, main.py) de ComfyUI según el escritorio: el del programa cerrado tiene paths(); la ventana, sus
    preferencias (las mismas claves)."""
    if desktop is None:
        return None, None
    if callable(getattr(desktop, "paths", None)):
        return desktop.paths()
    preferences = getattr(desktop, "preferences", None)
    if preferences is None:
        return None, None
    return (preferences.value("motor/python", "", type=str), preferences.value("motor/main", "", type=str))


@contextmanager
def bridge(port=8870, pairing_key=None, engine=None, motor=None, apk=None, discovery_port=8871,
           library=None, desktop=None, log=None):
    host = "0.0.0.0" if pairing_key else "127.0.0.1"
    with ExclusiveServer((host, port), Handler) as server:
        server.pairing_key = pairing_key
        server.engine = engine or Comfy()
        server.motor = motor
        server.apk = apk
        server.library = library or Library(Path(os.environ.get("KIF_DATOS") or Path.home() / ".anime-studio-nuevo"))
        server.engine.fichas = server.library.characters  # para sacar personajes anteriores pegados al prompt
        server.engine.loras_folder = lambda: (server.desktop.loras_folder()
                                              if server.desktop and getattr(server.desktop, "loras_folder", None) else None)
        # La galería es output/AnimeStudioNuevo: su carpeta madre es la salida de ComfyUI.
        server.engine.salida = lambda: server.library.root().parent
        # Retoque de caras chicas: con el Python de ComfyUI y el detector de caras de las herramientas del entrenador.
        server.engine.motor_paths = lambda: motor_paths(desktop)
        server.engine.herramientas = lambda: server.library.data_dir / "herramientas"
        if hasattr(server.engine, "keep"):
            server.engine.keep(server.library.data_dir / "lotes.json")
        # «Sin guardar» se limpia solo únicamente si el usuario activó el borrado automático (apagado por defecto).
        server.library.purge_unsaved()
        server.desktop = desktop
        server.log_path = log
        server.express = ExpressMovil(server.library, lambda: desktop_value(desktop, "loras_folder"),
                                      lambda: desktop_value(desktop, "civitai_key") or "")
        server.retratos = TrabajoRetratos(server.library, lambda: server.engine,
                                          lambda: desktop_value(desktop, "loras_folder"))
        server.reparador = Reparador(server.library, server.engine, motor, desktop)
        server.changes = 0
        server.guard = Lock()
        server.clients = {}
        server.failures = {}

        def changed(kind):
            server.changes += 1

        server.library.listeners.append(changed)
        stopped = []
        partes = {"servidor": lambda: Thread(target=server.serve_forever, daemon=True)}
        if pairing_key and discovery_port:
            partes["deteccion"] = lambda: Thread(target=discovery, args=(discovery_port, port, lambda: bool(stopped)), daemon=True)
        threads = {nombre: crear() for nombre, crear in partes.items()}
        for thread in threads.values():
            thread.start()
        server.reparador.vigilar_puente(server, partes, threads, lambda: bool(stopped))
        if log:   # el programa de verdad (las pruebas abren puentes sin registro)
            server.reparador.vigilar(lambda: bool(stopped))
        try:
            yield server
        finally:
            stopped.append(True)
            server.shutdown()
            for thread in threads.values():
                thread.join(2)
            if changed in server.library.listeners:
                server.library.listeners.remove(changed)


MAX_FAILURES = 8
LOCKOUT_SECONDS = 300
DISCOVERY_QUESTION = b"ANIME_STUDIO_NUEVO?"
PAGE = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Kizuna Image Forge</title>
<style>body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#0b0b12;color:#f0f0f7;font-family:system-ui,sans-serif}}main{{max-width:360px;margin:24px;
padding:28px;background:#15151f;border:1px solid #25253a;border-radius:20px;text-align:center}}
h1{{font-size:22px}}p{{color:#c9c9da;line-height:1.5}}.m{{color:#9a9ab3;font-size:14px}}
.b{{display:block;margin:20px 0 8px;padding:15px;border-radius:14px;color:#fff;font-weight:700;
text-decoration:none;background:linear-gradient(90deg,#8b5cf6,#ec4899)}}</style></head>
<body><main><h1>Kizuna Image Forge</h1>{body}</main></body></html>"""
