# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Piezas reutilizables de la interfaz."""

from __future__ import annotations

from typing import Callable, Iterable, Optional

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QToolButton,
    QVBoxLayout, QWidget,
)

from .theme import theme

# Mientras se rehace la interfaz (cambio de idioma) aquí queda una función que deja girar el logo de carga.
LOADING_TICK = None


def loading_tick():
    if LOADING_TICK is not None:
        LOADING_TICK()


def label(text: str = "", role: Optional[str] = None, wrap: bool = False, rich: bool = False) -> QLabel:
    lb = QLabel()
    if text:
        lb.setText(text)  # pasa por la traducción
    if role:
        lb.setProperty("role", role)
    if wrap:
        lb.setWordWrap(True)
    if rich:
        lb.setTextFormat(Qt.RichText)
        lb.setOpenExternalLinks(True)
        lb.setTextInteractionFlags(Qt.TextBrowserInteraction)
    return lb


def button(text: str, kind: Optional[str] = None, slot: Optional[Callable] = None, checkable: bool = False,
           tip: str = "") -> QPushButton:
    b = QPushButton()
    b.setText(text)
    if kind:
        b.setProperty("kind", kind)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if slot:
        b.clicked.connect(slot)
    return b


def hbox(*items, spacing: int = 8, margins=(0, 0, 0, 0), stretch_last: bool = False) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        _add(lay, it)
    if stretch_last:
        lay.addStretch(1)
    return lay


def vbox(*items, spacing: int = 8, margins=(0, 0, 0, 0)) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        _add(lay, it)
    return lay


def _add(lay, it):
    if it is None:
        return
    if it == "stretch":
        lay.addStretch(1)
    elif isinstance(it, int):
        lay.addSpacing(it)
    elif isinstance(it, QWidget):
        lay.addWidget(it)
    else:
        lay.addLayout(it)


class Card(QFrame):
    def __init__(self, title: str = "", kind: str = "true", parent=None, help_text: str = "", margins=(16, 14, 16, 14)):
        super().__init__(parent)
        loading_tick()
        self.setProperty("card", kind)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(*margins)
        self.lay.setSpacing(10)
        if title:
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(label(title, "h2"))
            if help_text:
                row.addWidget(HelpButton(help_text))
            row.addStretch(1)
            self.lay.addLayout(row)

    def add(self, *items):
        for it in items:
            _add(self.lay, it)
        return self


class HelpPopup(QFrame):
    def __init__(self, text: str, parent=None):
        super().__init__(parent, Qt.Popup)
        self.setObjectName("popup")
        self.setAttribute(Qt.WA_DeleteOnClose)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lb = QLabel()
        lb.setText(text)
        lb.setWordWrap(True)
        lb.setTextFormat(Qt.RichText)
        lb.setOpenExternalLinks(True)
        lb.setMaximumWidth(380)
        lb.setMinimumWidth(260)
        lay.addWidget(lb)


class HelpButton(QToolButton):
    """Botón «!»: al hacer clic muestra una explicación breve."""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.text_ = text
        self.setText("!")
        self.setProperty("kind", "help")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("¿Cómo funciona?")
        self.setAccessibleName("Ayuda")
        self.clicked.connect(self._show)

    def _show(self):
        pop = HelpPopup(self.text_, self.window())
        place_popup(pop, self)
        pop.show()


def place_popup(pop: QWidget, anchor: QWidget, gap: int = 6) -> None:
    """Pone una ventana emergente debajo de ``anchor`` (o encima si no cabe), en la misma pantalla que ``anchor``.

    Con varios monitores, las pantallas a la izquierda o encima de la principal tienen coordenadas negativas: por eso
    los límites son los de la pantalla del botón y no el cero.
    """
    top_left = anchor.mapToGlobal(QPoint(0, 0))
    screen = QGuiApplication.screenAt(top_left) or anchor.screen() or QGuiApplication.primaryScreen()
    if screen is not None:
        pop.setScreen(screen)
    pop.adjustSize()
    x, y = top_left.x(), top_left.y() + anchor.height() + gap
    if screen is not None:
        r = screen.availableGeometry()
        x = max(r.left() + 8, min(x, r.right() - pop.width() - 8))
        if y + pop.height() > r.bottom() - 8:
            y = top_left.y() - pop.height() - gap
        y = max(r.top() + 8, min(y, r.bottom() - pop.height() - 8))
    pop.move(x, y)


