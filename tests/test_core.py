# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Pruebas del motor de análisis (no requieren interfaz gráfica)."""

import json
import math
import os

import numpy as np
import pytest

from turbulens.core import dimm, export, fits, pipeline, stats
from turbulens.core.detect import config_for_radius, detect_pairs, estimate_spot_size
from turbulens.core.history import History

from synthetic import dimm_track, make_video, render_pair


def test_detect_subpixel_accuracy():
    rng = np.random.default_rng(5)
    n = 200
    p1 = np.c_[30 + rng.uniform(-2, 2, n), 28 + rng.uniform(-2, 2, n)]
    p2 = p1 + np.c_[rng.uniform(5, 8, n), rng.uniform(9, 11, n)]
    stack = np.stack([render_pair(64, 64, p1[i], p2[i], rng=rng) for i in range(n)])
    d = detect_pairs(stack, config_for_radius(estimate_spot_size(stack)))
    assert d["valid"].all()
    got1 = np.c_[d["x1"], d["y1"]]
    got2 = np.c_[d["x2"], d["y2"]]
    # El orden de los spots puede variar: emparejar por cercanía.
    swap = np.linalg.norm(got1 - p1, axis=1) > np.linalg.norm(got1 - p2, axis=1)
    g1 = np.where(swap[:, None], got2, got1)
    g2 = np.where(swap[:, None], got1, got2)
    err = np.concatenate([np.linalg.norm(g1 - p1, axis=1), np.linalg.norm(g2 - p2, axis=1)])
    assert np.median(err) < 0.06
    assert err.max() < 0.3


def test_single_spot_is_rejected():
    img = render_pair(64, 64, (32, 32), (32.0, 32.0), peak=200)
    d = detect_pairs(img[None])
    assert not d["valid"][0]


def test_tokovinin_coefficients():
    kl, kt = dimm.k_coefficients(14 / 2.5)
    assert kl == pytest.approx(0.2549, abs=2e-3)
    assert kt == pytest.approx(0.2006, abs=2e-3)


def test_seeing_reference_value():
    # σ = 0,72 px con 1″/px, D = 2,5 cm, B = 14 cm, λ = 550 nm  →  ε ≈ 1,11″ (cálculo de referencia del proyecto)
    kl, _ = dimm.k_coefficients(14 / 2.5)
    r0 = dimm.r0_from_variance((0.72 / dimm.ARCSEC_PER_RAD) ** 2, kl, 550e-9, 0.025)
    eps = dimm.seeing_from_r0(r0, 550e-9)
    assert eps == pytest.approx(1.11, abs=0.02)
    assert r0 * 100 == pytest.approx(10.0, abs=0.3)


def test_analyze_recovers_sigma_and_cancels_common_motion():
    n = 6000
    p1, p2 = dimm_track(n, sigma_l=0.7, sigma_t=0.5)
    meas = np.zeros(n, dtype=pipeline.MEAS_DTYPE)
    meas["x1"], meas["y1"] = p1[:, 0], p1[:, 1]
    meas["x2"], meas["y2"] = p2[:, 0], p2[:, 1]
    meas["valid"] = True
    # Intercambiar spots en la mitad de los cuadros no debe afectar
    sw = np.arange(n) % 2 == 0
    for a, b in (("x1", "x2"), ("y1", "y2")):
        t = meas[a][sw].copy()
        meas[a][sw] = meas[b][sw]
        meas[b][sw] = t
    r = dimm.analyze(meas, dimm.DimmParams(scale_arcsec_px=1.0))
    assert r.sigma_l_px == pytest.approx(0.7, rel=0.05)
    assert r.sigma_t_px == pytest.approx(0.5, rel=0.05)
    assert r.mean_sep_px == pytest.approx(13.0, abs=0.05)
    assert math.isfinite(r.eps) and r.eps > 0


def test_outliers_are_clipped():
    rng = np.random.default_rng(2)
    x = np.concatenate([rng.normal(13, 0.7, 5000), rng.uniform(0, 1, 60)])
    keep = stats.sigma_clip_mask(x, 5)
    assert (~keep).sum() >= 60
    assert np.std(x[keep]) == pytest.approx(0.7, rel=0.05)


def test_running_std_and_summary():
    t = np.arange(600) / 60
    x = np.r_[np.ones(300), np.ones(300) * 2] + np.tile([0.1, -0.1], 300)
    mids, sd, cnt = stats.running_std(t, x, 1.0)
    assert len(mids) == 10 and np.allclose(cnt, 60)
    s = stats.summarize([1, 2, 3, 4, 100])
    assert s.median == 3 and s.n == 5


