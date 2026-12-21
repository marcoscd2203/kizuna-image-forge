"""Tarjeta ControlNet Canny de Crear: referencia, vista previa de bordes y parámetros."""
import hashlib
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGridLayout, QWidget

from windows.ui import Card, ImageView, button, field, label, row

PREVIEW_SIDE = 320


def canny_preview(image, low, high):
    """Bordes aproximados (Sobel con doble umbral) para anticipar lo que verá el nodo Canny."""
    if image.isNull():
        return QImage()
    small = image.scaled(PREVIEW_SIDE, PREVIEW_SIDE, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_Grayscale8)
    width, height = small.width(), small.height()
    stride = small.bytesPerLine()
    data = bytes(small.constBits())[: stride * height]
    rows = [data[y * stride: y * stride + width] for y in range(height)]
    magnitude = [[0.0] * width for _ in range(height)]
    peak = 1.0
    for y in range(1, height - 1):
        above, here, below = rows[y - 1], rows[y], rows[y + 1]
        line = magnitude[y]
        for x in range(1, width - 1):
            gx = (above[x + 1] + 2 * here[x + 1] + below[x + 1]) - (above[x - 1] + 2 * here[x - 1] + below[x - 1])
            gy = (below[x - 1] + 2 * below[x] + below[x + 1]) - (above[x - 1] + 2 * above[x] + above[x + 1])
            value = (gx * gx + gy * gy) ** 0.5
            line[x] = value
            if value > peak:
                peak = value
    strong, weak = high * peak, low * peak
    out = bytearray(width * height)
    for y in range(1, height - 1):
        line = magnitude[y]
        for x in range(1, width - 1):
            value = line[x]
            if value >= strong:
                out[y * width + x] = 255
            elif value >= weak and (magnitude[y - 1][x] >= strong or magnitude[y + 1][x] >= strong
                                    or line[x - 1] >= strong or line[x + 1] >= strong):
                out[y * width + x] = 255
    result = QImage(bytes(out), width, height, width, QImage.Format.Format_Grayscale8)
    return result.copy()


def png_bytes(image):
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


