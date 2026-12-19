"""Cómo llaman en internet al personaje escrito: se elige la versión exacta antes de entrenar.

Con «Hatsune Miku Snow 2027» el entrenador bajaba a Miku con todos sus diseños (18-12-2026). Esta ventana muestra
las etiquetas de Danbooru que pueden ser lo escrito (yuki_miku_(2027), yuki_miku, …), con sus imágenes, sus otros
nombres («SNOWMIKU2027», «雪ミク2027») y una imagen de ejemplo; con Gemini activo suma lo que encuentra en Google,
ya comprobado en Danbooru. Lo elegido va a la cola como «Nombre escrito [etiqueta]».
"""
import threading
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QInputDialog, QLineEdit, QListWidget,
                               QListWidgetItem, QVBoxLayout)

from windows.ui import button, label, row

LADO = 150
AI_STUDIO = "https://aistudio.google.com/apikey"


class _Avisos(QObject):
    lista = Signal(int, object, str)
    foto = Signal(int, int, bytes)


class NombresDialog(QDialog):
    """Opciones de nombre de lo escrito. encolar(consulta) recibe la elegida; «Como lo escribí» manda lo escrito."""

    def __init__(self, parent, consulta, encolar):
        super().__init__(parent)
        self.setWindowTitle("¿Cuál es el personaje?")
        self.resize(920, 680)
        self.encolar = encolar
        self.rows = []
        self.ronda = 0
        self.avisos = _Avisos(self)
        self.avisos.lista.connect(self.recibir)
        self.avisos.foto.connect(self.poner_foto)
        self.fotos = ThreadPoolExecutor(6)
        self.finished.connect(lambda _: self.fotos.shutdown(wait=False, cancel_futures=True))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        self.campo = QLineEdit(consulta, placeholderText="Nombre del personaje y su versión (ej.: Hatsune Miku Snow 2027)")
        self.campo.returnPressed.connect(self.buscar)
        buscar = button("Buscar", "search", "accent", "Buscar cómo lo llaman en Danbooru y en internet")
        buscar.clicked.connect(self.buscar)
        layout.addLayout(row(self.campo, buscar, grow=0))
        from puente import gemini
        self.con_gemini = QCheckBox("Buscar también en internet con Gemini (Google)")
        self.con_gemini.setToolTip("Manda solo el nombre escrito a Google. Cada nombre que encuentra se comprueba en "
                                   "Danbooru antes de mostrarlo.")
        self.con_gemini.setChecked(gemini.activo())
        self.con_gemini.toggled.connect(self.cambiar_gemini)
        clave = button("Clave de Gemini…", "edit", None, "Pegar o borrar la clave de la API de Gemini")
        clave.clicked.connect(self.pedir_clave)
        layout.addLayout(row(self.con_gemini, None, clave))
        self.estado = label("", "muted", True)
        layout.addWidget(self.estado)
        self.lista = QListWidget()
        self.lista.setViewMode(QListWidget.ViewMode.IconMode)
        self.lista.setIconSize(QSize(LADO, LADO))
        self.lista.setGridSize(QSize(LADO + 60, LADO + 78))
        self.lista.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.lista.setMovement(QListWidget.Movement.Static)
        self.lista.setWordWrap(True)
        self.lista.setUniformItemSizes(True)
        self.lista.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.lista.itemSelectionChanged.connect(self.elegido_cambio)
        self.lista.itemDoubleClicked.connect(lambda _item: self.crear())
        layout.addWidget(self.lista, 1)
        self.nota = label("", "muted", True)
        self.nota.setTextFormat(Qt.TextFormat.RichText)
        self.nota.setOpenExternalLinks(True)
        layout.addWidget(self.nota)
        self.tal_cual = button("Como lo escribí", "edit", None,
                               "Seguir con el nombre escrito, sin elegir una etiqueta (como antes)")
        self.tal_cual.clicked.connect(self.usar_escrito)
        self.boton_crear = button("Usar esta", "play", "accent", "Crear la LoRA con la versión elegida")
        self.boton_crear.clicked.connect(self.crear)
        cerrar = button("Cancelar")
        cerrar.clicked.connect(self.reject)
        layout.addWidget(label("Elegí la versión exacta. La ficha se llama como la escribiste. Doble clic: usar.",
                               "muted"))
        layout.addLayout(row(None, self.tal_cual, self.boton_crear, cerrar))
        self.elegido_cambio()
        self.buscar()

    # Gemini ----------------------------------------------------------------------------------
    def cambiar_gemini(self, activo):
        from puente import gemini
        if activo and not gemini.disponible():
            self.pedir_clave()
            if not gemini.clave():
                self.con_gemini.setChecked(False)
                return
        gemini.guardar(gemini.clave(), activo)

    def pedir_clave(self):
        from puente import gemini
        texto, ok = QInputDialog.getText(
            self, "Clave de Gemini",
            "Pegá la clave de la API de Gemini. Se saca gratis en Google AI Studio:\n"
            f"{AI_STUDIO}\n\nQueda guardada solo en esta PC (datos\\gemini.json). Vacía: se borra.",
            QLineEdit.EchoMode.Password, gemini.clave())
        if ok:
            gemini.guardar(texto, bool(texto.strip()))
            self.con_gemini.blockSignals(True)
            self.con_gemini.setChecked(gemini.activo())
            self.con_gemini.blockSignals(False)
            if texto.strip():
                self.buscar()

    # Búsqueda --------------------------------------------------------------------------------
    def buscar(self):
        consulta = " ".join(self.campo.text().split())
        if len(consulta) < 2:
            self.campo.setFocus()
            return
        self.ronda += 1
        ronda, gemini = self.ronda, self.con_gemini.isChecked()
        self.lista.clear()
        self.rows = []
        self.nota.setText("")
        self.elegido_cambio()
        self.estado.setText(f"Buscando cómo llaman a «{consulta}» en Danbooru"
                            + (" y en internet con Gemini (puede tardar unos segundos)…" if gemini else "…"))

        def trabajo():
            from puente.nombres import buscar_opciones
            try:
                self.avisos.lista.emit(ronda, buscar_opciones(consulta, con_gemini=gemini), "")
            except (OSError, ValueError) as error:
                self.avisos.lista.emit(ronda, None, f"No se pudo buscar: {error}")
        threading.Thread(target=trabajo, daemon=True).start()

    def recibir(self, ronda, data, error):
        from html import escape
        if ronda != self.ronda:
            return    # llegó tarde: ya se buscó otra cosa
        self.rows = (data or {}).get("opciones") or []
        avisos = []
        if (data or {}).get("aviso"):
            avisos.append(f"<b>{escape(data['aviso'])}</b>")
        if (data or {}).get("error_gemini"):
            avisos.append(f"Gemini: {escape(data['error_gemini'])}")
        sugerido = (data or {}).get("gemini") or {}
        if sugerido.get("nota"):
            avisos.append(f"Gemini: {escape(sugerido['nota'])}")
        if sugerido.get("nombres"):
            avisos.append("También la llaman: " + escape(", ".join(sugerido["nombres"])))
        paginas = sugerido.get("paginas") or sugerido.get("fuentes") or []
        if paginas:
            avisos.append("Páginas: " + " · ".join(f'<a href="{escape(u, quote=True)}">{i + 1}</a>'
                                                   for i, u in enumerate(paginas[:6])))
        self.nota.setText("<br>".join(avisos))
        if error or not self.rows:
            self.estado.setText(error or "No encontré etiquetas de Danbooru para eso. Podés seguir «Como lo escribí» "
                                         "(busca en la web y Pinterest) o sumar las imágenes oficiales a mano.")
            return
        self.estado.setText(f"{len(self.rows)} opciones. " + ("Ninguna es la que escribiste." if data.get("aviso") else
                            "La recomendada está elegida; las de postulantes del concurso de diseño van al final."))
        vacia = QPixmap(LADO, LADO)
        vacia.fill(Qt.GlobalColor.transparent)
        for indice, fila in enumerate(self.rows):
            marcas = (" ★" if fila["recomendada"] else "") + (" · Gemini" if fila.get("gemini") else "")
            item = QListWidgetItem(QIcon(vacia), f"{fila['titulo']}{marcas}\n{fila['imagenes']} imágenes")
            item.setData(Qt.ItemDataRole.UserRole, indice)
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            otros = f"\nTambién: {', '.join(fila['otros'])}" if fila["otros"] else ""
            concurso = "\nDiseño postulante del concurso, no el ganador." if fila.get("concurso") else ""
            item.setToolTip(f"Danbooru: {fila['etiqueta']} · {fila['imagenes']} imágenes{otros}{concurso}")
            self.lista.addItem(item)
            if fila["ejemplo"]:
                self.fotos.submit(self.bajar_foto, ronda, indice, fila["ejemplo"])
        if not data.get("aviso"):   # ninguna es la versión escrita: que no quede elegida otra sin querer
            self.lista.setCurrentRow(0)

    def bajar_foto(self, ronda, indice, url):
        if ronda != self.ronda:
            return
        from puente.fuentes_extra import character_image
        try:
            data = character_image(url)
        except (OSError, ValueError):
            return
        self.avisos.foto.emit(ronda, indice, data)

    def poner_foto(self, ronda, indice, data):
        item = self.lista.item(indice)
        foto = QPixmap()
        if ronda != self.ronda or item is None or not foto.loadFromData(data):
            return
        item.setIcon(QIcon(foto.scaled(LADO, LADO, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)))

    # Elegir ----------------------------------------------------------------------------------
    def elegido_cambio(self):
        self.boton_crear.setEnabled(bool(self.lista.selectedItems()))

    def _mandar(self, consulta):
        try:
            self.encolar(consulta)
        except ValueError as error:
            self.estado.setText(str(error))
            return
        self.accept()

    def crear(self):
        items = self.lista.selectedItems()
        if items:
            self._mandar(self.rows[items[0].data(Qt.ItemDataRole.UserRole)]["consulta"])

    def usar_escrito(self):
        self._mandar(" ".join(self.campo.text().split()))
