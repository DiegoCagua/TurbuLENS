# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Pantalla de inicio y «Acerca de»."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from ... import (APP_NAME, COURSE, AUTHORS, INSTITUTION, LICENSE_NAME, LICENSE_SUMMARY, REPO_URL, __version__,
                 SCALE_LINKS, citation_apa, citation_bibtex)
from ..theme import theme
from ... import i18n
from ...i18n import tr
from ..widgets import Card, ChipGroup, app_icon, button, hbox, label, sun_moon_icon
from .base import Page


class ModeCard(QFrame):
    def __init__(self, title, text, cta, cb):
        super().__init__()
        self.setProperty("card", "true")
        self.setCursor(Qt.PointingHandCursor)
        self.cb = cb
        self.setMinimumSize(380, 150)
        self.setMaximumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 24, 26, 22)
        lay.setSpacing(10)
        self._lay = lay
        t = label(title, "h1")
        d = label(text, "muted", wrap=True)
        d.setStyleSheet("font-size:15px;")
        lay.addWidget(t)
        lay.addWidget(d)
        lay.addStretch(1)
        b = button(cta, "primary", lambda *_: cb())  # clicked envía «checked»: no pasarlo a cb
        b.setMinimumHeight(42)
        lay.addLayout(hbox(b, "stretch"))

    def set_compact(self, on: bool) -> None:
        self._lay.setContentsMargins(*((22, 16, 22, 16) if on else (26, 24, 26, 22)))
        self._lay.setSpacing(6 if on else 10)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.cb()


class StartPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        # Todo va dentro de un área con desplazamiento: en pantallas bajas (1280 × 720) nada queda fuera de alcance.
        from ..widgets import scroll

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        body.setObjectName("transparent")
        outer.addWidget(scroll(body))
        lay = QVBoxLayout(body)
        lay.setContentsMargins(30, 20, 30, 24)
        lay.setSpacing(22)
        self._lay = lay
        self._compact = None
        top = QHBoxLayout()
        top.addStretch(1)
        from PySide6.QtWidgets import QComboBox

        self.lang_c = QComboBox()
        for code, name in i18n.LANGUAGES:
            self.lang_c.addItem(name, code)
        self.lang_c.setCurrentIndex([c for c, _ in i18n.LANGUAGES].index(i18n.lang()))
        self.lang_c.setToolTip("Idioma · Language · Idioma")
        self.lang_c.currentIndexChanged.connect(self._lang_changed)
        top.addWidget(self.lang_c)
        self.theme_b = QToolButton()
        self.theme_b.setProperty("kind", "theme")
        self.theme_b.setCursor(Qt.PointingHandCursor)
        self.theme_b.clicked.connect(theme.toggle)
        top.addWidget(self.theme_b)
        lay.addLayout(top)
        self.logo = QLabel()
        self.logo.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.logo)
        t = label(APP_NAME, "hero")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        self.hero = t
        i = label(INSTITUTION, "muted")
        i.setAlignment(Qt.AlignCenter)
        lay.addWidget(i)
        d = label("Mide el seeing de tu cielo con un DIMM, aprende estadística con datos reales, calibra imágenes "
                  "astronómicas y revisa las nubes con el satélite GOES.", "muted", wrap=True)
        d.setAlignment(Qt.AlignCenter)
        lay.addWidget(d)
        from PySide6.QtWidgets import QGridLayout

        grid = QGridLayout()
        grid.setSpacing(20)
        self._grid = grid
        self._cards = []
        for i, (title, text, cta, mode) in enumerate((
            ("Medición del seeing", "Para mediciones reales de tu sitio de observación con un DIMM: extracción de cuadros, "
             "seeing, historial y exportación de datos.", "Entrar al modo medición  →", "analisis"),
            ("Modo educativo", "Aprende estadística con un experimento astronómico real: histogramas, media, desviación "
             "estándar, la campana de Gauss y más. Para colegios y cursos.", "Entrar al modo educativo  →", "educativo"),
            ("Imágenes", "Calibra tus imágenes con darks y flats, lee el valor de cada píxel como en DS9 y mide el "
             "FWHM y el seeing de una estrella. Abre FITS, PNG, TIFF y JPG.", "Entrar al modo imágenes  →", "imagenes"),
            ("Satélite", "Revisa con el satélite GOES-Este si había nubes, hora por hora y sobre un mapa, y estima el seeing "
             "de una noche con tres canales infrarrojos.", "Entrar al modo satélite  →", "satelite"),
        )):
            c = ModeCard(title, text, cta, lambda *_, m=mode: self.main.set_mode(m))
            grid.addWidget(c, i // 2, i % 2)
            self._cards.append(c)
        cards = QHBoxLayout()
        cards.addStretch(1)
        cards.addLayout(grid, 4)
        cards.addStretch(1)
        lay.addLayout(cards)
        n = label("Los modos de medición y educativo comparten el historial y los equipos: lo que guardes en uno lo ves en "
                  "el otro.", "muted")
        n.setAlignment(Qt.AlignCenter)
        lay.addWidget(n)
        lay.addStretch(1)
        foot = hbox("stretch", label(tr("Uso no comercial · versión {}").format(__version__), "small"),
                    button("Acerca de", slot=self.main.show_start_about), "stretch")
        lay.addLayout(foot)
        theme.changed.connect(self.on_theme)
        self.on_theme(theme.pal)

    def _lang_changed(self, *_):
        code = self.lang_c.currentData()
        if code and code != i18n.lang() and self.main.change_language(code) is False:
            self.lang_c.blockSignals(True)
            self.lang_c.setCurrentIndex([c for c, _ in i18n.LANGUAGES].index(i18n.lang()))
            self.lang_c.blockSignals(False)

    def on_theme(self, pal):
        self.logo.setPixmap(app_icon(60 if self._compact else 84))
        self.theme_b.setIcon(sun_moon_icon(theme.dark, pal["text"]))
        self.theme_b.setToolTip("Tema claro" if theme.dark else "Tema oscuro")

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        compact = self.height() < 860
        if compact != self._compact:
            self._compact = compact
            self._lay.setSpacing(12 if compact else 22)
            self._lay.setContentsMargins(*((30, 12, 30, 14) if compact else (30, 20, 30, 24)))
            self._grid.setSpacing(14 if compact else 20)
            self.hero.setStyleSheet("font-size: 34px;" if compact else "")
            for c in self._cards:
                c.set_compact(compact)
            self.logo.setPixmap(app_icon(60 if compact else 84))


class StartAbout(QWidget):
    """«Acerca de» abierto desde la pantalla de inicio: página completa con un botón para volver."""

    def __init__(self, main):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("header")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(18, 10, 18, 10)
        bl.addWidget(button("← Volver al inicio", slot=main.go_start))
        bl.addStretch(1)
        lay.addWidget(bar)
        lay.addWidget(AboutPage(main), 1)


class AboutPage(Page):
    title = f"Acerca de {APP_NAME}"

    def __init__(self, main):
        super().__init__(main)
        lang_card = Card("Idioma · Language · Idioma")
        self.lang = ChipGroup([(code, name) for code, name in i18n.LANGUAGES])
        self.lang.set_value(i18n.lang())
        self.lang.changed.connect(self._lang_changed)
        lang_card.add(label("Cambia el idioma de toda la aplicación. Tus datos y mediciones se conservan.", "muted", wrap=True),
                      self.lang)
        from ..app import UI_SCALES, ui_scale_setting

        self.ui_scale = ChipGroup([(k, t) for k, t in UI_SCALES])
        self.ui_scale.set_value(ui_scale_setting())
        self.ui_scale.changed.connect(self._scale_changed)
        lang_card.add(label("Tamaño de la interfaz", "h2"),
                      label("100 % muestra las páginas completas aunque Windows o Linux tengan la pantalla al 125 % o 150 %. "
                            "El cambio se aplica al volver a abrir TurbuLENS.", "muted", wrap=True), self.ui_scale)
        self.lay.addWidget(lang_card)
        c = Card()
        refs = ("<a href='https://arxiv.org/abs/astro-ph/0111022'>Tokovinin (2002), From differential image motion to seeing. "
                "PASP 114, 1156</a><br>" + tr("Protocolo «Determina la nitidez del cielo nocturno», ANDEAN ROAD (2026)") + "<br>"
                + "<a href='https://arxiv.org/abs/1112.3497'>Cavazzani, Ortolani y Zitelli (2012), Site testing at "
                "astronomical sites: seeing evaluation from satellite based data</a><br>"
                + tr("Datos del satélite: NOAA GOES-R Series (ABI L2 CMIPF) · Mapas: Natural Earth") + "<br>"
                + "<a href='https://github.com/astronexus/ATHYG-Database'>"
                + tr("Catálogo de estrellas: AT-HYG v3.2 (Tycho-2 y Gaia DR3), CC BY-SA 4.0") + "</a><br>"
                + "<br>".join(f"<a href='{u}'>{tr(t)}</a>" for u, t in SCALE_LINKS))
        rows = [
            ("", tr("{} separa videos de un DIMM (monitor de movimiento diferencial de imagen) en imágenes, mide la "
                    "imagen doble de una estrella y estima el seeing del lugar de observación. Tiene cuatro modos: medición "
                    "del seeing, educativo (para aprender estadística), imágenes (calibración, visor de píxeles y FWHM de "
                    "estrellas) y satélite (nubes y seeing con GOES).").format(APP_NAME)),
            ("Autores", "<br><br>".join(f"<b>{n}</b>" + (f"<br>{tr(r)}" if r else "") for n, r in AUTHORS)),
            ("Institución", INSTITUTION),
            ("Asignatura", tr(COURSE)),
            ("Licencia", f"<b>{LICENSE_NAME}</b>. {tr(LICENSE_SUMMARY)}<br><a href='{REPO_URL}'>{REPO_URL}</a>"),
            ("Referencias", refs),
            ("Tecnología", "Python · NumPy · PySide6 (Qt) · PyAV (FFmpeg) · Pillow · openpyxl · pyfive"),
            ("Versión", __version__),
        ]
        g = QGridLayout()
        g.setHorizontalSpacing(18)
        g.setVerticalSpacing(12)
        for r, (k, v) in enumerate(rows):
            if k:
                g.addWidget(label(k, "muted"), r, 0, Qt.AlignTop)
            lv = label(v, wrap=True, rich=True)
            g.addWidget(lv, r, 1 if k else 0, 1, 1 if k else 2)
        g.setColumnStretch(1, 1)
        c.add(g)
        self.lay.addWidget(c)
        cite = Card("Cómo citar TurbuLENS")
        cite.add(label("Si usas TurbuLENS en un trabajo, informe, clase o publicación, da crédito a los autores con esta referencia:",
                       "muted", wrap=True))
        apa = label(citation_apa(), wrap=True)
        apa.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bib = label(citation_bibtex().replace("\n", "<br>").replace("  ", "&nbsp;&nbsp;"), "mono", wrap=True, rich=True)
        bib.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box = Card(kind="panel2", margins=(12, 10, 12, 10))
        box.add(bib)
        self.copied = label("", "small")
        cite.add(label("APA", "small"), apa, label("BibTeX", "small"), box,
                 hbox(button("Copiar cita APA", slot=lambda: self._copy(citation_apa())),
                      button("Copiar BibTeX", slot=lambda: self._copy(citation_bibtex())), self.copied, "stretch"))
        self.lay.addWidget(cite)
        self.lay.addStretch(1)

    def _scale_changed(self):
        v = self.ui_scale.value()
        if v:
            from PySide6.QtCore import QSettings

            QSettings("TurbuLENS", "TurbuLENS").setValue("escala_interfaz", v)
            self.main.toast("El nuevo tamaño se aplica al volver a abrir TurbuLENS.")

    def _lang_changed(self):
        code = self.lang.value()
        if code and code != i18n.lang():
            if self.main.change_language(code) is False:
                self.lang.blockSignals(True)
                self.lang.set_value(i18n.lang())
                self.lang.blockSignals(False)

    def _copy(self, text):
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(text)
        self.copied.setText("Copiado ✓")