class ChipGroup(QWidget):
    """Grupo de botones-ficha: uno solo seleccionado (o varios si ``multi``)."""

    changed = Signal()

    def __init__(self, options: Iterable[tuple[str, str]], multi: bool = False, parent=None, wrap: bool = False,
                 columns: int = 0):
        super().__init__(parent)
        self.setObjectName("transparent")
        self.multi = multi
        self.buttons: dict[str, QPushButton] = {}
        # Con ``wrap`` las fichas pasan a la línea siguiente cuando no caben (nombres largos, muchos equipos);
        # con ``columns`` van en una rejilla fija de esas columnas.
        if columns:
            lay = QGridLayout(self)
            lay.setHorizontalSpacing(6)
            lay.setVerticalSpacing(6)
        else:
            lay = FlowLayout(self, 6) if wrap else QHBoxLayout(self)
            lay.setSpacing(6)
        lay.setContentsMargins(0, 0, 0, 0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(not multi)
        for i, (key, text) in enumerate(options):
            b = button(text, "chip", checkable=True)
            self.group.addButton(b)
            self.buttons[key] = b
            if columns:
                b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)  # nunca más bajas que su texto
                lay.addWidget(b, i // columns, i % columns)
            else:
                lay.addWidget(b)
            b.toggled.connect(lambda *_: self.changed.emit())
        self.wrap = wrap and not columns
        if columns:
            lay.setColumnStretch(columns, 1)
        elif not wrap:
            lay.addStretch(1)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.wrap:
            # Las rejillas de Qt no siempre preguntan el alto según el ancho: se fija aquí el alto mínimo
            # para que la segunda fila de fichas no quede cortada.
            h = self.layout().heightForWidth(self.width())
            if h > 0 and h != self.minimumHeight():
                self.setMinimumHeight(h)

    def value(self) -> Optional[str]:
        for k, b in self.buttons.items():
            if b.isChecked():
                return k
        return None

    def values(self) -> list[str]:
        return [k for k, b in self.buttons.items() if b.isChecked()]

    def set_value(self, key: str) -> None:
        if key in self.buttons:
            self.buttons[key].setChecked(True)

    def set_values(self, keys: Iterable[str]) -> None:
        keys = set(keys)
        for k, b in self.buttons.items():
            b.setChecked(k in keys)

    def clear(self) -> None:
        """Ninguna ficha marcada (también en un grupo exclusivo)."""
        exclusive = self.group.exclusive()
        self.group.setExclusive(False)
        for b in self.buttons.values():
            b.setChecked(False)
        self.group.setExclusive(exclusive)


class Kpi(QFrame):
    def __init__(self, title: str, accent: bool = False, help_text: str = ""):
        super().__init__()
        self.setProperty("card", "true")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(2)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.t = label(title, "small")
        row.addWidget(self.t)
        if help_text:
            row.addWidget(HelpButton(help_text))
        row.addStretch(1)
        lay.addLayout(row)
        self.v = label("—", "kpiAccent" if accent else "kpi")
        self.n = label("", "small")
        self.n.setWordWrap(True)
        lay.addWidget(self.v)
        lay.addWidget(self.n)

    def set(self, value: str, note: str = "", color: Optional[str] = None):
        self.v.setText(value)
        self.n.setText(note)
        if color:
            self.n.setStyleSheet(f"color: {color}; font-weight: 600;")
        else:
            self.n.setStyleSheet("")


class DropZone(QFrame):
    """Zona para soltar un archivo o hacer clic para buscarlo: ícono, título y una línea de ayuda."""

    clicked = Signal()

    def __init__(self, title: str, subtitle: str = "", hint: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("dropzone")
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(210)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(6)
        lay.addStretch(1)
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.icon)
        lay.addSpacing(4)
        for text, role in ((title, "h2"), (subtitle, "muted"), (hint, "small")):
            if text:
                lb = label(text, role, wrap=True)
                lb.setAlignment(Qt.AlignCenter)
                lay.addWidget(lb)
        lay.addStretch(1)
        theme.changed.connect(self._draw_icon)
        self._draw_icon()

    def _draw_icon(self, *_):
        """Una cámara de video con la imagen doble de una estrella adentro, del color del tema."""
        size = 64
        pm = QPixmap(size * 2, size * 2)
        pm.setDevicePixelRatio(2.0)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        col = QColor(theme.pal["accent"])
        p.setPen(QPen(col, 3.2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(6, 16, 38, 32, 7, 7)
        path = QPainterPath()
        path.moveTo(46, 27)
        path.lineTo(59, 19)
        path.lineTo(59, 45)
        path.lineTo(46, 37)
        path.closeSubpath()
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawEllipse(15, 25, 8, 8)
        p.drawEllipse(26, 31, 8, 8)
        p.end()
        self.icon.setPixmap(pm)

    def set_active(self, on: bool) -> None:
        """Resalta la zona mientras se arrastra un archivo encima."""
        self.setProperty("active", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(ev)

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(ev)


class Sparkline(QWidget):
    """Gráfica mínima de una serie (los últimos valores) con su media: para ver algo que avanza en vivo."""

    def __init__(self, parent=None, height: int = 64):
        super().__init__(parent)
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.values = None
        self.caption = ""
        theme.changed.connect(self._on_theme)  # un método (no una lambda): Qt lo desconecta al borrar el widget

    def _on_theme(self, *_):
        self.update()

    def set_values(self, values, caption: str = "") -> None:
        import numpy as np

        v = np.asarray(values, dtype=float) if values is not None else None
        self.values = v[np.isfinite(v)] if v is not None and v.size else None
        self.caption = caption
        self.update()

    def paintEvent(self, ev):
        pal = theme.pal
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(pal["border"]), 1))
        p.setBrush(QColor(pal["panel2"]))
        p.drawRoundedRect(r, 8, 8)
        v = self.values
        if v is None or v.size < 2:
            p.end()
            return
        lo, hi = float(v.min()), float(v.max())
        if hi - lo < 1e-9:
            lo, hi = lo - 0.5, hi + 0.5
        pad = 0.12 * (hi - lo)
        lo, hi = lo - pad, hi + pad
        x0, x1 = r.left() + 8, r.right() - 8
        y0, y1 = r.top() + (18 if self.caption else 6), r.bottom() - 6
        n = v.size

        def pt(i, val):
            from PySide6.QtCore import QPointF

            return QPointF(x0 + (x1 - x0) * i / (n - 1), y1 - (y1 - y0) * (val - lo) / (hi - lo))

        mean = float(v.mean())
        p.setPen(QPen(QColor(pal["muted"]), 1, Qt.DashLine))
        p.drawLine(pt(0, mean), pt(n - 1, mean))
        path = QPainterPath()
        path.moveTo(pt(0, v[0]))
        for i in range(1, n):
            path.lineTo(pt(i, v[i]))
        p.setPen(QPen(QColor(pal["accent"]), 1.4))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        if self.caption:
            p.setPen(QColor(pal["muted"]))
            f = p.font()
            f.setPixelSize(11)
            p.setFont(f)
            p.drawText(r.adjusted(8, 3, -8, 0), Qt.AlignLeft | Qt.AlignTop, self.caption)
        p.end()


def scroll(widget: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setWidget(widget)
    return sa


def app_icon(size: int = 64) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    acc = QColor(theme.pal["accent"])
    p.setPen(QPen(acc, max(1.5, size / 16)))
    m = size * 0.08
    p.drawEllipse(int(m), int(m), int(size - 2 * m), int(size - 2 * m))
    p.setPen(Qt.NoPen)
    p.setBrush(acc)
    r = size * 0.09
    p.drawEllipse(int(size * 0.38 - r), int(size * 0.41 - r), int(2 * r), int(2 * r))
    p.drawEllipse(int(size * 0.62 - r), int(size * 0.59 - r), int(2 * r), int(2 * r))
    p.end()
    return pm


class SpinningLogo(QWidget):
    """Logo de TurbuLENS que gira en sentido horario (pantalla de carga)."""

    def __init__(self, size: int = 96, parent=None):
        super().__init__(parent)
        from PySide6.QtCore import QTimer

        self.setFixedSize(size, size)
        self._pm = app_icon(size * 2)
        import time

        self._t0 = time.monotonic()
        self._angle = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._step)
        self._timer.start()

    def _step(self):
        import time

        # Una vuelta cada 1,2 s según el reloj, aunque se dibuje con pocas pausas; positivo = horario.
        self._angle = ((time.monotonic() - self._t0) * 300.0) % 360.0
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        s = self.width()
        p.translate(s / 2, s / 2)
        p.rotate(self._angle)
        from PySide6.QtCore import QRectF

        p.drawPixmap(QRectF(-s / 2, -s / 2, s, s), self._pm, QRectF(self._pm.rect()))
        p.end()


def sun_moon_icon(dark: bool, color: str, size: int = 22) -> QIcon:
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2, 2)
    c = QColor(color)
    if dark:  # mostrar sol (pasar a claro)
        p.setPen(QPen(c, 1.8))
        cx = cy = size / 2
        p.drawEllipse(int(cx - 4.5), int(cy - 4.5), 9, 9)
        import math

        for i in range(8):
            a = i * math.pi / 4
            p.drawLine(int(cx + 7 * math.cos(a)), int(cy + 7 * math.sin(a)), int(cx + 9.5 * math.cos(a)), int(cy + 9.5 * math.sin(a)))
    else:  # mostrar luna (pasar a oscuro)
        path = QPainterPath()
        path.addEllipse(3, 3, size - 6, size - 6)
        cut = QPainterPath()
        cut.addEllipse(8, 0, size - 6, size - 8)
        moon = path.subtracted(cut)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawPath(moon)
    p.end()
    return QIcon(pm)


# ------------------------------------------------------------------ FlowLayout
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import QLayout  # noqa: E402


class FlowLayout(QLayout):
    """Distribuye los elementos en filas que se ajustan al ancho disponible."""

    def __init__(self, parent=None, spacing: int = 6):
        super().__init__(parent)
        self._items = []
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, rect, test):
        x, y, line_h = rect.x(), rect.y(), 0
        sp = self.spacing()
        for it in self._items:
            if it.isEmpty():  # widgets ocultos: no ocupan lugar ni dejan un hueco
                continue
            hint = it.sizeHint()
            nx = x + hint.width() + sp
            if nx - sp > rect.right() and line_h > 0:
                x = rect.x()
                y += line_h + sp
                nx = x + hint.width() + sp
                line_h = 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x = nx
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y()


