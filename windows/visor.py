"""Visor grande de imágenes (Galería y Crear) e íconos de línea dibujados.

El visor se abre desde la miniatura o el lienzo y vuelve a ellos al cerrarse. Tiene zoom con la rueda hacia el cursor, arrastre con
inercia, doble clic (ajustar / 100 %), pase lateral entre imágenes (flechas, teclado o arrastrando), presentación con
fundido, controles que se ocultan solos y atajos de teclado. Las imágenes se decodifican en un hilo aparte.
"""
import math
import threading
import time
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from windows.disposicion import instalar_filtro
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QSizePolicy, QToolButton,
                               QVBoxLayout, QWidget)

from windows.tema import ACCENT, FAINT, TEXT, WARN
from windows.ui import ANIMATION

def image_details(path, info):
    """Línea de datos de una imagen: tamaño, fecha y lo que guardó Crear (semilla, pasos, modelo, LoRA, ControlNet)."""
    path = Path(path)
    size = QImageReader(str(path)).size()
    try:
        stamp = datetime.fromtimestamp(path.stat().st_mtime).strftime("%d/%m/%Y %H:%M")
    except OSError:
        stamp = ""
    parts = [f"{size.width()} × {size.height()}" if size.isValid() else "", stamp]
    if info.get("semilla") is not None:
        parts.append(f"semilla {info['semilla']}")
    if info.get("pasos"):
        parts.append(f"{info['pasos']} pasos · CFG {info.get('cfg')}")
    if info.get("modelo"):
        parts.append(Path(str(info["modelo"])).stem)
    if info.get("loras"):
        parts.append("LoRA " + ", ".join(info["loras"]))
    control = info.get("controlnet")
    if control:
        parts.append(f'ControlNet {Path(str(control.get("modelo"))).stem} · fuerza {control.get("fuerza")} · '
                     f'{round(float(control.get("inicio") or 0) * 100)}–{round(float(control.get("fin") or 1) * 100)} %')
    if info.get("correcciones"):
        parts.append("Corregida sola: " + ", ".join(info["correcciones"]))
    return " · ".join(part for part in parts if part)


# Íconos ----------------------------------------------------------------------------------------------------------


def _line(path, *points):
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)


def _star(cx, cy, outer, inner):
    path = QPainterPath()
    for k in range(10):
        radius = outer if k % 2 == 0 else inner
        angle = -math.pi / 2 + k * math.pi / 5
        point = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))
        path.moveTo(*point) if k == 0 else path.lineTo(*point)
    path.closeSubpath()
    return path


def _icon_path(name):
    """Trazos en una grilla de 24 × 24 (mismo dibujo que los íconos de la APK)."""
    p = QPainterPath()
    if name == "close":
        _line(p, (6, 6), (18, 18)); _line(p, (18, 6), (6, 18))
    elif name == "left":
        _line(p, (15, 5), (8, 12), (15, 19))
    elif name == "right":
        _line(p, (9, 5), (16, 12), (9, 19))
    elif name == "star":
        p = _star(12, 12.8, 9.3, 4.1)
    elif name == "copy":
        p.addRoundedRect(QRectF(8.5, 8.5, 11.5, 11.5), 2.2, 2.2)
        _line(p, (15.5, 8.5), (15.5, 6), (15, 4.5), (6, 4.5), (4.5, 6), (4.5, 15), (6, 15.5), (8.5, 15.5))
    elif name == "image":
        p.addRoundedRect(QRectF(3.5, 4.5, 17, 15), 2.5, 2.5)
        _line(p, (4, 17.5), (9.5, 11.5), (14, 16), (16, 14), (20, 18))
        p.addEllipse(QPointF(15.5, 9), 1.6, 1.6)
    elif name == "play":
        _line(p, (8, 5), (19, 12), (8, 19)); p.closeSubpath()
    elif name == "pause":
        _line(p, (9, 6), (9, 18)); _line(p, (15, 6), (15, 18))
    elif name == "trash":
        _line(p, (4, 7), (20, 7)); _line(p, (9, 7), (9, 4.5), (15, 4.5), (15, 7))
        _line(p, (6, 7), (7, 20), (17, 20), (18, 7)); _line(p, (10, 11), (10, 16)); _line(p, (14, 11), (14, 16))
    elif name == "info":
        p.addEllipse(QPointF(12, 12), 9, 9); _line(p, (12, 11), (12, 16.5)); _line(p, (12, 7.9), (12, 8))
    elif name in ("zoom_in", "zoom_out"):
        p.addEllipse(QPointF(10.5, 10.5), 6.5, 6.5); _line(p, (15.3, 15.3), (20, 20)); _line(p, (8, 10.5), (13, 10.5))
        if name == "zoom_in":
            _line(p, (10.5, 8), (10.5, 13))
    elif name == "fit":
        _line(p, (4, 9), (4, 4), (9, 4)); _line(p, (15, 4), (20, 4), (20, 9))
        _line(p, (20, 15), (20, 20), (15, 20)); _line(p, (9, 20), (4, 20), (4, 15))
    elif name == "expand":
        _line(p, (14, 4), (20, 4), (20, 10)); _line(p, (20, 4), (13.5, 10.5))
        _line(p, (10, 20), (4, 20), (4, 14)); _line(p, (4, 20), (10.5, 13.5))
    elif name == "folder":
        _line(p, (3, 7), (3, 18), (4, 19), (20, 19), (21, 18), (21, 9.5), (20, 8.5), (11.5, 8.5), (9.5, 6), (4, 6), (3, 7))
    elif name == "move":
        _line(p, (3, 7), (3, 18), (4, 19), (20, 19), (21, 18), (21, 9.5), (20, 8.5), (11.5, 8.5), (9.5, 6), (4, 6), (3, 7))
        _line(p, (8.5, 13.8), (15, 13.8)); _line(p, (12.5, 11.3), (15, 13.8), (12.5, 16.3))
    elif name == "edit":
        _line(p, (4, 20), (4.8, 16), (15.5, 5.3), (18.7, 8.5), (8, 19.2)); p.closeSubpath()
        _line(p, (13.5, 7.3), (16.7, 10.5))
    elif name == "control":
        for x, y in ((6, 6), (18, 6), (12, 18)):
            p.addEllipse(QPointF(x, y), 2.4, 2.4)
        _line(p, (8.4, 6), (15.6, 6)); _line(p, (7.2, 8.1), (10.8, 15.9)); _line(p, (16.8, 8.1), (13.2, 15.9))
    elif name == "spark":
        p.moveTo(12, 3); p.quadTo(12.6, 11.4, 21, 12); p.quadTo(12.6, 12.6, 12, 21)
        p.quadTo(11.4, 12.6, 3, 12); p.quadTo(11.4, 11.4, 12, 3); p.closeSubpath()
    elif name == "external":
        _line(p, (11, 5), (6, 5), (5, 6), (5, 18), (6, 19), (18, 19), (19, 18), (19, 13))
        _line(p, (14, 4), (20, 4), (20, 10)); _line(p, (20, 4), (11.5, 12.5))
    return p


