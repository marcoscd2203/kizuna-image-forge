from pathlib import Path
import argparse
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from secrets import randbelow
from types import SimpleNamespace

from windows import rutas
rutas.iniciar()   # antes que todo: muda los datos viejos y deja todo dentro de la carpeta del programa

from puente.__main__ import bridge
from puente.biblioteca import Library
from puente.conector import PREFERENCIA as FUNNEL_PROPIO, Conector
from puente.comfy import Comfy, EngineError
from puente.motor import ManagedMotor
from puente.reparar import antes_de_abrir, arranque_fallido
from puente.procesos import PROTEGIDOS, cerrar_descendientes, con_nombre, relevo_activo, sin_sesion

from windows import ayuda
from windows import actualizador
from windows import guardian
from windows import relevo
from windows import limpieza
from windows import disposicion
from windows.disposicion import Barra
from windows.actualizador import Updater
from windows.ajustes import Connection, SettingsPage
from windows.api import Studio
from windows import asistente
from windows.asistente import Wizard
from windows.catalogo import Catalog, Scene
from windows.crear import Create
from windows.entrenamiento import Entrenador, opciones_al_apagar
from windows.entrenar import TrainPage
from windows.deteccion import models_folder, output_folder
from windows.galeria import Gallery, load_folder
from windows.modelos import ModelSettings, recommended
from windows.motor import MOTOR_TEXT, Engine, MotorPage
from windows.tema import ARTE, apply_theme
from windows.ui import Dot, ICONS, avatar, button, fade_in, glyph, glyph_icon, label, set_animation_style
from windows.version import VERSION
from PySide6.QtCore import (QBuffer, QCoreApplication, QEasingCurve, QEvent, QIODevice, QObject, QPointF, QRectF, QSettings, QSize, Qt,
                            QTimer, QUrl, QVariantAnimation, Signal)
from windows.disposicion import instalar_filtro
from PySide6.QtGui import (QColor, QDesktopServices, QImage, QImageReader, QLinearGradient, QPainter, QPen, QPixmap,
                           QBrush, QConicalGradient, QRadialGradient)
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QBoxLayout, QButtonGroup, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu,
                               QMessageBox, QPushButton, QRadioButton, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

ROOT = Path(__file__).resolve().parent.parent
NAV = [("crear", "Crear"), ("personajes", "Personajes"), ("escena", "Escena"), ("galeria", "Galería"),
       ("entrenar", "Entrenar LoRA"), ("motor", "Motor y modelos"), ("ajustes", "Ajustes")]


def nav_index(key):
    return [name for name, _ in NAV].index(key)


def user_data():
    return rutas.datos()


