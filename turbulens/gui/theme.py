# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Temas claro y oscuro.

Oscuro: grises carbón con acento naranja (borrador 09 «Línea de tiempo»).
Claro: el verde azulado del borrador 04 «Tablero», menos saturado.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

DARK = {
    "name": "dark",
    "bg": "#1C1D21", "panel": "#232429", "panel2": "#2D2F35", "border": "#34363D", "border2": "#4A4C55",
    "text": "#ECEDEF", "muted": "#A5A8B1", "accent": "#F28C28", "accentHover": "#F5A04F", "onAccent": "#1C1D21",
    "accentSoft": "rgba(242,140,40,0.16)", "accentSoftHex": "#3A2E22",
    "accent2": "#6FA8FF", "good": "#5DBB8A", "warn": "#E8B54A", "bad": "#E57A62", "track": "#5A5D66",
    "preview": "#000000", "grid": "#34363D",
    "bars": "#F28C28", "meanLine": "#6FA8FF", "medianLine": "#7FE0A8",
}

LIGHT = {
    "name": "light",
    "bg": "#F1F3F2", "panel": "#FFFFFF", "panel2": "#F5F7F6", "border": "#DDE2DF", "border2": "#C2CBC7",
    "text": "#1D2622", "muted": "#55615B", "accent": "#3E7C72", "accentHover": "#356B62", "onAccent": "#FFFFFF",
    "accentSoft": "rgba(62,124,114,0.12)", "accentSoftHex": "#E3EEEC",
    "accent2": "#B4652A", "good": "#2E7D5B", "warn": "#9A6B12", "bad": "#B0452C", "track": "#B9C4BF",
    "preview": "#0C0F0E", "grid": "#E4E8E6",
    # Histograma en tema claro: barras aguamarina suave para que la media (roja) y la mediana (azul) resalten.
    "bars": "#93C6BC", "meanLine": "#C62828", "medianLine": "#1F4FB5",
}


class ThemeManager(QObject):
    changed = Signal(dict)

    def __init__(self):
        super().__init__()
        self.pal = DARK

    @property
    def dark(self) -> bool:
        return self.pal["name"] == "dark"

    def set_dark(self, dark: bool) -> None:
        self.pal = DARK if dark else LIGHT
        self.changed.emit(self.pal)

    def toggle(self) -> None:
        self.set_dark(not self.dark)


theme = ThemeManager()


def _arrow(direction: str, color: str) -> str:
    """Ruta de una flechita SVG del color del tema (para las listas y los campos numéricos).

    Las hojas de estilo de Qt solo aceptan imágenes en archivos, así que se escriben una vez en la carpeta temporal.
    """
    import os
    import tempfile

    pts = {"down": "1,3 6,8 11,3", "up": "1,8 6,3 11,8"}[direction]
    folder = os.path.join(tempfile.gettempdir(), "turbulens_ui")
    path = os.path.join(folder, f"flecha_{direction}_{color.lstrip('#')}.svg")
    if not os.path.isfile(path):
        try:
            os.makedirs(folder, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"<svg xmlns='http://www.w3.org/2000/svg' width='12' height='11' viewBox='0 0 12 11'>"
                        f"<polyline points='{pts}' fill='none' stroke='{color}' stroke-width='1.8' "
                        f"stroke-linecap='round' stroke-linejoin='round'/></svg>")
        except OSError:
            return ""
    return path.replace("\\", "/")


def _arrows_qss(p: dict) -> str:
    down, up = _arrow("down", p["muted"]), _arrow("up", p["muted"])
    if not down or not up:
        return ""
    return f"""
QComboBox::drop-down {{{{ subcontrol-origin: padding; subcontrol-position: center right; width: 24px; border: none;
  background: transparent; }}}}
QComboBox::down-arrow {{{{ image: url("{down}"); width: 12px; height: 11px; }}}}
QComboBox::down-arrow:disabled {{{{ image: none; }}}}
QSpinBox, QDoubleSpinBox {{{{ padding-right: 20px; }}}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{{{ subcontrol-origin: border; subcontrol-position: top right; width: 18px;
  border: none; background: transparent; margin: 3px 3px 0 0; }}}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{{{ subcontrol-origin: border; subcontrol-position: bottom right;
  width: 18px; border: none; background: transparent; margin: 0 3px 3px 0; }}}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{{{ image: url("{up}"); width: 9px; height: 8px; }}}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{{{ image: url("{down}"); width: 9px; height: 8px; }}}}
QSpinBox::up-arrow:disabled, QSpinBox::down-arrow:disabled, QDoubleSpinBox::up-arrow:disabled,
QDoubleSpinBox::down-arrow:disabled {{{{ image: none; }}}}
"""


