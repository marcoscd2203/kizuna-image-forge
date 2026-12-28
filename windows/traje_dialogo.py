"""La ventana de «Agregar un traje»: los pasos mientras la PC lee la imagen y, al final, cada prenda con su resultado
(agregada, incluida en otra o no agregada) y el porqué. La lectura la hace windows/traje_imagen.py."""
import uuid

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QDialog, QHeaderView, QLabel, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from windows.tema import ERROR, OK, WARN
from windows.ui import button, label, row, scroll

SIGNOS = {"ok": ("✓", ""), "aviso": ("!", WARN), "error": ("✕", ERROR)}


class TrajeDialog(QDialog):
    """seguimiento: el código con que se piden los pasos mientras tanto. terminar(ok, respuesta) muestra el resultado.
    Se puede cerrar antes: la PC termina igual."""

    def __init__(self, parent, studio, nombre, foto):
        super().__init__(parent)
        self.studio, self.seguimiento = studio, uuid.uuid4().hex
        self.nombre, self.terminado, self.pidiendo = nombre, False, False
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"Traje para {nombre}" if nombre else "Traje para Vestimenta")
        self.resize(980, 700)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(22, 20, 22, 18)
        caja.setSpacing(10)
        self.estado = label("La PC está leyendo las prendas…", "muted", True)
        caja.addWidget(self.estado)
        self.opcion = label("", None, True)
        self.opcion.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.opcion.setTextFormat(Qt.TextFormat.PlainText)
        self.opcion.setStyleSheet("font-size: 20px; font-weight: 700")
        self.opcion.hide()
        caja.addWidget(self.opcion)
        self.vista = QLabel()
        self.vista.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vista.setFixedWidth(230)
        if not foto.isNull():
            self.vista.setPixmap(foto.scaled(220, 300, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.pasos = label("", None, True)
        self.pasos.setTextFormat(Qt.TextFormat.RichText)
        self.pasos.setAlignment(Qt.AlignmentFlag.AlignTop)
        dentro = QWidget()
        columna = QVBoxLayout(dentro)
        columna.setContentsMargins(0, 0, 0, 0)
        columna.addWidget(self.pasos)
        columna.addStretch(1)
        self.zona_pasos = scroll(dentro)
        self.zona_pasos.setMinimumHeight(190)
        arriba = row(self.vista, self.zona_pasos)
        arriba.setStretch(1, 1)
        caja.addLayout(arriba)
        self.prendas = QTreeWidget()
        self.prendas.setHeaderLabels(["Prenda", "Zona", "Seguridad", "La vio", "Motivo"])
        self.prendas.setRootIsDecorated(False)
        self.prendas.header().setStyleSheet("QHeaderView, QHeaderView::section { background: transparent; border: none; padding: 6px 4px }")
        self.prendas.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.prendas.header().setStretchLastSection(True)
        self.prendas.hide()
        caja.addWidget(self.prendas, 1)
        self.faltan = label("", "muted", True)
        self.faltan.hide()
        caja.addWidget(self.faltan)
        cerrar = button("Cerrar")
        cerrar.clicked.connect(self.close)
        caja.addLayout(row(None, cerrar))
        self.reloj = QTimer(self)
        self.reloj.setInterval(900)
        self.reloj.timeout.connect(self.preguntar)
        self.reloj.start()

    def preguntar(self):
        if self.pidiendo or self.terminado:
            return
        self.pidiendo = True

        def listo(ok, r):
            try:
                self.pidiendo = False
                if ok and not self.terminado:
                    self.pintar_pasos(r.get("pasos") or [], sigue=True)
            except RuntimeError:   # la ventana ya se cerró
                pass
        self.studio.request("/api/entrenar/trajeavance?seguimiento=" + self.seguimiento, listo, timeout=8000)

    def pintar_pasos(self, pasos, sigue=False):
        from html import escape
        if not pasos:
            return
        lineas = []
        for i, paso in enumerate(pasos):
            signo, color = SIGNOS.get(paso.get("estado"), SIGNOS["ok"])
            if sigue and i == len(pasos) - 1:
                signo = "…"
            texto = f"{signo}&nbsp; {escape(str(paso.get('texto', '')))} &nbsp;·&nbsp; {float(paso.get('s') or 0):.0f} s"
            lineas.append(f"<span style='color:{color}'>{texto}</span>" if color else texto)
        self.pasos.setText("<br>".join(lineas))
        QTimer.singleShot(0, self, lambda: self.zona_pasos.verticalScrollBar().setValue(self.zona_pasos.verticalScrollBar().maximum()))

    def terminar(self, ok, r):
        try:
            self._terminar(ok, r if isinstance(r, dict) else {})
        except RuntimeError:   # la ventana ya se cerró: el traje quedó guardado igual
            pass

    def _terminar(self, ok, r):
        self.terminado = True
        self.reloj.stop()
        self.pintar_pasos(r.get("pasos") or [])
        self.pintar_informe(r.get("informe") or [])
        if not ok or not r.get("ok"):
            self.estado.setText("No se agregó. " + (r.get("error") or "No se pudo leer el traje."))
            self.estado.setStyleSheet(f"color: {ERROR}")
            return
        corregir = "Personajes, en «Trajes»" if self.nombre else "Escena, en Vestimenta"
        self.opcion.setText(f"👗 {r.get('opcion') or r.get('traje', '')}")
        self.opcion.show()
        self.estado.setText({"existe": "Ya existía, así que no se repitió. Su opción es la de abajo. ",
                             "mejorado": "Ya existía, pero incompleto: se le sumó lo que le faltaba. Su opción es la de abajo. "}.get(
            r.get("resultado"), "Prenda agregada. Su opción se llama como dice abajo. ")
            + f"Está en {r.get('donde', '')}. Si algo no coincide, corregilo en {corregir}.")
        self.estado.setStyleSheet(f"color: {OK}")
        if r.get("faltan"):
            self.faltan.setText("Sin prendas en: " + " · ".join(r["faltan"]))
            self.faltan.show()

    def pintar_informe(self, informe):
        self.prendas.clear()
        for titulo, signo, color, es in (
                ("Agregadas", "✓", OK, lambda f: f["agregada"]),
                ("Incluidas en otra", "=", None, lambda f: not f["agregada"] and f.get("dentro")),
                ("No agregadas", "✕", ERROR, lambda f: not f["agregada"] and not f.get("dentro"))):
            filas = [f for f in informe if es(f)]
            if not filas:
                continue
            grupo = QTreeWidgetItem(self.prendas, [f"{titulo} ({len(filas)})"])
            grupo.setFirstColumnSpanned(True)
            fuente = grupo.font(0)
            fuente.setBold(True)
            grupo.setFont(0, fuente)
            for f in filas:
                seguridad = f.get("seguridad")
                motivo = f"está en «{f['dentro'].replace('_', ' ')}»" if f.get("dentro") else f.get("motivo", "")
                fila = QTreeWidgetItem(grupo, [f"{signo}  {f['etiqueta'].replace('_', ' ')}", f.get("zona", ""),
                                               "" if seguridad is None else f"{seguridad * 100:.0f} %", f.get("origen", ""), motivo])
                fila.setToolTip(4, motivo)
                if color:
                    fila.setForeground(0, QBrush(QColor(color)))
        self.prendas.expandAll()
        self.prendas.setVisible(bool(informe))
