# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Pruebas de la interfaz simulando clics reales (sin pantalla)."""

import os
import sys
import time
import traceback

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def errors():
    errs = []
    old = sys.excepthook
    sys.excepthook = lambda t, v, tb: errs.append("".join(traceback.format_exception(t, v, tb)))
    yield errs
    sys.excepthook = old


def make_window(tmp_path):
    from turbulens.gui.app import MainWindow

    w = MainWindow(data_root=str(tmp_path / "datos"))
    w.resize(1400, 880)
    w.show()
    QApplication.processEvents()
    return w


@pytest.mark.parametrize("idx,mode", [(0, "analisis"), (1, "educativo"), (2, "imagenes"), (3, "satelite")])
@pytest.mark.parametrize("where", ["boton", "tarjeta"])
def test_enter_mode_from_start_screen(app, errors, tmp_path, idx, mode, where):
    from turbulens.gui.pages.misc import ModeCard

    w = make_window(tmp_path)
    card = w.start.findChildren(ModeCard)[idx]
    if where == "boton":
        QTest.mouseClick(card.findChildren(QPushButton)[0], Qt.LeftButton)
    else:
        QTest.mouseClick(card, Qt.LeftButton, pos=QPoint(30, 30))
    QApplication.processEvents()
    assert w.mode == mode
    assert w.root.currentIndex() == 1
    # Recorrer todo el menú del modo con clics
    for b in list(w.nav_buttons.values()):
        QTest.mouseClick(b, Qt.LeftButton)
        QApplication.processEvents()
    assert not errors, errors[0]
    w.close()


def test_open_and_process_video_in_each_mode(app, errors, tmp_path):
    from synthetic import make_video

    vid = str(tmp_path / "v.mkv")
    make_video(vid, n=180, w=480, h=320)
    w = make_window(tmp_path)
    for mode in ("analisis", "educativo"):
        w.set_mode(mode)
        w.go("video")
        w.page_by_key["video"].open(vid)
        s = w.session
        assert s.info is not None and s.info.n_frames == 180
        s.out_dir = str(tmp_path / f"out_{mode}")
        s.params.scale_arcsec_px = 1.0
        for key in ("region", "parametros", "procesar"):
            w.go(key)
        pg = w.page_by_key["procesar"]
        pg.start()
        t0 = time.time()
        while pg.thread is not None and time.time() - t0 < 120:
            QApplication.processEvents()
            time.sleep(0.02)
        assert s.result is not None and s.dimm.n_detected > 150
        w.go("resultados")
        w.page_by_key["resultados"].save()
        w.go("historial")
        assert any(r["modo"] == mode for r in s.history.list())
    # Historial compartido: los dos análisis se ven desde los dos modos
    assert len(w.sessions["analisis"].history.list()) == 2
    assert len(w.sessions["educativo"].history.list()) == 2
    w.go_start()
    assert not errors, errors[0]
    w.close()


def test_mi_video_in_lessons(app, errors, tmp_path):
    """La ficha «Mi video» de las lecciones usa el video propio (del modo educativo o, si no hay, del de análisis)."""
    from synthetic import make_video

    w = make_window(tmp_path)
    w.set_mode("educativo")
    w.go("l1")
    l1 = w.page_by_key["l1"]
    QTest.mouseClick(l1.src.buttons["propio"], Qt.LeftButton)
    QApplication.processEvents()
    assert l1.src.value() == "ejemplo" and w.toast_lbl.isVisible()  # sin video: explica qué hacer
    vid = str(tmp_path / "v.mkv")
    make_video(vid, n=150, w=400, h=300)
    w.set_mode("analisis")
    w.page_by_key["video"].open(vid)
    w.session.out_dir = str(tmp_path / "out")
    w.session.params.scale_arcsec_px = 1.0
    for k in ("region", "parametros", "procesar"):
        w.go(k)
    pg = w.page_by_key["procesar"]
    pg.start()
    t0 = time.time()
    while pg.thread is not None and time.time() - t0 < 120:
        QApplication.processEvents()
        time.sleep(0.02)
    w.set_mode("educativo")
    w.go("l1")
    QTest.mouseClick(l1.src.buttons["propio"], Qt.LeftButton)
    QApplication.processEvents()
    assert l1.src.value() == "propio"
    assert l1.data()["name"].startswith("Mi video") and l1.data()["sep"].size > 100
    assert not errors, errors[0]
    w.close()


