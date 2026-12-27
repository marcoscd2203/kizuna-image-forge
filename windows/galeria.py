import json
import os
import subprocess
import threading
from collections import OrderedDict
from pathlib import Path
from tempfile import NamedTemporaryFile

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, QSize, QSizeF, Qt, QTimer, QUrl, Signal
from windows.disposicion import instalar_filtro
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QIcon, QImage, QImageReader, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPlainTextEdit,
                               QStyle, QVBoxLayout)

from puente.biblioteca import TRASH, UNSAVED
from puente.png import metadata
from windows.disposicion import Paneles
from windows.archivos import edit_image, move_image, trash_image
from windows.ui import Card, ImageView, Page, breakable, button, label, page_header, row
from windows.visor import ImageLoader, Viewer, image_details, line_icon

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
THUMB = 168
PREVIEW = 1100


def images_in(folder, with_times=False):
    folder = Path(folder)
    if not folder.is_dir():
        return []
    files = []
    pending = [folder]
    while pending:
        current = pending.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name not in (TRASH, UNSAVED):
                                pending.append(Path(entry.path))
                        elif Path(entry.name).suffix.lower() in IMAGE_EXTENSIONS and entry.is_file():
                            files.append((entry.stat().st_mtime, Path(entry.path)))
                    except OSError:
                        continue
        except OSError:
            continue
    files.sort(key=lambda item: item[0], reverse=True)
    return [(path, stamp) for stamp, path in files] if with_times else [path for _, path in files]


