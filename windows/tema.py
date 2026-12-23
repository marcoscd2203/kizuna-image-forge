"""Paleta y estilos de Kizuna Image Forge, tomados del arte de la APK 1.35."""
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

ARTE = Path(__file__).resolve().with_name("arte")
CHECK = (ARTE / "check.png").as_posix()
ARROW = (ARTE / "flecha.png").as_posix()
ARROW_ON = (ARTE / "flecha-activa.png").as_posix()
ARROW_OFF = (ARTE / "flecha-inactiva.png").as_posix()

BG = "#0b0b12"
SIDEBAR = "#0f0f18"
CARD = "#15151f"
CARD_2 = "#1c1c29"
FIELD = "#10101a"
BORDER = "#25253a"
BORDER_HOVER = "#3a3a55"
TEXT = "#f0f0f7"
MUTED = "#9a9ab3"
FAINT = "#62627a"
ACCENT = "#8b5cf6"
ACCENT_HOVER = "#a78bfa"
ACCENT_2 = "#ec4899"
CYAN = "#38bdf8"
OK = "#34d399"
WARN = "#fbbf24"
ERROR = "#f87171"
ICON_FONT = "Segoe Fluent Icons"
ICON_FALLBACK = "Segoe MDL2 Assets"

QSS = f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QDialog, QWidget#page {{ background: {BG}; }}
QWidget#sidebar {{ background: {SIDEBAR}; border-right: 1px solid {BORDER}; }}
QToolTip {{ background: {CARD_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 5px 8px; border-radius: 6px; }}

QLabel {{ background: transparent; }}
QLabel#h1 {{ font-size: 18pt; font-weight: 700; }}
QLabel#h2 {{ font-size: 11.5pt; font-weight: 650; }}
QLabel#brand {{ font-size: 14pt; font-weight: 700; }}
QLabel#brandside {{ font-size: 12pt; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#faint {{ color: {FAINT}; font-size: 9pt; }}
QLabel#caps {{ color: {MUTED}; font-size: 8.5pt; font-weight: 650; letter-spacing: 1px; }}
QLabel#badge {{ background: rgba(139, 92, 246, 0.18); color: #d8ccff; border: 1px solid rgba(139, 92, 246, 0.45);
                border-radius: 9px; padding: 2px 9px; font-size: 8.5pt; font-weight: 600; }}
QLabel#badgeCyan {{ background: rgba(56, 189, 248, 0.12); color: #bae6fd; border: 1px solid rgba(56, 189, 248, 0.4);
                    border-radius: 9px; padding: 2px 9px; font-size: 8.5pt; font-weight: 600; }}
QLabel#error {{ color: {ERROR}; }}
QLabel#ok {{ color: {OK}; }}
QLabel#warning {{ background: rgba(227, 179, 65, 0.12); border: 1px solid rgba(227, 179, 65, 0.45); border-radius: 10px;
                 padding: 8px 12px; color: #f2d48a; }}
QLabel#code {{ font-family: "Cascadia Mono", Consolas; font-size: 15pt; font-weight: 600; color: white;
               background: {FIELD}; border: 1px solid {BORDER}; border-radius: 10px; padding: 8px 14px; }}
QLabel#hint {{ background: {CARD_2}; border-radius: 10px; padding: 9px 12px; color: {MUTED}; }}
QLabel#empty {{ color: {MUTED}; font-size: 11pt; }}

QFrame#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 16px; }}
QFrame#canvas {{ background: qradialgradient(cx:0.5, cy:0.42, radius:0.8, fx:0.5, fy:0.42,
                 stop:0 #1a1630, stop:1 {FIELD}); border: 1px solid {BORDER}; border-radius: 18px; }}
QFrame#divider {{ background: {BORDER}; max-height: 1px; min-height: 1px; border: none; }}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {FIELD}; border: 1px solid {BORDER}; border-radius: 10px; padding: 6px 10px;
    selection-background-color: {ACCENT}; }}
QPlainTextEdit, QTextEdit {{ padding: 6px 8px; }}
QLineEdit:hover, QPlainTextEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: {BORDER_HOVER}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QComboBox:focus {{ border-color: {ACCENT}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{ color: {FAINT}; }}
QComboBox {{ padding-right: 30px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; border: none;
    border-left: 1px solid {BORDER}; width: 26px; }}
QComboBox::drop-down:hover {{ background: rgba(139, 92, 246, 0.18); border-top-right-radius: 10px;
    border-bottom-right-radius: 10px; }}
QComboBox::down-arrow {{ image: url({ARROW}); width: 12px; height: 8px; }}
QComboBox::down-arrow:hover, QComboBox::down-arrow:on {{ image: url({ARROW_ON}); }}
QComboBox::down-arrow:disabled {{ image: url({ARROW_OFF}); }}
QComboBox QAbstractItemView {{ background: {CARD_2}; border: 1px solid {BORDER}; border-radius: 8px;
    selection-background-color: rgba(139, 92, 246, 0.35); outline: 0; padding: 4px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0; border: none; }}
QAbstractSpinBox {{ padding-left: 10px; }}

QPushButton {{ background: {CARD_2}; border: 1px solid {BORDER}; border-radius: 10px; padding: 7px 14px; }}
QPushButton:hover {{ background: #25253a; border-color: {BORDER_HOVER}; }}
QPushButton:pressed {{ background: #191926; }}
QPushButton:disabled {{ color: {FAINT}; background: {CARD}; border-color: {BORDER}; }}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT_2});
    border: none; border-radius: 14px; color: white; font-weight: 700; font-size: 12pt; padding: 12px 18px; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT_HOVER}, stop:1 #f472b6); }}
QPushButton#primary:disabled {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #3b2f63, stop:1 #5b2a48); color: #a59fbd; }}
QPushButton#accent {{ background: {ACCENT}; border: none; color: white; font-weight: 600; }}
QPushButton#accent:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#accent:disabled {{ background: #2f2850; color: #8f8aa3; }}
QPushButton#danger {{ background: rgba(248, 113, 113, 0.10); border: 1px solid rgba(248, 113, 113, 0.35); color: #fecaca; }}
QPushButton#danger:hover {{ background: rgba(248, 113, 113, 0.2); }}
QPushButton#danger:disabled {{ color: {FAINT}; background: {CARD}; border-color: {BORDER}; }}
QPushButton#ghost {{ background: transparent; border: 1px solid transparent; color: {MUTED}; padding: 6px 10px; }}
QPushButton#ghost:hover {{ background: {CARD_2}; color: {TEXT}; }}
QPushButton#nav {{ background: transparent; border: none; border-radius: 12px; padding: 10px 12px;
                   text-align: left; color: {MUTED}; font-size: 10.5pt; font-weight: 600; }}