def test_one_file_chooser_everywhere():
    """Todas las búsquedas de archivos y carpetas pasan por choose_file / choose_folder (el selector del sistema)."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1] / "turbulens" / "gui"
    for p in root.rglob("*.py"):
        if p.name == "widgets.py":
            continue
        src = p.read_text(encoding="utf-8")
        for f in ("getOpenFileName", "getSaveFileName", "getExistingDirectory", "DontUseNativeDialog"):
            assert f not in src, f"{p.name} usa {f}: debe usar choose_file / choose_folder"


def test_processing_blocked_without_scale(app, errors, tmp_path):
    """Sin escala de placa no se puede procesar: aviso visible y botón desactivado."""
    from synthetic import make_video

    vid = str(tmp_path / "v.mkv")
    make_video(vid, n=40, w=320, h=240)
    w = make_window(tmp_path)
    w.set_mode("analisis")
    w.page_by_key["video"].open(vid)
    w.session.params.scale_arcsec_px = None
    w.go("procesar")
    pg = w.page_by_key["procesar"]
    assert not pg.start_b.isEnabled()
    assert not pg.scale_warn.isHidden()
    w.session.params.scale_arcsec_px = 0.6
    w.go("procesar")
    assert pg.start_b.isEnabled() and pg.scale_warn.isHidden()
    w.close()


def test_device_chips_wrap_instead_of_clipping(app, errors, tmp_path):
    """Con nombres largos o muchos equipos propios, las fichas pasan a otra línea en lugar de recortarse."""
    from turbulens.gui.widgets import ChipGroup

    g = ChipGroup([(str(i), f"Máscara propia número {i} · 2,5 / 14 cm") for i in range(6)], wrap=True)
    g.resize(420, 40)
    g.show()
    for _ in range(5):
        QApplication.processEvents()
    one_row = max(b.sizeHint().height() for b in g.buttons.values())
    assert g.minimumHeight() > 2 * one_row
    for b in g.buttons.values():
        assert b.width() >= b.sizeHint().width()  # ninguna ficha queda más angosta que su texto
    g.close()
    assert not errors


def test_help_popup_opens_on_the_screen_of_its_button(app, errors, tmp_path):
    """La ventana de ayuda de «!» aparece junto a su botón y dentro de la pantalla, no en otro monitor."""
    from turbulens.gui.widgets import HelpButton, HelpPopup

    w = make_window(tmp_path)
    w.set_mode("analisis")
    w.go("parametros")
    QApplication.processEvents()
    btns = [b for b in w.findChildren(HelpButton) if b.isVisible()]
    assert btns
    b = btns[0]
    b._show()
    QApplication.processEvents()
    pops = [p for p in QApplication.topLevelWidgets() if isinstance(p, HelpPopup) and p.isVisible()]
    assert pops
    pop = pops[-1]
    avail = b.screen().availableGeometry()
    assert avail.contains(pop.frameGeometry().topLeft()) and avail.contains(pop.frameGeometry().bottomRight())
    anchor = b.mapToGlobal(QPoint(0, 0))
    assert abs(pop.y() - (anchor.y() + b.height())) < 40 or pop.geometry().bottom() <= anchor.y()
    pop.close()
    w.close()
    assert not errors


def test_oan_devices_dialog_equipment(app, errors, tmp_path):
    """Telescopio y cámara se eligen por separado; la escala depende del ancho del video solo en cámaras de fotos."""
    from turbulens.core import devices
    from turbulens.gui.oan import OanDevicesDialog

    d = OanDevicesDialog(None, 1920)
    d.show()
    QApplication.processEvents()
    assert not hasattr(d, "montages")
    for tel_id, cam_id in devices.MONTAGES:
        d.rows["tel"]["chips"].buttons[tel_id].click()
        d.rows["cam"]["chips"].buttons[cam_id].click()
        QApplication.processEvents()
        tel, cam, mask, vw, scale = d.selection()
        assert (tel.key, cam.key) == (tel_id, cam_id)
        assert (vw is not None) == cam.video
        assert scale == pytest.approx(devices.plate_scale(tel, cam, vw))
    d.rows["tel"]["chips"].buttons["8se"].click()
    d.rows["cam"]["chips"].buttons["t5i"].click()
    assert d.selection()[4] == pytest.approx(1.179, abs=0.001)  # 22,3 mm ÷ 1920 px = 11,61 µm a 2032 mm
    assert "1920 × 1080" in d.vw_note.text()
    d.close()
    assert not errors

def test_parameters_remember_last_montage(app, errors, tmp_path):
    """«Calcular…» empieza cerrado; el último montaje aplicado vuelve al abrir TurbuLENS otra vez."""
    from turbulens.core import devices as dv

    w = make_window(tmp_path)
    w.set_mode("analisis")
    w.go("parametros")
    pp = w.page_by_key["parametros"]
    assert not pp.calc_b.isChecked()
    tel, cam, mask = dv.by_key(dv.TELESCOPES, "cge11"), dv.by_key(dv.CAMERAS, "st2000"), dv.MASKS[0]
    pp._apply_setup(tel, cam, mask, None, dv.plate_scale(tel, cam))
    assert w.session.params.scale_arcsec_px == pytest.approx(0.545, abs=0.001)
    w.close()

    w2 = make_window(tmp_path)
    w2.set_mode("analisis")
    w2.go("parametros")
    pp2 = w2.page_by_key["parametros"]
    assert w2.session.params.scale_arcsec_px == pytest.approx(0.545, abs=0.001)
    assert pp2._setup and pp2._setup["tel"] == "cge11" and pp2._setup["cam"] == "st2000"
    assert "CGE" in pp2.oan_msg.text() and not pp2.calc_b.isChecked()
    assert pp2.cam.currentData()["key"] == "st2000" and pp2.cam_kind.value() == "astro"
    names = [pp2.cam.itemText(i) for i in range(pp2.cam.count())]
    assert "SBIG ST-402ME" in names and "ZWO ASI290MM" in names  # las del OAN y algunas comunes
    w2.session.params.scale_arcsec_px = 1.0  # la escala cambió por otro camino: el aviso del montaje ya no vale
    pp2.refresh()
    assert pp2.oan_msg.isHidden()
    w2.close()
    assert not errors


def test_photo_camera_scale_follows_video_width(app, errors, tmp_path):
    """Con una cámara de fotos, abrir un video de otro ancho recalcula la escala y respeta D y B escritos a mano."""
    from synthetic import make_video

    from turbulens.core import devices as dv

    w = make_window(tmp_path)
    w.set_mode("analisis")
    w.go("parametros")
    pp = w.page_by_key["parametros"]
    tel, cam, mask = dv.by_key(dv.TELESCOPES, "8se"), dv.by_key(dv.CAMERAS, "d5600"), dv.by_key(dv.MASKS, "grupo8")
    pp._apply_setup(tel, cam, mask, 1920, dv.plate_scale(tel, cam, 1920))
    assert w.session.params.scale_arcsec_px == pytest.approx(1.242, abs=0.001)
    pp.D.setValue(3.0)
    vid = str(tmp_path / "v960.mkv")
    make_video(vid, n=20, w=960, h=540)
    w.page_by_key["video"].open(vid)
    QApplication.processEvents()
    assert w.session.params.scale_arcsec_px == pytest.approx(2.485, abs=0.001)
    assert w.session.params.D_cm == pytest.approx(3.0)
    w.go("parametros")
    assert "960" in pp.oan_msg.text() and not pp.oan_msg.isHidden()
    w.close()
    assert not errors


def _process(w, tmp_path, vid, label_text=""):
    s = w.session
    w.page_by_key["video"].open(vid)
    s.out_dir = str(tmp_path / "salida")
    s.params.scale_arcsec_px = 1.0
    w.go("procesar")
    pg = w.page_by_key["procesar"]
    pg.start()
    t0 = time.time()
    while pg.thread is not None and time.time() - t0 < 120:
        QApplication.processEvents()
        time.sleep(0.01)
    assert s.result is not None
    rp = w.page_by_key["resultados"]
    rp.labelEdit.setText(label_text)
    rp.save()
    return pg


def test_video_page_first_look_recent_videos_and_live_processing(app, errors, tmp_path):
    from synthetic import make_video

    vid = str(tmp_path / "estrella.mkv")
    make_video(vid, n=150, w=480, h=320)
    w = make_window(tmp_path)
    w.settings.remove("videos_recientes")  # la configuración de las pruebas es compartida: se empieza sin recientes
    w.set_mode("analisis")
    vp = w.page_by_key["video"]
    assert vp.empty.isVisible() and not vp.recent_card.isVisible()  # sin videos recientes todavía
    pg = _process(w, tmp_path, vid)
    assert w.session.look and w.session.look["found"]
    assert "✓" in vp.look_lbl.text()
    # Procesar mostró el recorte y el seeing parcial mientras avanzaba, y los deja al terminar
    w.go("procesar")
    assert pg.live.isVisible() and pg.live_view.img is not None
    assert pg.live_vals["n"].text() not in ("", "—") and "″" in pg.live_eps.text()
    # Otra sesión (otro modo) sin video: la página vacía ofrece el video reciente
    w.set_mode("educativo")
    w.go("video")
    assert vp.recent_card.isVisible()
    btns = [b for b in vp.recent_card.findChildren(QPushButton) if b.text() == "estrella.mkv"]
    assert btns
    btns[0].click()
    QApplication.processEvents()
    assert w.session.info is not None and w.session.info.name == "estrella.mkv"
    assert not errors, errors[0]
    w.close()


def test_history_sorts_by_value_and_opens_the_right_analysis(app, errors, tmp_path, monkeypatch):
    from synthetic import make_video

    from turbulens.gui import widgets
    from turbulens.gui.pages import analysis

    a, b = str(tmp_path / "a.mkv"), str(tmp_path / "b.mkv")
    make_video(a, n=120, w=480, h=320, sigma_l=0.4, sigma_t=0.4)
    make_video(b, n=120, w=480, h=320, sigma_l=1.2, sigma_t=1.2)
    w = make_window(tmp_path)
    w.set_mode("analisis")
    _process(w, tmp_path, a, "tranquila")
    _process(w, tmp_path, b, "turbulenta")
    w.go("historial")
    hp = w.page_by_key["historial"]
    t = hp.table
    assert hp.COLS.index("Seeing (″)") == 3  # el seeing se ve sin desplazar la tabla
    # Ordenar por seeing (de mayor a menor) y abrir la primera fila: debe abrir «turbulenta» aunque se guardó después
    t.sortItems(3, Qt.DescendingOrder)
    assert t.item(0, 2).text() == "turbulenta" and "±" in t.item(0, 3).text()
    t.selectRow(0)
    hp._open()
    assert w.current == "resultados" and w.session.result.video["name"] == "b.mkv"
    assert w.page_by_key["resultados"].labelEdit.text() == "turbulenta"
    # Borrar el análisis abierto: vuelve a quedar «sin guardar» (y se pregunta antes de perderlo)
    w.go("historial")
    for i in range(t.rowCount()):
        t.item(i, 0).setCheckState(Qt.Checked if t.item(i, 2).text() == "turbulenta" else Qt.Unchecked)
    monkeypatch.setattr(analysis, "ask", lambda *a_, **k: True)
    hp._delete()
    assert [r["label"] for r in w.session.history.list()] == ["tranquila"]
    assert w.session.saved_id is None and w.session.unsaved()
    asked = []
    monkeypatch.setattr(widgets, "ask_save", lambda *a_, **k: asked.append(1) or "descartar")
    t.selectRow(0)
    hp._open()
    assert asked and w.session.result.video["name"] == "a.mkv"
    assert not errors, errors[0]
    w.close()


@pytest.mark.parametrize("lang", ["es", "pt"])
def test_no_page_wider_than_a_1280x720_window(app, errors, tmp_path, lang):
    """En 1280 × 720 (un portátil común) ninguna página se sale a lo ancho."""
    import numpy as np
    from PySide6.QtWidgets import QScrollArea
    from synthetic import make_video

    from turbulens import i18n
    from turbulens.core.imageio import write_fits
    from turbulens.gui.app import MainWindow

    from turbulens.gui import i18n_qt

    i18n_qt.install()  # los textos de la interfaz pasan por la traducción, como al abrir TurbuLENS
    vid = str(tmp_path / "v.mkv")
    make_video(vid, n=100, w=480, h=320)
    # Con la fuente más ancha de las habituales en Linux (DejaVu Sans), como en el servidor de pruebas: si cabe con
    # ella, cabe con Segoe UI, San Francisco o Inter.
    from PySide6.QtGui import QFont, QFontDatabase

    old_font = QApplication.font()
    if "DejaVu Sans" in QFontDatabase.families():
        f = QFont()
        f.setFamilies(["DejaVu Sans"])
        f.setPixelSize(14)
        QApplication.setFont(f)
    i18n.load(lang)
    try:
        w = MainWindow(data_root=str(tmp_path / "datos"))
        w.resize(1280, 720)
        w.show()
        wide = []

        def check(name):
            for _ in range(6):
                QApplication.processEvents()
            page = w.pages.currentWidget() if w.root.currentIndex() == 1 else w.root.currentWidget()
            for sa in page.findChildren(QScrollArea):
                if sa.isVisible() and sa.horizontalScrollBar().maximum() > 0:
                    wide.append(name)
                    break

        w.root.setCurrentIndex(0)
        check("inicio")
        fp = str(tmp_path / "c.fits")
        write_fits(fp, (1000 + np.random.default_rng(1).normal(0, 10, (300, 400))).astype(np.float32), {"EXPTIME": 1.0})
        for mode in ("analisis", "educativo", "imagenes", "satelite"):
            w.set_mode(mode)
            if mode == "analisis":
                _process(w, tmp_path, vid)
            if mode == "imagenes":
                w.page_by_key["img_ver"].open(fp)
            for k in list(w.nav_buttons):
                w.go(k)
                check(f"{mode}/{k}")
        assert not wide, wide
        w.close()
    finally:
        i18n.load("es")
        QApplication.setFont(old_font)
    assert not errors, errors[0]


def test_lessons_seen_get_a_check_in_the_menu(app, errors, tmp_path):
    w = make_window(tmp_path)
    w.set_mode("educativo")
    assert w.nav_buttons["bienvenida"].text().endswith("✓")  # la primera página ya se está viendo
    assert not w.nav_buttons["l3"].text().endswith("✓")
    w.go("l3")
    assert w.nav_buttons["l3"].text().endswith("✓") and w.nav_buttons["l3"].text().count("✓") == 1
    w.set_mode("analisis")
    w.set_mode("educativo")  # al volver al modo se conserva lo visto
    assert w.nav_buttons["l3"].text().endswith("✓")
    assert not any(b.text().endswith("✓") for k, b in w.nav_buttons.items() if k in ("video", "historial"))
    assert not errors, errors[0]
    w.close()