_icons = {}


def _render(name, color, px, filled):
    pixmap = QPixmap(px, px)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(px / 24, px / 24)
    pen = QPen(QColor(color), 1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(QColor(color) if filled else Qt.BrushStyle.NoBrush)
    painter.drawPath(_icon_path(name))
    painter.end()
    return pixmap


def line_icon(name, color=TEXT, filled=False):
    """QIcon vectorial de trazo redondeado; deshabilitado en gris tenue."""
    key = (name, color, filled)
    if key not in _icons:
        icon = QIcon()
        for px in (48, 96):
            normal = _render(name, color, px, filled)
            normal.setDevicePixelRatio(px / 24)
            icon.addPixmap(normal, QIcon.Mode.Normal)
            off = _render(name, FAINT, px, filled)
            off.setDevicePixelRatio(px / 24)
            icon.addPixmap(off, QIcon.Mode.Disabled)
        _icons[key] = icon
    return _icons[key]


# Carga de imágenes en segundo plano --------------------------------------------------------------------------------


class ImageLoader(QObject):
    """Decodifica imágenes en un hilo: lo último que se pide sale primero (al pasar rápido no se acumula atraso)."""
    loaded = Signal(str, int, QImage)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.queue = []
        self.lock = threading.Condition()
        self.thread = None

    def request(self, path, limit):
        key = (str(path), int(limit))
        with self.lock:
            if key in self.queue:
                self.queue.remove(key)
            self.queue.append(key)
            del self.queue[:-8]
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name="visor-carga", daemon=True)
                self.thread.start()
            self.lock.notify()

    def _run(self):
        while True:
            with self.lock:
                while not self.queue:
                    self.lock.wait()
                path, limit = self.queue.pop()
            self.loaded.emit(path, limit, read_image(path, limit))


