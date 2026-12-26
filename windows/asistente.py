"""Asistente de configuración: guía el primer uso paso a paso y, después, abre en un resumen para cambiar lo que
haga falta (motor, modelos, LoRA de los personajes, red y celular)."""
import json
import os
import shutil
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QProgressBar, QStackedWidget, QVBoxLayout, QWidget)

from shiboken6 import isValid

from puente.perfiles import PROFILES
from windows import instalacion, red
from windows.deteccion import install_from, output_folder
from windows.galeria import save_folder
from windows.modelos import ModelEditor, model_title
from windows.version import VERSION
from windows.ui import Card, Dot, avatar, button, divider, glyph, label, row, scroll

STEPS = ["Bienvenida", "Motor", "Modelos", "Personajes", "Red y firewall", "Celular", "Listo"]
BIENVENIDA, MOTOR, MODELOS, PERSONAJES, RED, CELULAR, LISTO = range(len(STEPS))


def _gb(n):
    if n < 1e9:
        return f"{max(1, round(n / 1e6))} MB"
    return f"{n / 1e9:.1f} GB".replace(".", ",")


def _libre(carpeta):
    """Espacio libre en la unidad de la carpeta (aunque todavía no exista)."""
    carpeta = Path(carpeta)
    while not carpeta.exists() and carpeta.parent != carpeta:
        carpeta = carpeta.parent
    try:
        return shutil.disk_usage(carpeta).free
    except OSError:
        return None


# LoRA de los personajes ------------------------------------------------------------------------------------------

