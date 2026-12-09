# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Escala de placa con las estrellas de un video enfocado y el catálogo AT-HYG."""

import glob
import math
import os

import numpy as np
import pytest

from turbulens.core import platescale as ps
from synthetic import star_field, write_video

T3 = "/home/claude/real/t3/IMAGENES_CUPULA/bina1"


@pytest.fixture(scope="module")
def app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_catalog_names_angles_and_proper_motion():
    ra, dec, mag = ps.catalog()
    assert ra.size > 2_500_000 and np.all(np.diff(dec) >= 0)
    alt = ps.find_named("altair")
    assert alt[0] == "Altair (α Aql)" and abs(alt[1] - 297.6945) < 1e-3
    assert ps.find_named("α PsA")[0].startswith("Fomalhaut")
    # Altair se movió unos 17″ desde 2000 (536,8 y 385,5 mas/año)
    r2, d2 = ps.target_at(alt, 2026.8)
    moved = math.hypot((r2 - alt[1]) * math.cos(math.radians(alt[2])), d2 - alt[2]) * 3600
    assert moved == pytest.approx(17.7, abs=0.5)
    assert ps.parse_angle("19 50 47", hours=True) == pytest.approx(297.6958, abs=1e-3)
    assert ps.parse_angle("19h50m47s", hours=True) == pytest.approx(297.6958, abs=1e-3)
    assert ps.parse_angle("-08 52 06") == pytest.approx(-8.8683, abs=1e-3)
    assert ps.parse_angle("297,69", hours=True) == pytest.approx(297.69)  # un número > 24 ya son grados
    assert ps.parse_angle("abc") is None


@pytest.mark.parametrize("star,scale,rot,mirrored", [("Altair", 1.242, 32.0, False), ("Vega", 1.872, 95.0, True)])
def test_scale_from_synthetic_focused_video(tmp_path, star, scale, rot, mirrored):
    """Un video MPEG-4 de un campo real con escala, rotación y espejo conocidos: la escala sale al 0,2 %."""
    row = ps.find_named(star)
    ra0, dec0 = ps.target_at(row, 2026.8)
    frames = star_field(ra0, dec0, scale, rot, mirrored, w=1280, h=720, epoch=2026.8, n=30, drift=(0.05, 0.02))
    path = write_video(str(tmp_path / "campo.mp4"), frames)
    imgs, counts, fps = ps.read_blocks(path, seconds=1.0, n_blocks=6)
    assert sum(counts) == 30 and fps == pytest.approx(30)
    res = ps.measure_scale(imgs, ra0, dec0, scale_guess=scale * 0.7, epoch=2026.8, counts=counts)
    assert res.ok, res.message
    assert res.scale == pytest.approx(scale, rel=0.002)
    assert res.mirrored == mirrored
    assert res.n_matched >= 6 and res.n_blocks == 6 and res.scale_err < 0.003 * scale
    assert res.focal_mm(12.24) == pytest.approx(206.265 * 12.24 / scale, rel=0.003)


def test_sparse_field_explains_what_to_do(tmp_path):
    row = ps.find_named("Fomalhaut")
    ra0, dec0 = ps.target_at(row, 2026.8)
    frames = star_field(ra0, dec0, 1.179, 20.0, False, w=640, h=360, epoch=2026.8, n=5, zero_mag=11.0)
    res = ps.measure_scale(frames, ra0, dec0, scale_guess=1.2, epoch=2026.8)
    assert not res.ok and "Vía Láctea" in res.message


@pytest.mark.skipif(not os.path.isdir(T3), reason="imágenes de la cúpula del Taller 3 no disponibles")
def test_scale_of_the_dome_images_matches_the_astrometry_of_the_workshop():
    """Las imágenes del OAN (CGE Pro 1100 con reductor, ST-2000XM 2×2): la astrometría del taller dio 1,6945″/px."""
    row = ps.find_named("Altair")
    ra0, dec0 = ps.target_at(row, 2026.79)
    for f in ("clear7.fit", "clear9nad.fit", "defV7s.fit"):
        imgs, counts, _ = ps.read_blocks(os.path.join(T3, f))
        res = ps.measure_scale(imgs, ra0, dec0, scale_guess=1.09, epoch=2026.79, counts=counts)
        assert res.ok and res.scale == pytest.approx(1.6945, abs=0.0015)
        assert res.n_matched >= 10 and res.rms_arcsec < 0.5 and res.mirrored
        assert res.rotation_deg == pytest.approx(80.2, abs=0.5)
        assert res.focal_mm(14.8) == pytest.approx(1801, abs=3)


def test_dialog_measures_and_returns_the_scale(app, tmp_path):
    import time

    from PySide6.QtWidgets import QApplication

    from turbulens.core import imageio
    from turbulens.gui.platescale_dialog import PlateScaleDialog

    row = ps.find_named("Altair")
    ra0, dec0 = ps.target_at(row, 2026.8)
    img = star_field(ra0, dec0, 1.5, 60.0, True, w=900, h=600, epoch=2026.8, n=1, saturate=60000, sky=300,
                     noise=8, zero_mag=15.0)[0]
    path = str(tmp_path / "campo.fits")
    imageio.write_fits(path, img.astype(np.float32))
    d = PlateScaleDialog(None, 1.0, 14.8, 2800)
    d.path.setText(path)
    d.date.setDate(d.date.date().fromString("2026-10-20", "yyyy-MM-dd"))
    d.start()
    t0 = time.time()
    while d.thread is not None and time.time() - t0 < 60:
        QApplication.processEvents()
        time.sleep(0.02)
    QApplication.processEvents()
    assert d.result_scale is not None and d.use_b.isEnabled()
    assert d.result_scale.scale == pytest.approx(1.5, rel=0.003)
    assert "1,5" in d.res_big.text() or "1.5" in d.res_big.text()
    d.close()
