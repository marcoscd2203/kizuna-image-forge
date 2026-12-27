"""Configuración guardada por modelo, con los valores recomendados de su perfil."""
import json

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QPlainTextEdit,
                               QSpinBox, QVBoxLayout, QWidget)

from puente.perfiles import PROFILES, SAMPLERS, SCHEDULERS, SIZES, profile_key
from windows.ui import button, field, label, row

DEFAULT_SIZE = {"anima": "retrato"}


def recommended(model):
    key = model.get("perfil") or profile_key(model["familia"], model["nombre"])
    profile = PROFILES[key]
    return dict(perfil=key, pasos=profile["pasos"], cfg=profile["cfg"], sampler=profile["sampler"],
                scheduler=profile["scheduler"], tamano=DEFAULT_SIZE[model["familia"]], calidad=True,
                clasificacion=True,                 negativo=profile["negativo"])


class ModelSettings(QObject):
    changed = Signal(str)

    def __init__(self, preferences):
        super().__init__()
        self.preferences = preferences
        try:
            self.data = json.loads(preferences.value("modelos/config", "{}", type=str))
        except ValueError:
            self.data = {}

    def get(self, model):
        values = recommended(model)
        saved = self.data.get(model["nombre"], {})
        values.update({key: value for key, value in saved.items() if key in values and key != "perfil"})
        return values

    def is_custom(self, model):
        return model["nombre"] in self.data

    def configured(self, name):
        return name in self.data

    def set(self, model, values):
        self.data[model["nombre"]] = {key: values[key] for key in
                                      ("pasos", "cfg", "sampler", "scheduler", "tamano", "calidad",
                                       "clasificacion", "negativo")}
        self.save(model["nombre"])

    def reset(self, model):
        self.data[model["nombre"]] = {key: value for key, value in recommended(model).items() if key != "perfil"}
        self.save(model["nombre"])

    def save(self, name):
        self.preferences.setValue("modelos/config", json.dumps(self.data, ensure_ascii=False))
        self.preferences.sync()
        self.changed.emit(name)


def model_title(model):
    name = model["nombre"].rsplit("/", 1)[-1]
    for suffix in (".safetensors", ".ckpt", ".gguf"):
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)]
    return name


class ModelEditor(QWidget):
    """Edita la configuración recomendada de un modelo."""
    saved = Signal()

    def __init__(self, settings, compact=False):
        super().__init__()
        self.settings = settings
        self.model = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        self.title = label("Elegí un modelo", "h2")
        self.badge = label("", "badge")
        layout.addLayout(row(self.title, self.badge, None))
        self.note = label("", "hint", True)
        layout.addWidget(self.note)
        self.steps = QSpinBox(minimum=1, maximum=150)
        self.cfg = QDoubleSpinBox(minimum=0, maximum=30, singleStep=0.5, decimals=1)
        self.sampler = QComboBox()
        self.sampler.addItems(SAMPLERS)
        self.scheduler = QComboBox()
        self.scheduler.addItems(SCHEDULERS)
        self.size_box = QComboBox()
        for key, name, _, _ in SIZES:
            self.size_box.addItem(name, key)
        self.quality = QCheckBox("Agregar etiquetas de calidad")
        self.quality.setToolTip("Suma al prompt las etiquetas de calidad recomendadas para este perfil")
        self.rating = QCheckBox("Agregar «general» si el prompt no trae clasificación")
        self.rating.setToolTip("Evita contenido explícito no pedido. No se agrega si el prompt ya trae una "
                               "clasificación (safe, general, sensitive, nsfw, explicit…) o etiquetas explícitas.")
        self.negative = QPlainTextEdit()
        self.negative.setFixedHeight(56 if compact else 78)
        for widget in (self.steps, self.cfg, self.sampler, self.scheduler, self.size_box):
            widget.setMinimumHeight(34)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        if compact:
            grid.addLayout(field("Pasos", self.steps), 0, 0)
            grid.addLayout(field("CFG", self.cfg), 0, 1)
            grid.addLayout(field("Sampler", self.sampler), 1, 0)
            grid.addLayout(field("Scheduler", self.scheduler), 1, 1)
            grid.addLayout(field("Proporción inicial", self.size_box), 2, 0, 1, 2)
        else:
            grid.addLayout(field("Pasos", self.steps), 0, 0)
            grid.addLayout(field("CFG", self.cfg), 0, 1)
            grid.addLayout(field("Proporción inicial", self.size_box), 0, 2)
            grid.addLayout(field("Sampler", self.sampler), 1, 0)
            grid.addLayout(field("Scheduler", self.scheduler), 1, 1)
        layout.addLayout(grid)
        layout.addWidget(self.quality)
        layout.addWidget(self.rating)
        layout.addLayout(field("Negativo recomendado", self.negative))
        self.reset_button = button("Recomendados", "refresh", "ghost")
        self.save_button = button("Guardar", "save", "accent")
        self.status = label("", "faint", True)
        layout.addLayout(row(self.status, self.reset_button, self.save_button, grow=0))
        self.reset_button.clicked.connect(self.reset)
        self.save_button.clicked.connect(self.save)
        self.setEnabled(False)

    def load(self, model):
        self.model = model
        self.setEnabled(model is not None)
        if model is None:
            self.title.setText("Elegí un modelo")
            self.badge.setText("")
            self.note.setText("")
            return
        values = self.settings.get(model)
        profile = PROFILES[values["perfil"]]
        self.title.setText(model_title(model))
        self.badge.setText(profile["nombre"])
        self.note.setText(profile["nota"])
        self.show_values(values)
        self.status.setText("Configuración guardada" if self.settings.is_custom(model) else "Usando los valores recomendados")

    def show_values(self, values):
        self.steps.setValue(values["pasos"])
        self.cfg.setValue(values["cfg"])
        self.sampler.setCurrentText(values["sampler"])
        self.scheduler.setCurrentText(values["scheduler"])
        self.size_box.setCurrentIndex(max(0, self.size_box.findData(values["tamano"])))
        self.quality.setChecked(values["calidad"])
        self.rating.setChecked(values["clasificacion"])
        self.negative.setPlainText(values["negativo"])

    def values(self):
        return dict(pasos=self.steps.value(), cfg=self.cfg.value(), sampler=self.sampler.currentText(),
                    scheduler=self.scheduler.currentText(), tamano=self.size_box.currentData(),
                    calidad=self.quality.isChecked(),
                    clasificacion=self.rating.isChecked(), negativo=self.negative.toPlainText().strip())

    def reset(self):
        if self.model:
            self.show_values(recommended(self.model))
            self.status.setText("Valores recomendados sin guardar")

    def save(self):
        if self.model:
            self.settings.set(self.model, self.values())
            self.status.setText("Configuración guardada")
            self.saved.emit()