def test_fits_cube_and_table(tmp_path):
    p = tmp_path / "cubo.fits"
    w = fits.FitsCubeWriter(str(p), 5, 8, 6, np.uint16)
    for i in range(3):
        w.write(np.full((8, 6), 1000 + i, np.uint16))
    w.close()
    raw = p.read_bytes()
    assert len(raw) % 2880 == 0
    hdr = raw[:2880].decode("ascii")
    assert "NAXIS3  =                    3" in hdr
    assert hdr.startswith("SIMPLE  =                    T")
    data = np.frombuffer(raw[2880:2880 + 8 * 6 * 2], dtype=">i2").astype(int) + 32768
    assert (data == 1000).all()
    t = tmp_path / "tabla.fits"
    fits.write_table(str(t), {"a": np.arange(4.0), "b": np.array([1, 2, 3, 4]), "c": np.array([True, False, True, True])})
    raw = t.read_bytes()
    assert len(raw) % 2880 == 0
    assert "BINTABLE" in raw[2880:5760].decode("ascii")


@pytest.mark.parametrize("fmt", ["PNG", "TIFF", "JPG", "NPY", "FITS"])
def test_pipeline_on_synthetic_video(tmp_path, fmt):
    pytest.importorskip("av")
    vid = tmp_path / "sintetico.mkv"
    n = 240
    p1, p2 = make_video(str(vid), n=n, sigma_l=0.7, sigma_t=0.6)
    from turbulens.core.video import VideoReader

    r = VideoReader(str(vid))
    assert r.info.n_frames == n
    roi = pipeline.fit_roi(r.frame_at(0))
    opts = pipeline.ProcessOptions(roi=roi, start=0, stop=n - 1, out_dir=str(tmp_path / "out"), fmt=fmt, every_n=2)
    res = pipeline.run(r, opts)
    assert res.meas.size == n
    assert res.meas["valid"].all(), "la estrella debe seguirse en todos los cuadros pese a la deriva"
    assert res.n_saved == n // 2
    d = dimm.analyze(res.meas, dimm.DimmParams(scale_arcsec_px=1.0))
    assert d.sigma_l_px == pytest.approx(0.7, rel=0.15)
    assert d.mean_sep_px == pytest.approx(13.0, abs=0.1)
    files = os.listdir(tmp_path / "out")
    if fmt in ("NPY", "FITS"):
        assert len(files) == 1
        if fmt == "NPY":
            cube = np.load(tmp_path / "out" / files[0])
            assert cube.shape == (n // 2, roi[3], roi[2])
    else:
        assert len(files) == n // 2
    pipeline.write_outputs(res, d, dimm.DimmParams(scale_arcsec_px=1.0))
    assert (tmp_path / "out" / "mediciones.csv").exists()
    summ = json.loads((tmp_path / "out" / "resumen.json").read_text(encoding="utf-8"))
    assert summ["n_frames"] == n


def test_exports_and_history(tmp_path):
    n = 500
    p1, p2 = dimm_track(n)
    meas = np.zeros(n, dtype=pipeline.MEAS_DTYPE)
    meas["frame"] = np.arange(n)
    meas["t"] = np.arange(n) / 60
    meas["x1"], meas["y1"] = p1[:, 0], p1[:, 1]
    meas["x2"], meas["y2"] = p2[:, 0], p2[:, 1]
    meas["valid"] = True
    prm = dimm.DimmParams(scale_arcsec_px=1.0, altitude_deg=60)
    d = dimm.analyze(meas, prm)
    opts = pipeline.ProcessOptions(roi=(0, 0, 64, 64), start=0, stop=n - 1)
    res = pipeline.ProcessResult(meas=meas, options=opts, video={"name": "x.mov", "fps": 60}, n_saved=0, elapsed_s=1,
                                 cancelled=False, out_dir="", detect_cfg={})
    rec = export.summary_record(res, d, prm)
    out = export.export_analysis(rec, meas, d, ["csv", "xlsx", "json", "npz", "fits"], str(tmp_path), "prueba")
    assert len(out) == 6 and all(os.path.getsize(p) > 0 for p in out)
    from openpyxl import load_workbook

    wb = load_workbook(tmp_path / "prueba.xlsx")
    assert set(wb.sheetnames) == {"Resumen", "Cuadros"}
    assert wb["Cuadros"].max_row == n + 1

    h = History("analisis", root=str(tmp_path / "datos"))
    he = History("educativo", root=str(tmp_path / "datos"))
    rid = h.add({"label": "noche 1", "eps": d.eps, "std_sep_px": d.std_sep_px, "roi": [0, 0, 64, 64]}, meas=meas, arrays=d.arrays)
    assert [r["id"] for r in he.list()] == [rid]  # historial compartido entre los dos modos
    assert he.list()[0]["modo"] == "analisis"
    assert h.list()[0]["label"] == "noche 1"
    assert h.load_arrays(rid)["mediciones"].size == n
    files = export.export_history_table(h.list(), ["csv", "xlsx", "json", "npz", "fits"], str(tmp_path / "hist"))
    assert len(files) == 5
    h.delete(rid)
    assert h.list() == []


def test_history_migrates_old_per_mode_databases(tmp_path):
    """Las bases de versiones anteriores (una por modo) se copian una sola vez al historial compartido."""
    import sqlite3

    from turbulens.core.history import FIELDS

    root = tmp_path / "datos"
    root.mkdir()
    old_fields = [(n, t) for n, t in FIELDS if n != "modo"]
    for mode, lab in (("analisis", "ciencia"), ("educativo", "clase")):
        con = sqlite3.connect(root / f"{mode}.sqlite")
        cols = ", ".join(f"{n} {t}" for n, t in old_fields)
        con.execute(f"CREATE TABLE analyses (id INTEGER PRIMARY KEY AUTOINCREMENT, {cols})")
        con.execute("INSERT INTO analyses (label, eps) VALUES (?, ?)", (lab, 1.2))
        con.commit()
        con.close()
    h = History("analisis", root=str(root))
    rows = {r["label"]: r["modo"] for r in h.list()}
    assert rows == {"ciencia": "analisis", "clase": "educativo"}
    h.close()
    assert len(History("educativo", root=str(root)).list()) == 2  # no se copian dos veces


@pytest.mark.parametrize("ring,sep", [(0.0, 13.0), (12.0, 43.0), (18.0, 60.0)])
def test_large_and_ring_shaped_spots(ring, sep):
    """Spots grandes o desenfocados en forma de anillo: la separación medida es la real."""
    rng = np.random.default_rng(7)
    size = int(sep + 4 * max(ring, 3) + 40)
    errs = []
    for _ in range(12):
        c = np.array([size / 2, size / 2]) + rng.uniform(-2, 2, 2)
        u = np.array([math.cos(0.4), math.sin(0.4)]) * sep / 2
        p1, p2 = c - u, c + u
        img = render_pair(size, size, p1, p2, sigma_psf=2.0 if ring else 1.3, rng=rng, ring=ring)
        d = detect_pairs(img[None])
        assert d["valid"][0]
        errs.append(math.hypot(d["x1"][0] - d["x2"][0], d["y1"][0] - d["y2"][0]) - sep)
    assert abs(np.mean(errs)) < 0.15
    # Una sola estrella en anillo no se parte en dos spots falsos
    img = render_pair(size, size, p1, p1, sigma_psf=2.0, rng=rng, ring=ring or 6.0)
    assert not detect_pairs(img[None])["valid"][0]


@pytest.mark.parametrize("roi", [(20, 20, 48, 48), (0, 0, 16, 16)])
def test_finds_star_from_far_or_tiny_region(tmp_path, roi):
    """La región puede empezar lejos de la estrella o ser diminuta: se ubica y se ajusta al comenzar."""
    path = str(tmp_path / "v.mkv")
    p1, p2 = make_video(path, n=160, w=480, h=320, start=(300.0, 200.0), drift=(-3.0, -2.0))
    from turbulens.core.video import VideoReader

    with VideoReader(path) as r:
        res = pipeline.run(r, pipeline.ProcessOptions(roi=roi, start=0, stop=159, save_images=False))
    v = res.meas["valid"]
    assert v.mean() > 0.95
    assert res.options.roi[2] >= 24
    sep = np.hypot(res.meas["x1"][v] - res.meas["x2"][v], res.meas["y1"][v] - res.meas["y2"][v])
    assert abs(np.median(sep) - 13.0) < 0.3


def test_report_pdf_explains_correlation(tmp_path):
    """El informe PDF trae la sección que explica r (bug #4) con los valores del análisis."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from synthetic import make_video  # noqa: F401
    from turbulens import reports
    from turbulens.core.dimm import DimmParams, analyze

    rng = np.random.default_rng(3)
    n = 600
    meas = np.zeros(n, dtype=[("t", "f8"), ("x1", "f8"), ("y1", "f8"), ("x2", "f8"), ("y2", "f8"), ("valid", "?")])
    meas["t"] = np.arange(n) / 30
    common = rng.normal(0, 1.0, (n, 2))
    meas["x1"] = 100 + common[:, 0] + rng.normal(0, 0.5, n)
    meas["y1"] = 100 + common[:, 1] + rng.normal(0, 0.5, n)
    meas["x2"] = 140 + common[:, 0] + rng.normal(0, 0.5, n)
    meas["y2"] = 100 + common[:, 1] + rng.normal(0, 0.5, n)
    meas["valid"] = True
    p = DimmParams(D_cm=4.2, B_cm=14.4, scale_arcsec_px=1.0)
    d = analyze(meas, p)
    assert abs(d.corr_lt) < 0.2 and d.corr_spots_l > 0.5
    rec = dict(d.summary_dict())
    rec.update(p.to_dict())
    title, text = reports.correlation_explanation(rec)
    assert "r" in title and "Pearson" in text and "Diagnóstico" in text
    out = reports.export_analysis_charts(reports.analysis_charts(d, meas["t"], 30), ["pdf"], str(tmp_path), "x", rec)
    assert os.path.getsize(out[0]) > 5000


def test_star_fit_recovers_sigma_and_fwhm():
    from turbulens.core.starfit import FWHM_FACTOR, fit_star

    rng = np.random.default_rng(5)
    yy, xx = np.mgrid[0:41, 0:41]
    img = 100 + 900 * np.exp(-((xx - 20.4) ** 2 / (2 * 2.5 ** 2) + (yy - 19.6) ** 2 / (2 * 3.0 ** 2)))
    img += rng.normal(0, 4, img.shape)
    f = fit_star(img, 10, 20, mask=(xx - 20) ** 2 + (yy - 20) ** 2 <= 19 ** 2)
    assert f.ok
    assert f.x0 == pytest.approx(30.4, abs=0.05) and f.y0 == pytest.approx(39.6, abs=0.05)
    assert f.sx == pytest.approx(2.5, rel=0.03) and f.sy == pytest.approx(3.0, rel=0.03)
    assert f.fwhm == pytest.approx(FWHM_FACTOR * (2.5 * 3.0) ** 0.5, rel=0.03)
    assert not fit_star(np.zeros((2, 2))).ok


def test_charts_are_empty_without_detections():
    from turbulens import reports
    from turbulens.core.dimm import DimmParams, analyze

    meas = np.zeros(50, dtype=[("t", "f8"), ("x1", "f8"), ("y1", "f8"), ("x2", "f8"), ("y2", "f8"), ("valid", "?")])
    meas["t"] = np.arange(50) / 30
    d = analyze(meas, DimmParams(D_cm=4.2, B_cm=14.4, lambda_nm=550, scale_arcsec_px=1.0))
    specs = reports.analysis_charts(d, meas["t"])
    assert len(specs) == 3 and all(s.empty and not s.series for s in specs)


def test_exposure_correction_raises_seeing_only_for_fast_motion():
    """ε₀ = ε₁^1,75·ε₂^−0,75: con movimiento independiente entre cuadros sube; con movimiento lento casi no cambia."""
    from turbulens.core import dimm

    rng = np.random.default_rng(7)
    n = 2000

    def meas_from(lon, tra):
        m = np.zeros(n, dtype=[("frame", "i4"), ("t", "f8"), ("x1", "f8"), ("y1", "f8"), ("x2", "f8"), ("y2", "f8"),
                               ("valid", "?")])
        m["frame"] = np.arange(n)
        m["t"] = np.arange(n) / 30
        m["x1"], m["y1"] = 100.0, 100.0
        m["x2"], m["y2"] = 160.0 + lon, 100.0 + tra
        m["valid"] = True
        return m

    p = dimm.DimmParams(D_cm=4.2, B_cm=14.4, scale_arcsec_px=1.179)
    white = dimm.analyze(meas_from(rng.normal(0, 0.7, n), rng.normal(0, 0.7, n)), p)
    assert abs(white.corr_lag1) < 0.1
    assert white.eps_exp > 1.25 * white.eps
    k = np.ones(25) / 25  # movimiento suave: cuadros seguidos casi iguales
    slow = dimm.analyze(meas_from(np.convolve(rng.normal(0, 3.5, n), k, "same"),
                                  np.convolve(rng.normal(0, 3.5, n), k, "same")), p)
    assert slow.corr_lag1 > 0.9
    assert slow.eps_exp == pytest.approx(slow.eps, rel=0.05)
    # Valor principal: por defecto el medido; «auto» toma el corregido solo si la exposición es larga
    assert white.exposure_long and white.main_kind == "medido" and white.eps_main == white.eps
    assert not slow.exposure_long
    auto = dimm.DimmParams(D_cm=4.2, B_cm=14.4, scale_arcsec_px=1.179, main_value="auto")
    assert dimm.apply_main_value(white, auto).eps_main == white.eps_exp and white.main_kind == "corregido"
    assert dimm.apply_main_value(slow, auto).eps_main == slow.eps
    auto.exposure_ms = 33.3  # con el dato, una exposición de 1/30 s también cuenta como larga
    assert dimm.apply_main_value(slow, auto).main_kind == "corregido"
    rec = export.summary_record(type("R", (), {"video": {}, "options": pipeline.ProcessOptions(roi=(0, 0, 8, 8), start=0, stop=10),
                                               "notes": []})(), slow, auto)
    assert rec["main_kind"] == "corregido" and rec["exposure_ms"] == 33.3



def test_star_models_pixel_integration_and_measure_all():
    """Integrar sobre el píxel quita el 4 % de más en estrellas de 2 px; Moffat recupera su FWHM; medir todas."""
    from turbulens.core.starfit import fit_star, measure_all

    def star(x0, y0, fw, A=1000.0, n=31):
        o = (np.arange(10) + 0.5) / 10 - 0.5
        yy, xx = np.mgrid[0:n, 0:n]
        s = fw / 2.3548
        out = np.zeros((n, n))
        for dx in o:
            for dy in o:
                out += A * np.exp(-((xx + dx - x0) ** 2 + (yy + dy - y0) ** 2) / (2 * s * s))
        return out / 100 + 50

    img = star(15.3, 14.8, 2.2)
    assert fit_star(img).fwhm > 2.25  # evaluada en el centro del píxel sale más ancha
    assert fit_star(img, oversample=3).fwhm == pytest.approx(2.2, rel=0.01)
    assert fit_star(img, model="gauss_rot", oversample=3).fwhm == pytest.approx(2.2, rel=0.01)
    rng = np.random.default_rng(0)
    big = rng.normal(100, 3, (160, 220))
    for x, y in ((30, 40), (100, 40), (200, 30), (40, 125)):
        big[y - 15:y + 16, x - 15:x + 16] += star(15, 15, 2.6, 800) - 50
    big[100 - 15:100 + 16, 150 - 15:150 + 16] += star(15, 15, 2.6, 90000) - 50
    big = np.minimum(big, 30000)
    t = measure_all(big)  # sin nivel: la saturada se reconoce por su pico plano
    assert len(t.fits) == 4 and t.rejected["saturada"] >= 1
    assert float(np.mean(t.fwhm)) == pytest.approx(2.6, rel=0.03)


def test_seeing_uncertainty_matches_repeated_measurements():
    """La incertidumbre estadística del seeing coincide con la dispersión de muchas mediciones simuladas."""
    from turbulens.core import dimm

    rng = np.random.default_rng(7)
    n = 1200
    m = np.zeros(n, dtype=[("frame", "i4"), ("t", "f8"), ("x1", "f8"), ("y1", "f8"), ("x2", "f8"), ("y2", "f8"),
                           ("valid", "?")])
    m["frame"] = np.arange(n)
    m["t"] = np.arange(n) / 60
    m["valid"] = True
    vals, errs = [], []
    for _ in range(120):
        m["x1"], m["y1"] = rng.normal(0, 0.5, n), rng.normal(0, 0.5, n)
        m["x2"], m["y2"] = 20 + rng.normal(0, 0.5, n), rng.normal(0, 0.5, n)
        r = dimm.analyze(m, dimm.DimmParams(scale_arcsec_px=1.0))
        vals.append(r.eps)
        errs.append(r.eps_err)
    assert np.mean(errs) == pytest.approx(np.std(vals), rel=0.2)
    # Cuadros seguidos parecidos (r₁ alto) cuentan como menos datos independientes: más incertidumbre
    assert dimm.seeing_rel_error(1000, 0.8) > 1.5 * dimm.seeing_rel_error(1000, 0.0)
    assert math.isnan(dimm.seeing_rel_error(2))


def test_pipeline_live_view_and_notes_in_any_language(tmp_path):
    pytest.importorskip("av")
    from turbulens.core import pipeline
    from turbulens.core.video import VideoReader

    vid = tmp_path / "v.mkv"
    make_video(str(vid), n=160, w=480, h=320)
    r = VideoReader(str(vid))
    got = []
    pipeline.LIVE_EVERY_S, old = 0.0, pipeline.LIVE_EVERY_S
    try:
        res = pipeline.run(r, pipeline.ProcessOptions(roi=(0, 0, 64, 64), start=0, stop=159, save_images=False),
                           live=got.append)
    finally:
        pipeline.LIVE_EVERY_S = old
        r.close()
    assert got, "la vista en vivo no recibió nada"
    rows = np.concatenate([g["rows"] for g in got])
    assert rows.size == res.meas.size and np.array_equal(rows["frame"], res.meas["frame"])
    side = res.options.roi[2]
    assert got[-1]["crop"].shape == (side, side) and len(got[-1]["spots"]) == 5
    # Las notas son plantillas: salen en español sin traducir y en el idioma elegido con ``tr``
    assert res.notes and all(isinstance(n, tuple) for n in res.notes)
    es = [pipeline.note_text(n) for n in res.notes]
    assert any("× " in t and "px" in t for t in es)
    from turbulens import i18n

    try:
        i18n.load("en")
        en = [pipeline.note_text(n, i18n.tr) for n in res.notes]
    finally:
        i18n.load("es")
    assert en != es and all("{}" not in t for t in en)
    assert pipeline.note_text("texto de una versión anterior") == "texto de una versión anterior"


def test_first_look_finds_pair_saturation_and_nothing():
    from turbulens.core import pipeline

    yy, xx = np.mgrid[0:300, 0:400]
    rng = np.random.default_rng(0)
    img = 10 + rng.normal(0, 2, yy.shape)
    for x, y in ((200, 150), (212, 145)):
        img += 120 * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.5 ** 2))
    ok = pipeline.first_look(np.clip(img, 0, 255).astype(np.uint8), 8)
    assert ok["found"] and not ok["saturated"] and ok["sep"] == pytest.approx(13, abs=1) and ok["snr"] > 20
    sat = img.copy()
    sat[sat > 90] = 255
    assert pipeline.first_look(np.clip(sat, 0, 255).astype(np.uint8), 8)["saturated"]
    assert not pipeline.first_look(np.clip(10 + rng.normal(0, 2, yy.shape), 0, 255).astype(np.uint8), 8)["found"]


def test_measure_all_ignores_hot_pixels_and_the_halo_of_a_bright_star():
    """Con datos como los del Taller 3: una estrella muy brillante con halo, estrellas débiles y píxeles calientes."""
    from turbulens.core import starfit

    rng = np.random.default_rng(5)
    h, w = 300, 400
    yy, xx = np.mgrid[0:h, 0:w]
    img = 1000 + rng.normal(0, 8, (h, w))
    img += 3000 * np.exp(-((xx - 200) ** 2 + (yy - 150) ** 2) / (2 * 45.0 ** 2))  # halo de la estrella brillante
    img += 60000 * np.exp(-((xx - 200) ** 2 + (yy - 150) ** 2) / (2 * 1.2 ** 2))
    img += rng.normal(0, 1, (h, w)) * np.sqrt(np.maximum(img - 1000, 0))  # el halo también tiene ruido
    stars = [(40 + 47 * (i % 8), 30 + 60 * (i // 8)) for i in range(32)]
    stars = [(x, y) for x, y in stars if np.hypot(x - 200, y - 150) > 25]
    for x, y in stars:
        img += 900 * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 0.9 ** 2))
    hot = rng.integers(10, [w - 10, h - 10], size=(150, 2))
    img[hot[:, 1], hot[:, 0]] += 3000
    t = starfit.measure_all(img, model="gauss", oversample=3)
    assert t.n_hot >= 100  # los píxeles calientes se reconocen como sueltos
    assert t.n_found < 2 * len(stars)  # el ruido del halo no se toma por estrellas
    assert len(t.fits) >= 0.7 * len(stars)
    assert np.median(t.fwhm) == pytest.approx(2.355 * 0.9, rel=0.15)
