from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, QSizeF, Qt, QTimer, Signal
from windows.disposicion import instalar_filtro
from PySide6.QtGui import QFontMetrics, QGuiApplication, QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
                               QScrollArea,
                               QSpinBox, QSplitter, QVBoxLayout, QWidget)

from puente.biblioteca import LibraryError, MAX_PROMPT_IMPORT_BYTES
from puente.comfy import MAX_BATCH, MAX_SEED
import json

from puente.danbooru import to_tag
from puente.escena import foreign_character_tags, is_trait
from puente.etiquetas import split
from puente.perfiles import PROFILES, SIZES
from puente.png import metadata
from puente.refinador import character_prompt
from windows.disposicion import Paneles
from windows.archivos import edit_image, move_image, trash_image
from windows.control import ControlCard
from windows.loras import NAMES, compatible, family_of
from windows.modelos import model_title
from windows.sugerencias import NameSuggestions
from windows.ui import Card, FlowLayout, GeneratingOverlay, ImageView, Page, button, field, glyph, label, page_header, row, scroll
from windows.visor import Viewer, image_details

MAX_LORAS = 4
MAX_CHARACTERS = 10
COUNT_TAGS = {"solo", "1girl", "1boy", "1person", "1other", "multiple girls", "multiple boys", "multiple others"}
ANTI_CLONE = ("clone", "twins", "duplicate", "multiple persona", "multiple views")


def danbooru_count(count, word):
    if count <= 0:
        return []
    if count == 1:
        return [f"1{word}"]
    return [f"{count if count < 6 else '6+'}{word}s", f"multiple {word}s"]


def people_tags(prompts):
    """Etiquetas de cantidad por género según el 1girl / 1boy de cada ficha (el resto cuenta como «other»)."""
    girls = boys = others = 0
    for tags in prompts:
        lowered = {tag.lower() for tag in tags}
        if "1girl" in lowered:
            girls += 1
        elif "1boy" in lowered:
            boys += 1
        else:
            others += 1
    return danbooru_count(girls, "girl") + danbooru_count(boys, "boy") + danbooru_count(others, "other")



class FitWidth(QObject):
    """Ensancha la columna de controles hasta lo que pide su contenido: con escalas de Windows
    altas (150 % o más) el contenido supera el ancho fijo y se recortaba por la derecha."""

    def __init__(self, panel, area, content):
        super().__init__(panel)
        self.panel, self.area, self.content = panel, area, content
        instalar_filtro(content, self)
        QTimer.singleShot(0, self.fit)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Show, QEvent.Type.FontChange,
                            QEvent.Type.StyleChange):
            QTimer.singleShot(0, self.fit)
        return False

    def fit(self):
        margins = self.panel.layout().contentsMargins()
        bar = self.area.verticalScrollBar().sizeHint().width()
        need = self.content.minimumSizeHint().width() + bar + margins.left() + margins.right() + 4
        if self.panel.minimumWidth() != max(380, need):
            self.panel.setMinimumWidth(max(380, need))

