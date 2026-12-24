import hashlib
import json
import textwrap
import random
from pathlib import Path

from PySide6.QtCore import QEvent, QItemSelectionModel, QRectF, QSize, Qt, QTimer, Signal
from windows.disposicion import instalar_filtro
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QToolButton, QVBoxLayout,
                               QWidget)

from puente.escena import (CUSTOM_KEY, CUSTOM_OUTFIT, ICONS as SCENE_ICONS, LOCKED_OPTIONS, NAME_LIMIT, RANDOM_ANY,
                           SCENE_OPTIONS, TEXT_LIMIT, delete_option, option_kind, refresh_custom, restore_options,
                           save_option, scene_prompt)
from puente.proporciones import resumen
from puente import danbooru, para_illustrious
from puente.biblioteca import Library, LibraryError, is_new, normalize
from windows.disposicion import Paneles
from windows.express import ExpressDialog
from windows.importar import import_old_library, import_portraits, save_portrait
from windows.loras import NAMES, family_of
from windows.retratos import CreadorRetratos
from windows.sugerencias import NameSuggestions
from windows.tema import CARD_2, FAINT
from windows.ui import (Card, ImageView, Page, button, divider, field, label, page_header, row, scroll)

TILE = 150


def portrait_tile(path, size=TILE, badge=False, name="", new=False, color=None):
    """Retrato cuadrado con esquinas redondeadas, marca ◆ si la ficha tiene LoRA y «Nuevo» los primeros días.
    Con color, el retrato va con el marco de neón de los retratos del entrenador (puente/marco_retrato.py)."""
    scale = 2
    full = size * scale
    pixmap = QPixmap(full, full)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, full, full), 14 * scale, 14 * scale)
    painter.setClipPath(clip)
    image = QImage()
    if path and color:
        from puente.marco_retrato import retrato_catalogo
        image = QImage.fromData(retrato_catalogo(path, color, full))
        if not image.isNull():
            painter.setClipping(False)
    if image.isNull() and path:
        image = QImage(str(path))
    if image.isNull():
        painter.fillRect(0, 0, full, full, QColor(CARD_2))
        painter.setPen(QColor(FAINT))
        font = QFont()
        font.setPixelSize(int(full * 0.36))
        font.setBold(True)
        painter.setFont(font)
        initials = "".join(part[0] for part in name.split()[:2]).upper() or "?"
        painter.drawText(QRectF(0, 0, full, full), Qt.AlignmentFlag.AlignCenter, initials)
    else:
        side = min(image.width(), image.height())
        source = QRectF((image.width() - side) / 2, 0 if image.height() > image.width() else (image.height() - side) / 2,
                        side, side)
        painter.drawImage(QRectF(0, 0, full, full), image, source)
    if badge:
        box = QRectF(full - 34 * scale - (8 * scale if color else 0), 8 * scale + (8 * scale if color else 0),
                     26 * scale, 26 * scale)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(20, 20, 30, 200))
        painter.drawRoundedRect(box, 7 * scale, 7 * scale)
        painter.setPen(QColor("white"))
        font = QFont()
        font.setPixelSize(13 * scale)
        painter.setFont(font)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "◆")
    if new:
        font = QFont()
        font.setPixelSize(11 * scale)
        font.setBold(True)
        painter.setFont(font)
        width = painter.fontMetrics().horizontalAdvance("NUEVO") + 14 * scale
        box = QRectF(8 * scale + (8 * scale if color else 0), 8 * scale + (8 * scale if color else 0), width, 20 * scale)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(236, 72, 153, 235))
        painter.drawRoundedRect(box, 10 * scale, 10 * scale)
        painter.setPen(QColor("white"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "NUEVO")
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap


class LoraEditor(QWidget):
    """Lista editable de LoRA con fuerza. familias: las que ofrece y muestra (todas si no se dice)."""

    def __init__(self, available_loras, folder, familias=None):
        super().__init__()
        self.familias = familias
        self.available = [name for name in available_loras if self.muestra(name, folder)]
        self.folder = folder
        self.rows = []
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.setSpacing(6)
        self.add_button = button("Agregar LoRA", "add", "ghost")
        self.add_button.clicked.connect(lambda: self.add_row())
        self.layout_.addWidget(self.add_button, 0, Qt.AlignmentFlag.AlignLeft)

    def muestra(self, name, folder=None):
        return self.familias is None or family_of(folder or self.folder, name) in self.familias

    def add_row(self, name="", strength=0.8):
        combo = QComboBox()
        combo.setEditable(True)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(12)
        names = list(self.available)
        if name and name not in names:
            names.insert(0, name)
        for item in names:
            family = family_of(self.folder, item)
            combo.addItem(f"{Path(item).stem}  ·  {NAMES[family]}" if family else Path(item).stem, item)
        index = combo.findData(name)
        combo.setCurrentIndex(index if index >= 0 else -1)
        if index < 0 and name:
            combo.setEditText(name)
        spin = QDoubleSpinBox(minimum=-3, maximum=3, singleStep=0.05, decimals=2, value=strength)
        spin.setFixedWidth(80)
        remove = button("", "delete", "ghost", "Quitar")
        widget = QWidget()
        widget.setLayout(row(combo, spin, remove, grow=0))
        self.layout_.insertWidget(self.layout_.count() - 1, widget)
        entry = (widget, combo, spin)
        self.rows.append(entry)
        remove.clicked.connect(lambda: self.remove_row(entry))

    def remove_row(self, entry):
        self.rows.remove(entry)
        entry[0].deleteLater()

    def set_loras(self, loras):
        for entry in list(self.rows):
            self.remove_row(entry)
        for item in loras:
            if self.muestra(item["nombre"]):
                self.add_row(item["nombre"], item["fuerza"])

    def loras(self):
        result = []
        for _, combo, spin in self.rows:
            name = combo.currentData() if combo.currentText() == combo.itemText(combo.currentIndex()) else combo.currentText()
            name = (name or combo.currentText()).strip()
            if name:
                result.append({"nombre": name, "fuerza": round(spin.value(), 2)})
        return result


class MedidasFicha(QWidget):
    """Contornos en centímetros y procedencia por dato, separados de las notas."""
    def __init__(self, medidas=None):
        super().__init__()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setVerticalSpacing(2)
        self.valores = {}
        for i, campo in enumerate(("busto", "cintura", "cadera", "altura")):
            grid.addWidget(label(campo.capitalize(), "faint"), 0, i)
            self.valores[campo] = label("")
            grid.addWidget(self.valores[campo], 1, i)
            grid.setColumnStretch(i, 1)
        self.origen = label("", "faint", True)
        grid.addWidget(self.origen, 2, 0, 1, 4)
        self.mostrar(medidas)

    def mostrar(self, medidas):
        m = medidas or {}
        aproximadas = m.get("estimadas") or []
        for campo, valor in self.valores.items():
            prefijo = "≈" if campo in aproximadas else ""
            valor.setText(f"{prefijo}{m[campo]}" if m.get(campo) else "—")
            fuente = (m.get("origen") or {}).get(campo) or m.get("fuente", "")
            valor.setToolTip(str(fuente) if m.get(campo) else "Sin dato")
        extras = ["≈ estimación"] if aproximadas else []
        if m.get("copa"):
            extras.append("Copa " + ("≈ " if "copa" in aproximadas else "") + str(m["copa"]))
        if m.get("fuente"):
            extras.append("Fuente al pasar el cursor")
        self.origen.setText(" · ".join(extras))
        self.origen.setToolTip(resumen(m))


class FichaDialog(QDialog):
    def __init__(self, parent, entry, data_dir, available_loras, loras_folder, preferences=None, on_installed=None):
        super().__init__(parent)
        self.setWindowTitle("Ficha de personaje")
        self.resize(840, 800)
        self.entry = normalize(entry)
        self.data_dir = data_dir
        self.loras_folder = loras_folder
        self.preferences = preferences
        self.on_installed = on_installed
        self.new_portrait = None
        self.temporary = None
        self.finished.connect(lambda _: self.temporary is not None and self.temporary.unlink(missing_ok=True))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(20)
        side = QVBoxLayout()
        self.portrait = QLabelPortrait()
        self.portrait.set_path(self.portrait_path())
        side.addWidget(self.portrait)
        choose = button("Elegir retrato…", "folder")
        choose.clicked.connect(self.choose_portrait)
        side.addWidget(choose)
        side.addStretch()
        layout.addLayout(side)
        form = QVBoxLayout()
        form.setSpacing(10)
        self.name = QLineEdit(self.entry["nombre"], placeholderText="Nombre")
        self.positive = QPlainTextEdit(self.entry["positivo"], placeholderText="Etiquetas de identidad: personaje, serie, pelo, ojos…")
        self.outfit = QPlainTextEdit(self.entry["ropa"], placeholderText="Ropa original (opcional)")
        self.outfits = QPlainTextEdit(self.entry.get("trajes", ""), placeholderText="Uno por línea, «Nombre: etiquetas»:" + chr(10) +
                                      "Casual: white_hoodie, denim_shorts" + chr(10) + "Navidad: santa_costume, red_capelet")
        self.negative = QPlainTextEdit(self.entry["negativo"], placeholderText="Opcional")
        self.outfit_negative = QPlainTextEdit(self.entry["ropa_negativo"], placeholderText="Opcional")
        self.notes = QPlainTextEdit(self.entry["notas"], placeholderText="Notas, enlaces, palabras de activación…")
        self.danbooru = QPlainTextEdit(self.entry["danbooru"], placeholderText="Se arma solo al guardar, desde identidad y ropa. "
                                       "Se usa con los modelos Anima.")
        self.illustrious = QPlainTextEdit(self.entry["illustrious"], placeholderText="Se arma solo al guardar, desde "
                                          "personaje, serie, identidad y ropa.")
        self.build_illustrious = button("Armar desde la identidad", "spark", "ghost",
                                        "Rehace estas etiquetas; al guardar vuelven a seguir los cambios de la ficha")
        self.build_illustrious.clicked.connect(lambda: self.illustrious.setPlainText(self.automatic_illustrious()))
        self.build_danbooru = button("Armar desde la identidad", "spark", "ghost",
                                     "Toma identidad y ropa y deja solo las etiquetas que existen en Danbooru")
        self.build_danbooru.clicked.connect(self.fill_danbooru)
        self.danbooru_note = label("", "faint", True)
        self.danbooru_note.setTextFormat(Qt.TextFormat.PlainText)
        for widget, height in ((self.positive, 80), (self.outfit, 64), (self.outfits, 64), (self.negative, 48),
                               (self.outfit_negative, 48), (self.notes, 70), (self.danbooru, 64),
                               (self.illustrious, 80)):
            widget.setFixedHeight(height)
        # Dos listas en pantalla y una sola en la ficha: cada LoRA va a la sección de su familia.
        self.loras = LoraEditor(available_loras, loras_folder, ("anima", "sd15", ""))
        self.loras.set_loras(self.entry["loras"])
        self.loras_wai = LoraEditor(available_loras, loras_folder, ("checkpoint",))
        self.loras_wai.set_loras(self.entry["loras"])
        form.addLayout(field("Nombre", self.name))
        form.addLayout(field("Identidad", self.positive))
        form.addLayout(row(field("Ropa original", self.outfit), field("Trajes alternativos (Escena)", self.outfits)))
        form.addLayout(field("Prompt Danbooru (Anima)", self.danbooru))
        form.addLayout(row(self.danbooru_note, None, self.build_danbooru, grow=0))
        form.addLayout(row(field("Negativo", self.negative), field("Negativo de la ropa", self.outfit_negative)))
        self.search_lora = button("Buscar LoRA…", "search", "ghost",
                                  "Personaje express: Civitai, Hugging Face y LoRA AI. Completa identidad, ropa, LoRA y retrato.")
        self.search_lora.clicked.connect(self.express)
        self.search_lora.setVisible(preferences is not None and loras_folder is not None)
        self.loras.layout_.itemAt(self.loras.layout_.count() - 1).widget().setParent(None)
        self.loras.layout_.addLayout(row(self.loras.add_button, self.search_lora, None))
        form.addLayout(field("LoRA (Anima)", self.loras))
        form.addWidget(divider())
        form.addWidget(label("WAI / Illustrious", "h2"))
        form.addWidget(label("Se usa sola al elegir WAI en Crear. Si la editás, queda la tuya.", "faint", True))
        form.addLayout(field("Etiquetas", self.illustrious))
        form.addLayout(row(None, self.build_illustrious, grow=0))
        form.addLayout(field("LoRA para WAI / Illustrious", self.loras_wai))
        form.addWidget(divider())
        medidas = MedidasFicha(self.entry.get("medidas"))
        form.addLayout(field("Medidas (cm)", medidas))
        form.addLayout(field("Notas", self.notes))
        self.message = label("", "error")
        cancel = button("Cancelar", None, "ghost")
        save = button("Guardar", "save", "accent")
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.save)
        form.addStretch()
        form.setContentsMargins(0, 0, 12, 0)
        body = QWidget()
        body.setLayout(form)
        right = QVBoxLayout()
        right.addWidget(scroll(body), 1)
        right.addLayout(row(self.message, None, cancel, save))
        layout.addLayout(right, 1)

    def all_loras(self):
        return self.loras.loras() + self.loras_wai.loras()

    def automatic_illustrious(self):
        return para_illustrious.armar(dict(self.entry, nombre=self.name.text().strip(), positivo=self.positive.toPlainText(),
                                           ropa=self.outfit.toPlainText(), danbooru=self.danbooru.toPlainText(),
                                           loras=self.all_loras()), self.loras_folder)

    def portrait_path(self):
        if self.new_portrait is not None:
            return self.new_portrait
        return Path(self.data_dir) / "retratos" / self.entry["retrato"] if self.entry["retrato"] else None

    def fill_danbooru(self, quiet=False):
        """Arma el prompt Danbooru desde identidad y ropa, consultando Danbooru."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            families = {family_of(self.loras_folder, item["nombre"]) for item in self.all_loras()}
            prompt, dropped = danbooru.build(self.name.text(), self.positive.toPlainText(), self.outfit.toPlainText(),
                                             keep_unknown=families == {"anima"})
        except danbooru.DanbooruError as error:
            if not quiet:
                self.danbooru_note.setText(str(error))
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self.danbooru.setPlainText(prompt)
        self.danbooru_note.setText(("Fuera, no son etiquetas de Danbooru: " + ", ".join(dropped)) if dropped else
                                   "Todas las etiquetas existen en Danbooru.")
        return True

    def express(self):
        models = Path(self.loras_folder).parent if self.loras_folder else None
        dialog = ExpressDialog(self, self.preferences, lambda: models, on_installed=self.on_installed,
                               query=self.name.text().strip())
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.entry:
            return
        found = dialog.entry
        if not self.name.text().strip():
            self.name.setText(found["nombre"])
        if not self.positive.toPlainText().strip():
            self.positive.setPlainText(found["positivo"])
        if not self.outfit.toPlainText().strip() and found["ropa"]:
            self.outfit.setPlainText(found["ropa"])
        present = {item["nombre"] for item in self.all_loras()}
        for item in found["loras"]:
            if item["nombre"] not in present:
                (self.loras_wai if self.loras_wai.muestra(item["nombre"]) else self.loras).add_row(item["nombre"], item["fuerza"])
        notes = self.notes.toPlainText().strip()
        self.notes.setPlainText((notes + "\n\n" if notes else "") + found["notas"])
        if not self.danbooru.toPlainText().strip():
            self.fill_danbooru(quiet=True)
        if dialog.portrait_bytes and self.portrait_path() is None:
            self.temporary = Path(self.data_dir) / "retratos" / f"_express_{self.entry['id']}.img"
            self.temporary.parent.mkdir(parents=True, exist_ok=True)
            self.temporary.write_bytes(dialog.portrait_bytes)
            self.new_portrait = self.temporary
            self.portrait.set_path(self.temporary)

    def choose_portrait(self):
        path, _ = QFileDialog.getOpenFileName(self, "Retrato", "", "Imágenes (*.png *.jpg *.jpeg *.webp)")
        if path:
            self.new_portrait = Path(path)
            self.portrait.set_path(self.new_portrait)

    def save(self):
        name = self.name.text().strip()
        positive = self.positive.toPlainText().strip()
        if not name or not positive:
            self.message.setText("Completá el nombre y la identidad.")
            return
        fields = [positive, self.outfit.toPlainText(), self.negative.toPlainText(), self.outfit_negative.toPlainText(),
                  self.danbooru.toPlainText(), self.illustrious.toPlainText()]
        if any(len(text) > 4000 for text in fields):
            self.message.setText("Cada campo admite hasta 4000 caracteres.")
            return
        # Etiquetas automáticas: si cambió la identidad o la ropa se rearma el prompt Danbooru (Anima).
        draft = dict(self.entry, nombre=name, positivo=positive, ropa=self.outfit.toPlainText().strip(),
                     danbooru=self.danbooru.toPlainText().strip())
        families = {family_of(self.loras_folder, item["nombre"]) for item in self.all_loras()} - {""}
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            tags, _dropped = danbooru.auto(draft, self.entry, families)
        finally:
            QApplication.restoreOverrideCursor()
        self.entry.update(nombre=name, positivo=positive, ropa=self.outfit.toPlainText().strip(),
                          trajes=self.outfits.toPlainText().strip(), danbooru=tags,
                          negativo=self.negative.toPlainText().strip(),
                          ropa_negativo=self.outfit_negative.toPlainText().strip(),
                          illustrious=self.illustrious.toPlainText().strip(),
                          loras=self.all_loras(), notas=self.notes.toPlainText().strip())
        if self.new_portrait is not None:
            saved = save_portrait(QImage(str(self.new_portrait)), Path(self.data_dir) / "retratos", self.entry["id"])
            if not saved:
                self.message.setText("No se pudo leer la imagen del retrato.")
                return
            self.entry["retrato"] = saved
        self.accept()


class QLabelPortrait(QWidget):
    def __init__(self, size=230):
        super().__init__()
        self.setFixedSize(size, size)
        self.pixmap = None
        self.size_ = size

    def set_path(self, path):
        self.pixmap = portrait_tile(path, self.size_, name="")
        self.update()

    def paintEvent(self, event):
        if self.pixmap:
            QPainter(self).drawPixmap(0, 0, self.pixmap)


class Catalog(Page):
    """Fichas de personajes con retrato, identidad, ropa, LoRA y notas."""
    applied = Signal(dict)
    toggled = Signal(dict)     # agregar o quitar de Crear sin reemplazar a los demás
    changed = Signal()

    external = Signal()

    def __init__(self, settings, data_dir, loras_folder=lambda: None, studio=None, library=None):
        super().__init__()
        self.settings = settings
        self.data_dir = Path(data_dir)
        self.loras_folder = loras_folder
        self.studio = studio
        self.library = library or Library(self.data_dir)
        if not self.library.has_characters_file():
            try:
                old = [normalize(entry) for entry in json.loads(settings.value("personajes", "[]", type=str))]
            except ValueError:
                old = []
            try:
                self.library.save_characters(old, notify=False)
            except OSError:
                pass
        self.entries = self.library.characters()
        self.writing = False
        self.library.listeners.append(lambda kind: kind == "personajes" and not self.writing and self.external.emit())
        self.external.connect(self.reload_external)
        self.current = -1
        self.icons = {}
        self.tiles_used = set()
        self.pending_icons = []
        self._placeholder = None
        self.icon_timer = QTimer(self)
        self.icon_timer.setSingleShot(True)
        self.icon_timer.timeout.connect(self.load_icons)
        self.search = QLineEdit(placeholderText="Buscar personaje o serie")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(250)
        self.search.textChanged.connect(self.filter)
        self.search_suggestions = NameSuggestions(self.search, lambda: [entry["nombre"] for entry in self.entries],
                                                  web=False)
        import_button = button("Importar", "download")
        menu = QMenu(import_button)
        menu.addAction("Fichas del Anime Studio anterior (characters.json)…", self.import_library)
        menu.addAction("Retratos desde un ZIP…", self.import_zip)
        import_button.setMenu(menu)
        express_button = button("Personaje express", "spark", tip="Buscar la LoRA en Civitai, Hugging Face o LoRA AI y armar la ficha")
        express_button.clicked.connect(self.express)
        new = button("Nueva ficha", "add", "accent")
        new.clicked.connect(self.new)
        header = page_header("Personajes", "", self.search, import_button, express_button, new)
        self.subtitle = header.subtitle
        self.layout_.addLayout(header)

        body = Paneles("personajes", [800, 370])
        self.layout_.addWidget(body, 1)
        grid_card = Card(margins=10)
        self.grid = QListWidget()
        self.grid.setObjectName("thumbs")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setIconSize(QSize(TILE, TILE))
        self.grid.setGridSize(QSize(TILE + 26, TILE + 62))
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setMovement(QListWidget.Movement.Static)
        self.grid.setWordWrap(True)
        self.grid.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.grid.setSpacing(4)
        # Ctrl o Mayús + clic: varias fichas a la vez (para «Crear retrato»)
        self.grid.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.grid.setStyleSheet("QListWidget#thumbs::item { color: #f0f0f7; padding: 6px 4px 4px 4px; }")
        instalar_filtro(self.grid.viewport(), self)
        self.grid.currentItemChanged.connect(lambda item, _: self.select(item))
        self.grid.itemDoubleClicked.connect(lambda item: self.apply())
        # Clic derecho: el mismo menú que al mantener presionada una ficha en el celular.
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self.grid_menu)
        self.empty = label("Todavía no hay fichas.\nCreá una o importalas desde el programa anterior.", "empty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        grid_card.add(self.grid, 1)
        grid_card.add(self.empty, 1)
        body.addWidget(grid_card, 1)

        detail = Card(margins=18)
        detail.setFixedWidth(370)
        self.portrait = ImageView("")
        self.portrait.setFixedHeight(190)
        self.portrait.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.portrait.customContextMenuRequested.connect(
            lambda point: self.entry_menu(self.portrait.mapToGlobal(point)))
        detail.add(self.portrait)
        self.name = label("", "h1", True)
        self.lora_badges = label("", "faint", True)
        detail.add(self.name)
        detail.add(self.lora_badges)
        self.medidas = MedidasFicha()
        detail.add(field("Medidas (cm)", self.medidas))
        self.tags = QPlainTextEdit(readOnly=True)
        self.tags.setMinimumHeight(110)
        detail.add(field("Prompt", self.tags), 1)
        self.notes = QPlainTextEdit(readOnly=True)
        self.notes.setFixedHeight(68)
        self.notes_field = field("Notas", self.notes)
        detail.add(self.notes_field)
        self.use = button("Usar solo este", "spark", "accent")
        self.use.setToolTip("Reemplaza los personajes de Crear por este")
        self.add_to_create = button("Agregar a Crear", "add", "ghost")
        self.add_to_create.setToolTip("Suma este personaje a los de Crear (hasta 10)")
        self.add_to_create.clicked.connect(lambda: 0 <= self.current < len(self.entries)
                                           and self.toggled.emit(self.entries[self.current]))
        self.selected_ids = []
        self.edit = button("", "edit", tip="Editar")
        self.duplicate = button("", "copy", tip="Duplicar")
        self.delete = button("", "delete", "danger", "Eliminar")
        self.portrait_maker = button("", "image", tip="Crear retrato: pinta uno nuevo con la ficha y sus LoRA "
                                     "(Ctrl + clic en la grilla para elegir varios personajes)")
        self.portrait_maker.clicked.connect(self.create_portraits)
        for widget in (self.edit, self.duplicate, self.delete, self.portrait_maker):
            widget.setFixedWidth(42)
        self.use.clicked.connect(self.apply)
        self.edit.clicked.connect(self.edit_current)
        self.duplicate.clicked.connect(self.copy)
        self.delete.clicked.connect(self.remove)
        # Acciones en dos filas: los textos entran completos aunque el panel sea angosto.
        actions = row(self.use, self.add_to_create)
        actions.setStretch(0, 1)
        actions.setStretch(1, 1)
        detail.add(actions)
        detail.add(row(None, self.portrait_maker, self.edit, self.duplicate, self.delete))
        body.addWidget(detail)
        self.refresh()
        QTimer.singleShot(8000, self.prune_tiles)

    def eventFilter(self, watched, event):
        # Reparte el ancho sobrante entre las columnas: la grilla llena el panel sin huecos al costado.
        if watched is self.grid.viewport() and event.type() == QEvent.Type.Resize:
            gap = self.grid.spacing() * 2
            width = max(1, event.size().width() - 16)
            columns = max(1, width // (TILE + 26 + gap))
            cell = QSize(width // columns - gap, TILE + 62)
            if self.grid.gridSize() != cell:
                self.grid.setGridSize(cell)
        return super().eventFilter(watched, event)

    # Datos ----------------------------------------------------------------------
    def portrait_path(self, entry):
        return self.data_dir / "retratos" / entry["retrato"] if entry.get("retrato") else None

    def icon_key(self, entry):
        path = self.portrait_path(entry)
        stamp = path.stat().st_mtime if path and path.is_file() else 0
        return (entry["id"], str(path), stamp, bool(entry["loras"]), is_new(entry)), path, stamp

    def icon(self, entry):
        cache, path, stamp = self.icon_key(entry)
        if cache not in self.icons:
            self.icons[cache] = QIcon(self.tile(path, stamp, entry))
        return self.icons[cache]

    def tile(self, path, stamp, entry):
        """Miniatura del retrato guardada en disco: el retrato completo se procesa una sola vez."""
        badge, new = bool(entry["loras"]), is_new(entry)
        if not stamp:
            return portrait_tile(None, TILE, badge, entry["nombre"], new)
        from puente.marco_retrato import VERSION, color_de
        color = color_de(entry)
        key = hashlib.sha1(f"{path}|{stamp}|{badge}|{new}|{TILE}|{color}|marco{VERSION}".encode("utf-8")).hexdigest()[:20]
        folder = self.data_dir / "cache" / "fichas"
        file = folder / f"{key}.png"
        self.tiles_used.add(file.name)
        if file.is_file():
            pixmap = QPixmap(str(file))
            if not pixmap.isNull():
                return pixmap
        pixmap = portrait_tile(path, TILE, badge, entry["nombre"], new, color)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            pixmap.save(str(file), "PNG")
        except OSError:
            pass
        return pixmap

    def prune_tiles(self):
        """Borra las miniaturas de retratos que ya no se usan (retratos cambiados o fichas borradas)."""
        folder = self.data_dir / "cache" / "fichas"
        try:
            for file in folder.glob("*.png"):
                if file.name not in self.tiles_used:
                    file.unlink(missing_ok=True)
        except OSError:
            pass

    def write(self, entries):
        self.writing = True
        try:
            self.entries = self.library.save_characters(entries)
        except OSError:
            QMessageBox.warning(self, "Personajes", "No se pudo guardar el catálogo.")
            return False
        finally:
            self.writing = False
        self.changed.emit()
        return True

    def reload_external(self):
        """El celular cambió alguna ficha: se recargan la grilla y la lista de Crear."""
        selected = self.entries[self.current]["id"] if 0 <= self.current < len(self.entries) else None
        self.entries = self.library.characters()
        self.refresh(selected)
        self.changed.emit()

    def refresh(self, select=None):
        if select is None and 0 <= self.current < len(self.entries):
            select = self.entries[self.current]["id"]
        order = sorted(range(len(self.entries)), key=lambda index: self.entries[index]["nombre"].casefold())
        self.grid.blockSignals(True)
        self.grid.clear()
        chosen = None
        self.pending_icons = []
        for index in order:
            entry = self.entries[index]
            # Los retratos que todavía no están en memoria se cargan de a tandas, sin frenar la ventana.
            cache = self.icon_key(entry)[0]
            item = QListWidgetItem(self.icons.get(cache) or self.placeholder(), self.item_text(entry))
            if cache not in self.icons:
                self.pending_icons.append((item, entry))
            item.setData(Qt.ItemDataRole.UserRole, index)
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            item.setToolTip(entry["positivo"][:240])
            self.grid.addItem(item)
            if entry["id"] == select:
                chosen = item
        self.grid.blockSignals(False)
        if self.pending_icons:
            self.icon_timer.start(0)
        total = len(self.entries)
        self.subtitle.setText(f"{total} personaje{'s' if total != 1 else ''} · doble clic para usar en Crear"
                              if total else "Guardá personajes con su retrato, prompts y LoRA.")
        self.empty.setVisible(not total)
        self.grid.setVisible(bool(total))
        self.filter()
        if chosen is None and self.grid.count():
            chosen = self.grid.item(0)
        if chosen:
            self.grid.setCurrentItem(chosen)
            self.select(chosen)
        else:
            self.select(None)

    def placeholder(self):
        if self._placeholder is None:
            pixmap = QPixmap(TILE * 2, TILE * 2)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(CARD_2))
            painter.drawRoundedRect(QRectF(0, 0, TILE * 2, TILE * 2), 28, 28)
            painter.end()
            self._placeholder = QIcon(pixmap)
        return self._placeholder

    def load_icons(self):
        """Carga una tanda de retratos (unos 30 ms) y deja el resto para la próxima vuelta del bucle."""
        done = 0
        while self.pending_icons and done < 16:
            item, entry = self.pending_icons.pop(0)
            try:
                if item.listWidget() is self.grid:
                    item.setIcon(self.icon(entry))
            except RuntimeError:  # la grilla se rearmó mientras tanto
                pass
            done += 1
        if self.pending_icons:
            self.icon_timer.start(0)

    def item_text(self, entry):
        lines = textwrap.wrap(entry["nombre"], 22)[:2]
        if entry.get("id") in self.selected_ids:
            lines[0] = f"✓ {self.selected_ids.index(entry['id']) + 1} · " + lines[0]
        return "\n".join(lines)

    def mark_selected(self, ids):
        """Marca en la grilla los personajes que están en Crear (✓ y su orden)."""
        self.selected_ids = list(ids)
        for position in range(self.grid.count()):
            item = self.grid.item(position)
            entry = self.entries[item.data(Qt.ItemDataRole.UserRole)]
            item.setText(self.item_text(entry))
            font = item.font()
            font.setBold(entry.get("id") in self.selected_ids)
            item.setFont(font)
        self.update_add_button()

    def update_add_button(self):
        entry = self.entries[self.current] if 0 <= self.current < len(self.entries) else None
        inside = entry is not None and entry.get("id") in self.selected_ids
        self.add_to_create.setText("Quitar de Crear" if inside else "Agregar a Crear")
        self.add_to_create.setEnabled(entry is not None and (inside or len(self.selected_ids) < 10))

    def filter(self):
        text = self.search.text().strip().casefold()
        for position in range(self.grid.count()):
            item = self.grid.item(position)
            entry = self.entries[item.data(Qt.ItemDataRole.UserRole)]
            item.setHidden(bool(text) and text not in entry["nombre"].casefold()
                           and text not in entry["positivo"].casefold())
        current = self.grid.currentItem()
        if current is None or current.isHidden():
            visible = next((self.grid.item(position) for position in range(self.grid.count())
                            if not self.grid.item(position).isHidden()), None)
            if visible is not None:
                self.grid.setCurrentItem(visible)

    def select(self, item):
        self.current = item.data(Qt.ItemDataRole.UserRole) if item else -1
        entry = self.entries[self.current] if 0 <= self.current < len(self.entries) else None
        for widget in (self.use, self.edit, self.duplicate, self.delete, self.portrait_maker):
            widget.setEnabled(entry is not None)
        if entry is None:
            self.portrait.set_pixmap(None)
            self.name.setText("")
            self.lora_badges.setText("")
            self.medidas.mostrar(None)
            self.tags.clear()
            self.notes.clear()
            return
        path = self.portrait_path(entry)
        self.portrait.set_pixmap(QPixmap(str(path)) if path and path.is_file() else portrait_tile(None, 250, name=entry["nombre"]))
        self.name.setText(entry["nombre"])
        folder = self.loras_folder()
        families = {}
        for lora in entry["loras"]:
            family = family_of(folder, lora["nombre"])
            families[family] = families.get(family, 0) + 1
        self.lora_badges.setText("LoRA: " + " · ".join(f"{NAMES[family]} ({count})" for family, count in families.items())
                                 if families else "Sin LoRA")
        text = entry["positivo"]
        if entry["ropa"]:
            text += "\n\nRopa: " + entry["ropa"]
        if entry.get("danbooru"):
            text += "\n\nDanbooru (Anima): " + entry["danbooru"]
        if entry.get("illustrious"):
            text += "\n\nWAI / Illustrious: " + entry["illustrious"]
        if entry["negativo"] or entry["ropa_negativo"]:
            text += "\n\nNegativo: " + ", ".join(part for part in (entry["negativo"], entry["ropa_negativo"]) if part)
        self.tags.setPlainText(text)
        self.medidas.mostrar(entry.get("medidas"))
        self.notes.setPlainText(entry["notas"])
        self.update_add_button()

    # Menú contextual ------------------------------------------------------------
    def grid_menu(self, point):
        item = self.grid.itemAt(point)
        if item is None:
            return
        # sobre una ficha ya marcada no se pierde la selección múltiple (el menú ofrece retratos para todas)
        self.grid.setCurrentItem(item, QItemSelectionModel.SelectionFlag.NoUpdate if item.isSelected()
                                 else QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.select(item)
        self.entry_menu(self.grid.viewport().mapToGlobal(point))

    def entry_menu(self, where):
        """Acciones de la ficha elegida: ver o cambiar el retrato, editar, Crear, duplicar y eliminar."""
        if not 0 <= self.current < len(self.entries):
            return None
        entry = self.entries[self.current]
        path = self.portrait_path(entry)
        inside = entry.get("id") in self.selected_ids
        menu = QMenu(self)
        title = menu.addAction(entry["nombre"])
        title.setEnabled(False)
        menu.addSeparator()
        view = menu.addAction("Ver retrato") if path and path.is_file() else None
        edit = menu.addAction("Editar…")
        from_file = menu.addAction("Cambiar retrato: imagen de la PC…")
        from_gallery = menu.addAction("Cambiar retrato: imagen de la galería…")
        chosen_count = len(self.chosen_entries())
        painter = menu.addAction(f"Crear retrato ({chosen_count} personajes)…" if chosen_count > 1 else "Crear retrato…")
        menu.addSeparator()
        toggle = menu.addAction("Quitar de Crear" if inside else "Agregar a Crear")
        toggle.setEnabled(inside or len(self.selected_ids) < 10)
        use = menu.addAction("Usar solo este")
        menu.addSeparator()
        duplicate = menu.addAction("Duplicar")
        delete = menu.addAction("Eliminar…")
        self._menu = menu  # las pruebas lo leen sin abrirlo
        actions = {view: self.view_portrait, edit: self.edit_current,
                   from_file: lambda: self.change_portrait(gallery=False),
                   from_gallery: lambda: self.change_portrait(gallery=True), painter: self.create_portraits,
                   toggle: lambda: self.toggled.emit(entry), use: self.apply,
                   duplicate: self.copy, delete: self.remove}
        actions.pop(None, None)
        if where is None:
            return menu
        chosen = menu.exec(where)
        if chosen in actions:
            actions[chosen]()
        return None

    def chosen_entries(self):
        """Las fichas marcadas en la grilla (Ctrl o Mayús + clic); si no hay, la elegida."""
        indexes = [item.data(Qt.ItemDataRole.UserRole) for item in self.grid.selectedItems()]
        if not indexes and 0 <= self.current < len(self.entries):
            indexes = [self.current]
        return [self.entries[index] for index in indexes if 0 <= index < len(self.entries)]

    def create_portraits(self):
        entries = self.chosen_entries()
        if not entries:
            return
        model = self.settings.value("crear/modelo", "", type=str)
        dialog = CreadorRetratos(self, entries, self.library, self.loras_folder, model)
        if dialog.exec():
            self.entries = self.library.characters()
            self.icons.clear()
            self.refresh()

    def view_portrait(self):
        if not 0 <= self.current < len(self.entries):
            return
        entry = self.entries[self.current]
        path = self.portrait_path(entry)
        if not path or not path.is_file():
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(entry["nombre"])
        layout = QVBoxLayout(dialog)
        view = ImageView("")
        view.set_pixmap(QPixmap(str(path)))
        layout.addWidget(view)
        screen = self.screen().availableGeometry() if self.screen() else None
        side = int(min(screen.width(), screen.height()) * 0.8) if screen else 800
        dialog.resize(int(side * 0.8), side)
        dialog.exec()

    def change_portrait(self, gallery=False, path=None):
        """Cambia el retrato de la ficha elegida por una imagen de la PC o de la galería del programa."""
        if not 0 <= self.current < len(self.entries):
            return False
        if path is None:
            start = ""
            if gallery:
                try:
                    start = str(self.library.root() or "")
                except (LibraryError, OSError, TypeError):
                    start = ""
            path, _ = QFileDialog.getOpenFileName(self, "Galería" if gallery else "Retrato", start,
                                                  "Imágenes (*.png *.jpg *.jpeg *.webp)")
            if not path:
                return False
        image = QImage(str(path))
        if image.isNull():
            QMessageBox.warning(self, "Retrato", "No se pudo abrir esa imagen.")
            return False
        entries = [dict(item) for item in self.entries]
        entry = entries[self.current]
        old = self.portrait_path(entry)
        saved = save_portrait(image, self.data_dir / "retratos", entry["id"])
        if not saved:
            QMessageBox.warning(self, "Retrato", "No se pudo guardar el retrato.")
            return False
        if old and old.name != saved:
            old.unlink(missing_ok=True)
        entry["retrato"] = saved
        if not self.write(entries):
            return False
        self.refresh(entry["id"])
        return True

    # Acciones -------------------------------------------------------------------
    def available_loras(self):
        return self.studio.loras if self.studio is not None else []

    def open_dialog(self, entry):
        dialog = FichaDialog(self, entry, self.data_dir, self.available_loras(), self.loras_folder(),
                             self.settings, self.loras_installed)
        return dialog.entry if dialog.exec() == QDialog.DialogCode.Accepted else None

    def new(self):
        entry = self.open_dialog({})
        if entry and self.write(self.entries + [entry]):
            self.current = len(self.entries) - 1
            self.refresh(entry["id"])

    def models_dir(self):
        folder = self.loras_folder()
        return folder.parent if folder else None

    def loras_installed(self):
        if self.studio is not None:
            self.studio.load_catalog()

    def express(self):
        dialog = ExpressDialog(self, self.settings, self.models_dir, on_installed=self.loras_installed,
                               query=self.search.text().strip())
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.entry:
            return
        names = [item["nombre"] for item in dialog.entry["loras"]]
        available = names + [name for name in self.available_loras() if name not in names]
        ficha = FichaDialog(self, dialog.entry, self.data_dir, available, self.loras_folder(),
                            self.settings, self.loras_installed)
        ficha.fill_danbooru(quiet=True)
        temporary = None
        if dialog.portrait_bytes:
            temporary = self.data_dir / "retratos" / "_express.img"
            temporary.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_bytes(dialog.portrait_bytes)
            ficha.new_portrait = temporary
            ficha.portrait.set_path(temporary)
        try:
            accepted = ficha.exec() == QDialog.DialogCode.Accepted
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        if accepted and self.write(self.entries + [ficha.entry]):
            self.refresh(ficha.entry["id"])

    def edit_current(self):
        if not 0 <= self.current < len(self.entries):
            return
        entry = self.open_dialog(self.entries[self.current])
        if entry:
            entries = self.entries.copy()
            entries[self.current] = entry
            if self.write(entries):
                self.refresh(entry["id"])

    def copy(self):
        if not 0 <= self.current < len(self.entries):
            return
        entry = normalize(dict(self.entries[self.current], id=None, nombre=self.entries[self.current]["nombre"] + " (copia)",
                                   creado=0))
        source = self.portrait_path(self.entries[self.current])
        entry["retrato"] = save_portrait(QImage(str(source)), self.data_dir / "retratos", entry["id"]) if source else ""
        if self.write(self.entries + [entry]):
            self.refresh(entry["id"])

    def remove(self):
        if not 0 <= self.current < len(self.entries):
            return
        entry = self.entries[self.current]
        answer = QMessageBox.question(self, "Eliminar ficha", f'¿Eliminar «{entry["nombre"]}»?',
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes and self.write(self.entries[:self.current] + self.entries[self.current + 1:]):
            self.current = -1
            self.refresh()

    def apply(self):
        if 0 <= self.current < len(self.entries):
            self.applied.emit(self.entries[self.current])

    def import_library(self):
        path, _ = QFileDialog.getOpenFileName(self, "characters.json del Anime Studio anterior", "",
                                              "Biblioteca (characters.json *.json)")
        if not path:
            return
        zip_path = None
        if QMessageBox.question(self, "Retratos", "¿Querés usar también un ZIP con retratos? Si no, se usan los "
                                "retratos guardados por el programa anterior.") == QMessageBox.Yes:
            zip_path, _ = QFileDialog.getOpenFileName(self, "ZIP de retratos", str(Path(path).parent), "ZIP (*.zip)")
        self.run_import(path, zip_path or None)

    def run_import(self, path, zip_path=None):
        try:
            entries, report = import_old_library(path, self.entries, self.data_dir, zip_path)
        except (OSError, ValueError, KeyError) as error:
            QMessageBox.warning(self, "Importar", f"No se pudo leer el archivo.\n\n{error}")
            return None
        if self.write(entries):
            self.refresh()
            lines = [f"Fichas nuevas: {report['nuevas']}", f"Fichas actualizadas: {report['actualizadas']}"]
            if report["sin_retrato"]:
                lines.append("Sin retrato: " + ", ".join(report["sin_retrato"]))
            QMessageBox.information(self, "Importar", "\n".join(lines))
        return report

    def import_zip(self):
        path, _ = QFileDialog.getOpenFileName(self, "ZIP de retratos", "", "ZIP (*.zip)")
        if not path:
            return
        try:
            entries, assigned, unused = import_portraits(path, self.entries, self.data_dir)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Importar", str(error))
            return
        if self.write(entries):
            self.icons.clear()
            self.refresh()
            QMessageBox.information(self, "Importar", f"Retratos asignados: {assigned}\n"
                                    f"Imágenes sin ficha con ese nombre: {unused}")


class SceneOptionDialog(QDialog):
    """Agregar o editar una opción de Escena: nombre visible y prompt en inglés."""

    def __init__(self, parent, title, name="", text=""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(560, 300)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        self.name = QLineEdit(name, placeholderText="Nombre que se ve en la lista")
        self.name.setMaxLength(NAME_LIMIT)
        self.text = QPlainTextEdit(text, placeholderText="Prompt en inglés, separado por comas "
                                                         "(ej.: sitting on a park bench, autumn leaves)")
        self.text.setFixedHeight(120)
        layout.addWidget(label("Nombre", "muted"))
        layout.addWidget(self.name)
        layout.addWidget(label("Prompt (en inglés)", "muted"))
        layout.addWidget(self.text)
        layout.addWidget(label("Se guarda en tu carpeta de datos: las actualizaciones no lo pisan.", "faint", True))
        cancel = button("Cancelar")
        accept = button("Guardar", "save", "accent")
        cancel.clicked.connect(self.reject)
        accept.clicked.connect(self.accept)
        accept.setDefault(True)
        layout.addLayout(row(None, cancel, accept))

    def values(self):
        return self.name.text().strip(), self.text.toPlainText().strip()[:TEXT_LIMIT]


class Scene(Page):
    """Composición de la escena con selectores buscables."""
    changed = Signal()

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        shuffle = button("Sortear una vez", "shuffle", "ghost", "Elegir ahora una opción al azar en cada categoría")
        all_random = button("Todo aleatorio", "shuffle", "accent",
                            "Cada imagen sortea una opción nueva en todas las categorías")
        clear = button("Limpiar", "clear")
        shuffle.clicked.connect(self.shuffle)
        all_random.clicked.connect(lambda: self.set_choices({key: RANDOM_ANY for key in SCENE_OPTIONS}))
        clear.clicked.connect(self.clear)
        self.layout_.addLayout(page_header("Escena", "Hacé clic en una categoría para ver todas sus opciones o escribí para "
                                                     "buscar. «Sin selección» la "
                                                     "deja libre y «🎲 Aleatorio» sortea una opción en cada imagen. "
                                                     "Con ✎ agregás, editás o eliminás opciones.",
                                           clear, shuffle, all_random))
        self.preview = label("", "hint", True)
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.layout_.addWidget(self.preview)
        content = QWidget()
        # Dos columnas: las diez categorías entran casi sin desplazarse.
        grid = QGridLayout(content)
        grid.setContentsMargins(0, 0, 8, 0)
        grid.setSpacing(12)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.groups = {}
        self._combo_of_edit = {}
        self._shown_options = {}
        self.custom = QLineEdit(settings.value("escena/" + CUSTOM_KEY, "", type=str))
        self.custom.setPlaceholderText("Indumentaria en inglés, separada por comas")
        self.custom.setMaxLength(600)
        for position, (key, (title, values)) in enumerate(SCENE_OPTIONS.items()):
            card = Card(f"{SCENE_ICONS.get(key, '•')}  {title}", margins=14)
            group = QComboBox()
            group.setEditable(True)
            group.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            group.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            self.fill(key, group, settings.value("escena/" + key, "", type=str))
            group.setMaxVisibleItems(18)
            group.completer().setFilterMode(Qt.MatchFlag.MatchContains)
            group.completer().setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            # Clic en el texto: despliega la lista completa (escribir sigue buscando).
            instalar_filtro(group.lineEdit(), self)
            self._combo_of_edit[group.lineEdit()] = group
            group.lineEdit().editingFinished.connect(
                lambda group=group: group.setEditText(group.itemText(group.currentIndex())))
            group.currentIndexChanged.connect(lambda _, key=key, group=group: self.store(key, group.currentData()))
            manage = QToolButton()
            manage.setText("✎")
            manage.setToolTip(f"Agregar, editar o eliminar opciones de {title}")
            manage.setCursor(Qt.CursorShape.PointingHandCursor)
            manage.setAutoRaise(True)
            manage.clicked.connect(lambda _=False, key=key, manage=manage: self.manage(key, manage))
            card.header.addWidget(manage)
            card.add(group)
            if key == "ropa":
                card.add(self.custom)
            grid.addWidget(card, position // 2, position % 2, Qt.AlignmentFlag.AlignTop)
            self.groups[key] = group
        self.custom.textChanged.connect(lambda text: self.store(CUSTOM_KEY, text))
        grid.setRowStretch(grid.rowCount(), 1)
        self.layout_.addWidget(scroll(content), 1)
        self.update_preview()

    def fill(self, key, group, selected):
        """Arma la lista de la categoría con las opciones vigentes (incluidas las tuyas) y conserva la elección."""
        title, values = SCENE_OPTIONS[key]
        group.blockSignals(True)
        group.clear()
        group.addItem("Sin selección", "")
        group.addItem(f"{RANDOM_ANY} (cada imagen)", RANDOM_ANY)
        for name in values:
            kind = option_kind(key, name)
            group.addItem(f"{name}  ✎" if kind else name, name)
            if kind:
                group.setItemData(group.count() - 1, f"Opción {kind} por vos: {values[name]}", Qt.ItemDataRole.ToolTipRole)
        group.setToolTip(f"{title}: {len(values)} opciones. Hacé clic para ver la lista o escribí para buscar.")
        group.setCurrentIndex(max(0, group.findData(selected)))
        group.setEditText(group.itemText(group.currentIndex()))
        group.blockSignals(False)
        self._shown_options[key] = values

    def reload_options(self, selections=None):
        """Vuelve a armar las categorías que cambiaron (desde acá, desde el celular o a mano en el archivo)."""
        refresh_custom()
        selections = selections or {}
        changed = False
        for key, group in self.groups.items():
            values = SCENE_OPTIONS[key][1]
            if values is self._shown_options.get(key) and key not in selections:
                continue
            previous = selections.get(key, group.currentData())
            self.fill(key, group, previous)
            if group.currentData() != previous:
                self.settings.setValue("escena/" + key, group.currentData())
            changed = True
        if changed:
            self.update_preview()
            self.changed.emit()

    def showEvent(self, event):
        super().showEvent(event)
        self.reload_options()

    def manage(self, key, anchor):
        group = self.groups[key]
        title, values = SCENE_OPTIONS[key]
        current = group.currentData()
        editable = current if current in values and current not in LOCKED_OPTIONS else ""
        menu = QMenu(anchor)
        menu.addAction("Agregar opción…", lambda: self.edit_option(key))
        edit = menu.addAction(f"Editar «{editable}»…" if editable else "Editar la opción elegida…",
                              lambda: self.edit_option(key, editable))
        remove = menu.addAction(f"Eliminar «{editable}»" if editable else "Eliminar la opción elegida",
                                lambda: self.remove_option(key, editable))
        edit.setEnabled(bool(editable))
        remove.setEnabled(bool(editable))
        menu.addSeparator()
        menu.addAction("Restaurar las opciones originales", lambda: self.restore(key))
        if not editable:
            hint = menu.addAction("Elegí una opción en la lista para editarla o eliminarla")
            hint.setEnabled(False)
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def edit_option(self, key, name=""):
        title, values = SCENE_OPTIONS[key]
        dialog = SceneOptionDialog(self, f"{title}: {'editar opción' if name else 'agregar opción'}",
                                   name, values.get(name, "") if name else "")
        while dialog.exec() == QDialog.DialogCode.Accepted:
            new_name, text = dialog.values()
            try:
                saved = save_option(key, new_name, text, name)
            except (ValueError, OSError) as error:
                QMessageBox.warning(self, "Escena", str(error) if isinstance(error, ValueError)
                                    else "No se pudo guardar el archivo de opciones.")
                continue
            self.reload_options({key: saved if not name or self.groups[key].currentData() == name
                                 else self.groups[key].currentData()})
            return

    def remove_option(self, key, name):
        title = SCENE_OPTIONS[key][0]
        if QMessageBox.question(self, "Escena", f"¿Eliminar «{name}» de {title}?\n\n"
                                "Si es del catálogo, la recuperás con «Restaurar las opciones originales».") != \
                QMessageBox.StandardButton.Yes:
            return
        try:
            delete_option(key, name)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "Escena", str(error) if isinstance(error, ValueError)
                                else "No se pudo guardar el archivo de opciones.")
            return
        self.reload_options({key: ""})

    def restore(self, key):
        title = SCENE_OPTIONS[key][0]
        if QMessageBox.question(self, "Escena", f"¿Restaurar las opciones originales de {title}?\n\n"
                                "Vuelven las eliminadas y las editadas quedan como venían. Las que agregaste se quedan.") != \
                QMessageBox.StandardButton.Yes:
            return
        try:
            restore_options(key)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "Escena", str(error) if isinstance(error, ValueError)
                                else "No se pudo guardar el archivo de opciones.")
            return
        self.reload_options()

    def eventFilter(self, watched, event):
        group = self._combo_of_edit.get(watched)
        if (group is not None and event.type() == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton and not group.view().isVisible()):
            group.showPopup()
            return True
        return super().eventFilter(watched, event)

    def store(self, key, value):
        self.settings.setValue("escena/" + key, value)
        self.update_preview()
        self.changed.emit()

    def update_preview(self):
        self.custom.setVisible(self.groups["ropa"].currentData() == CUSTOM_OUTFIT)
        tags = self.tags()
        random_count = sum(group.currentData() == RANDOM_ANY for group in self.groups.values())
        extra = f" · 🎲 {random_count} categoría{'s' if random_count != 1 else ''} al azar en cada imagen" if random_count else ""
        self.preview.setText(("Prompt de Escena: " + tags + extra) if tags else
                             (extra.lstrip(" ·") if extra else "Escena libre. Elegí opciones abajo o tocá Todo aleatorio."))

    def tags(self):
        return scene_prompt("", self.parameters())

    def summary(self):
        values = [value for key, value in self.parameters().items() if value and key != CUSTOM_KEY]
        random_count = values.count(RANDOM_ANY)
        return " · ".join([value for value in values if value != RANDOM_ANY] +
                          ([f"🎲 {random_count} al azar"] if random_count else []))

    def shuffle(self):
        self.set_choices({
            key: random.choice([name for name in options if name != CUSTOM_OUTFIT])
            for key, (_, options) in SCENE_OPTIONS.items()
        })

    def clear(self):
        self.set_choices({})

    def set_choices(self, choices):
        for key, group in self.groups.items():
            value = choices.get(key, "")
            group.blockSignals(True)
            group.setCurrentIndex(max(0, group.findData(value)))
            group.setEditText(group.itemText(group.currentIndex()))
            group.blockSignals(False)
            self.settings.setValue("escena/" + key, group.currentData())
        self.update_preview()
        self.changed.emit()

    def parameters(self):
        choices = {key: group.currentData() for key, group in self.groups.items()}
        if choices["ropa"] == CUSTOM_OUTFIT:
            choices[CUSTOM_KEY] = self.custom.text().strip()
        return choices
