import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QVBoxLayout, QWidget)

from puente.perfiles import PROFILES, lora_family
from windows.disposicion import Paneles
from windows.deteccion import find_installs, install_from, models_folder
from windows.express import ExpressDialog
from windows.modelos import ModelEditor, model_title
from windows.ui import Card, Dot, Page, button, field, label, page_header, row, scroll

MOTOR_TEXT = {
    "apagado": ("off", "Apagado", "ComfyUI no está en ejecución."),
    "iniciando": ("busy", "Iniciando…", "ComfyUI está cargando. La primera vez puede tardar un minuto."),
    "administrado": ("ok", "Activo", "Kizuna Image Forge inició ComfyUI y lo apaga al salir."),
    "externo": ("ok", "Activo · externo", "Hay un ComfyUI abierto por fuera en el puerto 8188."),
    "fallo": ("error", "Se detuvo", "ComfyUI terminó con un error. Revisá el registro."),
    "desconocido": ("off", "Consultando…", "Esperando al puente local."),
}


class Engine(QObject):
    """Inicia y apaga ComfyUI con las rutas guardadas."""
    message = Signal(str)
    paths_changed = Signal()
    search_done = Signal(list)
    auto_changed = Signal(bool)

    def __init__(self, studio, preferences, log_path):
        super().__init__()
        self.studio = studio
        self.preferences = preferences
        self.log_path = log_path
        self.pending = False
        self.searching = False
        self.search_done.connect(lambda _: setattr(self, "searching", False))

    def paths(self):
        return (self.preferences.value("motor/python", "", type=str),
                self.preferences.value("motor/main", "", type=str))

    def set_paths(self, python, main):
        self.preferences.setValue("motor/python", python)
        self.preferences.setValue("motor/main", main)
        self.preferences.sync()
        self.paths_changed.emit()

    def configured(self):
        python, main = self.paths()
        return bool(python and main and Path(python).is_file() and Path(main).is_file())

    esta_vez_no = False   # se abrió desde el celular con «Solo el programa · motor apagado»

    def arranca_solo(self):
        """Si al abrir el programa hay que encender el motor."""
        return self.auto_start() and not self.esta_vez_no

    def auto_start(self):
        return self.preferences.value("motor/auto", True, type=bool)

    def remember(self, on):
        """Lo usan las tres casillas (Ajustes, Motor y el asistente), así quedan iguales. Iniciar o Apagar a mano también marca o desmarca «Iniciar ComfyUI al abrir»: el próximo inicio
        respeta lo que quedó (desmarcada, el programa abre con el motor apagado)."""
        if self.auto_start() != on:
            self.preferences.setValue("motor/auto", on)
            self.preferences.sync()
            self.auto_changed.emit(on)

    def start(self, done=None, remember=True):
        python, main = self.paths()
        if not self.configured():
            self.message.emit("Elegí el Python y el main.py de ComfyUI, o tocá Buscar instalaciones.")
            if done:
                done(False)
            return
        self.pending = True
        if remember:
            self.remember(True)

        def finished(ok, data):
            self.pending = False
            self.message.emit("" if ok else data.get("error", "No se pudo iniciar ComfyUI."))
            if done:
                done(ok)

        self.studio.motor_action("iniciar", {"python": python, "main": main}, finished)

    def stop(self, remember=True):
        self.pending = True
        if remember:
            self.remember(False)

        def finished(ok, data):
            self.pending = False
            self.message.emit("" if ok else data.get("error", "No se pudo apagar ComfyUI."))

        self.studio.motor_action("apagar", {}, finished)

    def search(self):
        if self.searching:
            return
        self.searching = True
        threading.Thread(target=lambda: self.search_done.emit(find_installs()), daemon=True).start()


