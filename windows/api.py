"""Cliente del puente local compartido por todas las páginas del escritorio."""
import json
import time

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

BUSY = ("en_cola", "generando", "cancelando")


class Studio(QObject):
    state_changed = Signal(dict)     # respuesta de /api/estado
    motor_changed = Signal(str)      # apagado, iniciando, administrado, externo, fallo
    models_changed = Signal(list)
    loras_changed = Signal(list)
    image_ready = Signal(bytes, dict)
    job_finished = Signal(dict)

    def __init__(self, key, port=8870, parent=None):
        super().__init__(parent)
        self.key = key or ""
        self.base = f"http://127.0.0.1:{port}"
        self.network = QNetworkAccessManager(self)
        self.state = {}
        self.motor = "desconocido"
        self.online = False
        self.models = []
        self.loras = []
        self.polling = False
        self.loading = False
        self.image_id = None
        self.fetched = set()
        self.finished_id = None
        self.job_started = None
        self.timer = QTimer(self, interval=1200)
        self.timer.timeout.connect(self.poll)

    def start(self):
        self.timer.start()
        self.poll()

    def request(self, path, done, body=None, binary=False, timeout=12_000, raw=None):
        request = QNetworkRequest(QUrl(self.base + path))
        request.setRawHeader(b"X-Studio-Key", self.key.encode())
        request.setTransferTimeout(timeout)
        if raw is not None:
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/octet-stream")
            reply = self.network.post(request, bytes(raw))
        elif body is None:
            reply = self.network.get(request)
        else:
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
            reply = self.network.post(request, json.dumps(body).encode())

        def finished():
            ok = reply.error() == QNetworkReply.NetworkError.NoError
            data = bytes(reply.readAll())
            if not binary or not ok:
                try:
                    data = json.loads(data) if data else {}
                except ValueError:
                    data = {}
                if not isinstance(data, dict):
                    data = {}
            reply.deleteLater()
            done(ok, data)

        reply.finished.connect(finished)

    def training(self):
        """Texto del entrenamiento de LoRA en curso («Miku_V6_Anima · 389/1280 (30 %)») o "" si no hay."""
        data = self.state.get("entrenando") if isinstance(self.state, dict) else None
        if not isinstance(data, dict):
            return ""
        name = str(data.get("nombre") or "LoRA")
        step, total = data.get("paso"), data.get("total")
        if isinstance(step, int) and isinstance(total, int) and total > 0:
            return f"{name} · {step}/{total} ({step * 100 // total} %)"
        return name

    def poll(self):
        if self.polling:
            return
        self.polling = True
        self.request("/api/estado", self.receive_state, timeout=6000)

    def receive_state(self, ok, data):
        self.polling = False
        online = ok and data.get("motor", False)
        motor = data.get("modo_motor", "desconocido") if ok else "desconocido"
        job = data.get("trabajo", {}) if online else {}
        data["trabajo"] = job
        if job.get("estado") in BUSY and self.job_started is None:
            self.job_started = time.monotonic()
        if job.get("estado") not in BUSY:
            self.job_started = None
        self.state = data
        if motor != self.motor:
            self.motor = motor
            self.motor_changed.emit(motor)
        if online and not self.online:
            self.load_catalog()
        if not online and self.online:
            self.models, self.loras = [], []
            self.models_changed.emit([])
            self.loras_changed.emit([])
        self.online = online
        self.state_changed.emit(data)
        identifier = job.get("id")
        if job.get("estado") in ("completada", "cancelada", "error") and identifier != self.finished_id:
            self.finished_id = identifier
            self.job_finished.emit(job)
        # Lote: cada imagen se pide apenas termina, en orden, sin saltear ninguna aunque terminen dos juntas.
        images, seeds = job.get("imagenes") or ([job["imagen"]] if job.get("imagen") else []), job.get("semillas") or []
        if identifier and self.image_id != identifier:
            self.image_id, self.fetched = identifier, set()
            if job.get("estado") not in BUSY:
                # Lote que ya había terminado al abrir: solo se muestra la última imagen.
                done = [i for i, picture in enumerate(images) if picture]
                self.fetched.update(done[:-1])
        for index, picture in enumerate(images):
            if not picture or index in self.fetched:
                continue
            self.fetched.add(index)
            single = dict(job, imagen=picture, semilla=seeds[index] if index < len(seeds) else job.get("semilla"),
                          indice_lote=index)

            def image(ok, payload, single=single, index=index):
                if ok:
                    self.image_ready.emit(payload, single)
                else:
                    self.fetched.discard(index)

            self.request(f"/api/imagen?i={index}" if job.get("imagenes") else "/api/imagen", image, binary=True,
                         timeout=30_000)

    def elapsed(self):
        return 0 if self.job_started is None else time.monotonic() - self.job_started

    def busy(self):
        return self.state.get("trabajo", {}).get("estado") in BUSY

    def load_catalog(self):
        if self.loading:
            return
        self.loading = True

        def models(ok, data):
            self.loading = False
            if ok:
                self.models = data.get("modelos", [])
                self.models_changed.emit(self.models)

        def loras(ok, data):
            if ok:
                self.loras = data.get("loras", [])
                self.loras_changed.emit(self.loras)

        self.request("/api/modelos", models)
        self.request("/api/loras", loras)

    def generate(self, body, done):
        self.request("/api/generar", lambda ok, data: (done(ok, data), self.poll()), body)

    def cancel(self, done=None):
        self.request("/api/detener", lambda ok, data: (done and done(ok, data), self.poll()), {})

    def motor_action(self, name, body, done):
        self.request("/api/motor/" + name, lambda ok, data: (done(ok, data), self.poll()), body,
                     timeout=20_000)