class LoraRows(QWidget):
    """Hasta cuatro LoRA con su fuerza; las de otra familia quedan al final de cada lista."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.available, self.family, self.folder = [], "", None
        self.rows = []
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.setSpacing(6)
        self.add_button = button("Agregar LoRA", "add", "ghost")
        self.add_button.clicked.connect(lambda: (self.add_row(), self.changed.emit()))
        self.layout_.addWidget(self.add_button, 0, Qt.AlignmentFlag.AlignLeft)

    def fill(self, combo, selected):
        combo.blockSignals(True)
        combo.clear()
        same = [name for name in self.available if compatible(family_of(self.folder, name), self.family)]
        other = [name for name in self.available if name not in same]
        for name in same:
            combo.addItem(Path(name).stem, name)
        if other:
            combo.insertSeparator(combo.count())
            for name in other:
                combo.addItem(f"{Path(name).stem}  ({NAMES[family_of(self.folder, name)]})", name)
        if selected and combo.findData(selected) < 0:
            # Con el motor apagado la lista está vacía: no se sabe si falta, así que va solo el nombre.
            combo.addItem(f"{Path(selected).stem}  (no instalada)" if self.available else Path(selected).stem,
                          selected)
        combo.setCurrentIndex(max(0, combo.findData(selected)))
        combo.blockSignals(False)

    def add_row(self, name="", strength=1.0):
        if len(self.rows) >= MAX_LORAS:
            return
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(8)
        self.fill(combo, name)
        spin = QDoubleSpinBox(minimum=-3, maximum=3, singleStep=0.05, decimals=2, value=strength)
        spin.setFixedWidth(72)
        spin.setToolTip("Fuerza")
        remove = button("", "clear", "ghost", "Quitar")
        remove.setFixedWidth(36)
        widget = QWidget()
        widget.setLayout(row(combo, spin, remove, grow=0))
        self.layout_.insertWidget(self.layout_.count() - 1, widget)
        entry = (widget, combo, spin)
        self.rows.append(entry)
        combo.currentIndexChanged.connect(self.changed)
        spin.valueChanged.connect(self.changed)
        remove.clicked.connect(lambda: self.remove_row(entry))
        self.add_button.setEnabled(len(self.rows) < MAX_LORAS)

    def remove_row(self, entry, emit=True):
        self.rows.remove(entry)
        entry[0].setParent(None)
        entry[0].deleteLater()
        self.add_button.setEnabled(len(self.rows) < MAX_LORAS)
        if emit:
            self.changed.emit()

    def set_options(self, available, family, folder):
        self.available, self.family, self.folder = list(available), family, folder
        for _, combo, _ in self.rows:
            self.fill(combo, combo.currentData())

    def set_value(self, loras):
        for entry in list(self.rows):
            self.remove_row(entry, emit=False)
        for item in loras[:MAX_LORAS]:
            self.add_row(item["nombre"], float(item.get("fuerza", 1.0)))
        self.changed.emit()

    def value(self):
        return [{"nombre": combo.currentData(), "fuerza": round(spin.value(), 2)}
                for _, combo, spin in self.rows if combo.currentData()]


STATES = {"libre": "Listo para generar", "en_cola": "En cola…", "generando": "Generando…",
          "cancelando": "Cancelando…", "completada": "Imagen lista", "cancelada": "Generación cancelada",
          "error": "La generación falló"}


class RecentSource(QObject):
    """Las imágenes recientes de Crear con la misma interfaz que Galería, para abrirlas en el visor grande.
    El orden es el de la tira: primero la más nueva; «siguiente» va hacia las anteriores."""
    use_control = Signal(str)

    def __init__(self, create):
        super().__init__(create)
        self.create = create
        self.grid = create.view               # recibe el foco al cerrar el visor
        self.details = SimpleNamespace(text=lambda: self._details)
        self.use_control.connect(create.use_control_image)
        self._meta_key = None
        self._meta = {}
        self._details = ""

    def _rows(self):
        """(fila, ruta, pixmap) de las recientes que están guardadas en disco."""
        rows = []
        for index in range(self.create.recent.count()):
            data = self.create.recent.item(index).data(Qt.ItemDataRole.UserRole)
            if data and data[2] and Path(data[2]).is_file():
                rows.append((index, str(data[2]), data[0]))
        return rows

    def _paths(self):
        return [path for _, path, _ in self._rows()]

    @property
    def selected(self):
        return Path(self.create.current_path) if self.create.current_path else None

    @property
    def meta(self):
        path = self.selected
        key = (str(path), path.stat().st_mtime) if path and path.is_file() else None
        if key != self._meta_key:
            self._meta_key = key
            self._meta = metadata(path) if key else {}
            self._details = image_details(path, self._meta) if key else ""
        return self._meta

    def neighbor(self, path, step):
        paths = self._paths()
        if str(path) not in paths:
            return None
        index = paths.index(str(path)) + step
        return paths[index] if 0 <= index < len(paths) else None

    def position(self, path):
        paths = self._paths()
        return (paths.index(str(path)) if str(path) in paths else -1), len(paths)

    def edge(self, which):
        paths = self._paths()
        return paths[which] if paths else None

    @staticmethod
    def display_name(path):
        return Path(path).name

    def select_path(self, path):
        for index, candidate, _ in self._rows():
            if candidate == str(path):
                if self.create.recent.currentRow() != index or str(self.create.current_path) != candidate:
                    self.create.recent.setCurrentRow(index)
                    self.create.show_recent(self.create.recent.item(index))
                self.meta                     # deja listos los datos para el visor
                return True
        return False

    def quick_pixmap(self, path):
        for _, candidate, pixmap in self._rows():
            if candidate == str(path):
                return pixmap
        return None

    def thumb_rect(self, path, target):
        """Al abrir y cerrar, el visor crece desde el lienzo (o desde la miniatura de la tira)."""
        create = self.create
        if not create.isVisible():
            return None
        if str(path) == str(create.current_path):
            display = create.view._display()
            if display is None:
                return None
            rect = create.view._fit(display)
            return QRectF(target.mapFromGlobal(create.view.mapToGlobal(rect.topLeft().toPoint())), rect.size())
        for index, candidate, _ in self._rows():
            if candidate == str(path) and create.recent.isVisible():
                item = create.recent.item(index)
                rect = create.recent.visualItemRect(item)
                viewport = create.recent.viewport()
                if not rect.intersects(viewport.rect()):
                    return None
                icon = create.recent.iconSize()
                top_left = viewport.mapToGlobal(rect.center()) - QRectF(0, 0, icon.width(), icon.height()).center().toPoint()
                return QRectF(target.mapFromGlobal(top_left), QSizeF(icon))
        return None

    def reuse_prompt(self):
        info = self.meta
        if info.get("positivo"):
            self.create.set_prompts(info["positivo"], info.get("negativo", ""))

    def reveal_selected(self):
        self.create.show_in_folder()

    def edit_selected(self):
        return self.create.edit_current()

    def remove(self):
        return self.create.trash_current()


class Create(Page):
    open_motor = Signal()
    open_scene = Signal()
    start_motor = Signal()
    open_model_settings = Signal()
    open_gallery = Signal(str)
    selection_changed = Signal(list)   # ids de los personajes elegidos (para marcarlos en Personajes)
    shared_changed = Signal()   # la sesión de Crear cambió en el celular (llega desde el hilo del puente)

    def __init__(self, studio, scene, catalog, model_settings, preferences, output_root, loras_folder=lambda: None):
        super().__init__()
        self.studio = studio
        self.scene = scene
        self.catalog = catalog
        self.model_settings = model_settings
        self.preferences = preferences
        self.output_root = output_root
        self.loras_folder = loras_folder
        self.character = None
        self.selected_characters = []
        self.current = None
        self.current_path = None
        self.motor = "desconocido"
        self._applying = False
        self.shared_version = 0
        self.share_timer = QTimer(self, interval=600, singleShot=True)
        self.share_timer.timeout.connect(self.push_shared)
        self.layout_.addLayout(page_header("Crear", "Escribí la idea, elegí el modelo y generá."))
        # Controles y lienzo: el divisor se arrastra y queda guardado; en ventanas angostas se apilan.
        splitter = Paneles("crear", [430, 800], vertical=[3, 2])
        splitter.addWidget(self.build_controls())
        splitter.addWidget(self.build_canvas(), 1)
        self.layout_.addWidget(splitter, 1)
        self.restore()
        studio.state_changed.connect(self.show_state)
        studio.models_changed.connect(self.show_models)
        studio.loras_changed.connect(self.show_loras)
        studio.controlnets_changed.connect(self.control.set_models)
        studio.image_ready.connect(self.show_image)
        studio.motor_changed.connect(self.show_motor)
        model_settings.changed.connect(lambda name: name == self.models.currentData() and self.apply_model())
        catalog.changed.connect(self.load_characters)
        scene.changed.connect(self.show_scene)
        scene.changed.connect(self.queue_share)
        self.random_seed.toggled.connect(self.queue_share)
        self.seed.valueChanged.connect(self.queue_share)
        self.shared_changed.connect(self.pull_shared)
        catalog.library.listeners.append(lambda kind: kind == "crear" and self.shared_changed.emit())
        QShortcut(QKeySequence("Ctrl+Return"), self, self.start)
        QShortcut(QKeySequence("Ctrl+Enter"), self, self.start)
        self.clock = QTimer(self, interval=500)
        self.clock.timeout.connect(self.tick)
        self.clock.start()
        self.load_characters()
        self.show_scene()
        self.show_motor("desconocido")
        self.pull_shared(startup=True)

    # Construcción -----------------------------------------------------------------
    def build_controls(self):
        panel = QWidget()
        panel.setMinimumWidth(380)
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 6, 0)
        outer.setSpacing(12)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(12)

        model_card = Card("Modelo", icon="motor")
        self.models = QComboBox()
        self.models.setPlaceholderText("Iniciá el motor para ver los modelos")
        self.profile_badge = label("", "badge")
        self.profile_badge.hide()
        model_card.header.addWidget(self.profile_badge)
        model_card.add(self.models)
        self.profile_note = label("", "faint", True)
        model_card.add(self.profile_note)
        self.loras = LoraRows()
        self.lora_note = label("", "faint", True)
        self.lora_note.hide()
        model_card.add(field("LoRA", self.loras))
        model_card.add(self.lora_note)
        layout.addWidget(model_card)

        self.control = ControlCard(self.preferences)

        prompt_card = Card("Prompt", icon="edit")
        self.characters = QComboBox()
        # Ancho para el texto más largo de la cabecera, más la flecha (los nombres de la lista no cuentan).
        self.characters.setMinimumWidth(self.characters.fontMetrics().horizontalAdvance(f"Personajes ({MAX_CHARACTERS}/{MAX_CHARACTERS})") + 88)
        prompt_card.header.addWidget(self.characters)
        saved = button("Guardados", None, "ghost", "Cargar o importar un prompt guardado")
        self.saved_prompts = QMenu(saved)
        self.saved_prompts.aboutToShow.connect(self.show_saved_prompts)
        saved.setMenu(self.saved_prompts)
        prompt_card.header.addWidget(saved)
        # Refinar va debajo del prompt (en la cabecera quedaba cortado con la columna angosta).
        self.refine_button = button("Refinar idea", "spark", "ghost",
                                    "Convierte una idea escrita (en español o inglés) en etiquetas válidas para el motor "
                                    "y agrega los personajes nombrados. Consulta la web si hace falta.")
        self.refine_button.clicked.connect(self.refine_prompt)
        self.character_strip = QWidget()
        self.character_strip_layout = QHBoxLayout(self.character_strip)
        self.character_strip_layout.setContentsMargins(0, 0, 0, 0)
        self.character_strip_layout.setSpacing(8)
        self.character_scroll = QScrollArea()
        self.character_scroll.setWidgetResizable(True)
        self.character_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.character_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.character_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.character_scroll.setFixedHeight(82)
        self.character_scroll.setWidget(self.character_strip)
        self.character_scroll.hide()
        prompt_card.add(self.character_scroll)
        self.positive = QPlainTextEdit(placeholderText="Escribí la idea como te salga: «Romelia comiendo un helado en la "
                                                       "playa al atardecer». También sirven etiquetas: 1girl, long hair, smile…")
        self.positive.setMinimumHeight(110)
        self.character_negative = ""
        # Cualquier personaje por su nombre: con ficha se elige; sin ficha entra armado desde internet.
        self.character_name = QLineEdit(placeholderText="Nombre: Makima, Yor Forger, 2B… aunque no tenga ficha")
        self.character_name.setClearButtonEnabled(True)
        self.character_suggestions = NameSuggestions(
            self.character_name, lambda: [entry.get("nombre", "") for entry in self.catalog.entries])
        self.character_suggestions.chosen.connect(lambda _name: self.add_character())
        self.character_name.returnPressed.connect(self.add_character)
        self.character_add = button("Agregar", "spark", "ghost", "Suma el personaje al prompt con su aspecto y su ropa")
        self.character_add.clicked.connect(self.add_character)
        prompt_card.add(field("Agregar personaje", row(self.character_name, self.character_add)))
        prompt_card.add(field("Positivo", self.positive))
        refine_hint = label("Contale lo que querés. Después podés corregirlo: «, sacale el sombrero», «, ponela en un bosque de noche».", "faint", True)
        prompt_card.add(row(self.refine_button, refine_hint, None))
        self.scene_summary = label("", "hint", True)
        self.scene_summary.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scene_summary.mousePressEvent = lambda event: self.open_scene.emit()
        prompt_card.add(self.scene_summary)
        layout.addWidget(prompt_card)

        format_card = Card("Formato", icon="image")
        self.sizes = QComboBox()
        for key, name, width, height in SIZES:
            self.sizes.addItem(name, (width, height))
        self.sizes.activated.connect(lambda _: self.save_session())
        format_card.add(field("Relación de aspecto", self.sizes))
        self.seed = QSpinBox(minimum=0, maximum=2_147_483_647)
        self.random_seed = QCheckBox("Aleatoria")
        self.random_seed.setChecked(True)
        self.seed.setEnabled(False)
        self.random_seed.toggled.connect(lambda checked: self.seed.setEnabled(not checked))
        format_card.add(field("Semilla", row(self.seed, self.random_seed)))
        # Con la semilla fija cada tanda repite las mismas imágenes (semilla, semilla+1…): se avisa siempre,
        # también cuando la fijó «Fijar semilla», «Usar ajustes» o el celular por la sesión compartida.
        self.seed_warning = QLabel()
        self.seed_warning.setObjectName("warning")
        self.seed_warning.setWordWrap(True)
        self.seed_warning.setCursor(Qt.CursorShape.PointingHandCursor)
        self.seed_warning.setToolTip("Clic para volver a la semilla aleatoria")
        self.seed_warning.mousePressEvent = lambda _event: self.random_seed.setChecked(True)
        self.seed_warning.hide()
        format_card.add(self.seed_warning)
        self.random_seed.toggled.connect(self.update_seed_warning)
        self.seed.valueChanged.connect(self.update_seed_warning)
        self.count = QSpinBox(minimum=1, maximum=MAX_BATCH)
        self.count.setSuffix(" imagen")
        self.count.setToolTip(f"Cuántas imágenes crear con un solo Generar (hasta {MAX_BATCH}). "
                              "Cada una usa otra semilla y sortea de nuevo lo aleatorio de la Escena.")
        self.count.valueChanged.connect(lambda value: (self.count.setSuffix(" imagen" if value == 1 else " imágenes"),
                                                       self.update_seed_warning(), self.save_session()))
        format_card.add(field("Cantidad de imágenes", self.count))
        # Reescalado final con Real-ESRGAN anime: la imagen se genera, se controla y se retoca en 1080 y recién
        # después se agranda (unos segundos más por imagen).
        self.upscale = QComboBox()
        for name, value in (("Sin reescalar · 1080", "1080"), ("2K · 2560 px", "2k"), ("4K · 3840 px", "4k")):
            self.upscale.addItem(name, value)
        self.upscale.setToolTip("Tamaño final de la imagen. 2K y 4K la agrandan al final con un modelo hecho para "
                                "anime: las líneas quedan nítidas, no estiradas. Suma unos segundos por imagen. "
                                "«Sin reescalar» deja la imagen tal como sale.")
        self.upscale.activated.connect(lambda _: self.save_session())
        format_card.add(field("Resolución final", self.upscale))
        # Los pasos que siguen a cada imagen, cada uno con su interruptor: apagados, la imagen sale en lo que tarda
        # ComfyUI (con Turbo, unos 10 s).
        self.autocheck = QCheckBox("Autocontrol")
        self.autocheck.setToolTip("Compara cada imagen con la ficha (pelo, ojos, ropa, firmas, clones) y la rehace "
                                  "si salió mal. Suma unos segundos por imagen y una generación más cuando repite.")
        self.face_fix = QCheckBox("Retocar caras")
        self.face_fix.setToolTip("Redibuja de cerca las caras chicas (planos enteros, varios personajes). "
                                 "Suma unos 10 s por cara retocada.")
        self.sharpen = QCheckBox("Nitidez")
        self.sharpen.setToolTip("Una segunda pasada (×1,5 y vuelta al tamaño): ojos, iris y líneas finas salen "
                                "definidos. Suma unos 26 s por imagen.")
        for check, on in ((self.autocheck, True), (self.face_fix, True), (self.sharpen, False)):
            check.setChecked(on)
            check.toggled.connect(lambda _: self.save_session())
        self.gemini_polish = QCheckBox("Pulir con Gemini")
        self.gemini_polish.setToolTip("Gemini mira una imagen de cada tanda cuando ya está lista y la compara con el "
                                      "personaje; lo que sale mal seguido va con más peso en las próximas. No suma "
                                      "espera y funciona sin el autocontrol. Manda esa imagen a Google; las que tienen "
                                      "desnudez o ropa interior no.")
        self.gemini_polish.clicked.connect(self.set_gemini_polish)
        self.show_gemini_polish()
        format_card.add(field("Después de generar", row(self.autocheck, self.face_fix, self.sharpen, self.gemini_polish)))
        self.sampling = label("", "faint", True)
        configure = button("Configurar", "ajustes", "ghost",
                           "Negativo, calidad, pasos, CFG, sampler y scheduler de este modelo (Ajustes → Motores y modelos)")
        configure.clicked.connect(self.open_model_settings)
        format_card.add(row(self.sampling, configure, grow=0))
        layout.addWidget(format_card)
        layout.addWidget(self.control)
        layout.addStretch()
        for combo in content.findChildren(QComboBox):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(8)
        area = scroll(content)
        outer.addWidget(area, 1)
        self._fit_controls = FitWidth(panel, area, content)

        self.generate = button("Generar", "spark", "primary")
        self.generate.setIconSize(QSize(20, 20))
        self.generate.setMinimumHeight(52)
        self.stop = button("", "stop", "danger", "Detener la generación")
        self.stop.setFixedSize(52, 52)
        self.generate.clicked.connect(self.start)
        self.stop.clicked.connect(lambda: self.studio.cancel())
        self.notice = label("", "error", True)
        self.notice.hide()
        outer.addWidget(self.notice)
        outer.addLayout(row(self.generate, self.stop))
        outer.addWidget(label("Ctrl + Enter para generar", "faint"), 0, Qt.AlignmentFlag.AlignHCenter)

        self.loras.changed.connect(self.save_session)
        self.models.currentIndexChanged.connect(self.apply_model)
        self.characters.activated.connect(self.use_character)
        return panel

    def build_canvas(self):
        canvas = QFrame()
        canvas.setObjectName("canvas")
        layout = QVBoxLayout(canvas)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)
        self.state_label = label("Conectando…", "h2")
        self.elapsed = label("", "muted")
        self.result_badge = label("", "badgeCyan")
        self.result_badge.hide()
        layout.addLayout(row(self.state_label, self.elapsed, None, self.result_badge))
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        layout.addWidget(self.progress)

        self.view = ImageView("", arrows=True)
        self.view.step.connect(self.step_recent)
        self.view.setToolTip("Doble clic para verla en grande, con zoom y herramientas")
        instalar_filtro(self.view, self)
        self.viewer = None
        self.viewer_source = None
        self.offline = QWidget()
        empty = QVBoxLayout(self.offline)
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.setSpacing(10)
        empty.addWidget(glyph("power", 30, "#8b5cf6"), 0, Qt.AlignmentFlag.AlignHCenter)
        self.offline_title = label("El motor está apagado", "h2")
        self.offline_text = label("Iniciá ComfyUI para cargar los modelos y empezar a generar.", "muted", True)
        self.offline_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.offline_button = button("Iniciar motor", "play", "accent")
        self.offline_button.clicked.connect(self.start_motor)
        configure = button("Configurar motor", "motor", "ghost")
        configure.clicked.connect(self.open_motor)
        empty.addWidget(self.offline_title, 0, Qt.AlignmentFlag.AlignHCenter)
        # Centrado con resortes a los lados: alinearlo en el layout cortaba el texto con salto de línea
        # a media altura, y sin alinear quedaba pegado a la izquierda.
        self.offline_text.setMaximumWidth(460)
        centered = QHBoxLayout()
        centered.setContentsMargins(0, 0, 0, 0)
        centered.addStretch(1)
        centered.addWidget(self.offline_text, 100)
        centered.addStretch(1)
        empty.addLayout(centered)
        empty.addLayout(row(None, self.offline_button, configure, None))
        stack = QWidget()
        stack_layout = QGridLayout(stack)
        stack_layout.setContentsMargins(0, 0, 0, 0)
        stack_layout.addWidget(self.view, 0, 0)
        self.generating = GeneratingOverlay()
        stack_layout.addWidget(self.generating, 0, 0)
        stack_layout.addWidget(self.offline, 0, 0)
        layout.addWidget(stack, 1)

        self.info = label("", "faint")
        self.open_button = button("Ver en grande", "open", "ghost", "Visor con zoom y herramientas (doble clic en la imagen)")
        self.folder_button = button("Carpeta", "folder", "ghost")
        self.gallery_button = button("Galería", "image", "ghost", "Abrir esta carpeta en Galería")
        self.copy_image_button = button("Copiar imagen", "image", "ghost", "Copiar la imagen al portapapeles")
        self.copy_seed = button("Copiar semilla", "copy", "ghost")
        self.reuse_seed = button("Fijar semilla", "dice", "ghost", "Repetir con la misma semilla")
        # Las mismas opciones de Galería sobre la imagen lista.
        self.edit_button = button("Editar", "edit", "ghost", "Recortar, redimensionar, ajustes, filtros, texto y marco")
        self.move_button = button("", "save", "ghost", "Mover a otra carpeta")
        self.control_button = button("", "control", "ghost", "Usar como referencia de ControlNet")
        self.trash_button = button("", "delete", "danger", "Enviar a la papelera")
        for widget in (self.move_button, self.control_button, self.trash_button):
            widget.setFixedWidth(42)
        self.edit_button.clicked.connect(self.edit_current)
        self.move_button.clicked.connect(self.move_current)
        self.control_button.clicked.connect(lambda: self.current_path and self.use_control_image(str(self.current_path)))
        self.trash_button.clicked.connect(self.trash_current)
        self.open_button.clicked.connect(self.open_viewer)
        self.folder_button.clicked.connect(self.show_in_folder)
        self.gallery_button.clicked.connect(lambda: self.open_gallery.emit(str(self.current_path or "")))
        self.copy_seed.clicked.connect(lambda: self.current and QGuiApplication.clipboard().setText(str(self.current.get("semilla", ""))))
        self.reuse_seed.clicked.connect(self.fix_seed)
        self.copy_image_button.clicked.connect(self.copy_image)
        # Los botones bajan de renglón cuando el lienzo se angosta (antes se salían de la tarjeta y la desarmaban).
        self.result_actions = QWidget()
        actions = FlowLayout(self.result_actions, spacing=8)
        actions.setContentsMargins(0, 0, 0, 0)
        for widget in (self.info, self.open_button, self.folder_button, self.gallery_button, self.copy_image_button, self.copy_seed,
                       self.reuse_seed, self.edit_button, self.move_button, self.control_button, self.trash_button):
            actions.addWidget(widget)
        layout.addWidget(self.result_actions)
        self.recent = QListWidget()
        self.recent.setObjectName("thumbs")
        self.recent.setFlow(QListWidget.Flow.LeftToRight)
        self.recent.setWrapping(False)
        self.recent.setIconSize(QSize(72, 72))
        self.recent.setFixedHeight(96)
        self.recent.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.recent.hide()
        self.recent.itemClicked.connect(self.show_recent)
        layout.addWidget(self.recent)
        self.set_result_actions(False)
        return canvas

    # Estado ------------------------------------------------------------------------
    def show_motor(self, motor):
        self.motor = motor
        texts = {"apagado": ("El motor está apagado", "Iniciá ComfyUI para cargar los modelos y empezar a generar.", True),
                 "fallo": ("El motor se detuvo", "ComfyUI terminó con un error. Revisá el registro en Motor y modelos.", True),
                 "iniciando": ("Iniciando ComfyUI…", "La primera carga puede tardar un minuto.", False),
                 "desconocido": ("Conectando con el puente…", "", False)}
        training = self.studio.training()
        if training and motor in ("apagado", "fallo"):
            # Mientras se entrena una LoRA el puente no deja encender ComfyUI: la placa no alcanza para las dos cosas.
            self.offline_title.setText("La PC está entrenando una LoRA")
            self.offline_text.setText(f"{training}\nCuando termine vas a poder encender el motor y generar.")
            self.offline_button.setVisible(False)
        elif motor in texts:
            title, text, can_start = texts[motor]
            self.offline_title.setText(title)
            self.offline_text.setText(text)
            self.offline_button.setVisible(can_start)
        self.update_offline()

    def update_offline(self):
        empty = not self.studio.online and self.view.pixmap is None
        self.offline.setVisible(empty)
        if self.studio.online and self.view.pixmap is None:
            self.view.set_placeholder("La imagen aparecerá aquí", sparkles=True)
        elif not self.studio.online:
            self.view.set_placeholder("")

    def show_state(self, data):
        online = self.studio.online
        if not online:
            self.show_motor(self.motor)  # el aviso de entrenamiento cambia con cada paso
        job = data.get("trabajo", {})
        state = job.get("estado", "libre")
        busy = self.studio.busy()
        batch = job.get("lote") or {}
        total, ready = batch.get("total", 1), batch.get("terminadas", 0)
        text = STATES.get(state, state) if online else "Motor sin conexión"
        if total > 1 and state in ("en_cola", "generando"):
            text = f"Generando {min(ready + 1, total)} de {total}…"
        elif total > 1 and state == "completada":
            text = f"Lote listo · {batch.get('listas', total)} imágenes"
        self.state_label.setText(text)
        self.progress.setVisible(busy)
        if busy and online:
            width, height = self.sizes.currentData() if state == "en_cola" or not job.get("ancho") else (
                job["ancho"], job["alto"])
            fraction = ready / total if total > 1 else None
            title = "Cancelando…" if state == "cancelando" else "En cola…" if state == "en_cola" and not ready else (
                f"Imagen {min(ready + 1, total)} de {total}" if total > 1 else "Generando…")
            self.generating.set_progress(title, "La imagen aparecerá aquí al terminar", fraction, width / height)
            self.generating.start()
        else:
            self.generating.finish()
        self.generate.setEnabled(online and not busy and self.models.count() > 0)
        self.stop.setEnabled(online and state in ("en_cola", "generando"))
        if state == "error":
            self.notice.setText("ComfyUI no devolvió una imagen. Revisá el registro en Motor y modelos.")
            self.notice.show()
        self.update_offline()

    def tick(self):
        seconds = self.studio.elapsed()
        self.elapsed.setText(f"{seconds:.0f} s" if seconds else "")

    def show_models(self, models):
        selected = self.models.currentData() or self.preferences.value("crear/modelo", "", type=str)
        self.models.blockSignals(True)
        self.models.clear()
        for model in models:
            profile = PROFILES[model["perfil"]]["nombre"]
            self.models.addItem(f"{model_title(model)}  ·  {profile}", model["nombre"])
        index = self.models.findData(selected)
        self.models.setCurrentIndex(index if index >= 0 else 0 if models else -1)
        self.models.blockSignals(False)
        self.apply_model()
        self.show_loras(self.studio.loras)
        self.show_state(self.studio.state)

    def show_loras(self, loras):
        model = self.model()
        family = model["familia"] if model else ""
        self.loras.set_options(loras, family, self.loras_folder())

    def model(self):
        name = self.models.currentData()
        return next((model for model in self.studio.models if model["nombre"] == name), None)

    def apply_model(self):
        model = self.model()
        self.profile_badge.setVisible(model is not None)
        if model is None:
            self.profile_badge.setText("")
            self.profile_note.setText("")
            return
        values = self.model_settings.get(model)
        profile = PROFILES[values["perfil"]]
        self.profile_badge.setText(profile["nombre"])
        self.profile_note.setText(profile["nota"])
        self.sampling.setText(f"{values['pasos']} pasos · CFG {values['cfg']:g} · {values['sampler']} · "
                              f"{values['scheduler']}{' · calidad' if values['calidad'] else ''}"
                              f"{'' if values['clasificacion'] else ' · sin clasificación'}")
        if not self.preferences.value("crear/tamano", "", type=str):
            size = next((index for index, item in enumerate(SIZES) if item[0] == values["tamano"]), 0)
            self.sizes.setCurrentIndex(size)
        self.show_loras(self.studio.loras)
        self.control.set_family(model["familia"])
        if self.selected_characters:
            # Si el prompt de la ficha no se tocó, cambia al de la nueva familia (Danbooru ↔ LoRA).
            self.swap_character_prompt(getattr(self, "character_text", None))
            self.apply_character_loras()
        self.save_session()

    def load_characters(self):
        selected_ids = [entry.get("id") for entry in self.selected_characters]
        self.fill_character_menu(selected_ids)
        by_id = {entry.get("id"): entry for entry in self.catalog.entries}
        restored = getattr(self, "_restored_character_ids", set())
        self.selected_characters = [by_id[identifier] for identifier in (selected_ids or restored) if identifier in by_id]
        self._restored_character_ids = set()
        self.refresh_characters(update_prompt=False)

    def fill_character_menu(self, selected_ids=None):
        """Selector de personajes: los elegidos llevan ✓; elegir uno marcado lo quita (hasta 10 a la vez)."""
        if selected_ids is None:
            selected_ids = [entry.get("id") for entry in self.selected_characters]
        self.characters.blockSignals(True)
        self.characters.clear()
        count = len(selected_ids)
        self.characters.addItem(f"Personajes ({count}/{MAX_CHARACTERS})" if count else "Agregar personaje…", -1)
        order = sorted(range(len(self.catalog.entries)), key=lambda i: self.catalog.entries[i]["nombre"].casefold())
        for index in order:
            entry = self.catalog.entries[index]
            chosen = entry.get("id") in selected_ids
            self.characters.addItem(("✓  " if chosen else "     ") + entry["nombre"], index)
        self.characters.setEnabled(bool(self.catalog.entries))
        self.characters.setCurrentIndex(0)
        self.characters.blockSignals(False)

    def show_character_picker(self, anchor):
        menu = QMenu(self)
        if not self.catalog.entries:
            menu.addAction("Todavía no hay personajes: creálos en Personajes").setEnabled(False)
        chosen = [entry.get("id") for entry in self.selected_characters]
        full = len(chosen) >= MAX_CHARACTERS
        for entry in sorted(self.catalog.entries, key=lambda item: item["nombre"].casefold()):
            action = menu.addAction(entry["nombre"])
            action.setCheckable(True)
            action.setChecked(entry.get("id") in chosen)
            action.setEnabled(action.isChecked() or not full)
            action.triggered.connect(lambda checked=False, entry=entry: self.toggle_entry(entry))
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def use_character(self, position):
        index = self.characters.itemData(position)
        self.characters.setCurrentIndex(0)
        if index is None or index < 0:
            return
        self.toggle_entry(self.catalog.entries[index])

    def toggle_entry(self, entry):
        """Agrega o quita un personaje de Crear (desde el selector o desde la página Personajes)."""
        if any(item.get("id") == entry.get("id") for item in self.selected_characters):
            self.remove_character(entry.get("id"))
            return
        if len(self.selected_characters) >= MAX_CHARACTERS:
            self.notice.setText(f"Podés combinar hasta {MAX_CHARACTERS} personajes.")
            self.notice.show()
            return
        had_selection = bool(self.selected_characters)
        self.selected_characters.append(entry)
        self.refresh_characters(update_prompt=had_selection)
        if not had_selection:
            self.swap_character_prompt(None)
            self.character_negative = self.combined_character_negative()
            self.apply_character_loras()
            self.save_session()

    def refresh_characters(self, update_prompt=True):
        while self.character_strip_layout.count():
            item = self.character_strip_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for entry in self.selected_characters:
            chip = QFrame()
            chip.setObjectName("card")
            chip_layout = QHBoxLayout(chip)
            chip_layout.setContentsMargins(4, 4, 4, 4)
            chip_layout.setSpacing(5)
            chip.setFixedHeight(44)
            portrait = QLabel("👤")
            portrait.setFixedSize(34, 34)
            portrait.setAlignment(Qt.AlignmentFlag.AlignCenter)
            portrait.setStyleSheet("background:#20203a;border-radius:8px")
            path = self.catalog.library.portrait_path(entry)
            if path and path.is_file():
                pixmap = QPixmap(str(path))
                if not pixmap.isNull():
                    portrait.setPixmap(pixmap.scaled(34, 34, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                     Qt.TransformationMode.SmoothTransformation))
                    portrait.setText("")
            full = entry.get("nombre", "Personaje")
            name = QLabel()
            name.setStyleSheet("font-size:12px")
            font = name.font()
            font.setPixelSize(12)
            # Nombre largo: termina en «…» en vez de cortarse a mitad de letra; el completo queda en el tooltip.
            name.setText(QFontMetrics(font).elidedText(full, Qt.TextElideMode.ElideRight, 110))
            name.setToolTip(full)
            remove = button("", "clear", "ghost", f"Quitar a {entry.get('nombre', 'personaje')} de Crear")
            remove.setFixedSize(22, 22)
            remove.clicked.connect(lambda checked=False, identifier=entry.get("id"): self.remove_character(identifier))
            chip_layout.addWidget(portrait)
            chip_layout.addWidget(name)
            chip_layout.addWidget(remove)
            self.character_strip_layout.addWidget(chip)
        # Botón «+» al lado de los elegidos (también sin ninguno): abre el selector con los marcados.
        plus = QFrame()
        plus.setObjectName("card")
        plus.setFixedSize(44, 44)
        plus.setCursor(Qt.CursorShape.PointingHandCursor)
        plus.setToolTip(f"Agregar o quitar personajes (hasta {MAX_CHARACTERS})")
        plus_layout = QVBoxLayout(plus)
        plus_layout.setContentsMargins(0, 0, 0, 0)
        plus_label = QLabel("+")
        plus_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        plus_label.setStyleSheet("font-size:22px;font-weight:300;color:#c4b5fd;background:transparent")
        plus_layout.addWidget(plus_label)
        plus.mousePressEvent = lambda event, widget=plus: self.show_character_picker(widget)
        self.character_strip_layout.addWidget(plus)
        self.character_strip_layout.addStretch(1)
        self.character_scroll.setVisible(True)
        self.fill_character_menu()
        self.selection_changed.emit([entry.get("id") for entry in self.selected_characters])
        if len(self.selected_characters) < MAX_CHARACTERS and self.notice.text().startswith("Podés combinar"):
            self.notice.hide()
        self.character = self.selected_characters[0] if self.selected_characters else None
        if update_prompt and self.selected_characters:
            self.swap_character_prompt(getattr(self, "character_text", None))
            self.character_negative = self.combined_character_negative()
            self.apply_character_loras()
            self.save_session()
        elif not self.selected_characters:
            self.character_text = None
            self.character_negative = ""

    def remove_character(self, identifier):
        previous = getattr(self, "character_text", None)
        self.selected_characters = [entry for entry in self.selected_characters if entry.get("id") != identifier]
        self.refresh_characters(update_prompt=False)
        self.swap_character_prompt(previous)
        self.character_negative = self.combined_character_negative()
        self.apply_character_loras()
        self.save_session()

    def swap_character_prompt(self, previous):
        """Cambia solo la parte de las fichas en el prompt y conserva lo que escribió el usuario.

        previous: el texto de fichas anterior (None si no había personajes: todo lo escrito es del usuario).
        """
        new = self.combined_character_prompt() if self.selected_characters else ""
        old = {tag.lower() for tag in split(previous or "")}
        taken = {tag.lower() for tag in split(new)}
        current = self.positive.toPlainText()
        # Restos de otro personaje (de «usar ajustes», un prompt guardado o una ficha anterior): afuera.
        foreign = foreign_character_tags(current, self.catalog.entries, new) if new else set()
        # Pelo, ojos, pupilas o cuerpo escritos para el personaje anterior no pasan al nuevo: son de aquel.
        switched = bool(new) and new != (previous or "")
        extras = []
        for tag in split(current):
            key = tag.lower()
            if key in old or key in taken or (new and key in COUNT_TAGS) or to_tag(tag) in foreign:
                continue
            if switched and is_trait(tag):
                continue
            taken.add(key)
            extras.append(tag)
        self.character_text = new or None
        self.positive.setPlainText(", ".join(part for part in [new, ", ".join(extras)] if part))

    def combined_character_prompt(self):
        """Un personaje: su prompt. Varios: cuenta Danbooru por género (2girls, 1boy…) y las etiquetas de cada uno."""
        if len(self.selected_characters) == 1:
            return self.character_prompt(self.selected_characters[0])
        # Cantidad con peso: con 2 elegidos salen 2, con 3 salen 3.
        # El género sale de la identidad: el prompt Danbooru de Anima no trae 1girl / 1boy.
        count = people_tags([split(entry["positivo"]) + split(self.character_prompt(entry))
                             for entry in self.selected_characters])
        tags, seen = [f"({tag}:1.2)" for tag in count], set()
        for entry in self.selected_characters:
            for tag in split(self.character_prompt(entry)):
                if tag.lower() in COUNT_TAGS:
                    continue
                if tag not in seen:
                    tags.append(tag)
                    seen.add(tag)
        return ", ".join(tags)

    def combined_character_negative(self):
        # Contra los clones: que ningún personaje aparezca dos veces en la misma imagen.
        tags = list(ANTI_CLONE) if self.selected_characters else []
        if len(self.selected_characters) == 1:
            tags += ["multiple girls", "multiple boys", "2girls", "2boys"]
        elif len(self.selected_characters) > 1:
            tags += ["solo", "crowd"]   # ni uno menos ni gente de más
        for entry in self.selected_characters:
            for tag in split(", ".join((entry.get("negativo", ""), entry.get("ropa_negativo", "")))):
                if tag not in tags:
                    tags.append(tag)
        return ", ".join(tags)

    def character_prompt(self, entry):
        """Con Anima, el prompt Danbooru de la ficha; con WAI / Illustrious, las etiquetas de su sección."""
        model = self.model()
        return character_prompt(entry, model["familia"] if model else "")

    def use_entry(self, entry):
        """Aplica una ficha: su prompt para la familia del modelo, negativos y las LoRA de esa familia."""
        self.selected_characters = [entry]
        self.refresh_characters(update_prompt=False)
        positive = self.combined_character_prompt()
        self.character_text = positive
        self.character_negative = self.combined_character_negative()
        self.positive.setPlainText(positive)
        self.apply_character_loras()
        self.save_session()
        self.positive.setFocus()

    def apply_character_loras(self):
        model = self.model()
        family = model["familia"] if model else ""
        folder = self.loras_folder()
        chosen, seen, skipped, absent = [], set(), 0, 0
        for entry in self.selected_characters:
            for item in entry.get("loras", []):
                if folder and Path(folder).is_dir() and not (Path(folder) / item["nombre"]).is_file():
                    absent += 1
                elif not compatible(family_of(folder, item["nombre"]), family):
                    skipped += 1
                elif item["nombre"] not in seen and len(chosen) < MAX_LORAS:
                    chosen.append(item)
                    seen.add(item["nombre"])
        self.loras.set_value(chosen)
        notes = []
        if skipped:
            notes.append(f"{skipped} LoRA de personajes no compatibles con este modelo.")
        if absent:
            notes.append(f"{absent} LoRA de la ficha sin instalar: se genera sin ellas. "
                         "Descargalas desde Personajes → editar ficha → Buscar LoRA…")
        self.lora_note.setText(" ".join(notes))
        self.lora_note.setVisible(bool(notes))

    def set_prompts(self, positive, negative=""):
        self.selected_characters = []
        self.refresh_characters(update_prompt=False)
        self.character = None
        self.character_text = None
        self.character_negative = negative
        self.lora_note.hide()
        self.positive.setPlainText(positive)
        self.positive.setFocus()

    def show_saved_prompts(self):
        menu = self.saved_prompts
        menu.clear()
        menu.addAction("Importar prompts…", self.import_saved_prompts)
        menu.addSeparator()
        records = self.catalog.library.mobile()["prompts"]
        for record in records:
            menu.addAction(record["nombre"], lambda checked=False, record=record: self.load_saved_prompt(record))
        if not records:
            menu.addAction("Todavía no hay prompts guardados").setEnabled(False)

    def load_saved_prompt(self, record):
        self.set_prompts(record["positivo"], record.get("negativo", ""))
        self.save_session()

    def import_saved_prompts(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Importar prompts guardados", "", "Prompts de Kizuna Image Forge (*.txt *.json)")
        if not path:
            return
        try:
            with Path(path).open("rb") as file:
                data = file.read(MAX_PROMPT_IMPORT_BYTES + 1)
            if len(data) > MAX_PROMPT_IMPORT_BYTES:
                raise LibraryError("El archivo de prompts es demasiado grande.")
            result = self.catalog.library.import_prompts(data.decode("utf-8-sig"))
        except (OSError, UnicodeError, LibraryError) as error:
            QMessageBox.warning(self, "Importar prompts", str(error))
            return
        QMessageBox.information(self, "Importar prompts",
                                f"Importados {result['importados']} · Ya guardados {result['repetidos']}")

    def show_scene(self):
        tags = self.scene.summary()
        self.scene_summary.setText(f"Escena: {tags}" if tags else "Escena libre · tocá para elegir ropa, pose y fondo")
        self.scene_summary.setToolTip("Abrir Escena")

    # Refinador -------------------------------------------------------------------
    def set_gemini_polish(self, checked):
        from puente import gemini
        gemini.guardar_pulir(checked)
        self.show_gemini_polish()

    def show_gemini_polish(self):
        """Un solo ajuste (gemini.json) para la PC y el celular; sin Gemini activo no se puede prender."""
        from puente import gemini
        self.gemini_polish.setEnabled(bool(gemini.activo()))
        self.gemini_polish.setChecked(gemini.pule())

    def showEvent(self, event):
        super().showEvent(event)
        self.show_gemini_polish()   # se pudo cambiar en Ajustes o desde el celular

    def add_character(self):
        """Nombre → su ficha si existe; si no, su aspecto y ropa sacados de internet (puente /api/prompt/personaje)."""
        name = self.character_name.text().strip()
        if not name or not self.character_add.isEnabled():
            return
        character = self.combined_character_prompt() if self.selected_characters else ""
        taken = {tag.lower() for tag in split(character)}
        before = self.positive.toPlainText()
        extras = ", ".join(tag for tag in split(before) if tag.lower() not in taken)
        self.character_add.setEnabled(False)
        self.character_add.setText("Buscando…")
        self.notice.hide()

        def done(ok, data):
            self.character_add.setEnabled(True)
            self.character_add.setText("Agregar")
            problem = "" if ok else data.get("error", "No se pudo buscar el personaje.")
            if ok and data.get("ficha"):
                entry = next((e for e in self.catalog.entries if e.get("id") == data["ficha"]), None)
                if entry and all(e.get("id") != entry["id"] for e in self.selected_characters):
                    if len(self.selected_characters) < MAX_CHARACTERS:
                        self.toggle_entry(entry)
                    else:
                        problem = f"Se pueden combinar hasta {MAX_CHARACTERS} personajes."
            elif ok:
                if self.positive.toPlainText() != before:
                    problem = "El prompt cambió mientras buscaba. Tocá «Agregar» de nuevo."
                else:
                    self.positive.setPlainText(", ".join(part for part in [character, data.get("positivo", "")] if part))
                    self.save_session()
            if problem:
                self.notice.setText(problem)
                self.notice.show()
            else:
                self.character_name.clear()

        self.studio.request("/api/prompt/personaje", done, {"nombre": name, "texto": extras,
                                                            "personajes_prompt": character}, timeout=45_000)

    def refine_prompt(self):
        """Idea escrita → prompt válido para el motor, con los personajes nombrados (puente /api/prompt/refinar)."""
        character = self.combined_character_prompt() if self.selected_characters else ""
        taken = {tag.lower() for tag in split(character)}
        extras = ", ".join(tag for tag in split(self.positive.toPlainText()) if tag.lower() not in taken)
        if not extras.strip():
            self.notice.setText("Escribí una idea en el prompt (por ejemplo: «Romelia comiendo un helado en la playa»).")
            self.notice.show()
            self.positive.setFocus()
            return
        self.refine_button.setEnabled(False)
        self.refine_button.setText("Refinando…")
        self.notice.hide()

        def done(ok, data):
            self.refine_button.setEnabled(True)
            self.refine_button.setText("Refinar idea")
            if not ok:
                self.notice.setText(data.get("error", "No se pudo refinar el prompt."))
                self.notice.show()
                return
            by_id = {entry.get("id"): entry for entry in self.catalog.entries}
            chosen = {entry.get("id") for entry in self.selected_characters}
            for identifier in data.get("personajes", []):
                if identifier in by_id and identifier not in chosen and len(self.selected_characters) < MAX_CHARACTERS:
                    self.toggle_entry(by_id[identifier])
                    chosen.add(identifier)
            character = self.combined_character_prompt() if self.selected_characters else ""
            taken = {tag.lower() for tag in split(character)}
            refined = [tag for tag in split(data.get("positivo", ""))
                       if tag.lower() not in taken and not (character and tag.lower() in COUNT_TAGS)]
            self.character_text = character or None
            self.positive.setPlainText(", ".join(part for part in [character, ", ".join(refined)] if part))
            self.save_session()
            missing = data.get("sin_traducir") or []
            if missing:
                self.notice.setText("Sin traducir (revisalo a mano): " + ", ".join(missing))
                self.notice.show()
            elif data.get("aviso"):
                self.notice.setText(data["aviso"])
                self.notice.show()

        self.studio.request("/api/prompt/refinar", done, {"texto": extras, "personajes_prompt": character,
                                                         "modelo": self.models.currentData()}, timeout=45_000)

    # Generación -------------------------------------------------------------------
    def start(self):
        if not self.generate.isEnabled():
            return
        positive = self.positive.toPlainText().strip()
        if not positive:
            self.notice.setText("Escribí el prompt positivo.")
            self.notice.show()
            self.positive.setFocus()
            return
        width, height = self.sizes.currentData()
        model = self.model()
        values = self.model_settings.get(model) if model else {}
        base = split(values.get("negativo", ""))
        negative = ", ".join(base + [tag for tag in split(self.character_negative) if tag not in base])
        body = {"positivo": positive, "negativo": negative,
                "modelo": self.models.currentData(), "ancho": width, "alto": height,
                "loras": self.loras.value(), "escena": self.scene.parameters(), "cantidad": self.count.value(),
                "reescalar": self.upscale.currentData() or "1080",
                "autocontrol": self.autocheck.isChecked(), "retoque_cara": self.face_fix.isChecked(),
                "nitidez": self.sharpen.isChecked()}
        if values:
            body.update(pasos=values["pasos"], cfg=values["cfg"], sampler=values["sampler"],
                        scheduler=values["scheduler"], calidad=values["calidad"],
                        clasificacion=values["clasificacion"])
        if self.selected_characters:
            body["ropa_original"] = ", ".join(entry.get("ropa", "") for entry in self.selected_characters
                                                if entry.get("ropa", ""))
            body["ropa_negativo_original"] = ", ".join(entry.get("ropa_negativo", "") for entry in self.selected_characters
                                                         if entry.get("ropa_negativo", ""))
            # El puente separa lo escrito en Crear de la ficha y le da prioridad (junto con Escena).
            body["personajes_prompt"] = self.combined_character_prompt()
        if not self.random_seed.isChecked():
            body["semilla"] = min(self.seed.value(), MAX_SEED)
        self.notice.hide()
        self.generate.setEnabled(False)
        self.save_session()

        def done(ok, data):
            if not ok:
                self.notice.setText(data.get("error", "No se pudo iniciar la generación."))
                self.notice.show()
                self.show_state(self.studio.state)

        if not self.control.active():
            self.studio.generate(body, done)
            return
        fingerprint = self.control.fingerprint()
        if self.control.uploaded and self.control.uploaded[0] == fingerprint:
            body["control"] = self.control.parameters(self.control.uploaded[1])
            self.studio.generate(body, done)
            return

        def uploaded(ok, data):
            if not ok or not data.get("imagen"):
                done(False, {"error": data.get("error", "No se pudo subir la imagen de ControlNet a ComfyUI.")})
                return
            self.control.uploaded = (fingerprint, data["imagen"])
            body["control"] = self.control.parameters(data["imagen"])
            self.studio.generate(body, done)

        self.state_label.setText("Subiendo la referencia de ControlNet…")
        self.studio.upload_control(self.control.payload, uploaded)

    def use_control_image(self, path):
        if self.control.load(path):
            model = self.model()
            if model and model["familia"] == "anima":
                self.notice.setText("La referencia quedó cargada. Elegí un modelo Illustrious o NoobAI para usar ControlNet.")
                self.notice.show()

    def show_image(self, payload, job):
        pixmap = QPixmap()
        if not pixmap.loadFromData(payload):
            return
        self.current = job
        self.current_path = self.image_path(job)
        self.view.set_pixmap(pixmap, animate=True, duration=1250)
        self.shown_row = 0
        self.offline.hide()
        self.result_badge.setText(f'{pixmap.width()} × {pixmap.height()}' if job.get("reescalar") else
                                  f'{job.get("ancho", pixmap.width())} × {job.get("alto", pixmap.height())}')
        self.result_badge.show()
        self.info.setText(f'Semilla {job.get("semilla", "—")} · {job.get("pasos", "—")} pasos · CFG {job.get("cfg", "—")}')
        self.set_result_actions(True)
        item = QListWidgetItem(QIcon(pixmap.scaled(144, 144, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                   Qt.TransformationMode.SmoothTransformation)), "")
        item.setData(Qt.ItemDataRole.UserRole, (pixmap, job, self.current_path))
        self.recent.insertItem(0, item)
        self.recent.setCurrentRow(0)
        while self.recent.count() > 24:
            self.recent.takeItem(self.recent.count() - 1)
        self.recent.show()
        self.update_steps()

    def show_recent(self, item):
        pixmap, job, path = item.data(Qt.ItemDataRole.UserRole)
        self.current, self.current_path = job, path
        # Pase lateral en la dirección del recorrido (la tira va de la más nueva a la más vieja).
        row = self.recent.row(item)
        before = getattr(self, "shown_row", row)
        self.shown_row = row
        slide = (row > before) - (row < before)
        if slide:
            self.view.set_pixmap(pixmap, slide=slide)
        else:
            self.view.set_pixmap(pixmap, animate=True, duration=380)
        self.update_steps()
        self.info.setText(f'Semilla {job.get("semilla", "—")} · {job.get("pasos", "—")} pasos · CFG {job.get("cfg", "—")}')
        self.set_result_actions(True)

    def step_recent(self, direction):
        """Flechas del lienzo: recorre las imágenes recientes (la tira de abajo, de la más nueva a la más vieja)."""
        row = self.recent.currentRow() if self.recent.currentRow() >= 0 else 0
        target = row + direction   # igual que la tira: a la derecha, las anteriores
        if 0 <= target < self.recent.count():
            self.recent.setCurrentRow(target)
            self.show_recent(self.recent.item(target))

    def open_viewer(self):
        """El mismo visor grande de Galería, recorriendo las imágenes recientes de Crear."""
        if not self.current_path or not Path(self.current_path).is_file():
            return
        if self.viewer is None:
            self.viewer_source = RecentSource(self)
            self.viewer = Viewer(self.viewer_source, self.window())
        self.viewer_source.meta
        self.viewer.open(str(self.current_path), self.viewer_source.thumb_rect(self.current_path, self.viewer))

    def eventFilter(self, obj, event):
        if obj is getattr(self, "view", None) and event.type() == QEvent.Type.MouseButtonDblClick:
            if event.button() == Qt.MouseButton.LeftButton and self.current_path:
                self.open_viewer()
                return True
        return super().eventFilter(obj, event)

    def update_steps(self):
        row = self.recent.currentRow() if self.recent.currentRow() >= 0 else 0
        self.view.set_steps(row > 0, row < self.recent.count() - 1)

    def image_path(self, job):
        image = job.get("imagen") or {}
        root = self.output_root()
        if not root or not image.get("filename"):
            return None
        path = Path(root) / image.get("subfolder", "") / image["filename"]
        return path if path.is_file() else None

    def set_result_actions(self, enabled):
        self.result_actions.setVisible(enabled)
        has_file = enabled and self.current_path is not None
        self.open_button.setEnabled(has_file)
        self.folder_button.setEnabled(has_file)
        for widget in (self.edit_button, self.move_button, self.control_button, self.trash_button):
            widget.setEnabled(has_file)
        self.gallery_button.setEnabled(enabled)
        self.copy_seed.setEnabled(enabled)
        self.reuse_seed.setEnabled(enabled)

    def edit_current(self):
        """Abre el editor sobre la imagen actual. Devuelve la ruta guardada (o None)."""
        saved = edit_image(self, self.current_path)
        if not saved:
            return None
        pixmap = QPixmap(str(saved))
        if pixmap.isNull():
            return None
        job = dict(self.current or {})
        if Path(saved) == Path(self.current_path):
            item = self.recent.currentItem()
            if item is not None:
                item.setData(Qt.ItemDataRole.UserRole, (pixmap, job, Path(saved)))
                item.setIcon(QIcon(pixmap.scaled(144, 144, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                 Qt.TransformationMode.SmoothTransformation)))
        else:
            item = QListWidgetItem(QIcon(pixmap.scaled(144, 144, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                       Qt.TransformationMode.SmoothTransformation)), "")
            item.setData(Qt.ItemDataRole.UserRole, (pixmap, job, Path(saved)))
            self.recent.insertItem(0, item)
            self.recent.setCurrentRow(0)
        self.current_path = Path(saved)
        self.view.set_pixmap(pixmap, animate=True, duration=420)
        self.result_badge.setText(f"{pixmap.width()} × {pixmap.height()}")
        self.info.setText(f"Editada · {Path(saved).name}")
        self.update_steps()
        return saved

    def move_current(self):
        target = move_image(self, self.current_path)
        if target is None:
            return
        self.current_path = target
        item = self.recent.currentItem()
        if item is not None:
            pixmap, job, _ = item.data(Qt.ItemDataRole.UserRole)
            item.setData(Qt.ItemDataRole.UserRole, (pixmap, job, target))
        self.info.setText(f"Movida a {target.parent}")

    def trash_current(self):
        """Manda la imagen actual a la papelera. Devuelve True si se borró."""
        if not trash_image(self, self.current_path):
            return False
        row = self.recent.currentRow()
        if row >= 0:
            self.recent.takeItem(row)
        if self.recent.count():
            row = min(max(row, 0), self.recent.count() - 1)
            self.recent.setCurrentRow(row)
            self.show_recent(self.recent.item(row))
        else:
            self.recent.hide()
            self.current, self.current_path = None, None
            self.view.set_pixmap(QPixmap())
            self.result_badge.hide()
            self.set_result_actions(False)
            self.update_steps()
        return True

    def copy_image(self):
        if self.current_path:
            image = QImage(str(self.current_path))
            if not image.isNull():
                QGuiApplication.clipboard().setImage(image)

    def show_in_folder(self):
        if self.current_path:
            import subprocess
            subprocess.Popen(["explorer", "/select,", str(self.current_path)])

    def fix_seed(self):
        if self.current and "semilla" in self.current:
            self.random_seed.setChecked(False)
            self.seed.setValue(min(int(self.current["semilla"]), self.seed.maximum()))

    # Sesión -------------------------------------------------------------------------
    def restore(self):
        self.positive.setPlainText(self.preferences.value("crear/positivo", "", type=str))
        self.character_negative = self.preferences.value("crear/negativo_ficha", "", type=str)
        try:
            self._restored_character_ids = json.loads(self.preferences.value("crear/personajes", "[]", type=str))
        except (ValueError, TypeError):
            self._restored_character_ids = []
        self.count.blockSignals(True)   # sin guardar a medias: el resto de la sesión todavía no se restauró
        self.count.setValue(max(1, min(MAX_BATCH, self.preferences.value("crear/cantidad", 1, type=int))))
        self.count.setSuffix(" imagen" if self.count.value() == 1 else " imágenes")
        self.count.blockSignals(False)
        self.update_seed_warning()
        reescalar = self.upscale.findData(self.preferences.value("crear/reescalar", "1080", type=str))
        self.upscale.setCurrentIndex(max(0, reescalar))
        for check, key, on in ((self.autocheck, "crear/autocontrol", True), (self.face_fix, "crear/retoque_cara", True),
                               (self.sharpen, "crear/nitidez", False)):
            check.blockSignals(True)
            check.setChecked(self.preferences.value(key, on, type=bool))
            check.blockSignals(False)
        tamano = self.preferences.value("crear/tamano", "", type=str)
        index = next((i for i, item in enumerate(SIZES) if item[0] == tamano), -1)
        if index >= 0:
            self.sizes.setCurrentIndex(index)
        try:
            self.loras.set_value(json.loads(self.preferences.value("crear/loras", "[]", type=str)))
        except (ValueError, TypeError, KeyError):
            pass
        self.positive.textChanged.connect(self.save_session)

    def update_generate_label(self):
        """El botón dice cuántas imágenes va a crear: «Generar · 3», y avisa si la semilla está fija."""
        if hasattr(self, "generate"):
            count = self.count.value()
            text = f"Generar · {count}" if count > 1 else "Generar"
            self.generate.setText(text if self.random_seed.isChecked() else f"{text} · semilla fija")

    def update_seed_warning(self, *_):
        fixed = not self.random_seed.isChecked()
        if fixed:
            first = self.seed.value()
            seeds = str(first) if self.count.value() == 1 else f"{first} a {first + self.count.value() - 1}"
            self.seed_warning.setText(f"⚠ Semilla fija ({seeds}): cada tanda repite las mismas imágenes. "
                                      "Clic aquí para volver a «Aleatoria».")
        self.seed_warning.setVisible(fixed)
        self.update_generate_label()

    def save_session(self):
        if self.models.currentData():
            self.preferences.setValue("crear/modelo", self.models.currentData())
        self.preferences.setValue("crear/loras", json.dumps(self.loras.value()))
        self.preferences.setValue("crear/positivo", self.positive.toPlainText())
        self.preferences.setValue("crear/negativo_ficha", self.character_negative)
        self.preferences.setValue("crear/personajes", json.dumps([entry.get("id") for entry in self.selected_characters]))
        self.preferences.setValue("crear/tamano", SIZES[self.sizes.currentIndex()][0])
        self.preferences.setValue("crear/cantidad", self.count.value())
        self.preferences.setValue("crear/reescalar", self.upscale.currentData() or "1080")
        self.preferences.setValue("crear/autocontrol", self.autocheck.isChecked())
        self.preferences.setValue("crear/retoque_cara", self.face_fix.isChecked())
        self.preferences.setValue("crear/nitidez", self.sharpen.isChecked())
        self.queue_share()

    # Sesión compartida con el celular ------------------------------------------------
    def queue_share(self, *_):
        if not self._applying:
            self.share_timer.start()

    def shared_state(self):
        return {"modelo": self.models.currentData() or self.preferences.value("crear/modelo", "", type=str),
                "positivo": self.positive.toPlainText(), "negativo_ficha": self.character_negative,
                "personajes": [entry.get("id") for entry in self.selected_characters if entry.get("id")],
                "personaje_texto": getattr(self, "character_text", None),
                "tamano": SIZES[self.sizes.currentIndex()][0], "loras": self.loras.value(),
                "escena": {key: value for key, value in self.scene.parameters().items() if value},
                "semilla_azar": self.random_seed.isChecked(), "semilla": self.seed.value(),
                "cantidad": self.count.value(), "reescalar": self.upscale.currentData() or "1080",
                "autocontrol": self.autocheck.isChecked(), "retoque_cara": self.face_fix.isChecked(),
                "nitidez": self.sharpen.isChecked(),
                # El muestreo tomado de una imagen solo existe en el celular: se conserva.
                "ajustes_imagen": self.catalog.library.create_session().get("ajustes_imagen")}

    def push_shared(self):
        try:
            saved = self.catalog.library.save_create_session(self.shared_state(), "pc")
            self.shared_version = saved["version"]
        except Exception:
            pass

    def pull_shared(self, startup=False):
        data = self.catalog.library.create_session()
        version = int(data.get("version", 0))
        if startup and not version:
            self.queue_share()   # primera vez: la sesión de la PC pasa a ser la compartida
            return
        if version <= self.shared_version or (data.get("autor") == "pc" and not startup):
            self.shared_version = max(self.shared_version, version)
            return
        self.shared_version = version
        self.share_timer.stop()
        self._applying = True
        try:
            self.apply_shared(data)
        finally:
            self._applying = False

    def apply_shared(self, data):
        """Aplica lo que se eligió en el celular: modelo, personajes, prompt, LoRA, formato, semilla y escena."""
        model = data.get("modelo") or ""
        if model:
            self.preferences.setValue("crear/modelo", model)
            index = self.models.findData(model)
            if index >= 0 and index != self.models.currentIndex():
                self.models.blockSignals(True)
                self.models.setCurrentIndex(index)
                self.models.blockSignals(False)
                values = self.model_settings.get(self.model())
                profile = PROFILES[values["perfil"]]
                self.profile_badge.setText(profile["nombre"])
                self.profile_note.setText(profile["nota"])
                self.control.set_family(self.model()["familia"])
                self.show_loras(self.studio.loras)
        by_id = {entry.get("id"): entry for entry in self.catalog.entries}
        self.selected_characters = [by_id[identifier] for identifier in data.get("personajes", [])
                                    if identifier in by_id][:MAX_CHARACTERS]
        self.refresh_characters(update_prompt=False)
        self.character_text = data.get("personaje_texto") if self.selected_characters else None
        self.character_negative = data.get("negativo_ficha", "")
        if self.positive.toPlainText() != data.get("positivo", ""):
            self.positive.setPlainText(data.get("positivo", ""))
        self.loras.set_value(data.get("loras", []))
        self.lora_note.hide()
        size = next((i for i, item in enumerate(SIZES) if item[0] == data.get("tamano")), -1)
        if size >= 0:
            self.sizes.setCurrentIndex(size)
        self.random_seed.setChecked(data.get("semilla_azar", True) is not False)
        if isinstance(data.get("semilla"), int):
            self.seed.setValue(min(data["semilla"], self.seed.maximum()))
        if isinstance(data.get("cantidad"), int):
            self.count.setValue(max(1, min(MAX_BATCH, data["cantidad"])))
        if data.get("reescalar") in ("1080", "2k", "4k"):
            self.upscale.setCurrentIndex(max(0, self.upscale.findData(data["reescalar"])))
        for check, key in ((self.autocheck, "autocontrol"), (self.face_fix, "retoque_cara"), (self.sharpen, "nitidez")):
            if isinstance(data.get(key), bool):
                check.setChecked(data[key])
        scene = data.get("escena") or {}
        self.scene.set_choices(scene)
        self.scene.custom.setText(scene.get("ropa_personalizada", ""))
        self.save_session()