class MotorPage(Page):
    def __init__(self, studio, engine, model_settings):
        super().__init__()
        self.studio = studio
        self.engine = engine
        self.model_settings = model_settings
        self.layout_.addLayout(page_header("Motor y modelos",
                                           "ComfyUI y su registro. La configuración de cada modelo está en Ajustes → Motores y modelos."))
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(14)
        layout.addWidget(self.build_engine())
        self.models_card = self.build_models()     # se muestra en Ajustes → Motores y modelos
        layout.addWidget(self.build_log())
        layout.addStretch()
        self.layout_.addWidget(scroll(content), 1)
        studio.motor_changed.connect(self.show_motor)
        studio.models_changed.connect(self.show_models)
        studio.loras_changed.connect(self.show_loras)
        engine.message.connect(self.show_message)
        engine.search_done.connect(self.show_found)
        engine.paths_changed.connect(self.load_paths)
        model_settings.changed.connect(lambda _: self.show_models(self.studio.models))
        self.log_timer = QTimer(self, interval=2000)
        self.log_timer.timeout.connect(self.read_log)
        self.show_motor(studio.motor)
        self.show_models([])

    def build_engine(self):
        card = Card("Motor ComfyUI", icon="motor")
        self.dot = Dot(12)
        self.status = label("", "h2")
        self.status_detail = label("", "muted", True)
        self.start_button = button("Iniciar", "play", "accent")
        self.stop_button = button("Apagar", "power")
        self.start_button.clicked.connect(lambda: self.engine.start())
        self.stop_button.clicked.connect(self.engine.stop)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(self.status)
        text.addWidget(self.status_detail)
        card.add(row(self.dot, text, self.stop_button, self.start_button, grow=1))
        self.message = label("", "error", True)
        self.message.hide()
        card.add(self.message)
        self.python = QLineEdit(placeholderText="…\\python_embeded\\python.exe")
        self.main = QLineEdit(placeholderText="…\\ComfyUI\\main.py")
        for widget, caption, filter_ in ((self.python, "Python de ComfyUI", "Python (python.exe pythonw.exe)"),
                                         (self.main, "main.py de ComfyUI", "ComfyUI (main.py)")):
            pick = button("Elegir…")
            pick.clicked.connect(lambda _=False, w=widget, c=caption, f=filter_: self.choose(w, c, f))
            widget.editingFinished.connect(self.save_paths)
            card.add(field(caption, row(widget, pick)))
        self.found = QComboBox()
        self.found.hide()
        self.found.activated.connect(self.use_found)
        self.search_button = button("Buscar instalaciones", "search")
        self.search_button.clicked.connect(self.search)
        self.search_status = label("", "faint")
        self.auto = QCheckBox("Iniciar ComfyUI al abrir Kizuna Image Forge")
        self.auto.setChecked(self.engine.auto_start())
        self.auto.toggled.connect(self.engine.remember)
        self.engine.auto_changed.connect(self.auto.setChecked)
        open_log = button("Abrir registro", "open", "ghost")
        open_log.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.engine.log_path))))
        card.add(row(self.search_button, self.found, self.search_status, None))
        card.add(row(self.auto, None, open_log))
        self.load_paths()
        return card

    def build_models(self):
        card = Card("Modelos instalados", "Negativo, etiquetas de calidad, pasos, CFG, sampler y scheduler de cada modelo. "
                    "Arranca con su perfil óptimo; ajustalo y guardalo.", icon="motor")
        self.reload_button = button("Recargar", "refresh", "ghost")
        self.reload_button.clicked.connect(self.studio.load_catalog)
        self.models_folder = button("Carpeta de modelos", "folder", "ghost")
        self.models_folder.clicked.connect(self.open_models_folder)
        downloads = button("Buscar y descargar", "download", "ghost", "Modelos y LoRA de Civitai, Hugging Face y LoRA AI")
        downloads.clicked.connect(self.open_downloads)
        card.header.addWidget(downloads)
        card.header.addWidget(self.models_folder)
        card.header.addWidget(self.reload_button)
        body = Paneles("motor", [300, 700])
        self.model_list = QListWidget()
        self.model_list.setFixedWidth(300)
        self.model_list.setMinimumHeight(300)
        self.model_list.currentItemChanged.connect(self.select_model)
        body.addWidget(self.model_list)
        self.editor = ModelEditor(self.model_settings)
        body.addWidget(self.editor, 1)
        card.add(body, 1)
        self.models_empty = label("", "hint", True)
        card.add(self.models_empty)
        self.lora_summary = label("", "muted", True)
        card.add(self.lora_summary)
        return card

    def build_log(self):
        card = Card("Registro de ComfyUI", icon="info")
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setFixedHeight(170)
        self.log.setStyleSheet('font-family: "Cascadia Mono", Consolas; font-size: 8.5pt; color: #b8b8cc;')
        card.add(self.log)
        return card

    # Motor -------------------------------------------------------------------------
    def show_motor(self, motor):
        state, title, detail = MOTOR_TEXT.get(motor, MOTOR_TEXT["desconocido"])
        self.dot.set_state(state)
        self.status.setText(title)
        self.status_detail.setText(detail)
        self.start_button.setEnabled(motor in ("apagado", "fallo"))
        self.stop_button.setEnabled(motor in ("iniciando", "administrado"))

    def show_message(self, text):
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def load_paths(self):
        python, main = self.engine.paths()
        self.python.setText(python)
        self.main.setText(main)

    def save_paths(self):
        self.engine.set_paths(self.python.text().strip().strip('"'), self.main.text().strip().strip('"'))

    def choose(self, widget, caption, file_filter):
        path, _ = QFileDialog.getOpenFileName(self, caption, widget.text(), file_filter)
        if path:
            widget.setText(str(Path(path)))
            if widget is self.main and not self.python.text().strip():
                found = install_from(Path(path).parent)
                if found:
                    self.python.setText(found[0])
            self.save_paths()

    def search(self):
        self.search_button.setEnabled(False)
        self.search_status.setText("Buscando en las unidades… puede tardar hasta un minuto.")
        self.engine.search()

    def show_found(self, installs):
        self.search_button.setEnabled(True)
        self.found.clear()
        if not installs:
            self.found.hide()
            self.search_status.setText("No se encontró ComfyUI. Elegí las rutas a mano.")
            return
        for python, main in installs:
            self.found.addItem(str(Path(main).parent.parent), (python, main))
        self.found.show()
        self.search_status.setText(f"{len(installs)} instalación{'es' if len(installs) != 1 else ''} encontrada{'s' if len(installs) != 1 else ''}")
        if not self.engine.configured():
            self.use_found(0)

    def use_found(self, index):
        python, main = self.found.itemData(index)
        self.engine.set_paths(python, main)

    def open_models_folder(self):
        folder = models_folder(self.engine.paths()[1])
        if folder and folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def open_downloads(self):
        ExpressDialog(self, self.engine.preferences, lambda: models_folder(self.engine.paths()[1]), mode="modelos",
                      on_installed=self.studio.load_catalog).exec()

    # Modelos -----------------------------------------------------------------------
    def show_models(self, models):
        selected = self.editor.model["nombre"] if self.editor.model else None
        self.model_list.blockSignals(True)
        self.model_list.clear()
        current = None
        for model in models:
            profile = PROFILES[model["perfil"]]["nombre"]
            state = "configurado" if self.model_settings.is_custom(model) else "recomendado"
            item = QListWidgetItem(f"{model_title(model)}\n{profile} · {state}")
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
        online = self.studio.online
        self.models_empty.setText("Iniciá el motor para ver los modelos instalados." if not online else
                                  "ComfyUI no tiene modelos de Anima." if not models else "")
        self.models_empty.setVisible(not models)
        self.model_list.setVisible(bool(models))
        self.editor.setVisible(bool(models))
        self.reload_button.setEnabled(online)

    def select_model(self, item, _=None):
        self.editor.load(item.data(Qt.ItemDataRole.UserRole) if item else None)

    def show_loras(self, loras):
        if not loras:
            self.lora_summary.setText("")
            return
        anima = sum(lora_family(name) == "anima" for name in loras)
        sdxl = sum(lora_family(name) == "checkpoint" for name in loras)
        self.lora_summary.setText(f"LoRA instaladas: {len(loras)} · {anima} para Anima · {len(loras) - anima - sdxl} "
                                  "sin familia en el nombre" + (f" · {sdxl} de SDXL, que no se usan." if sdxl else "."))

    # Registro ----------------------------------------------------------------------
    def read_log(self):
        try:
            with open(self.engine.log_path, "rb") as file:
                file.seek(0, 2)
                size = file.tell()
                file.seek(max(0, size - 6000))
                text = file.read().decode("utf-8", "replace")
        except OSError:
            text = "Todavía no hay registro. Aparece cuando Kizuna Image Forge inicia ComfyUI."
        import re
        text = re.sub(r"\x1b\[[0-9;]*m", "", text)
        lines = text.splitlines()[-40:]
        if self.log.toPlainText() != "\n".join(lines):
            self.log.setPlainText("\n".join(lines))
            self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def showEvent(self, event):
        super().showEvent(event)
        self.read_log()
        self.log_timer.start()

    def hideEvent(self, event):
        self.log_timer.stop()
        super().hideEvent(event)