def apk_code(path):
    try:
        return int(json.loads(path.with_suffix(".json").read_text(encoding="utf-8")).get("codigo", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


def bundled_apk():
    """La APK de código más alto entre la incluida, la publicada por compilar.py y la de desarrollo."""
    # Hasta 1.6.40 la APK se llamaba AnimeStudioNuevo.apk: se acepta como respaldo.
    candidates = [folder / name for folder in (ARTE.parent / "movil", user_data() / "movil", ROOT / "dist" / "android")
                  for name in ("KizunaImageForge.apk", "AnimeStudioNuevo.apk") if (folder / name).is_file()]
    return str(max(candidates, key=apk_code)) if candidates else None


def pairing_code(preferences):
    code = preferences.value("movil/codigo", "", type=str)
    if not (len(code) == 6 and code.isdigit()):
        code = f"{randbelow(1_000_000):06d}"
        preferences.setValue("movil/codigo", code)
        preferences.sync()
    return code


def thumbnail(path, side, kind="jpg"):
    """Miniatura para el celular; QImageReader se puede usar fuera del hilo de la interfaz."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and (size.width() > side or size.height() > side):
        reader.setScaledSize(size.scaled(QSize(side, side), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        return b""
    if kind == "jpg" and image.hasAlphaChannel():
        image = image.convertToFormat(QImage.Format.Format_RGB32)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "JPG" if kind == "jpg" else "PNG", 85 if kind == "jpg" else -1)
    return bytes(buffer.data())


class Desktop(QObject):
    """Lo que el puente le pide al escritorio cuando atiende al celular."""
    motor_requested = Signal(str, str)   # acción y qué hacer con el entrenador al apagar
    settings_requested = Signal(object, object)   # modelo, valores (None = recomendados)
    cleanup_settings_changed = Signal()            # el celular cambió los ajustes de limpieza

    def __init__(self, model_settings, loras_folder, preferences):
        super().__init__()
        self.version = VERSION
        self._model_settings = model_settings
        self.loras_folder = loras_folder
        self.preferences = preferences
        self._addresses = []

    def model_settings(self, model):
        return self._model_settings.get(model)

    def save_model_settings(self, model, values):
        """Llamado desde el hilo del puente: el guardado real se hace en el hilo de la ventana."""
        self.settings_requested.emit(model, values)
        result = recommended(model)
        if values:
            result.update(values)
        return result

    def civitai_key(self):
        # El puente corre en otro hilo: se lee con un QSettings propio sobre el mismo archivo.
        settings = QSettings(self.preferences.fileName(), self.preferences.format())
        return settings.value("civitai/clave", "", type=str).strip()

    def motor_request(self, action, training="seguir"):
        self.motor_requested.emit(action, training)

    def background(self):
        # Desde el hilo del puente: QSettings propio sobre el mismo archivo.
        return QSettings(self.preferences.fileName(), self.preferences.format()).value(
            "segundo_plano/activo", True, type=bool)

    def addresses(self):
        return self._addresses

    def internet(self):
        connection = getattr(self, "connection", None)
        return connection.conector.estado if connection else {}

    def remote_url(self):
        connection = getattr(self, "connection", None)
        return connection.funnel_url if connection else ""

    def refresh_addresses(self):
        try:
            from windows.red import local_addresses
            self._addresses = [dict(ip=ip, nombre=name, tipo=kind) for ip, name, kind in local_addresses()
                               if kind != "virtual"]
        except Exception:
            self._addresses = []


class PowerButton(QPushButton):
    """Botón redondo de encendido, como el de la APK: verde con el motor encendido, azul con el programa
    abierto y el motor apagado, y rojo si el motor falló o se está apagando todo.
    Efectos: halo que respira mientras está encendido, relieve con reflejo, crece al pasar el mouse, se hunde
    al apretarlo y, al apagar, un aro gira mientras pasa a rojo de a poco."""
    GREEN = QColor("#22c55e")
    BLUE = QColor("#3b82f6")
    RED = QColor("#dc2626")
    SIZE = 54      # lugar para el halo y el aro de apagado
    CIRCLE = 36    # diámetro del botón

    def __init__(self):
        super().__init__()
        self.setObjectName("power")
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setStyleSheet("QPushButton#power { background: transparent; border: none; padding: 0; }")
        self.icon_pixmap = glyph_icon(ICONS["power"], "#ffffff").pixmap(QSize(18, 18))
        self.color = QColor(self.BLUE)
        self.running = False
        self.shutting_down = False
        self.phase = 0.0      # respiración del halo
        self.spin = 0.0       # giro del anillo (siempre gira; apagando cambia de animación)
        self.stretch = 0.0    # largo del arco mientras se apaga
        self.hover = 0.0      # 0 → 1 al pasar el mouse
        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.valueChanged.connect(self._blend)
        self.fade_from = self.fade_target = QColor(self.BLUE)
        self.on_finished = None
        self.animation.finished.connect(lambda: self.on_finished and self.on_finished())
        self.ticker = QTimer(self)
        self.ticker.setInterval(33)
        self.ticker.timeout.connect(self._tick)
        self.set_running(False, animate=False)

    def _paint_color(self, color):
        self.color = QColor(color)
        self.update()

    def _blend(self, t):
        """Mezcla por el tono (verde → amarillo → naranja → rojo) y no en RGB, que pasa por un oliva apagado."""
        a, b = self.fade_from, self.fade_target
        ha, hb = max(a.hsvHueF(), 0.0), max(b.hsvHueF(), 0.0)
        if abs(ha - hb) > 0.5:      # por el lado corto del círculo: de azul a rojo pasa por violeta, no por verde
            ha, hb = (ha, hb + 1) if ha > hb else (ha + 1, hb)
        mix = lambda x, y: x + (y - x) * t
        self._paint_color(QColor.fromHsvF(mix(ha, hb) % 1.0, mix(a.hsvSaturationF(), b.hsvSaturationF()),
                                          mix(a.valueF(), b.valueF())))

    def _tick(self):
        self.phase = (self.phase + 0.033 / 2.4) % 1.0           # una respiración cada 2,4 s
        if self.shutting_down:
            self.spin = (self.spin - 11) % 360                  # apagando: rápido y al revés
            self.stretch = (self.stretch + 0.033 / 1.1) % 1.0   # el arco se estira y se encoge
        else:
            self.spin = (self.spin - 3.0) % 360                 # siempre: una vuelta cada ~4 s
        target = 1.0 if self.underMouse() and self.isEnabled() else 0.0
        self.hover += (target - self.hover) * 0.25
        if abs(target - self.hover) < 0.01:
            self.hover = target
        self.update()

    def _wake(self):
        if not self.ticker.isActive() and self.isVisible():
            self.ticker.start()

    def enterEvent(self, event):
        self._wake()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._wake()
        super().leaveEvent(event)

    def showEvent(self, event):
        self._wake()
        super().showEvent(event)

    def hideEvent(self, event):
        self.ticker.stop()   # sin repintar con la ventana en la bandeja
        super().hideEvent(event)

    def set_running(self, running, animate=True, failed=False):
        if self.shutting_down:
            return
        self.running = running
        self.setToolTip("Programa abierto y motor encendido · tocá para apagar" if running
                        else "El motor falló al iniciar · tocá para apagar el programa" if failed
                        else "Programa abierto, motor apagado · tocá para apagar el programa")
        target = self.GREEN if running else self.RED if failed else self.BLUE
        if not animate:
            self.animation.stop()
            self._paint_color(target)
            return
        self.fade_to(target, 450)

    def fade_to(self, target, duration, finished=None):
        self.on_finished = None
        self.animation.stop()
        self.fade_from, self.fade_target = QColor(self.color), QColor(target)
        self.animation.setDuration(duration)
        self.animation.setEasingCurve(QEasingCurve.Type.InOutSine)
        self.on_finished = finished
        self.animation.start()

    def start_shutdown(self, finished):
        """De su color a rojo de a poco con el aro girando; `finished` se llama cuando llegó al rojo."""
        self.shutting_down = True
        self.setEnabled(False)
        self.setToolTip("Apagando…")
        if self.color == self.RED:
            self._paint_color(self.GREEN)
        self._wake()
        self.fade_to(self.RED, 1200, finished)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QPointF(self.width() / 2, self.height() / 2)
        base = QColor(self.color)
        pressed = self.isDown()
        scale = (1.0 + 0.06 * self.hover) * (0.92 if pressed else 1.0)
        radius = self.CIRCLE / 2 * scale
        # Halo: respira con el motor encendido, más fuerte con el mouse encima o apagando.
        breath = 0.5 - 0.5 * math.cos(self.phase * (3 if self.shutting_down else 1) * 2 * math.pi)
        glow = 0.18 + (0.45 * breath if self.shutting_down else 0.30 * breath if self.running else 0.0) + 0.25 * self.hover
        halo = QRadialGradient(center, self.SIZE / 2)
        inner = QColor(base); inner.setAlphaF(min(glow, 0.75))
        outer = QColor(base); outer.setAlphaF(0.0)
        halo.setColorAt(radius / (self.SIZE / 2) * 0.85, inner)
        halo.setColorAt(1.0, outer)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, self.SIZE / 2, self.SIZE / 2)
        # Relieve: degradé de claro (arriba a la izquierda) a oscuro.
        fill = QRadialGradient(QPointF(center.x() - radius * 0.35, center.y() - radius * 0.45), radius * 1.6)
        top, bottom = base.lighter(135 if not pressed else 110), base.darker(150 if not pressed else 175)
        fill.setColorAt(0.0, top)
        fill.setColorAt(0.55, base)
        fill.setColorAt(1.0, bottom)
        painter.setBrush(fill)
        painter.setPen(QPen(base.lighter(170), 1.6))
        painter.drawEllipse(center, radius, radius)
        # Reflejo de vidrio en la mitad de arriba.
        if not pressed:
            shine = QLinearGradient(center.x(), center.y() - radius, center.x(), center.y())
            shine.setColorAt(0.0, QColor(255, 255, 255, 95))
            shine.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(shine)
            painter.drawEllipse(QRectF(center.x() - radius * 0.72, center.y() - radius * 0.92, radius * 1.44, radius * 0.95))
        # Anillo al lado del botón: siempre en movimiento.
        # Al apagar cambia: un arco blanco que se estira y se encoge, rápido y al revés, hasta que se cerró todo.
        ring = QRectF(center.x() - radius - 4, center.y() - radius - 4, 2 * radius + 8, 2 * radius + 8)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.shutting_down:
            pen = QPen(QColor(255, 255, 255, 235), 2.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            length = 30 + 230 * (0.5 - 0.5 * math.cos(self.stretch * 2 * math.pi))
            painter.drawArc(ring, int(self.spin * 16), int(length * 16))
        else:
            # Órbita de puntos con los colores de la marca: un riel tenue y 24 puntos por los que corre una onda
            # de brillo (violeta → rosa) que gira; los puntos crecen cuando pasa la onda.
            track = QColor("#8b5cf6")
            track.setAlphaF(0.16 + 0.10 * self.hover)
            painter.setPen(QPen(track, 1.0))
            painter.drawEllipse(ring)
            painter.setPen(Qt.PenStyle.NoPen)
            orbit = ring.width() / 2
            violet, pink = QColor("#8b5cf6"), QColor("#f472b6")
            for index in range(24):
                angle = index * 15.0
                wave = max(0.0, math.cos(math.radians(angle - self.spin))) ** 3       # una onda que gira
                wave = max(wave, max(0.0, math.cos(math.radians(angle - self.spin - 180))) ** 6 * 0.55)  # eco opuesto
                dot = QColor.fromRgbF(violet.redF() + (pink.redF() - violet.redF()) * wave,
                                      violet.greenF() + (pink.greenF() - violet.greenF()) * wave,
                                      violet.blueF() + (pink.blueF() - violet.blueF()) * wave,
                                      min(1.0, 0.28 + 0.72 * wave + 0.15 * self.hover))
                painter.setBrush(dot)
                size = 0.9 + 1.3 * wave
                x = center.x() + orbit * math.cos(math.radians(angle))
                y = center.y() - orbit * math.sin(math.radians(angle))
                painter.drawEllipse(QPointF(x, y), size, size)
        # Ícono de encendido, escala con el botón.
        pixmap = self.icon_pixmap
        ratio = pixmap.devicePixelRatio() or 1
        w, h = pixmap.width() / ratio * scale, pixmap.height() / ratio * scale
        target = QRectF(center.x() - w / 2, center.y() - h / 2, w, h)
        painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
        painter.end()


class ShutdownOverlay(QWidget):
    """Tapa la ventana mientras se apaga: cada paso del cierre con su estado (✓ hecho, ● en curso, ○ falta).
    La ventana no se va hasta que todo quedó cerrado."""
    STEPS = ("Revisando los entrenamientos…", "Cerrando ComfyUI y liberando la VRAM…",
             "Cerrando los procesos de la app…", "Listo")

    def __init__(self, window):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("shutdownoverlay")
        self.setStyleSheet("QWidget#shutdownoverlay { background: rgba(8, 8, 14, 0.78); }"
                           "QFrame#shutdowncard { background: #15151f; border: 1px solid #3a3a55; border-radius: 14px; }")
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card = QFrame()
        card.setObjectName("shutdowncard")
        card.setFixedWidth(440)
        box = QVBoxLayout(card)
        box.setContentsMargins(26, 22, 26, 22)
        box.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(glyph("power", 20, "#f87171"))
        self.title = label("Apagando Kizuna Image Forge", None)
        self.title.setStyleSheet("font-size: 16px; font-weight: 700;")
        head.addWidget(self.title, 1)
        box.addLayout(head)
        self.rows = []
        for text in self.STEPS:
            row = label("○  " + text, None)
            row.setStyleSheet("color: #6b6b80;")
            box.addWidget(row)
            self.rows.append(row)
        self.note = label("La ventana se cierra sola cuando termina.", None)
        self.note.setStyleSheet("color: #8b8ba0; font-size: 11px;")
        box.addWidget(self.note)
        outer.addWidget(card, 0, Qt.AlignmentFlag.AlignCenter)
        instalar_filtro(window, self)
        self.setGeometry(window.rect())
        self.show()
        self.raise_()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize:
            self.setGeometry(watched.rect())
        return False

    def step(self, text):
        index = next((i for i, s in enumerate(self.STEPS) if text.startswith(s.rstrip("…"))), None)
        if index is None:
            return
        for i, row in enumerate(self.rows):
            if i < index or (i == index and i == len(self.rows) - 1):
                row.setText("✓  " + (text if i == index else self.STEPS[i]))
                row.setStyleSheet("color: #4ade80;")
            elif i == index:
                row.setText("●  " + self.STEPS[i])
                row.setStyleSheet("color: #fbbf24; font-weight: 650;")
        if index == len(self.rows) - 1:
            self.title.setText("Todo cerrado")
            self.note.setText("Cerrando la ventana…")


class StudioWindow(QMainWindow):
    motor_closed = Signal()   # lo emite el hilo que apaga ComfyUI; llega en el hilo de la ventana
    shutdown_step = Signal(str)   # qué está cerrando ahora el hilo de apagado
    tray = None
    exiting = False
    keep_training = False   # queda trabajo del entrenador: al salir se abre el relevo sin ventana
    motor_done = False   # ComfyUI y los procesos de la app ya se cerraron: recién ahí se van la ventana y el icono

    def background_enabled(self):
        return self.context.preferences.value("segundo_plano/activo", True, type=bool)

    def closeEvent(self, event):
        if self.motor_done:
            super().closeEvent(event)
            QApplication.instance().quit()
            return
        event.ignore()   # la ventana se va recién cuando ComfyUI y los procesos de la app quedaron cerrados
        if self.tray is not None and not self.exiting and self.background_enabled():
            self.hide_to_tray()
        else:
            self.exit_studio()

    def hide_to_tray(self):
        if self.tray is None or not self.background_enabled():
            self.showMinimized()
            return
        self.tray.show()
        self.hide()
        if not self.context.preferences.value("bandeja/avisado", False, type=bool):
            self.context.preferences.setValue("bandeja/avisado", True)
            self.tray.showMessage("Kizuna Image Forge sigue abierto",
                                  "El celular puede seguir conectándose. Para cerrar del todo, elegí Salir en este icono.",
                                  QSystemTrayIcon.MessageIcon.Information, 5000)

    def restore(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def bridge_stays(self, also_bridge=False):
        """¿Queda el puente móvil al cerrar? Manda «Servicios en segundo plano»: activada, queda siempre, salvo que se
        apague con el botón de encendido (PC o celular) marcando «Apagar también el puente móvil» (also_bridge);
        desactivada, el puente se cierra con el programa (pedido del 18-12-2026)."""
        return self.background_enabled() and not also_bridge

    def exit_studio(self, keep_bridge=None, training="seguir"):
        """Cierra el programa entero. El puente queda solo, sin ventana, con «Servicios en segundo plano» activada."""
        self.exiting = True
        guardian.cierre_limpio(user_data())   # salida pedida: si algo falla al cerrar, el guardián no lo relanza
        self.keep_bridge = self.bridge_stays() if keep_bridge is None else keep_bridge
        if not self.motor_done:
            # Salir de la bandeja, cerrar la ventana o actualizar: primero el mismo apagado que el botón de
            # encendido (ComfyUI, entrenamientos, procesos hijos), con la ventana y el icono todavía a la vista.
            self.shutdown_softly(keep_bridge=self.keep_bridge, training=training)
            return
        if self.tray is not None:
            self.tray.hide()
        from windows.disposicion import soltar_filtros
        soltar_filtros()   # antes de destruir nada: sin filtros, Qt no llama a Python con objetos a medio borrar
        QApplication.instance().quit()

    def ask_shutdown(self):
        """Botón Apagar de la barra (como el de la APK): cierra todo menos el puente, o también el puente con el check.
        Diálogo propio y no QMessageBox: en Windows ese reproduce el sonido del sistema al abrirse."""
        preferences = self.context.preferences
        dialog = QDialog(self)
        dialog.setWindowTitle("Apagar Kizuna Image Forge")
        box = QVBoxLayout(dialog)
        box.setContentsMargins(22, 20, 22, 18)
        box.setSpacing(12)
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(glyph("power", 18, "#f87171"), 0, Qt.AlignmentFlag.AlignTop)
        main_text = label("Se cierran todos los procesos de la app y se libera la memoria que ocupan en la PC: "
                           "el programa, ComfyUI, la generación y las instalaciones en curso.", None)
        main_text.setStyleSheet("font-weight: 650;")
        main_text.setWordWrap(True)
        head.addWidget(main_text, 1)
        box.addLayout(head)
        detail = label("", "muted")
        detail.setWordWrap(True)
        box.addWidget(detail)
        busy = self.active_work()
        if busy:
            warning = label("Hay " + ", ".join(busy) + ". Lo que siga se entrena solo, sin ventana, usando la placa y la "
                            "memoria, y al terminar el entrenador se cierra.", None)
            warning.setWordWrap(True)
            warning.setStyleSheet("color: #fbbf24; font-weight: 650; background: rgba(251, 191, 36, 0.10);"
                                  " border: 1px solid rgba(251, 191, 36, 0.35); border-radius: 8px; padding: 8px 10px;")
            box.addWidget(warning)
        choices = []
        for mode, text in self.training_choices():
            choice = QRadioButton(text)
            choice.setChecked(mode == "seguir")
            choices.append((mode, choice))
            box.addWidget(choice)
        if choices:
            hint = label("Detener un entrenamiento en curso pierde lo avanzado. Lo que todavía no empezó a entrenar queda "
                         "guardado y sigue cuando abras el programa.", "muted")
            hint.setWordWrap(True)
            box.addWidget(hint)
        check = QCheckBox("Apagar también el puente móvil")
        box.addWidget(check)

        def describe(on):
            if not self.background_enabled():
                detail.setText("«Servicios en segundo plano» está desactivada en Ajustes: el puente móvil se cierra "
                               "junto con el programa.")
                return
            detail.setText("También se apaga el puente móvil: ya no vas a poder conectarte desde el celular hasta que "
                           "abras la app a mano en la PC." if on else
                           "Queda solo el puente móvil, un proceso chico, para volver a encender todo desde el celular.")
            detail.setStyleSheet("color: #fca5a5;" if on else "")

        check.toggled.connect(describe)
        check.setChecked(preferences.value("apagar/puente_tambien", False, type=bool))
        describe(check.isChecked())
        check.setVisible(self.background_enabled())   # desactivada, no hay nada que elegir: el puente se cierra igual
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = button("Cancelar", None, "ghost")
        shutdown = button("Apagar", "power", "danger")
        cancel.clicked.connect(dialog.reject)
        shutdown.clicked.connect(dialog.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(shutdown)
        box.addLayout(buttons)
        # Con trabajo en curso, Enter cancela: apagar tiene que ser un clic a propósito.
        (cancel if busy else shutdown).setDefault(True)
        dialog.setFixedWidth(440)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if self.background_enabled():
            preferences.setValue("apagar/puente_tambien", check.isChecked())
            preferences.sync()
        if getattr(self, "bridge_check", None) is not None:
            self.bridge_check.setChecked(check.isChecked())   # el check de la barra queda igual al del diálogo
        self.shutdown_softly(keep_bridge=self.bridge_stays(check.isChecked()),
                             training=next((mode for mode, choice in choices if choice.isChecked()), "seguir"))

    def training_choices(self):
        """Qué se puede hacer con el entrenador al apagar: [(modo, texto)], vacío si no hay nada."""
        trainer = getattr(self, "trainer", None)
        if trainer is None:
            return []
        try:
            running, auto = trainer.corriendo(), trainer.estado_auto()
            preparing = bool(auto.get("actual"))
            return opciones_al_apagar(running or preparing, len(auto.get("cola") or []) + (1 if running and preparing else 0))
        except Exception:
            return []

    def active_work(self):
        """Lo que sigue solo después de apagar: entrenamiento en curso y personajes automáticos en preparación o en cola."""
        busy = []
        trainer = getattr(self, "trainer", None)
        if trainer is None:
            return busy
        try:
            if trainer.corriendo():
                busy.append("un entrenamiento en curso")
            auto = trainer.estado_auto()
            if auto.get("actual"):
                busy.append(f"un personaje preparándose ({auto['actual'].get('nombre') or auto['actual'].get('consulta')})")
            if auto.get("cola"):
                n = len(auto["cola"])
                busy.append(f"{n} personaje{'s' if n > 1 else ''} en cola")
        except Exception:
            pass
        return busy

    def pulse_tray(self):
        """El icono de la bandeja late suave (se apaga y se vuelve a encender) mientras el programa se cierra."""
        tray = self.tray
        if tray is None or not tray.isVisible():
            return
        base = tray.icon().pixmap(64, 64)
        if base.isNull():
            return
        frames = []
        steps = 16
        for i in range(steps):
            opacity = 0.30 + 0.70 * (0.5 + 0.5 * math.cos(2 * math.pi * i / steps))
            frame = QPixmap(base.size())
            frame.fill(Qt.GlobalColor.transparent)
            painter = QPainter(frame)
            painter.setOpacity(opacity)
            painter.drawPixmap(0, 0, base)
            painter.end()
            frames.append(QIcon(frame))
        index = [0]
        timer = QTimer(self)
        timer.setInterval(85)   # una vuelta completa cada ~1,4 s

        def tick():
            if not tray.isVisible():
                timer.stop()
                return
            index[0] = (index[0] + 1) % len(frames)
            tray.setIcon(frames[index[0]])

        timer.timeout.connect(tick)
        timer.start()
        self.tray_pulse = timer

    def shutdown_softly(self, keep_bridge, training="seguir"):
        """Cierra todos los procesos de la app en otro hilo mientras el botón pasa de verde a rojo.

        El entrenamiento en curso y la cola los sigue un proceso sin ventana (windows/relevo.py) que se cierra solo al
        terminar, según lo elegido en «training» (Entrenador.ceder). Con «todo» (también al instalar una versión, que
        reemplaza los archivos) el entrenamiento se corta y la cola queda guardada para cuando el programa vuelva a
        abrir. Se cierran ComfyUI (el propio y uno que haya quedado suelto), instalaciones en curso y cualquier otro proceso que haya abierto el programa. El puente móvil vive
        dentro de este proceso: se va con él salvo que keep_bridge pida dejarlo solo.
        """
        if getattr(self, "shutting_down", False):
            return   # ya se está apagando (p. ej. desde la barra y desde el celular a la vez)
        self.shutting_down = True
        pending = {"motor": True, "color": True}
        exited = [False]

        def leave():
            if not exited[0]:
                exited[0] = True
                self.motor_done = True
                self.exit_studio(keep_bridge=keep_bridge)

        def done(part):
            pending[part] = False
            if not any(pending.values()):
                leave()

        overlay = ShutdownOverlay(self) if self.isVisible() and not self.isMinimized() else None
        self.pulse_tray()

        def show_step(text):
            if overlay is not None:
                overlay.step(text)
            power = getattr(self, "power_button", None)
            if power is not None:
                power.setToolTip(text)
            if self.tray is not None and self.tray.isVisible():
                self.tray.setToolTip("Kizuna Image Forge · Apagando: " + text)
            for name, value in (("motor_title", "Apagando…"), ("motor_detail", text)):
                widget = getattr(self, name, None)
                if widget is not None:
                    widget.setText(value)

        self.shutdown_step.connect(show_step, Qt.ConnectionType.QueuedConnection)
        # Si algo se cuelga (un proceso que no responde), el programa se cierra igual; main() reintenta al salir.
        QTimer.singleShot(15_000, leave)

        def attempt(action):
            try:
                action()
            except Exception:
                pass  # se sigue con lo demás; main() reintenta ComfyUI al salir y avisa si falla

        def close_motor():
            trainer = getattr(self, "trainer", None)
            if trainer is not None:
                self.shutdown_step.emit("Revisando los entrenamientos…")

                def hand_over():
                    pending_work, pid = trainer.ceder(training)
                    if pending_work:
                        if pid:
                            PROTEGIDOS.add(pid)
                        self.keep_training = True   # main() abre el relevo cuando este proceso ya soltó todo
                attempt(hand_over)
            motor = getattr(self, "managed_motor", None)
            if motor is not None:
                self.shutdown_step.emit("Cerrando ComfyUI y liberando la VRAM…")
                attempt(motor.close)
                attempt(motor.stop_external)
            self.shutdown_step.emit("Cerrando los procesos de la app…")
            attempt(lambda: cerrar_descendientes(os.getpid()))
            self.shutdown_step.emit("Listo" + ("; queda el puente móvil" if keep_bridge else ""))
            self.motor_closed.emit()

        # Con la ventana a la vista, el «Listo» queda medio segundo antes de cerrarla.
        self.motor_closed.connect(lambda: QTimer.singleShot(600 if overlay is not None else 0, lambda: done("motor")),
                                  Qt.ConnectionType.QueuedConnection)
        power = getattr(self, "power_button", None)
        threading.Thread(target=close_motor, daemon=True).start()
        if power is not None:
            power.start_shutdown(lambda: done("color"))
        else:
            done("color")


class UpdateBanner(QFrame):
    """Franja arriba de las páginas: versión nueva disponible, descarga en curso o versión recién instalada."""
    PREF_SEEN = "actualizaciones/ultima_version_abierta"

    def __init__(self, updater, parent=None):
        super().__init__(parent)
        self.updater = updater
        self.setObjectName("updatebar")
        self.setStyleSheet(
            "QFrame#updatebar { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(139, 92, 246, 0.30),"
            " stop:1 rgba(236, 72, 153, 0.14)); border-bottom: 1px solid #3a3a55; }")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 9, 12, 9)
        layout.setSpacing(10)
        layout.addWidget(glyph("download", 16, "#c4b5fd"))
        texts = QVBoxLayout()
        texts.setSpacing(0)
        self.title = label("", None)
        self.title.setStyleSheet("font-weight: 700;")
        self.detail = label("", "muted")
        texts.addWidget(self.title)
        texts.addWidget(self.detail)
        layout.addLayout(texts, 1)
        self.install = button("Instalar ahora", "download", "accent")
        self.install.clicked.connect(lambda: updater.check(manual=True, install=True))
        notes = button("Novedades", "open", "ghost")
        notes.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(
            (updater.release or {}).get("page") or actualizador.RELEASES)))
        close = button("", "clear", "ghost", "Ocultar este aviso")
        close.clicked.connect(self.hide)
        for widget in (self.install, notes, close):
            layout.addWidget(widget)
        self.hide()
        updater.found.connect(self.show_found)
        updater.status.connect(self.show_status)
        updater.failed.connect(self.show_failed)
        updater.installing.connect(self.show_installing)
        updater.waiting.connect(self.show_waiting)
        updater.ready.connect(self.show_ready)

    def show_found(self, release, automatic):
        self.title.setText(f"Hay una versión nueva de Kizuna Image Forge: {release['version']}")
        self.detail.setText("Se descarga e instala sola; si estás generando, espera a que termine y avisa antes de actualizar." if automatic
                            else f"Tenés la {VERSION}. Si no tocás «Instalar ahora», se instala sola en "
                            f"{actualizador.INSTALL_ANYWAY_MS // 60_000} minutos y el programa se vuelve a abrir solo.")
        self.install.setVisible(not automatic and actualizador.frozen())
        self.show()

    def show_status(self, text):
        if self.isVisible() and self.updater.working:
            self.detail.setText(text)

    def show_failed(self, text):
        if self.isVisible():
            self.detail.setText(text)
            self.install.setVisible(actualizador.frozen() and bool(self.updater.release)
                                    and actualizador.newer(self.updater.release["version"]))

    def show_waiting(self, version):
        self.title.setText(f"Actualización a la {version} lista")
        self.detail.setText("Se está generando: el programa espera a que termine y recién ahí se actualiza. "
                            "No se pierde nada de lo que estás creando.")
        self.install.hide()
        self.show()

    def show_ready(self, version, seconds):
        self.title.setText(f"Terminó la generación: actualizando a la {version} en {seconds} segundos")
        self.detail.setText("El programa se cierra, se instala la versión nueva y se vuelve a abrir solo.")
        self.install.hide()
        self.show()

    def show_installing(self, version):
        self.title.setText(f"Instalando Kizuna Image Forge {version}")
        self.detail.setText("El programa se cierra y se vuelve a abrir solo en unos segundos.")
        self.install.hide()
        self.show()

    def check_just_updated(self, preferences):
        """Devuelve la versión anterior si esta es la primera vez que se abre la versión instalada."""
        before = preferences.value(self.PREF_SEEN, "", type=str)
        preferences.setValue(self.PREF_SEEN, VERSION)
        if not before or not actualizador.newer(VERSION, before):
            return ""
        self.title.setText(f"Kizuna Image Forge se actualizó a la {VERSION}")
        self.detail.setText(f"Venías de la {before}. Tus modelos, personajes, galería y ajustes siguen igual.")
        self.install.hide()
        self.show()
        return before


def build_sidebar(window, stack):
    sidebar = QWidget()
    sidebar.setObjectName("sidebar")
    sidebar.setFixedWidth(232)
    layout = QVBoxLayout(sidebar)
    layout.setContentsMargins(16, 22, 16, 16)
    layout.setSpacing(4)
    # «« / »»: achica la barra a íconos (o la vuelve a abrir); en ventanas angostas se achica sola.
    toggle = QPushButton("«")
    toggle.setObjectName("nav")
    toggle.setCursor(Qt.CursorShape.PointingHandCursor)
    toggle.setFixedHeight(28)
    toggle.setStyleSheet("font-size: 13pt; font-weight: 700;")
    # Apagar arriba, en la fila del «, como el ícono de encendido de la cabecera de la APK: siempre a la vista
    # y lejos de las páginas. Cierra el programa y ComfyUI; el puente queda salvo con el check del diálogo.
    power = PowerButton()   # redondo como el de la APK: verde con el motor encendido, azul con el motor apagado
    window.power_button = power
    power.clicked.connect(window.ask_shutdown)
    top = QBoxLayout(QBoxLayout.Direction.LeftToRight)
    top.setContentsMargins(0, 0, 0, 0)
    top.setSpacing(6)
    top.addWidget(toggle, 1)
    top.addWidget(power, 0, Qt.AlignmentFlag.AlignHCenter)
    layout.addLayout(top)
    # Check abajo del botón: si está marcado, Apagar cierra también el puente móvil. Es la misma preferencia
    # que el check del diálogo de Apagar, así que los dos quedan siempre iguales.
    preferences = window.context.preferences
    bridge_check = QCheckBox("Apagar también el puente móvil")
    bridge_check.setObjectName("puente_check")
    bridge_check.setCursor(Qt.CursorShape.PointingHandCursor)
    bridge_check.setStyleSheet("QCheckBox#puente_check { font-size: 8.5pt; color: #a1a1b5; spacing: 5px; }"
                               " QCheckBox#puente_check:checked { color: #fca5a5; }")
    bridge_check.setToolTip("Marcado: el botón de encendido cierra todo, también el puente móvil. Ya no vas a "
                            "poder conectarte desde el celular hasta que abras la app a mano en la PC."
                            + chr(10) + "Desmarcado: se cierra todo y queda solo el puente móvil activo.")
    bridge_check.setChecked(preferences.value("apagar/puente_tambien", False, type=bool))

    def remember_bridge(on):
        preferences.setValue("apagar/puente_tambien", on)
        preferences.sync()

    bridge_check.toggled.connect(remember_bridge)
    window.bridge_check = bridge_check
    layout.addWidget(bridge_check, 0, Qt.AlignmentFlag.AlignRight)
    if not window.background_enabled():
        bridge_check.hide()   # sin segundo plano, el puente se cierra siempre con el programa
    logo = QLabel()
    logo.setPixmap(avatar(76))
    layout.addWidget(logo, 0, Qt.AlignmentFlag.AlignHCenter)
    layout.addSpacing(6)
    brand = QWidget()
    marca = QHBoxLayout(brand)
    marca.setContentsMargins(0, 0, 0, 0)
    marca.setSpacing(6)
    marca.addStretch()
    marca.addWidget(label("Kizuna Image Forge", "brandside"), 0, Qt.AlignmentFlag.AlignBaseline)
    marca.addWidget(label(VERSION, "faint"), 0, Qt.AlignmentFlag.AlignBaseline)
    marca.addStretch()
    layout.addWidget(brand)
    layout.addSpacing(18)
    texts = []
    group = QButtonGroup(sidebar)
    group.setExclusive(True)
    buttons = {}
    for index, (key, text) in enumerate(NAV):
        nav = QPushButton(f"  {text}")
        nav.setObjectName("nav")
        nav.setCheckable(True)
        nav.setIcon(glyph_icon(ICONS[key], "#c4b5fd"))
        nav.setIconSize(QSize(18, 18))
        nav.setCursor(Qt.CursorShape.PointingHandCursor)
        nav.clicked.connect(lambda _=False, i=index: stack.setCurrentIndex(i))
        group.addButton(nav, index)
        layout.addWidget(nav)
        buttons[key] = nav
        texts.append((nav, text))
    stack.currentChanged.connect(lambda index: group.button(index).setChecked(True))
    buttons["crear"].setChecked(True)
    layout.addStretch()
    motor = QPushButton()
    motor.setObjectName("status")
    motor.setCursor(Qt.CursorShape.PointingHandCursor)
    motor_layout = QHBoxLayout(motor)
    motor_layout.setContentsMargins(12, 9, 12, 9)
    motor_layout.setSpacing(10)
    window.motor_dot = Dot(9)
    text = QVBoxLayout()
    text.setSpacing(0)
    window.motor_title = label("Motor", None)
    window.motor_title.setStyleSheet("font-weight: 650;")
    window.motor_detail = label("Consultando…", "faint")
    text.addWidget(window.motor_title)
    text.addWidget(window.motor_detail)
    motor_layout.addWidget(window.motor_dot)
    motor_layout.addLayout(text, 1)
    motor.setMinimumHeight(58)
    motor.clicked.connect(lambda: stack.setCurrentIndex(nav_index("motor")))
    layout.addWidget(motor)
    layout.addSpacing(6)
    phone = QPushButton()
    phone.setObjectName("status")
    phone.setCursor(Qt.CursorShape.PointingHandCursor)
    phone_layout = QHBoxLayout(phone)
    phone_layout.setContentsMargins(12, 9, 12, 9)
    phone_layout.setSpacing(10)
    window.phone_dot = Dot(9)
    phone_text = QVBoxLayout()
    phone_text.setSpacing(0)
    title = label("Celular", None)
    title.setStyleSheet("font-weight: 650;")
    window.phone_detail = label("Sin conectar", "faint")
    phone_text.addWidget(title)
    phone_text.addWidget(window.phone_detail)
    phone_layout.addWidget(window.phone_dot)
    phone_layout.addLayout(phone_text, 1)
    phone.setMinimumHeight(58)
    phone.clicked.connect(lambda: stack.setCurrentIndex(nav_index("ajustes")))
    layout.addWidget(phone)
    window.sidebar_mode = Barra(window, sidebar, toggle, texts,
                                [logo, brand, window.motor_title, window.motor_detail, title, window.phone_detail],
                                changed=lambda compact: (
                                    top.setDirection(QBoxLayout.Direction.TopToBottom if compact
                                                     else QBoxLayout.Direction.LeftToRight),
                                    bridge_check.setText("" if compact else "Apagar también el puente móvil"),
                                    layout.setAlignment(bridge_check, Qt.AlignmentFlag.AlignHCenter if compact
                                                        else Qt.AlignmentFlag.AlignRight)))
    return sidebar


def build_window(data_dir=None, pairing_key=None, port=8870):
    data_dir = Path(data_dir or user_data())
    data_dir.mkdir(parents=True, exist_ok=True)
    window = StudioWindow()
    window.setWindowTitle(f"Kizuna Image Forge {VERSION}")
    window.setWindowIcon(QIcon(str(ARTE / "icon.ico")))
    window.resize(1320, 840)
    window.setMinimumSize(760, 520)   # se puede achicar: la barra pasa a íconos y los paneles se apilan
    preferences = QSettings(str(data_dir / "preferencias.ini"), QSettings.Format.IniFormat, window)
    window.preferences = preferences
    disposicion.PREFERENCES = preferences
    disposicion.remember_window(window)
    set_animation_style(preferences.value("apariencia/animacion", "aurora", type=str))
    key = pairing_key or pairing_code(preferences)
    studio = Studio(key, port, window)
    engine = Engine(studio, preferences, data_dir / "comfyui.log")
    model_settings = ModelSettings(preferences)
    config = data_dir / "ajustes.json"
    main_path = engine.paths()[1]
    default_gallery = output_folder(main_path) if main_path else data_dir / "Imagenes"
    gallery = Gallery(load_folder(config, default_gallery))
    context = SimpleNamespace(studio=studio, engine=engine, preferences=preferences, model_settings=model_settings,
                              gallery=gallery, config=config, default_gallery=default_gallery, apk=bundled_apk(),
                              data_dir=data_dir, server=None)
    window.context = context
    connection = Connection(studio, preferences, lambda: context.server)
    context.connection = connection

    def output_root():
        folder = output_folder(engine.paths()[1])
        return folder.parent if folder else None

    def loras_folder():
        folder = models_folder(engine.paths()[1])
        return folder / "loras" if folder else None

    library = Library(data_dir, lambda: gallery.folder, thumbnail)
    library.carpeta_loras = loras_folder
    context.library = library

    def install_bundled_loras():
        """Setup completo: las LoRA que trae el instalador (fichas/loras) van a la carpeta de LoRAs del motor
        apenas existe (el motor se descarga después). Nunca pisa una que ya esté."""
        if not getattr(sys, "frozen", False):
            return True
        bundled = Path(sys.executable).resolve().parent / "fichas" / "loras"
        files = [path for path in bundled.glob("*.safetensors") if path.is_file()] if bundled.is_dir() else []
        if not files:
            return True
        try:
            target = loras_folder()
        except Exception:
            target = None
        if not target or not Path(target).parent.is_dir():
            return False
        try:
            Path(target).mkdir(exist_ok=True)
            for path in files:
                if not (Path(target) / path.name).exists():
                    shutil.copy2(path, Path(target) / path.name)
        except OSError:
            return False
        return True

    def retry_bundled_loras():
        if not install_bundled_loras():
            QTimer.singleShot(60_000, retry_bundled_loras)

    QTimer.singleShot(3_000, retry_bundled_loras)
    catalog = Catalog(preferences, data_dir, loras_folder, studio, library)
    scene = Scene(preferences)
    create = Create(studio, scene, catalog, model_settings, preferences, output_root, loras_folder)
    motor_page = MotorPage(studio, engine, model_settings)
    settings = SettingsPage(studio, engine, connection, gallery, config, data_dir)
    def fresh_value(key):
        # El puente llama desde otro hilo: se lee con un QSettings propio sobre el mismo archivo.
        return QSettings(preferences.fileName(), preferences.format()).value(key, "", type=str)

    trainer = Entrenador(lambda: (fresh_value("motor/python"), fresh_value("motor/main")), studio.busy, data_dir,
                         lambda: fresh_value("entrenar/carpeta"))
    window.trainer = trainer   # el botón de encendido le deja el entrenamiento al relevo
    trainer.vigilar_pedidos()

    def completar_colores():
        try:
            trainer.completar_colores(library)
        except Exception:  # noqa: BLE001 — sin colores del retrato quedan las fichas como están
            pass
        try:   # el diseño, el estilo y la paleta del anime de origen, una vez por ficha (puente/diseno_anime)
            from puente.diseno_anime import revisar_biblioteca
            revisar_biblioteca(library)
        except Exception:  # noqa: BLE001 — sin conexión queda para el próximo arranque
            pass
    colores_timer = threading.Timer(90, completar_colores)   # después del arranque: no compite con abrir el motor
    colores_timer.daemon = True
    colores_timer.start()
    train = TrainPage(studio, library, preferences, trainer)
    stack = disposicion.Paginas()
    for page in (create, catalog, scene, gallery, train, motor_page, settings):
        stack.addWidget(page)
    central = QWidget()
    layout = QHBoxLayout(central)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    layout.addWidget(build_sidebar(window, stack))
    content = QVBoxLayout()
    content.setContentsMargins(0, 0, 0, 0)
    content.setSpacing(0)
    layout.addLayout(content, 1)
    content.addWidget(stack, 1)
    window.setCentralWidget(central)
    window.stack = stack
    window.pages = SimpleNamespace(create=create, catalog=catalog, scene=scene, gallery=gallery, train=train,
                                   motor=motor_page, settings=settings)

    def use_prompts(positive, negative):
        create.set_prompts(positive, negative)
        stack.setCurrentWidget(create)

    def use_entry(entry):
        create.use_entry(entry)
        stack.setCurrentWidget(create)

    catalog.applied.connect(use_entry)
    def toggle_entry(entry):
        was_inside = any(item.get("id") == entry.get("id") for item in create.selected_characters)
        create.toggle_entry(entry)
        now_inside = any(item.get("id") == entry.get("id") for item in create.selected_characters)
        if now_inside and not was_inside:
            stack.setCurrentWidget(create)

    catalog.toggled.connect(toggle_entry)
    create.selection_changed.connect(catalog.mark_selected)
    catalog.mark_selected([entry.get("id") for entry in create.selected_characters])
    gallery.use_prompt.connect(use_prompts)

    def use_control(path):
        create.use_control_image(path)
        stack.setCurrentWidget(create)

    gallery.use_control.connect(use_control)
    desktop = Desktop(model_settings, loras_folder, preferences)
    desktop.settings_requested.connect(
        lambda model, values: model_settings.set(model, values) if values else model_settings.reset(model))
    desktop.refresh_addresses()
    desktop.connection = connection
    desktop.trainer = trainer
    threading.Thread(target=connection.funnel_info, daemon=True).start()
    context.desktop = desktop

    def closing():
        return bool(getattr(window, "exiting", False) or getattr(window, "shutting_down", False))

    def phone_motor(action, training="seguir"):
        if action == "iniciar" and engine.configured() and not closing():
            engine.start()
        elif action == "apagar_motor":
            if not closing():
                engine.stop()   # como «Apagar» en Motor y modelos: se cierra ComfyUI y el programa sigue abierto
        elif action in ("apagar", "apagar_todo"):
            # El botón de encendido de la APK es el mismo que el de la barra: cierra todos los procesos de la app y
            # libera la memoria, con la misma animación en la PC. «apagar_todo»: con «Apagar también el puente móvil»
            # marcado en el celular. La demora deja salir la respuesta al teléfono.
            QTimer.singleShot(400, lambda: window.shutdown_softly(
                keep_bridge=window.bridge_stays(action == "apagar_todo"), training=training))

    desktop.motor_requested.connect(phone_motor)
    create.open_motor.connect(lambda: stack.setCurrentWidget(motor_page))
    create.open_scene.connect(lambda: stack.setCurrentWidget(scene))
    def open_generated_in_gallery(path):
        gallery_dirty[0] = False
        gallery.reload()
        stack.setCurrentWidget(gallery)
        if path:
            gallery.select_path(path)

    create.open_gallery.connect(open_generated_in_gallery)
    create.start_motor.connect(lambda: closing() or engine.start())
    def motor_warning(text):
        # Mientras el programa se cierra (apagado, actualización o el instalador) el motor puede contestar
        # «se está cerrando»: no es un error para el usuario, así que no se muestra ningún cartel.
        # Solo con la ventana abierta por el usuario: en la bandeja ningún cartel la saca de ahí.
        if (not text or closing() or "se está cerrando" in text or stack.currentWidget() is not create
                or not window.isVisible() or window.isMinimized()):
            return
        QMessageBox.warning(window, "Motor ComfyUI", text)

    engine.message.connect(motor_warning)
    settings.hide_to_tray.connect(window.hide_to_tray)
    settings.background_changed.connect(window.bridge_check.setVisible)
    updater = Updater(preferences, lambda: studio.busy() or bool(studio.training()),
                      lambda: "ventana" if window.isVisible() and not window.isMinimized() else "bandeja",
                      lambda: window.exit_studio(keep_bridge=False, training="todo"), window)
    context.updater = updater
    settings.set_updater(updater)
    banner = UpdateBanner(updater)
    content.insertWidget(0, banner)
    window.update_banner = banner

    def notify(title, text, seconds=8):
        """Notificación de Windows (desde el icono de la bandeja)."""
        if window.tray is not None and window.tray.isVisible():
            window.tray.showMessage(title, text, QSystemTrayIcon.MessageIcon.Information, seconds * 1000)

    def update_found(release, automatic):
        notify(f"Nueva versión de Kizuna Image Forge: {release['version']}",
               "Se descarga e instala sola y el programa se vuelve a abrir." if automatic
               else "Tocá este aviso para verla e instalarla.", 10)

    def update_installing(version):
        notify("Actualizando Kizuna Image Forge",
               f"Se instala la versión {version} y el programa se vuelve a abrir solo.", 6)

    updater.found.connect(update_found)
    updater.installing.connect(update_installing)
    updater.waiting.connect(lambda version: notify(
        f"Actualización a la {version} lista",
        "Se instala cuando termine lo que se está generando; no se corta nada.", 8))
    updater.ready.connect(lambda version, seconds: notify(
        "Kizuna Image Forge se va a actualizar",
        f"Terminó la generación: se actualiza a la {version} en {seconds} segundos y se vuelve a abrir solo.", 8))
    settings.add_models(motor_page.models_card)
    create.open_model_settings.connect(lambda: (stack.setCurrentWidget(settings), settings.show_models_tab()))

    def open_wizard(step=None):
        if Wizard.abierto:
            return
        Wizard(window, context, step).exec()
        settings.refresh_values()

    def wizard_download_done(ok, error, paths):
        # Con el asistente cerrado, la descarga siguió sola: el motor ya quedó configurado y se enciende.
        if Wizard.abierto:
            return
        kind = asistente.descarga().tipo
        if ok and kind == "motor":
            notify("El motor quedó instalado", "ComfyUI y los modelos Anima están listos. Se enciende solo.")
            QTimer.singleShot(1500, lambda: context.engine.configured() and context.engine.start())
        elif ok:
            notify("Modelos instalados", "Los modelos Anima quedaron listos.")
            QTimer.singleShot(1500, lambda: studio.online and studio.load_catalog())
        else:
            notify("La descarga no terminó", f"{error} Abrí el asistente de configuración para reintentar.")

    def wizard_loras_done(done, errors):
        if not Wizard.abierto:
            notify("LoRA de los personajes", f"Se bajaron {done}." + (f" Fallaron {len(errors)}: abrí el asistente "
                                                                       "para ver cuáles." if errors else ""))

    asistente.descarga().terminado.connect(wizard_download_done)
    asistente.descarga_loras().terminado.connect(wizard_loras_done)

    settings.open_wizard.connect(open_wizard)
    window.open_wizard = open_wizard
    gallery_dirty = [True]
    studio.job_finished.connect(lambda job: gallery_dirty.__setitem__(0, True))
    library.listeners.append(lambda kind: kind == "galeria" and gallery_dirty.__setitem__(0, True))

    def page_changed(index):
        if stack.widget(index) is gallery and gallery_dirty[0]:
            gallery_dirty[0] = False
            gallery.reload()

    stack.currentChanged.connect(page_changed)
    stack.currentChanged.connect(lambda index: fade_in(stack.widget(index)))
    auto_started = [False]

    def motor_changed(motor):
        state, title, detail = MOTOR_TEXT.get(motor, MOTOR_TEXT["desconocido"])
        window.motor_dot.set_state(state)
        window.power_button.set_running(state == "ok", failed=motor == "fallo")
        if getattr(window, "shutting_down", False):
            return   # el texto lo lleva el apagado, paso por paso
        window.motor_title.setText(f"Motor · {title}")
        window.motor_detail.setText("ComfyUI en el puerto 8188" if state == "ok" else
                                    "Tocá para configurar" if motor in ("apagado", "fallo") else detail[:34])
        # El arranque automático es solo para la primera lectura al abrir el programa. Antes miraba el primer
        # «apagado» que apareciera: si el motor ya estaba encendido al abrir, ese «apagado» llegaba recién al
        # cerrar, el programa intentaba encenderlo de nuevo y el motor contestaba «se está cerrando» con un cartel.
        if motor == "desconocido":
            return   # el puente todavía no contestó: no cuenta como primera lectura
        first = not auto_started[0]
        auto_started[0] = True
        if (first and motor == "apagado" and not closing() and engine.arranca_solo() and engine.configured()):
            engine.start(remember=False)

    def training_state(state):
        training = studio.training()
        if training:
            window.motor_dot.set_state("warn")
            window.motor_title.setText("Motor · Entrenando LoRA")
            window.motor_detail.setText(training[:34])
        elif window.motor_title.text() == "Motor · Entrenando LoRA":
            motor_changed(studio.motor)

    def phone_state(state):
        phones = connection.connected()
        window.phone_dot.set_state("ok" if phones else "off")
        window.phone_detail.setText(f"Conectado · {phones[0]['ip']}" if phones else f"Código {studio.key}")

    studio.motor_changed.connect(motor_changed)
    studio.state_changed.connect(phone_state)
    studio.state_changed.connect(training_state)
    connection.code_changed.connect(lambda code: phone_state(studio.state))
    motor_changed("desconocido")

    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = QSystemTrayIcon(window.windowIcon(), window)
        window.tray = tray
        tray.setToolTip(f"Kizuna Image Forge {VERSION}")
        menu = QMenu(window)
        menu.addAction("Abrir Kizuna Image Forge", window.restore)
        menu.addAction("Crear", lambda: (stack.setCurrentWidget(create), window.restore()))
        menu.addAction("Galería", lambda: (stack.setCurrentWidget(gallery), window.restore()))
        menu.addAction("Instructivo", lambda: ayuda.abrir())
        menu.addSeparator()
        menu.addAction("Salir", window.exit_studio)
        tray.setContextMenu(menu)
        tray.show()
        tray.activated.connect(lambda reason: window.restore() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        tray.messageClicked.connect(window.restore)
    # Limpieza inteligente: una vez por semana analiza cachés y restos; si hay más de 500 MB seguros, avisa.
    def cleanup_found(amount):
        notify(f"Podés liberar {limpieza.texto_mb(amount)} de espacio",
               "Hay cachés y restos que sobran. Mirá Ajustes › Limpieza para elegir qué borrar.")
        settings.cleanup_status.setText(settings.cleanup_status.text() + " (revisión semanal)")
    settings.cleanup_suggested.connect(cleanup_found)
    settings.cleanup_cleaned.connect(lambda text: notify("Limpieza automática", text))
    desktop.cleanup_settings_changed.connect(settings.load_cleanup_settings)
    # El servicio de limpieza (PC y celular) sabe si la GPU trabaja (no comprime modelos que el motor puede estar
    # leyendo) y qué datasets usa el entrenador (no los ofrece).
    limpieza.SERVICIO.ocupado = lambda: studio.busy() or bool(studio.training()) or trainer.corriendo()
    limpieza.SERVICIO.en_uso = trainer.en_uso

    def low_space(event):
        alert = limpieza.SERVICIO.estado()["alerta"]
        today = time.strftime("%Y-%m-%d")
        if event == "analizado" and alert and preferences.value("limpieza/alerta_dia", "", type=str) != today:
            preferences.setValue("limpieza/alerta_dia", today)
            notify("Queda poco espacio en el disco", alert + " Mirá Ajustes › Limpieza.")
    settings.cleanup_event.connect(low_space)
    cleanup_timer = QTimer(window)
    cleanup_timer.setInterval(6 * 3600 * 1000)
    cleanup_timer.timeout.connect(lambda: settings.analyze_cleanup(True))
    cleanup_timer.start()
    QTimer.singleShot(5 * 60 * 1000, lambda: settings.analyze_cleanup(True))
    previous = banner.check_just_updated(preferences)
    if previous:
        QTimer.singleShot(4000, lambda: notify(f"Kizuna Image Forge se actualizó a la {VERSION}",
                                               f"Venías de la {previous}. Todo lo tuyo sigue igual."))
    studio.start()
    return window


INSTANCE = "AnimeStudioNuevo-instancia"
BRIDGE_PORT = 8870


def port_free(port=BRIDGE_PORT):
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        probe.bind(("0.0.0.0", port))
        return True
    except OSError:
        return False
    finally:
        probe.close()


def wait_port_free(seconds, port=BRIDGE_PORT):
    end = time.monotonic() + seconds
    while not port_free(port):
        if time.monotonic() > end:
            return False
        time.sleep(0.25)
    return True


def release_bridge_only(key, port=BRIDGE_PORT):
    """Si quedó el puente solo (de un Salir anterior), le pide que se cierre para usar el puerto."""
    if port_free(port):
        return
    import urllib.request
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/puente/cerrar", data=b"", method="POST",
                                     headers={"X-Studio-Key": key})
    try:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=3).read()
    except (OSError, ValueError):
        return
    wait_port_free(10, port)


def bridge_state(key, port=BRIDGE_PORT):
    """/api/estado del puente que atiende en esta PC, o {} si no hay ninguno (o no contesta)."""
    import urllib.request
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/estado", headers={"X-Studio-Key": key})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=5) as reply:
            state = json.loads(reply.read() or b"{}")
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def working(state):
    from windows.api import BUSY
    work = state.get("trabajo")
    return (isinstance(work, dict) and work.get("estado") in BUSY) or bool(state.get("entrenando"))


def take_over_boot_bridge(key, port=BRIDGE_PORT, pause=5, limit=3600):
    """Al iniciar sesión: el puente que arrancó con la PC no puede abrir ventanas, así que le deja el lugar a este.
    Si está generando para el celular, espera a que termine. Devuelve si tenía el motor encendido."""
    end = time.monotonic() + limit
    while True:
        state = bridge_state(key, port)
        if not state.get("sin_sesion"):
            return False
        if not working(state) or time.monotonic() > end:
            release_bridge_only(key, port)
            return bool(state.get("motor"))
        time.sleep(pause)


def launch_self(*args):
    """Arranca otra copia de este programa, desacoplada de este proceso y sin consola."""
    if getattr(sys, "frozen", False):
        command, folder = [sys.executable, *args], None
    else:
        python = Path(sys.executable)
        quiet = python.with_name("pythonw.exe")
        command, folder = [str(quiet if quiet.is_file() else python), "-m", "windows", *args], str(ROOT)
    flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
             if os.name == "nt" else 0)
    def launch(extra=0):
        try:
            subprocess.Popen(command, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, close_fds=True, creationflags=flags | extra)
            return True
        except OSError:
            return False

    # Abierto por una tarea programada, este proceso está en el grupo (job) de la tarea y Windows mata todo el grupo
    # cuando la tarea termina: el programa abierto desde el celular moriría al cerrarse el puente que lo abrió. La copia
    # sale del grupo (CREATE_BREAKAWAY_FROM_JOB) y, si el grupo no lo permite, la crea WMI.
    if os.name != "nt" or launch(0x01000000):
        return os.name == "nt" or launch()
    if getattr(sys, "frozen", False) and actualizador._launch_with_wmi(
            subprocess.list2cmdline(command), Path(sys.executable).parent, hidden=False):
        return True
    return launch()


def launch_bridge_only(funnel=""):
    """Modo puente: sin ventana ni icono; el celular puede volver a abrir el programa desde ahí."""
    launch_self("--solo-puente", *(["--funnel", funnel] if funnel else []))


class BridgeOnly:
    """Lo que el puente le pide al escritorio cuando el programa de PC está cerrado."""

    def __init__(self, preferences, motor, funnel):
        self.version = VERSION
        self.bridge_only = True
        self.sin_sesion = sin_sesion()   # arrancó con la PC, en la pantalla de inicio de sesión
        self.opening = 0.0
        self.preferences = preferences
        self.settings = ModelSettings(preferences)
        self.motor = motor
        self.funnel = funnel
        self.conector = Conector(user_data() / "funnel")
        self.lock = threading.Lock()   # QSettings no es seguro entre hilos del puente
        self.stop = threading.Event()
        self._addresses, self._addresses_at = [], None
        self.addresses()

    def paths(self):
        with self.lock:
            return (self.preferences.value("motor/python", "", type=str),
                    self.preferences.value("motor/main", "", type=str))

    def model_settings(self, model):
        with self.lock:
            return self.settings.get(model)

    def save_model_settings(self, model, values):
        with self.lock:
            if values:
                self.settings.set(model, values)
            else:
                self.settings.reset(model)
            return self.settings.get(model)

    def civitai_key(self):
        with self.lock:
            return self.preferences.value("civitai/clave", "", type=str).strip()

    def loras_folder(self):
        folder = models_folder(self.paths()[1])
        return folder / "loras" if folder else None

    def motor_request(self, action, training="seguir"):
        if action in ("apagar", "apagar_todo", "apagar_motor"):
            # Mismo apagado que el botón de la barra: con el programa de PC ya cerrado solo puede quedar ComfyUI
            # (propio o suelto); el entrenador que quedó solo termina y se cierra, y el puente sigue para volver a encender desde el celular.
            for action_ in (self.motor.stop, self.motor.stop_external,
                            lambda: cerrar_descendientes(os.getpid(), ("explorer.exe", "kizunaimageforge.exe"))):
                try:
                    action_()
                except Exception:
                    pass
            if action == "apagar_todo":
                threading.Timer(0.4, self.stop.set).start()   # después de contestarle al teléfono
            return
        # Encender desde el celular vuelve a abrir el programa de PC (en la bandeja), que inicia ComfyUI.
        self.open_desktop(start_motor=True)

    def open_desktop(self, start_motor=False):
        """El programa de PC al abrirse le pide a este puente que le deje el puerto."""
        if self.sin_sesion:
            # Sin nadie en Windows, el programa se abriría donde no se ve: el motor lo enciende el propio puente.
            if start_motor:
                threading.Thread(target=self.start_engine, daemon=True).start()
            return
        if time.monotonic() - self.opening < 30:
            return
        self.opening = time.monotonic()
        launch_self("--bandeja", "--motor" if start_motor else "--sin-motor")

    def start_engine(self):
        self.motor.start(*self.paths())   # si falla, queda en errores.log

    def addresses(self):
        # Arrancado con Windows, el Wi‑Fi puede no estar conectado todavía: se vuelven a leer cada minuto.
        if self._addresses_at is None or time.monotonic() - self._addresses_at > 60:
            self._addresses_at = time.monotonic()
            try:
                from windows.red import local_addresses
                self._addresses = [dict(ip=ip, nombre=name, tipo=kind) for ip, name, kind in local_addresses()
                                   if kind != "virtual"]
            except Exception:
                pass
        return self._addresses

    def remote_url(self):
        return self.conector.url or self.funnel

    def internet(self):
        return self.conector.estado

    def buscar_funnel(self):
        """El puente que arranca con Windows no recibe la dirección de Funnel: la app no la aprendía y fuera de casa
        no conectaba (22-12-2026). Tailscale puede tardar en conectarse después de prender la PC; después se revisa
        cada tanto por si se activa o se apaga."""
        from windows.ajustes import Connection
        espera = 5
        while not self.stop.wait(espera):
            try:
                self.funnel = Connection.funnel_publica()
            except Exception:  # noqa: BLE001 — sin Tailscale el puente sigue por el Wi‑Fi
                pass
            espera = 600 if self.funnel else min(300, espera * 2)

    def close_bridge(self):
        self.stop.set()


def bridge_only(funnel="", port=BRIDGE_PORT, at_logon=False, at_boot=False):
    """Modo --solo-puente: el celular sigue conectado aunque el programa de PC esté cerrado. at_logon: lo arrancó
    Windows; si también arranca el programa, le deja el puerto y solo entra si el programa no lo tomó. at_boot: arrancó
    con la PC, sin sesión iniciada; al iniciar sesión, el de at_logon lo releva."""
    record_errors()
    antes_de_abrir(user_data())      # archivos que un corte de luz dejó dañados, antes de leerlos
    QCoreApplication(sys.argv[:1])   # para los complementos de imagen de Qt (miniaturas)
    motor_on = False
    if at_boot and con_nombre("explorer.exe"):
        time.sleep(45)               # alguien ya inició sesión: le toca al puente de su sesión
    if at_logon:
        from windows.ajustes import start_with_windows
        if start_with_windows():
            time.sleep(60)
        if not port_free(port):
            stored = QSettings(str(user_data() / "preferencias.ini"), QSettings.Format.IniFormat)
            motor_on = take_over_boot_bridge(pairing_code(stored), port)
    if not wait_port_free(15, port):
        return 0                     # ya hay un puente (o el programa) atendiendo
    data_dir = user_data()
    data_dir.mkdir(parents=True, exist_ok=True)
    preferences = QSettings(str(data_dir / "preferencias.ini"), QSettings.Format.IniFormat)
    key = pairing_code(preferences)
    engine = Comfy()
    motor = ManagedMotor(engine, data_dir / "comfyui.log", brand=(ARTE / "icon.ico", VERSION))
    desktop = BridgeOnly(preferences, motor, funnel)
    threading.Thread(target=desktop.buscar_funnel, daemon=True).start()
    main_path = desktop.paths()[1]
    gallery_folder = load_folder(data_dir / "ajustes.json",
                                 output_folder(main_path) if main_path else data_dir / "Imagenes")
    library = Library(data_dir, lambda: gallery_folder, thumbnail)
    library.carpeta_loras = desktop.loras_folder
    try:
        with bridge(port=port, pairing_key=key, engine=engine, motor=motor, apk=bundled_apk, library=library,
                    desktop=desktop, log=data_dir / "puente.log") as server:
            server.reparador.conector = desktop.conector
            guardian.iniciar(data_dir, solo_puente=True)   # si el puente se cae solo, lo vuelve a abrir
            if preferences.value(FUNNEL_PROPIO, False, type=bool):
                desktop.conector.iniciar()
            if motor_on:
                desktop.open_desktop(start_motor=True)   # el celular lo tenía encendido: sigue, ahora con el programa
            desktop.stop.wait()
            guardian.cierre_limpio(data_dir, solo_puente=True)
            time.sleep(0.3)          # deja salir la respuesta al programa que pidió el cierre
    except OSError:
        return 1
    finally:
        desktop.conector.detener()
        try:
            motor.close()
        except EngineError:
            pass
    return 0


def record_errors():
    """Sin consola (versión instalada) los errores no se ven: quedan en errores.log."""
    folder = user_data()
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / "errores.log"

    def hook(kind, value, trace):
        import traceback
        from datetime import datetime
        from puente import reparar
        calladas = reparar.REPETIDOS.anotar(reparar.clave_de(value))
        try:
            if calladas is not None:   # el mismo error en cadena no llena el registro
                with log.open("a", encoding="utf-8") as file:
                    file.write(f"\n{datetime.now():%Y-%m-%d %H:%M:%S} {VERSION}"
                               + (f" (se repitió {calladas} veces más)" if calladas else "") + "\n")
                    traceback.print_exception(kind, value, trace, file=file)
        except OSError:
            pass
        if not issubclass(kind, KeyboardInterrupt):
            reparar.avisar(f"error de {kind.__name__} en el programa")
        sys.__excepthook__(kind, value, trace)

    sys.excepthook = hook
    threading.excepthook = lambda args: hook(args.exc_type, args.exc_value, args.exc_traceback)
    try:
        import faulthandler
        grave = folder / "errores-graves.log"
        if grave.is_file() and grave.stat().st_size > 500_000:
            grave.replace(grave.with_suffix(".anterior.log"))
        record_errors.fault_file = grave.open("a", encoding="utf-8")
        # Cada arranque deja su encabezado: sin hora ni versión no se sabía de cuándo era cada cuelgue. En Windows
        # faulthandler también anota excepciones que el controlador de la GPU o Qt atrapan solas; si el programa
        # siguió andando, la próxima línea de arranque llega sin un cierre en el medio.
        record_errors.fault_file.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} · versión {VERSION} · "
                                       f"pid {os.getpid()} ===\n")
        record_errors.fault_file.flush()
        faulthandler.enable(record_errors.fault_file)
    except (OSError, RuntimeError):
        pass


def already_running(show):
    """Si ya hay una copia abierta, le pide que muestre su ventana (salvo al arrancar con Windows)."""
    from PySide6.QtNetwork import QLocalSocket
    socket = QLocalSocket()
    socket.connectToServer(INSTANCE)
    if not socket.waitForConnected(500):
        return False
    socket.write(b"mostrar" if show else b"nada")
    socket.flush()
    socket.waitForBytesWritten(500)
    socket.disconnectFromServer()
    return True


def listen_for_copies(window):
    from PySide6.QtNetwork import QLocalServer
    server = QLocalServer(window)
    # El programa corre como administrador: sin esto, compilar.py (sin elevar) no puede mandar el aviso de release.
    server.setSocketOptions(QLocalServer.SocketOption.WorldAccessOption)
    QLocalServer.removeServer(INSTANCE)   # restos de una copia que se cerró mal

    def incoming():
        while server.hasPendingConnections():
            socket = server.nextPendingConnection()

            def read(socket=socket):
                message = bytes(socket.readAll())
                if message.startswith(b"mostrar"):
                    window.restore()
                elif message.startswith(actualizador.SIGNAL_CHECK):
                    # compilar.py acaba de publicar: GitHub puede tardar en servir la release nueva, así que
                    # se revisa dos veces (el aviso sale una sola vez por versión).
                    for delay in (5_000, 60_000):
                        QTimer.singleShot(delay, lambda: window.context.updater.check(manual=False))
                elif message.startswith(actualizador.SIGNAL_LOCAL):
                    # «compilar.py instalar»: la compilación local de actualizaciones/locales, sin UAC
                    QTimer.singleShot(1_000, window.context.updater.install_local)
                socket.deleteLater()

            socket.readyRead.connect(read)

    server.newConnection.connect(incoming)
    server.listen(INSTANCE)
    return server


def main(start_in_tray=False, show_credentials=False, start_motor=False, without_motor=False):
    record_errors()
    app = QApplication(sys.argv[:1])
    if already_running(show=not start_in_tray):
        return 0
    app.setApplicationName("Kizuna Image Forge")
    app.setApplicationVersion(VERSION)
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)
    antes_de_abrir(user_data())   # archivos que un corte de luz dejó dañados, antes de leerlos
    relevo.recuperar()   # si el entrenador quedó solo, devuelve la cola antes de que el programa la lea
    try:
        window = build_window()
    except Exception as error:  # noqa: BLE001 — se aparta lo que pudo causarlo y se prueba una vez más
        sys.excepthook(type(error), error, error.__traceback__)
        if arranque_fallido(user_data()) < 2:
            launch_self(*(["--bandeja"] if start_in_tray else []))
        else:
            launch_bridge_only("")   # el programa no abre, pero el celular sigue conectado
            if not start_in_tray:
                QMessageBox.critical(None, "Kizuna Image Forge no pudo abrir",
                                     "Se intentó reparar y volvió a fallar. El puente del celular queda andando y el error está "
                                     f"en errores.log.\n\n{error}")
        return 1
    window.instance_server = listen_for_copies(window)
    guardian.recortar_log(user_data())
    guardian.iniciar(user_data())   # si el programa se cae solo, lo vuelve a abrir
    # Inicio con Windows: el puente con «Servicios en segundo plano» y el programa solo si se marca. La tarea del
    # 18-12-2026 había desaparecido sin saberse por qué: si falta alguna, se vuelve a crear.
    if getattr(sys, "frozen", False) and not rutas.portable():
        try:
            from windows.ajustes import ensure_start_with_windows
            ensure_start_with_windows(QSettings(str(user_data() / "preferencias.ini"), QSettings.Format.IniFormat))
        except Exception:
            pass
    context = window.context
    context.engine.esta_vez_no = without_motor
    release_bridge_only(context.studio.key)
    wait_port_free(5)
    engine = Comfy()
    motor = ManagedMotor(engine, context.data_dir / "comfyui.log", brand=(ARTE / "icon.ico", VERSION))
    window.managed_motor = motor
    try:
        with bridge(pairing_key=context.studio.key, engine=engine, motor=motor, apk=bundled_apk,
                    library=context.library, desktop=context.desktop,
                    log=user_data() / "puente.log") as server:
            context.server = server
            server.reparador.conector = context.connection.conector
            context.connection.iniciar_conector()   # la conexión por internet propia, con el puente ya atendiendo
            if os.name == "nt":   # el OCR japonés para las hojas oficiales: se instala solo (corre como admin)
                from puente.hoja_personaje import asegurar_ocr_japones
                threading.Thread(target=asegurar_ocr_japones, args=(user_data() / "ocr-japones.log",),
                                 daemon=True, name="ocr-japones").start()
            wizard_done = context.preferences.value("asistente/completado", False, type=bool)
            hidden = context.preferences.value("bandeja/iniciar_oculto", False, type=bool) and wizard_done
            # Sin configurar todavía (PC nueva), se abre la ventana con el asistente aunque pidan la bandeja.
            if (start_in_tray or hidden) and wizard_done and window.tray is not None and window.background_enabled()                     and QSystemTrayIcon.isSystemTrayAvailable():
                window.hide_to_tray()
            else:
                window.show()
                if not wizard_done:
                    QTimer.singleShot(350, window.open_wizard)
                elif context.connection.guiar:
                    # Se marcó en el instalador: el asistente se abre en la conexión por internet.
                    QTimer.singleShot(350, lambda: window.open_wizard(asistente.RED))
            if start_motor:
                QTimer.singleShot(600, lambda: context.engine.configured() and context.engine.start())
            if show_credentials:
                print(context.studio.key, flush=True)
            result = app.exec()
            guardian.cierre_limpio(user_data())
            for prefs in (getattr(window, "preferences", None), disposicion.PREFERENCES):
                if prefs is not None:
                    prefs.sync()   # la salida es dura (os._exit): las preferencias se guardan antes
    except OSError as error:
        QMessageBox.critical(window, "No se pudo iniciar el puente",
                             f"El puerto 8870 está ocupado. ¿Hay otra copia de Kizuna Image Forge abierta?\n\n{error}")
        return 1
    try:
        motor.close()
    except EngineError as error:
        # Sin cartel: el programa ya se cerró (y pudo estar en la bandeja). Queda anotado en errores.log.
        try:
            from datetime import datetime
            with (user_data() / "errores.log").open("a", encoding="utf-8") as file:
                file.write(f"\n{datetime.now():%Y-%m-%d %H:%M:%S} {VERSION}\nNo se pudo apagar el motor: {error}\n")
        except OSError:
            pass
        return 1
    finally:
        context.connection.conector.detener()   # antes de abrir el puente solo, que usa la misma sesión
        if getattr(window, "keep_training", False):
            relevo.soltar()
            launch_self("--entrenador")
        if getattr(window, "keep_bridge", False):
            launch_bridge_only(getattr(context.connection, "funnel_url", ""))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bandeja", action="store_true")
    parser.add_argument("--solo-puente", action="store_true")
    parser.add_argument("--entrenador", action="store_true")   # sigue entrenando con el programa cerrado
    parser.add_argument("--inicio", action="store_true")
    parser.add_argument("--encendido", action="store_true")   # arrancó con la PC, sin iniciar sesión
    parser.add_argument("--funnel", default="")
    parser.add_argument("--motor", action="store_true")
    # «Solo el programa» desde el celular: manda sobre «Iniciar ComfyUI al abrir», sin desmarcarla
    parser.add_argument("--sin-motor", action="store_true")
    parser.add_argument("--actualizar", action="store_true")
    parser.add_argument("--registrar-actualizador", action="store_true")
    parser.add_argument("--segundo-plano", choices=("si", "no"))   # lo elegido en el instalador
    parser.add_argument("--funnel-propio", choices=("si",))        # ídem: se termina de configurar en el asistente
    args = parser.parse_args()
    if args.registrar_actualizador:
        if rutas.portable():   # portable: nada de tareas programadas; se actualiza con el programa abierto
            raise SystemExit(0)
        ok = actualizador.register_task()
        record_errors()
        try:  # pasa el inicio con Windows de la tarea con el nombre viejo a la nueva, y la vuelve a crear si falta
            from windows.ajustes import ensure_start_with_windows, start_with_windows
            start_with_windows()
            user_data().mkdir(parents=True, exist_ok=True)
            preferences = QSettings(str(user_data() / "preferencias.ini"), QSettings.Format.IniFormat)
            if args.funnel_propio:
                if not preferences.value(FUNNEL_PROPIO, False, type=bool):
                    preferences.setValue("funnel/configurar", True)
                preferences.setValue(FUNNEL_PROPIO, True)
                preferences.sync()
            if args.segundo_plano:
                preferences.setValue("segundo_plano/activo", args.segundo_plano == "si")
                preferences.sync()
            if not ensure_start_with_windows(preferences):
                raise OSError("no se pudo crear la tarea de inicio del puente móvil")
        except Exception:
            ok = False   # el programa lo reintenta cada vez que se abre
            sys.excepthook(*sys.exc_info())
        raise SystemExit(0 if ok else 1)
    if args.actualizar:
        record_errors()
        QCoreApplication(sys.argv[:1])

        def program_running():
            from PySide6.QtNetwork import QLocalSocket
            probe = QLocalSocket()
            probe.connectToServer(INSTANCE)
            running = probe.waitForConnected(500)
            if running:
                probe.write(b"nada")
                probe.flush()
                probe.waitForBytesWritten(500)
                probe.disconnectFromServer()
            return running

        def bridge_busy():
            """El puente solo (sin ventana) también genera para el celular: no se lo corta a mitad de una imagen."""
            code = QSettings(str(user_data() / "preferencias.ini"), QSettings.Format.IniFormat).value(
                "movil/codigo", "", type=str)
            return working(bridge_state(code))

        raise SystemExit(actualizador.headless(lambda: program_running() or bool(relevo_activo()), lambda: not port_free(), bridge_busy))
    if args.entrenador:
        record_errors()
        QCoreApplication(sys.argv[:1])   # miniaturas y retratos
        raise SystemExit(relevo.correr(user_data(), thumbnail))
    if args.solo_puente:
        raise SystemExit(bridge_only(args.funnel, at_logon=args.inicio, at_boot=args.encendido))
    code = main(start_in_tray=args.bandeja, start_motor=args.motor, without_motor=args.sin_motor)
    # Salida dura: ningún hilo, descarga o servidor que haya quedado suelto retiene memoria del programa.
    # El puente móvil, si se pidió dejarlo, ya corre aparte como un proceso chico (--solo-puente).
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    salida = code if isinstance(code, int) else 0
    if os.name == "nt":
        # TerminateProcess y no os._exit: os._exit descarga las DLL de Qt mientras los hilos del puente siguen
        # vivos, y cada cierre (sobre todo al instalar una versión) terminaba con un access violation en esta
        # línea (errores-graves.log, 1.6.150-161). TerminateProcess termina el proceso sin descargar nada.
        try:
            import ctypes
            kernel = ctypes.windll.kernel32
            kernel.GetCurrentProcess.restype = ctypes.c_void_p   # sin esto el manejador se corta a 32 bits y falla
            kernel.TerminateProcess.argtypes = (ctypes.c_void_p, ctypes.c_uint)
            kernel.TerminateProcess(kernel.GetCurrentProcess(), salida)
        except Exception:
            pass
    os._exit(salida)
