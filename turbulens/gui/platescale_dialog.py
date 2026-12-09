# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Ventana «Medir la escala con un video enfocado»: astrometría con las estrellas del cuadro y el catálogo."""

from __future__ import annotations

import datetime as dt
import math
import os
from typing import Optional

import numpy as np
from PySide6.QtCore import QDate, QObject, QPointF, QStringListModel, Qt, QThread, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCompleter, QComboBox, QDateEdit, QDialog, QGridLayout, QLabel, QLineEdit,
                               QProgressBar, QVBoxLayout)

from ..core import platescale as ps
from ..core.video import VIDEO_EXTENSIONS
from ..i18n import num, tr
from .theme import theme
from .widgets import Card, DecSpin, HelpButton, button, choose_file, hbox, label

HELP = (
    "<b>¿Por qué medir la escala?</b><br>La escala calculada con la focal del telescopio falla si hay un reductor o una "
    "Barlow, o si la cámara recorta o reduce la imagen al grabar. En la cúpula del OAN, por ejemplo, el CGE Pro 1100 "
    "trabajaba a 1801 mm y no a 2800 mm. Como el seeing va con la escala elevada a 6/5, un 10 % de error en la escala "
    "es un 12 % en el seeing.<br><br><b>Cómo grabar el video</b><br>Con el mismo telescopio, la misma cámara y la "
    "misma resolución que el video del DIMM, <b>antes de desenfocar y poner la máscara</b>, graba unos 3 s con las "
    "estrellas <b>enfocadas</b> y la estrella objetivo en el cuadro. Si la estrella está lejos de la Vía Láctea y no "
    "se ven otras estrellas, apunta el mismo montaje a una estrella brillante de un campo más poblado y elígela "
    "aquí.<br><br><b>Qué hace TurbuLENS</b><br>Promedia los cuadros, detecta las estrellas y las compara con un "
    "catálogo de 2,55 millones de estrellas (AT-HYG: Tycho-2 y Gaia DR3) llevado a la fecha de la grabación. Ajusta la "
    "escala, la rotación y el espejo con las estrellas que coinciden, y repite el ajuste en bloques de cuadros para "
    "dar la incertidumbre."
)


def _file_filter() -> str:
    exts = " ".join(f"*.{e} *.{e.upper()}" for e in list(VIDEO_EXTENSIONS) + list(ps.IMAGE_EXTENSIONS))
    return f"{tr('Videos e imágenes')} ({exts});;{tr('Todos los archivos')} (*)"


class _Job(QObject):
    status = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, path, ra, dec, guess, seconds, epoch, target):
        super().__init__()
        self.args = (path, ra, dec, guess, seconds, epoch, target)

    def run(self):
        path, ra, dec, guess, seconds, epoch, target = self.args
        try:
            self.status.emit(tr("Leyendo el video…"))
            imgs, counts, _fps = ps.read_blocks(path, seconds=seconds)
            res = ps.measure_scale(imgs, ra, dec, scale_guess=guess, epoch=epoch, target=target, counts=counts,
                                   progress=lambda t: self.status.emit(tr(t) + "…"))
            self.done.emit(res)
        except Exception as exc:  # noqa: BLE001 - el mensaje se muestra en la ventana
            self.failed.emit(str(exc))


