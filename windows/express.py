"""Personaje express: busca LoRA en Civitai, Hugging Face y LoRA AI, elige retrato y arma la ficha.

También sirve para buscar y descargar modelos (checkpoints) y LoRA sueltas desde Motor y modelos.
Todo texto que viene de las fuentes se muestra como texto plano.
"""
import threading

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QLineEdit, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QProgressBar, QSplitter, QVBoxLayout, QWidget)

from puente import express
from windows.disposicion import Paneles
from windows.sugerencias import NameSuggestions
from windows.ui import ICONS, button, field, glyph_icon, label, row

FAMILIES = [("Todas las familias", ""), ("Anima", "anima"), ("WAI / Illustrious", "checkpoint")]
FAMILY_NAMES = {"anima": "Anima", "checkpoint": "WAI / Illustrious", "": "Sin datos"}
THUMB = 118
RESULT_ICON = 56


def plain(widget):
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


def size_text(size):
    if not size:
        return "tamaño desconocido"
    return f"{size / 1_073_741_824:.1f} GB" if size >= 1_073_741_824 else f"{size / 1_048_576:.0f} MB"


class ExpressDialog(QDialog):
    found = Signal(int, list, dict)
    image_ready = Signal(int, int, bytes)
    result_icon = Signal(int, int, bytes)
    progress = Signal(int, int)
    downloaded = Signal(object, str)

    def __init__(self, parent, preferences, models_dir, mode="personaje", on_installed=None, query=""):
        super().__init__(parent)
        self.preferences = preferences
        self.models_dir = models_dir
        self.mode = mode
        self.on_installed = on_installed
        self.results = []
        self.result = None
        self.sequence = 0
        self.image_sequence = 0
        self.cancel = threading.Event()
        self.busy = False
        self.portrait_bytes = b""
        self.entry = None
        self.after_download = None
        personaje = mode == "personaje"
        self.setWindowTitle("Personaje express" if personaje else "Buscar y descargar modelos y LoRA")
        self.resize(1120, 760)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Personaje express" if personaje else "Modelos y LoRA", "h1"))
        layout.addWidget(label("Buscá el personaje, elegí una LoRA y un retrato: la ficha se completa sola y la LoRA se "
                               "descarga en ComfyUI." if personaje else
                               "Buscá checkpoints y LoRA compatibles con Anima o WAI / Illustrious y descargalos en "
                               "la carpeta de modelos de ComfyUI. Se verifica el SHA-256 de cada archivo.", "muted", True))

        self.query = QLineEdit(query, placeholderText="Nombre del personaje o del modelo (ej. udagawa ako)")
        self.query.returnPressed.connect(self.search)
        if personaje:
            self.suggestions = NameSuggestions(self.query)
            self.suggestions.chosen.connect(lambda _name: self.search())
        self.kind = QComboBox()
        self.kind.addItem("LoRA", "LORA")
        self.kind.addItem("Checkpoint", "Checkpoint")
        self.kind.setVisible(not personaje)
        self.family = QComboBox()
        for text, value in FAMILIES:
            self.family.addItem(text, value)
        saved = preferences.value("express/familia", "", type=str)
        self.family.setCurrentIndex(max(0, self.family.findData(saved)))
        self.search_button = button("Buscar", "search", "accent")
        self.search_button.clicked.connect(self.search)
        layout.addLayout(row(self.query, self.kind, self.family, self.search_button, grow=0))

        self.sources = {}
        for key in ("civitai", "huggingface", "loraai"):
            box = QCheckBox(express.SOURCES[key])
            box.setChecked(preferences.value(f"express/{key}", True, type=bool))
            box.toggled.connect(lambda checked, key=key: self.preferences.setValue(f"express/{key}", checked))
            self.sources[key] = box
        tensor = button("Tensor.Art", "open", "ghost", "Tensor.Art no tiene API pública: abre la búsqueda en el navegador")
        tensor.clicked.connect(lambda: self.open_site("tensorart"))
        self.key_note = plain(label("", "faint"))
        layout.addLayout(row(label("Buscar en", "caps"), *self.sources.values(), tensor, None, self.key_note))

        splitter = Paneles("express", [420, 680])
        self.list = QListWidget()
        self.list.setMinimumWidth(380)
        self.list.setWordWrap(True)
        self.list.setIconSize(QSize(RESULT_ICON, RESULT_ICON))
        self.list.currentRowChanged.connect(self.select)
        splitter.addWidget(self.list)
        detail = QWidget()
        side = QVBoxLayout(detail)
        side.setContentsMargins(12, 0, 0, 0)
        side.setSpacing(8)
        self.title = plain(label("Buscá para ver resultados.", "h2", True))
        self.info = plain(label("", "muted", True))
        self.activation = QPlainTextEdit(readOnly=True)
        self.activation.setFixedHeight(96)
        side.addWidget(self.title)
        side.addWidget(self.info)
        side.addLayout(field("Palabras de activación", self.activation))
        self.images = QListWidget()
        self.images.setViewMode(QListWidget.ViewMode.IconMode)
        self.images.setIconSize(QSize(THUMB, THUMB))
        self.images.setGridSize(QSize(THUMB + 14, THUMB + 14))
        self.images.setMovement(QListWidget.Movement.Static)
        self.images.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.images.currentItemChanged.connect(self.pick_image)
        pick_file = button("Elegir archivo…", "folder", "ghost")
        pick_file.clicked.connect(self.pick_file)
        self.portrait_note = plain(label("", "faint"))
        portrait = QVBoxLayout()
        portrait.setSpacing(6)
        portrait.addWidget(self.images, 1)
        portrait.addLayout(row(self.portrait_note, None, pick_file))
        portrait_box = QWidget(self)
        portrait_box.setLayout(portrait)
        self.portrait_box = portrait_box
        portrait_box.setVisible(personaje)
        if personaje:
            side.addLayout(field("Retrato", portrait_box), 1)
        else:
            side.addStretch()
        splitter.addWidget(detail, 1)
        layout.addWidget(splitter, 1)

        self.bar = QProgressBar()
        self.bar.setTextVisible(True)
        self.bar.hide()
        self.status = plain(label("", "muted", True))
        layout.addWidget(self.bar)
        self.page_button = button("Abrir página", "open", "ghost")
        self.page_button.clicked.connect(lambda: self.result and QDesktopServices.openUrl(QUrl(self.result["pagina"])))
        self.download_button = button("Descargar", "download")
        self.download_button.clicked.connect(lambda: self.download())
        self.create_button = button("Crear ficha", "spark", "accent")
        self.create_button.clicked.connect(self.create)
        self.create_button.setVisible(personaje)
        close = button("Cerrar", None, "ghost")
        close.clicked.connect(self.reject)
        layout.addLayout(row(self.status, None, self.page_button, close, self.download_button, self.create_button, grow=0))

        self.found.connect(self.show_results)
        self.image_ready.connect(self.add_image)
        self.result_icon.connect(self.set_result_icon)
        self.progress.connect(self.show_progress)
        self.downloaded.connect(self.download_done)
        self.update_buttons()
        self.key_note.setText("" if self.key() else "Sin clave de Civitai: algunas descargas la piden (Ajustes).")
        if query:
            self.search()

    # Datos -------------------------------------------------------------------------
    def key(self):
        return self.preferences.value("civitai/clave", "", type=str).strip()

    def folder(self):
        folder = self.models_dir() if callable(self.models_dir) else self.models_dir
        return folder if folder and folder.is_dir() else None

    def installed(self, result):
        folder = self.folder()
        try:
            return express.installed(result, folder) if folder else None
        except express.ExpressError:
            return None

    def open_site(self, source):
        QDesktopServices.openUrl(QUrl(express.search_page(source, self.query.text())))

    # Búsqueda ------------------------------------------------------------------------
    def search(self):
        query = self.query.text().strip()
        sources = [key for key, box in self.sources.items() if box.isChecked()]
        if not sources:
            self.status.setText("Elegí al menos una fuente.")
            return
        if self.mode == "personaje" and not query:
            self.status.setText("Escribí el nombre del personaje.")
            return
        self.preferences.setValue("express/familia", self.family.currentData())
        self.sequence += 1
        sequence, kind, family, key = self.sequence, self.kind.currentData(), self.family.currentData(), self.key()
        self.list.clear()
        self.results = []
        self.select(-1)
        self.status.setText("Buscando…")
        self.search_button.setEnabled(False)

        def work():
            try:
                results, errors = express.search(query, sources, kind, family, key)
            except express.ExpressError as error:
                results, errors = [], {"": str(error)}
            self.found.emit(sequence, results, errors)

        threading.Thread(target=work, daemon=True).start()

    def show_results(self, sequence, results, errors):
        if sequence != self.sequence:
            return
        self.search_button.setEnabled(True)
        self.results = results
        for result in results:
            mark = "✓ Instalada · " if self.installed(result) else ""
            downloads = f" · {result['descargas']:,} descargas".replace(",", ".") if result.get("descargas") else ""
            star = "★ Recomendada · " if result.get("recomendada") else ""
            item = QListWidgetItem(f"{star}{result['nombre']}\n{mark}{FAMILY_NAMES[result['familia']]} ({result['base']}) · "
                                   f"{express.SOURCES[result['fuente']]} · {size_text(result['tamano'])}{downloads}")
            item.setSizeHint(QSize(0, RESULT_ICON + 10))
            item.setIcon(glyph_icon(ICONS["image"], "#6b6b80", RESULT_ICON))
            self.list.addItem(item)
        self.load_result_icons(sequence, results)
        problems = [f"{express.SOURCES.get(source, 'Búsqueda')}: {text}" for source, text in errors.items()]
        if results:
            self.status.setText(f"{len(results)} resultados." + (" " + " ".join(problems) if problems else ""))
            self.list.setCurrentRow(0)
        else:
            self.status.setText(" ".join(problems) or "Sin resultados compatibles. Probá con otro nombre o con Tensor.Art.")

    def load_result_icons(self, sequence, results):
        """Miniatura del retrato al lado de cada LoRA (la primera vista previa disponible)."""
        urls = [(index, result["imagenes"][0]) for index, result in enumerate(results[:40]) if result["imagenes"]]

        def work():
            for index, url in urls:
                if sequence != self.sequence:
                    return
                try:
                    self.result_icon.emit(sequence, index, express.image(url, 128))
                except express.ExpressError:
                    continue

        if urls:
            threading.Thread(target=work, daemon=True).start()

    def set_result_icon(self, sequence, index, data):
        if sequence != self.sequence or index >= self.list.count():
            return
        image = QImage.fromData(data)
        if image.isNull():
            return
        side = min(image.width(), image.height())
        square = image.copy((image.width() - side) // 2, 0, side, side)  # recorte cuadrado desde arriba: la cara
        self.list.item(index).setIcon(QIcon(QPixmap.fromImage(square.scaled(
            RESULT_ICON * 2, RESULT_ICON * 2, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))))

    def select(self, index):
        self.result = self.results[index] if 0 <= index < len(self.results) else None
        self.images.clear()
        self.portrait_bytes = b""
        self.portrait_note.setText("")
        if self.result is None:
            self.title.setText("Buscá para ver resultados." if not self.results else "")
            self.info.setText("")
            self.activation.clear()
            self.update_buttons()
            return
        result = self.result
        self.title.setText(result["nombre"])
        place = self.installed(result)
        lines = [f"{express.SOURCES[result['fuente']]} · {result['base']} · versión {result['version'] or '—'}"
                 + (f" · autor {result['autor']}" if result["autor"] else ""),
                 f"Archivo {result['archivo']} · {size_text(result['tamano'])}"
                 + (" · ya instalado" if place else "")]
        if result.get("recomendada"):
            lines.insert(0, "★ Recomendada: la versión más fiel del personaje"
                         + (f" ({result['motivo']})" if result.get("motivo") else "") + ".")
        self.info.setText("\n".join(lines))
        self.activation.setPlainText("\n".join(result["activacion"]) or "La fuente no publica palabras de activación.")
        self.update_buttons()
        if self.mode != "personaje":
            return
        urls = result["imagenes"][:8]
        self.portrait_note.setText("Cargando vistas previas…" if urls else "Sin vistas previas: elegí un archivo.")
        self.image_sequence += 1
        sequence = self.image_sequence

        def work():
            for position, url in enumerate(urls):
                if sequence != self.image_sequence:
                    return
                try:
                    self.image_ready.emit(sequence, position, express.image(url, 640))
                except express.ExpressError:
                    continue

        threading.Thread(target=work, daemon=True).start()

    def add_image(self, sequence, position, data):
        if sequence != self.image_sequence:
            return
        image = QImage.fromData(data)
        if image.isNull():
            return
        thumb = image.scaled(THUMB * 2, THUMB * 2, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        item = QListWidgetItem(QIcon(QPixmap.fromImage(thumb)), "")
        item.setData(Qt.ItemDataRole.UserRole, data)
        self.images.addItem(item)
        if self.images.count() == 1:
            self.images.setCurrentItem(item)

    def pick_image(self, item, _previous=None):
        if item is None:
            return
        self.portrait_bytes = bytes(item.data(Qt.ItemDataRole.UserRole) or b"")
        self.portrait_note.setText("Retrato elegido de la vista previa." if self.portrait_bytes else "")

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Retrato", "", "Imágenes (*.png *.jpg *.jpeg *.webp)")
        if path:
            image = QImage(path)
            if image.isNull():
                self.portrait_note.setText("No se pudo leer esa imagen.")
                return
            with open(path, "rb") as file:
                self.portrait_bytes = file.read()
            self.images.clearSelection()
            self.portrait_note.setText(f"Retrato elegido: {path.rsplit('/', 1)[-1]}")

    # Descarga y ficha ----------------------------------------------------------------
    def update_buttons(self):
        has = self.result is not None and not self.busy
        self.page_button.setEnabled(self.result is not None)
        self.download_button.setEnabled(has and not self.installed(self.result))
        self.create_button.setEnabled(has and self.result["tipo"] == "LORA")
        self.search_button.setEnabled(not self.busy)

    def download(self, then=None):
        result = self.result
        if result is None or self.busy:
            return
        folder = self.folder()
        if folder is None:
            self.status.setText("No se encontró la carpeta models de ComfyUI. Configurá el motor en Motor y modelos.")
            return
        self.busy = True
        self.after_download = then
        self.cancel.clear()
        self.bar.setRange(0, 0)
        self.bar.show()
        self.status.setText(f"Descargando {result['archivo']}…")
        self.update_buttons()
        key = self.key()

        def work():
            try:
                path = express.download(result, folder, key, progress=lambda done, total: self.progress.emit(done, total),
                                        cancel=self.cancel)
                self.downloaded.emit(path, "")
            except express.ExpressError as error:
                self.downloaded.emit(None, str(error))

        threading.Thread(target=work, daemon=True).start()

    def show_progress(self, done, total):
        if total:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(done * 1000 / total))
            self.bar.setFormat(f"{size_text(done)} de {size_text(total)}")
        else:
            self.bar.setFormat(size_text(done))

    def download_done(self, path, error):
        self.busy = False
        self.bar.hide()
        then, self.after_download = self.after_download, None
        if error:
            self.status.setText(error)
        else:
            self.status.setText(f"Instalado en {path.parent.name}: {path.name}")
            if self.on_installed:
                self.on_installed()
            row_index = self.list.currentRow()
            if row_index >= 0:
                item = self.list.item(row_index)
                if "✓ Instalada" not in item.text():
                    name, rest = item.text().split("\n", 1)
                    item.setText(f"{name}\n✓ Instalada · {rest}")
        self.update_buttons()
        if then and not error:
            then()

    def create(self):
        if self.result is None or self.busy:
            return
        if not self.installed(self.result):
            self.download(then=self.finish)
            return
        self.finish()

    def finish(self):
        try:
            self.entry = express.draft(self.result, query=self.query.text())
        except express.ExpressError as error:
            self.status.setText(str(error))
            return
        self.accept()

    def reject(self):
        self.cancel.set()
        self.sequence += 1
        self.image_sequence += 1
        super().reject()

    def closeEvent(self, event):
        self.cancel.set()
        self.sequence += 1
        self.image_sequence += 1
        super().closeEvent(event)