class ControlCard(Card):
    changed = Signal()

    def __init__(self, preferences):
        super().__init__("ControlNet Canny", icon="control")
        self.preferences = preferences
        self.image = QImage()
        self.source = ""
        self.payload = b""
        self.uploaded = None          # (huella, nombre en ComfyUI)
        self.family = ""
        self.enabled = QCheckBox("Usar")
        self.enabled.setChecked(False)
        self.header.addWidget(self.enabled)
        self.note = label("", "faint", True)
        self.add(self.note)
        self.content = QWidget()
        layout = QGridLayout(self.content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(10)
        self.preview = ImageView("Elegí una imagen de referencia o usá una de la Galería")
        self.preview.setMinimumHeight(170)
        self.preview.setMaximumHeight(220)
        self.show_edges = QCheckBox("Ver bordes")
        self.show_edges.setChecked(True)
        choose = button("Elegir imagen…", "folder", "ghost")
        self.remove = button("", "clear", "ghost", "Quitar la referencia")
        self.remove.setFixedWidth(36)
        self.models = QComboBox()
        self.models.setPlaceholderText("Sin modelos en models/controlnet")
        self.strength = QDoubleSpinBox(minimum=0, maximum=2, singleStep=0.05, decimals=2)
        self.start = QDoubleSpinBox(minimum=0, maximum=0.99, singleStep=0.05, decimals=2)
        self.end = QDoubleSpinBox(minimum=0.01, maximum=1, singleStep=0.05, decimals=2)
        self.low = QDoubleSpinBox(minimum=0.01, maximum=0.99, singleStep=0.05, decimals=2)
        self.high = QDoubleSpinBox(minimum=0.01, maximum=0.99, singleStep=0.05, decimals=2)
        for widget, key, default in ((self.strength, "fuerza", 0.7), (self.start, "inicio", 0.0),
                                     (self.end, "fin", 0.8), (self.low, "bajo", 0.4), (self.high, "alto", 0.8)):
            widget.setValue(float(preferences.value("control/" + key, default)))
            widget.valueChanged.connect(lambda value, key=key: self.preferences.setValue("control/" + key, value))
        layout.addWidget(self.preview, 0, 0, 1, 2)
        layout.addLayout(row(choose, self.remove, None, self.show_edges), 1, 0, 1, 2)
        layout.addLayout(field("Modelo", self.models), 2, 0, 1, 2)
        layout.addLayout(field("Fuerza", self.strength), 3, 0)
        layout.addLayout(field("Umbral bajo", self.low), 3, 1)
        layout.addLayout(field("Inicio", self.start), 4, 0)
        layout.addLayout(field("Fin", self.end), 4, 1)
        layout.addLayout(field("Umbral alto", self.high), 5, 1)
        self.add(self.content)
        self.timer = QTimer(self, singleShot=True, interval=250)
        self.timer.timeout.connect(self.update_preview)
        for widget in (self.low, self.high):
            widget.valueChanged.connect(lambda _: self.timer.start())
        self.show_edges.toggled.connect(lambda _: self.update_preview())
        choose.clicked.connect(self.choose)
        self.remove.clicked.connect(self.clear)
        self.enabled.toggled.connect(lambda _: (self.refresh(), self.changed.emit()))
        self.refresh()

    # Datos -----------------------------------------------------------------------
    def set_models(self, names):
        selected = self.models.currentText() or self.preferences.value("control/modelo", "", type=str)
        self.models.clear()
        self.models.addItems(names)
        # Con texto de marcador, Qt 6 no elige el primero solo: sin esto ControlNet quedaba inactivo.
        if selected in names:
            self.models.setCurrentText(selected)
        elif names:
            self.models.setCurrentIndex(0)
        self.refresh()

    def set_family(self, family):
        self.family = family
        self.refresh()

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Imagen de referencia", self.source and str(Path(self.source).parent),
                                              "Imágenes (*.png *.jpg *.jpeg *.webp *.bmp)")
        if path:
            self.load(path)

    def load(self, path):
        image = QImage(str(path))
        if image.isNull():
            self.note.setText("No se pudo leer la imagen elegida.")
            return False
        self.image = image
        self.source = str(path)
        raw = Path(path).read_bytes()
        self.payload = raw if raw[:8] == b"\x89PNG\r\n\x1a\n" or raw[:3] == b"\xff\xd8\xff" else png_bytes(image)
        self.enabled.setChecked(True)
        self.update_preview()
        self.refresh()
        self.changed.emit()
        return True

    def clear(self):
        self.image = QImage()
        self.source = ""
        self.payload = b""
        self.enabled.setChecked(False)
        self.preview.set_pixmap(None)
        self.refresh()

    def update_preview(self):
        if self.image.isNull():
            self.preview.set_pixmap(None)
            return
        shown = canny_preview(self.image, self.low.value(), self.high.value()) if self.show_edges.isChecked() else self.image
        self.preview.set_pixmap(QPixmap.fromImage(shown))

    def refresh(self):
        anima = self.family == "anima"
        has_models = self.models.count() > 0
        self.enabled.setEnabled(not anima and has_models)
        self.content.setEnabled(not anima)
        self.remove.setEnabled(not self.image.isNull())
        if anima:
            self.note.setText("ControlNet Canny no funciona con modelos Anima. Elegí un modelo Illustrious o NoobAI.")
        elif not has_models:
            self.note.setText("No hay modelos en models/controlnet de ComfyUI.")
        elif self.image.isNull():
            self.note.setText("Guía la composición con los bordes de una imagen. Solo WAI / Illustrious.")
        else:
            self.note.setText(f"Referencia: {Path(self.source).name} · {self.image.width()} × {self.image.height()}")
        if self.models.currentText():
            self.preferences.setValue("control/modelo", self.models.currentText())

    def active(self):
        return (self.enabled.isChecked() and self.enabled.isEnabled() and not self.image.isNull()
                and bool(self.models.currentText()))

    def fingerprint(self):
        return hashlib.sha256(self.payload).hexdigest()

    def parameters(self, uploaded_name):
        start, end = self.start.value(), self.end.value()
        if end <= start:
            end = min(1.0, start + 0.05)
        low, high = sorted((self.low.value(), self.high.value()))
        return {"imagen": uploaded_name, "modelo": self.models.currentText(), "fuerza": round(self.strength.value(), 2),
                "inicio": round(start, 2), "fin": round(end, 2), "bajo": round(low, 2), "alto": round(high, 2)}
