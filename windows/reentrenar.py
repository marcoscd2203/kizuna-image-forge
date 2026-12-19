"""Reentrenar: volver a hacer la LoRA de un personaje que ya tiene ficha, con el entrenador actual.

Pedido del 18-12-2026 («agregá la opción de reentrenar a la pestaña del entrenador»). La ficha se conserva; cambia su
LoRA y la fuerza. La anterior queda en datos/entrenamientos/respaldos.
"""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QDialog, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

from windows.ui import button, label, row

LADO = 120


class ReentrenarDialog(QDialog):
    """reentrenar(id) manda una ficha a la cola; ValueError con el motivo si no entra."""

    def __init__(self, parent, library, fichas, reentrenar):
        super().__init__(parent)
        self.setWindowTitle("Reentrenar una LoRA")
        self.resize(860, 640)
        self.reentrenar = reentrenar
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(label("Elegí a quién volver a entrenar. Se buscan imágenes otra vez, su ficha se conserva y la "
                               "LoRA anterior queda guardada. Con Ctrl elegís varias: van una tras otra.", "muted", True))
        self.filtro = QLineEdit(placeholderText="Buscar personaje")
        self.filtro.textChanged.connect(self.filtrar)
        layout.addWidget(self.filtro)
        self.lista = QListWidget()
        self.lista.setViewMode(QListWidget.ViewMode.IconMode)
        self.lista.setIconSize(QSize(LADO, LADO))
        self.lista.setGridSize(QSize(LADO + 50, LADO + 66))
        self.lista.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.lista.setMovement(QListWidget.Movement.Static)
        self.lista.setWordWrap(True)
        self.lista.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lista.itemSelectionChanged.connect(self.cambio)
        layout.addWidget(self.lista, 1)
        vacia = QPixmap(LADO, LADO)
        vacia.fill(Qt.GlobalColor.transparent)
        for ficha in fichas:
            ruta = library.portrait_path(library.character(ficha["id"]))
            foto = QPixmap(str(ruta)) if ruta else QPixmap()
            foto = vacia if foto.isNull() else foto.scaled(LADO, LADO, Qt.AspectRatioMode.KeepAspectRatio,
                                                            Qt.TransformationMode.SmoothTransformation)
            item = QListWidgetItem(QIcon(foto), ficha["nombre"] + ("\nmétodo anterior" if ficha["antigua"] else ""))
            item.setData(Qt.ItemDataRole.UserRole, ficha["id"])
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            item.setToolTip(f"{ficha['archivo']} · fuerza {ficha['fuerza']:g}")
            self.lista.addItem(item)
        self.estado = label("" if fichas else "No hay fichas con una LoRA entrenada en este programa.", "muted", True)
        layout.addWidget(self.estado)
        self.boton = button("Reentrenar", "play", "accent", "Mandar a la cola del entrenador")
        self.boton.clicked.connect(self.mandar)
        cerrar = button("Cancelar")
        cerrar.clicked.connect(self.reject)
        layout.addLayout(row(None, self.boton, cerrar))
        self.cambio()

    def filtrar(self, texto):
        buscado = texto.strip().lower()
        for i in range(self.lista.count()):
            item = self.lista.item(i)
            item.setHidden(buscado not in item.text().lower())

    def cambio(self):
        cuantas = len(self.lista.selectedItems())
        self.boton.setEnabled(cuantas > 0)
        self.boton.setText(f"Reentrenar {cuantas}" if cuantas > 1 else "Reentrenar")

    def mandar(self):
        errores = []
        for item in self.lista.selectedItems():
            try:
                self.reentrenar(item.data(Qt.ItemDataRole.UserRole))
                item.setSelected(False)   # si otra falla, esta no se manda dos veces
            except ValueError as error:
                errores.append(str(error))
        if errores:
            self.estado.setText(" · ".join(errores))
            return
        self.accept()