def make_thumb(path, side=THUMB * 2):
    """Miniatura cuadrada con esquinas redondeadas (se arma en el hilo de carga, no en el de la interfaz)."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid():
        reader.setScaledSize(size.scaled(QSize(side, side), Qt.AspectRatioMode.KeepAspectRatioByExpanding))
    image = reader.read()
    if image.isNull():
        return QImage()
    square = min(image.width(), image.height())
    crop = image.copy((image.width() - square) // 2, (image.height() - square) // 4, square, square)
    out = QImage(square, square, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    radius = square * 0.06
    clip.addRoundedRect(QRectF(0, 0, square, square), radius, radius)
    painter.setClipPath(clip)
    painter.drawImage(0, 0, crop)
    painter.end()
    return out


class ThumbLoader(QObject):
    """Arma las miniaturas en un hilo. Las que están a la vista pasan adelante de la cola."""
    ready = Signal(str, float, QImage)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.order = []
        self.waiting = set()
        self.cond = threading.Condition()
        self.thread = None

    def set_queue(self, jobs):
        with self.cond:
            self.order = list(jobs)
            self.waiting = {path for path, _ in self.order}
            self._start()

    def add(self, path, stamp):
        with self.cond:
            if path not in self.waiting:
                self.waiting.add(path)
                self.order.insert(0, (path, stamp))
            self._start()

    def prioritize(self, paths):
        with self.cond:
            wanted = [path for path in paths if path in self.waiting]
            if not wanted:
                return
            jobs = {path: stamp for path, stamp in self.order if path in set(wanted)}
            self.order = [(path, jobs[path]) for path in wanted if path in jobs] + \
                         [job for job in self.order if job[0] not in jobs]

    def _start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="galeria-miniaturas", daemon=True)
            self.thread.start()
        self.cond.notify()

    def _run(self):
        while True:
            with self.cond:
                while not self.order:
                    self.cond.wait()
                path, stamp = self.order.pop(0)
                self.waiting.discard(path)
            try:
                image = make_thumb(path)
            except Exception:  # noqa: BLE001 - un archivo dañado no debe frenar la cola
                image = QImage()
            self.ready.emit(path, stamp, image)


class GalleryScan(QObject):
    finished = Signal(int, list)


def load_folder(config, default):
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
        return Path(data["output_folder"])
    except (OSError, ValueError, TypeError, KeyError):
        return default


def save_folder(config, folder):
    config.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=config.parent, delete=False, mode="w", encoding="utf-8") as file:
        temp = Path(file.name)
        json.dump({"output_folder": str(folder)}, file)
    try:
        temp.replace(config)
    finally:
        temp.unlink(missing_ok=True)


def _placeholder():
    pixmap = QPixmap(THUMB * 2, THUMB * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 12))
    painter.drawRoundedRect(QRectF(0, 0, THUMB * 2, THUMB * 2), THUMB * 0.12, THUMB * 0.12)
    painter.end()
    return QIcon(pixmap)


def _icon_button(icon, tip, kind=None, text=""):
    widget = button(text, None, kind, tip)
    widget.setIcon(line_icon(icon, "#fca5a5" if kind == "danger" else "#f0f0f7"))
    widget.setIconSize(QSize(18, 18))
    if not text:
        widget.setFixedWidth(40)
    return widget


class Gallery(Page):
    use_prompt = Signal(str, str)

    def __init__(self, folder):
        super().__init__()
        self.folder = Path(folder)
        self.paths = []
        self.items = {}                   # ruta → ítem de la grilla
        self.stamps = {}                  # ruta → fecha de modificación (clave de la caché de miniaturas)
        self.selected = None
        self.cache = OrderedDict()        # (ruta, fecha) → QIcon
        self.previews = OrderedDict()     # ruta → QPixmap de la vista lateral
        self.preview_slide = 0
        self.viewer = None
        self.placeholder = None
        self.scan = GalleryScan(self)
        self.scan.finished.connect(self.finish_reload)
        self.scan_token = 0
        self.scan_selection = None
        self.thumbs = ThumbLoader(self)
        self.thumbs.ready.connect(self._thumb_ready)
        self.preview_loader = ImageLoader(self)
        self.preview_loader.loaded.connect(self._preview_ready)
        self.search = QLineEdit(placeholderText="Buscar por nombre")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(240)
        self.search.textChanged.connect(self.filter)
        refresh = button("Actualizar", "refresh")
        refresh.clicked.connect(self.reload)
        open_folder = button("Abrir carpeta", "folder")
        open_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder))))
        header = page_header("Galería", "", self.search, refresh, open_folder)
        self.subtitle = header.subtitle
        self.layout_.addLayout(header)

        body = Paneles("galeria", [800, 380])
        self.layout_.addWidget(body, 1)
        self.grid = QListWidget()
        self.grid.setObjectName("thumbs")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setIconSize(QSize(THUMB, THUMB))
        self.grid.setGridSize(QSize(THUMB + 16, THUMB + 16))
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setMovement(QListWidget.Movement.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.grid.verticalScrollBar().setSingleStep(36)
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self.context_menu)
        self.grid.currentItemChanged.connect(lambda item, _: self.show_item(item))
        self.grid.itemDoubleClicked.connect(lambda item: self.open_viewer())
        instalar_filtro(self.grid, self)
        self.priority = QTimer(self, singleShot=True, interval=40)
        self.priority.timeout.connect(self._prioritize)
        self.grid.verticalScrollBar().valueChanged.connect(lambda _: self.priority.start())
        self.empty = label("", "empty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        holder = QFrame()
        holder.setObjectName("card")
        holder_layout = QVBoxLayout(holder)
        holder_layout.setContentsMargins(10, 10, 10, 10)
        holder_layout.addWidget(self.grid)
        holder_layout.addWidget(self.empty)
        body.addWidget(holder, 1)

        side = Card(margins=16)
        side.setFixedWidth(380)
        self.view = ImageView("Elegí una imagen", arrows=True)
        self.view.step.connect(self.step)
        self.view.setMinimumHeight(300)
        self.view.setToolTip("Doble clic para verla en grande")
        instalar_filtro(self.view, self)
        side.add(self.view, 1)
        self.name = label("", "h2", True)
        self.details = label("", "faint", True)
        side.add(self.name)
        side.add(self.details)
        self.prompt = QPlainTextEdit(readOnly=True)
        self.prompt.setFixedHeight(96)
        self.prompt.setPlaceholderText("Sin prompt guardado en la imagen")
        side.add(self.prompt)
        self.expand = _icon_button("expand", "Ver en grande (Enter)", text="Ver en grande")
        self.reuse = _icon_button("spark", "Usar el prompt en Crear", "accent", "Usar en Crear")
        self.copy = _icon_button("copy", "Copiar el prompt")
        self.copy_picture = _icon_button("image", "Copiar la imagen (Ctrl+C)")
        self.edit = _icon_button("edit", "Editar: recortar, redimensionar, ajustes, filtros, texto y marco")
        self.move_button = _icon_button("move", "Mover a otra carpeta")
        self.reveal = _icon_button("folder", "Mostrar en el Explorador")
        self.trash = _icon_button("trash", "Enviar a la papelera (Supr)", "danger")
        side.add(row(self.expand, self.reuse))
        side.add(row(self.copy, self.copy_picture, self.edit, self.move_button, self.reveal, None, self.trash))
        body.addWidget(side)
        self.actions = (self.expand, self.reuse, self.copy, self.copy_picture, self.edit, self.move_button,
                        self.reveal, self.trash)
        self.expand.clicked.connect(self.open_viewer)
        self.copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.prompt.toPlainText()))
        self.copy_picture.clicked.connect(self.copy_image)
        self.reuse.clicked.connect(self.reuse_prompt)
        self.reveal.clicked.connect(self.reveal_selected)
        self.trash.clicked.connect(self.remove)
        self.edit.clicked.connect(self.edit_selected)
        self.move_button.clicked.connect(self.move_selected)
        self.meta = {}
        self.show_item(None)

    # Carga ---------------------------------------------------------------------------------------------------------

    def set_folder(self, folder):
        self.folder = Path(folder)
        self.reload()

    def reload(self):
        self.scan_token += 1
        token = self.scan_token
        self.scan_selection = self.selected
        folder = self.folder
        self.subtitle.setText(f"Buscando imágenes · {breakable(folder)}")
        threading.Thread(target=lambda: self.scan.finished.emit(token, images_in(folder, True)),
                         name="galeria-scan", daemon=True).start()

    def finish_reload(self, token, found):
        if token != self.scan_token:
            return
        selected = str(self.scan_selection) if self.scan_selection else None
        if self.placeholder is None:
            self.placeholder = _placeholder()
        self.grid.blockSignals(True)
        self.grid.clear()
        self.items.clear()
        self.paths = [path for path, _ in found]
        self.stamps = {str(path): stamp for path, stamp in found}
        jobs = []
        current = None
        for path, stamp in found:
            item = self._make_item(path)
            self.grid.addItem(item)
            if (str(path), stamp) not in self.cache:
                jobs.append((str(path), stamp))
            if str(path) == selected:
                current = item
        self.grid.blockSignals(False)
        self.thumbs.set_queue(jobs)
        self.empty.setText("Todavía no hay imágenes en esta carpeta.\nLo que generes en Crear aparece acá."
                           if self.folder.is_dir() else "La carpeta de imágenes no existe. Elegila en Ajustes.")
        count = len(self.paths)
        self.empty.setVisible(not count)
        self.grid.setVisible(bool(count))
        self.filter()
        if current is not None and not current.isHidden():
            self.grid.setCurrentItem(current)
            self.grid.scrollToItem(current)
        elif count:
            self.grid.setCurrentRow(self._visible_rows()[0] if self._visible_rows() else 0)
        self.show_item(self.grid.currentItem())
        self.priority.start()

    def _make_item(self, path):
        path = str(path)
        cached = self.cache.get((path, self.stamps.get(path)))
        item = QListWidgetItem(cached or self.placeholder, "")
        item.setData(Qt.ItemDataRole.UserRole, path)
        item.setToolTip(Path(path).name)
        item.setSizeHint(QSize(THUMB + 8, THUMB + 8))
        self.items[path] = item
        return item

    def _thumb_ready(self, path, stamp, image):
        if image.isNull():
            return
        icon = QIcon(QPixmap.fromImage(image))
        self.cache[(path, stamp)] = icon
        while len(self.cache) > 6000:
            self.cache.popitem(last=False)
        item = self.items.get(path)
        if item is not None and self.stamps.get(path) == stamp:
            item.setIcon(icon)

    def _prioritize(self):
        """Lo que está a la vista (y un poco más abajo) se carga primero."""
        if not self.grid.count():
            return
        viewport = self.grid.viewport()
        start = self.grid.indexAt(QPoint(THUMB // 2, THUMB // 2))
        first = start.row() if start.isValid() else 0
        cells = max(1, viewport.width() // (THUMB + 16)) * (viewport.height() // (THUMB + 16) + 3)
        paths = []
        index = max(0, first - 2)
        while index < self.grid.count() and len(paths) < cells:
            item = self.grid.item(index)
            if not item.isHidden():
                paths.append(item.data(Qt.ItemDataRole.UserRole))
            index += 1
        self.thumbs.prioritize(paths)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.priority.start()
        QTimer.singleShot(0, self._fit_grid)

    def _fit_grid(self):
        """Reparte el ancho entre las columnas para no dejar una franja vacía a la derecha."""
        # Misma cuenta que hace Qt al acomodar los íconos: ancho máximo menos la barra, esté o no a la vista
        # (si no, la última columna no entra y pasa a la fila siguiente).
        bar = self.grid.verticalScrollBar()
        width = (self.grid.maximumViewportSize().width()
                 - self.grid.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, bar) - 2)
        columns = max(1, width // (THUMB + 16))
        cell = max(THUMB + 16, width // columns)
        if self.grid.gridSize().width() != cell:
            self.grid.setGridSize(QSize(cell, THUMB + 16))

    # Recorrido -----------------------------------------------------------------------------------------------------

    def _visible_rows(self):
        if not self.search.text().strip():
            return list(range(self.grid.count()))
        return [index for index in range(self.grid.count()) if not self.grid.item(index).isHidden()]

    def neighbor(self, path, step):
        """La imagen visible anterior o siguiente a path (o None)."""
        item = self.items.get(str(path))
        if item is None:
            return None
        index = self.grid.row(item) + step
        while 0 <= index < self.grid.count():
            candidate = self.grid.item(index)
            if not candidate.isHidden():
                return candidate.data(Qt.ItemDataRole.UserRole)
            index += step
        return None

    def position(self, path):
        item = self.items.get(str(path))
        if item is None:
            return -1, 0
        row_index = self.grid.row(item)
        if not self.search.text().strip():
            return row_index, self.grid.count()
        rows = self._visible_rows()
        return (rows.index(row_index) if row_index in rows else -1), len(rows)

    def edge(self, which):
        rows = self._visible_rows()
        return self.grid.item(rows[which]).data(Qt.ItemDataRole.UserRole) if rows else None

    @staticmethod
    def display_name(path):
        return Path(path).name

    def select_path(self, path):
        """Selecciona en la galería una imagen concreta, por ejemplo la recién generada."""
        item = self.items.get(str(path or ""))
        if item is None:
            return False
        if item is not self.grid.currentItem():
            self.grid.setCurrentItem(item)
        self.grid.scrollToItem(item)
        return True

    def update_steps(self):
        path = self.selected
        self.view.set_steps(bool(path and self.neighbor(path, -1)), bool(path and self.neighbor(path, 1)))

    def step(self, direction):
        """Flechas de la vista lateral: pasa a la imagen anterior o siguiente de las visibles."""
        target = self.neighbor(self.selected, direction) if self.selected else None
        if target:
            self.preview_slide = direction
            self.select_path(target)

    def filter(self):
        text = self.search.text().strip().casefold()
        shown = 0
        for index in range(self.grid.count()):
            item = self.grid.item(index)
            hidden = bool(text) and text not in Path(item.data(Qt.ItemDataRole.UserRole)).name.casefold()
            item.setHidden(hidden)
            shown += not hidden
        self._update_count(shown if text else None)
        current = self.grid.currentItem()
        if text and (current is None or current.isHidden()):
            rows = self._visible_rows()
            if rows:
                self.grid.setCurrentRow(rows[0])
        self.update_steps()
        self.priority.start()

    def _update_count(self, shown=None):
        count = len(self.paths)
        noun = f"{count} imagen{'es' if count != 1 else ''}"
        folder = breakable(self.folder)
        self.subtitle.setText(f"{shown} de {noun} · {folder}" if shown is not None else f"{noun} · {folder}")

    # Vista lateral -------------------------------------------------------------------------------------------------

    def show_item(self, item):
        path = Path(item.data(Qt.ItemDataRole.UserRole)) if item else None
        self.selected = path
        for widget in self.actions:
            widget.setEnabled(path is not None)
        if path is None or not path.exists():
            self.selected = None
            self.view.set_pixmap(None)
            self.name.setText("")
            self.details.setText("")
            self.prompt.clear()
            self.meta = {}
            for widget in self.actions:
                widget.setEnabled(False)
            return
        cached = self.previews.get(str(path))
        if cached is not None:
            self.previews.move_to_end(str(path))
            self._set_preview(cached)
        else:
            self.preview_loader.request(str(path), PREVIEW)
        self.update_steps()
        info = metadata(path)
        self.meta = info
        self.name.setText(path.name)
        self.details.setText(image_details(path, info))
        self.prompt.setPlainText(info.get("positivo", ""))
        self.copy.setEnabled(bool(info.get("positivo")))
        self.reuse.setEnabled(bool(info.get("positivo")))

    def _preview_ready(self, path, limit, image):
        if limit != PREVIEW:
            return
        pixmap = QPixmap.fromImage(image) if not image.isNull() else QPixmap()
        if pixmap.isNull():
            return
        self.previews[path] = pixmap
        while len(self.previews) > 8:
            self.previews.popitem(last=False)
        if self.selected is not None and str(self.selected) == path:
            self._set_preview(pixmap)

    def _set_preview(self, pixmap):
        slide, self.preview_slide = self.preview_slide, 0
        self.view.set_pixmap(pixmap, animate=not slide, duration=320, slide=slide)

    def quick_pixmap(self, path):
        """Vista previa ya cargada: el visor la muestra al instante mientras decodifica la imagen completa."""
        return self.previews.get(str(path))

    # Visor grande --------------------------------------------------------------------------------------------------

    def open_viewer(self, source=None):
        if not self.selected or not self.selected.exists():
            return
        if self.viewer is None:
            self.viewer = Viewer(self, self.window())
        if source is None:
            source = self.thumb_rect(self.selected, self.viewer)
        self.viewer.open(str(self.selected), source)

    def thumb_rect(self, path, target):
        """Rectángulo de la miniatura de path en coordenadas de target (None si no está a la vista)."""
        item = self.items.get(str(path))
        if item is None or item.isHidden() or not self.isVisible():
            return None
        rect = self.grid.visualItemRect(item)
        viewport = self.grid.viewport()
        if not rect.intersects(viewport.rect()):
            return None
        icon = QRect(rect.center().x() - THUMB // 2 + 1, rect.center().y() - THUMB // 2 + 1, THUMB, THUMB)
        return QRectF(target.mapFromGlobal(viewport.mapToGlobal(icon.topLeft())), QSizeF(THUMB, THUMB))

    def _preview_rect(self, target):
        display = self.view._display()
        if display is None:
            return None
        rect = self.view._fit(display)
        return QRectF(target.mapFromGlobal(self.view.mapToGlobal(rect.topLeft().toPoint())), rect.size())

    def eventFilter(self, obj, event):
        if obj is self.grid and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
                self.open_viewer()
                return True
            if key == Qt.Key.Key_Delete:
                self.remove()
                return True
            if key == Qt.Key.Key_C and ctrl:
                self.copy_image()
                return True
        if obj is getattr(self, "view", None) and event.type() == QEvent.Type.MouseButtonDblClick and self.selected:
            if self.viewer is None:
                self.viewer = Viewer(self, self.window())
            self.open_viewer(self._preview_rect(self.viewer))
            return True
        return super().eventFilter(obj, event)

    def context_menu(self, point):
        item = self.grid.itemAt(point)
        if item is None:
            return
        if item is not self.grid.currentItem():
            self.grid.setCurrentItem(item)
        has_prompt = bool(self.meta.get("positivo"))
        menu = QMenu(self)
        entries = (
            ("expand", "Ver en grande", "Enter", self.open_viewer, True),
            None,
            ("spark", "Usar el prompt en Crear", "", self.reuse_prompt, has_prompt),
            ("copy", "Copiar el prompt", "", lambda: QGuiApplication.clipboard().setText(self.meta.get("positivo", "")), has_prompt),
            ("image", "Copiar la imagen", "Ctrl+C", self.copy_image, True),
            None,
            ("edit", "Editar…", "", self.edit_selected, True),
            ("move", "Mover a otra carpeta…", "", self.move_selected, True),
            ("folder", "Mostrar en el Explorador", "", self.reveal_selected, True),
            ("external", "Abrir con el visor de Windows", "", self.open_file, True),
            None,
            ("trash", "Enviar a la papelera", "Supr", self.remove, True),
        )
        for entry in entries:
            if entry is None:
                menu.addSeparator()
                continue
            icon, text, shortcut, action, enabled = entry
            act = menu.addAction(line_icon(icon, "#fca5a5" if icon == "trash" else "#f0f0f7"),
                                 f"{text}\t{shortcut}" if shortcut else text)
            act.setEnabled(enabled)
            act.triggered.connect(lambda _=False, run=action: run())
        menu.exec(self.grid.viewport().mapToGlobal(point))

    # Acciones ------------------------------------------------------------------------------------------------------

    def reuse_prompt(self):
        if self.meta.get("positivo"):
            self.use_prompt.emit(self.meta["positivo"], self.meta.get("negativo", ""))

    def open_file(self):
        if self.selected:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.selected)))

    def reveal_selected(self):
        if self.selected:
            subprocess.Popen(["explorer", "/select,", str(self.selected)])

    def copy_image(self):
        if self.selected:
            image = QImage(str(self.selected))
            if not image.isNull():
                QGuiApplication.clipboard().setImage(image)

    def edit_selected(self):
        """Abre el editor; la copia guardada entra primera en la grilla (es la más nueva). Devuelve su ruta."""
        saved = edit_image(self, self.selected)
        if not saved:
            return None
        saved = Path(saved)
        if str(saved) in self.items or not self._inside(saved):
            self.reload()
            return saved
        self.paths.insert(0, saved)
        self.stamps[str(saved)] = saved.stat().st_mtime if saved.exists() else 0.0
        item = self._make_item(saved)
        self.grid.insertItem(0, item)
        self.thumbs.add(str(saved), self.stamps[str(saved)])
        self.filter()
        self.select_path(saved)
        return saved

    def move_selected(self):
        path = self.selected
        target = move_image(self, path)
        if target is None:
            return False
        target = Path(target)
        item = self.items.pop(str(path), None)
        if item is not None and self._inside(target):
            # Sigue dentro de la carpeta de la galería: el ítem se queda donde está, con la ruta nueva.
            stamp = self.stamps.pop(str(path), 0.0)
            self.stamps[str(target)] = stamp
            self.paths = [target if p == path else p for p in self.paths]
            item.setData(Qt.ItemDataRole.UserRole, str(target))
            item.setToolTip(target.name)
            self.items[str(target)] = item
            self.cache[(str(target), stamp)] = self.cache.get((str(path), stamp), item.icon())
            self.show_item(item)
        elif item is not None:
            self.items[str(path)] = item
            self._drop(path)
        return True

    def remove(self):
        """Envía la imagen elegida a la papelera y la saca de la grilla sin volver a leer la carpeta."""
        path = self.selected
        if not trash_image(self, path):
            return False
        self._drop(path)
        return True

    def _drop(self, path):
        target = self.neighbor(path, 1) or self.neighbor(path, -1)
        item = self.items.pop(str(path), None)
        if item is None:
            return
        self.grid.blockSignals(True)
        self.grid.takeItem(self.grid.row(item))
        self.paths = [p for p in self.paths if str(p) != str(path)]
        self.stamps.pop(str(path), None)
        self.previews.pop(str(path), None)
        next_item = self.items.get(str(target)) if target else None
        if next_item is not None:
            self.grid.setCurrentItem(next_item)
        self.grid.blockSignals(False)
        self.show_item(next_item)
        if next_item is not None:
            self.grid.scrollToItem(next_item)
        text = self.search.text().strip()
        self._update_count(len(self._visible_rows()) if text else None)
        count = len(self.paths)
        self.empty.setText("Todavía no hay imágenes en esta carpeta.\nLo que generes en Crear aparece acá.")
        self.empty.setVisible(not count)
        self.grid.setVisible(bool(count))

    def _inside(self, path):
        try:
            Path(path).resolve().relative_to(self.folder.resolve())
        except (OSError, ValueError):
            return False
        return Path(path).parent.name not in (TRASH, UNSAVED)