def read_image(path, limit):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and limit and (size.width() > limit or size.height() > limit):
        reader.setScaledSize(size.scaled(QSize(limit, limit), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    return image if not image.isNull() else QImage()


# Visor ------------------------------------------------------------------------------------------------------------

FULL = 6000          # lado máximo de la imagen grande (permite acercar con detalle)
CACHE_BYTES = 420 * 1024 * 1024
BACKDROP = QColor(6, 6, 11)


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerp_rect(a, b, t):
    return QRectF(_lerp(a.x(), b.x(), t), _lerp(a.y(), b.y(), t), _lerp(a.width(), b.width(), t), _lerp(a.height(), b.height(), t))


def _tool(icon, tip, size=40):
    b = QToolButton()
    b.setIcon(line_icon(icon))
    b.setIconSize(QSize(20, 20))
    b.setToolTip(tip)
    b.setFixedSize(size, size)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    b.setAutoRaise(True)
    b.setStyleSheet(f"""
        QToolButton {{ border: none; border-radius: {size // 2}px; background: transparent; }}
        QToolButton:hover {{ background: rgba(255, 255, 255, 0.12); }}
        QToolButton:pressed {{ background: rgba(139, 92, 246, 0.45); }}
        QToolButton:checked {{ background: rgba(139, 92, 246, 0.35); }}""")
    return b


def _spring(overshoot):
    """Curva con un rebote leve al final (soltar la imagen, llegar al borde)."""
    curve = QEasingCurve(QEasingCurve.Type.OutBack)
    curve.setOvershoot(overshoot)
    return curve


class _Fader:
    """Opacidad animada de un widget (controles que aparecen y se ocultan)."""

    def __init__(self, widget):
        self.widget = widget
        self.effect = QGraphicsOpacityEffect(widget)
        self.effect.setOpacity(1.0)
        widget.setGraphicsEffect(self.effect)
        self.animation = QVariantAnimation(widget)
        self.animation.valueChanged.connect(lambda v: self.effect.setOpacity(float(v)))
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.target = 1.0

    def to(self, value, duration=220):
        if value == self.target and self.animation.state() == QVariantAnimation.State.Running:
            return
        self.target = value
        self.animation.stop()
        self.widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, value < 0.5)
        if ANIMATION["estilo"] == "ninguna" or not self.widget.isVisible():
            self.effect.setOpacity(value)
            return
        self.animation.setStartValue(self.effect.opacity())
        self.animation.setEndValue(value)
        self.animation.setDuration(duration)
        self.animation.start()


class Viewer(QWidget):
    """Visor que cubre toda la ventana. gallery es la fuente de las imágenes y de las acciones: la página Galería
    o las recientes de Crear (RecentSource), con la misma interfaz."""

    def __init__(self, gallery, window):
        super().__init__(window)
        self.gallery = gallery
        self.host = window
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.hide()
        self.loader = ImageLoader(self)
        self.loader.loaded.connect(self._loaded)
        self.cache = OrderedDict()        # ruta → QPixmap grande (pocas: son pesadas)
        self.path = None
        self.pixmap = None
        self.fit_cache = None
        self.waiting = None               # (ruta, dirección) mientras se espera la imagen para pasar
        self.upgrade = None               # ruta abierta con la vista previa, a la espera de la imagen completa
        self.scale = 1.0
        self.cx = self.cy = 0.0
        self.drag = None
        self.swipe = 0.0
        self.velocity = QPointF()
        self.samples = []
        self.backdrop = 0.0
        self.morph = None                 # (rect miniatura, t) al abrir o cerrar
        self.closing = False
        self.transition = None            # dict con la imagen anterior durante un pase o fundido
        self.playing = False

        self.anim = QVariantAnimation(self, startValue=0.0, endValue=1.0)
        self.anim.valueChanged.connect(self._tick)
        self.anim.finished.connect(self._done)
        self.anim_kind = None
        self.zoom_anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=180)
        self.zoom_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.zoom_anim.valueChanged.connect(self._zoom_tick)
        self.zoom_from = self.zoom_goal = None
        self.inertia = QTimer(self, interval=16)
        self.inertia.timeout.connect(self._inertia_step)
        self.last_inertia = 0.0
        self.idle = QTimer(self, singleShot=True, interval=2600)
        self.idle.timeout.connect(lambda: self.set_chrome(False))
        self.slideshow = QTimer(self, interval=4200)
        self.slideshow.timeout.connect(self._next_slide)
        self.pill_timer = QTimer(self, singleShot=True, interval=1100)
        self.pill_timer.timeout.connect(lambda: self.pill_fader.to(0.0, 300))

        # Barra superior.
        self.top = QFrame(self)
        self.top.setStyleSheet("QFrame { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(0,0,0,190),"
                               " stop:0.6 rgba(0,0,0,90), stop:1 rgba(0,0,0,0)); }"
                               " QLabel { background: transparent; }")
        top = QHBoxLayout(self.top)
        top.setContentsMargins(18, 12, 12, 30)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        self.title = QLabel()
        self.title.setStyleSheet("font-size: 11.5pt; font-weight: 650; color: white;")
        self.subtitle = QLabel()
        self.subtitle.setStyleSheet("font-size: 9pt; color: rgba(255,255,255,0.68);")
        titles.addWidget(self.title)
        titles.addWidget(self.subtitle)
        top.addLayout(titles, 1)
        self.info_button = _tool("info", "Datos de la imagen (I)")
        self.info_button.setCheckable(True)
        self.info_button.toggled.connect(self.toggle_info)
        close = _tool("close", "Cerrar (Esc)")
        close.clicked.connect(self.close_viewer)
        top.addWidget(self.info_button)
        top.addWidget(close)

        # Barra de herramientas inferior (píldora centrada).
        self.bottom = QFrame(self)
        self.bottom.setStyleSheet("QFrame#pill { background: rgba(16, 16, 26, 0.86); border: 1px solid rgba(255,255,255,0.08);"
                                  " border-radius: 26px; } QLabel { background: transparent; }")
        self.bottom.setObjectName("pill")
        bar = QHBoxLayout(self.bottom)
        bar.setContentsMargins(8, 6, 8, 6)
        bar.setSpacing(2)
        self.prev_button = _tool("left", "Anterior (←)")
        self.next_button = _tool("right", "Siguiente (→)")
        zoom_out = _tool("zoom_out", "Alejar (−)")
        zoom_in = _tool("zoom_in", "Acercar (+)")
        self.fit_button = _tool("fit", "Ajustar a la ventana / tamaño real (0 · 1)")
        self.zoom_label = QLabel("100 %")
        self.zoom_label.setFixedWidth(52)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_label.setStyleSheet("font-size: 9pt; font-weight: 600; color: rgba(255,255,255,0.85);")
        self.play_button = _tool("play", "Presentación (Espacio)")
        copy_prompt = _tool("copy", "Copiar el prompt (Ctrl+Mayús+C)")
        copy_image = _tool("image", "Copiar la imagen (Ctrl+C)")
        use = _tool("spark", "Usar el prompt en Crear")
        edit = _tool("edit", "Editar")
        reveal = _tool("folder", "Mostrar en el Explorador")
        trash = _tool("trash", "Enviar a la papelera (Supr)")
        trash.setIcon(line_icon("trash", "#fca5a5"))
        self.prompt_tools = (copy_prompt, use)
        for widget in (self.prev_button, zoom_out, self.zoom_label, zoom_in, self.fit_button, self._sep(), self.play_button,
                       copy_prompt, copy_image, use, edit, reveal, trash, self._sep(), self.next_button):
            bar.addWidget(widget)
        self.prev_button.clicked.connect(lambda: self.go(-1))
        self.next_button.clicked.connect(lambda: self.go(1))
        zoom_in.clicked.connect(lambda: self.zoom_by(1.4))
        zoom_out.clicked.connect(lambda: self.zoom_by(1 / 1.4))
        self.fit_button.clicked.connect(self.toggle_fit)
        self.play_button.clicked.connect(self.toggle_play)
        copy_prompt.clicked.connect(self.copy_prompt)
        copy_image.clicked.connect(self.copy_image)
        use.clicked.connect(lambda: self._leave(gallery.reuse_prompt))
        edit.clicked.connect(self.edit)
        reveal.clicked.connect(gallery.reveal_selected)
        trash.clicked.connect(self.trash)

        # Flechas grandes a los costados.
        self.side_prev = _tool("left", "Anterior", 48)
        self.side_next = _tool("right", "Siguiente", 48)
        for side in (self.side_prev, self.side_next):
            side.setParent(self)
            side.setIconSize(QSize(24, 24))
            side.setStyleSheet(side.styleSheet().replace("background: transparent;", "background: rgba(12, 12, 20, 0.55);"))
        self.side_prev.clicked.connect(lambda: self.go(-1))
        self.side_next.clicked.connect(lambda: self.go(1))

        # Panel de datos.
        self.info = QFrame(self)
        self.info.setStyleSheet("QFrame#info { background: rgba(16, 16, 26, 0.92); border: 1px solid rgba(255,255,255,0.08);"
                                " border-radius: 16px; } QLabel { background: transparent; }")
        self.info.setObjectName("info")
        self.info.setFixedWidth(340)
        info = QVBoxLayout(self.info)
        info.setContentsMargins(18, 16, 18, 16)
        info.setSpacing(8)
        self.info_name = QLabel(wordWrap=True)
        self.info_name.setStyleSheet("font-size: 11pt; font-weight: 650;")
        self.info_details = QLabel(wordWrap=True)
        self.info_details.setStyleSheet("color: rgba(255,255,255,0.65); font-size: 9pt;")
        self.info_prompt = QLabel(wordWrap=True)
        self.info_prompt.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.info_prompt.setStyleSheet("font-size: 9.5pt; color: rgba(255,255,255,0.9);")
        self.info_prompt.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.info_prompt.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        for widget in (self.info_name, self.info_details, self.info_prompt):
            info.addWidget(widget)
        self.info.hide()

        # Aviso breve (zoom, «copiado»).
        self.pill = QLabel(self)
        self.pill.setStyleSheet("background: rgba(0, 0, 0, 0.7); color: white; border-radius: 13px; padding: 4px 14px;"
                                " font-size: 9.5pt; font-weight: 600;")
        self.pill_fader = _Fader(self.pill)
        self.pill_fader.to(0.0, 1)

        self.chrome = True
        self.faders = [_Fader(w) for w in (self.top, self.bottom, self.side_prev, self.side_next)]
        instalar_filtro(window, self)

    @staticmethod
    def _sep():
        line = QFrame()
        line.setFixedSize(1, 22)
        line.setStyleSheet("background: rgba(255,255,255,0.12);")
        return line

    # Geometría ---------------------------------------------------------------------------------------------------

    def eventFilter(self, obj, event):
        if obj is self.host and event.type() == QEvent.Type.Resize and self.isVisible():
            self.setGeometry(self.host.rect())
        return False

    def resizeEvent(self, event):
        w, h = self.width(), self.height()
        self.top.setGeometry(0, 0, w, 86)
        self.bottom.adjustSize()
        bw, bh = self.bottom.sizeHint().width(), self.bottom.sizeHint().height()
        self.bottom.setGeometry((w - bw) // 2, h - bh - 22, bw, bh)
        self.side_prev.move(18, (h - 48) // 2)
        self.side_next.move(w - 66, (h - 48) // 2)
        self.info.setGeometry(w - 340 - 18, 80, 340, max(200, h - 80 - bh - 44))
        self.fit_cache = None
        if self.pixmap is not None:
            if self.is_fit():
                self.scale = self.fit_scale()
            self.clamp()
        super().resizeEvent(event)

    def image_size(self):
        if self.pixmap is None:
            return 1.0, 1.0
        return float(self.pixmap.width()), float(self.pixmap.height())

    def fit_scale(self):
        iw, ih = self.image_size()
        return max(0.01, min((self.width() - 40) / iw, (self.height() - 40) / ih))

    def is_fit(self):
        return abs(self.scale - self.fit_scale()) < 1e-3

    def max_scale(self):
        return max(self.fit_scale() * 4, 8.0)

    def image_rect(self, scale=None, cx=None, cy=None):
        iw, ih = self.image_size()
        s = self.scale if scale is None else scale
        x = self.cx if cx is None else cx
        y = self.cy if cy is None else cy
        return QRectF(x - iw * s / 2, y - ih * s / 2, iw * s, ih * s)

    def fit_rect(self):
        return self.image_rect(self.fit_scale(), self.width() / 2, self.height() / 2)

    def clamp(self):
        iw, ih = self.image_size()
        w, h = self.width(), self.height()
        half_w, half_h = iw * self.scale / 2, ih * self.scale / 2
        self.cx = w / 2 if half_w * 2 <= w else min(half_w, max(w - half_w, self.cx))
        self.cy = h / 2 if half_h * 2 <= h else min(half_h, max(h - half_h, self.cy))

    # Abrir y cerrar ----------------------------------------------------------------------------------------------

    def open(self, path, source=None):
        """source: rectángulo de la miniatura en coordenadas de la ventana (para crecer desde ella)."""
        if self.isVisible() and not self.closing:
            self.show_path(path, 0)
            return
        self.anim.stop()
        self.closing = False
        self.setGeometry(self.host.rect())
        self.raise_()
        self.show()
        self.setFocus()
        self.path = str(path)
        self.pixmap = None
        self.transition = None
        self.swipe = 0.0
        self.backdrop = 0.0
        self.morph = (QRectF(source), 0.0) if source is not None else None
        self.set_chrome(True, instant=True)
        for fader in self.faders:
            fader.effect.setOpacity(0.0)
        self._refresh_texts()
        self.upgrade = None
        cached = self._cached(self.path)
        quick = None if cached is not None else getattr(self.gallery, "quick_pixmap", lambda _: None)(self.path)
        if cached is not None:
            self._start_open(cached)
        elif quick is not None:
            # Abre al instante con la vista previa y cambia a la imagen completa cuando termina de cargar.
            self.upgrade = self.path
            self.loader.request(self.path, FULL)
            self._start_open(quick)
        else:
            self.waiting = (self.path, 0)
            self.loader.request(self.path, FULL)
            self.update()

    def _start_open(self, pixmap):
        self._set_pixmap(pixmap)
        self.scale = self.fit_scale()
        self.cx, self.cy = self.width() / 2, self.height() / 2
        self._preload()
        self.anim_kind = "open"
        self._run(320 if self.morph else 230, QEasingCurve.Type.OutQuint)
        for fader in self.faders:
            fader.target = -1
        self.set_chrome(True)

    def close_viewer(self):
        if not self.isVisible() or self.closing:
            return
        self.stop_play()
        self.inertia.stop()
        self.zoom_anim.stop()
        self.closing = True
        source = self.gallery.thumb_rect(self.path, self)
        self.morph = (QRectF(source), 1.0) if source is not None and self.pixmap is not None else None
        for fader in self.faders:
            fader.to(0.0, 160)
        self.info_button.setChecked(False)
        self.anim_kind = "close"
        self._run(260 if self.morph else 180, QEasingCurve.Type.InOutCubic)

    def _run(self, duration, curve):
        self.anim.stop()
        if ANIMATION["estilo"] == "ninguna":
            duration = 1
        self.anim.setDuration(duration)
        self.anim.setEasingCurve(curve)
        self.anim.start()

    def _tick(self, value):
        t = float(value)
        if self.anim_kind == "open":
            self.backdrop = t
        elif self.anim_kind == "close":
            self.backdrop = 1 - t
        elif self.anim_kind in ("slide", "fade", "back"):
            self.transition["t"] = t
        self.update()

    def _done(self):
        kind = self.anim_kind
        self.anim_kind = None
        if kind == "open":
            self.morph = None
            self.backdrop = 1.0
        elif kind == "close":
            self.hide()
            self.closing = False
            self.morph = None
            self.pixmap = None
            self.fit_cache = None
            self.gallery.grid.setFocus()
        elif kind in ("slide", "fade", "back"):
            self.transition = None
            self.swipe = 0.0
            if self.waiting is None and self.pending_step:
                step, self.pending_step = self.pending_step, 0
                self.go(step)
        self.update()

    # Imágenes ----------------------------------------------------------------------------------------------------

    pending_step = 0

    def _cached(self, path):
        pixmap = self.cache.get(path)
        if pixmap is not None:
            self.cache.move_to_end(path)
        return pixmap

    def _loaded(self, path, limit, image):
        if limit != FULL:
            return
        pixmap = QPixmap.fromImage(image) if not image.isNull() else QPixmap(1, 1)
        self.cache[path] = pixmap
        self.cache.move_to_end(path)
        self._trim_cache()
        if self.upgrade == path and self.path == path and self.pixmap is not None and self.isVisible():
            self.upgrade = None
            if pixmap.width() > self.pixmap.width():
                # Mismo tamaño en pantalla, más detalle para acercar.
                self.scale *= self.pixmap.width() / pixmap.width()
                self._set_pixmap(pixmap)
                self.update()
            return
        if self.waiting and self.waiting[0] == path and self.isVisible() and not self.closing:
            _, direction = self.waiting
            self.waiting = None
            if self.pixmap is None:
                self._start_open(pixmap)
            else:
                self._swap(path, pixmap, direction)

    def _trim_cache(self):
        """Pocas imágenes grandes en memoria: se descartan las más viejas (nunca la que se está viendo)."""
        def weight(pixmap):
            return pixmap.width() * pixmap.height() * 4
        total = sum(weight(p) for p in self.cache.values())
        for old in list(self.cache):
            if len(self.cache) <= 2 or (len(self.cache) <= 6 and total <= CACHE_BYTES):
                break
            if old == self.path:
                continue
            total -= weight(self.cache.pop(old))

    def _set_pixmap(self, pixmap):
        self.pixmap = pixmap
        self.fit_cache = None

    def _preload(self):
        for step in (1, -1):
            neighbor = self.gallery.neighbor(self.path, step)
            if neighbor and neighbor not in self.cache:
                self.loader.request(neighbor, FULL)

    def _display(self):
        """La imagen escalada al tamaño ajustado (se calcula una vez; al acercar se usa la original)."""
        if self.pixmap is None:
            return None
        ratio = self.devicePixelRatioF()
        rect = self.fit_rect()
        size = QSize(max(1, round(rect.width() * ratio)), max(1, round(rect.height() * ratio)))
        key = (self.pixmap.cacheKey(), size.width(), size.height())
        if self.fit_cache is None or self.fit_cache[0] != key:
            scaled = self.pixmap if size.width() >= self.pixmap.width() else self.pixmap.scaled(
                size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.fit_cache = (key, scaled)
        return self.fit_cache[1]

    def _source_for(self, rect):
        """Pixmap para dibujar en rect: el escalado si alcanza, la original si se está acercando."""
        display = self._display()
        if display is not None and rect.width() * self.devicePixelRatioF() <= display.width() + 1:
            return display
        return self.pixmap

    # Navegación --------------------------------------------------------------------------------------------------

    def go(self, step):
        if self.closing or self.pixmap is None:
            return
        if self.anim_kind in ("slide", "fade") or self.waiting:
            self.pending_step = step
            return
        target = self.gallery.neighbor(self.path, step)
        if not target:
            self._bump(step)
            return
        self.show_path(target, step)

    def show_path(self, path, direction):
        path = str(path)
        self.upgrade = None
        self.gallery.select_path(path)
        cached = self._cached(path)
        if cached is not None:
            self._swap(path, cached, direction)
        else:
            self.waiting = (path, direction)
            self.loader.request(path, FULL)
            QTimer.singleShot(160, lambda: self.waiting and self.waiting[0] == path and self.flash("Cargando…", 2000))

    def _swap(self, path, pixmap, direction):
        previous = None
        if self.pixmap is not None and direction:
            previous = {"pixmap": self._source_for(self.image_rect()), "rect": self.image_rect(), "dir": direction,
                        "swipe": self.swipe, "t": 0.0}
        self.path = path
        self._set_pixmap(pixmap)
        self.scale = self.fit_scale()
        self.cx, self.cy = self.width() / 2, self.height() / 2
        self.inertia.stop()
        self._refresh_texts()
        self._preload()
        if previous is not None and ANIMATION["estilo"] != "ninguna":
            previous["kind"] = "fade" if self.playing else "slide"
            self.transition = previous
            self.anim_kind = previous["kind"]
            if self.playing:
                self._run(650, QEasingCurve.Type.InOutSine)
            else:
                remaining = 1 - min(0.9, abs(self.swipe) / max(1, self.width()))
                self._run(int(170 + 190 * remaining), QEasingCurve.Type.OutCubic)
        else:
            self.transition = None
            self.swipe = 0.0
        if self.pill_fader.target > 0 and self.pill.text() == "Cargando…":
            self.pill_fader.to(0.0, 150)
        self.update()

    def _bump(self, step):
        """Al llegar a la primera o la última, la imagen rebota un poco."""
        if ANIMATION["estilo"] == "ninguna":
            return
        self.transition = {"kind": "back", "swipe": -40.0 * step, "t": 0.0, "dir": 0}
        self.anim_kind = "back"
        self._run(340, _spring(1.1))
        self.flash("Primera imagen" if step < 0 else "Última imagen")

    def _refresh_texts(self):
        index, count = self.gallery.position(self.path)
        self.title.setText(self.gallery.display_name(self.path))
        reader = QImageReader(self.path)
        size = reader.size()
        dims = f"{size.width()} × {size.height()}  ·  " if size.isValid() else ""
        self.subtitle.setText(f"{dims}{index + 1} de {count}" if count else dims)
        self.prev_button.setEnabled(index > 0)
        self.next_button.setEnabled(0 <= index < count - 1)
        self.side_prev.setVisible(index > 0)
        self.side_next.setVisible(0 <= index < count - 1)
        meta = self.gallery.meta if str(self.gallery.selected) == self.path else {}
        for widget in self.prompt_tools:
            widget.setEnabled(bool(meta.get("positivo")))
        self.info_name.setText(self.title.text())
        self.info_details.setText(self.gallery.details.text())
        self.info_prompt.setText(meta.get("positivo") or "Sin prompt guardado en la imagen.")
        self._update_zoom_label()

    # Zoom --------------------------------------------------------------------------------------------------------

    def zoom_to(self, scale, anchor=None, animate=True):
        if self.pixmap is None:
            return
        scale = max(self.fit_scale(), min(self.max_scale(), scale))
        anchor = anchor or QPointF(self.width() / 2, self.height() / 2)
        # Punto de la imagen bajo el ancla: queda quieto mientras cambia la escala.
        iw, ih = self.image_size()
        u = (anchor.x() - self.cx) / self.scale + iw / 2
        v = (anchor.y() - self.cy) / self.scale + ih / 2
        self.inertia.stop()
        if animate and ANIMATION["estilo"] != "ninguna":
            self.zoom_from = (self.scale, self.cx, self.cy)
            self.zoom_goal = (scale, anchor, u, v)
            self.zoom_anim.stop()
            self.zoom_anim.start()
        else:
            self._apply_zoom(scale, anchor, u, v)

    def _apply_zoom(self, scale, anchor, u, v):
        iw, ih = self.image_size()
        self.scale = scale
        self.cx = anchor.x() - (u - iw / 2) * scale
        self.cy = anchor.y() - (v - ih / 2) * scale
        self.clamp()
        self._update_zoom_label()
        self.update()

    def _zoom_tick(self, value):
        if self.zoom_goal is None:
            return
        t = float(value)
        s0 = self.zoom_from[0]
        scale, anchor, u, v = self.zoom_goal
        # Interpolación geométrica: el acercamiento se siente parejo en todo el recorrido.
        self._apply_zoom(s0 * (scale / s0) ** t, anchor, u, v)

    def zoom_by(self, factor, anchor=None):
        running = self.zoom_anim.state() == QVariantAnimation.State.Running
        base = self.zoom_goal[0] if running and self.zoom_goal else self.scale
        if self.zoom_anim.state() == QVariantAnimation.State.Running:
            self.zoom_anim.stop()
        self.zoom_to(base * factor, anchor)

    def toggle_fit(self, anchor=None):
        if self.is_fit():
            ratio = self.devicePixelRatioF()
            real = 1.0 / ratio
            self.zoom_to(real if real > self.fit_scale() * 1.25 else self.fit_scale() * 2.5, anchor)
        else:
            self.zoom_to(self.fit_scale(), anchor)

    def _update_zoom_label(self):
        if self.pixmap is None:
            return
        percent = round(self.scale * self.devicePixelRatioF() * 100)
        self.zoom_label.setText(f"{percent} %")
        self.setCursor(Qt.CursorShape.OpenHandCursor if not self.is_fit() else Qt.CursorShape.ArrowCursor)

    # Mouse y teclado ---------------------------------------------------------------------------------------------

    def wheelEvent(self, event):
        if self.pixmap is None or self.anim_kind in ("open", "close"):
            return
        steps = event.angleDelta().y() / 120.0
        if steps:
            self.zoom_by(1.25 ** steps, event.position())
            QTimer.singleShot(190, lambda: self.flash(self.zoom_label.text(), 700))
        event.accept()

    def mousePressEvent(self, event):
        self.wake()
        if event.button() == Qt.MouseButton.BackButton:
            self.go(-1)
            return
        if event.button() == Qt.MouseButton.ForwardButton:
            self.go(1)
            return
        if event.button() != Qt.MouseButton.LeftButton or self.pixmap is None or self.closing:
            return
        self.stop_play()
        self.inertia.stop()
        self.zoom_anim.stop()
        self.drag = {"start": event.position(), "cx": self.cx, "cy": self.cy, "moved": False, "inside": self.image_rect().contains(event.position())}
        self.samples = [(time.perf_counter(), event.position())]
        if not self.is_fit():
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        self.wake()
        if self.drag is None:
            return
        delta = event.position() - self.drag["start"]
        if not self.drag["moved"] and math.hypot(delta.x(), delta.y()) < 4:
            return
        self.drag["moved"] = True
        self.samples.append((time.perf_counter(), event.position()))
        self.samples = self.samples[-6:]
        if self.is_fit():
            # Sin zoom, arrastrar de costado pasa de imagen (con resistencia si no hay más).
            dx = delta.x()
            if not self.gallery.neighbor(self.path, -1 if dx > 0 else 1):
                dx = math.copysign(abs(dx) ** 0.75, dx)
            self.swipe = dx
        else:
            self.cx = self.drag["cx"] + delta.x()
            self.cy = self.drag["cy"] + delta.y()
            self.clamp()
        self.update()

    def mouseReleaseEvent(self, event):
        drag, self.drag = self.drag, None
        if drag is None:
            return
        self._update_zoom_label()
        velocity = self._velocity()
        if not drag["moved"]:
            if not drag["inside"] and self.is_fit():
                self.close_viewer()  # clic en el fondo, fuera de la imagen
            return
        if self.is_fit():
            limit = self.width() * 0.14
            step = -1 if self.swipe > 0 else 1
            flick = abs(velocity.x()) > 0.6 and (velocity.x() > 0) == (self.swipe > 0)
            if (abs(self.swipe) > limit or flick) and self.gallery.neighbor(self.path, step):
                self.go(step)
            else:
                self.transition = {"kind": "back", "swipe": self.swipe, "t": 0.0, "dir": 0}
                self.swipe = 0.0
                self.anim_kind = "back"
                self._run(300, _spring(0.7))
        else:
            self.velocity = velocity
            self.last_inertia = time.perf_counter()
            self.inertia.start()

    def _velocity(self):
        """Velocidad del puntero (px/ms) con las últimas muestras."""
        if len(self.samples) < 2:
            return QPointF()
        (t0, p0), (t1, p1) = self.samples[0], self.samples[-1]
        if time.perf_counter() - t1 > 0.08:
            return QPointF()
        dt = max(1.0, (t1 - t0) * 1000)
        return QPointF((p1.x() - p0.x()) / dt, (p1.y() - p0.y()) / dt)

    def _inertia_step(self):
        now = time.perf_counter()
        dt = min(40.0, (now - self.last_inertia) * 1000)
        self.last_inertia = now
        self.cx += self.velocity.x() * dt
        self.cy += self.velocity.y() * dt
        before = (self.cx, self.cy)
        self.clamp()
        friction = 0.0045 * dt
        vx = 0.0 if before[0] != self.cx else self.velocity.x() * max(0.0, 1 - friction)
        vy = 0.0 if before[1] != self.cy else self.velocity.y() * max(0.0, 1 - friction)
        self.velocity = QPointF(vx, vy)
        if math.hypot(vx, vy) < 0.02:
            self.inertia.stop()
        self.update()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.pixmap is not None:
            self.drag = None
            self.toggle_fit(event.position())

    def keyPressEvent(self, event):
        key = event.key()
        ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self.wake()
        if key == Qt.Key.Key_Escape:
            if self.playing:
                self.stop_play()
            elif self.info_button.isChecked():
                self.info_button.setChecked(False)
            else:
                self.close_viewer()
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_PageUp):
            self.go(-1)
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_PageDown):
            self.go(1)
        elif key == Qt.Key.Key_Home:
            self.show_edge(0)
        elif key == Qt.Key.Key_End:
            self.show_edge(-1)
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_by(1.4)
        elif key in (Qt.Key.Key_Minus, Qt.Key.Key_Underscore):
            self.zoom_by(1 / 1.4)
        elif key == Qt.Key.Key_0:
            self.zoom_to(self.fit_scale())
        elif key == Qt.Key.Key_1:
            self.zoom_to(1.0 / self.devicePixelRatioF())
        elif key == Qt.Key.Key_Space:
            self.toggle_play()
        elif key == Qt.Key.Key_I:
            self.info_button.toggle()
        elif key == Qt.Key.Key_Delete:
            self.trash()
        elif key == Qt.Key.Key_C and ctrl:
            self.copy_prompt() if shift else self.copy_image()
        else:
            super().keyPressEvent(event)

    def show_edge(self, which):
        target = self.gallery.edge(which)
        if target and target != self.path:
            index, _ = self.gallery.position(self.path)
            target_index, _ = self.gallery.position(target)
            self.show_path(target, 1 if target_index > index else -1)

    # Controles ---------------------------------------------------------------------------------------------------

    def wake(self):
        if not self.chrome and not self.playing:
            self.set_chrome(True)
        self.idle.start()

    def set_chrome(self, visible, instant=False):
        if visible and self.playing:
            visible = False
        self.chrome = visible
        for fader in self.faders:
            fader.to(1.0 if visible else 0.0, 1 if instant else (200 if visible else 450))
        if not visible and not self.info_button.isChecked() and self.isVisible() and self.drag is None:
            self.setCursor(Qt.CursorShape.BlankCursor)
        elif visible:
            self._update_zoom_label()
        if visible:
            self.idle.start()

    def toggle_info(self, on):
        self.info.setVisible(on)
        if on:
            self.info.raise_()

    def flash(self, text, ms=1100):
        self.pill.setText(text)
        self.pill.adjustSize()
        self.pill.move((self.width() - self.pill.width()) // 2, 96)
        self.pill.raise_()
        self.pill_fader.to(1.0, 120)
        self.pill_timer.start(ms)

    def toggle_play(self):
        if self.playing:
            self.stop_play()
        else:
            self.playing = True
            self.play_button.setIcon(line_icon("pause"))
            self.zoom_to(self.fit_scale())
            self.set_chrome(False)
            self.flash("Presentación · Espacio o clic para salir", 1800)
            self.slideshow.start()

    def stop_play(self):
        if not self.playing:
            return
        self.playing = False
        self.slideshow.stop()
        self.play_button.setIcon(line_icon("play"))
        self.set_chrome(True)

    def _next_slide(self):
        if not self.gallery.neighbor(self.path, 1):
            self.stop_play()
            self.flash("Fin de la presentación")
            return
        self.go(1)

    def copy_prompt(self):
        prompt = self.gallery.meta.get("positivo", "") if str(self.gallery.selected) == self.path else ""
        if not prompt:
            self.flash("Esta imagen no tiene prompt guardado")
            return
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(prompt)
        self.flash("Prompt copiado")

    def copy_image(self):
        if self.pixmap is None:
            return
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setImage(QImage(self.path))
        self.flash("Imagen copiada")

    def _leave(self, action):
        """Acciones que llevan a otra página: cierran el visor primero."""
        self.close_viewer()
        action()

    def edit(self):
        saved = self.gallery.edit_selected()
        if saved:
            self.cache.pop(str(saved), None)
            self.show_path(str(saved), 1)

    def trash(self):
        current = self.path
        following = self.gallery.neighbor(current, 1) or self.gallery.neighbor(current, -1)
        if not self.gallery.remove():
            return
        self.cache.pop(current, None)
        if not following:
            self.close_viewer()
            return
        self.show_path(following, 1)

    # Dibujo ------------------------------------------------------------------------------------------------------

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        backdrop = QColor(BACKDROP)
        backdrop.setAlphaF(0.96 * self.backdrop)
        painter.fillRect(self.rect(), backdrop)
        if self.pixmap is None:
            return
        width = self.width() + 40
        transition = self.transition
        if self.morph is not None:
            self._paint_morph(painter)
        elif self.anim_kind in ("open", "close"):
            # Sin miniatura de origen: fundido con un leve acercamiento.
            painter.setOpacity(self.backdrop)
            self._paint_current(painter, 0.0, 0.94 + 0.06 * self.backdrop)
        elif transition and transition["kind"] == "slide":
            t, d = transition["t"], transition["dir"]
            old_x = _lerp(transition["swipe"], -d * width, t)
            new_x = _lerp(d * width + transition["swipe"], 0.0, t)
            painter.setOpacity(1 - 0.35 * t)
            painter.drawPixmap(transition["rect"].translated(old_x, 0), transition["pixmap"], QRectF(transition["pixmap"].rect()))
            painter.setOpacity(0.75 + 0.25 * t)
            self._paint_current(painter, new_x)
        elif transition and transition["kind"] == "fade":
            t = transition["t"]
            painter.setOpacity(1.0)
            painter.drawPixmap(transition["rect"], transition["pixmap"], QRectF(transition["pixmap"].rect()))
            painter.setOpacity(t)
            self._paint_current(painter, 0.0, 1.03 - 0.03 * t)
        elif transition and transition["kind"] == "back":
            self._paint_current(painter, _lerp(transition["swipe"], 0.0, transition["t"]))
        else:
            self._paint_current(painter, self.swipe)
        painter.setOpacity(1.0)

    def _paint_current(self, painter, dx=0.0, grow=1.0):
        rect = self.image_rect()
        if grow != 1.0:
            rect = QRectF(rect.center().x() - rect.width() * grow / 2, rect.center().y() - rect.height() * grow / 2,
                          rect.width() * grow, rect.height() * grow)
        rect.translate(dx, 0)
        source = self._source_for(rect)
        if source is self.pixmap and not self.is_fit():
            # Con zoom solo se dibuja la parte visible (más rápido con imágenes grandes).
            visible = rect.intersected(QRectF(self.rect()))
            if visible.isEmpty():
                return
            k = self.pixmap.width() / rect.width()
            src = QRectF((visible.x() - rect.x()) * k, (visible.y() - rect.y()) * k, visible.width() * k, visible.height() * k)
            if self.scale * self.devicePixelRatioF() >= 2.5:
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)  # píxeles nítidos de cerca
            painter.drawPixmap(visible, self.pixmap, src)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            return
        painter.drawPixmap(rect, source, QRectF(source.rect()))

    def _paint_morph(self, painter):
        """Apertura y cierre: la imagen sale de la miniatura (recortada como ella) y crece hasta su tamaño."""
        thumb, _ = self.morph
        t = self.backdrop
        fit = self.fit_rect() if self.anim_kind == "open" else self.image_rect()
        cover_k = max(thumb.width() / max(1.0, fit.width()), thumb.height() / max(1.0, fit.height()))
        cover = QRectF(thumb.center().x() - fit.width() * cover_k / 2, thumb.center().y() - fit.height() * cover_k / 2,
                       fit.width() * cover_k, fit.height() * cover_k)
        rect = _lerp_rect(cover, fit, t)
        clip = _lerp_rect(thumb, fit, t)
        path = QPainterPath()
        radius = _lerp(12, 0, t)
        path.addRoundedRect(clip, radius, radius)
        painter.setClipPath(path)
        source = self._source_for(rect)
        painter.drawPixmap(rect, source, QRectF(source.rect()))
        painter.setClipping(False)