def preview_pixmap(res: ps.ScaleResult, max_w: int = 620) -> Optional[QPixmap]:
    """Imagen promedio con las estrellas detectadas (círculo gris) y las que coinciden con el catálogo (color)."""
    img = res.image
    if img is None:
        return None
    a = np.asarray(img, dtype=np.float64)
    # Fondo oscuro y estrellas visibles: desde la mediana hasta 25 desviaciones robustas (o el percentil 99,9)
    med = float(np.median(a))
    sd = 1.4826 * float(np.median(np.abs(a - med))) or 1.0
    lo = med - 1.0 * sd
    hi = max(med + 25 * sd, float(np.percentile(a, 99.9)) * 0.5 + 0.5 * (med + 25 * sd))
    g = np.clip((a - lo) / max(hi - lo, 1e-9), 0, 1) ** 0.5
    u8 = np.ascontiguousarray((g * 255).astype(np.uint8))
    h, w = u8.shape
    qimg = QImage(u8.data, w, h, w, QImage.Format_Grayscale8).copy()
    k = min(1.0, max_w / w)
    pm = QPixmap.fromImage(qimg).scaled(int(w * k), int(h * k), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if res.detections is not None:
        p.setPen(QPen(QColor(170, 170, 170), 1))
        for x, y, *_ in res.detections:
            p.drawEllipse(QPointF(x * k, y * k), 6, 6)
    p.setPen(QPen(QColor(theme.pal["accent"]), 2))
    for x, y, *_ in res.matched:
        p.drawEllipse(QPointF(x * k, y * k), 9, 9)
    p.end()
    return pm


class PlateScaleDialog(QDialog):
    """Mide la escala de placa con un video (o una imagen) enfocado. ``result`` queda con la escala al aceptar."""

    def __init__(self, parent=None, scale_guess: Optional[float] = None, pixel_um: Optional[float] = None,
                 focal_mm: Optional[float] = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Medir la escala con un video enfocado"))
        self.setModal(True)
        self.setMinimumWidth(720)
        self.result_scale: Optional[ps.ScaleResult] = None
        self.pixel_um, self.focal_mm = pixel_um, focal_mm
        self.thread: Optional[QThread] = None
        self.job: Optional[_Job] = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        lay.addLayout(hbox(label("Medir la escala con un video enfocado", "h2"), HelpButton(HELP), "stretch"))
        lay.addWidget(label("Graba unos 3 s con las estrellas enfocadas, con el mismo montaje y la misma resolución que el "
                            "video del DIMM y antes de poner la máscara. TurbuLENS compara las estrellas del cuadro "
                            "con un catálogo y mide la escala real.", "small", wrap=True))
        g = QGridLayout()
        g.setHorizontalSpacing(26)
        g.setVerticalSpacing(8)
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setPlaceholderText(tr("Video o imagen (MOV, MP4, AVI, SER, FITS…)"))
        g.addWidget(label("Video enfocado"), 0, 0)
        g.addLayout(hbox(self.path, 1, button("Elegir…", slot=self._pick)), 0, 1)
        self.star = QComboBox()
        self.star.setEditable(True)
        names = [r[0] for r in ps.named_stars()]
        self.star.addItems(names)
        comp = QCompleter(QStringListModel(names, self), self)
        comp.setFilterMode(Qt.MatchContains)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        self.star.setCompleter(comp)
        self.star.setCurrentIndex(max(0, self.star.findText("Altair (α Aql)")))
        self.coords_b = button("Coordenadas…", "toggle", checkable=True,
                               tip="Escribir la ascensión recta y la declinación (J2000) en lugar del nombre")
        g.addWidget(label("Estrella en el cuadro"), 1, 0)
        g.addLayout(hbox(self.star, 1, self.coords_b), 1, 1)
        self.ra = QLineEdit()
        self.ra.setPlaceholderText("AR, ej. 19 50 47")
        self.dec = QLineEdit()
        self.dec.setPlaceholderText("Dec, ej. +08 52 06")
        crow = hbox(label("AR (J2000)", "small"), self.ra, label("Dec (J2000)", "small"), self.dec)
        self.coord_w = Card(kind="panel2", margins=(10, 6, 10, 6))
        self.coord_w.add(crow)
        self.coord_w.setVisible(False)
        self.coords_b.toggled.connect(self._coords_toggled)
        g.addWidget(self.coord_w, 2, 1)
        self.date = QDateEdit(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        g.addWidget(label("Fecha de la grabación"), 3, 0)
        g.addLayout(hbox(self.date, HelpButton(
            "Las estrellas cercanas se mueven en el cielo: Altair, por ejemplo, se corrió 17″ desde el año 2000. Con la "
            "fecha, TurbuLENS lleva el catálogo a ese día."), "stretch"), 3, 1)
        self.guess = DecSpin()
        self.guess.setRange(0.05, 50)
        self.guess.setDecimals(3)
        self.guess.setSuffix(" ″/px")
        self.guess.setValue(scale_guess if scale_guess and scale_guess > 0 else 1.0)
        self.guess.setFixedWidth(140)
        g.addWidget(label("Escala aproximada"), 4, 0)
        g.addLayout(hbox(self.guess, label("se buscan valores entre 0,4 y 2,5 veces esta (reductores y Barlow)",
                                           "small", wrap=True), 1), 4, 1)
        self.secs = DecSpin()
        self.secs.setRange(0.2, 30)
        self.secs.setDecimals(1)
        self.secs.setValue(3.0)
        self.secs.setSuffix(" s")
        self.secs.setFixedWidth(140)
        g.addWidget(label("Segundos a usar"), 5, 0)
        g.addLayout(hbox(self.secs, "stretch"), 5, 1)
        g.setColumnStretch(1, 1)
        lay.addLayout(g)
        self.run_b = button("Medir", "primary", self.start)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setFixedHeight(8)
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        self.state = label("", "small", wrap=True)
        lay.addLayout(hbox(self.run_b, self.bar, 1))
        lay.addWidget(self.state)
        self.res_card = Card(kind="soft", margins=(14, 10, 14, 10))
        self.res_big = label("", "kpiAccent")
        self.res_txt = label("", "small", wrap=True)
        self.prev = QLabel()
        self.prev.setAlignment(Qt.AlignCenter)
        self.res_card.add(self.res_big, self.res_txt, self.prev)
        self.res_card.setVisible(False)
        lay.addWidget(self.res_card)
        self.use_b = button("Usar esta escala", "primary", self.accept)
        self.use_b.setEnabled(False)
        lay.addLayout(hbox("stretch", button("Cerrar", slot=self.reject), self.use_b))

    # -------------------------------------------------------------------------------------------- entrada
    def _pick(self):
        p = choose_file(self, tr("Video o imagen con las estrellas enfocadas"), _file_filter())
        if p:
            self.path.setText(p)

    def _coords_toggled(self, on):
        self.coord_w.setVisible(on)
        self.star.setEnabled(not on)
        self.adjustSize()

    def _target(self):
        """(nombre, ra, dec) en la fecha de la grabación, o un mensaje de error."""
        epoch = self._epoch()
        if self.coords_b.isChecked():
            ra = ps.parse_angle(self.ra.text(), hours=True)
            dec = ps.parse_angle(self.dec.text())
            if ra is None or dec is None or not (0 <= ra < 360) or not (-90 <= dec <= 90):
                return tr("Escribe la ascensión recta (horas) y la declinación (grados) de la estrella.")
            return f"{num(ra / 15, 4)} h {num(dec, 3)}°", ra, dec
        row = ps.find_named(self.star.currentText())
        if row is None:
            return tr("No encontré esa estrella en la lista: elige una o escribe sus coordenadas.")
        ra, dec = ps.target_at(row, epoch)
        return row[0], ra, dec

    def _epoch(self) -> float:
        d = self.date.date().toPython()
        start = dt.date(d.year, 1, 1)
        return d.year + (d - start).days / 365.25

    # -------------------------------------------------------------------------------------------- trabajo
    def start(self):
        path = self.path.text().strip()
        if not path or not os.path.isfile(path):
            self.state.setText(tr("Elige primero el video (o la imagen) con las estrellas enfocadas."))
            return
        t = self._target()
        if isinstance(t, str):
            self.state.setText(t)
            return
        name, ra, dec = t
        self.res_card.setVisible(False)
        self.use_b.setEnabled(False)
        self.run_b.setEnabled(False)
        self.bar.setVisible(True)
        self.thread = QThread(self)
        self.job = _Job(path, ra, dec, self.guess.value(), self.secs.value(), self._epoch(), name)
        self.job.moveToThread(self.thread)
        self.thread.started.connect(self.job.run)
        self.job.status.connect(self.state.setText)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.thread.start()

    def _end(self):
        if self.thread is not None:
            self.thread.quit()
            self.thread.wait(5000)
        self.thread = None
        self.job = None
        self.run_b.setEnabled(True)
        self.bar.setVisible(False)

    def _failed(self, msg):
        self._end()
        self.state.setText(tr("No se pudo medir: {}").format(msg))

    def _done(self, res: ps.ScaleResult):
        self._end()
        self.show_result(res)

    def show_result(self, res: ps.ScaleResult):
        self.result_scale = res if res.ok else None
        self.use_b.setEnabled(res.ok)
        if not res.ok:
            self.state.setText(tr(res.message).format(*res.message_args))
            pm = preview_pixmap(res)
            self.res_big.setText("—")
            self.res_txt.setText(tr("{} estrellas detectadas en el cuadro.").format(res.n_detected))
            self.prev.setPixmap(pm if pm is not None else QPixmap())
            self.res_card.setVisible(pm is not None)
            return
        self.state.setText(tr("Listo: {} estrellas coinciden con el catálogo.").format(res.n_matched))
        err = f" ± {num(res.scale_err, 4)}" if math.isfinite(res.scale_err) else ""
        self.res_big.setText(f"{num(res.scale, 4)}{err} ″/px")
        lines = [tr("{} de {} estrellas detectadas coinciden con el catálogo · residuo {}″").format(
            res.n_matched, res.n_detected, num(res.rms_arcsec, 2))
                 + (" · " + tr("{} cuadros").format(res.n_frames) if res.n_frames > 1 else "")]
        if res.n_blocks >= 3:
            lines.append(tr("Incertidumbre: dispersión entre {} bloques de cuadros.").format(res.n_blocks))
        lines.append(tr("El norte apunta {}° desde arriba, en sentido horario{}.").format(
            num(res.rotation_deg, 1), tr(" · imagen espejada") if res.mirrored else ""))
        if self.pixel_um and self.pixel_um > 0:
            f = res.focal_mm(self.pixel_um)
            txt = tr("Con el píxel de {} µm, la focal efectiva es de {} mm").format(num(self.pixel_um, 2), num(f, 0))
            if self.focal_mm and self.focal_mm > 0:
                k = f / self.focal_mm
                if k < 0.92:
                    txt += tr(", {}× la nominal: hay un reductor").format(num(k, 2))
                elif k > 1.08:
                    txt += tr(", {}× la nominal: hay una Barlow o la imagen está recortada").format(num(k, 2))
                else:
                    txt += tr(", como la nominal ({} mm)").format(num(self.focal_mm, 0))
            lines.append(txt + ".")
        self.res_txt.setText("<br>".join(lines))
        pm = preview_pixmap(res)
        self.prev.setPixmap(pm if pm is not None else QPixmap())
        self.res_card.setVisible(True)
        self.adjustSize()

    def closeEvent(self, ev):
        if self.thread is not None:
            self.thread.quit()
            self.thread.wait(5000)
        super().closeEvent(ev)
