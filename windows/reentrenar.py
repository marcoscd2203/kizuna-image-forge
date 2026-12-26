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

    TITULO, ACCION, CONSEJO = "Reentrenar una LoRA", "Reentrenar", "Mandar a la cola del entrenador"
    TEXTO = ("Elegí a quién volver a entrenar. Se buscan imágenes otra vez, su ficha se conserva y la "
             "LoRA anterior queda guardada. Con Ctrl elegís varias: van una tras otra.")
    VACIO = "No hay fichas con una LoRA entrenada en este programa."
    VARIAS = True

    def __init__(self, parent, library, fichas, reentrenar):
        super().__init__(parent)
        self.setWindowTitle(self.TITULO)
        self.resize(860, 640)
        self.reentrenar = reentrenar
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(label(self.TEXTO, "muted", True))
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
        self.lista.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if self.VARIAS
                                    else QAbstractItemView.SelectionMode.SingleSelection)
        self.lista.itemSelectionChanged.connect(self.cambio)
        layout.addWidget(self.lista, 1)
        vacia = QPixmap(LADO, LADO)
        vacia.fill(Qt.GlobalColor.transparent)
        for ficha in fichas:
            ruta = library.portrait_path(library.character(ficha["id"]))
            foto = QPixmap(str(ruta)) if ruta else QPixmap()
            foto = vacia if foto.isNull() else foto.scaled(LADO, LADO, Qt.AspectRatioMode.KeepAspectRatio,
                                                            Qt.TransformationMode.SmoothTransformation)
            item = QListWidgetItem(QIcon(foto), ficha["nombre"] + ("\nmétodo anterior" if ficha.get("antigua") else ""))
            item.setData(Qt.ItemDataRole.UserRole, ficha["id"])
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            item.setToolTip(f"{ficha['archivo']} · fuerza {ficha['fuerza']:g}" if ficha.get("archivo") else ficha["nombre"])
            self.lista.addItem(item)
        self.estado = label("" if fichas else self.VACIO, "muted", True)
        layout.addWidget(self.estado)
        self.boton = button(self.ACCION, "play", "accent", self.CONSEJO)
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
        self.boton.setText(f"{self.ACCION} {cuantas}" if cuantas > 1 else self.ACCION)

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


class ElegirFichaDialog(ReentrenarDialog):
    """Para «Agregar un traje»: una ficha cualquiera, tenga LoRA o no."""
    TITULO, ACCION, CONSEJO = "Agregar un traje", "Elegir la imagen", "Elegís la imagen del traje y se suma a su ficha"
    TEXTO = ("Elegí de quién es el traje y después su imagen: de cuerpo entero y de frente sale mejor. El traje se suma a su "
             "ficha, sin reentrenar nada. O tocá «Para cualquier personaje» y queda en Vestimenta, dentro de Escena.")
    VACIO = "Todavía no hay fichas."
    VARIAS = False

    def __init__(self, parent, library, fichas, elegir):
        super().__init__(parent, library, fichas, elegir)
        general = button("Para cualquier personaje", "wardrobe", None, "Elegís la imagen y el traje queda en Vestimenta, dentro de Escena")
        general.clicked.connect(self.para_cualquiera)
        self.general = general
        self.layout().insertWidget(1, general, 0, Qt.AlignmentFlag.AlignLeft)

    def para_cualquiera(self):
        self.reentrenar("")   # sin ficha: va a Vestimenta
        self.accept()
