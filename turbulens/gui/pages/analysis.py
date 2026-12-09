# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Páginas del flujo de análisis (compartidas por los dos modos)."""

from __future__ import annotations

import math
import os
import threading
import time

import numpy as np
from PySide6.QtCore import QObject, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QProgressBar,
    QSizePolicy, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ... import charts
from ...core import pipeline
from ...core.detect import config_for_radius, detect_pairs, estimate_spot_size
from ...core.dimm import quality_label
from ...core.export import CHART_FORMATS, DATA_FORMATS, REPORT_FORMATS, export_analysis, export_history_table
from ...core.video import VideoError, file_dialog_filter
from ...core.writers import FORMATS, estimate_bytes
from ... import reports
from ..canvas import RoiCanvas, Timeline, fmt_time, to_qimage
from ..theme import theme
from ..widgets import LENGTH_CM, LENGTH_MM, LENGTH_UM, SENSOR_MM, WAVE_NM, DecSpin, UnitSpin, AUTO_NAME_NOTE, ask, ask_text, choose_file, choose_folder, free_base, notify, speed_combo, transport_buttons, Card, ChipGroup, HelpButton, Kpi, button, hbox, label
from .base import Page
from ...i18n import integer, localize_number_text, num, tr


def fnum(v, d=2, unit=""):
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "—"
    s = num(v, d)
    return s + unit


def miles(n) -> str:
    return integer(n)


def human_bytes(b: float) -> str:
    if b >= 1e9:
        return fnum(b / 1e9, 2, " GB")
    if b >= 1e6:
        return fnum(b / 1e6, 1, " MB")
    return fnum(max(b, 1e3) / 1e3, 0, " kB")


def _fixed(w):
    """Un botón que no se estira para llenar la fila."""
    w.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    return w


def nav_row(back=None, nxt=None):
    row = QHBoxLayout()
    if back:
        row.addWidget(button(back[0], slot=back[1]))
    row.addStretch(1)
    if nxt:
        row.addWidget(button(nxt[0], "primary", slot=nxt[1]))
    return row


# =============================================================================
RECENT_KEY = "videos_recientes"
RECENT_MAX = 5
RECORD_TIPS = (
    "<ul style='margin-left:-16px'>"
    "<li>Con la máscara puesta, desenfoca un poco el telescopio hasta ver <b>dos puntos</b> pequeños y separados.</li>"
    "<li>Graba de <b>20 a 60 segundos</b> sin tocar el telescopio.</li>"
    "<li>Usa la exposición más corta que puedas (<b>1/250 s</b> o menos) y muchos cuadros por segundo: así el video "
    "congela la turbulencia.</li>"
    "<li>Si los puntos se ven blancos y planos, la cámara satura: baja la ganancia o la exposición.</li>"
    "<li>Si tu cámara lo permite, graba sin compresión (SER o AVI sin pérdida).</li></ul>")


def recent_videos(settings) -> list[str]:
    """Videos abiertos hace poco que todavía existen (el más reciente primero)."""
    raw = settings.value(RECENT_KEY, "") or ""
    items = raw if isinstance(raw, list) else str(raw).split("\n")
    return [p for p in items if p and os.path.isfile(p)][:RECENT_MAX]


def remember_video(settings, path: str) -> None:
    raw = settings.value(RECENT_KEY, "") or ""
    items = raw if isinstance(raw, list) else str(raw).split("\n")
    norm = os.path.normcase(os.path.abspath(path))
    items = [path] + [p for p in items if p and os.path.normcase(os.path.abspath(p)) != norm]
    settings.setValue(RECENT_KEY, "\n".join(items[:12]))


def look_message(look: dict, pal: dict) -> str:
    """Lo que dice el primer cuadro del video, en una o dos frases con color."""
    if not look:
        return ""
    if not look.get("found"):
        return (f"<b style='color:{pal['warn']}'>⚠ " + tr("No se ve la imagen doble en el primer cuadro.") + "</b> "
                + tr("Puede que el video empiece sin la estrella o que esté demasiado desenfocado. En «Recorte y tramo» "
                     "busca un cuadro donde se vean los dos puntos."))
    if look.get("saturated"):
        return (f"<b style='color:{pal['warn']}'>⚠ " + tr("La estrella satura la cámara.") + "</b> "
                + tr("Algunos píxeles llegan al máximo ({}): los centroides pierden precisión. Si puedes, graba con "
                     "menos ganancia o exposición.").format(miles(look.get("full", 0))))
    snr = look.get("snr", float("nan"))
    if math.isfinite(snr) and snr < 20:
        return (f"<b style='color:{pal['warn']}'>⚠ " + tr("La estrella se ve débil") + "</b> "
                + tr("(señal/ruido ≈ {}). La medición será más ruidosa; si puedes, sube la ganancia.").format(fnum(snr, 0)))
    return (f"<b style='color:{pal['good']}'>✓ " + tr("Se ve la imagen doble.") + "</b> "
            + tr("Separación entre los dos puntos ≈ {} px; señal/ruido ≈ {}.").format(fnum(look.get("sep"), 1),
                                                                                     fnum(snr, 0)))