def qss(p: dict) -> str:
    return _base_qss(p) + _arrows_qss(p).replace("{{", "{").replace("}}", "}")


def _base_qss(p: dict) -> str:
    return f"""
* {{ outline: none; }}
QWidget {{ background: {p['bg']}; color: {p['text']}; font-size: 14px; }}
QWidget#transparent, QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QToolTip {{ background: {p['panel']}; color: {p['text']}; border: 1px solid {p['border2']}; padding: 6px; }}
QFrame[card="true"] {{ background: {p['panel']}; border: 1px solid {p['border']}; border-radius: 14px; }}
QFrame[card="soft"] {{ background: {p['accentSoftHex']}; border: none; border-radius: 12px; }}
QFrame[card="panel2"] {{ background: {p['panel2']}; border: none; border-radius: 10px; }}
QFrame#header, QFrame#sidebar {{ background: {p['panel']}; border: none; }}
QFrame#header {{ border-bottom: 1px solid {p['border']}; }}
QFrame#sidebar {{ border-right: 1px solid {p['border']}; }}
QLabel[role="h1"] {{ font-size: 24px; font-weight: 600; }}
QLabel[role="h2"] {{ font-size: 16px; font-weight: 600; }}
QLabel[role="title"] {{ font-size: 18px; font-weight: 700; }}
QLabel[role="hero"] {{ font-size: 46px; font-weight: 300; }}
QLabel[role="muted"] {{ color: {p['muted']}; }}
QLabel[role="small"] {{ color: {p['muted']}; font-size: 12px; }}
QLabel[role="section"] {{ color: {p['muted']}; font-size: 11px; font-weight: 600; letter-spacing: 2px; padding: 10px 8px 4px 8px; }}
QLabel[role="kpi"] {{ font-size: 26px; font-family: "Consolas", "Menlo", "DejaVu Sans Mono", monospace; }}
QLabel[role="kpiAccent"] {{ font-size: 30px; color: {p['accent']}; font-family: "Consolas", "Menlo", "DejaVu Sans Mono", monospace; }}
QLabel[role="mono"] {{ font-family: "Consolas", "Menlo", "DejaVu Sans Mono", monospace; }}
QLabel[role="chip"] {{ background: {p['accentSoftHex']}; color: {p['accent']}; border-radius: 13px; padding: 5px 12px; font-weight: 600; font-size: 13px; }}
QLabel a {{ color: {p['accent']}; }}

QPushButton {{ background: {p['panel2']}; color: {p['text']}; border: 1px solid {p['border2']}; border-radius: 9px; padding: 8px 14px; min-height: 22px; }}
QPushButton:hover {{ border-color: {p['accent']}; }}
QPushButton:disabled {{ color: {p['muted']}; border-color: {p['border']}; }}
QPushButton[kind="primary"] {{ background: {p['accent']}; color: {p['onAccent']}; border: none; font-weight: 600; }}
QPushButton[kind="primary"]:hover {{ background: {p['accentHover']}; }}
QPushButton[kind="primary"]:disabled {{ background: {p['border2']}; color: {p['muted']}; }}
QPushButton[kind="chip"] {{ border-radius: 15px; padding: 5px 12px; font-size: 13px; }}
QPushButton[kind="chip"]:checked {{ background: {p['accent']}; color: {p['onAccent']}; border-color: {p['accent']}; }}
QPushButton[kind="nav"] {{ text-align: left; background: transparent; border: 1px solid transparent; padding: 8px 10px; border-radius: 9px; }}
QPushButton[kind="nav"]:hover {{ background: {p['panel2']}; }}
QPushButton[kind="nav"]:checked {{ background: {p['accentSoftHex']}; border-color: {p['accent']}; font-weight: 600; }}
QPushButton[kind="big"] {{ text-align: left; background: {p['panel']}; border: 1px solid {p['border2']}; border-radius: 22px; padding: 26px; }}
QPushButton[kind="big"]:hover {{ border-color: {p['accent']}; }}
QPushButton[kind="drop"] {{ background: {p['panel']}; border: 2px dashed {p['border2']}; border-radius: 22px; font-size: 18px; }}
QPushButton[kind="drop"]:hover {{ border-color: {p['accent']}; }}
QFrame#dropzone {{ background: {p['panel']}; border: 2px dashed {p['border2']}; border-radius: 22px; }}
QFrame#dropzone:hover, QFrame#dropzone:focus, QFrame#dropzone[active="true"] {{ border-color: {p['accent']}; }}
QFrame#dropzone[active="true"] {{ background: {p['accentSoftHex']}; }}
QPushButton[kind="recent"] {{ text-align: left; padding: 9px 12px; }}
QPushButton[kind="transport"] {{ font-family: "Consolas", "Menlo", "DejaVu Sans Mono", monospace; font-weight: 600; padding: 4px 8px; min-width: 30px; }}
QPushButton[kind="toggle"]:checked {{ background: {p['accent']}; color: {p['onAccent']}; border-color: {p['accent']}; }}
QPushButton[kind="transport"]:checked {{ background: {p['accent']}; color: {p['onAccent']}; border-color: {p['accent']}; }}
QPushButton[kind="option"] {{ text-align: left; padding: 10px 14px; }}
QPushButton[kind="option"][state="ok"] {{ border: 2px solid {p['good']}; }}
QPushButton[kind="option"][state="bad"] {{ border: 2px solid {p['bad']}; }}
QToolButton {{ background: {p['panel2']}; color: {p['text']}; border: 1px solid {p['border2']}; border-radius: 9px; padding: 6px; }}
QToolButton:hover {{ border-color: {p['accent']}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}
QMenu {{ background: {p['panel']}; color: {p['text']}; border: 1px solid {p['border2']}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p['accentSoftHex']}; color: {p['text']}; }}
QDialog {{ background: {p['bg']}; }}
QToolButton[kind="help"] {{ background: {p['accentSoftHex']}; color: {p['accent']}; border: 1px solid {p['accent']}; border-radius: 11px; font-weight: 800; padding: 0px; min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px; }}
QToolButton[kind="theme"] {{ border-radius: 20px; min-width: 38px; max-width: 38px; min-height: 38px; max-height: 38px; padding: 0; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
  background: {p['panel2']}; color: {p['text']}; border: 1px solid {p['border2']}; border-radius: 8px; padding: 6px 8px;
  selection-background-color: {p['accent']}; selection-color: {p['onAccent']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {p['accent']}; }}
QLineEdit[invalid="true"] {{ border-color: {p['bad']}; }}
QComboBox QAbstractItemView {{ background: {p['panel']}; color: {p['text']}; selection-background-color: {p['accent']}; selection-color: {p['onAccent']}; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 4px; border: 1px solid {p['border2']}; background: {p['panel2']}; }}
QCheckBox::indicator:checked {{ background: {p['accent']}; border-color: {p['accent']}; }}
QSlider:horizontal {{ min-height: 26px; background: transparent; }}
QSlider::groove:horizontal {{ height: 6px; background: {p['border']}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {p['accent']}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {p['accent']}; border: 2px solid {p['panel']}; width: 14px; height: 14px; margin: -6px 0; border-radius: 9px; }}
QProgressBar {{ background: {p['panel2']}; border: none; border-radius: 6px; height: 12px; text-align: center; color: {p['text']}; }}
QProgressBar::chunk {{ background: {p['accent']}; border-radius: 6px; }}
QTableWidget {{ background: {p['panel']}; alternate-background-color: {p['panel2']}; gridline-color: {p['border']}; border: 1px solid {p['border']}; border-radius: 10px; }}
QHeaderView::section {{ background: {p['panel2']}; color: {p['text']}; border: none; border-bottom: 1px solid {p['border']}; padding: 6px 8px; font-weight: 600; }}
QTableWidget::item:selected {{ background: {p['accentSoftHex']}; color: {p['text']}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p['border2']}; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p['border2']}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QFrame#popup {{ background: {p['panel']}; border: 1px solid {p['accent']}; border-radius: 12px; }}
QMessageBox {{ background: {p['panel']}; }}
"""
