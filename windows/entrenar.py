"""Página «Entrenar LoRA»: dataset con descripciones, ajustes, progreso y asignación a una ficha.

El entrenamiento corre en un proceso aparte con el Python de ComfyUI (entrenador/entrenar_lora.py),
así sigue aunque se cierre esta ventana. La lógica vive en windows/entrenamiento.py, que también usa
el puente para entrenar desde el celular.
"""
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QImageReader, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
                               QSpinBox, QVBoxLayout, QWidget)

from windows.entrenamiento import (FASES_VIDEO, MAXIMO_DISENO, MINIMO, Existe, guardar_descripcion, imagenes, minutos_estimados,
                                   PASOS_MINIMOS, CANTIDAD_MAXIMA, CANTIDAD_MINIMA, pasos_sugeridos,
                                   sugerir_disparador)
from windows import ayuda
from windows.disposicion import Paneles, Rejilla
from windows.sugerencias import NameSuggestions
from windows.ui import ICONS, Card, Dot, FlowLayout, Page, button, field, glyph_icon, label, page_header, row, scroll

IMAGENES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")


class TrainPage(Page):
    def __init__(self, studio, library, preferences, trainer):
        super().__init__()
        self.studio = studio
        self.library = library
        self.preferences = preferences
        self.trainer = trainer
        trainer.adoptar(preferences.value("entrenar/trabajo", "", type=str))
        self.images = []
        self.current = None
        self.dirty = False
        self.steps_touched = False
        self.trigger_touched = False
        self.base_touched = False
        self.base_query = ""
        self.sample_key = None
        self.paused = False
        self.layout_.addLayout(page_header(
            "Entrenar LoRA",
            "Entrená una LoRA de Anima con tus imágenes, en esta PC. Mientras entrena, la GPU no genera.",
            self.guide_button()))
        # Lo que se está entrenando (o preparando) siempre a la vista, fuera del desplazamiento.
        self.layout_.addWidget(self.build_running())
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(14)
        layout.addWidget(self.build_auto())
        layout.addWidget(self.build_tests())
        # Imágenes a un lado; ajustes y progreso al otro. El divisor se arrastra y queda guardado; en
        # ventanas angostas las columnas se apilan.
        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(14)
        side_layout.addWidget(self.build_settings())
        self.progress_card = self.build_progress()
        side_layout.addWidget(self.progress_card, 1)
        body = Paneles("entrenar", [760, 620], vertical=[1, 1])
        dataset = self.build_dataset()
        dataset.setMinimumWidth(470)   # más angosto que esto, mejor apilar las columnas
        body.addWidget(dataset, 1)
        body.addWidget(side, 1)
        layout.addWidget(body, 1)
        self.scroll_area = scroll(content)
        self.layout_.addWidget(self.scroll_area, 1)
        self.setAcceptDrops(True)   # soltar una imagen en la página la identifica
        QShortcut(QKeySequence.StandardKey.Paste, self, self.paste_image,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.sola = 0
        self.timer = QTimer(self, interval=1500)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.fill_characters()
        library.listeners.append(lambda kind: kind == "personajes" and QTimer.singleShot(0, self.fill_characters))
        folder = preferences.value("entrenar/carpeta", "", type=str)
        if folder and Path(folder).is_dir():
            self.load_folder(folder)
        self.refresh()

    # Interfaz ----------------------------------------------------------------------------------
    def guide_button(self):
        guide = button("Cómo se usa", "info", "ghost", "Abre el capítulo «Entrenar tu propia LoRA» del instructivo")
        guide.clicked.connect(lambda: ayuda.abrir("entrenar"))
        return guide

    def build_running(self):
        """Tarjeta fija arriba de la página con el entrenamiento en curso: nombre, fase, barra, pasos, tiempo
        que falta y cola. Se ve solo mientras se entrena o se arma un dataset automático."""
        self.running_card = Card("Entrenamiento en curso", icon="spark", margins=14, spacing=8)
        self.running_dot = Dot(12)
        self.running_dot.set_state("busy")
        self.running_title = label("", None, True)
        self.running_title.setStyleSheet("font-weight: 600;")
        self.running_bar = QProgressBar()
        self.running_bar.setRange(0, 1000)
        self.running_bar.setFormat("%p %")
        self.running_bar.setTextVisible(True)
        self.running_bar.setMinimumHeight(22)
        self.running_detail = label("", "muted", True)
        see = button("Ver registro", "open", "ghost", "Baja hasta la tarjeta «Entrenamiento» con el registro completo")
        see.clicked.connect(lambda: self.scroll_area.ensureWidgetVisible(self.progress_card))
        self.running_stop = button("Cancelar", "stop", tip="Cancela el entrenamiento en curso (o el personaje "
                                   "automático que se está preparando). Lo que esté en cola sigue después.")
        self.running_stop.clicked.connect(lambda: self.stop())
        self.running_pause = button("Pausar", "pause", tip="Pausa el entrenamiento en curso (y la cola): deja de usar "
                                    "la GPU y el procesador y, al reanudar, sigue en el mismo paso. La VRAM queda "
                                    "ocupada mientras tanto.")
        self.running_pause.clicked.connect(self.toggle_pause)
        self.running_card.add(row(self.running_dot, self.running_title, None, see, self.running_pause,
                                  self.running_stop, grow=1))
        self.running_card.add(self.running_bar)
        self.running_card.add(self.running_detail)
        self.running_card.hide()
        return self.running_card

    def show_running(self, state):
        auto = state.get("automatico") or {}
        actual = auto.get("actual")
        if not state["corriendo"] and not actual:
            self.running_card.hide()
            return
        parts = []
        value = None   # None: barra en movimiento, sin porcentaje conocido
        fmt = "%p %"
        if state["corriendo"]:
            name = state.get("nombre") or "LoRA"
            fase = state.get("fase")
            if fase:
                value, fmt, text = round(fase["pct"] * 10), f"Fase {fase['n']} de {fase['de']} · %p %", fase["texto"]
            elif state.get("total"):
                value, text = round(state["paso"] * 1000 / max(1, state["total"])), "Entrenando"
            else:
                text = "Preparando: liberando la GPU y cargando el modelo…"
            if state.get("total"):
                parts.append(f"Paso {state['paso']} de {state['total']}")
            if state.get("restante_min"):
                parts.append(f"quedan unos {state['restante_min']} min")
            if state.get("perdida"):
                parts.append(f"pérdida {state['perdida']}")
            if state.get("terminando"):
                parts.append("probando fuerzas y guardando la muestra")
            if (state.get("trabajo") or {}).get("origen") == "celular":
                parts.append("enviado desde el celular")
            parts.append("la generación queda pausada hasta que termine")
        else:
            name = actual.get("nombre") or actual.get("consulta") or "personaje"
            text = actual.get("etapa") or "Preparando…"
            video = actual.get("video")
            if video:
                value = round(float(video.get("pct") or 0) * 10)
                fmt = f"Video · fase {video.get('fase', 1)} de {len(FASES_VIDEO)} · %p %"
                if video.get("restante"):
                    minutes, seconds = divmod(int(video["restante"]), 60)
                    parts.append(f"faltan ~{minutes} min {seconds:02d} s" if minutes else f"faltan ~{seconds} s")
            parts.append("armando el dataset; después entrena solo")
        if auto.get("cola"):
            parts.append(f"en cola: {', '.join(auto['cola'])}")
        if state.get("pausado"):
            parts.insert(0, "⏸ en pausa: tocá «Reanudar» para seguir en el mismo punto")
        self.running_title.setText(f"«{name}» · {'En pausa' if state.get('pausado') else text}")
        if value is None:
            self.running_bar.setRange(0, 0)
            self.running_bar.setFormat("")
        else:
            self.running_bar.setRange(0, 1000)
            self.running_bar.setValue(max(0, min(1000, value)))
            self.running_bar.setFormat(fmt)
        detail = " · ".join(parts)
        self.running_detail.setText(detail[:1].upper() + detail[1:] + ".")
        self.running_card.show()

    def build_auto(self):
        card = Card("Crear una LoRA", "Decile quién es y el programa hace todo solo: busca su ficha oficial, baja "
                    "imágenes fieles al diseño original, entrena y la deja en la ficha del personaje. Podés sumar "
                    "varios: se entrenan uno tras otro.", icon="spark")
        self.auto_name = QLineEdit()
        self.auto_name.setPlaceholderText("Nombre del personaje (ej.: Frieren, Emilia-tan, Yuuki Konno (Sword Art Online))")
        self.auto_name.setToolTip("El nombre, un apodo o un nombre alternativo. Con la serie entre paréntesis no se "
                                  "confunde con otro personaje del mismo nombre.")
        self.auto_name.returnPressed.connect(self.start_auto)
        self.auto_suggestions = NameSuggestions(self.auto_name,
                                                lambda: [entry["nombre"] for entry in self.library.characters()])
        self.auto_button = button("Crear LoRA", "play", "accent", "Buscar, armar el dataset, entrenar y crear la ficha")
        self.auto_button.clicked.connect(self.start_auto)
        card.add(row(self.auto_name, self.auto_button, grow=0))
        # Los otros caminos, a la vista: no hace falta saber el nombre.
        from_image = button("Desde una imagen", "image", None,
                            "¿No sabés cómo se llama? Elegí una imagen (o soltala o pegala con Ctrl+V en esta "
                            "página): se identifica en esta PC y en internet a la vez y, si es seguro, la LoRA "
                            "se crea sola")
        from_image.clicked.connect(lambda: self.identify_image())
        series_button = button("Por serie", "search", None,
                               "Escribí el anime y elegí de la lista de sus personajes a quién crearle la LoRA")
        series_button.clicked.connect(lambda: self.pick_from_series())
        sheet_button = button("Desde una ficha de diseño", "image", None,
                              "Escribí el nombre y elegí la lámina del personaje (vistas, expresiones, uniforme, textos): "
                              "se separan sus vistas, se lee lo que dice y se compara todo con el arte oficial")
        sheet_button.clicked.connect(self.start_sheet)
        self.retrain_button = button("Reentrenar", "refresh", None,
                                     "Volver a hacer la LoRA de un personaje que ya tiene ficha, con el entrenador "
                                     "actual. La ficha se conserva y la LoRA anterior queda guardada")
        self.retrain_button.clicked.connect(self.pick_retrain)
        self.outfit_button = button("Agregar un traje", "image", None,
                               "Suma el traje de una imagen (alternativo, oficial o de un fan art que te guste) a la ficha de un "
                               "personaje, sin reentrenar su LoRA, o a Vestimenta, para usarlo con cualquiera")
        self.outfit_button.clicked.connect(self.add_outfit)
        self.video_toggle = button("Desde un video", "play", None,
                                   "Arma el dataset con los fotogramas de un video donde aparece el personaje "
                                   "(ideal para un traje de un video musical)")
        self.video_toggle.setCheckable(True)
        self.auto_count = QSpinBox()
        self.auto_count.setRange(CANTIDAD_MINIMA, CANTIDAD_MAXIMA)
        self.auto_count.setValue(self.trainer.cantidad_imagenes())
        self.auto_count.setSuffix(" imágenes")
        self.auto_count.setToolTip("Cuántas imágenes junta cada personaje (por nombre, imagen o serie; el video saca siempre 60). "
                                   "40 da buen parecido en unos 15 minutos de entrenamiento. Se recuerda.")
        self.auto_count.valueChanged.connect(self.trainer.guardar_cantidad)
        self.auto_portrait = ""
        self.auto_portrait_button = button("Retrato", "image", "ghost",
                                           "Opcional: la imagen que queda como retrato de la ficha al terminar")
        self.auto_portrait_button.clicked.connect(lambda: self.pick_portrait("auto"))
        tag_button = button("Etiquetar imagen", "spark", None,
                            "Las etiquetas Danbooru en inglés de cualquier imagen, para copiarlas a un prompt")
        tag_button.clicked.connect(self.tag_image)
        self.auto_design = []
        self.auto_design_button = button("Imágenes del diseño", "image", "ghost",
                                         "Opcional: las imágenes de cómo es el personaje (arte oficial, ficha con "
                                         "frente y espalda, detalles). Mandan sobre todo lo que se encuentre en internet")
        self.auto_design_button.clicked.connect(self.pick_design)
        card.add(row(label("O también:", "muted"), from_image, sheet_button, series_button, self.video_toggle, self.retrain_button, self.outfit_button,
                     tag_button, None,
                     self.auto_count, self.auto_portrait_button, grow=None))
        self.auto_new_portrait = self.new_portrait_check()
        self.auto_gemini = self.gemini_check()
        self.auto_model = self.model_selector()
        card.add(row(label("Entrenar para", "muted"), self.auto_model, self.auto_design_button, None, self.auto_gemini, self.auto_new_portrait, self.renew_check(), grow=None))
        # Desde un video: fotogramas del personaje, recortados y descritos solos; el nombre de arriba es opcional
        # (decide la ficha; vacío, se usa el personaje que se reconozca con «(video)»).
        self.video_url = QLineEdit()
        self.video_url.setPlaceholderText("Desde un video: pegá el enlace (YouTube, etc.) o elegí un archivo")
        self.video_url.setToolTip("Baja el video, toma los fotogramas donde aparece el personaje, los recorta, los "
                                  "describe con un etiquetador de anime (rasgos, traje, escote, encuadre, fondo) y "
                                  "entrena. El nombre de arriba es opcional: decide la ficha. Ej.: «Miku Lucky Bon Bon».")
        self.video_url.returnPressed.connect(self.start_video)
        video_file = button("", "folder", tip="Elegir un archivo de video de esta PC")
        video_file.clicked.connect(self.pick_video)
        self.video_button = button("Crear desde video", "play", "accent",
                                   "Bajar el video, armar el dataset con sus fotogramas, entrenar y crear la ficha")
        self.video_button.clicked.connect(self.start_video)
        video_row = QWidget()
        video_row.setLayout(row(self.video_url, video_file, self.video_button, grow=0))
        video_row.setVisible(False)
        self.video_toggle.toggled.connect(video_row.setVisible)
        self.video_toggle.toggled.connect(lambda on: on and self.video_url.setFocus())
        card.add(video_row)
        self.auto_status = label("", "muted", True)
        card.add(self.auto_status)
        card.add(self.build_video_progress())
        return card

    def build_video_progress(self):
        """El proceso de «Crear desde video» a la vista desde que se pega el enlace: fases, barra, lo que hace
        ahora, cuánto falta y el registro de lo que va encontrando."""
        self.video_box = QWidget()
        box = QVBoxLayout(self.video_box)
        box.setContentsMargins(0, 6, 0, 0)
        box.setSpacing(6)
        self.video_title = label("", None, True)
        self.video_title.setStyleSheet("font-weight: 600;")
        self.video_phases = label("", "muted", True)
        self.video_bar = QProgressBar()
        self.video_bar.setRange(0, 1000)
        self.video_bar.setFormat("%p %")
        self.video_action = label("", "muted", True)
        self.video_log = QPlainTextEdit()
        self.video_log.setReadOnly(True)
        self.video_log.setObjectName("log")
        self.video_log.setMinimumHeight(120)
        self.video_log.setMaximumHeight(190)
        for widget in (self.video_title, self.video_phases, self.video_bar, self.video_action, self.video_log):
            box.addWidget(widget)
        self.video_box.hide()
        return self.video_box

    def show_video(self, video):
        if not video:
            self.video_box.hide()
            return
        fase, fases = int(video.get("fase") or 1), video.get("fases") or []
        name = f" «{video['nombre']}»" if video.get("nombre") else ""
        estado = video.get("estado")
        icon = {"error": "⚠️", "terminado": "✅", "en cola": "🕓"}.get(estado, "🎬")
        self.video_title.setText(f"{icon} Video{name} · fase {fase} de {len(fases)}: "
                                 f"{fases[fase - 1] if 0 < fase <= len(fases) else ''}")
        marcas = []
        for i, nombre in enumerate(fases, 1):
            if i < fase or estado == "terminado":
                marcas.append(f"✓ {nombre}")
            elif i == fase:
                marcas.append(("✗ " if estado == "error" else "▶ ") + nombre)
            else:
                marcas.append(f"· {nombre}")
        self.video_phases.setText("   ".join(marcas))
        if estado == "en cola":
            self.video_bar.setRange(0, 0)   # se mueve: ya está recibido, espera su turno
        else:
            self.video_bar.setRange(0, 1000)
            self.video_bar.setValue(int(float(video.get("pct") or 0) * 10))
            self.video_bar.setFormat(("Dataset " if fase < 6 else "Entrenamiento ") + "%p %")
        action = video.get("accion") or ""
        if video.get("restante"):
            minutes, seconds = divmod(int(video["restante"]), 60)
            action += f" · faltan ~{minutes} min {seconds:02d} s" if minutes else f" · faltan ~{seconds} s"
        self.video_action.setText(action)
        joined = "\n".join(video.get("detalle") or [])
        if joined != self.video_log.toPlainText():
            self.video_log.setPlainText(joined)
            self.video_log.verticalScrollBar().setValue(self.video_log.verticalScrollBar().maximum())
        self.video_box.show()

    def elegir_nombre(self, name, encolar):
        """Antes de crear: cómo llaman en internet a lo escrito (Danbooru y, con Gemini, Google) y se elige la
        versión exacta. Un nombre ya elegido («Nombre [etiqueta]») pasa directo. True si quedó en la cola."""
        from puente.refinador import chosen_tag
        if chosen_tag(name)[1]:
            encolar(name)
            return True
        from windows.nombres import NombresDialog
        return NombresDialog(self, name, encolar).exec() == NombresDialog.DialogCode.Accepted

    def start_auto(self):
        name = " ".join(self.auto_name.text().split())
        if not name:
            self.auto_name.setFocus()
            return
        try:
            if not self.elegir_nombre(name, lambda consulta: self.trainer.encolar(
                    consulta, self.auto_count.value(), "pc", self.auto_portrait, retrato_nuevo=self.new_portrait(), diseno=self.auto_design)):
                return
        except ValueError as error:
            QMessageBox.warning(self, "Crear LoRA", str(error))
            return
        self.auto_name.clear()
        self.set_portrait("auto", "")  # cada personaje de la cola lleva el suyo
        self.refresh()

    def start_sheet(self):
        """«Desde una ficha de diseño»: el nombre de arriba y la lámina; la ficha y la LoRA salen de ella."""
        name = " ".join(self.auto_name.text().split())
        if not name:
            QMessageBox.information(self, "Desde una ficha de diseño", "Escribí arriba el nombre del personaje de la ficha.")
            self.auto_name.setFocus()
            return
        if not self.auto_design:
            self.pick_design()
        if not self.auto_design:
            return
        try:
            if not self.elegir_nombre(name, lambda consulta: self.trainer.encolar(
                    consulta, self.auto_count.value(), "pc", self.auto_portrait, retrato_nuevo=self.new_portrait(),
                    diseno=self.auto_design, desde_hoja=True)):
                return
        except ValueError as error:
            QMessageBox.warning(self, "Desde una ficha de diseño", str(error))
            return
        self.auto_name.clear()
        self.set_portrait("auto", "")
        self.set_design([])
        self.refresh()

    def pick_from_series(self, consulta=None):
        """Los personajes de la serie escrita en el campo (o la que se escriba en la ventana)."""
        from windows.serie import SerieDialog

        def encolar(consulta):
            self.trainer.encolar(consulta, self.auto_count.value(), "pc", "", retrato_nuevo=self.new_portrait())
            self.refresh()

        def usar_nombre(consulta):
            self.auto_name.setText(consulta)
            self.auto_name.setFocus()
        if consulta is None:
            consulta = self.auto_name.text()
        SerieDialog(self, " ".join(consulta.split()), encolar, usar_nombre).exec()

    def pick_retrain(self):
        """«Reentrenar»: se elige entre las fichas con LoRA de este programa. Las imágenes del diseño y el retrato
        elegidos arriba van con la ficha si es una sola."""
        from windows.reentrenar import ReentrenarDialog
        dialog = None

        def reentrenar(ident):
            sola = len(dialog.lista.selectedItems()) == 1 and not mandadas
            self.trainer.reentrenar(self.library, ident, self.auto_count.value(), "pc",
                                    self.auto_portrait if sola else "", retrato_nuevo=self.new_portrait(),
                                    diseno=self.auto_design if sola else ())
            mandadas.append(ident)
            if sola:
                self.set_portrait("auto", "")
                self.set_design([])
        mandadas = []
        dialog = ReentrenarDialog(self, self.library, self.trainer.reentrenables(self.library), reentrenar)
        dialog.exec()
        if mandadas:
            self.refresh()

    def pick_video(self):
        path, _ = QFileDialog.getOpenFileName(self, "Video del personaje", "",
                                              "Videos (*.mp4 *.mkv *.webm *.mov *.avi *.m4v)")
        if path:
            self.video_url.setText(path)

    def start_video(self):
        video = self.video_url.text().strip()
        if not video:
            self.video_url.setFocus()
            return
        name = " ".join(self.auto_name.text().split())
        try:
            def encolar(consulta):
                self.trainer.encolar(consulta, None, "pc", self.auto_portrait, video=video, diseno=self.auto_design,
                                     retrato_nuevo=self.new_portrait())
            if not name:
                encolar("")   # sin nombre: el personaje que se reconozca en el video
            elif not self.elegir_nombre(name, encolar):
                return
        except ValueError as error:
            QMessageBox.warning(self, "Crear desde video", str(error))
            return
        self.auto_name.clear()
        self.video_url.clear()
        self.set_portrait("auto", "")
        self.set_design([])
        self.refresh()
        QTimer.singleShot(300, self.refresh)   # el hilo ya lo tomó: la barra arranca sin esperar al reloj

    # Para qué modelo: Anima, WAI / Illustrious o las dos LoRA en el mismo entrenamiento. Vale también para el manual.
    def model_selector(self):
        combo = QComboBox()
        for option in self.trainer.destinos():
            combo.addItem(option["texto"] + ("" if option["disponible"] else "  · falta el modelo"), option["valor"])
            combo.model().item(combo.count() - 1).setEnabled(option["disponible"])
        combo.setCurrentIndex(max(0, combo.findData(self.trainer.destino())))
        combo.setToolTip("Una LoRA de Anima no sirve en WAI ni al revés. «Anima + WAI» hace las dos en el mismo "
                         "entrenamiento, con las mismas imágenes, y quedan en la misma ficha: tarda unas dos veces y media lo que una sola de Anima. "
                         "Se recuerda y también vale para el entrenamiento manual y «Reentrenar».")
        combo.setAccessibleName("Modelo para el que se entrena")

        def choose(_index):
            try:
                self.trainer.guardar_destino(combo.currentData())
            except ValueError as error:
                QMessageBox.warning(self, "Entrenar LoRA", str(error))
                self.show_model()
        combo.activated.connect(choose)
        return combo

    def show_model(self):
        """Al día con lo elegido desde el celular o con WAI recién instalado."""
        if self.auto_model.view().isVisible():
            return
        for index, option in enumerate(self.trainer.destinos()):
            self.auto_model.model().item(index).setEnabled(option["disponible"])
            self.auto_model.setItemText(index, option["texto"] + ("" if option["disponible"] else "  · falta el modelo"))
        self.auto_model.setCurrentIndex(max(0, self.auto_model.findData(self.trainer.destino())))

    # Entrenar con Gemini: se suma al algoritmo, no lo reemplaza. Vale para lo que se mande a la cola desde ahora.
    def gemini_check(self):
        from puente import gemini
        check = QCheckBox("Entrenar con Gemini")
        check.setToolTip("Gemini trabaja junto con el algoritmo: busca la versión exacta en internet, aparta las imágenes "
                         "que no son ese diseño, completa las etiquetas y compara la muestra final para corregir la ficha. "
                         "Le manda a Google el nombre, las imágenes del dataset y la muestra. Desmarcado, trabaja solo el "
                         "algoritmo de esta PC.")
        check.setChecked(gemini.entrena())
        check.setEnabled(gemini.disponible())
        check.toggled.connect(gemini.guardar_entrenar)
        return check

    def renew_check(self):
        check = QCheckBox("Renovar solas las LoRA viejas")
        check.setToolTip("De noche (de 1 a 7) y con la PC sin usar, reentrena hasta tres LoRA hechas con el entrenador "
                         "anterior. Compara la nueva con la que tenías y deja la más fiel al diseño.")
        check.setChecked(self.trainer.mejora_sola())
        check.toggled.connect(self.trainer.mejora_sola)
        return check

    def show_gemini(self):
        """Al día con lo que se cambió en Ajustes o desde el celular."""
        from puente import gemini
        self.auto_gemini.blockSignals(True)
        self.auto_gemini.setEnabled(gemini.disponible())
        self.auto_gemini.setChecked(gemini.entrena())
        self.auto_gemini.blockSignals(False)

    # Retrato nuevo en fichas existentes: la ficha nueva siempre recibe el retrato que pinta el entrenador; una que ya
    # tiene retrato lo conserva salvo que se marque esto (el anterior queda en retratos/anteriores).
    def new_portrait_check(self):
        check = QCheckBox("Retrato nuevo en fichas existentes")
        check.setToolTip("Al terminar, el entrenador pinta un retrato de cerca con la LoRA nueva (marco con brillo, "
                         "fondo de su mundo). Las fichas nuevas lo reciben siempre. Marcado, también reemplaza el "
                         "retrato de una ficha que ya existe; el anterior se guarda en la carpeta «anteriores» de los retratos. "
                         "Desmarcado, un retrato ya bien hecho no se toca.")
        check.setChecked(self.preferences.value("entrenar/retrato_nuevo", False, type=bool))
        check.toggled.connect(self.set_new_portrait)
        return check

    def set_new_portrait(self, checked):
        self.preferences.setValue("entrenar/retrato_nuevo", bool(checked))
        for check in (getattr(self, "auto_new_portrait", None), getattr(self, "manual_new_portrait", None)):
            if check is not None and check.isChecked() != bool(checked):
                check.blockSignals(True)
                check.setChecked(bool(checked))
                check.blockSignals(False)

    def new_portrait(self):
        return self.preferences.value("entrenar/retrato_nuevo", False, type=bool)

    # Retrato elegido antes de entrenar: queda en la ficha en vez de una imagen del dataset.
    def pick_portrait(self, which):
        current = self.auto_portrait if which == "auto" else self.portrait_name
        sender = self.auto_portrait_button if which == "auto" else self.portrait_button
        if current:
            menu = QMenu(self)
            change = menu.addAction("Cambiar retrato…")
            remove = menu.addAction("Quitar retrato")
            chosen = menu.exec(sender.mapToGlobal(sender.rect().bottomLeft()))
            if chosen is remove:
                self.set_portrait(which, "")
            if chosen is not change:
                return
        path, _ = QFileDialog.getOpenFileName(self, "Retrato del personaje", "",
                                              "Imágenes (*.png *.jpg *.jpeg *.webp)")
        if not path:
            return
        try:
            name = self.trainer.guardar_retrato(Path(path).read_bytes())
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Retrato", str(error))
            return
        self.set_portrait(which, name)

    # Imágenes del diseño: van con el próximo personaje que se pida y mandan en su entrenamiento.
    def pick_design(self):
        if self.auto_design:
            menu = QMenu(self)
            more = menu.addAction("Agregar más…")
            remove = menu.addAction("Quitar todas")
            chosen = menu.exec(self.auto_design_button.mapToGlobal(self.auto_design_button.rect().bottomLeft()))
            if chosen is remove:
                self.set_design([])
            if chosen is not more:
                return
        files, _ = QFileDialog.getOpenFileNames(self, "Imágenes del diseño del personaje", "",
                                                "Imágenes (*.png *.jpg *.jpeg *.webp)")
        names = []
        for file in files:
            try:
                names.append(self.trainer.guardar_retrato(Path(file).read_bytes()))
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, "Imágenes del diseño", f"{Path(file).name}: {error}")
        if names:
            self.set_design(self.auto_design + names)

    def set_design(self, names):
        self.auto_design = list(names)[:MAXIMO_DISENO]
        self.auto_design_button.setText(f"Diseño: {len(self.auto_design)} ✓" if self.auto_design else "Imágenes del diseño")

    def set_portrait(self, which, name):
        target = self.auto_portrait_button if which == "auto" else self.portrait_button
        if which == "auto":
            self.auto_portrait = name
        else:
            self.portrait_name = name
        path = self.trainer.retrato(name) if name else None
        picture = QPixmap(str(path)) if path else QPixmap()
        if not picture.isNull():
            target.setIcon(QIcon(picture.scaled(QSize(28, 28), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                Qt.TransformationMode.SmoothTransformation)))
            target.setIconSize(QSize(22, 22))
            target.setText("Retrato ✓")
            target.setToolTip("Retrato elegido: queda en la ficha al terminar. Clic para cambiarlo o quitarlo.")
        else:
            fresh = button("Retrato", "image")
            target.setIcon(fresh.icon())
            target.setIconSize(QSize(16, 16))
            target.setText("Retrato")
            target.setToolTip("Opcional: la imagen que queda como retrato de la ficha al terminar")
            fresh.deleteLater()

    def show_auto(self, auto):
        auto = auto or {}
        parts = []
        if auto.get("actual") and not auto["actual"].get("video"):   # el del video tiene su propio panel
            parts.append(f"{'⏸ En pausa · ' if auto.get('pausado') else '⏳ '}"
                         f"{auto['actual'].get('etapa') or 'Preparando…'}")
        if auto.get("cola"):
            parts.append("En cola: " + ", ".join(auto["cola"]))
        last = auto.get("ultimo")
        if last and not auto.get("actual"):
            parts.append(("✅ " if last.get("ok") else "⚠️ ") + str(last.get("mensaje") or ""))
        self.auto_status.setText("\n".join(parts))
        self.auto_status.setVisible(bool(parts))

    def build_dataset(self):
        card = Card("Imágenes", "Una carpeta con 15 a 60 imágenes del personaje o estilo. Cada imagen puede tener "
                    "un .txt con su descripción en tags. Lo que describís queda como variable (ropa, fondo, pose); "
                    "lo que no describís se ata al disparador.", icon="image")
        self.folder = QLineEdit()
        self.folder.setReadOnly(True)
        self.folder.setPlaceholderText("Elegí la carpeta del dataset")
        choose = button("Elegir carpeta", "folder")
        choose.clicked.connect(self.choose_folder)
        self.open_button = button("Abrir", "open", tip="Abrir la carpeta en el Explorador")
        self.open_button.clicked.connect(lambda: self.folder.text() and QDesktopServices.openUrl(
            QUrl.fromLocalFile(self.folder.text())))
        self.web_button = button("Buscar", "search", "accent",
                                 "Un solo buscador: tus datasets de la PC y del celular (sin internet) y, con el mismo "
                                 "nombre, crear la LoRA sola, bajar solo las imágenes de internet o ver los personajes "
                                 "de la serie")
        self.web_button.clicked.connect(self.search_dataset)
        official = button("Referencias", "spark", tip="Suma imágenes del diseño oficial (ficha, arte oficial). Pesan "
                          "el triple que el resto al entrenar y fijan la cara, el pelo y el traje original")
        official.clicked.connect(self.add_references)
        reload_button = button("", "refresh", tip="Volver a leer la carpeta")
        reload_button.clicked.connect(lambda: self.folder.text() and self.load_folder(self.folder.text()))
        card.add(row(self.folder, reload_button, grow=0))
        actions = QWidget()
        flow = FlowLayout(actions, spacing=8)
        for widget in (self.web_button, choose, official, self.open_button):
            flow.addWidget(widget)
        card.add(actions)
        self.count = label("", "muted", True)
        card.add(self.count)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setIconSize(QSize(92, 92))
        self.list.setGridSize(QSize(108, 112))
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setMovement(QListWidget.Movement.Static)
        self.list.setMinimumHeight(250)
        self.list.currentRowChanged.connect(self.select_image)
        self.caption = QPlainTextEdit()
        self.caption.setPlaceholderText("Sin descripción: se usa la descripción base. Ej.: 1girl, solo, red dress, "
                                        "smile, standing, white background")
        self.caption.textChanged.connect(lambda: setattr(self, "dirty", True))
        self.caption.setMinimumHeight(150)
        self.caption_name = label("Elegí una imagen para ver o editar su descripción.", "faint", True)
        save = button("Guardar descripción", "save")
        save.clicked.connect(self.save_caption)
        self.list.setMinimumWidth(240)
        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(8)
        side_layout.addWidget(self.caption_name)
        side_layout.addWidget(self.caption, 1)
        side_layout.addLayout(row(save, None))
        side.setMinimumWidth(220)
        split = Paneles("entrenar-imagenes", [460, 300], vertical=[3, 2])
        split.addWidget(self.list, 3)
        split.addWidget(side, 2)
        card.add(split, 1)
        return card

    def build_settings(self):
        card = Card("Ajustes", "Valores probados en esta PC con 8 GB de VRAM (≈1 paso por segundo).", icon="ajustes")
        self.name = QLineEdit()
        self.name.setPlaceholderText("Automático: el nombre de la carpeta")
        self.trigger = QLineEdit()
        self.trigger.setPlaceholderText("Automático desde el nombre, ej.: tetosv2")
        self.name.textEdited.connect(self.suggest_trigger)
        self.name.editingFinished.connect(lambda: self.fetch_base(self.name.text()))
        self.name_suggestions = NameSuggestions(self.name,
                                                lambda: [entry["nombre"] for entry in self.library.characters()])
        self.name_suggestions.chosen.connect(lambda name: (self.suggest_trigger(name), self.fetch_base(name)))
        self.trigger.textEdited.connect(lambda text: setattr(self, "trigger_touched", bool(text.strip())))
        self.base_text = QLineEdit(self.preferences.value("entrenar/base", "1girl, solo", type=str))
        self.base_text.setToolTip("Se completa sola desde internet (Danbooru) con los rasgos y la ropa del personaje "
                                  "al escribir el nombre de la LoRA. Si la editás a mano, se respeta.")
        self.base_text.textEdited.connect(lambda text: setattr(self, "base_touched", bool(text.strip())))
        self.steps = QSpinBox()
        self.steps.setRange(PASOS_MINIMOS, 5000)
        self.steps.setSingleStep(50)
        self.steps.setValue(600)
        self.steps.valueChanged.connect(self.show_estimate)
        self.steps.editingFinished.connect(lambda: setattr(self, "steps_touched", True))
        self.rank = QComboBox()
        for value in (4, 8, 16, 32):
            self.rank.addItem(f"{value}" + ("  · recomendado" if value == 16 else ""), value)
        self.rank.setCurrentIndex(2)
        self.lr = QDoubleSpinBox()
        self.lr.setDecimals(5)
        self.lr.setRange(0.00001, 0.001)
        self.lr.setSingleStep(0.00001)
        self.lr.setValue(0.00012)
        self.resolution = QComboBox()
        for value in (384, 448, 512, 640):
            self.resolution.addItem(f"{value} px" + ("  · recomendado" if value == 448 else ""), value)
        self.resolution.setCurrentIndex(1)
        self.resolution.currentIndexChanged.connect(self.show_estimate)
        self.offload = QCheckBox("Ahorrar VRAM (más lento; para GPU de 6 GB o si se queda sin memoria)")
        self.offload.setText("Ahorrar VRAM (más lento)")
        self.offload.setToolTip("Para GPU de 6 GB o si se queda sin memoria al entrenar.")
        self.character = QComboBox()
        self.strength = QDoubleSpinBox()
        self.strength.setRange(0.1, 1.5)
        self.strength.setSingleStep(0.05)
        self.strength.setValue(0.9)
        self.strength.setToolTip("Fuerza máxima. Al terminar se prueba bajando de a 0.15 y la ficha queda con la más "
                                 "alta que no quema la imagen.")
        for combo in (self.rank, self.resolution, self.character):
            combo.setMinimumContentsLength(8)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        # 3 columnas con espacio; 2 o 1 al achicar la ventana o el panel.
        card.add(Rejilla([
            field("Nombre de la LoRA", self.name), field("Disparador", self.trigger),
            field("Descripción base", self.base_text), field("Pasos", self.steps), field("Rango", self.rank),
            field("Tasa de aprendizaje", self.lr), field("Resolución", self.resolution),
            field("Al terminar, asignar a", self.character), field("Fuerza máxima en la ficha", self.strength)],
            min_column=180))
        card.add(label("El disparador se agrega solo al principio de cada descripción; la descripción base "
                       "se usa en las imágenes sin .txt y se completa desde internet según el nombre del personaje.",
                       "faint", True))
        self.base_status = label("", "faint", True)
        self.web_sources = label("", "hint", True)
        self.web_sources.setOpenExternalLinks(True)
        card.add(self.base_status)
        card.add(self.web_sources)
        self.portrait_name = ""
        self.portrait_button = button("Retrato", "image", "ghost",
                                      "Opcional: la imagen que queda como retrato de la ficha al terminar")
        self.portrait_button.clicked.connect(lambda: self.pick_portrait("manual"))
        self.manual_new_portrait = self.new_portrait_check()
        card.add(row(self.offload, None, self.manual_new_portrait, self.portrait_button))
        self.estimate = label("", "faint", True)
        card.add(self.estimate)
        return card

    def build_tests(self):
        """Las imágenes de prueba de las LoRA recién entrenadas, de la más nueva a la más vieja."""
        card = Card("Pruebas de las LoRA nuevas", "La imagen que el programa genera con cada LoRA al terminar de "
                    "entrenar. Doble clic para abrirla grande o, si dice «elegir», para quedarte con la nueva o la anterior.", icon="spark", margins=14, spacing=8)
        self.tests = QListWidget()
        self.tests.setViewMode(QListWidget.ViewMode.IconMode)
        self.tests.setFlow(QListWidget.Flow.LeftToRight)
        self.tests.setWrapping(False)
        self.tests.setMovement(QListWidget.Movement.Static)
        self.tests.setIconSize(QSize(112, 148))
        self.tests.setGridSize(QSize(132, 196))
        self.tests.setFixedHeight(220)
        self.tests.setWordWrap(True)
        self.tests.itemDoubleClicked.connect(self.open_test)
        self.tests_empty = label("Todavía no hay LoRA entrenadas con imagen de prueba.", "faint", True)
        card.add(self.tests_empty)
        card.add(self.tests)
        self.tests_key = None
        QTimer.singleShot(0, self.fill_tests)
        return card

    def fill_tests(self):
        try:
            pruebas = self.trainer.muestras()
        except Exception:  # noqa: BLE001 — la lista es un extra: un trabajo dañado no rompe la página
            pruebas = []
        key = tuple((p["id"], (p.get("comparacion") or {}).get("puesta")) for p in pruebas)
        if key == self.tests_key:
            return
        self.tests_key = key
        self.tests.clear()
        for p in pruebas:
            path = self.trainer.muestra(p["id"])
            if not path:
                continue
            reader = QImageReader(str(path))
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(QSize(224, 296), Qt.AspectRatioMode.KeepAspectRatioByExpanding))
            item = QListWidgetItem(QIcon(QPixmap.fromImage(reader.read())),
                                   p["nombre"] + (" · elegir" if p.get("comparacion") else ""))
            datos = [p.get("archivo") or ""]
            if p.get("fuerza") is not None:
                datos.append(f"fuerza {p['fuerza']}")
            if p.get("pasos"):
                datos.append(f"{p['pasos']} pasos")
            item.setToolTip(" · ".join(d for d in datos if d))
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setData(Qt.ItemDataRole.UserRole + 1, p["id"] if p.get("comparacion") else "")
            self.tests.addItem(item)
        self.tests.setVisible(bool(pruebas))
        self.tests_empty.setVisible(not pruebas)

    def open_test(self, item):
        ident = item.data(Qt.ItemDataRole.UserRole + 1)
        if ident:
            self.choose_lora(ident)
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(item.data(Qt.ItemDataRole.UserRole))))

    def choose_lora(self, ident=None):
        """Las dos muestras lado a lado, la nueva y la anterior: queda puesta la que se elija."""
        job = self.trainer.trabajo()
        ident = ident or (job.name if job else "")
        datos = self.trainer.comparacion(ident) if ident else None
        if not datos:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Elegir la LoRA")
        layout = QVBoxLayout(dialog)
        layout.setSpacing(12)
        layout.addWidget(label("¿Con cuál te quedás?", "h2"))
        layout.addWidget(label("Misma escena y misma semilla con las dos. La otra queda guardada: podés cambiar después.",
                               "muted", True))
        columnas = []
        for cual, titulo in (("nueva", "Nueva"), ("anterior", "Anterior")):
            box = QVBoxLayout()
            foto = QLabel()
            foto.setAlignment(Qt.AlignmentFlag.AlignCenter)
            foto.setPixmap(QPixmap(str(self.trainer.muestra_de(ident, cual))).scaled(
                QSize(380, 520), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            marcas = [m for m, si in (("puesta ahora", datos["puesta"] == cual),
                                      ("la que mide más fiel", datos["recomendada"] == cual)) if si]
            box.addWidget(foto)
            box.addWidget(label(titulo + (f" · {' · '.join(marcas)}" if marcas else ""), "h3"))
            box.addWidget(label(f"Fuerza {datos[cual]['fuerza']} · diferencia con el diseño {datos[cual]['medida']} "
                                "(menos es mejor)", "faint", True))
            elegir = button(f"Usar la {titulo.lower()}", "play", "accent" if datos["puesta"] != cual else None)
            elegir.clicked.connect(lambda _=False, c=cual: self.apply_lora(ident, c, dialog))
            box.addWidget(elegir)
            columnas.append(box)
        layout.addLayout(row(*columnas))
        dialog.exec()

    def apply_lora(self, ident, cual, dialog=None):
        try:
            self.trainer.elegir_lora(self.library, ident, cual)
        except ValueError as error:
            QMessageBox.warning(self, "Elegir la LoRA", str(error))
            return
        if dialog:
            dialog.accept()
        self.studio.load_catalog()
        self.sample_key = None
        self.refresh()
        self.fill_tests()

    def build_progress(self):
        card = Card("Entrenamiento", icon="spark")
        self.dot = Dot(12)
        self.status = label("Listo para entrenar.", "h2")
        self.detail = label("", "muted", True)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(self.status)
        text.addWidget(self.detail)
        self.start_button = button("Entrenar", "play", "accent")
        self.start_button.clicked.connect(self.start)
        self.stop_button = button("Cancelar", "stop", tip="Cancela el entrenamiento en curso (o el personaje automático "
                                  "que se está preparando). Lo que esté en cola sigue después.")
        self.stop_button.clicked.connect(lambda: self.stop())
        self.pause_button = button("Pausar", "pause", tip="Pausa el entrenamiento en curso (y la cola); «Reanudar» "
                                   "sigue en el mismo paso")
        self.pause_button.clicked.connect(self.toggle_pause)
        self.stop_all_button = button("Cancelar todos", "stop", tip="Cancela el entrenamiento en curso y vacía la cola "
                                      "de personajes automáticos")
        self.stop_all_button.clicked.connect(lambda: self.stop(True))
        self.remove_button = button("Quitar de la cola…", "stop", tip="Elegí qué personajes sacar de la cola "
                                    "automática (y si se borran las imágenes que ya bajó). El entrenamiento en curso sigue.")
        self.remove_button.clicked.connect(self.remove_from_queue)
        card.add(row(self.dot, text, None, self.start_button, self.pause_button, self.stop_button,
                     self.remove_button, self.stop_all_button, grow=1))
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setFormat("%p %")
        self.bar.setTextVisible(True)
        card.add(self.bar)
        self.sample = QLabel()
        self.sample.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sample.setToolTip("Muestra generada con la LoRA recién entrenada. Doble clic para abrirla.")
        self.sample.mouseDoubleClickEvent = lambda _event: self.open_sample()
        self.sample.hide()
        card.add(self.sample)
        self.choose_button = button("Elegir entre la nueva y la anterior…", "image" if "image" in ICONS else None)
        self.choose_button.clicked.connect(lambda: self.choose_lora())
        self.choose_button.hide()
        card.add(self.choose_button)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(400)
        self.log.setMinimumHeight(140)
        self.log.setObjectName("log")
        card.add(self.log)
        return card

    # Dataset -----------------------------------------------------------------------------------
    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Carpeta del dataset", self.folder.text() or str(Path.home()))
        if folder:
            self.load_folder(folder)

    def add_references(self):
        """Copia imágenes del diseño oficial como «referencia-N» con la descripción base (pesan ×3 al entrenar)."""
        import shutil
        if not self.folder.text():
            QMessageBox.information(self, "Referencias oficiales", "Elegí primero la carpeta del dataset.")
            return
        files, _ = QFileDialog.getOpenFileNames(self, "Imágenes del diseño oficial", str(Path.home()),
                                                "Imágenes (*.png *.jpg *.jpeg *.webp)")
        if not files:
            return
        folder = Path(self.folder.text())
        taken = {p.stem.lower() for p in folder.iterdir()}
        n = 1
        for file in files:
            while f"referencia-{n}" in taken:
                n += 1
            target = folder / f"referencia-{n}{Path(file).suffix.lower().replace('.jpeg', '.jpg')}"
            shutil.copyfile(file, target)
            guardar_descripcion(target, ", ".join(dict.fromkeys(
                [t.strip() for t in self.base_text.text().split(",") if t.strip()] + ["official_art"])))
            taken.add(target.stem.lower())
        self.load_folder(folder)
        self.count.setText(self.count.text() + f" · {len(files)} referencias oficiales sumadas (pesan ×3).")

    def load_folder(self, folder):
        self.save_caption(quiet=True)
        folder = Path(folder)
        self.folder.setText(str(folder))
        self.preferences.setValue("entrenar/carpeta", str(folder))
        try:
            self.images = imagenes(folder)
        except OSError:
            self.images = []
        self.current = None
        self.list.clear()
        reader_size = QSize(92, 92)
        for path in self.images:
            reader = QImageReader(str(path))
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(reader_size, Qt.AspectRatioMode.KeepAspectRatio))
            item = QListWidgetItem(QIcon(QPixmap.fromImage(reader.read())), path.stem[:14])
            item.setToolTip(path.name)
            self.list.addItem(item)
        self.caption.setPlainText("")
        self.dirty = False
        self.caption_name.setText("Elegí una imagen para ver o editar su descripción.")
        if not self.name.text():
            self.name.setText(folder.name)
            self.suggest_trigger(folder.name)
            self.fetch_base(folder.name)
        if not self.steps_touched and self.images:
            self.steps.setValue(pasos_sugeridos(len(self.images)))
        self.show_count()

    def suggest_trigger(self, name):
        if not self.trigger_touched:
            self.trigger.setText(sugerir_disparador(name))

    def show_count(self):
        total = len(self.images)
        described = sum(1 for p in self.images if p.with_suffix(".txt").is_file())
        if not self.folder.text():
            text = "Sin carpeta elegida."
        elif total == 0:
            text = "La carpeta no tiene imágenes PNG, JPG o WebP."
        else:
            text = f"{total} imágenes · {described} con descripción"
            if total < MINIMO:
                text += f" · hacen falta al menos {MINIMO}"
            elif total < 12:
                text += " · con menos de 12 la LoRA copia mucho las poses"
        self.count.setText(text)
        self.show_estimate()

    def select_image(self, index):
        self.save_caption(quiet=True)
        if not 0 <= index < len(self.images):
            return
        self.current = self.images[index]
        txt = self.current.with_suffix(".txt")
        try:
            text = txt.read_text(encoding="utf-8-sig") if txt.is_file() else ""
        except OSError:
            text = ""
        self.caption.blockSignals(True)
        self.caption.setPlainText(text.strip())
        self.caption.blockSignals(False)
        self.dirty = False
        self.caption_name.setText(f"{self.current.name}" + ("" if txt.is_file() else " · sin .txt"))

    def save_caption(self, quiet=False):
        if self.current is None or (quiet and not self.dirty):
            return
        try:
            text = guardar_descripcion(self.current, self.caption.toPlainText())
        except OSError as error:
            QMessageBox.warning(self, "Entrenar LoRA", f"No se pudo guardar la descripción. {error}")
            return
        self.dirty = False
        self.caption_name.setText(self.current.name + ("" if text else " · sin .txt"))
        self.show_count()

    def fill_characters(self):
        selected = self.character.currentData()
        self.character.blockSignals(True)
        self.character.clear()
        self.character.addItem("No asignar", "")
        self.character.addItem("Crear ficha nueva", "nueva")
        for entry in sorted(self.library.characters(), key=lambda e: e["nombre"].lower()):
            self.character.addItem(entry["nombre"], entry["id"])
        index = self.character.findData(selected if selected is not None else "nueva")
        self.character.setCurrentIndex(max(0, index))
        self.character.blockSignals(False)

    def show_estimate(self, *_):
        minutes = minutos_estimados(self.steps.value(), self.resolution.currentData() or 448)
        self.estimate.setText(f"Tiempo estimado: unos {minutes} minutos (incluye cargar el modelo). "
                              "Se guarda directo en la carpeta de LoRAs de ComfyUI.")

    def identify_image(self, path=None, image=None):
        """«Desde una imagen»: abre el buscador ya identificando (o eligiendo los archivos). `path` puede ser una
        lista: cada imagen se identifica en fila."""
        def empezar(dialog):
            if path:
                dialog.identificar_archivos(path if isinstance(path, list) else [path])
            elif image is not None:
                dialog.identificar_qimage(image)
            else:
                dialog.elegir_imagen()
        self.search_dataset(empezar, self.auto_name.text().strip())

    def add_outfit(self):
        """«Agregar un traje»: elegir la ficha (o Vestimenta, para cualquiera) y la imagen; la PC lee las prendas (windows/traje_imagen.py)."""
        from urllib.parse import urlencode

        from PySide6.QtWidgets import QMessageBox

        from windows.reentrenar import ElegirFichaDialog
        elegida = []
        fichas = sorted(self.library.characters(), key=lambda f: f["nombre"].lower())
        if not ElegirFichaDialog(self, self.library, fichas, elegida.append).exec() or not elegida:
            return
        ruta, _ = QFileDialog.getOpenFileName(self, "Imagen del traje", "", "Imágenes (*.png *.jpg *.jpeg *.webp)")
        if not ruta:
            return
        try:
            datos = Path(ruta).read_bytes()
        except OSError as error:
            QMessageBox.warning(self, "Agregar un traje", f"No se pudo abrir la imagen: {error}")
            return
        self.outfit_button.setEnabled(False)
        self.outfit_button.setText("Leyendo el traje…")

        def listo(ok, r):
            self.outfit_button.setEnabled(True)
            self.outfit_button.setText("Agregar un traje")
            r = r if isinstance(r, dict) else {}
            if not ok or not r.get("ok"):
                QMessageBox.warning(self, "Agregar un traje", r.get("error") or "No se pudo leer el traje.")
                return
            if r.get("nombre"):
                donde, corregir = f"la ficha de {r['nombre']}, y en Vestimenta dentro de Escena", "Personajes, en «Trajes»"
            else:
                donde, corregir = "Vestimenta, dentro de Escena, para cualquier personaje", "Escena, en Vestimenta"
            QMessageBox.information(self, "Agregar un traje", f"«{r['traje']}» ya está en {donde}.\n\n"
                                    f"{r['prendas'].replace('_', ' ')}\n\nSi algo no coincide, corregilo en {corregir}.")
        destino = {"id": elegida[0]} if elegida[0] else {"destino": "vestimenta"}
        self.studio.request("/api/entrenar/traje?" + urlencode(destino), listo, raw=datos, timeout=900_000)

    def tag_image(self):
        """«Etiquetar imagen»: etiquetas Danbooru de cualquier imagen (windows/etiquetar_imagen.py)."""
        from windows.etiquetar_imagen import EtiquetarDialog

        def pedir(data, done):
            self.studio.request("/api/entrenar/etiquetar", done, raw=data, timeout=900_000)
        dialog = EtiquetarDialog(self, pedir)
        dialog.show()
        dialog.elegir_imagen()

    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if mime.hasImage() or any(u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in IMAGENES
                                  for u in mime.urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        mime = event.mimeData()
        archivos = [u.toLocalFile() for u in mime.urls()
                    if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in IMAGENES]
        if archivos:
            self.identify_image(path=archivos)
        elif mime.hasImage():
            self.identify_image(image=QImage(mime.imageData()))

    def paste_image(self):
        image = QApplication.clipboard().image()
        focus = QApplication.focusWidget()
        if image.isNull():
            if hasattr(focus, "paste"):
                focus.paste()
            return
        self.identify_image(image=image)

    def search_dataset(self, start=None, query=None):
        """Buscador único: datasets locales al instante y, con el mismo nombre, las acciones de internet."""
        from windows.buscar_dataset import BuscarDialog

        def cargar(entry):
            self.load_folder(self.trainer.carpeta(entry["id"]))

        def crear(name, count):
            try:
                self.trainer.encolar(name, count, "pc", self.auto_portrait, retrato_nuevo=self.new_portrait(),
                                     diseno=self.auto_design)
            except ValueError as error:
                QMessageBox.warning(self, "Crear LoRA", str(error))
                return
            self.set_portrait("auto", "")
            self.set_design([])
            self.refresh()

        def crear_varias(names, count):
            """Varias LoRA a la cola de una vez (personajes de una imagen grupal o de varias imágenes). Devuelve
            los que no entraron con el motivo, para mostrarlos juntos."""
            fallidos = []
            for name in names:
                try:
                    self.trainer.encolar(name, count, "pc", retrato_nuevo=self.new_portrait())
                except ValueError as error:
                    fallidos.append(f"{name}: {error}")
            self.refresh()
            return fallidos

        def identificar(data, done):
            self.studio.request("/api/entrenar/identificar", done, raw=data, timeout=900_000)

        def borrar_varios(ids):
            borrados, fallidos = self.trainer.borrar_varios(ids)
            self.refresh()
            return borrados, fallidos, self.trainer.lista_datasets()

        actions = {"cargar": cargar, "crear": crear, "crear_varias": crear_varias, "imagenes": self.web_dataset,
                   "serie": lambda name: self.pick_from_series(name), "identificar": identificar,
                   "borrar_varios": borrar_varios}
        try:
            sets = self.trainer.lista_datasets()
        except OSError:
            sets = []
        dialog = BuscarDialog(self, self.name.text().strip() if query is None else query, sets,
                              lambda: [entry["nombre"] for entry in self.library.characters()], actions,
                              self.auto_count.value())
        dialog.cantidad.valueChanged.connect(self.auto_count.setValue)   # la del buscador también se recuerda
        if start:
            QTimer.singleShot(0, lambda: start(dialog))
        dialog.exec()

    def web_dataset(self, name, count=30):
        """Dataset desde cero con imágenes de internet (puente /api/entrenar/web)."""
        name = " ".join(str(name or "").split())
        if not name:
            return
        self.web_button.setEnabled(False)
        self.web_button.setText("Buscando…")
        self.count.setText(f"Buscando imágenes de «{name}» en internet…")

        def done(ok, data):
            self.web_button.setEnabled(True)
            self.web_button.setText("Buscar")
            if not ok:
                QMessageBox.warning(self, "Imágenes de internet", data.get("error", "No se pudo buscar en internet."))
                self.show_count()
                return
            self.load_folder(self.trainer.datasets / data["id"])
            self.show_web_sources(data)
            self.fetch_base(name)
            serie = f" ({data['serie'].replace('_', ' ')})" if data.get("serie") else ""
            extra = (" También se buscó en " + ", ".join(data["otras_fuentes"]) + "."
                     if data.get("otras_fuentes") else "")
            QMessageBox.information(self, "Imágenes de internet",
                                    f"Personaje: {data['personaje'].replace('_', ' ')}{serie}. "
                                    f"Se agregaron {data['agregadas']} imágenes con su descripción al dataset "
                                    f"«{data['id']}».{extra} Revisalas y borrá las que no sirvan antes de entrenar; "
                                    "podés volver a buscar para sumar más.")

        self.studio.request("/api/entrenar/web", done, {"consulta": name, "cantidad": count}, timeout=900_000)

    def show_web_sources(self, data):
        from html import escape
        official = data.get("ficha_oficial")
        links = ((official or data.get("buscar_ficha"), "Ficha oficial" if official else "Buscar ficha oficial"),
                 (data.get("pinterest"), "Buscar en Pinterest"))
        self.web_sources.setText(" · ".join(f'<a href="{escape(url, quote=True)}">{title}</a>'
                                             for url, title in links if url))

    def fetch_base(self, name):
        """Completa la descripción base con los rasgos del personaje en Danbooru (puente /api/entrenar/rasgos)."""
        name = " ".join(str(name or "").replace("_", " ").split())
        if self.base_touched or not name or name == self.base_query:
            return
        self.base_query = name
        self.base_status.setText(f"Buscando en internet los rasgos de «{name}»…")

        def done(ok, data):
            if name != self.base_query or self.base_touched:
                return
            if ok:
                self.show_web_sources(data)
            if not ok or not data.get("descripcion"):
                self.base_query = ""
                self.base_status.setText(data.get("error") or f"No hay suficientes referencias de «{name}» para sugerir rasgos.")
                return
            self.base_text.setText(data["descripcion"])
            serie = f" ({data['serie'].replace('_', ' ')})" if data.get("serie") else ""
            traje = f", traje oficial {data['traje'].replace('_', ' ')}" if data.get("traje") else ""
            fuentes = "; ".join(data.get("fuentes") or []) or "Danbooru"
            aviso = (" Las fuentes no coinciden en los colores: revisá la descripción."
                     if data.get("coinciden") is False else "")
            self.base_status.setText(f"Ficha de {data['personaje'].replace('_', ' ')}{serie}{traje}, corroborada con "
                                     f"{data.get('referencias', 0)} imágenes del diseño original ({fuentes}).{aviso}")

        self.studio.request("/api/entrenar/rasgos", done, {"consulta": name}, timeout=20_000)

    # Entrenamiento ------------------------------------------------------------------------------
    def problems(self):
        return self.trainer.problemas(self.folder.text(), self.name.text(), self.trigger.text())

    def options(self):
        return {"carpeta": self.folder.text(), "nombre": self.name.text(), "disparador": self.trigger.text(),
                "base": self.base_text.text(), "pasos": self.steps.value(), "rango": self.rank.currentData(),
                "lr": self.lr.value(), "resolucion": self.resolution.currentData(),
                "descarga": self.offload.isChecked(), "ficha": self.character.currentData() or "",
                "fuerza": self.strength.value(), "origen": "pc", "retrato": self.portrait_name,
                "retrato_nuevo": self.new_portrait()}

    def start(self):
        self.save_caption(quiet=True)
        options = self.options()
        try:
            try:
                self.trainer.iniciar(options)
            except Existe as question:
                if QMessageBox.question(self, "Entrenar LoRA", str(question)) != QMessageBox.StandardButton.Yes:
                    return
                self.trainer.iniciar({**options, "reemplazar": True})
        except ValueError as error:
            QMessageBox.warning(self, "Entrenar LoRA", str(error))
            return
        self.preferences.setValue("entrenar/base", self.base_text.text().strip())
        self.set_portrait("manual", "")
        self.log.clear()
        self.refresh()

    def toggle_pause(self):
        estado = self.trainer.pausar(not self.paused)
        if not estado.get("ok"):
            QMessageBox.information(self, "Entrenar LoRA", estado.get("error") or "No hay nada para pausar.")
        self.refresh()

    def show_pause(self, paused, active):
        self.paused = paused
        for widget in (self.running_pause, self.pause_button):
            widget.setText("Reanudar" if paused else "Pausar")
            widget.setIcon(glyph_icon(ICONS["play" if paused else "pause"]))
            widget.setEnabled(active or paused)

    def stop(self, everything=False):
        question = ("¿Cancelar el entrenamiento en curso y todos los que están en cola? Se pierde lo entrenado."
                    if everything else "¿Cancelar el entrenamiento en curso? Se pierde lo entrenado; "
                    "lo que esté en cola sigue después.")
        if QMessageBox.question(self, "Entrenar LoRA", question) != QMessageBox.StandardButton.Yes:
            return
        self.trainer.cancelar(everything)
        self.refresh()

    def remove_from_queue(self):
        """Diálogo con una casilla por pedido (el que se prepara y los que esperan) y «borrar las imágenes»."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox
        auto = self.trainer.estado_auto()
        pedidos = ([auto["actual"]["consulta"]] if auto.get("actual") else []) + list(auto.get("pedidos") or [])
        if not pedidos:
            QMessageBox.information(self, "Entrenar LoRA", "La cola automática está vacía.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Quitar de la cola automática")
        layout = QVBoxLayout(dialog)
        layout.addWidget(label("Tildá los que no querías. El entrenamiento que ya corre no se toca.", "muted", True))
        casillas = []
        for i, consulta in enumerate(pedidos):
            texto = consulta + ("  · preparándose" if i == 0 and auto.get("actual") else "")
            casilla = QCheckBox(texto)
            casillas.append((casilla, consulta))
            layout.addWidget(casilla)
        borrar = QCheckBox("Borrar también las imágenes que ya bajó")
        borrar.setChecked(True)
        layout.addWidget(borrar)
        botones = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        botones.button(QDialogButtonBox.StandardButton.Ok).setText("Quitar")
        botones.accepted.connect(dialog.accept)
        botones.rejected.connect(dialog.reject)
        layout.addWidget(botones)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        for casilla, consulta in casillas:
            if casilla.isChecked():
                try:
                    self.trainer.quitar_de_cola(consulta, borrar.isChecked())
                except ValueError:
                    pass   # ya había salido de la cola
        self.refresh()

    def show_log(self, lines):
        joined = "\n".join(lines)
        if joined != self.log.toPlainText():
            self.log.setPlainText(joined)
            self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def open_sample(self):
        path = self.trainer.muestra()
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def show_sample(self, visible):
        path = self.trainer.muestra() if visible else None
        key = (str(path), path.stat().st_mtime) if path else None
        if key != self.sample_key:
            self.sample_key = key
            if path and hasattr(self, "tests"):
                QTimer.singleShot(0, self.fill_tests)   # terminó una LoRA: su prueba entra primera en la lista
            if path:
                reader = QImageReader(str(path))
                size = reader.size()
                if size.isValid():
                    reader.setScaledSize(size.scaled(QSize(420, 300), Qt.AspectRatioMode.KeepAspectRatio))
                self.sample.setPixmap(QPixmap.fromImage(reader.read()))
            self.choose_button.setVisible(bool(path) and bool(self.trainer.comparacion()))
        self.sample.setVisible(bool(path))

    def refresh(self):
        self.trainer.finalizar(self.library, self.studio.load_catalog)
        self.sola += 1
        if self.sola % 20 == 0:   # cada medio minuto: retomar lo que se cortó y, de noche, renovar las LoRA viejas
            try:
                self.trainer.reintentar_cortado() or self.trainer.mejorar_solas(self.library)
            except (OSError, ValueError):
                pass
        state = self.trainer.estado()
        info, result = state["trabajo"], state["resultado"]
        running = state["corriendo"]
        self.show_running(state)
        self.show_auto(state.get("automatico"))
        self.show_gemini()
        self.show_model()
        self.show_video(state.get("video"))
        elegida = (state.get("automatico") or {}).get("cantidad_imagenes")
        if isinstance(elegida, int) and elegida != self.auto_count.value() and not self.auto_count.hasFocus():
            self.auto_count.setValue(elegida)   # la eligió el celular
        self.start_button.setEnabled(not running)
        auto = state.get("automatico") or {}
        self.stop_button.setEnabled(running or bool(auto.get("actual")))
        self.show_pause(bool(state.get("pausado")), running or bool(auto.get("actual")))
        self.stop_all_button.setEnabled(running or bool(auto.get("actual")) or bool(auto.get("cola")))
        self.remove_button.setEnabled(bool(auto.get("actual")) or bool(auto.get("cola")))
        if state["registro"]:
            self.show_log(state["registro"])
        self.show_sample(not running and bool(state.get("muestra")))
        if running:
            name = state.get("nombre") or "LoRA"
            origin = " (enviado desde el celular)" if (info or {}).get("origen") == "celular" else ""
            self.dot.set_state("busy")
            fase = state.get("fase")
            if fase:
                # Toda la tarea en una barra: dataset, imágenes, codificar, cargar, pasos, guardar y calibrar.
                self.bar.setRange(0, 1000)
                self.bar.setValue(round(fase["pct"] * 10))
                self.bar.setFormat(f"Fase {fase['n']} de {fase['de']} · %p %")
                self.status.setText(f"«{name}» · {fase['texto']}")
            if state.get("total"):
                step, total = state["paso"], state["total"]
                if not fase:
                    self.bar.setRange(0, total)
                    self.bar.setValue(step)
                    self.bar.setFormat("%p %")
                    self.status.setText(f"Entrenando «{name}» · {step}/{total} ({step * 100 // max(1, total)} %)")
                remaining = f" · quedan unos {state['restante_min']} min" if state.get("restante_min") else ""
                loss = f"Pérdida {state['perdida']}" if state.get("perdida") else "Entrenando"
                self.detail.setText(loss + remaining + origin + ". La generación queda pausada hasta que termine.")
            elif state.get("terminando"):
                self.detail.setText("La LoRA ya está guardada: se prueba a varias fuerzas en 3 escenas para elegir la "
                                    "que no quema la imagen, y se guarda la muestra." + origin)
            elif fase:
                self.detail.setText("Antes de los pasos: se revisa el dataset, se preparan y codifican las imágenes "
                                    "y se carga Anima Base." + origin)
            else:
                self.bar.setRange(0, 0)
                self.status.setText(f"Preparando «{name}»…")
                self.detail.setText("Liberando la GPU, codificando imágenes y cargando Anima Base." + origin)
            return
        self.bar.setRange(0, 1000)
        self.bar.setFormat("%p %")
        if not info or not result:
            self.dot.set_state("off")
            self.bar.setValue(0)
            self.status.setText("Listo para entrenar.")
            self.detail.setText(self.problems() or "Todo listo. Tocá Entrenar.")
            return
        if result.get("ok"):
            self.dot.set_state("ok")
            self.bar.setValue(1000)
            minutes = max(1, round((result.get("segundos") or 0) / 60))
            self.status.setText(f"«{info['nombre']}» lista · {result.get('pasos')} pasos en {minutes} min")
            extra = f" Pérdida media final {result['perdida']}." if result.get("perdida") is not None else ""
            if result.get("fuerza") is not None:
                extra += f" Fuerza calibrada {result['fuerza']:.2f}."
            notes = " ".join(result.get("notas") or [])
            self.detail.setText(f"Guardada como {info['archivo']}. Disparador: {info['disparador']}."
                                f"{extra} {info.get('asignacion') or ''} {notes}".strip())
        else:
            self.dot.set_state("error")
            self.bar.setValue(0)
            self.status.setText(f"«{info['nombre']}» no se terminó")
            self.detail.setText(result.get("error") or "Error desconocido.")