class VideoPage(Page):
    title = "Cargar video"
    subtitle = "MOV, MP4, AVI, MKV, WMV, MTS, WebM, SER, FITS y muchos más formatos"

    def __init__(self, main):
        super().__init__(main)
        self.setAcceptDrops(True)
        self.lay.addWidget(self.edu_tip(
            "<b>¿Qué vas a hacer?</b> Un video es una serie de fotos muy rápidas («cuadros»). "
            "La app mide cada cuadro por separado y después usa estadística para resumir miles de mediciones en un número: el seeing."))
        from ..widgets import DropZone

        self.drop = DropZone("Suelta tu video aquí", "o haz clic para buscarlo en tu computador",
                             "El video no se copia: se lee directamente desde su carpeta.")
        self.drop.clicked.connect(self.pick)
        self.recent_card = Card("Videos recientes")
        self.recent_lay = QVBoxLayout()
        self.recent_lay.setSpacing(6)
        self.recent_card.add(self.recent_lay)
        self.recent_card.lay.addStretch(1)
        tips = Card("Consejos para grabar")
        tips.add(label(RECORD_TIPS, wrap=True, rich=True))
        tips.lay.addStretch(1)
        below = QHBoxLayout()
        below.setSpacing(16)
        below.addWidget(self.recent_card, 3)
        below.addWidget(tips, 2)
        self.empty = QWidget()
        self.empty.setObjectName("transparent")
        el = QVBoxLayout(self.empty)
        el.setContentsMargins(0, 0, 0, 0)
        el.setSpacing(16)
        el.addWidget(self.drop)
        el.addLayout(below)

        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(420, 236)
        # Sin depender del tamaño de la imagen puesta: si no, cada imagen nueva agrandaría el recuadro.
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.preview.setStyleSheet("background: #000; border-radius: 12px;")
        self.preview.installEventFilter(self)  # la imagen se vuelve a escalar cada vez que cambia el tamaño del recuadro
        self.info_card = Card("Información del video")
        self.info_grid = QGridLayout()
        self.info_grid.setHorizontalSpacing(16)
        self.info_grid.setVerticalSpacing(6)
        self.info_card.add(self.info_grid)
        self.look_box = Card(kind="soft", margins=(12, 10, 12, 10))
        self.look_lbl = label("", wrap=True, rich=True)
        self.look_box.add(label("Primer vistazo", "small"), self.look_lbl)
        self.info_card.add(self.look_box)
        self.info_card.lay.addStretch(1)
        self.info_card.add(hbox(button("Cambiar video", slot=self.pick), "stretch",
                                button("Siguiente: recorte y tramo →", "primary", slot=lambda: self.main.go("region"))))
        self.info_card.setMinimumWidth(320)
        self.loaded = QWidget()
        self.loaded.setObjectName("transparent")
        row = QHBoxLayout(self.loaded)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        row.addWidget(self.preview, 3)
        row.addWidget(self.info_card, 2)
        self.lay.addWidget(self.empty)
        self.lay.addWidget(self.loaded)
        self.lay.addStretch(1)

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()
            self.drop.set_active(True)

    def dragLeaveEvent(self, ev):
        self.drop.set_active(False)
        super().dragLeaveEvent(ev)

    def dropEvent(self, ev):
        self.drop.set_active(False)
        urls = ev.mimeData().urls()
        if urls:
            self.open(urls[0].toLocalFile())

    def pick(self):
        path = choose_file(self, "Elegir video", file_dialog_filter())
        if path:
            self.open(path)

    def open(self, path: str):
        if not self.main.keep_unsaved(self.s, "antes de abrir otro video"):
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.s.open_video(path)
        except (VideoError, Exception) as exc:
            QApplication.restoreOverrideCursor()
            notify(self, "No se pudo abrir el video", str(exc), "warning")
            return
        QApplication.restoreOverrideCursor()
        remember_video(self.main.settings, path)
        self.refresh()

    def _fill_recent(self):
        while self.recent_lay.count():
            it = self.recent_lay.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
            elif it.layout():
                while it.layout().count():
                    w = it.layout().takeAt(0).widget()
                    if w:
                        w.hide()
                        w.deleteLater()
        paths = recent_videos(self.main.settings)
        self.recent_card.setVisible(bool(paths))
        for path in paths:
            try:
                st = os.stat(path)
                meta = f"{human_bytes(st.st_size)} · {time.strftime('%Y-%m-%d', time.localtime(st.st_mtime))}"
            except OSError:
                meta = ""
            b = button(os.path.basename(path), "recent", slot=lambda *_, p=path: self.open(p), tip=path)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.recent_lay.addLayout(hbox(b, 1, label(meta, "small")))

    def refresh(self):
        has = self.s.info is not None
        self.empty.setVisible(not has)
        self.loaded.setVisible(has)
        if not has:
            self._fill_recent()
            return
        i = self.s.info
        self._pal_name = theme.pal["name"]
        self.look_lbl.setText(look_message(getattr(self.s, "look", None), theme.pal))
        self.look_box.setVisible(bool(getattr(self.s, "look", None)))
        if getattr(self, "_shown_info", None) is i:
            self._show_preview()
            return
        self._shown_info = i
        while self.info_grid.count():
            it = self.info_grid.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        rows = [
            ("Archivo", i.name), ("Formato", f"{i.codec} · {i.container.split(',')[0].upper()}"),
            ("Resolución", f"{i.width} × {i.height} px"), ("Cuadros por segundo", fnum(i.fps, 2)),
            ("Cuadros", miles(i.n_frames)), ("Duración", fmt_time(i.duration)),
            ("Profundidad", f"{i.bit_depth} bits"), ("Tamaño", human_bytes(i.size_bytes)),
        ]
        for r, (k, v) in enumerate(rows):
            self.info_grid.addWidget(label(k, "muted"), r, 0)
            lv = label(v, "mono", wrap=True)
            self.info_grid.addWidget(lv, r, 1)
        self._show_preview()

    def on_theme(self, pal):
        if self.s.info is not None and getattr(self, "_pal_name", None) != pal["name"]:
            self._pal_name = pal["name"]
            self.look_lbl.setText(look_message(getattr(self.s, "look", None), pal))
            self._show_preview()

    def _show_preview(self):
        arr = self.s.frame_image(0)
        if arr is None:
            return
        pm = QPixmap.fromImage(to_qimage(arr)).scaled(self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        look = getattr(self.s, "look", None)
        if look and look.get("found") and pm.width() > 0:
            pm = self._mark_pair(pm, arr, look)
        self.preview.setPixmap(pm)

    def _mark_pair(self, pm: QPixmap, arr, look: dict) -> QPixmap:
        """Un anillo sobre la imagen doble y, en la esquina, la estrella ampliada."""
        from PySide6.QtCore import QPointF, QRectF
        from PySide6.QtGui import QColor, QPainter, QPen

        H, W = arr.shape[:2]
        k = pm.width() / W
        pal = theme.pal
        cx, cy, sep, rad = look["cx"], look["cy"], look.get("sep") or 0.0, max(look.get("r") or 1.0, 1.0)
        half = int(max(10, sep / 2 + 4 * rad + 4))
        x0, x1 = max(0, int(cx) - half), min(W, int(cx) + half + 1)
        y0, y1 = max(0, int(cy) - half), min(H, int(cy) + half + 1)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        ring = max(9.0, (sep / 2 + 3 * rad) * k)
        p.setPen(QPen(QColor(pal["accent"]), 2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx * k, cy * k), ring, ring)
        crop = arr[y0:y1, x0:x1]
        if crop.size >= 16:
            side = int(min(160, 0.45 * pm.height(), 0.45 * pm.width()))
            if side >= 60:
                img = to_qimage(crop).scaled(side, side, Qt.KeepAspectRatio, Qt.FastTransformation)
                box = QRectF(pm.width() - img.width() - 10, pm.height() - img.height() - 10, img.width(), img.height())
                p.drawImage(box.topLeft(), img)
                p.setPen(QPen(QColor(pal["accent"]), 2))
                p.drawRoundedRect(box.adjusted(-1, -1, 1, 1), 4, 4)
                p.setPen(QColor("#FFFFFF"))
                f = p.font()
                f.setPixelSize(11)
                f.setBold(True)
                p.setFont(f)
                p.drawText(box.adjusted(6, 4, -6, -4), Qt.AlignLeft | Qt.AlignTop,
                           "× " + num(img.width() / max(1, crop.shape[1]), 0))
        p.end()
        return pm

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent

        if obj is self.preview and ev.type() == QEvent.Resize and self.s.info is not None:
            if getattr(self, "_preview_size", None) != self.preview.size():
                self._preview_size = self.preview.size()
                QTimer.singleShot(0, self._show_preview)
        return super().eventFilter(obj, ev)


# =============================================================================
REGION_HELP = (
    "<b>Región (recorte)</b><br>La estrella ocupa unos pocos píxeles de la imagen. Guardar y medir solo esa zona hace "
    "los archivos cientos de veces más livianos y el análisis más rápido.<br><br>"
    "<b>Cómo se usa, como en Paint:</b><ul style='margin-left:-16px'>"
    "<li><b>Arrastra</b> en la imagen para dibujar una región nueva.</li>"
    "<li><b>Arrastra desde adentro</b> para moverla.</li>"
    "<li>Tira de los <b>cuadritos blancos</b> para cambiar su tamaño.</li>"
    "<li>Un <b>clic</b> la centra en ese punto.</li>"
    "<li><b>Rueda</b> del ratón: zoom. <b>Clic derecho</b> arrastrando: mover la vista.</li>"
    "<li>Teclado: flechas mueven 1 px; Mayús + flechas cambian el tamaño.</li></ul>"
    "Deja margen alrededor de los dos puntos: la turbulencia los hace moverse."
)
TRACK_HELP = (
    "<b>Seguir a la estrella</b><br>Si el telescopio no tiene motor de seguimiento, la estrella se desplaza por la imagen "
    "durante el video. Con esta opción:<ul style='margin-left:-16px'>"
    "<li>Antes de empezar, TurbuLENS ubica la estrella aunque la región haya quedado lejos de ella.</li>"
    "<li>La región se recentra <b>en cada cuadro</b>, así nunca se pierde la estrella y todas las imágenes guardadas "
    "quedan centradas en ella.</li>"
    "<li>Si la estrella desaparece unos cuadros (una nube, un golpe), se vuelve a buscar en todo el cuadro.</li></ul>"
    "Al reproducir el video aquí, la región sigue a la estrella en vivo."
)
AUTOSIZE_HELP = (
    "<b>Tamaño automático</b><br>Al procesar, TurbuLENS mide en los primeros cuadros la separación de los dos spots, su "
    "tamaño y cuánto se mueven, y ajusta el tamaño de la región para que quepan con margen para el fondo.<br><br>"
    "Así no falla si la región quedó muy pequeña (los spots se saldrían) ni pesa de más si quedó muy grande. "
    "Desactívalo solo si quieres un tamaño exacto."
)
TRAMO_HELP = (
    "<b>Tramo: la parte del video que se usa</b><br>Quita el inicio y el final si moviste el telescopio al grabar, y "
    "cualquier momento con nubes o golpes. Se recomiendan al menos 15 a 20 segundos estables.<br><br>"
    "<b>Línea de tiempo:</b> arrastra las barras de <b>Entrada</b> y <b>Salida</b>; haz clic en otro punto para ver ese cuadro."
    "<br><br><b>Botones:</b><ul style='margin-left:-16px'>"
    "<li><b>&lt;&lt;</b> y <b>&gt;&gt;</b> reproducen hacia atrás o hacia adelante a velocidad constante; la lista elige "
    "la velocidad respecto al video real (<b>1.0×</b> es la original). Presiónalos otra vez para detener.</li>"
    "<li><b>&lt;</b> y <b>&gt;</b> mueven exactamente un cuadro.</li>"
    "<li><b>[ Entrada</b> y <b>Salida ]</b> marcan el inicio y el fin del tramo en el cuadro que estás viendo.</li>"
    "<li><b>Ir a</b>: escribe un número de cuadro (por ejemplo 1820) o un tiempo (por ejemplo 01:05.5).</li></ul>"
    "Después de procesar, Resultados muestra si hubo golpes o ráfagas para ajustar el tramo."
)


class RegionPage(Page):
    title = "Recorte y tramo"
    subtitle = "Dónde mirar en cada cuadro y qué parte del video usar"
    # Con desplazamiento: en ventanas bajas la página se desplaza en vez de montar los textos sobre el video.
    scrollable = True


    def __init__(self, main):
        super().__init__(main)
        self.lay.setSpacing(10)
        self.lay.addWidget(self.edu_tip(
            "<b>Dos decisiones:</b> 1) la <b>región</b> que rodea a la estrella (los dos puntos brillantes) y 2) el "
            "<b>tramo</b> del video que vas a medir. Pulsa los botones <b>!</b> para ver cómo funciona cada control."))

        # Barra de la región (una sola línea)
        self.zoom_chips = ChipGroup([(str(z), f"{z}×") for z in (1, 2, 4, 8, 16)])
        self.zoom_chips.set_value("4")
        self.zoom_chips.changed.connect(self._zoom)
        self.size_box = QComboBox()
        self.size_box.addItem("Tamaño rápido…", None)
        for s in (48, 64, 96, 128, 192, 256):
            self.size_box.addItem(f"{s} × {s} px", s)
        self.size_box.addItem("Cuadro completo", 0)
        self.size_box.activated.connect(self._size)
        self.track = QCheckBox(tr("Seguir a la estrella"))
        self.track.setChecked(True)
        self.track.toggled.connect(self._track)
        self.auto_size = QCheckBox(tr("Tamaño automático"))
        self.auto_size.setChecked(True)
        self.auto_size.toggled.connect(self._auto_size)
        self.status = label("", "small")
        # Dos filas cortas: una sola fila no cabe en pantallas de 1366 px de ancho.
        bar = hbox(label("Región", "h2"), HelpButton(REGION_HELP), 10,
                   button("◎ Ajustar a la estrella", slot=self.autofit, tip="Busca la imagen doble y ajusta la región"),
                   self.size_box, "stretch", label("Zoom", "small"), self.zoom_chips, spacing=8)
        self.lay.addLayout(bar)
        self.lay.addLayout(hbox(self.track, 14, self.auto_size, HelpButton(TRACK_HELP + "<br><br>" + AUTOSIZE_HELP),
                                "stretch", spacing=8))

        # Lienzo + columna derecha
        self.canvas = RoiCanvas()
        self.canvas.roi_changed.connect(self._roi_from_canvas)
        side = QVBoxLayout()
        side.setSpacing(8)
        self.zoomview = QLabel()
        self.zoomview.setFixedSize(176, 176)
        self.zoomview.setAlignment(Qt.AlignCenter)
        self.zoomview.setStyleSheet("background:#000; border-radius:8px;")
        side.addWidget(label("Dentro de la región", "small"))
        side.addWidget(self.zoomview)
        self.status.setWordWrap(True)
        side.addWidget(self.status)
        g = QGridLayout()
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(4)
        self.spins = {}
        for i, (k, t) in enumerate((("x", "x"), ("y", "y"), ("w", "ancho"), ("h", "alto"))):
            sp = QSpinBox()
            sp.setRange(0, 20000)
            sp.setSuffix(" px")
            sp.editingFinished.connect(self._roi_from_spins)
            self.spins[k] = sp
            g.addWidget(label(t, "small"), i // 2 * 2, i % 2)
            g.addWidget(sp, i // 2 * 2 + 1, i % 2)
        side.addLayout(g)
        side.addStretch(1)
        sidew = QWidget()
        sidew.setObjectName("transparent")
        sidew.setLayout(side)
        sidew.setFixedWidth(208)
        mid = QHBoxLayout()
        mid.setSpacing(12)
        mid.addWidget(self.canvas, 1)
        mid.addWidget(sidew)
        self.lay.addLayout(mid, 1)

        # Tramo: línea de tiempo + controles en una línea
        self.timeline = Timeline()
        self.timeline.frame_changed.connect(self._frame_from_timeline)
        self.timeline.range_changed.connect(self._range_from_timeline)
        self.span_lbl = label("", "small")
        self.lay.addLayout(hbox(label("Tramo", "h2"), HelpButton(TRAMO_HELP), "stretch", self.span_lbl, spacing=8))
        self.lay.addWidget(self.timeline)

        self.b_rew, self.b_prev, self.b_next, self.b_ff = transport_buttons(
            self._rew, lambda: self.step(-1), lambda: self.step(1), self._ff)
        self.pos_lbl = label("00:00.0 · 0", "mono")
        self.pos_lbl.setMinimumWidth(130)
        self.pos_lbl.setAlignment(Qt.AlignCenter)
        self.speed = speed_combo(8.0)
        self.goto = QLineEdit()
        self.goto.setPlaceholderText("cuadro o mm:ss.s")
        self.goto.setFixedWidth(130)
        self.goto.returnPressed.connect(self._goto)
        trow = hbox(self.b_rew, self.b_prev, self.pos_lbl, self.b_next, self.b_ff, self.speed, 12,
                    button("[ Entrada", slot=self.mark_in, tip="Marcar el inicio del tramo aquí"),
                    button("Salida ]", slot=self.mark_out, tip="Marcar el fin del tramo aquí"),
                    button("Todo", slot=self.use_all, tip="Usar el video completo"), 12,
                    label("Ir a", "small"), self.goto, button("Ir", slot=self._goto), "stretch", spacing=6)
        self.lay.addLayout(trow)
        self.lay.addLayout(nav_row(("← Video", lambda: self.main.go("video")),
                                   ("Siguiente: parámetros →", lambda: self.main.go("parametros"))))

        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self._tick)
        self._play_dir = 0
        self._play_pos = 0.0
        self._last_t = 0.0

    # ----------------------------------------------------------------- estado
    def refresh(self):
        s = self.s
        has = s.info is not None
        for w in (self.canvas, self.timeline):
            w.setEnabled(has)
        if not has:
            self.canvas.set_frame(None)
            self.status.setText("Primero carga un video.")
            return
        self.timeline.set_video(s.info.n_frames, s.info.fps)
        self.canvas.set_roi(s.roi, recenter=True)
        self.track.setChecked(s.track)
        self.auto_size.setChecked(s.auto_size)
        self._show_frame(s.frame)
        self._sync_spins()
        self._update_span()

    def _show_frame(self, idx: int):
        s = self.s
        if s.info is None:  # sin video (por ejemplo, al cambiar el zoom antes de cargar uno)
            return
        idx = int(min(max(idx, 0), s.info.n_frames - 1))
        s.frame = idx
        prev_idx = getattr(self, "_shown_idx", None)
        arr = s.frame_image(idx)
        self._arr = arr
        self._shown_idx = idx
        if s.track and prev_idx is not None and prev_idx != idx:
            self._follow_star(arr)
        self.canvas.track_roi = s.tracked_roi_at(idx)
        self.canvas.overlay = tr("Zoom {}× · cuadro {} · {}").format(localize_number_text(f"{self.canvas.zoom:g}"), miles(idx),
                                                                  fmt_time(idx / s.info.fps))
        self.canvas.set_frame(arr)
        self.timeline.set_state(s.tin, s.tout, idx)
        self.pos_lbl.setText(f"{fmt_time(idx / s.info.fps)} · {miles(idx)}")
        self._update_zoomview()

    def _follow_star(self, arr):
        """«Seguir a la estrella»: recentra la región sobre la imagen doble en el cuadro que se muestra."""
        x, y, w, h = self.s.roi
        try:
            cx, cy = pipeline.find_star(arr, near=(x + w / 2, y + h / 2), radius=int(max(48, 1.5 * max(w, h))))
        except Exception:
            return
        roi = self.canvas._clamp_roi(cx - w / 2, cy - h / 2, w, h)
        if roi != tuple(self.s.roi):
            self.s.set_roi(roi, frame=self.s.frame)
            self.canvas.set_roi(roi, recenter=True)
            self._sync_spins()

    def _update_zoomview(self):
        if getattr(self, "_arr", None) is None:
            return
        x, y, w, h = self.s.roi
        crop = self._arr[y:y + h, x:x + w]
        if crop.size == 0:
            return
        pm = QPixmap.fromImage(to_qimage(crop)).scaled(176, 176, Qt.KeepAspectRatio, Qt.FastTransformation)
        self.zoomview.setPixmap(pm)
        # Revisión rápida: ¿están los dos puntos dentro y con margen?
        try:
            sub = crop.astype(np.float32)
            d = detect_pairs(sub[None], config_for_radius(estimate_spot_size(sub[None])))
            ok = bool(d["valid"][0])
            m = min(d["x1"][0], d["x2"][0], d["y1"][0], d["y2"][0], w - d["x1"][0], w - d["x2"][0],
                    h - d["y1"][0], h - d["y2"][0])
        except Exception:
            ok, m = False, 0
        pal = theme.pal
        if min(w, h) < pipeline.MIN_ROI or (not ok and min(w, h) < 40):
            if self.s.auto_size:
                txt, col = "Región muy pequeña: al procesar se agrandará sola (tamaño automático).", pal["warn"]
            else:
                txt, col = (tr("Región muy pequeña: los dos spots no caben. Agrándala o activa «Tamaño automático» "
                               "(mínimo {} px).").format(pipeline.MIN_ROI), pal["bad"])
        elif w * h > 0.5 * self.s.info.width * self.s.info.height:
            txt, col = "Región muy grande: archivos pesados. Pulsa «Ajustar a la estrella».", pal["warn"]
        elif not ok:
            txt, col = "No se ven los dos puntos en este cuadro: mueve o agranda la región.", pal["bad"]
        elif m < 8:
            txt, col = "Muy ajustada: deja más margen para el movimiento.", pal["warn"]
        else:
            txt, col = "Contiene los dos puntos ✓", pal["good"]
        self.status.setText(txt)
        self.status.setStyleSheet(f"color:{col}; font-weight:600;")

    def _sync_spins(self):
        x, y, w, h = self.s.roi
        for k, v in zip("xywh", (x, y, w, h)):
            sp = self.spins[k]
            sp.blockSignals(True)
            sp.setValue(int(v))
            sp.blockSignals(False)

    def _update_span(self):
        s = self.s
        n = s.tout - s.tin + 1
        sec = n / s.info.fps
        warn = "" if sec >= 15 else tr(" · menos de 15 s: menos confiable")
        self.span_lbl.setText(tr("Tramo {} – {} · {} s · {} cuadros").format(
            fmt_time(s.tin / s.info.fps), fmt_time(s.tout / s.info.fps), fnum(sec, 1), miles(n)) + warn)
        self.span_lbl.setStyleSheet(f"color:{theme.pal['warn']};" if warn else "")

    # -------------------------------------------------------------- región
    def _roi_from_canvas(self, roi):
        self.s.set_roi(roi, frame=self.s.frame)
        self._sync_spins()
        self._update_zoomview()

    def _roi_from_spins(self):
        x, y, w, h = (self.spins[k].value() for k in "xywh")
        roi = self.canvas._clamp_roi(x, y, w, h)
        self.s.set_roi(roi, frame=self.s.frame)
        self.canvas.set_roi(roi)
        self._sync_spins()
        self._update_zoomview()

    def _zoom(self):
        v = self.zoom_chips.value()
        if v:
            self.canvas.set_zoom(float(v))
            self._show_frame(self.s.frame)

    def _size(self):
        if self.s.info is None:
            return
        sz = self.size_box.currentData()
        self.size_box.setCurrentIndex(0)
        if sz is None:
            return
        W, H = self.s.info.width, self.s.info.height
        if sz == 0:
            roi = (0, 0, W, H)
        else:
            x, y, w, h = self.s.roi
            cx, cy = x + w / 2, y + h / 2
            roi = self.canvas._clamp_roi(cx - sz / 2, cy - sz / 2, sz, sz)
        self.s.set_roi(roi, frame=self.s.frame)
        self.canvas.set_roi(roi, recenter=True)
        self._sync_spins()
        self._update_zoomview()

    def autofit(self):
        if getattr(self, "_arr", None) is None:
            return
        roi = pipeline.fit_roi(self._arr)
        self.s.set_roi(roi, frame=self.s.frame)
        self.canvas.set_roi(roi, recenter=True)
        self._sync_spins()
        self._update_zoomview()

    def _track(self, on):
        self.s.track = bool(on)

    def _auto_size(self, on):
        self.s.auto_size = bool(on)
        self._update_zoomview()

    # -------------------------------------------------------------- tiempo
    def _frame_from_timeline(self, f):
        self.stop()
        self._show_frame(f)

    def _range_from_timeline(self, a, b):
        self.s.tin, self.s.tout = a, b
        self._update_span()

    def step(self, d):
        if self.s.info is None:
            return
        self.stop()
        self._show_frame(self.s.frame + d)

    def _rew(self):
        self._play(-1 if self.b_rew.isChecked() else 0)

    def _ff(self):
        self._play(1 if self.b_ff.isChecked() else 0)

    def _play(self, direction):
        if self.s.info is None:
            self.b_rew.setChecked(False)
            self.b_ff.setChecked(False)
            return
        self._play_dir = direction
        self.b_rew.setChecked(direction < 0)
        self.b_ff.setChecked(direction > 0)
        if direction == 0:
            self.timer.stop()
            return
        self._play_pos = float(self.s.frame)
        self._last_t = time.perf_counter()
        self.timer.start()

    def stop(self):
        if self._play_dir:
            self._play(0)

    def _tick(self):
        now = time.perf_counter()
        dt = min(0.25, now - self._last_t)
        self._last_t = now
        sp = self.speed.currentData() or 1.0
        self._play_pos += self._play_dir * sp * self.s.info.fps * dt
        n = self.s.info.n_frames
        if self._play_pos <= 0 or self._play_pos >= n - 1:
            self._play_pos = min(max(self._play_pos, 0), n - 1)
            self._show_frame(int(self._play_pos))
            self._play(0)
            return
        self._show_frame(int(self._play_pos))

    def mark_in(self):
        if self.s.info is None:
            return
        self.s.tin = min(self.s.frame, self.s.tout - 1)
        self.timeline.set_state(self.s.tin, self.s.tout, self.s.frame)
        self._update_span()

    def mark_out(self):
        if self.s.info is None:
            return
        self.s.tout = max(self.s.frame, self.s.tin + 1)
        self.timeline.set_state(self.s.tin, self.s.tout, self.s.frame)
        self._update_span()

    def use_all(self):
        if self.s.info is None:
            return
        self.s.tin, self.s.tout = 0, self.s.info.n_frames - 1
        self.timeline.set_state(self.s.tin, self.s.tout, self.s.frame)
        self._update_span()

    def _goto(self):
        if self.s.info is None:
            return
        t = self.goto.text().strip().replace(",", ".")
        idx = None
        try:
            if ":" in t:
                mm, ss = t.split(":", 1)
                idx = int(round((int(mm) * 60 + float(ss)) * self.s.info.fps))
            elif "." in t:
                idx = int(round(float(t) * self.s.info.fps))
            elif t:
                idx = int(t)
        except ValueError:
            idx = None
        if idx is None or not (0 <= idx < self.s.info.n_frames):
            self.goto.setProperty("invalid", True)
            self.goto.style().unpolish(self.goto)
            self.goto.style().polish(self.goto)
            self.goto.setToolTip(tr("Escribe un cuadro entre 0 y {} o un tiempo mm:ss.s").format(self.s.info.n_frames - 1))
            return
        self.goto.setProperty("invalid", False)
        self.goto.style().unpolish(self.goto)
        self.goto.style().polish(self.goto)
        self.goto.clear()
        self.stop()
        self._show_frame(idx)

    def hideEvent(self, ev):
        self.stop()
        super().hideEvent(ev)


# =============================================================================
PARAMS_HELP = (
    "<b>Datos del montaje</b><ul style='margin-left:-16px'>"
    "<li><b>Diámetro de cada orificio (D)</b> y <b>separación entre centros (B)</b> de la máscara. Para un telescopio "
    "de 8 pulgadas: orificios de 2,5 cm separados 14 cm.</li>"
    "<li><b>Longitud de onda</b>: 550 nm (luz visible, verde) si no usas filtro.</li>"
    "<li><b>Escala de placa</b>: cuántos segundos de arco del cielo caben en un píxel. Depende de la focal del "
    "telescopio y del tamaño de píxel de la cámara: 206,265 × píxel (µm) ÷ focal (mm).</li>"
    "<li><b>Altura</b> (opcional): si la conoces, el seeing también se corrige al cenit.</li></ul>"
    "Si cambias estos datos después de procesar, el resultado se recalcula al instante."
)
SAVE_HELP = (
    "<b>Imágenes a guardar</b><br>Cada cuadro del tramo se guarda recortado a la región (y centrado en la estrella si "
    "la sigues).<ul style='margin-left:-16px'>"
    "<li><b>PNG</b> (predeterminado): sin pérdida y el más liviano para medir.</li>"
    "<li><b>TIFF 16 bits</b>: conserva toda la profundidad de cámaras astronómicas.</li>"
    "<li><b>JPG</b>: más liviano, pero altera los píxeles; no recomendado para medir.</li>"
    "<li><b>NumPy / FITS</b>: un solo archivo con todos los cuadros (cubo), listo para Python o DS9.</li></ul>"
    "En la carpeta de salida también quedan <b>mediciones.csv</b> y <b>resumen.json</b>."
)


OAN_HELP = (
    "<b>Dispositivos</b><br>Llena D, B y la escala de placa con un clic: eliges el telescopio, la cámara y la máscara. "
    "Ahí están los equipos del OAN (Celestron NexStar 8SE, CPC 9.25″ y CGE Pro 1100; Meade 10″; Nikon D5600, Canon "
    "T5i, QHY174M-GPS, SBIG ST-402ME y ST-2000XM).<br><br>Con las cámaras de fotos la escala se calcula con el "
    "<b>píxel efectivo del video</b> (ancho del sensor ÷ ancho del video). El ancho del video es el primer número de su "
    "resolución (en 1920 × 1080 es 1920); se toma del video cargado y, si abres otro video de distinto tamaño, la "
    "escala se recalcula sola.<br><br><b>Equipos propios</b>: con «+ Propio…» agregas tu telescopio (apertura y "
    "focal), tu cámara (ancho del sensor en mm y en píxeles) o tu máscara (D y B). Quedan guardados y aparecen "
    "marcados con ★.<br><br>TurbuLENS recuerda el último equipo que aplicaste y lo usa al abrir el programa."
)


EXP_HELP = (
    "<b>Exposición de cada cuadro</b><br>Es el tiempo que el obturador deja entrar la luz en cada cuadro del video "
    "(1/30 s = 33 ms, 1/60 s = 17 ms). Un DIMM profesional usa 5–10 ms: con exposiciones más largas el viento promedia "
    "parte del movimiento de los puntos y el seeing medido sale <b>menor</b> que el real.<br><br><b>¿Cómo la obtengo?</b> "
    "En la cámara, en el modo de video (velocidad de obturación). En las cámaras réflex y los celulares suele ser 1/30 o "
    "1/60 s si no la fijaste.<br><br>Con este dato, Resultados avisa cuando la exposición es larga. Sin él, avisa si la "
    "corrección de Tokovinin sube el seeing más de un 5 %."
)

MAIN_HELP = (
    "<b>Valor principal del seeing</b><br><b>Medido</b>: el que sale directamente de la varianza del movimiento. "
    "<b>Corregido por exposición</b>: el medido extrapolado a exposición cero con el método de Tokovinin (2002), "
    "comparando cuadros sueltos con parejas de cuadros seguidos. <b>Automático</b>: el corregido cuando la exposición es "
    "larga (10 ms o más, o una corrección de más del 5 %) y el medido en otro caso.<br><br>Los dos valores aparecen "
    "siempre en Resultados, en el informe y en las exportaciones."
)

ALT_HELP = (
    "<b>Altura de la estrella</b><br>Es el ángulo entre el horizonte y la estrella en el momento de grabar: 0° en el "
    "horizonte y 90° justo encima de ti (el cenit).<br><br><b>¿Para qué sirve?</b> Cerca del horizonte la luz atraviesa más "
    "aire y el seeing medido sale peor. Con la altura, TurbuLENS calcula también el <b>seeing en el cenit</b>, que permite "
    "comparar noches y estrellas distintas: ε<sub>cenit</sub> = ε · (cos z)<sup>3/5</sup>, con z = 90° − altura.<br><br>"
    "<b>¿Cómo la obtengo?</b> En un programa o aplicación de planetario (por ejemplo Stellarium), con tu lugar de "
    "observación y la fecha y hora de la grabación: busca la estrella y copia su «altitud» o «altura». Se puede escribir "
    "con decimales (por ejemplo 63,25°).<br><br>Si no la conoces, deja la casilla sin marcar: el resto del análisis no cambia."
)


# Cámaras frecuentes: ancho del sensor (mm) y tamaño de píxel (µm). «native»: graba video con los píxeles reales.
# Cámaras comunes que no son del OAN, para la calculadora (las del OAN y las propias vienen de Dispositivos).
EXTRA_CAMERAS = [
    ("Nikon D5300", {"sensor_mm": 23.5, "pixel_um": 3.91}),
    ("Nikon D3300 / D3400 / D3500", {"sensor_mm": 23.5, "pixel_um": 3.91}),
    ("Canon T6 / T7 / 2000D", {"sensor_mm": 22.3, "pixel_um": 3.72}),
    ("ZWO ASI174MM", {"sensor_mm": 11.25, "pixel_um": 5.86, "native": True}),
    ("ZWO ASI120MM", {"sensor_mm": 4.8, "pixel_um": 3.75, "native": True}),
    ("ZWO ASI290MM", {"sensor_mm": 5.6, "pixel_um": 2.9, "native": True}),
]
VIDEO_PIXEL_HELP = (
    "<b>Cámaras de fotos y celulares</b><br>Al grabar video, la cámara <b>reduce</b> la imagen del sensor: una Nikon "
    "D5600 tiene 6000 píxeles de ancho, pero su video de 1920 px usa toda esa anchura, así que cada píxel del video "
    "abarca unos 3 píxeles del sensor.<br><br>Por eso el tamaño de píxel que vale es el <b>efectivo</b>:<br>"
    "<b>píxel efectivo = ancho del sensor ÷ ancho del video</b><br>(Nikon D5600: 23,5 mm ÷ 1920 px = 12,2 µm, no "
    "3,9 µm).<br><br>Si se usa el píxel del sensor, la escala sale unas 3 veces más pequeña y el seeing sale mucho mejor "
    "de lo que es (por ejemplo 1″ en vez de 3,5″).<br><br><b>Cámaras astronómicas</b> (QHY, ZWO, SBIG): graban con los "
    "píxeles reales del sensor, aunque el video use solo una parte (ROI); ahí vale el píxel del sensor.<br><br>"
    "El ancho del video es el primer número de su resolución (en un video de 1920 × 1080 es 1920) y se toma del "
    "archivo cargado. Lo más exacto es medir la escala con una estrella doble de separación conocida grabada con el "
    "mismo equipo."
)
CAL_HELP = (
    "<b>Dark y flat</b><br>Corrigen defectos de la cámara y del telescopio antes de medir:<ul style='margin-left:-16px'>"
    "<li><b>Dark</b>: video o fotos con la tapa puesta, con la misma exposición y temperatura. Se resta: quita el "
    "ruido térmico y los píxeles calientes.</li>"
    "<li><b>Flat</b>: imagen de una fuente uniforme (cielo del atardecer, pantalla blanca). Se divide: corrige el "
    "viñeteo y el polvo.</li>"
    "<li><b>Bias</b>: lectura con exposición nula. Solo hace falta si no tienes dark.</li></ul>"
    "Los maestros (la combinación de muchas tomas) se crean en el modo <b>Imágenes</b>. Deben medir lo mismo que el "
    "video (mismo ancho y alto)."
)


class ParamsPage(Page):
    title = "Parámetros"
    subtitle = "Datos de tu telescopio y de la máscara, y qué imágenes guardar"

    def __init__(self, main):
        super().__init__(main)
        self.lay.addWidget(self.edu_tip(
            "<b>¿Para qué sirven?</b> La app mide en <b>píxeles</b>. Con estos datos convierte píxeles en un ángulo del "
            "cielo (segundos de arco) y aplica el modelo físico del DIMM para obtener el seeing."))
        self.done_info = Card(kind="soft", margins=(14, 12, 14, 12))
        self.done_info.add(hbox(label("<b>Ya hay resultados de este video.</b> Los cambios de D, B, λ, escala y altura se "
                                      "aplican al instante en Resultados: no hace falta volver a procesar ni generar las "
                                      "imágenes otra vez.", wrap=True, rich=True), 12,
                                _fixed(button("Ver resultados →", "primary", lambda: self.main.go("resultados")))))
        self.lay.addWidget(self.done_info)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(16)

        tel = Card("Telescopio y máscara", help_text=PARAMS_HELP)
        self.oan_b = button("Dispositivos (OAN y propios)…", "primary", self._oan_devices,
                            tip="Telescopios, cámaras y máscaras del Observatorio Astronómico Nacional o los tuyos")
        self.oan_msg = label("", "small", wrap=True)
        self.oan_msg.setVisible(False)
        own = label("¿Usas tu propio telescopio? En «Dispositivos» agrégalo con «+ Propio…»: queda guardado. También "
                    "puedes escribir abajo D, B y la escala.", "small", wrap=True)
        tel.add(hbox(self.oan_b, HelpButton(OAN_HELP), "stretch"), self.oan_msg, own)
        self.D = UnitSpin(LENGTH_CM, 0.1, 100, 2.5, "cm", settings_key="D")
        self.B = UnitSpin(LENGTH_CM, 0.2, 300, 14.0, "cm", settings_key="B")
        self.lam = UnitSpin(WAVE_NM, 300, 1100, 550, "nm", settings_key="lambda")
        for w in (self.D, self.B, self.lam):
            w.valueChanged.connect(self._changed)
        self.scale = QLineEdit()
        self.scale.setPlaceholderText("ej. 1,0")
        self.scale.setFixedWidth(172)
        self.scale.setToolTip("Puedes escribir el decimal con punto o con coma")
        self.scale.textChanged.connect(self._changed)
        self.alt_on = QCheckBox(tr("Conozco la altura de la estrella"))
        self.alt = self._dspin(5, 90, 60, "°", 2)  # centésimas de grado
        self.alt.setSingleStep(0.1)
        self.alt.setFixedWidth(172)
        self.alt.setEnabled(False)
        self.alt_on.toggled.connect(lambda on: (self.alt.setEnabled(on), self._changed()))
        self.exp_on = QCheckBox(tr("Conozco la exposición"))
        self.exp_ms = self._dspin(0.1, 1000, 33.3, " ms", 1)
        self.exp_ms.setFixedWidth(172)
        self.exp_ms.setEnabled(False)
        self.exp_on.toggled.connect(lambda on: (self.exp_ms.setEnabled(on), self._changed()))
        self.main_val = QComboBox()
        for k, t in (("medido", "Medido"), ("corregido", "Corregido por exposición"), ("auto", "Automático")):
            self.main_val.addItem(tr(t), k)
        self.main_val.setFixedWidth(172)
        self.main_val.currentIndexChanged.connect(self._changed)
        f = QGridLayout()
        f.setHorizontalSpacing(12)
        f.setVerticalSpacing(8)
        self.calc_b = button("Calcular…", "toggle", checkable=True, tip="Calcular la escala con la cámara y la focal")
        for r, (t, w) in enumerate((("Diámetro de cada orificio (D)", self.D), ("Separación entre orificios (B)", self.B),
                                    ("Longitud de onda (λ)", self.lam))):
            f.addWidget(label(t, wrap=True), r, 0)  # en ventanas angostas el nombre pasa a dos líneas
            f.addWidget(w, r, 1, Qt.AlignRight)
        f.addLayout(hbox(label("Escala de placa (″/px)", wrap=True), "stretch", self.calc_b, spacing=6), 3, 0)
        f.addWidget(self.scale, 3, 1, Qt.AlignRight)
        f.addLayout(hbox(self.alt_on, HelpButton(ALT_HELP), "stretch", spacing=6), 4, 0)
        f.addWidget(self.alt, 4, 1, Qt.AlignRight)
        f.addLayout(hbox(self.exp_on, HelpButton(EXP_HELP), "stretch", spacing=6), 5, 0)
        f.addWidget(self.exp_ms, 5, 1, Qt.AlignRight)
        f.addLayout(hbox(label("Valor principal del seeing", wrap=True), HelpButton(MAIN_HELP), "stretch", spacing=6), 6, 0)
        f.addWidget(self.main_val, 6, 1, Qt.AlignRight)
        tel.add(f)
        from ..platescale_dialog import HELP as SCALE_MEASURE_HELP

        self.measure_b = button("Medir con un video enfocado…", slot=self._measure_scale,
                                tip="Compara las estrellas de un video enfocado con un catálogo y mide la escala real "
                                    "del montaje (con reductor, Barlow o recorte incluidos)")
        tel.add(hbox(self.measure_b, HelpButton(SCALE_MEASURE_HELP), "stretch", spacing=6))
        calc = Card(kind="panel2", margins=(12, 10, 12, 10))
        self.cam = QComboBox()
        self._fill_cameras()
        self.cam.activated.connect(self._camera)
        self.cam_kind = ChipGroup([("foto", "Cámara de fotos o celular"), ("astro", "Cámara astronómica")], wrap=True)
        self.cam_kind.set_value("foto")
        self.cam_kind.changed.connect(self._calc)
        self.pix = UnitSpin(LENGTH_UM, 0.5, 50, 3.91, "µm", width=86, settings_key="pixel")
        self.sensor = UnitSpin(SENSOR_MM, 1, 60, 23.5, "mm", width=86, settings_key="sensor")
        self.vid_w = QSpinBox()
        self.vid_w.setRange(64, 20000)
        self.vid_w.setValue(1920)
        self.vid_w.setSuffix(" px")
        self.vid_w.setFixedWidth(104)
        self.vid_w.setToolTip(tr("Píxeles a lo ancho del video, el primer número de la resolución (en 1920 × 1080 es 1920)"))
        self.focal = UnitSpin(LENGTH_MM, 50, 20000, 2032, "mm", width=86, settings_key="focal")
        self.calc_lbl = label("", "mono")
        self.calc_how = label("", "small", wrap=True)
        # Cámara astronómica: el píxel del sensor. Cámara de fotos: ancho del sensor y ancho del video.
        self.pixel_row = QWidget()
        self.pixel_row.setObjectName("transparent")
        self.pixel_row.setLayout(hbox(label("Píxel del sensor", "small"), self.pix, "stretch"))
        self.video_row = QWidget()
        self.video_row.setObjectName("transparent")
        self.video_row.setLayout(hbox(label("Ancho del sensor", "small"), self.sensor, label("Ancho del video", "small"),
                                      self.vid_w, "stretch"))
        self.calc_card = calc
        calc.setVisible(False)
        self.calc_b.toggled.connect(calc.setVisible)
        calc.add(label("Calcular la escala de placa", "small"),
                 hbox(label("Cámara", "small"), self.cam, 1, "stretch"),
                 hbox(self.cam_kind, HelpButton(VIDEO_PIXEL_HELP), "stretch"),
                 self.pixel_row, self.video_row,
                 hbox(label("Focal del telescopio", "small"), self.focal, "stretch"),
                 self.calc_how,
                 hbox(self.calc_lbl, "stretch", button("Usar", slot=self._use_calc)))
        for w in (self.pix, self.focal, self.sensor):
            w.valueChanged.connect(self._calc)
        self.vid_w.valueChanged.connect(self._calc)
        from ... import SCALE_LINKS

        links = "<br>".join(f"• <a href='{u}'>{tr(t)}</a>" for u, t in SCALE_LINKS)
        calc.add(label(tr("La focal está en la etiqueta del tubo (por ejemplo «D = 203 mm, F = 2032 mm») y el tamaño de "
                          "píxel en la ficha de la cámara.<br>") + links, "small", wrap=True, rich=True))
        tel.add(calc)
        tel.lay.addStretch(1)  # si la columna de la derecha es más alta, el espacio sobrante queda abajo
        sav = Card("Imágenes a guardar", help_text=SAVE_HELP)
        self.save_on = QCheckBox(tr("Guardar los cuadros como imágenes"))
        self.save_on.setChecked(True)
        self.save_on.toggled.connect(self._changed)
        self.fmt = ChipGroup([("PNG", "PNG · recomendado"), ("TIFF", "TIFF 16 bits"), ("JPG", "JPG"),
                              ("NPY", "NumPy"), ("FITS", "FITS")], wrap=True)
        self.fmt.set_value("PNG")
        self.fmt.changed.connect(self._changed)
        self.every = QSpinBox()
        self.every.setRange(1, 1000)
        self.every.setValue(1)
        self.every.valueChanged.connect(self._changed)
        self.out = QLineEdit()
        self.out.textChanged.connect(self._changed)
        self.est = label("", wrap=True)
        estc = Card(kind="soft", margins=(12, 10, 12, 10))
        estc.add(self.est)
        sav.add(self.save_on, self.fmt,
                hbox(label("Guardar 1 de cada"), self.every, label("cuadros"), "stretch"),
                label("Carpeta de salida", "small"),
                hbox(self.out, button("Cambiar…", slot=self._pick_out)),
                estc)
        cal = Card("Calibración con dark y flat", help_text=CAL_HELP)
        self.cal_on = QCheckBox(tr("Restar el dark y dividir por el flat"))
        self.cal_on.toggled.connect(self._cal_changed)
        self.cal_rows = {}
        for k, t in (("dark", "Dark maestro"), ("flat", "Flat maestro"), ("bias", "Bias maestro (opcional)")):
            e = QLineEdit()
            e.setReadOnly(True)
            e.setPlaceholderText("—")
            self.cal_rows[k] = e
            cal.add(label(t, "small"), hbox(e, 1, button("Elegir…", slot=lambda *_, k=k: self._pick_cal(k)),
                                            button("Quitar", slot=lambda *_, k=k: self._clear_cal(k))))
        self.cal_msg = label("", "small", wrap=True)
        cal.lay.insertWidget(1, self.cal_on)
        cal.add(self.cal_msg)
        self.cal_box = cal
        sav.lay.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(16)
        right.addWidget(sav)
        right.addWidget(cal)

        grid.addWidget(tel, 0, 0)
        grid.addLayout(right, 0, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.lay.addLayout(grid)
        self.lay.addLayout(nav_row(("← Recorte y tramo", lambda: self.main.go("region")),
                                   ("Siguiente: procesar →", lambda: self.main.go("procesar"))))
        self.lay.addStretch(1)
        self._loading = False
        self._setup = None
        self._calc()
        self._restore_setup()
        self.s.video_changed.connect(self._video_changed)

    def _dspin(self, lo, hi, val, suffix, dec):
        sp = DecSpin()
        sp.setRange(lo, hi)
        sp.setDecimals(dec)
        sp.setValue(val)
        sp.setSuffix(suffix)
        sp.setFixedWidth(120)
        sp.valueChanged.connect(self._changed)
        return sp

    def _scale_value(self):
        t = self.scale.text().strip().replace(",", ".").replace("″", "").replace('"', "").strip()
        try:
            v = float(t)
            return v if v > 0 else None
        except ValueError:
            return None

    def refresh(self):
        self._loading = True
        s = self.s
        p = s.params
        self.D.setValue(p.D_cm)
        self.B.setValue(p.B_cm)
        self.lam.setValue(p.lambda_nm)
        self.scale.setText("" if not p.scale_arcsec_px else fnum(p.scale_arcsec_px, 3).rstrip("0").rstrip(","))
        self.alt_on.setChecked(p.altitude_deg is not None)
        if p.altitude_deg is not None:
            self.alt.setValue(p.altitude_deg)
        self.exp_on.setChecked(p.exposure_ms is not None)
        if p.exposure_ms is not None:
            self.exp_ms.setValue(p.exposure_ms)
        self.main_val.setCurrentIndex(max(0, self.main_val.findData(p.main_value)))
        self.save_on.setChecked(s.save_images)
        self.fmt.set_value(s.fmt)
        self.every.setValue(s.every_n)
        self.out.setText(s.out_dir)
        if s.info is not None:
            self.vid_w.setValue(int(s.info.width))  # el ancho del video se toma del archivo
        self._fill_cameras()
        self._calc()
        self.cal_on.setChecked(bool(s.cal.get("on")))
        for k, e in self.cal_rows.items():
            e.setText(s.cal.get(k) or "")
        self._cal_rows_visible()
        self._loading = False
        self._update_est()
        self._sync_setup_msg()
        self._cal_status()
        self.done_info.setVisible(s.result is not None)

    def _changed(self, *a):
        if self._loading:
            return
        s = self.s
        p = s.params
        p.D_cm = self.D.value()
        p.B_cm = self.B.value()
        p.lambda_nm = self.lam.value()
        p.scale_arcsec_px = self._scale_value()
        p.altitude_deg = self.alt.value() if self.alt_on.isChecked() else None
        p.exposure_ms = self.exp_ms.value() if self.exp_on.isChecked() else None
        p.main_value = str(self.main_val.currentData() or "medido")
        bad = self.scale.text().strip() != "" and p.scale_arcsec_px is None
        self.scale.setProperty("invalid", bad)
        self.scale.style().unpolish(self.scale)
        self.scale.style().polish(self.scale)
        s.save_images = self.save_on.isChecked()
        s.fmt = self.fmt.value() or "PNG"
        s.every_n = self.every.value()
        s.out_dir = self.out.text().strip()
        for w in (self.fmt, self.every, self.out):
            w.setEnabled(s.save_images)
        self._update_est()
        self._remember()
        if s.result is not None:
            s.reanalyze()

    def _update_est(self):
        s = self.s
        if s.info is None:
            self.est.setText("Carga un video para estimar el espacio en disco.")
            return
        n = s.tout - s.tin + 1
        nsave = (n + s.every_n - 1) // s.every_n if s.save_images else 0
        b = estimate_bytes(s.fmt, nsave, s.roi[2], s.roi[3], s.info.bit_depth)
        self.est.setText(tr("Se guardarán <b>{}</b> imágenes de {} × {} px · espacio aproximado: <b>{}</b>").format(
            miles(nsave), s.roi[2], s.roi[3], human_bytes(b) if nsave else tr("0 (solo análisis)")))

    # Calibración
    def _cal_changed(self, *a):
        self.s.cal["on"] = self.cal_on.isChecked()
        self._cal_rows_visible()
        self._cal_status()

    def _cal_rows_visible(self):
        """Los campos del dark, el flat y el bias solo se ven con la calibración activada."""
        on = self.cal_on.isChecked()
        lay = self.cal_box.lay
        for i in range(2, lay.count()):
            it = lay.itemAt(i)
            w = it.widget()
            if w is not None and w is not self.cal_msg:
                w.setVisible(on)
            elif it.layout() is not None:
                for j in range(it.layout().count()):
                    ww = it.layout().itemAt(j).widget()
                    if ww is not None:
                        ww.setVisible(on)

    def _pick_cal(self, k):
        from ...core.imageio import IMAGE_EXTS

        flt = tr("Imágenes") + " (" + " ".join("*" + e for e in IMAGE_EXTS) + f");;{tr('Todos los archivos')} (*)"
        p = choose_file(self, "Elegir imagen maestra", flt)
        if p:
            self.s.cal[k] = p
            self.cal_rows[k].setText(p)
            self.cal_on.setChecked(True)
            self._cal_status()

    def _clear_cal(self, k):
        self.s.cal[k] = ""
        self.cal_rows[k].setText("")
        self._cal_status()

    def _cal_status(self):
        s = self.s
        if not s.calibration_active():
            self.cal_msg.setText("Sin calibración: se mide sobre el video tal cual." if not s.cal.get("on") else
                                 "Elige al menos un dark o un flat.")
            self.cal_msg.setStyleSheet("")
            return
        try:
            s.calibration_arrays()
            self.cal_msg.setText("✓ " + tr("Se aplicará en cada cuadro antes de medir."))
            self.cal_msg.setStyleSheet(f"color:{theme.pal['good']}; font-weight:600;")
        except Exception as exc:
            self.cal_msg.setText(tr("No coincide con el video:") + f" {exc}")
            self.cal_msg.setStyleSheet(f"color:{theme.pal['bad']}; font-weight:600;")

    def _fill_cameras(self, select: str = ""):
        """Lista de la calculadora: las cámaras del OAN, las propias (★) y algunas comunes más."""
        from ...core import devices as dv
        from ..oan import load_custom

        cur = select or ((self.cam.currentData() or {}).get("key", "") if self.cam.count() else "")
        _, own, _ = load_custom()
        self.cam.blockSignals(True)
        self.cam.clear()
        self.cam.addItem("—", None)
        names = set()
        for c in dv.CAMERAS + own:
            name = c.name + (" ★" if c.key.startswith("u:") else "")
            names.add(c.name)
            self.cam.addItem(name, {"key": c.key, "sensor_mm": c.sensor_w_mm, "pixel_um": round(c.pixel_um, 3),
                                    "native": not c.video})
        for name, data in EXTRA_CAMERAS:
            if name not in names:
                self.cam.addItem(name, dict(data, key="x:" + name))
        idx = next((i for i in range(1, self.cam.count()) if self.cam.itemData(i)["key"] == cur), 0)
        self.cam.setCurrentIndex(idx)
        self.cam.blockSignals(False)

    def _camera(self, *_):
        data = self.cam.currentData()
        if not data:
            return
        self.sensor.setValue(data["sensor_mm"])
        self.pix.setValue(data["pixel_um"])
        self.cam_kind.set_value("astro" if data.get("native") else "foto")  # astronómica: píxeles reales del sensor
        self._calc()

    def _photo_camera(self) -> bool:
        return self.cam_kind.value() != "astro"

    def _effective_pixel(self) -> float:
        if self._photo_camera():
            return self.sensor.value() * 1000.0 / max(1, self.vid_w.value())
        return self.pix.value()

    def _calc(self, *_):
        video = self._photo_camera()
        self.pixel_row.setVisible(not video)
        self.video_row.setVisible(video)
        px = self._effective_pixel()
        v = 206.265 * px / self.focal.value()
        self.calc_lbl.setText(f"= {fnum(v, 3)} ″/px")
        if video:
            self.calc_how.setText(tr("Píxel efectivo del video = {} mm ÷ {} px = {} µm · escala = 206,265 × píxel (µm) ÷ focal (mm)")
                                  .format(fnum(self.sensor.value(), 2), self.vid_w.value(), fnum(px, 2)))
        else:
            self.calc_how.setText(tr("Escala = 206,265 × píxel (µm) ÷ focal (mm)"))
        self._calc_v = v

    def _use_calc(self):
        self.scale.setText(fnum(self._calc_v, 3))

    def _measure_scale(self):
        from ..platescale_dialog import PlateScaleDialog

        guess = self._scale_value() or getattr(self, "_calc_v", None)
        dlg = PlateScaleDialog(self, guess, self._effective_pixel(), self.focal.value())
        if not dlg.exec() or dlg.result_scale is None:
            return
        r = dlg.result_scale
        self.scale.setText(fnum(r.scale, 4).rstrip("0").rstrip(","))
        self._setup = None  # la escala ya no sale de un montaje de Dispositivos
        self._remember()
        err = f" ± {fnum(r.scale_err, 4)}" if math.isfinite(r.scale_err) else ""
        self._measured = (self._scale_value(), "✓ " + tr("Escala medida con {} estrellas del catálogo: {}{} ″/px ({}).").format(
            r.n_matched, fnum(r.scale, 4), err, r.target))
        self._sync_setup_msg()

    def _oan_devices(self):
        from ..oan import OanDevicesDialog

        s = self.s
        dlg = OanDevicesDialog(self, s.info.width if s.info is not None else None,
                               self.main.settings.value("oan/ultimo", "", type=str))
        if not dlg.exec():
            return
        tel, cam, mask, vw, scale = dlg.selection()
        self.main.settings.setValue("oan/ultimo", f"{tel.key},{cam.key},{mask.key}")
        self.main.settings.setValue("oan/reductor", dlg.red.value())
        self.main.settings.setValue("oan/binning", dlg.binning.value())
        self._apply_setup(tel, cam, mask, vw, scale)
        self._setup.update({"red": dlg.red.value(), "bin": dlg.binning.value()})
        self._remember()
        self._show_setup(getattr(self, "_setup_extra", ""))

    def _apply_setup(self, tel, cam, mask, vw, scale, keep_db: bool = False):
        """Pasa un montaje de Dispositivos a los campos y lo guarda como «el último montaje».

        Con ``keep_db`` no toca D ni B (al recalcular la escala para otro video se respetan los que escribiste).
        """
        s = self.s
        self._loading = True
        if mask.D_cm and not keep_db:
            self.D.setValue(mask.D_cm)
            self.B.setValue(mask.B_cm)
        self.focal.setValue(tel.focal_mm)
        self.sensor.setValue(cam.sensor_w_mm)
        self.pix.setValue(cam.pixel_um)
        self.cam_kind.set_value("foto" if cam.video else "astro")
        if vw:
            self.vid_w.setValue(vw)
        self._fill_cameras(cam.key)
        self._calc()
        self.scale.setText(fnum(scale, 3))
        self._loading = False
        self._restored = None
        self._setup = {"tel": tel.key, "cam": cam.key, "mask": mask.key, "scale": round(scale, 3)}
        self._changed()
        self._show_setup(tr(" · resultados actualizados sin volver a procesar") if s.result is not None else "")

    def _setup_text(self) -> str:
        devs = self._setup_devices()
        if devs is None:
            return ""
        tel, cam, _ = devs
        p = self.s.params
        return tr("{} + {}{} · escala {} ″/px").format(
            tel.name, cam.name, tr(" · D = {} cm, B = {} cm").format(num(p.D_cm, 1), num(p.B_cm, 1)),
            fnum(self._setup["scale"], 3))

    def _show_setup(self, extra: str = ""):
        st = getattr(self, "_setup", None)
        if not st:
            self.oan_msg.setVisible(False)
            return
        self._setup_extra = extra
        self.oan_msg.setText("✓ " + self._setup_text() + extra)
        self.oan_msg.setStyleSheet(f"color:{theme.pal['good']}; font-weight:600;")
        self.oan_msg.setVisible(True)

    def _setup_devices(self):
        """El telescopio, la cámara y la máscara del montaje aplicado (o None si los datos se cambiaron a mano)."""
        from ...core import devices as dv
        from ..oan import load_custom

        st = getattr(self, "_setup", None)
        if not st:
            return None
        ct, cc, cm = load_custom()
        import dataclasses

        tel = dv.by_key(dv.TELESCOPES + ct, st["tel"])
        cam = dv.by_key(dv.CAMERAS + cc, st["cam"])
        mask = dv.by_key(dv.MASKS + cm, st["mask"])
        if not (tel and cam and mask):
            return None
        f, b = float(st.get("red", 1.0) or 1.0), int(st.get("bin", 1) or 1)
        if abs(f - 1.0) > 1e-6:  # reductor o Barlow
            tel = dataclasses.replace(tel, focal_mm=tel.focal_mm * f, name=f"{tel.name} × {num(f, 3)}")
        if b > 1 and not cam.video:
            cam = dataclasses.replace(cam, width_px=max(1, cam.width_px // b), height_px=max(1, cam.height_px // b),
                                      name=f"{cam.name} ({b}×{b})")
        return tel, cam, mask

    def _restore_setup(self):
        """Al abrir TurbuLENS: los últimos valores de Parámetros y, si venían de Dispositivos, el montaje."""
        import json

        try:
            d = json.loads(self.main.settings.value("parametros/ultimos", "", type=str) or "{}")
        except (ValueError, TypeError):
            d = {}
        p = self.s.params
        for k, attr in (("D", "D_cm"), ("B", "B_cm"), ("lam", "lambda_nm")):
            v = d.get(k)
            if isinstance(v, (int, float)) and v > 0:
                setattr(p, attr, float(v))
        if isinstance(d.get("scale"), (int, float)) and d["scale"] > 0:
            p.scale_arcsec_px = float(d["scale"])
        if isinstance(d.get("exp"), (int, float)) and d["exp"] > 0:
            p.exposure_ms = float(d["exp"])
        if d.get("principal") in ("medido", "corregido", "auto"):
            p.main_value = d["principal"]
        st = d.get("setup")
        if p.scale_arcsec_px and not isinstance(st, dict):
            self.oan_msg.setText(tr("D, B, λ y la escala son los de la última vez que usaste TurbuLENS."))
            self.oan_msg.setStyleSheet("")
            self.oan_msg.setVisible(True)
            self._restored = (p.D_cm, p.B_cm, p.lambda_nm, p.scale_arcsec_px)
        if isinstance(st, dict) and p.scale_arcsec_px:
            self._setup = st
            devs = self._setup_devices()
            if devs is None:
                self._setup = None
            else:
                tel, cam, mask = devs
                self._loading = True
                self.focal.setValue(tel.focal_mm)
                self.sensor.setValue(cam.sensor_w_mm)
                self.pix.setValue(cam.pixel_um)
                self.cam_kind.set_value("foto" if cam.video else "astro")
                self._fill_cameras(cam.key)
                self._loading = False
                self._show_setup(tr(" · el último montaje que aplicaste"))

    def _remember(self):
        import json

        p = self.s.params
        st = getattr(self, "_setup", None)
        if st and (p.scale_arcsec_px is None or abs(p.scale_arcsec_px - st["scale"]) > 1e-6):
            self._setup = st = None  # la escala se cambió a mano: ya no es el montaje
        self._sync_setup_msg()
        self.main.settings.setValue("parametros/ultimos", json.dumps(
            {"D": p.D_cm, "B": p.B_cm, "lam": p.lambda_nm, "scale": p.scale_arcsec_px, "setup": st,
             "exp": p.exposure_ms, "principal": p.main_value}))

    def _sync_setup_msg(self):
        """El aviso del montaje (o de «los valores de la última vez») solo se ve mientras siga siendo cierto."""
        p = self.s.params
        st = getattr(self, "_setup", None)
        if st:
            ok = p.scale_arcsec_px is not None and abs(p.scale_arcsec_px - st["scale"]) <= 1e-6
            if ok:  # D y B pueden haber cambiado a mano: el texto muestra los de ahora
                self.oan_msg.setText("✓ " + self._setup_text() + getattr(self, "_setup_extra", ""))
            self.oan_msg.setVisible(ok)
        elif getattr(self, "_measured", None) is not None and self._measured[0] == p.scale_arcsec_px:
            self.oan_msg.setText(self._measured[1])
            self.oan_msg.setStyleSheet("")
            self.oan_msg.setVisible(True)
        elif getattr(self, "_restored", None) is not None:
            same = (p.D_cm, p.B_cm, p.lambda_nm, p.scale_arcsec_px) == self._restored
            self.oan_msg.setVisible(same)
            if not same:
                self._restored = None
        else:
            self.oan_msg.setVisible(False)

    def _video_changed(self):
        """Con una cámara de fotos, la escala depende del ancho del video: se recalcula al abrir otro video."""
        s = self.s
        if s.info is None:
            return
        self.vid_w.setValue(int(s.info.width))
        devs = self._setup_devices()
        if devs is None:
            return
        tel, cam, mask = devs
        if not cam.video:
            return
        from ...core import devices as dv

        scale = dv.plate_scale(tel, cam, int(s.info.width))
        if abs(round(scale, 3) - (s.params.scale_arcsec_px or 0)) > 1e-6:
            self._apply_setup(tel, cam, mask, int(s.info.width), scale, keep_db=True)
            self._show_setup(tr(" · recalculada para un video de {} px de ancho").format(s.info.width))

    def _pick_out(self):
        d = choose_folder(self, "Carpeta de salida", self.out.text() or "")
        if d:
            self.out.setText(d)


# =============================================================================
class Worker(QObject):
    progress = Signal(int, int, float)
    live = Signal(object)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, reader, opts):
        super().__init__()
        self.reader = reader
        self.opts = opts
        self.cancel = threading.Event()

    def run(self):
        try:
            res = pipeline.run(self.reader, self.opts, progress=lambda a, b, f: self.progress.emit(a, b, f),
                               cancel=self.cancel, live=self.live.emit)
            self.done.emit(res)
        except Exception as exc:  # pragma: no cover
            import traceback

            self.failed.emit(f"{exc}\n\n{traceback.format_exc(limit=3)}")


class ProcessPage(Page):
    title = "Procesar"
    subtitle = "Separa el video en imágenes y mide la distancia entre los dos puntos en cada cuadro"
    help_text = ("<b>¿Qué pasa al procesar?</b><br>En cada cuadro del tramo se recorta la región (siguiendo a la estrella), "
                 "se guarda la imagen y se buscan los dos puntos. Su centro se calcula como un «centro de masa» de la luz, "
                 "con precisión menor a un píxel. Al terminar se calculan las estadísticas y el seeing.<br><br>"
                 "Puedes cancelar en cualquier momento.")

    def __init__(self, main):
        super().__init__(main)
        self.lay.addWidget(self.edu_tip(
            "En cada cuadro la app busca los dos puntos brillantes, calcula su <b>centroide</b> (el centro de masa de la luz) "
            "y mide la distancia entre ellos. Al final tendrás miles de distancias: una por cuadro."))
        row = QHBoxLayout()
        row.setSpacing(16)
        run = Card("Estado")
        self.state = label("Listo para empezar", "h2")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.detail = label("", "muted")
        self.start_b = button("▶  Iniciar", "primary", self.start)
        self.start_b.setMinimumHeight(44)
        self.cancel_b = button("■  Cancelar", slot=self.cancel)
        self.cancel_b.setEnabled(False)
        self.res_b = button("Ver resultados →", "primary", lambda: self.main.go("resultados"))
        self.res_b.setVisible(False)
        # Aviso llamativo: sin escala de placa no hay seeing.
        self.scale_warn = Card(kind="soft", margins=(14, 12, 14, 12))
        self.scale_warn_lbl = label("", wrap=True, rich=True)
        self.scale_warn.add(self.scale_warn_lbl, hbox(button("Ir a Parámetros", "primary", lambda: self.main.go("parametros")),
                                                       "stretch"))
        self.done_info = Card(kind="soft", margins=(14, 12, 14, 12))
        self.done_info.add(label("<b>Ya procesaste este tramo.</b> Si solo cambiaste los parámetros (D, B, λ, escala o altura), "
                                 "no hace falta volver a procesar ni generar las imágenes otra vez: los resultados ya se "
                                 "recalcularon con los valores nuevos.", wrap=True, rich=True),
                           hbox(button("Ver resultados actualizados →", "primary", lambda: self.main.go("resultados")), "stretch"))
        run.add(self.state, self.bar, self.detail, hbox(self.start_b, self.cancel_b, self.res_b, "stretch"))
        run.add(self._live_panel())
        run.lay.addStretch(1)
        self.lay.addWidget(self.scale_warn)
        self.lay.addWidget(self.done_info)
        self.sumc = Card("Resumen")
        self.sum_grid = QGridLayout()
        self.sum_grid.setVerticalSpacing(6)
        self.sumc.add(self.sum_grid)
        self.sumc.lay.addStretch(1)
        self.sumc.setMinimumWidth(300)
        row.addWidget(run, 3)
        row.addWidget(self.sumc, 2, Qt.AlignTop)
        self.lay.addLayout(row)
        self.lay.addStretch(1)
        self.thread = None
        self.worker = None
        self._live_res = None

    def _live_panel(self) -> QWidget:
        """Lo que se está midiendo, mientras se procesa: el recorte con los dos centroides y el seeing parcial."""
        from ..centroids import CentroidView
        from ..widgets import Sparkline

        self.live = QWidget()
        self.live.setObjectName("transparent")
        row = QHBoxLayout(self.live)
        row.setContentsMargins(0, 8, 0, 0)
        row.setSpacing(16)
        self.live_view = CentroidView()
        self.live_view.setFixedSize(240, 240)
        row.addWidget(self.live_view, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.live_title = label("Seeing parcial", "small")
        self.live_eps = label("—", "kpiAccent")
        self.live_eps_note = label("", "small", wrap=True)
        col.addWidget(self.live_title)
        col.addWidget(self.live_eps)
        col.addWidget(self.live_eps_note)
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(4)
        self.live_vals = {}
        for r, (k, t) in enumerate((("n", "Cuadros medidos"), ("det", "Con los dos puntos"), ("sep", "Separación"))):
            g.addWidget(label(t, "muted"), r, 0)
            v = label("—", "mono")
            g.addWidget(v, r, 1)
            self.live_vals[k] = v
        g.setColumnStretch(1, 1)
        col.addSpacing(6)
        col.addLayout(g)
        col.addSpacing(6)
        self.live_spark = Sparkline(height=70)
        col.addWidget(self.live_spark)
        col.addStretch(1)
        row.addLayout(col, 3)
        self.live.setVisible(False)
        return self.live

    def _live_reset(self):
        self._live_rows = []
        self._live_n = self._live_nv = 0
        self._live_t1, self._live_t2 = [], []
        self._live_stats_t = 0.0
        self.live_eps.setText("—")
        self.live_eps_note.setText(tr("Se calcula con lo que va medido; el valor final sale al terminar."))
        for v in self.live_vals.values():
            v.setText("—")
        self.live_spark.set_values(None)
        self.live_view.img = None
        self.live_view.update()

    def _live(self, d):
        """Llega un bloque recién medido desde el hilo de procesamiento."""
        if self.thread is None:
            return
        rows = d.get("rows")
        if rows is not None and rows.size:
            self._live_rows.append(rows)
            # Los contadores siguen al cuadro que se ve; el seeing parcial se recalcula dos veces por segundo.
            self._live_n += int(rows.size)
            self._live_nv += int(rows["valid"].sum())
            self.live_vals["n"].setText(miles(self._live_n))
            self.live_vals["det"].setText(f"{fnum(100.0 * self._live_nv / max(1, self._live_n), 1)} %")
        x1, y1, x2, y2, ok = d.get("spots", (0, 0, 0, 0, False))
        if ok:
            # Mismo color para el mismo punto aunque el detector los intercambie
            if self._live_t1 and math.dist((x1, y1), self._live_t1[-1]) > math.dist((x1, y1), self._live_t2[-1]):
                x1, y1, x2, y2 = x2, y2, x1, y1
            self._live_t1 = (self._live_t1 + [(x1, y1)])[-16:]
            self._live_t2 = (self._live_t2 + [(x2, y2)])[-16:]
        frame = int(rows["frame"][-1]) if rows is not None and rows.size else 0
        self.live_view.set_frame(d["crop"], (x1, y1), (x2, y2), ok, self._live_t1[:-1], self._live_t2[:-1],
                                 tr("cuadro {}").format(miles(frame)))
        now = time.monotonic()
        if now - self._live_stats_t >= 0.5:
            self._live_stats_t = now
            self._live_stats()

    def _live_stats(self):
        if not self._live_rows:
            return
        rows = np.concatenate(self._live_rows) if len(self._live_rows) > 1 else self._live_rows[0]
        self._live_rows = [rows]
        n = int(rows.size)
        valid = rows["valid"].astype(bool)
        nv = int(valid.sum())
        self.live_vals["n"].setText(miles(n))
        self.live_vals["det"].setText(f"{fnum(100.0 * nv / max(1, n), 1)} %")
        sep = np.hypot(rows["x2"] - rows["x1"], rows["y2"] - rows["y1"])[valid]
        if sep.size:
            self.live_vals["sep"].setText(f"{fnum(float(np.mean(sep)), 2)} px · σ {fnum(float(np.std(sep)), 3)}")
            self.live_spark.set_values(sep[-400:], tr("Separación en los últimos cuadros (px)"))
        sess = getattr(self, "_session", None)
        if sess is None or nv < 30:
            return
        from ...core.dimm import analyze

        try:
            d = analyze(rows, sess.params)
        except Exception:
            return
        if math.isfinite(d.eps):
            self.live_eps.setText(fnum(d.eps, 2, "″") + (f" <span style='font-size:15px'>± {fnum(d.eps_err, 2)}</span>"
                                                          if math.isfinite(d.eps_err) else ""))
            self.live_eps_note.setText(tr("Con {} cuadros; el valor final sale al terminar.").format(miles(d.n_used)))
        elif not sess.params.scale_arcsec_px:
            self.live_eps.setText("—")
            self.live_eps_note.setText(tr("Sin escala de placa no hay seeing: se mide solo en píxeles."))

    def refresh(self):
        s = self.s
        self.live.setVisible(self.thread is not None or (s.result is not None and s.result is self._live_res))
        while self.sum_grid.count():
            it = self.sum_grid.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        if s.info is None:
            self.start_b.setEnabled(False)
            self.state.setText("Primero carga un video")
            return
        no_scale = not s.params.scale_arcsec_px
        self.scale_warn.setVisible(no_scale)
        if no_scale:
            self.scale_warn_lbl.setText(
                f"<span style='color:{theme.pal['bad']}; font-weight:700'>⚠ " + tr("Falta la escala de placa (″/px).") +
                "</span> " + tr("Sin ella no se puede calcular el seeing. Escríbela en Parámetros (o calcúlala con el "
                                "tamaño de píxel y la focal) antes de procesar."))
        self.done_info.setVisible(self._same_as_result() and self.thread is None)
        if self.thread is None:
            self.start_b.setEnabled(not no_scale)
            self.start_b.setToolTip("Primero escribe la escala de placa en Parámetros" if no_scale else "")
        n = s.tout - s.tin + 1
        nsave = (n + s.every_n - 1) // s.every_n if s.save_images else 0
        rows = [("Video", s.info.name), ("Tramo", f"{fmt_time(s.tin / s.info.fps)} – {fmt_time(s.tout / s.info.fps)}"),
                ("Cuadros a medir", miles(n)), ("Región", f"{s.roi[2]} × {s.roi[3]} px" + (tr(" · con seguimiento") if s.track else "")
                 + (tr(" · tamaño automático") if s.auto_size else "")),
                ("Calibración", tr("dark y flat") if s.calibration_active() else "—"),
                ("Imágenes", f"{miles(nsave)} · {FORMATS[s.fmt]['label']}" if s.save_images else "No se guardan"),
                ("Escala", fnum(s.params.scale_arcsec_px, 3, " ″/px") if s.params.scale_arcsec_px else "Falta (sin seeing)"),
                ("Salida", s.out_dir if s.save_images else "—")]
        for r, (k, v) in enumerate(rows):
            self.sum_grid.addWidget(label(k, "muted"), r, 0, Qt.AlignTop)
            self.sum_grid.addWidget(label(v, wrap=True), r, 1)
        if s.result is not None and self.thread is None:
            self.res_b.setVisible(True)

    def _same_as_result(self) -> bool:
        """¿El resultado actual es de este mismo video y tramo? (entonces no hace falta reprocesar)"""
        s = self.s
        r = s.result
        if r is None or s.info is None:
            return False
        return (r.video.get("path") == s.info.path and r.options.start == s.tin and r.options.stop == s.tout)

    def start(self):
        s = self.s
        if s.info is None or self.thread is not None:
            return
        if not s.params.scale_arcsec_px:
            notify(self, "Falta la escala de placa", "Sin la escala de placa no se puede calcular el seeing. "
                   "Escríbela en Parámetros antes de procesar.", "warning")
            self.main.go("parametros")
            return
        if not self.main.keep_unsaved(s, "antes de procesar de nuevo"):
            return
        roi = s.roi
        if s.track and s.tin != s.roi_frame:
            try:
                f = s.frame_image(s.tin)
                x, y, w, h = roi
                cx, cy = pipeline.find_star(f, near=(x + w / 2, y + h / 2), radius=int(4 * max(w, h)))
                roi = (int(round(cx - w / 2)), int(round(cy - h / 2)), w, h)
            except Exception:
                pass
        base = os.path.splitext(s.info.name)[0][:40].replace(" ", "_") or "cuadro"
        try:
            cal = s.calibration_arrays()
        except Exception as exc:
            notify(self, "Calibración", tr("No se pudo usar el dark o el flat:") + f"\n{exc}", "warning")
            return
        opts = pipeline.ProcessOptions(roi=roi, start=s.tin, stop=s.tout, track=s.track, save_images=s.save_images,
                                       fmt=s.fmt, every_n=s.every_n, out_dir=s.out_dir if s.save_images else "",
                                       base_name=base, auto_size=s.auto_size, calibration=cal)
        if s.save_images:
            try:
                os.makedirs(s.out_dir, exist_ok=True)
            except OSError as exc:
                notify(self, "Carpeta de salida", tr("No se pudo crear la carpeta:") + f"\n{exc}", "warning")
                return
        # Lector propio para el hilo (el de la vista previa sigue libre)
        from ...core.video import VideoReader

        reader = VideoReader(s.info.path)
        self.thread = QThread(self)
        self.worker = Worker(reader, opts)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self._progress)
        self.worker.live.connect(self._live)
        self.worker.done.connect(self._done)
        self.worker.failed.connect(self._failed)
        self._reader = reader
        self._session = s
        self.start_b.setEnabled(False)
        self.cancel_b.setEnabled(True)
        self.res_b.setVisible(False)
        self.state.setText("Procesando…")
        self.bar.setValue(0)
        self._live_reset()
        self.live.setVisible(True)
        self.main.set_busy(True)
        self.thread.start()

    def _progress(self, a, b, fps):
        self.bar.setValue(int(1000 * a / max(1, b)))
        eta = (b - a) / fps if fps > 0 else 0
        self.detail.setText(tr("{} de {} cuadros · {} cuadros/s · faltan ~{}").format(miles(a), miles(b), fnum(fps, 0), fmt_time(eta)))

    def _finish_thread(self):
        if self.thread is not None:
            self.thread.quit()
            self.thread.wait(5000)
        try:
            self._reader.close()
        except Exception:
            pass
        self.thread = None
        self.worker = None
        self.start_b.setEnabled(True)
        self.cancel_b.setEnabled(False)
        self.main.set_busy(False)

    def _done(self, res):
        sess = self._session
        self._finish_thread()
        self._live_stats()
        self._live_res = res
        if res.cancelled:
            self.state.setText("Cancelado")
            self.detail.setText(tr("Se alcanzaron a medir {} cuadros.").format(miles(res.meas.size)))
            if res.meas.size < 10:
                return
        else:
            self.state.setText("Listo ✓")
            self.bar.setValue(1000)
            self.detail.setText(tr("{} cuadros en {} s · {} imágenes guardadas").format(
                miles(res.meas.size), fnum(res.elapsed_s, 1), miles(res.n_saved))
                + (" · " + " ".join(pipeline.note_text(n, tr) for n in res.notes) if res.notes else ""))
        sess.set_result(res)
        self.res_b.setVisible(True)
        if not res.cancelled and sess is self.s:
            self.main.go("resultados")

    def _failed(self, msg):
        self._finish_thread()
        self.live.setVisible(False)
        self.state.setText("Ocurrió un error")
        notify(self, "Error al procesar", msg, "error")

    def cancel(self):
        if self.worker is not None:
            self.worker.cancel.set()
            self.state.setText("Cancelando…")


# =============================================================================
def created_msg(n: int, base: str) -> str:
    if n == 1:
        return tr("Listo: se creó un archivo con el prefijo «{}».").format(base)
    return tr("Listo: se crearon {} archivos con el prefijo «{}».").format(n, base)


def export_panel(owner, on_export, include_report=True, title="Exportar", default_folder=None):
    """Exportar en dos pasos: 1) elegir formatos y carpeta, 2) «Generar» crea los archivos.

    ``on_export(formats, folder, msg)`` hace el trabajo y devuelve la lista de archivos creados.
    """
    card = Card(title, help_text=(
        "<b>Formatos</b><ul style='margin-left:-16px'>"
        "<li><b>Datos</b>: CSV (hojas de cálculo), Excel, JSON (programación), NumPy (Python) y tabla FITS (astronomía).</li>"
        "<li><b>Gráficas</b>: «PDF solo gráficas» reúne las gráficas sin texto; PNG y SVG guardan cada gráfica por separado.</li>"
        "<li><b>Informe</b>: PDF con el resumen, los parámetros y las gráficas.</li></ul>"
        "<b>Pasos</b>: elige los formatos, revisa la carpeta de destino (o cámbiala con «Cambiar carpeta…») y pulsa "
        "<b>Generar</b>. Los archivos se crean en ese momento, nunca antes."))
    groups = [("Datos", DATA_FORMATS), ("Gráficas", CHART_FORMATS)]
    if include_report:
        groups.append(("Informe", REPORT_FORMATS))
    chips = {}
    grid = QGridLayout()
    grid.setHorizontalSpacing(12)
    grid.setVerticalSpacing(8)
    for r, (gt, opts) in enumerate(groups):
        cg = ChipGroup(list(opts.items()), multi=True)
        chips[gt] = cg
        lb = label(gt, "small")
        lb.setMinimumWidth(70)
        grid.addWidget(lb, r, 0)
        grid.addWidget(cg, r, 1)
    grid.setColumnStretch(1, 1)
    chips["Datos"].set_values(["csv", "xlsx"])
    chips["Gráficas"].set_values(["pdfg"])
    card.add(grid)
    card._folder = ""
    folder_lbl = label("", "small")
    folder_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
    msg = label("", "small", wrap=True)

    def formats():
        return [k for c in chips.values() for k in c.values()]

    def set_folder(path):
        card._folder = path or ""
        if card._folder:
            folder_lbl.setText(tr("Carpeta de destino: {}").format(card._folder))
        else:
            folder_lbl.setText(tr("Carpeta de destino: aún no elegida"))
        gen_b.setEnabled(bool(card._folder))

    def pick():
        start = card._folder or (default_folder() if callable(default_folder) else "")
        f = choose_folder(owner, "Carpeta para exportar", start)
        if f:
            set_folder(f)
            msg.setText(tr("Pulsa «Generar» para crear los archivos."))
            view_b.setVisible(False)

    def generate():
        fm = formats()
        if not fm:
            msg.setText(tr("Elige al menos un formato."))
            return
        if not card._folder:
            pick()
            if not card._folder:
                return
        out = on_export(fm, card._folder, msg)
        view_b.setVisible(bool(out))

    pick_b = button("Cambiar carpeta…", slot=pick, tip="Elige la carpeta donde se crearán los archivos")
    gen_b = button("Generar", "primary", generate, tip="Crea los archivos en la carpeta de destino")
    view_b = button("Ver archivos", None, lambda: card._folder and open_folder(card._folder, owner),
                    tip="Abre la carpeta de destino en el explorador de archivos")
    view_b.setVisible(False)
    card.add(label(AUTO_NAME_NOTE, "small", wrap=True))
    card.add(hbox(folder_lbl, "stretch", pick_b))
    card.add(hbox(gen_b, msg, "stretch", view_b))
    card.chips = chips
    card.set_folder = set_folder
    card.reset = lambda: (msg.setText(""), view_b.setVisible(False))
    set_folder("")
    return card


def open_folder(path, parent=None):
    """Abre una carpeta en el explorador del sistema; avisa si ya no existe."""
    import subprocess
    import sys

    if not path or not os.path.isdir(path):
        if parent is not None:
            notify(parent, "Abrir carpeta", tr("La carpeta no existe:") + f"\n{path or '—'}", "warning")
        return
    try:
        if sys.platform.startswith("win"):
            os.startfile(os.path.normpath(path))  # noqa: S606
            return
        if sys.platform == "darwin":
            subprocess.Popen(["open", path])
            return
    except OSError:
        pass
    if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
        try:
            subprocess.Popen(["xdg-open", path])
        except OSError:
            if parent is not None:
                notify(parent, "Abrir carpeta", tr("No se pudo abrir la carpeta:") + f"\n{path}", "warning")


CORR_HELP = (
    "<b>¿Qué es r?</b><br>El coeficiente de correlación de Pearson (de −1 a 1) dice si dos movimientos varían juntos "
    "(r &gt; 0), en sentidos opuestos (r &lt; 0) o sin relación (r ≈ 0). El movimiento diferencial se separa en una componente "
    "<b>longitudinal</b> (a lo largo de la línea que une los orificios) y una <b>transversal</b> (perpendicular)."
    "<ul style='margin-left:-16px'>"
    "<li><b>r longitudinal–transversal</b>: debe estar cerca de 0 (|r| &lt; 0,2). Un |r| grande delata algo que no es "
    "turbulencia: vibración o viento en una dirección, cambios de foco o spots confundidos.</li>"
    "<li><b>r entre los dos spots</b>: cerca de 1, domina el movimiento común (vibración o seguimiento), que el DIMM cancela; "
    "entre 0 y 1 es lo normal; cerca de 0, cada orificio ve turbulencia independiente; negativo, cambios de foco o errores "
    "de detección.</li>"
    "<li><b>σt/σl</b>: si se parece al teórico √(Kt/Kl), la turbulencia se comporta como predice el modelo.</li></ul>"
    "En el modo educativo, la lección «Correlación» explica paso a paso cómo leer r con los valores de tu análisis.")


class ResultsPage(Page):
    title = "Resultados"
    subtitle = ""

    def __init__(self, main):
        super().__init__(main)
        self.labelEdit = QLineEdit()
        self.labelEdit.setPlaceholderText("Etiqueta (opcional), ej. «Altair, noche 1»")
        self.labelEdit.setFixedWidth(260)
        self.save_b = button("Guardar en historial", "primary", self.save,
                             tip="Guarda este análisis en el historial. Puedes guardarlo otra vez, por ejemplo con otra "
                                 "etiqueta o después de cambiar los parámetros.")
        self.saved_lbl = label("", "small")
        self.head.addWidget(self.saved_lbl)
        self.head.addWidget(self.labelEdit)
        self.head.addWidget(self.save_b)

        self.empty = Card()
        self.empty.add(label("Aún no hay resultados", "h2"),
                       label("Carga un video y procésalo para ver aquí el seeing, las estadísticas y las gráficas.", "muted", wrap=True),
                       hbox(button("Ir a procesar", "primary", lambda: self.main.go("procesar")), "stretch"))
        self.lay.addWidget(self.empty)

        self.body = QWidget()
        self.body.setObjectName("transparent")
        b = QVBoxLayout(self.body)
        b.setContentsMargins(0, 0, 0, 0)
        b.setSpacing(14)
        self.note = Card(kind="soft", margins=(14, 10, 14, 10))
        self.note_lbl = label("", wrap=True)
        self.note.add(self.note_lbl)
        b.addWidget(self.note)
        k = QGridLayout()
        k.setSpacing(12)
        self.k_eps = Kpi("Seeing estimado", accent=True, help_text=(
            "<b>Seeing (ε)</b>: el tamaño angular con que la turbulencia «borronea» una estrella, en segundos de arco (″). "
            "Es el promedio de los valores longitudinal y transversal. ≈1″ excelente, 2–3″ aceptable, más de 3″ muy turbulento."
            "<br><br>El número pequeño (<b>±</b>) es la incertidumbre estadística (1 σ): cuánto cambiaría el valor con otro "
            "tramo igual de largo del mismo cielo. Crece si hay pocos cuadros o si los cuadros seguidos se parecen mucho. "
            "No incluye errores de la escala de placa ni del tiempo de exposición."))
        self.k_l = Kpi("Seeing longitudinal", help_text="Calculado con la varianza del movimiento <b>a lo largo</b> de la línea que une los dos orificios.")
        self.k_t = Kpi("Seeing transversal", help_text="Calculado con la varianza del movimiento <b>perpendicular</b> a la línea que une los orificios. Debe parecerse al longitudinal.")
        self.k_r0 = Kpi("Parámetro de Fried r0", help_text="Diámetro de una «celda» de aire en la que la turbulencia casi no deforma la luz. Más grande = mejor cielo.")
        self.k_sep = Kpi("Separación media")
        self.k_sd = Kpi("Corregido por exposición", help_text=(
            "<b>Seeing corregido por el tiempo de exposición</b><br>Cada cuadro del video integra la luz durante una "
            "fracción de segundo, y en ese tiempo el viento promedia parte del movimiento de los puntos: el seeing medido "
            "sale <b>menor</b> que el real. Con cámaras de fotos y celulares, que graban a 1/30 o 1/60 s, la diferencia "
            "es grande.<br><br>TurbuLENS compara el seeing de los cuadros sueltos (ε₁) con el de parejas de cuadros "
            "seguidos promediadas, que equivalen al doble de exposición (ε₂), y extrapola a exposición cero con la "
            "fórmula de Tokovinin (2002): <b>ε₀ = ε₁^1,75 · ε₂^−0,75</b>.<br><br>Es una estimación: supone que la "
            "exposición dura casi lo mismo que un cuadro. Si la correlación entre cuadros seguidos (r₁) es casi 0, "
            "el video es demasiado lento para congelar la turbulencia y este valor es el más cercano al seeing real; "
            "si r₁ es alta, los dos valores se parecen."))
        self.k_n = Kpi("Cuadros usados", help_text="Cuadros con los dos puntos detectados, tras descartar datos atípicos (más de 5 σ robustas de la mediana).")
        self.k_z = Kpi("Seeing en el cenit", help_text="Seeing corregido a la vertical con la altura de la estrella: ε·(cos z)^(3/5).")
        for i, w in enumerate((self.k_eps, self.k_l, self.k_t, self.k_r0, self.k_sep, self.k_sd, self.k_n, self.k_z)):
            k.addWidget(w, i // 4, i % 4)
        b.addLayout(k)
        self.c_hist = charts.ChartWidget(min_h=300)
        self.c_sc = charts.ChartWidget(min_h=240)
        self.c_t = charts.ChartWidget(min_h=240)
        r1 = QHBoxLayout()
        r1.setSpacing(12)
        ca = Card("Centroides cuadro a cuadro", margins=(12, 10, 12, 10), help_text=(
            "<b>¿Qué es el centroide?</b><br>Cada punto de la imagen doble ocupa varios píxeles. El <b>centroide</b> es su "
            "«centro de masa de la luz»: el promedio de las posiciones de los píxeles, pesado por su brillo. Por eso puede caer "
            "<b>entre</b> píxeles y medir movimientos de centésimas de píxel.<br><br>"
            "La animación muestra una muestra de los cuadros procesados: las cruces son los centroides que encontró "
            "TurbuLENS y la línea punteada es la distancia que se mide en cada cuadro. Con <b>Rastro</b> se ven las posiciones "
            "anteriores: así se ve cómo la turbulencia mueve cada punto.<ul style='margin-left:-16px'>"
            "<li><b>▶</b> reproduce o pausa; <b>&lt;</b> y <b>&gt;</b> avanzan un cuadro de la muestra.</li>"
            "<li>La barra permite ir a cualquier cuadro y la lista cambia la velocidad.</li></ul>"))
        from ..centroids import CentroidPlayer

        self.player = CentroidPlayer()
        self.player.setMinimumHeight(380)
        ca.add(self.player)
        ch = Card(margins=(8, 8, 8, 8))
        ch.add(self.c_hist)
        r1.addWidget(ca, 2)
        r1.addWidget(ch, 3)
        b.addLayout(r1)
        r2 = QHBoxLayout()
        r2.setSpacing(12)
        ct = Card(margins=(8, 8, 8, 8))
        ct.add(self.c_t, hbox(label("Una subida aislada de σ suele ser un golpe al telescopio o una ráfaga de viento.", "small"),
                              "stretch", button("Ajustar el tramo y procesar de nuevo", slot=lambda: self.main.go("region"))))
        cs = Card(margins=(8, 8, 8, 8))
        self.corr_lbl = label("", "small", wrap=True)
        cs.add(self.c_sc, hbox(self.corr_lbl, "stretch", HelpButton(CORR_HELP)))
        r2.addWidget(ct, 3)
        r2.addWidget(cs, 2)
        b.addLayout(r2)
        self.lay_edu_centroid = self.edu_tip(
            "<b>Mira la animación:</b> TurbuLENS no adivina dónde están los puntos; los calcula en cada cuadro como el centro "
            "de masa de la luz. Fíjate en que los dos puntos no se mueven igual: esa diferencia es lo que mide la turbulencia.")
        b.addWidget(self.lay_edu_centroid)
        self.edu = self.edu_tip(
            "<b>Lee la gráfica:</b> el histograma muestra cuántos cuadros tuvieron cada distancia. Tiene forma de campana: casi "
            "todas las medidas están cerca de la media y pocas lejos. Qué tan <b>ancha</b> es la campana (σ) dice cuánta "
            "turbulencia hay. En el menú <b>Estadística</b> puedes explorar estos mismos datos paso a paso.")
        b.addWidget(self.edu)
        self.exp = export_panel(self, self.export, default_folder=lambda: self._export_default())
        b.addWidget(self.exp)
        b.addLayout(hbox(button("Abrir carpeta de cuadros", slot=lambda: self.s.result and open_folder(self.s.result.out_dir, self)),
                         "stretch", label("Seeing calculado con el modelo de Tokovinin (2002), a partir de la varianza del "
                                          "movimiento diferencial.", "small")))
        self.lay.addWidget(self.body)
        self.lay.addStretch(1)

    def refresh(self):
        s = self.s
        has = s.result is not None and s.dimm is not None
        self.empty.setVisible(not has)
        self.body.setVisible(has)
        self.save_b.setVisible(has)
        self.labelEdit.setVisible(has)
        if not has:
            self.sub.setText("")
            return
        d = s.dimm
        r = s.result
        fps = r.video.get("fps", 30)
        self.sub.setText(tr("{} · tramo {} – {} · {} cuadros").format(
            r.video.get('name'), fmt_time(r.options.start / fps), fmt_time(r.options.stop / fps), miles(d.n_frames)))
        self.sub.setVisible(True)
        pal = theme.pal
        corr = d.main_kind == "corregido"
        q = quality_label(d.eps_main)
        qcol = pal["good"] if q == "Excelente" else (pal["warn"] if q == "Aceptable" else (pal["bad"] if q == "Muy turbulento" else pal["muted"]))
        err = (f" <span style='font-size:16px'>± {fnum(d.eps_err, 2)}</span>"
               if math.isfinite(getattr(d, "eps_err", float("nan"))) and not corr else "")
        self.k_eps.t.setText(tr("Seeing corregido por exposición") if corr else tr("Seeing estimado"))
        self.k_eps.set(fnum(d.eps_main, 2, "″") + err, q, qcol)
        self.k_l.set(fnum(d.eps_l, 2, "″"), f"σ = {fnum(d.sigma_l_px, 3)} px")
        self.k_t.set(fnum(d.eps_t, 2, "″"), f"σ = {fnum(d.sigma_t_px, 3)} px")
        self.k_r0.set(fnum(d.r0_cm, 1, " cm"), "")
        sc = s.params.scale_arcsec_px
        self.k_sep.set(fnum(d.mean_sep_px, 2, " px"), tr("σ = {} px · {}″ en el cielo").format(
            fnum(d.std_sep_px, 3), fnum(d.mean_sep_px * sc, 2)) if sc else tr("σ = {} px").format(fnum(d.std_sep_px, 3)))
        if corr:  # el principal es el corregido: esta tarjeta muestra el medido
            self.k_sd.t.setText(tr("Medido (sin corregir)"))
            self.k_sd.set(fnum(d.eps, 2, "″") + (f" <span style='font-size:16px'>± {fnum(d.eps_err, 2)}</span>"
                                                  if math.isfinite(d.eps_err) else ""),
                          tr("r₁ entre cuadros seguidos = {}").format(fnum(d.corr_lag1, 2)))
        else:
            self.k_sd.t.setText(tr("Corregido por exposición"))
            self.k_sd.set(fnum(d.eps_exp, 2, "″"), tr("r₁ entre cuadros seguidos = {}").format(fnum(d.corr_lag1, 2)))
        pct = 100 * d.n_used / max(1, d.n_frames)
        self.k_n.set(miles(d.n_used), tr("{} % del tramo · {} sin detección").format(fnum(pct, 1), miles(d.n_frames - d.n_detected)))
        self.k_z.set(fnum(d.eps_main_zenith, 2, "″"), tr("masa de aire {}").format(fnum(d.airmass, 2)) if math.isfinite(d.airmass) else "indica la altura en Parámetros")
        notes = []
        if not sc:
            notes.append(tr("<b>Falta la escala de placa:</b> ingrésala en Parámetros para obtener el seeing en segundos de "
                            "arco. El resultado se recalcula al instante, sin volver a procesar."))
        if sc and d.exposure_long and math.isfinite(d.eps_exp):
            ex = s.params.exposure_ms
            why = (tr("la exposición de cada cuadro ({} ms) es más larga que los 10 ms de un DIMM profesional").format(fnum(ex, 1))
                   if ex is not None and ex >= 10 else
                   tr("la corrección por exposición sube el seeing un {} %").format(fnum(d.exp_bias_pct, 0)))
            if corr:
                notes.append(tr("<b>Valor principal corregido por exposición</b> ({}): {}″. El medido, sin corregir, es {}″. "
                                "Lo puedes cambiar en Parámetros.").format(why, fnum(d.eps_exp, 2), fnum(d.eps, 2)))
            else:
                notes.append(tr("<b>Exposición larga:</b> {}. El viento promedia parte del movimiento en cada cuadro y el "
                                "seeing medido ({}″) sale bajo; corregido por exposición es {}″. En Parámetros puedes "
                                "usar el corregido como valor principal.").format(why, fnum(d.eps, 2), fnum(d.eps_exp, 2)))
        if r.notes:
            notes += [pipeline.note_text(n, tr) for n in r.notes]
        if r.cancelled:
            notes.append(tr("El procesamiento se canceló: estos resultados son parciales."))
        if not reports.has_data(d):
            notes.insert(0, tr("<b>No se detectaron los dos puntos de la estrella</b> ({} cuadros válidos de {}). Las gráficas "
                               "quedan vacías. Revisa en «Recorte y tramo» que el recuadro contenga la imagen doble y que el "
                               "tramo tenga la estrella, o ajusta el tamaño de los puntos en Parámetros.").format(
                miles(d.n_used), miles(d.n_frames)))
        self.note.setVisible(bool(notes))
        self.note_lbl.setText("<br>".join(notes))
        self.specs = reports.analysis_charts(d, r.meas["t"], fps)
        self.corr_lbl.setText(tr("r longitudinal–transversal = {} · r entre spots = {} / {} · σt/σl = {} (teórico {})").format(
            fnum(d.corr_lt, 2), fnum(d.corr_spots_l, 2), fnum(d.corr_spots_t, 2), fnum(d.sigma_ratio, 2),
            fnum(d.sigma_ratio_expected, 2)))
        if getattr(self, "_player_src", None) is not r:
            self._player_src = r
            self.player.set_data(r.preview_frames, r.preview_rows, r.meas, d.arrays.get("used"), fps)
        self.c_hist.set_spec(self.specs[0])
        self.c_t.set_spec(self.specs[1])
        self.c_sc.set_spec(self.specs[2])
        if not reports.has_data(d):
            for kp in (self.k_eps, self.k_l, self.k_t, self.k_r0, self.k_sep, self.k_sd, self.k_z):
                kp.set("—", "sin datos")
            self.corr_lbl.setText("")
        self.on_theme(pal)
        self.saved_lbl.setText(tr("Guardado ✓ (#{})").format(s.saved_id) if s.saved_id else "")
        if getattr(self, "_exp_src", None) is not r:
            self._exp_src = r
            self.exp.reset()
            if not self.exp._folder:
                self.exp.set_folder(self._export_default())

    def on_theme(self, pal):
        for c in (self.c_hist, self.c_sc, self.c_t):
            c.set_palette(pal)

    def save(self):
        s = self.s
        if s.result is None:
            return
        rid = s.save_to_history(self.labelEdit.text().strip())
        self.saved_lbl.setText(tr("Guardado ✓ (#{})").format(rid))

    def export(self, formats, folder, msg):
        s = self.s
        if s.result is None:
            return []
        base = free_base(folder, os.path.splitext(s.result.video.get("name", "turbulens"))[0][:40].replace(" ", "_"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            rec = s.record()
            out = export_analysis(rec, s.result.meas, s.dimm, formats, folder, base)
            out += reports.export_analysis_charts(self.specs, formats, folder, base, rec)
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            msg.setText(tr("No se pudo exportar."))
            notify(self, "Exportar", tr("No se pudo exportar:") + f"\n{exc}", "warning")
            return []
        QApplication.restoreOverrideCursor()
        msg.setText(created_msg(len(out), base))
        return out

    def _export_default(self):
        s = self.s
        if s.result is not None and s.result.out_dir and os.path.isdir(s.result.out_dir):
            return s.result.out_dir
        if s.info is not None:
            return os.path.dirname(s.info.path)
        return ""


# =============================================================================
class _SortItem(QTableWidgetItem):
    """Celda que se ordena por un valor propio (números, fechas) y no por el texto que se ve («1,10″»)."""

    def __lt__(self, other):
        a, b = self.data(Qt.UserRole + 1), other.data(Qt.UserRole + 1)
        if a is None and b is None:
            return super().__lt__(other)
        if a is None or b is None:
            return b is None  # las celdas sin valor quedan al final
        try:
            return a < b
        except TypeError:
            return str(a) < str(b)


class HistoryPage(Page):
    title = "Historial"
    subtitle = ""

    # Lo que más se compara (etiqueta y seeing) va primero; el detalle, a la derecha.
    COLS = ["", "#", "Etiqueta", "Seeing (″)", "Corregido (″)", "r0 (cm)", "Guardado", "Video", "Tramo", "Cuadros",
            "σ (px)", "Escala (″/px)", "Modo", "Notas"]

    def __init__(self, main):
        super().__init__(main)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSortIndicatorShown(True)
        self.table.setToolTip(tr("Doble clic en un análisis para abrirlo en Resultados. Clic en un título para ordenar."))
        self.table.setMinimumHeight(220)
        self.table.itemChanged.connect(lambda *_: self._chart())
        self.table.itemDoubleClicked.connect(lambda *_: self._open())
        self.empty = Card()
        self.empty.add(label("Aún no hay análisis guardados", "h2"),
                       label("En Resultados pulsa «Guardar en historial». Guarda varios tramos, noches o escalas para compararlos.",
                             "muted", wrap=True))
        self.lay.addWidget(self.empty)
        self.content = QWidget()
        self.content.setObjectName("transparent")
        c = QVBoxLayout(self.content)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(12)
        self.open_b = button("Abrir en Resultados", "primary", self._open,
                             tip="Abre el análisis marcado en la tabla (también con doble clic)")
        self.notes_b = button("Etiqueta y notas…", slot=self._notes)
        c.addLayout(hbox(self.open_b, self.notes_b, button("Seleccionar todo", slot=self._all),
                         button("Eliminar seleccionados", slot=self._delete), "stretch"))
        c.addWidget(label("Las casillas eligen qué análisis se comparan en la gráfica, se exportan o se eliminan; la "
                          "fila marcada es la que se abre o se edita.", "small", wrap=True))
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.table, 3)
        cc = Card(margins=(8, 8, 8, 8))
        self.chart = charts.ChartWidget(min_h=240)
        cc.add(self.chart)
        row.addWidget(cc, 2)
        c.addLayout(row)
        self.exp = export_panel(self, self.export, title="Exportar los análisis seleccionados")
        c.addWidget(self.exp)
        self.lay.addWidget(self.content)
        self.lay.addStretch(1)
        self._rows = []
        self._by_id = {}

    def refresh(self):
        s = self.s
        self.h1.setText("Mis mediciones" if self.is_edu else "Historial de estadísticas")
        self.sub.setText("Compara noches y épocas del año (es el mismo en los modos medición y educativo).")
        self.sub.setVisible(True)
        self._rows = s.history.list()
        self._by_id = {int(r["id"]): r for r in self._rows}
        has = bool(self._rows)
        self.empty.setVisible(not has)
        self.content.setVisible(has)
        # Al volver a llenar la tabla se conservan las casillas y el orden que eligió el usuario.
        prev_unchecked = getattr(self, "_unchecked", set())
        hdr = self.table.horizontalHeader()
        sort_col, sort_ord = hdr.sortIndicatorSection(), hdr.sortIndicatorOrder()
        self.table.setSortingEnabled(False)
        self.table.blockSignals(True)
        self.table.clearContents()
        self.table.setRowCount(len(self._rows))
        for i, r in enumerate(self._rows):
            rid = int(r["id"])
            chk = _SortItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Unchecked if rid in prev_unchecked else Qt.Checked)
            chk.setData(Qt.UserRole, rid)
            chk.setData(Qt.UserRole + 1, 0 if rid in prev_unchecked else 1)
            self.table.setItem(i, 0, chk)
            fps = r.get("fps") or 30
            modo = {"analisis": tr("Medición"), "educativo": tr("Educativo")}.get(r.get("modo") or "", "—")
            start, stop = (r.get("start") or 0), (r.get("stop") or 0)
            eps, err = r.get("eps"), r.get("eps_err")
            seeing = fnum(eps, 2) + (f" ± {fnum(err, 2)}" if isinstance(err, (int, float)) and math.isfinite(err) else "")
            cells = [(str(rid), rid), (r.get("label") or "", (r.get("label") or "").lower()), (seeing, eps),
                     (fnum(r.get("eps_exp"), 2), r.get("eps_exp")), (fnum(r.get("r0_cm"), 1), r.get("r0_cm")),
                     (r.get("created") or "", r.get("created") or ""), (r.get("video_name") or "", (r.get("video_name") or "").lower()),
                     (f"{fmt_time(start / fps)}–{fmt_time(stop / fps)}", start / fps),
                     (miles(r.get("n_used") or 0), r.get("n_used") or 0), (fnum(r.get("std_sep_px"), 3), r.get("std_sep_px")),
                     (fnum(r.get("scale"), 3), r.get("scale")), (modo, modo), (r.get("notes") or "", (r.get("notes") or "").lower())]
            for j, (text, key) in enumerate(cells, start=1):
                it = _SortItem(text)
                if isinstance(key, float) and not math.isfinite(key):
                    key = None
                it.setData(Qt.UserRole + 1, key)
                if j in (1, 3, 4, 5, 9, 10, 11):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if j == 3:
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                if j == 7:
                    it.setToolTip(r.get("video_path") or "")
                if j == 13 and text:
                    it.setToolTip(text)
                self.table.setItem(i, j, it)
        self.table.blockSignals(False)
        self.table.setSortingEnabled(True)
        if 0 <= sort_col < len(self.COLS) and getattr(self, "_sorted_once", False):
            self.table.sortItems(sort_col, sort_ord)
        else:
            self.table.sortItems(1, Qt.DescendingOrder)  # el más reciente primero
            self._sorted_once = True
        self._chart()

    def _row_id(self, i: int):
        it = self.table.item(i, 0)
        return it.data(Qt.UserRole) if it is not None else None

    def _selected(self) -> list[dict]:
        """Análisis con la casilla marcada, en el orden de la tabla."""
        out = []
        unchecked = set()
        for i in range(self.table.rowCount()):
            it = self.table.item(i, 0)
            rid = self._row_id(i)
            if it is None or rid not in self._by_id:
                continue
            if it.checkState() == Qt.Checked:
                out.append(self._by_id[rid])
            else:
                unchecked.add(rid)
        self._unchecked = unchecked
        return out

    def _chart(self):
        sel = self._selected()
        # El orden por la casilla sigue a lo que está marcado. Sin señales (si no, cada cambio volvería a llamar a
        # _chart) y sin ordenar mientras tanto (las filas no deben moverse a mitad del recorrido).
        sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        self.table.blockSignals(True)
        for i in range(self.table.rowCount()):
            it = self.table.item(i, 0)
            if it is not None:
                it.setData(Qt.UserRole + 1, 1 if it.checkState() == Qt.Checked else 0)
        self.table.blockSignals(False)
        self.table.setSortingEnabled(sorting)
        # La gráfica va en el orden en que se guardaron (de izquierda a derecha, el más antiguo primero).
        sel = sorted(sel, key=lambda r: int(r["id"]), reverse=True)
        specs = reports.history_charts(sel) if sel else []
        self.chart.set_spec(specs[0] if specs else charts.ChartSpec(title="Selecciona análisis para compararlos"))
        self.chart.set_palette(theme.pal)

    def on_theme(self, pal):
        self.chart.set_palette(pal)

    def _all(self):
        sel = self._selected()
        st = Qt.Unchecked if len(sel) == len(self._rows) else Qt.Checked
        self.table.blockSignals(True)
        for i in range(self.table.rowCount()):
            self.table.item(i, 0).setCheckState(st)
        self.table.blockSignals(False)
        self._chart()

    def _current_marked(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if rows:
            return self._by_id.get(self._row_id(rows[0].row()))
        return None

    def _current(self):
        r = self._current_marked()
        if r is not None:
            return r
        i = self.table.currentRow()
        if 0 <= i < self.table.rowCount() and self._row_id(i) in self._by_id:
            return self._by_id[self._row_id(i)]
        return (self._selected() or [None])[0]

    def _open(self):
        r = self._current()
        if not r:
            return
        s = self.s
        if s.saved_id == r["id"] and s.result is not None:
            self.main.go("resultados")  # ya está abierto
            return
        if not self.main.keep_unsaved(s, "antes de abrir otro análisis"):
            return
        arrs = s.history.load_arrays(r["id"])
        if not arrs or "mediciones" not in arrs:
            notify(self, "Historial", "No se encontraron las mediciones por cuadro de este análisis.")
            return
        import json

        meas = arrs["mediciones"]
        roi = json.loads(r["roi"]) if r.get("roi") else [0, 0, 64, 64]
        opts = pipeline.ProcessOptions(roi=tuple(roi), start=int(r.get("start") or 0), stop=int(r.get("stop") or 0),
                                       out_dir=r.get("out_dir") or "")
        res = pipeline.ProcessResult(meas=meas, options=opts, video={"name": r.get("video_name"), "path": r.get("video_path"),
                                                                     "fps": r.get("fps") or 30},
                                     n_saved=0, elapsed_s=0, cancelled=False, out_dir=r.get("out_dir") or "", detect_cfg={})
        from ...core.dimm import DimmParams

        s.params = DimmParams(D_cm=r.get("D_cm") or 2.5, B_cm=r.get("B_cm") or 14, lambda_nm=r.get("lambda_nm") or 550,
                              scale_arcsec_px=r.get("scale"), altitude_deg=r.get("altitude"),
                              exposure_ms=r.get("exposure_ms"), main_value=r.get("main_value") or "medido")
        if "preview_frames" in arrs and "preview_rows" in arrs:
            res.preview_frames = arrs["preview_frames"]
            res.preview_rows = arrs["preview_rows"]
        s.result = res
        s.reanalyze()
        s.saved_id = r["id"]
        res_page = self.main.page_by_key.get("resultados")
        if res_page is not None:
            res_page.labelEdit.setText(r.get("label") or "")
        self.main.go("resultados")

    def _notes(self):
        r = self._current()
        if not r:
            return
        lab, ok = ask_text(self, "Etiqueta", "Etiqueta:", r.get("label") or "")
        if not ok:
            return
        notes, ok = ask_text(self, "Notas", "Notas (condiciones, viento, nubes, equipo):", r.get("notes") or "", multiline=True)
        if not ok:
            return
        self.s.history.update_notes(r["id"], notes, lab)
        self.refresh()

    def _delete(self):
        sel = self._selected()
        if not sel:
            return
        names = ", ".join(f"#{r['id']}" + (f" «{r['label']}»" if r.get("label") else "") for r in sel[:6])
        names += "…" if len(sel) > 6 else ""
        if len(sel) == 1:
            q = tr("¿Eliminar del historial el análisis {}?").format(names)
        elif len(sel) == len(self._rows):
            q = tr("¿Eliminar los {} análisis del historial? Quedará vacío.").format(len(sel))
        else:
            q = tr("¿Eliminar {} análisis del historial?").format(len(sel)) + "\n\n" + names
        if not ask(self, "Eliminar", q):
            return
        ids = {int(r["id"]) for r in sel}
        for rid in ids:
            self.s.history.delete(rid)
        for sess in self.main.sessions.values():  # un análisis abierto que se borró vuelve a quedar «sin guardar»
            if sess.saved_id is not None and int(sess.saved_id) in ids:
                sess.saved_id = None
        self.refresh()

    def export(self, formats, folder, msg):
        sel = self._selected()
        if not sel:
            msg.setText(tr("Selecciona al menos un análisis."))
            return []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            base = free_base(folder, "mis_mediciones" if self.is_edu else "historial")
            out = export_history_table(sel, formats, folder, base)
            out += reports.export_history_charts(sel, formats, folder, base)
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            msg.setText(tr("No se pudo exportar."))
            notify(self, "Exportar", tr("No se pudo exportar:") + f"\n{exc}", "warning")
            return []
        QApplication.restoreOverrideCursor()
        msg.setText(created_msg(len(out), base))
        return out