QPushButton#nav:hover {{ background: {CARD}; color: {TEXT}; }}
QPushButton#nav:checked {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(139, 92, 246, 0.32),
                           stop:1 rgba(236, 72, 153, 0.10)); color: white; }}
QPushButton#chip {{ background: {FIELD}; border: 1px solid {BORDER}; border-radius: 13px; padding: 5px 13px; color: {MUTED}; }}
QPushButton#chip:hover {{ border-color: {BORDER_HOVER}; color: {TEXT}; }}
QPushButton#chip:checked {{ background: rgba(139, 92, 246, 0.25); border: 1px solid {ACCENT}; color: white; }}
QPushButton#status {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; padding: 9px 12px; text-align: left; }}
QPushButton#status:hover {{ border-color: {BORDER_HOVER}; }}

QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid #4a4a66; border-radius: 8px; background: {FIELD}; }}
QRadioButton::indicator:hover {{ border-color: {ACCENT_HOVER}; }}
QRadioButton::indicator:checked {{ width: 6px; height: 6px; border: 5px solid {ACCENT}; background: #ffffff; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid #4a4a66; border-radius: 5px; background: {FIELD}; }}
QCheckBox::indicator:hover {{ border-color: {ACCENT_HOVER}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{CHECK}"); }}

QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT_2}); border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 14px; height: 14px; margin: -6px 0; border-radius: 7px; }}
QSlider::handle:horizontal:disabled {{ background: {FAINT}; }}

QProgressBar {{ background: {FIELD}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; color: transparent; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT_2}); border-radius: 3px; }}

QListWidget, QTreeWidget {{ background: transparent; border: none; outline: 0; }}
QListWidget::item {{ border-radius: 10px; padding: 8px 10px; margin: 1px 0; color: {MUTED}; }}
QListWidget::item:hover {{ background: {CARD_2}; color: {TEXT}; }}
QListWidget::item:selected {{ background: rgba(139, 92, 246, 0.25); color: white; }}
QListWidget#thumbs::item {{ padding: 4px; margin: 3px; border-radius: 12px; }}
QListWidget#thumbs::item:selected {{ background: rgba(139, 92, 246, 0.35); }}
QTreeWidget::item {{ padding: 6px 4px; }}
QTreeWidget::item:selected {{ background: rgba(139, 92, 246, 0.25); color: white; }}
QHeaderView::section {{ background: transparent; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER};
                        padding: 6px 4px; font-size: 8.5pt; font-weight: 650; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 3px; }}
QScrollBar::handle:vertical {{ background: #2c2c42; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #3d3d5c; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 3px; }}
QScrollBar::handle:horizontal {{ background: #2c2c42; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QSplitter::handle {{ background: transparent; width: 10px; }}
QMenu {{ background: {CARD_2}; border: 1px solid {BORDER}; border-radius: 10px; padding: 5px; }}
QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: rgba(139, 92, 246, 0.4); }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 6px; }}
QStatusBar {{ background: {SIDEBAR}; color: {MUTED}; border-top: 1px solid {BORDER}; }}
QMessageBox {{ background: {CARD}; }}
"""


def icon_font(size=12):
    font = QFont(ICON_FONT)
    font.setFamilies([ICON_FONT, ICON_FALLBACK])
    font.setPointSizeF(size)
    return font


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    for role, color in (
        (QPalette.Window, BG), (QPalette.WindowText, TEXT), (QPalette.Base, FIELD),
        (QPalette.AlternateBase, CARD), (QPalette.Text, TEXT), (QPalette.Button, CARD_2),
        (QPalette.ButtonText, TEXT), (QPalette.ToolTipBase, CARD_2), (QPalette.ToolTipText, TEXT),
        (QPalette.Highlight, ACCENT), (QPalette.HighlightedText, "#ffffff"),
        (QPalette.PlaceholderText, FAINT), (QPalette.Link, ACCENT_HOVER),
    ):
        pal.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        pal.setColor(QPalette.Disabled, role, QColor(FAINT))
    app.setPalette(pal)
    app.setStyleSheet(QSS)
