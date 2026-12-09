# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Videos y cuadros sintéticos de un DIMM con valores conocidos (para pruebas)."""

from __future__ import annotations

import numpy as np


def render_pair(h, w, p1, p2, sigma_psf=1.3, peak=200.0, bg=4.0, noise=1.0, rng=None, ring=0.0):
    """Imagen con dos spots en ``p1`` y ``p2`` (x, y): gaussianos o, con ``ring`` > 0, anillos de ese radio
    (estrella desenfocada)."""
    rng = rng or np.random.default_rng(0)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    img = bg + noise * rng.standard_normal((h, w))
    for (x, y), amp in ((p1, peak), (p2, peak * 0.85)):
        rr = np.sqrt((xx - x) ** 2 + (yy - y) ** 2)
        if ring:
            img += amp * np.exp(-((rr - ring) ** 2) / (2 * sigma_psf ** 2))
        else:
            img += amp * np.exp(-(rr ** 2) / (2 * sigma_psf ** 2))
    return np.clip(img, 0, 255)


def dimm_track(n, sep=13.0, angle_deg=114.0, sigma_l=0.7, sigma_t=0.65, start=(300.0, 200.0), drift=(-0.8, -1.0), seed=1):
    """Posiciones (x1, y1, x2, y2) de los dos spots con temblor diferencial conocido."""
    rng = np.random.default_rng(seed)
    a = np.radians(angle_deg)
    u = np.array([np.cos(a), np.sin(a)])
    v = np.array([-u[1], u[0]])
    lon = sep + sigma_l * rng.standard_normal(n)
    tra = sigma_t * rng.standard_normal(n)
    common = 0.8 * rng.standard_normal((n, 2))  # vibración del telescopio (se cancela)
    centers = np.array(start)[None, :] + np.outer(np.arange(n), drift) / 10 + common
    d = lon[:, None] * u[None, :] + tra[:, None] * v[None, :]
    p1 = centers - d / 2
    p2 = centers + d / 2
    return p1, p2


def make_video(path: str, n=600, fps=60, w=640, h=400, codec="ffv1", ring=0.0, sigma_psf=1.3, **kw):
    """Escribe un video sintético con PyAV y devuelve las posiciones verdaderas."""
    import av

    p1, p2 = dimm_track(n, **kw)
    rng = np.random.default_rng(3)
    with av.open(path, "w") as out:
        st = out.add_stream(codec, rate=fps)
        st.width, st.height = w, h
        st.pix_fmt = "gray" if codec == "ffv1" else "yuv420p"
        if codec != "ffv1":
            st.options = {"qscale": "2"}
        for i in range(n):
            img = render_pair(h, w, p1[i], p2[i], rng=rng, ring=ring, sigma_psf=sigma_psf).astype(np.uint8)
            if codec == "ffv1":
                fr = av.VideoFrame.from_ndarray(img, format="gray")
            else:
                fr = av.VideoFrame.from_ndarray(np.stack([img] * 3, axis=-1), format="rgb24")
            for pkt in st.encode(fr):
                out.mux(pkt)
        for pkt in st.encode():
            out.mux(pkt)
    return p1, p2


def star_field(ra0, dec0, scale, rot_deg=30.0, mirrored=False, w=640, h=480, epoch=2026.5, fwhm_px=2.4,
               zero_mag=12.6, sky=12.0, noise=2.0, jitter=0.25, drift=(0.0, 0.0), n=1, seed=3, saturate=255.0):
    """Cuadros de un campo de estrellas real (catálogo de TurbuLENS) con escala, rotación y espejo conocidos.

    La estrella (ra0, dec0) queda en el centro. Una estrella de magnitud ``zero_mag`` tiene un pico de unas 10
    unidades sobre el fondo; las más brillantes se saturan en ``saturate``. Devuelve una lista de cuadros float.
    """
    from turbulens.core import platescale as ps

    rng = np.random.default_rng(seed)
    radius = np.hypot(w, h) * scale / 3600.0
    idx = ps.cone(ra0, dec0, radius)
    ra, dec, mag = ps.catalog_at(idx, epoch)
    xi, eta = ps.gnomonic(ra, dec, ra0, dec0)
    th = np.radians(rot_deg)
    par = -1.0 if mirrored else 1.0
    # ξ = s(cos θ·x − sin θ·p·y), η = s(sin θ·x + cos θ·p·y)  →  invertir
    a, b = scale * np.cos(th), scale * np.sin(th)
    M = np.array([[a, -b * par], [b, a * par]])
    pxy = np.linalg.solve(M, np.vstack([xi, eta])).T + [w / 2.0, h / 2.0]
    sig = fwhm_px / 2.3548
    amp = 10.0 * 10 ** (-0.4 * (mag - zero_mag))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    keep = (pxy[:, 0] > -10) & (pxy[:, 0] < w + 10) & (pxy[:, 1] > -10) & (pxy[:, 1] < h + 10) & (amp > 0.5)
    pxy, amp = pxy[keep], amp[keep]
    frames = []
    for k in range(n):
        off = np.array(drift) * k + jitter * rng.standard_normal(2)
        img = sky + noise * rng.standard_normal((h, w))
        for (x, y), A in zip(pxy + off, amp):
            x0, x1 = int(max(0, x - 6 * sig - 3)), int(min(w, x + 6 * sig + 4))
            y0, y1 = int(max(0, y - 6 * sig - 3)), int(min(h, y + 6 * sig + 4))
            if x1 <= x0 or y1 <= y0:
                continue
            img[y0:y1, x0:x1] += A * np.exp(-((xx[y0:y1, x0:x1] - x) ** 2 + (yy[y0:y1, x0:x1] - y) ** 2) / (2 * sig * sig))
        frames.append(np.clip(img, 0, saturate))
    return frames


def write_video(path, frames, fps=30, codec="mpeg4"):
    import av

    h, w = frames[0].shape
    with av.open(path, "w") as o:
        st = o.add_stream(codec, rate=fps)
        st.width, st.height, st.pix_fmt = w, h, "yuv420p"
        if codec == "mpeg4":
            st.bit_rate = 8_000_000
        for f in frames:
            g = np.clip(f, 0, 255).astype("uint8")
            for p in st.encode(av.VideoFrame.from_ndarray(np.stack([g] * 3, -1), format="rgb24")):
                o.mux(p)
        for p in st.encode():
            o.mux(p)
    return path