def flow_row(*items, spacing: int = 10) -> QWidget:
    """Una fila que pasa a la línea siguiente cuando no cabe. Una tupla agrupa elementos que van siempre juntos
    (por ejemplo, una etiqueta y su campo). Los textos sueltos se vuelven etiquetas."""
    w = QWidget()
    w.setObjectName("transparent")
    lay = FlowLayout(w, spacing)

    def one(it):
        if isinstance(it, str):
            return label(it)
        if isinstance(it, tuple):
            g = QWidget()
            g.setObjectName("transparent")
            g.setLayout(hbox(*it, spacing=6))
            return g
        return it

    for it in items:
        if it is not None:
            lay.addWidget(one(it))
    return w


class ResponsiveGrid(QWidget):
    """Rejilla que reparte los elementos (de arriba abajo, columna por columna) en tantas columnas como quepan."""

    def __init__(self, widgets, max_cols: int = 4, hspacing: int = 14, vspacing: int = 2, parent=None,
                 by_rows: bool = False):
        super().__init__(parent)
        self.setObjectName("transparent")
        self._by_rows = by_rows  # True: 1 2 / 3 4 (como se lee); False: de arriba abajo, columna por columna
        self._items = list(widgets)
        self._max = max(1, max_cols)
        self._cols = 0
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(hspacing)
        self._grid.setVerticalSpacing(vspacing)
        self._colw = max((w.sizeHint().width() for w in self._items), default=100)
        self._place(self._max)

    def _place(self, cols: int) -> None:
        if cols == self._cols:
            return
        self._cols = cols
        for w in self._items:
            self._grid.removeWidget(w)
        rows = -(-len(self._items) // cols)
        for i, w in enumerate(self._items):
            if self._by_rows:
                self._grid.addWidget(w, i // cols, i % cols)
            else:
                self._grid.addWidget(w, i % rows, i // rows)
        for c in range(self._max):
            self._grid.setColumnStretch(c, 1 if c < cols else 0)
        self.updateGeometry()

    def minimumSizeHint(self):
        return QSize(self._colw, super().minimumSizeHint().height())

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        hs = self._grid.horizontalSpacing()
        self._place(max(1, min(self._max, (ev.size().width() + hs) // (self._colw + hs))))


# ------------------------------------------------- elegir archivos y carpetas
# Se usa siempre el selector del propio sistema (el Explorador de Windows, el Finder del Mac o el del
# escritorio de Linux): es el que la gente conoce, deja escribir la ruta arriba y tiene sus accesos rápidos.
def _last_folder() -> str:
    import os

    from PySide6.QtCore import QSettings

    d = QSettings("TurbuLENS", "TurbuLENS").value("ultima_carpeta", "", type=str)
    return d if d and os.path.isdir(d) else os.path.expanduser("~")


def _remember(path: str) -> None:
    import os

    from PySide6.QtCore import QSettings

    if path:
        d = path if os.path.isdir(path) else os.path.dirname(path)
        QSettings("TurbuLENS", "TurbuLENS").setValue("ultima_carpeta", d)


def choose_file(parent, title: str, name_filter: str, start: str = "") -> str:
    """Elegir un archivo existente (por ejemplo, el video), con el selector del sistema."""
    from PySide6.QtWidgets import QFileDialog

    from ..i18n import tr

    path, _ = QFileDialog.getOpenFileName(parent, tr(title), start or _last_folder(), name_filter)
    _remember(path)
    return path or ""


def choose_files(parent, title: str, name_filter: str, start: str = "") -> list:
    """Elegir varios archivos a la vez, con el selector del sistema."""
    from PySide6.QtWidgets import QFileDialog

    from ..i18n import tr

    paths, _ = QFileDialog.getOpenFileNames(parent, tr(title), start or _last_folder(), name_filter)
    if paths:
        _remember(paths[0])
    return list(paths or [])


def choose_folder(parent, title: str, start: str = "") -> str:
    """Elegir una carpeta (salida de imágenes, exportaciones), con el selector del sistema."""
    from PySide6.QtWidgets import QFileDialog

    from ..i18n import tr

    folder = QFileDialog.getExistingDirectory(parent, tr(title), start or _last_folder())
    _remember(folder)
    return folder or ""


def free_name(folder: str, name: str) -> str:
    """Ruta en ``folder`` para ``name`` sin sobrescribir: agrega _2, _3… si ya existe."""
    import os

    base, ext = os.path.splitext(name)
    p, k = os.path.join(folder, name), 2
    while os.path.exists(p):
        p, k = os.path.join(folder, f"{base}_{k}{ext}"), k + 1
    return p


def free_base(folder: str, base: str) -> str:
    """Prefijo de nombre que no choca con archivos existentes de la carpeta: «altair», «altair_2», …"""
    import os

    try:
        names = os.listdir(folder)
    except OSError:
        return base
    cand, k = base, 2
    while any(n == cand or n.startswith(cand + "_") or n.startswith(cand + ".") for n in names):
        cand, k = f"{base}_{k}", k + 1
    return cand


AUTO_NAME_NOTE = ("El nombre de los archivos es automático (el nombre del video o del historial más el tipo de archivo) "
                  "y nunca se sobrescribe un archivo que ya exista.")


def fullscreen_icon(color: str, exit_: bool = False, size: int = 20) -> QIcon:
    """Cuatro esquinas: hacia afuera (entrar a pantalla completa) o hacia adentro (salir)."""
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2, 2)
    p.setPen(QPen(QColor(color), 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    a, b, L = 3.5, size - 3.5, 5.0
    for cx, cy, dx, dy in ((a, a, 1, 1), (b, a, -1, 1), (a, b, 1, -1), (b, b, -1, -1)):
        if exit_:
            ox, oy = cx + dx * L, cy + dy * L
            p.drawLine(int(ox - dx * L), int(oy), int(ox), int(oy))
            p.drawLine(int(ox), int(oy - dy * L), int(ox), int(oy))
        else:
            p.drawLine(int(cx), int(cy), int(cx + dx * L), int(cy))
            p.drawLine(int(cx), int(cy), int(cx), int(cy + dy * L))
    p.end()
    return QIcon(pm)


# ------------------------------------------------------- reproducción (común)
# Las mismas velocidades y los mismos botones en toda la aplicación.
# La velocidad es relativa al video real: 1.0× = el video a su velocidad original.
PLAYBACK_SPEEDS = [("0.25×", 0.25), ("0.5×", 0.5), ("1.0×", 1.0), ("2.0×", 2.0), ("4.0×", 4.0),
                   ("8.0×", 8.0), ("16.0×", 16.0), ("32.0×", 32.0)]
TRANSPORT_TIPS = {
    "<<": "Reproducir hacia atrás a velocidad constante (presiona otra vez para detener)",
    "<": "Un cuadro hacia atrás",
    ">": "Un cuadro hacia adelante",
    ">>": "Reproducir hacia adelante a velocidad constante (presiona otra vez para detener)",
}
TRANSPORT_HELP = ("<ul style='margin-left:-16px'><li><b>&lt;&lt;</b> y <b>&gt;&gt;</b> reproducen hacia atrás o hacia "
                  "adelante a velocidad constante; presiónalos otra vez para detener.</li><li><b>&lt;</b> y <b>&gt;</b> "
                  "mueven exactamente un cuadro.</li><li>La lista elige la velocidad respecto al video real: "
                  "<b>1.0×</b> es la velocidad original, <b>2.0×</b> el doble, <b>0.5×</b> la mitad.</li></ul>")


def speed_combo(default: float = 1.0):
    from PySide6.QtWidgets import QComboBox

    c = QComboBox()
    for t, v in PLAYBACK_SPEEDS:
        c.addItem(t, v)
    c.setCurrentIndex([v for _, v in PLAYBACK_SPEEDS].index(default))
    c.setToolTip("Velocidad de reproducción respecto al video real")
    return c


def transport_buttons(on_rew, on_prev, on_next, on_ff):
    """Devuelve los botones << < > >> con el mismo aspecto y comportamiento en toda la app."""
    rew = button("<<", "transport", on_rew, checkable=True, tip=TRANSPORT_TIPS["<<"])
    prev = button("<", "transport", on_prev, tip=TRANSPORT_TIPS["<"])
    nxt = button(">", "transport", on_next, tip=TRANSPORT_TIPS[">"])
    ff = button(">>", "transport", on_ff, checkable=True, tip=TRANSPORT_TIPS[">>"])
    return rew, prev, nxt, ff


class FormulaLabel(QWidget):
    """Fórmula en LaTeX (imagen pregenerada con scripts/formulas.py); sigue el tema y el idioma y se
    reduce para caber en el ancho disponible sin cortarse."""

    DPR = 2.2

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.name = name
        self._img = None
        sp = QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)
        self.setMinimumWidth(60)
        theme.changed.connect(self._on_theme_changed)
        self._load()

    def _on_theme_changed(self, *_):
        self._load()

    def _load(self):
        import os
        import sys

        from PySide6.QtGui import QImage

        from .. import i18n

        base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        t = "dark" if theme.dark else "light"
        path = os.path.join(base, "assets", "formulas", f"{self.name}_{i18n.lang()}_{t}.png")
        if not os.path.isfile(path):
            path = os.path.join(base, "assets", "formulas", f"{self.name}_es_{t}.png")
        self._img = QImage(path)
        self.updateGeometry()
        self.update()

    def _natural(self):
        if self._img is None or self._img.isNull():
            return 1.0, 1.0
        return self._img.width() / self.DPR, self._img.height() / self.DPR

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        nw, nh = self._natural()
        return int(nh * min(1.0, max(w, 1) / nw)) + 2

    def sizeHint(self):
        nw, nh = self._natural()
        return QSize(int(nw), int(nh) + 2)

    def paintEvent(self, ev):
        if self._img is None or self._img.isNull():
            return
        nw, nh = self._natural()
        k = min(1.0, self.width() / nw)
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        from PySide6.QtCore import QRectF

        p.drawImage(QRectF(0, 0, nw * k, nh * k), self._img)
        p.end()


def ask(parent, title: str, text: str) -> bool:
    """Pregunta Sí / No con los botones en el idioma de la app (no en inglés)."""
    from PySide6.QtWidgets import QMessageBox

    from ..i18n import tr

    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle(tr(title))
    box.setText(tr(text))
    yes = box.addButton(tr("Sí"), QMessageBox.YesRole)
    no = box.addButton(tr("No"), QMessageBox.NoRole)
    box.setDefaultButton(no)
    box.exec()
    return box.clickedButton() is yes


def ask_save(parent, title: str, text: str) -> str:
    """Guardar / Descartar / Cancelar. Devuelve «guardar», «descartar» o «cancelar»."""
    from PySide6.QtWidgets import QMessageBox

    from ..i18n import tr

    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle(tr(title))
    box.setText(tr(text))
    save = box.addButton(tr("Guardar"), QMessageBox.AcceptRole)
    discard = box.addButton(tr("Descartar"), QMessageBox.DestructiveRole)
    box.addButton(tr("Cancelar"), QMessageBox.RejectRole)
    box.setDefaultButton(save)
    box.exec()
    if box.clickedButton() is save:
        return "guardar"
    if box.clickedButton() is discard:
        return "descartar"
    return "cancelar"


def notify(parent, title: str, text: str, kind: str = "info") -> None:
    """Aviso con el botón «Aceptar» en el idioma de la app."""
    from PySide6.QtWidgets import QMessageBox

    from ..i18n import tr

    box = QMessageBox(parent)
    box.setIcon({"info": QMessageBox.Information, "warning": QMessageBox.Warning,
                 "error": QMessageBox.Critical}.get(kind, QMessageBox.Information))
    box.setWindowTitle(tr(title))
    box.setText(tr(text))
    box.addButton(tr("Aceptar"), QMessageBox.AcceptRole)
    box.exec()


def ask_text(parent, title: str, label_text: str, text: str = "", multiline: bool = False):
    """Pide un texto con los botones «Aceptar» y «Cancelar» en el idioma de la app. Devuelve (texto, ok)."""
    from PySide6.QtWidgets import QInputDialog

    from ..i18n import tr

    dlg = QInputDialog(parent)
    dlg.setWindowTitle(tr(title))
    dlg.setLabelText(tr(label_text))
    dlg.setOkButtonText(tr("Aceptar"))
    dlg.setCancelButtonText(tr("Cancelar"))
    if multiline:
        dlg.setOption(QInputDialog.UsePlainTextEditForTextInput, True)
    dlg.setTextValue(text)
    ok = dlg.exec() == QInputDialog.Accepted
    return dlg.textValue(), ok


# ------------------------------------------------- números con decimales y unidades
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox  # noqa: E402


class DecSpin(QDoubleSpinBox):
    """Campo numérico que acepta el punto y la coma como separador decimal (en cualquier idioma).

    Con el idioma en español, Qt toma el punto como separador de miles y no acepta «2.5». Aquí el punto y la
    coma se convierten al separador decimal del idioma activo, y no se usan separadores de miles.
    """

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.setGroupSeparatorShown(False)
        self.setKeyboardTracking(False)  # el valor cambia al terminar de escribir (Enter, Tab o al salir)
        self.setAccelerated(True)

    def _dp(self) -> str:
        return self.locale().decimalPoint()

    def _norm(self, text: str) -> str:
        dp = self._dp()
        other = "," if dp == "." else "."
        return text.replace(other, dp)

    def keyPressEvent(self, ev):
        if ev.text() in (".", ","):
            le = self.lineEdit()
            if self._dp() not in le.text().replace(self.suffix(), ""):
                le.insert(self._dp())
            return
        super().keyPressEvent(ev)

    def validate(self, text, pos):
        return super().validate(self._norm(text), pos)

    def valueFromText(self, text):
        return super().valueFromText(self._norm(text))


class UnitSpin(QWidget):
    """Número con selector de unidades (µm, mm, cm, m…). ``value()`` siempre está en la unidad base."""

    valueChanged = Signal(float)

    def __init__(self, units: list, lo: float, hi: float, value: float, unit: str = "", width: int = 104,
                 settings_key: str = ""):
        super().__init__()
        from PySide6.QtCore import QSettings

        self.units = units  # [(nombre, factor a la base, decimales)]
        self.lo, self.hi = lo, hi
        self._key = settings_key
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.spin = DecSpin()
        self.spin.setFixedWidth(width)
        self.combo = QComboBox()
        for name, f, _ in units:
            self.combo.addItem(name, f)
        self.combo.setFixedWidth(78)
        self.combo.setToolTip("Unidad")
        lay.addWidget(self.spin)
        lay.addWidget(self.combo)
        self.range_lbl = label("", "small")
        self.range_lbl.setMinimumWidth(64)  # anchos iguales: los campos quedan alineados aunque los rangos difieran
        lay.addWidget(self.range_lbl)
        if settings_key:
            unit = QSettings("TurbuLENS", "TurbuLENS").value("unidad/" + settings_key, unit, type=str) or unit
        i = max(0, [u[0] for u in units].index(unit) if unit in [u[0] for u in units] else 0)
        self.combo.setCurrentIndex(i)
        self._base = float(value)
        self._apply_unit()
        self.spin.valueChanged.connect(self._spin_changed)
        self.combo.currentIndexChanged.connect(self._unit_changed)

    def _factor(self) -> float:
        return float(self.units[self.combo.currentIndex()][1])

    def _apply_unit(self):
        f = self._factor()
        dec = int(self.units[self.combo.currentIndex()][2])
        self.spin.blockSignals(True)
        self.spin.setDecimals(dec)
        self.spin.setRange(self.lo / f, self.hi / f)
        self.spin.setSingleStep(10 ** -max(0, dec - 1) if dec else 1)
        self.spin.setValue(self._base / f)
        self.spin.blockSignals(False)
        from ..i18n import num, tr

        unit = self.units[self.combo.currentIndex()][0]
        lo, hi = self.lo / f, self.hi / f
        d = lambda v: num(v, dec if abs(v - round(v)) > 1e-9 else 0)  # noqa: E731
        self.range_lbl.setText(f"{d(lo)}–{d(hi)}")
        txt = tr("Valores permitidos: de {} a {} {}.").format(d(lo), d(hi), unit)
        self.range_lbl.setToolTip(txt)
        self.spin.setToolTip(txt)

    def _unit_changed(self, *_):
        from PySide6.QtCore import QSettings

        if self._key:
            QSettings("TurbuLENS", "TurbuLENS").setValue("unidad/" + self._key, self.units[self.combo.currentIndex()][0])
        self._apply_unit()

    def _spin_changed(self, v):
        self._base = float(v) * self._factor()
        self.valueChanged.emit(self._base)

    def value(self) -> float:
        return self._base

    def setValue(self, v: float):
        self._base = float(v)
        self._apply_unit()

    def unit(self) -> str:
        return self.units[self.combo.currentIndex()][0]


LENGTH_CM = [("mm", 0.1, 1), ("cm", 1.0, 2), ("m", 100.0, 4)]
LENGTH_UM = [("µm", 1.0, 2), ("mm", 1000.0, 4)]
LENGTH_MM = [("mm", 1.0, 0), ("cm", 10.0, 1), ("m", 1000.0, 3)]
WAVE_NM = [("nm", 1.0, 0), ("µm", 1000.0, 3)]
SENSOR_MM = [("mm", 1.0, 2), ("cm", 10.0, 3)]