def catalogo_loras():
    """De dónde bajar las LoRA que usan las fichas (fichas/loras.json, lo arma compilar.py en el setup)."""
    base = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent.parent / "build" / "setup")
    try:
        items = json.loads((base / "fichas" / "loras.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [item for item in items if isinstance(item, dict) and item.get("archivo") and item.get("descarga")]


def loras_faltantes(main):
    if not main or not Path(main).is_file():
        return []
    carpeta = instalacion.carpeta_models(main) / "loras"
    presentes = {path.name.lower() for path in carpeta.rglob("*") if path.is_file()} if carpeta.is_dir() else set()
    return [item for item in catalogo_loras() if item["archivo"].lower() not in presentes]


# Descargas: siguen aunque se cierre el asistente --------------------------------------------------------------------

class Descarga(QObject):
    """Motor y modelos (windows.instalacion) en un hilo. Al terminar deja el motor configurado aunque el asistente ya
    no esté abierto."""
    progreso = Signal(str, float, float)
    terminado = Signal(bool, str, object)

    def __init__(self):
        super().__init__()
        self.actual = None
        self.tipo = None
        self.ultimo = ("", 0.0, 0.0)
        self.engine = None
        self.progreso.connect(lambda *datos: setattr(self, "ultimo", datos))
        self.terminado.connect(self._configurar)

    def activa(self):
        return self.actual is not None

    def iniciar(self, tipo, engine, **opciones):
        if self.actual:
            return
        self.tipo, self.engine, self.ultimo = tipo, engine, ("Preparando la descarga…", 0.0, 0.0)
        self.actual = instalacion.Instalador(avisar=lambda t, h=0, n=0: self.progreso.emit(t, float(h), float(n)),
                                             **opciones)

        def correr(instalador):
            resultado = (False, "No se pudo instalar.", None)
            try:
                resultado = (True, "", instalador.correr())
            except instalacion.InstalacionError as error:
                resultado = (False, str(error), None)
            except Exception as error:
                resultado = (False, f"No se pudo instalar: {error}", None)
            finally:
                self.actual = None
                self.terminado.emit(*resultado)

        threading.Thread(target=correr, args=(self.actual,), daemon=True).start()

    def _configurar(self, ok, error, rutas):
        if ok and rutas and self.engine is not None and self.tipo == "motor":
            python, main = (str(p) for p in rutas)
            self.engine.set_paths(python, main)

    def cancelar(self):
        if self.actual:
            self.actual.cancelar.set()


class DescargaLoras(QObject):
    """Baja de Civitai, una por una y verificando el SHA-256, las LoRA de los personajes que faltan."""
    progreso = Signal(str, float, float)
    terminado = Signal(int, list)          # cuántas quedaron, errores

    def __init__(self):
        super().__init__()
        self.cancelar_evento = None
        self.ultimo = ("", 0.0, 0.0)
        self.progreso.connect(lambda *datos: setattr(self, "ultimo", datos))

    def activa(self):
        return self.cancelar_evento is not None

    def iniciar(self, items, models, clave=""):
        if self.cancelar_evento is not None or not items:
            return
        from puente import express
        self.cancelar_evento = cancelar = threading.Event()
        total = float(sum(int(item.get("tamano") or 0) for item in items)) or 1.0
        self.ultimo = ("Preparando la descarga…", 0.0, total)

        def correr():
            listas, errores, hecho = 0, [], 0.0
            for numero, item in enumerate(items, 1):
                if cancelar.is_set():
                    break
                texto = f"Bajando {numero} de {len(items)}: {item.get('nombre') or item['archivo']}"
                self.progreso.emit(texto, hecho, total)
                try:
                    express.download(dict(item), models, clave, cancel=cancelar,
                                     progress=lambda h, n, base=hecho: self.progreso.emit(texto, base + h, total))
                    listas += 1
                except express.ExpressError as error:
                    if cancelar.is_set():
                        break
                    errores.append(f"{item['archivo']}: {error}")
                    if "clave" in str(error).lower() and not clave:
                        errores.append("Civitai pide una clave de API para seguir: cargala y volvé a intentar.")
                        break
                except Exception as error:
                    errores.append(f"{item['archivo']}: {error}")
                hecho += int(item.get("tamano") or 0)
            self.cancelar_evento = None
            self.terminado.emit(listas, errores)

        threading.Thread(target=correr, daemon=True).start()

    def cancelar(self):
        if self.cancelar_evento is not None:
            self.cancelar_evento.set()


_DESCARGAS = {}


def descarga():
    if "motor" not in _DESCARGAS:
        _DESCARGAS["motor"] = Descarga()
    return _DESCARGAS["motor"]


def descarga_loras():
    if "loras" not in _DESCARGAS:
        _DESCARGAS["loras"] = DescargaLoras()
    return _DESCARGAS["loras"]


# Piezas de la interfaz ------------------------------------------------------------------------------------------

class Check(QWidget):
    """Renglón con indicador de estado."""

    def __init__(self, text):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(10)
        self.dot = Dot(10)
        self.text = label(text, None, True)
        layout.addWidget(self.dot)
        layout.addWidget(self.text, 1)

    def set(self, state, text=None):
        self.dot.set_state(state)
        if text is not None:
            self.text.setText(text)


class PasoRail(QWidget):
    """Paso de la barra lateral: se toca para ir a ese paso y muestra cómo está."""
    clicked = Signal()

    def __init__(self, number, name):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(8)
        self.text = label(f"{number}   {name}", "muted")
        self.dot = Dot(8)
        self.dot.setVisible(False)
        layout.addWidget(self.text, 1)
        layout.addWidget(self.dot)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def set_state(self, state):
        self.dot.setVisible(state is not None)
        if state is not None:
            self.dot.set_state(state)


class Wizard(QDialog):
    abierto = False
    gpu_lista = Signal(str)

    def __init__(self, parent, context, paso=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        Wizard.abierto = True
        self.context = context
        self.studio = context.studio
        self.engine = context.engine
        self.connection = context.connection
        self.primera = not context.preferences.value("asistente/completado", False, type=bool)
        self.setWindowTitle(f"{'Configurar' if self.primera else 'Configuración de'} Kizuna Image Forge {VERSION}")
        self.resize(1000, 760)
        self.setMinimumSize(920, 680)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        rail = QWidget()
        rail.setObjectName("sidebar")
        rail.setFixedWidth(250)
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(18, 26, 18, 22)
        rail_layout.setSpacing(4)
        logo = QLabel()
        logo.setPixmap(avatar(84))
        rail_layout.addWidget(logo, 0, Qt.AlignmentFlag.AlignHCenter)
        rail_layout.addWidget(label("Configuración", "brand"), 0, Qt.AlignmentFlag.AlignHCenter)
        rail_layout.addSpacing(14)
        self.step_items = []
        for index, name in enumerate(STEPS):
            item = PasoRail(index + 1, "Resumen" if index == LISTO and not self.primera else name)
            item.clicked.connect(lambda index=index: self.go(index))
            rail_layout.addWidget(item)
            self.step_items.append(item)
        rail_layout.addStretch()
        rail_layout.addWidget(label("Tocá cualquier paso para ir directo. Este asistente se vuelve a abrir desde "
                                    "Ajustes.", "faint", True))
        outer.addWidget(rail)

        main = QVBoxLayout()
        main.setContentsMargins(34, 30, 34, 24)
        main.setSpacing(16)
        self.pages = QStackedWidget()
        for build in (self.page_welcome, self.page_motor, self.page_models, self.page_characters,
                      self.page_network, self.page_phone, self.page_done):
            self.pages.addWidget(scroll(build()))   # lo que no entra se desplaza en vez de cortarse
        main.addWidget(self.pages, 1)
        main.addWidget(divider())
        self.back = button("Atrás", "back", "ghost")
        self.skip = button("Omitir este paso", None, "ghost")
        self.next = button("Comenzar", None, "accent")
        self.next.setMinimumWidth(170)
        self.back.clicked.connect(lambda: self.go(self.pages.currentIndex() - 1))
        self.skip.clicked.connect(self.skip_step)
        self.next.clicked.connect(self.advance)
        main.addLayout(row(self.back, None, self.skip, self.next))
        outer.addLayout(main, 1)

        self.studio.motor_changed.connect(self.update_motor)
        self.studio.models_changed.connect(self.update_models)
        self.studio.state_changed.connect(self.update_pairing)
        self.engine.search_done.connect(self.show_found)
        self.engine.message.connect(self.motor_message)
        self.connection.diagnosed.connect(self.show_diagnosis)
        self.connection.fixed.connect(self.show_fixed)
        self.connection.funnel_changed.connect(self.show_funnel)
        self.connection.phone_seen.connect(self.phone_connected)
        self.connection.code_changed.connect(self.show_code)   # método y no lambda: se desconecta solo al cerrar
        self.gpu_lista.connect(self.show_gpu)
        self.paired = None
        self.descarga = descarga()
        self.descarga.progreso.connect(self.progreso_descarga)
        self.descarga.terminado.connect(self.fin_descarga)
        self.loras = descarga_loras()
        self.loras.progreso.connect(self.progreso_loras)
        self.loras.terminado.connect(self.fin_loras)
        self.auto_motor = False
        self.auto_modelos = False
        self.gpu_texto = None
        self.mostrar_descarga_en_curso()
        self.go(BIENVENIDA if self.primera else (LISTO if paso is None else paso))

    # Navegación --------------------------------------------------------------------
    def go(self, index):
        index = max(0, min(index, len(STEPS) - 1))
        self.pages.setCurrentIndex(index)
        for position, item in enumerate(self.step_items):
            if position == index:
                item.setStyleSheet("PasoRail { background: rgba(139, 92, 246, 0.28); border-radius: 10px; }")
                item.text.setStyleSheet("color: white; font-weight: 700;")
            else:
                item.setStyleSheet("")
                item.text.setStyleSheet("")
        middle = 0 < index < LISTO
        self.back.setVisible(self.primera and middle)
        self.skip.setVisible(self.primera and middle)
        self.skip.setText("No uso el celular" if index == CELULAR else "Omitir este paso")
        if self.primera:
            self.next.setText({BIENVENIDA: "Comenzar", LISTO: "Empezar a crear"}.get(index, "Siguiente"))
        else:
            self.next.setText("Cerrar" if index == LISTO else "Volver al resumen")
        enter = {MOTOR: self.enter_motor, MODELOS: self.enter_models, PERSONAJES: self.enter_characters,
                 RED: self.enter_network, CELULAR: self.enter_phone, LISTO: self.enter_done}.get(index)
        if enter:
            enter()
        self.refresh_rail()

    def advance(self):
        index = self.pages.currentIndex()
        if index == MODELOS:
            self.apply_pending_models()
        if index == LISTO:
            self.accept()
        elif self.primera:
            self.go(index + 1)
        else:
            self.go(LISTO)

    def skip_step(self):
        index = self.pages.currentIndex()
        self.go(LISTO if index == CELULAR else index + 1)

    def done(self, result):
        # Queda «completado» solo con el motor configurado: si no, el asistente vuelve a aparecer al abrir el
        # programa. Las descargas en curso siguen y terminan de configurar el motor solas.
        if self.engine.configured():
            self.context.preferences.setValue("asistente/completado", True)
        for signal, slot in ((self.descarga.progreso, self.progreso_descarga),
                             (self.descarga.terminado, self.fin_descarga),
                             (self.loras.progreso, self.progreso_loras), (self.loras.terminado, self.fin_loras)):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        Wizard.abierto = False
        super().done(result)

    @staticmethod
    def page(title, subtitle):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        widget.title = label(title, "h1")
        widget.subtitle = label(subtitle, "muted", True)
        layout.addWidget(widget.title)
        layout.addWidget(widget.subtitle)
        return widget, layout

    # Estado de cada paso (barra lateral y resumen) ---------------------------------
    def states(self):
        motor = self.studio.motor
        python, main = self.engine.paths()
        result = {}
        if self.descarga.activa() and self.descarga.tipo == "motor":
            result[MOTOR] = ("busy", "Descargando el motor…")
        elif motor in ("administrado", "externo"):
            result[MOTOR] = ("ok", "Motor ComfyUI funcionando")
        elif self.engine.configured():
            result[MOTOR] = ("warn", "Motor configurado, todavía no está encendido")
        else:
            result[MOTOR] = ("error", "Falta el motor: sin él no se puede generar")
        models = self.studio.models
        configured = sum(self.context.model_settings.is_custom(model) for model in models)
        if self.descarga.activa() and self.descarga.tipo == "modelos":
            result[MODELOS] = ("busy", "Descargando los modelos Anima…")
        elif models:
            result[MODELOS] = ("ok" if configured == len(models) else "warn",
                               f"{configured} de {len(models)} modelos con su configuración guardada")
        else:
            result[MODELOS] = ("off", "Los modelos aparecen con el motor encendido")
        if self.loras.activa():
            result[PERSONAJES] = ("busy", "Bajando las LoRA de los personajes…")
        elif not main or not Path(main).is_file():
            result[PERSONAJES] = ("off", "Las LoRA de los personajes se bajan con el motor instalado")
        else:
            missing = loras_faltantes(main)
            result[PERSONAJES] = (("warn", f"{'Falta' if len(missing) == 1 else 'Faltan'} {len(missing)} LoRA de personajes "
                                           f"({_gb(sum(int(i.get('tamano') or 0) for i in missing))})")
                                  if missing else ("ok", "Los personajes tienen todas sus LoRA"))
        last = self.connection.last or {}
        if not last:
            result[RED] = ("off", "Red y firewall sin revisar")
        elif last.get("firewall_ok") and not last.get("publicas"):
            result[RED] = ("ok", "Red y firewall listos para el celular")
        else:
            result[RED] = ("warn", "La red o el firewall bloquean al celular")
        phones = self.connection.connected() if hasattr(self.connection, "connected") else []
        phone = self.paired or (phones[0]["ip"] if phones else None)
        result[CELULAR] = (("ok", f"Celular conectado ({phone})") if phone else
                           ("off", "Celular sin conectar (opcional)"))
        return result

    def refresh_rail(self):
        states = self.states()
        for index, item in enumerate(self.step_items):
            item.set_state(states[index][0] if index in states else None)

    # 1. Bienvenida -----------------------------------------------------------------
    def page_welcome(self):
        widget, layout = self.page("Bienvenido a Kizuna Image Forge",
                                   "En unos minutos dejamos todo listo para generar en la PC y desde el celular. "
                                   "Cada paso se puede omitir y completar después.")
        card = Card(margins=20, spacing=14)
        for icon, title, text in (
                ("motor", "1 · Motor", "Si no tenés ComfyUI, lo descargamos e instalamos solo, adaptado a tu placa de "
                                       "video, con los modelos Anima."),
                ("spark", "2 · Modelos", "Cada modelo queda con su configuración recomendada: pasos, CFG y tamaño."),
                ("download", "3 · Personajes", "Bajamos las LoRA que usan las fichas para que cada personaje salga "
                                               "parecido."),
                ("check", "4 · Red", "Revisamos que Windows deje entrar al teléfono por el Wi‑Fi."),
                ("phone", "5 · Celular", "Instalás la app desde el navegador del teléfono y la vinculás con un código. "
                                         "Si no lo usás, lo salteás.")):
            text_box = QVBoxLayout()
            text_box.setSpacing(1)
            text_box.addWidget(label(title, "h2"))
            text_box.addWidget(label(text, "muted", True))
            card.add(row(glyph(icon, 16, "#a78bfa"), text_box, spacing=16, grow=1))
        layout.addWidget(card)
        layout.addWidget(label("Hace falta internet. Lo ideal: placa Nvidia con 8 GB y unos 35 GB libres en el disco.",
                               "faint", True))
        layout.addStretch()
        return widget

    # 2. Motor ----------------------------------------------------------------------
    def page_motor(self):
        widget, layout = self.page("Motor de imágenes", "Kizuna Image Forge genera con ComfyUI. Si ya lo tenés, se usa "
                                                        "ese; si no, «Descargar e instalar» hace todo solo.")
        test = Card("Estado", icon="play")
        self.motor_check = Check("Todavía no se probó el motor.")
        self.test_button = button("Iniciar y probar", "play", "accent")
        self.test_button.clicked.connect(self.test_motor)
        test.add(row(self.motor_check, self.test_button, grow=0))
        self.motor_error = label("", "error", True)
        self.motor_error.hide()
        test.add(self.motor_error)
        self.auto = QCheckBox("Encender ComfyUI cada vez que abro Kizuna Image Forge")
        self.auto.setChecked(self.engine.auto_start())
        self.auto.toggled.connect(self.engine.remember)
        test.add(self.auto)
        layout.addWidget(test)

        auto = Card("Instalación automática (recomendada)", icon="download")
        self.dest = Path(self.context.preferences.value("motor/carpeta", "", type=str)
                         or instalacion.carpeta_predeterminada())
        self.equipo = label("Revisando la placa de video…", "muted", True)
        auto.add(self.equipo)
        self.dest_label = label("", "faint", True)
        cambiar = button("Cambiar carpeta…", "folder", "ghost")
        cambiar.clicked.connect(self.elegir_destino)
        auto.add(row(self.dest_label, cambiar, grow=0))
        self.chk_turbo = QCheckBox("Anima Turbo · rápido (4,2 GB)")
        self.chk_aesthetic = QCheckBox("Anima Aesthetic · máxima calidad (4,2 GB)")
        self.chk_traer = QCheckBox("Traer LoRA, checkpoints y ControlNet de la instalación actual")
        self.chk_traer.setChecked(True)
        for chk in (self.chk_turbo, self.chk_aesthetic):
            chk.setChecked(True)
            chk.toggled.connect(self.mostrar_destino)
        auto.add(row(self.chk_turbo, self.chk_aesthetic, None))
        auto.add(self.chk_traer)
        self.inst_estado = label("Reanuda si se corta y verifica cada archivo. Podés cerrar el asistente: la descarga "
                                 "sigue y el motor queda configurado al terminar.", "muted", True)
        self.inst_barra = QProgressBar()
        self.inst_barra.hide()
        self.inst_boton = button("Descargar e instalar", "download", "accent")
        self.inst_boton.clicked.connect(self.alternar_instalacion)
        auto.add(row(self.inst_estado, self.inst_boton, grow=0))
        auto.add(self.inst_barra)
        layout.addWidget(auto)

        card = Card("Ya tengo ComfyUI", icon="search")
        self.search_status = label("", "muted")
        self.search_again = button("Buscar de nuevo", "refresh", "ghost")
        self.search_again.clicked.connect(self.search)
        card.header.addWidget(self.search_again)
        card.add(self.search_status)
        self.installs = QListWidget()
        self.installs.setFixedHeight(70)
        self.installs.currentItemChanged.connect(self.pick_install)
        card.add(self.installs)
        manual = button("Elegir main.py a mano…", "folder", "ghost")
        manual.clicked.connect(self.manual_install)
        self.chosen = label("", "faint", True)
        card.add(row(manual, self.chosen, grow=1))
        layout.addWidget(card)
        layout.addStretch()
        return widget

    def enter_motor(self):
        self.mostrar_destino()
        self.auto.setChecked(self.engine.auto_start())
        self.update_motor(self.studio.motor)
        if self.gpu_texto is None:
            self.gpu_texto = ""
            threading.Thread(target=self.detect_gpu, daemon=True).start()
        python, main = self.engine.paths()
        if self.installs.count() == 0:
            if main:
                self.add_install(python, main)
            self.search()

    def detect_gpu(self):
        try:
            nombres = instalacion.placas()
            perfil = instalacion.perfil_gpu(nombres)
        except Exception:
            nombres, perfil = [], "nvidia"
        texto = "Placa de video: " + (", ".join(nombres) if nombres else "no se pudo leer (se usa la versión Nvidia)")
        aviso = instalacion.AVISO_PERFIL.get(perfil)
        if aviso:
            texto += ". " + aviso.split(":")[0] + "."
        if isValid(self):
            self.gpu_lista.emit(texto)

    def show_gpu(self, texto):
        self.gpu_texto = texto
        self.mostrar_destino()

    def search(self):
        self.search_again.setEnabled(False)
        self.search_status.setText("Buscando ComfyUI en las unidades de la PC…")
        self.engine.search()

    def add_install(self, python, main):
        real = os.path.realpath(main).lower()
        for index in range(self.installs.count()):
            if os.path.realpath(self.installs.item(index).data(Qt.ItemDataRole.UserRole)[1]).lower() == real:
                return self.installs.item(index)
        item = QListWidgetItem(str(Path(main).parent.parent))
        item.setToolTip(f"Python: {python}\nmain.py: {main}")
        item.setData(Qt.ItemDataRole.UserRole, (python, main))
        self.installs.addItem(item)
        return item

    def show_found(self, installs):
        self.search_again.setEnabled(True)
        for python, main in installs:
            self.add_install(python, main)
        count = self.installs.count()
        self.search_status.setText("No hay ComfyUI en esta PC: usá «Descargar e instalar»." if not count else
                                   f"{count} instalación{'es' if count != 1 else ''} encontrada{'s' if count != 1 else ''}. "
                                   "Elegí cuál usar.")
        python, main = self.engine.paths()
        for index in range(count):
            if self.installs.item(index).data(Qt.ItemDataRole.UserRole)[1].lower() == main.lower():
                self.installs.setCurrentRow(index)
                break
        else:
            if count:
                self.installs.setCurrentRow(0)
        if (not count and self.primera and not self.auto_motor and not self.descarga.activa()
                and self.pages.currentIndex() == MOTOR):
            self.auto_motor = True      # PC nueva sin ComfyUI: se instala solo
            self.instalar_motor()

    def pick_install(self, item, _=None):
        if item:
            python, main = item.data(Qt.ItemDataRole.UserRole)
            self.engine.set_paths(python, main)
            self.chosen.setText(f"Seleccionado: {Path(main).parent}")
            self.ensure_gallery(main)
            if not self.engine.searching:
                count = self.installs.count()
                self.search_status.setText(f"{count} instalaciones encontradas. Elegí cuál usar." if count > 1 else
                                           "1 instalación encontrada.")
            self.mostrar_destino()
            self.refresh_rail()

    def manual_install(self):
        path, _ = QFileDialog.getOpenFileName(self, "main.py de ComfyUI", "", "ComfyUI (main.py)")
        if not path:
            return
        found = install_from(Path(path).parent)
        if not found:
            python, _ = QFileDialog.getOpenFileName(self, "Python de ComfyUI", str(Path(path).parent.parent),
                                                    "Python (python.exe)")
            if not python:
                return
            found = (str(Path(python)), str(Path(path)))
        self.installs.setCurrentItem(self.add_install(*found))

    def ensure_gallery(self, main):
        folder = output_folder(main)
        current = self.context.gallery.folder
        if folder and (not Path(current).is_dir() or current == self.context.default_gallery):
            try:
                folder.mkdir(parents=True, exist_ok=True)
                save_folder(self.context.config, folder)
                self.context.gallery.set_folder(folder)
            except OSError:
                pass

    def test_motor(self):
        self.motor_error.hide()
        if self.studio.motor in ("administrado", "externo"):
            self.update_motor(self.studio.motor)
            return
        if not self.engine.configured():
            self.motor_check.set("error", "Primero instalá el motor o elegí tu ComfyUI abajo.")
            return
        self.test_button.setEnabled(False)
        self.motor_check.set("busy", "Iniciando ComfyUI…")

        def started(ok):
            if isValid(self):   # el asistente pudo cerrarse mientras ComfyUI arrancaba
                self.test_button.setEnabled(not ok)

        self.engine.start(started, remember=False)

    def motor_message(self, text):
        if text and self.pages.currentIndex() == MOTOR:
            self.motor_error.setText(text)
            self.motor_error.show()
            self.motor_check.set("error", "No se pudo iniciar el motor.")
            self.test_button.setEnabled(True)

    def update_motor(self, motor):
        states = {"administrado": ("ok", "ComfyUI funciona. Podés seguir."),
                  "externo": ("ok", "Hay un ComfyUI abierto por fuera y responde."),
                  "iniciando": ("busy", "Iniciando ComfyUI… la primera carga puede tardar un minuto."),
                  "fallo": ("error", "ComfyUI se detuvo. Revisá el registro en Motor y modelos."),
                  "apagado": ("off", "ComfyUI está instalado y apagado. Probalo con «Iniciar y probar».")}
        state, text = states.get(motor, ("off", "Esperando al puente local…"))
        if motor == "apagado" and not self.engine.configured():
            state, text = "error", "Todavía no hay motor: descargalo o elegí tu ComfyUI."
        self.motor_check.set(state, text)
        self.test_button.setEnabled(motor in ("apagado", "fallo"))
        self.test_button.setText("Iniciar y probar" if motor != "fallo" else "Reintentar")
        self.refresh_rail()

    # 3. Modelos --------------------------------------------------------------------
    def page_models(self):
        widget, layout = self.page("Modelos", "Cada modelo recibe su configuración recomendada. Podés tocar uno para "
                                              "ajustarlo; si no sabés qué cambiar, dejalo así.")
        card = Card(margins=16)
        body = QHBoxLayout()
        body.setSpacing(16)
        self.model_list = QListWidget()
        self.model_list.setFixedWidth(250)
        self.model_list.currentItemChanged.connect(self.pick_model)
        body.addWidget(self.model_list)
        self.editor = ModelEditor(self.context.model_settings, compact=True)
        self.editor.saved.connect(lambda: self.update_models(self.studio.models))
        body.addWidget(self.editor, 1)
        card.add(body, 1)
        self.models_hint = label("", "hint", True)
        card.add(self.models_hint)
        self.models_barra = QProgressBar()
        self.models_barra.hide()
        card.add(self.models_barra)
        layout.addWidget(card, 1)
        self.apply_all = QCheckBox("Guardar la configuración recomendada en los modelos que todavía no tienen una")
        self.apply_all.setChecked(True)
        layout.addWidget(self.apply_all)
        return widget

    def enter_models(self):
        if self.studio.online and not self.studio.models:
            self.studio.load_catalog()
        self.update_models(self.studio.models)
        self.revisar_modelos()

    def update_models(self, models):
        selected = self.editor.model["nombre"] if self.editor.model else None
        self.model_list.blockSignals(True)
        self.model_list.clear()
        current = None
        for model in models:
            values = self.context.model_settings.get(model)
            item = QListWidgetItem(f"{model_title(model)}\n{PROFILES[values['perfil']]['nombre']} · "
                                   f"{values['pasos']} pasos · CFG {values['cfg']:g}")
            item.setData(Qt.ItemDataRole.UserRole, model)
            self.model_list.addItem(item)
            if model["nombre"] == selected:
                current = item
        self.model_list.blockSignals(False)
        if current is None and self.model_list.count():
            current = self.model_list.item(0)
        if current:
            self.model_list.setCurrentItem(current)
        else:
            self.editor.load(None)
        if not self.studio.online:
            text = "El motor está apagado: encendelo en el paso Motor para ver los modelos, o seguí y configuralos después."
        elif not models:
            text = "ComfyUI no tiene modelos de Anima ni checkpoints. Copialos en su carpeta models y recargá."
        else:
            text = f"{len(models)} modelo{'s' if len(models) != 1 else ''} detectado{'s' if len(models) != 1 else ''}."
        if not (self.descarga.activa() and self.descarga.tipo == "modelos"):
            self.models_hint.setText(text)
        self.model_list.setVisible(bool(models))
        self.editor.setVisible(bool(models))
        self.refresh_rail()

    def pick_model(self, item, _=None):
        self.editor.load(item.data(Qt.ItemDataRole.UserRole) if item else None)

    def apply_pending_models(self):
        if not self.apply_all.isChecked():
            return
        settings = self.context.model_settings
        for model in self.studio.models:
            if not settings.is_custom(model):
                settings.reset(model)

    # Instalación automática ---------------------------------------------------------
    def mostrar_destino(self, *_):
        python, main = self.engine.paths()
        otra = bool(main) and Path(main).is_file() and not Path(main).resolve().is_relative_to(self.dest.resolve())
        self.chk_traer.setVisible(otra)
        libre = _libre(self.dest)
        necesita = 12e9 + 4.2e9 * len(self.modelos_elegidos())
        texto = f"Carpeta: {self.dest}"
        if libre is not None:
            texto += f" · libres {_gb(libre)} (hacen falta unos {_gb(necesita)})"
        self.dest_label.setText(texto)
        self.dest_label.setObjectName("error" if libre is not None and libre < necesita else "faint")
        self.dest_label.style().polish(self.dest_label)
        if self.gpu_texto:
            self.equipo.setText(self.gpu_texto)

    def elegir_destino(self):
        carpeta = QFileDialog.getExistingDirectory(self, "Carpeta para el motor y los modelos", str(self.dest))
        if carpeta:
            self.dest = Path(carpeta)
            self.context.preferences.setValue("motor/carpeta", str(self.dest))
            self.mostrar_destino()

    def modelos_elegidos(self):
        return [ident for ident, chk in (("anima_turbo", self.chk_turbo), ("anima_aesthetic", self.chk_aesthetic))
                if chk.isChecked()]

    def alternar_instalacion(self):
        if self.descarga.activa():
            self.descarga.cancelar()
            self.inst_boton.setEnabled(False)
        else:
            self.instalar_motor()

    def boton_descargando(self, activo):
        self.inst_boton.setEnabled(True)
        self.inst_boton.setText("Cancelar" if activo else "Descargar e instalar")
        self.inst_boton.setObjectName("ghost" if activo else "accent")
        self.inst_boton.style().polish(self.inst_boton)
        self.inst_barra.setVisible(activo)

    def instalar_motor(self):
        python, main = self.engine.paths()
        actual = instalacion.carpeta_models(main) if main and Path(main).is_file() else None
        traer = actual if actual and self.chk_traer.isVisible() and self.chk_traer.isChecked() else None
        self.context.preferences.setValue("motor/carpeta", str(self.dest))
        self.boton_descargando(True)
        self.inst_estado.setText("Preparando la instalación…")
        self.descarga.iniciar("motor", self.engine, destino=self.dest, motor=True, modelos=self.modelos_elegidos(),
                              traer=traer, buscar_en=[actual] if actual else [])
        self.refresh_rail()

    def instalar_modelos(self, models):
        self.models_barra.show()
        self.descarga.iniciar("modelos", self.engine, destino=models, motor=False,
                              modelos=tuple(self.modelos_elegidos()))
        self.refresh_rail()

    def mostrar_descarga_en_curso(self):
        """Al volver a abrir el asistente con una descarga andando, se muestra dónde va."""
        if self.descarga.activa():
            if self.descarga.tipo == "motor":
                self.boton_descargando(True)
            else:
                self.models_barra.show()
            self.progreso_descarga(*self.descarga.ultimo)
        if self.loras.activa():
            self.loras_boton_estado(True)
            self.progreso_loras(*self.loras.ultimo)

    def progreso_descarga(self, texto, hecho, total):
        barra, estado = ((self.inst_barra, self.inst_estado) if self.descarga.tipo == "motor"
                         else (self.models_barra, self.models_hint))
        estado.setText(texto)
        if total:
            barra.setRange(0, 1000)
            barra.setValue(int(hecho / total * 1000))
        else:
            barra.setRange(0, 0)

    def fin_descarga(self, ok, error, rutas):
        if self.descarga.tipo == "motor":
            self.boton_descargando(False)
            if ok:
                self.inst_boton.setText("Reinstalar o completar")
                self.inst_boton.setObjectName("ghost")
                self.inst_boton.style().polish(self.inst_boton)
            self.inst_estado.setText("ComfyUI y los modelos Anima quedaron instalados." if ok else error)
            if ok and rutas:
                python, main = (str(p) for p in rutas)
                aviso = instalacion.AVISO_PERFIL.get(instalacion.perfil_motor(python))
                if aviso:
                    self.inst_estado.setText(f"ComfyUI y los modelos Anima quedaron instalados. {aviso}")
                self.installs.setCurrentItem(self.add_install(python, main))
                if self.studio.motor in ("administrado", "externo"):
                    self.engine.stop(remember=False)
                    QTimer.singleShot(4000, self, self.test_motor)
                else:
                    self.test_motor()
        else:
            self.models_barra.hide()
            self.models_hint.setText("Los modelos Anima quedaron instalados." if ok else error)
            if ok:
                self.studio.load_catalog()
        self.refresh_rail()

    def revisar_modelos(self):
        """Si al motor configurado le falta un modelo Anima de los marcados en el paso Motor, se descarga solo."""
        python, main = self.engine.paths()
        if self.auto_modelos or self.descarga.activa() or not main or not Path(main).is_file():
            return
        models = instalacion.carpeta_models(main)
        elegidos = self.modelos_elegidos()
        if elegidos and instalacion.faltantes(models, set(elegidos)):
            self.auto_modelos = True
            self.instalar_modelos(models)

    # 4. Personajes -----------------------------------------------------------------
    def page_characters(self):
        widget, layout = self.page("LoRA de los personajes", "Las fichas de personajes usan LoRA para que cada uno salga "
                                                             "parecido. Sin su LoRA el personaje se genera igual, pero "
                                                             "menos fiel.")
        card = Card(margins=20, spacing=12)
        self.loras_check = Check("")
        card.add(self.loras_check)
        self.loras_detalle = label("", "faint", True)
        card.add(self.loras_detalle)
        self.loras_barra = QProgressBar()
        self.loras_barra.hide()
        card.add(self.loras_barra)
        self.loras_boton = button("Descargar las que faltan", "download", "accent")
        self.loras_boton.clicked.connect(self.alternar_loras)
        card.add(row(None, self.loras_boton))
        self.loras_errores = label("", "error", True)
        self.loras_errores.hide()
        card.add(self.loras_errores)
        layout.addWidget(card)
        clave = Card("Clave de Civitai (opcional)", icon="open", margins=20, spacing=10)
        clave.add(label("Algunas LoRA de Civitai solo se bajan con una cuenta. Si te lo pide, creá una clave gratis en "
                        "civitai.com → Account settings → API Keys y pegala acá.", "muted", True))
        self.civitai = QLineEdit(self.context.preferences.value("civitai/clave", "", type=str))
        self.civitai.setPlaceholderText("Clave de API de Civitai")
        self.civitai.setEchoMode(QLineEdit.EchoMode.Password)
        self.civitai.editingFinished.connect(
            lambda: self.context.preferences.setValue("civitai/clave", self.civitai.text().strip()))
        clave.add(self.civitai)
        layout.addWidget(clave)
        layout.addStretch()
        return widget

    def enter_characters(self):
        if self.loras.activa():
            return
        python, main = self.engine.paths()
        catalog = catalogo_loras()
        self.loras_errores.hide()
        if not main or not Path(main).is_file():
            self.loras_check.set("off", "Primero hace falta el motor (paso anterior): las LoRA van en su carpeta.")
            self.loras_detalle.setText("")
            self.loras_boton.setEnabled(False)
            return
        missing = loras_faltantes(main)
        if not catalog:
            self.loras_check.set("off", "Esta instalación no trae la lista de LoRA para descargar.")
            self.loras_detalle.setText("")
        elif not missing:
            self.loras_check.set("ok", f"Están las {len(catalog)} LoRA que usan los personajes.")
            self.loras_detalle.setText("")
        else:
            size = sum(int(item.get("tamano") or 0) for item in missing)
            names = sorted({name for item in missing for name in item.get("personajes", [])})
            self.loras_check.set("warn", f"{'Falta' if len(missing) == 1 else 'Faltan'} {len(missing)} de "
                                         f"{len(catalog)} LoRA ({_gb(size)}).")
            muestra = ", ".join(names[:8]) + (f" y {len(names) - 8} más" if len(names) > 8 else "")
            libre = _libre(instalacion.carpeta_models(main))
            extra = f" Libres en el disco: {_gb(libre)}." if libre is not None else ""
            self.loras_detalle.setText(f"Personajes: {muestra}.{extra} Podés seguir mientras se bajan.")
        self.loras_boton_estado(False, bool(missing))

    def loras_boton_estado(self, activo, hay=True):
        self.loras_boton.setEnabled(activo or hay)
        self.loras_boton.setText("Cancelar" if activo else "Descargar las que faltan")
        self.loras_boton.setObjectName("ghost" if activo else "accent")
        self.loras_boton.style().polish(self.loras_boton)
        self.loras_barra.setVisible(activo)

    def alternar_loras(self):
        if self.loras.activa():
            self.loras.cancelar()
            self.loras_boton.setEnabled(False)
            return
        python, main = self.engine.paths()
        missing = loras_faltantes(main)
        if not missing:
            return
        self.context.preferences.setValue("civitai/clave", self.civitai.text().strip())
        self.loras_errores.hide()
        self.loras_boton_estado(True)
        self.loras.iniciar(missing, instalacion.carpeta_models(main), self.civitai.text().strip())
        self.refresh_rail()

    def progreso_loras(self, texto, hecho, total):
        self.loras_check.set("busy", texto)
        self.loras_barra.setRange(0, 1000)
        self.loras_barra.setValue(int(hecho / total * 1000) if total else 0)

    def fin_loras(self, listas, errores):
        self.loras_boton_estado(False)
        self.enter_characters()
        if errores:
            self.loras_errores.setText(f"Se bajaron {listas}. No se pudieron bajar {len(errores)}:\n"
                                       + "\n".join(errores[:6]))
            self.loras_errores.show()
        self.refresh_rail()

    # 5. Red y firewall -------------------------------------------------------------
    def page_network(self):
        widget, layout = self.page("Red y firewall", "Para que el celular llegue a la PC por el Wi‑Fi, la red tiene que "
                                                     "ser privada y el firewall tiene que dejarlo pasar.")
        card = Card(margins=20, spacing=12)
        self.net_address = Check("")
        self.net_profile = Check("Revisando el tipo de red…")
        self.net_firewall = Check("Revisando el firewall…")
        for check in (self.net_address, self.net_profile, self.net_firewall):
            card.add(check)
        self.net_fix = button("Reparar ahora", "check", "accent")
        self.net_fix.clicked.connect(self.fix_network)
        self.net_fix.hide()
        recheck = button("Revisar de nuevo", "refresh", "ghost")
        recheck.clicked.connect(self.connection.diagnose)
        card.add(row(None, recheck, self.net_fix))
        self.net_note = label("Reparar crea dos reglas de entrada (TCP 8870 y UDP 8871) solo para redes privadas. "
                              "Windows te va a pedir permiso de administrador.", "hint", True)
        card.add(self.net_note)
        layout.addWidget(card)
        funnel = Card("Fuera de casa (opcional)", "El celular llega a la PC desde cualquier red, con una dirección HTTPS "
                                                  "propia. No hace falta instalar Tailscale.", icon="open", margins=20, spacing=10)
        self.funnel_status = Check("Consultando estado de Funnel…")
        funnel.add(self.funnel_status)
        self.funnel_url = label("", "code")
        self.funnel_url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        copy = button("Copiar URL", "copy", "ghost")
        copy.clicked.connect(lambda: self.funnel_url.text() and
                             QGuiApplication.clipboard().setText(self.funnel_url.text()))
        funnel.add(row(self.funnel_url, copy, None))
        self.funnel_toggle = button("Activar Funnel HTTPS", "open", "accent")
        self.funnel_toggle.clicked.connect(self.connection.funnel_principal)
        self.funnel_extra = button("", None, "ghost")
        self.funnel_extra.clicked.connect(self.connection.funnel_secundario)
        self.funnel_extra.hide()
        funnel.add(row(self.funnel_toggle, self.funnel_extra, None))
        funnel.add(label("Se entra una sola vez a una cuenta gratis de Tailscale, desde el navegador. La app del celular "
                         "guarda la dirección sola la próxima vez que se conecta, y sigue pidiendo tu código.", "hint", True))
        layout.addWidget(funnel)
        layout.addStretch()
        return widget

    def enter_network(self):
        best = self.connection.best_address()
        self.net_address.set("ok" if best else "error",
                             f"Dirección de esta PC en la red: {best}" if best else
                             "La PC no tiene una red local activa. Conectala al Wi‑Fi o por cable.")
        self.net_profile.set("busy", "Revisando el tipo de red…")
        self.net_firewall.set("busy", "Revisando el firewall…")
        self.net_fix.hide()
        self.connection.diagnose()
        self.connection.refresh_funnel()
        self.connection.guiar_ahora()

    def show_funnel(self, result):
        if not hasattr(self, "funnel_toggle"):
            return
        self.funnel_status.set("busy" if result.get("busy") else "ok" if result.get("enabled") else "off",
                               result.get("message", "Estado de Funnel desconocido."))
        self.funnel_url.setText(result.get("url", ""))
        (text, enabled), extra = self.connection.funnel_botones(result)
        self.funnel_toggle.setText(text)
        self.funnel_toggle.setEnabled(enabled)
        self.funnel_extra.setText(extra)
        self.funnel_extra.setVisible(bool(extra))

    def show_diagnosis(self, result):
        if "error" in result:
            self.net_firewall.set("warn", result["error"])
            self.refresh_rail()
            return
        public = result["publicas"]
        self.net_profile.set("ok" if not public else "warn",
                             "La red está marcada como privada." if not public else
                             "La red " + ", ".join(public) + " es pública: Windows bloquea las conexiones entrantes.")
        self.net_firewall.set("ok" if result["firewall_ok"] else "warn",
                              "El firewall permite la conexión del teléfono." if result["firewall_ok"] else
                              "Faltan las reglas del firewall para Kizuna Image Forge.")
        needs = not result["firewall_ok"] or bool(public)
        self.net_fix.setVisible(needs)
        self.net_fix.setEnabled(True)
        self.refresh_rail()
        if self.pages.currentIndex() == LISTO:
            self.enter_done()

    def fix_network(self):
        self.net_fix.setEnabled(False)
        self.net_firewall.set("busy", "Esperando el permiso de Windows…")
        self.connection.fix((self.connection.last or {}).get("publicas", []))

    def show_fixed(self, ok, message):
        if not ok:
            self.net_firewall.set("error", message or "Windows no aplicó los cambios.")
            self.net_fix.setEnabled(True)

    # 6. Celular --------------------------------------------------------------------
    def page_phone(self):
        widget, layout = self.page("Celular", "La app del celular manda pedidos, entrena personajes y ve la galería. "
                                              "Es opcional: si no la usás, tocá «No uso el celular».")
        card = Card("1 · Instalá la app", icon="phone", margins=20, spacing=10)
        steps = [("a", "Conectá el teléfono al mismo Wi‑Fi que esta PC y abrí Chrome en esta dirección:"),
                 ("b", "Tocá «Descargar» y abrí el archivo. Si Android lo pide, permití instalar apps desde Chrome "
                       "(Android 10 o posterior).")]
        for letter, text in steps:
            badge = label(letter, "badge")
            badge.setFixedWidth(28)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card.add(row(badge, label(text, None, True), spacing=12))
            if letter == "a":
                self.apk_url = label("", "code")
                self.apk_url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                copy = button("Copiar", "copy", "ghost")
                copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.apk_url.text()))
                card.add(row(self.apk_url, copy, None, margins=0))
        self.apk_missing = label("Esta instalación no incluye la APK. Copiala al teléfono a mano.", "error", True)
        card.add(self.apk_missing)
        layout.addWidget(card)
        pair = Card("2 · Vinculala", "En la app tocá «Buscar PC en el Wi‑Fi» y escribí este código.", icon="check",
                    margins=20, spacing=12)
        self.code = label(self.connection.code, "code")
        self.code.setStyleSheet("font-size: 28pt; letter-spacing: 8px; padding: 12px 24px;")
        self.code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pair.add(row(None, self.code, None))
        self.pair_address = label("", "muted")
        self.pair_address.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pair.add(self.pair_address)
        self.pair_check = Check("Esperando que el teléfono se conecte…")
        pair.add(self.pair_check)
        pair.add(label("La app guarda el código y se reconecta sola, aunque reinicies la PC. Si el teléfono no "
                       "encuentra la PC, revisá el paso Red y firewall.", "faint", True))
        layout.addWidget(pair)
        layout.addStretch()
        self.pulse = QTimer(self, interval=600)
        self.pulse.timeout.connect(self.blink)
        self.blink_on = False
        return widget

    def enter_phone(self):
        best = self.connection.best_address()
        self.apk_url.setText(f"http://{best}:{red.HTTP_PORT}" if best else "La PC no tiene red local: conectala al Wi‑Fi.")
        self.apk_missing.setVisible(not (self.context.apk and Path(self.context.apk).is_file()))
        self.code.setText(self.connection.code)
        self.pair_address.setText(f"Si la búsqueda no encuentra la PC, escribí la dirección {best}" if best else "")
        self.update_pairing(None)
        if self.paired:
            self.phone_connected(self.paired)
        else:
            self.pulse.start()

    def blink(self):
        if self.paired or self.pages.currentIndex() != CELULAR:
            self.pulse.stop()
            if self.paired:
                return
        self.blink_on = not self.blink_on
        self.pair_check.set("busy" if self.blink_on else "off")

    def show_code(self, code):
        self.code.setText(code)

    def update_pairing(self, state):
        if not self.paired:
            phones = self.connection.connected()
            if phones:
                self.phone_connected(phones[0]["ip"])

    def phone_connected(self, ip):
        self.paired = ip
        self.pulse.stop()
        self.pair_check.set("ok", f"¡Listo! El teléfono {ip} se conectó a la PC.")
        self.refresh_rail()

    # 7. Listo / Resumen ------------------------------------------------------------
    def page_done(self):
        widget, layout = self.page("Todo listo" if self.primera else "Resumen de la configuración",
                                   "Así quedó cada parte. Lo que esté en amarillo o rojo se arregla con su botón."
                                   if self.primera else "Tocá «Cambiar» en lo que quieras revisar o ajustar.")
        card = Card(margins=22, spacing=10)
        self.done_rows = {}
        for step in (MOTOR, MODELOS, PERSONAJES, RED, CELULAR):
            check = Check("")
            go = button("Cambiar", None, "ghost")
            go.setMinimumWidth(110)
            go.clicked.connect(lambda _=False, step=step: self.go(step))
            card.add(row(check, go, grow=0))
            self.done_rows[step] = (check, go)
        self.done_gallery = Check("")
        card.add(self.done_gallery)
        self.done_bridge = Check("")
        card.add(self.done_bridge)
        layout.addWidget(card)
        layout.addWidget(label("Más opciones (limpieza, actualizaciones, inicio con Windows) en Ajustes.", "faint", True))
        layout.addStretch()
        return widget

    def enter_done(self):
        from windows import rutas
        from windows.ajustes import ensure_bridge_start
        if not getattr(sys, "frozen", False) or rutas.portable():
            self.done_bridge.set("off", "El puente móvil arranca con Windows solo en la versión instalada.")
        elif not self.context.preferences.value("segundo_plano/activo", True, type=bool):
            self.done_bridge.set("off", "Servicios en segundo plano: desactivados. El puente móvil se cierra con el "
                                        "programa. Se activan en Ajustes.")
        elif ensure_bridge_start(self.context.preferences):
            self.done_bridge.set("ok", "Servicios en segundo plano: el puente móvil arranca al encender la PC, "
                                       "aunque nadie inicie sesión en Windows.")
        else:
            self.done_bridge.set("warn", "No se pudo crear el inicio del puente móvil con Windows. Se reintenta cada vez "
                                         "que se abre el programa.")
        states = self.states()
        for step, (check, go) in self.done_rows.items():
            state, text = states[step]
            check.set(state, text)
            go.setText("Arreglar" if state in ("error", "warn") else "Ver" if state == "busy" else "Cambiar")
            go.setObjectName("accent" if state == "error" else "ghost")
            go.style().polish(go)
        folder = self.context.gallery.folder
        self.done_gallery.set("ok" if Path(folder).is_dir() else "warn", f"Las imágenes se guardan en {folder}")
        if not self.connection.last:
            self.connection.diagnose()
