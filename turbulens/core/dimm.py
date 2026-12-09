# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Del movimiento diferencial de la imagen al seeing.

Modelo de Tokovinin (2002, PASP 114, 1156; arXiv:astro-ph/0111022) para el
centroide (inclinación G) de dos subaperturas de diámetro ``D`` separadas ``B``::

    σ²_l = K_l · λ² · r0^(-5/3) · D^(-1/3)      (dirección de la línea de base)
    σ²_t = K_t · λ² · r0^(-5/3) · D^(-1/3)      (dirección perpendicular)

    K_l = 0.364 · (1 − 0.532 b^(-1/3) − 0.024 b^(-7/3))
    K_t = 0.364 · (1 − 0.798 b^(-1/3) + 0.018 b^(-7/3)),   b = B / D

    seeing ε = 0.98 · λ / r0   (FWHM, en radianes)

Las varianzas se miden en píxeles² y se convierten a radianes² con la escala
de placa. Si se conoce la altura de la estrella, el seeing se lleva al cenit
con ε_cenit = ε · (cos z)^(3/5).

Corrección por el tiempo de exposición (Tokovinin 2002, sección 5): cada cuadro
de un video integra la luz durante una fracción de segundo, y en ese tiempo el
viento promedia parte del movimiento, así que el seeing medido sale menor que el
real. Con el seeing de cuadros sueltos (ε₁, exposición τ) y el de parejas de
cuadros consecutivos promediadas (ε₂, exposición 2τ) se extrapola a exposición
cero con la exponencial modificada::

    ε₀ = ε₁^1,75 · ε₂^(−0,75)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Optional

import numpy as np

from . import stats

ARCSEC_PER_RAD = 206264.80624709636
# Exposición de cada cuadro a partir de la cual el viento promedia parte del movimiento (un DIMM profesional usa
# 5–10 ms). Sin el dato, se avisa si la corrección de Tokovinin sube el seeing más de EXP_BIAS_WARN_PCT.
LONG_EXPOSURE_MS = 10.0
EXP_BIAS_WARN_PCT = 5.0
MAIN_VALUES = ("medido", "corregido", "auto")  # qué seeing es el principal


def k_coefficients(b: float) -> tuple[float, float]:
    kl = 0.364 * (1 - 0.532 * b ** (-1 / 3) - 0.024 * b ** (-7 / 3))
    kt = 0.364 * (1 - 0.798 * b ** (-1 / 3) + 0.018 * b ** (-7 / 3))
    return kl, kt


def r0_from_variance(var_rad2: float, K: float, lam_m: float, D_m: float) -> float:
    if not (var_rad2 > 0 and K > 0 and lam_m > 0 and D_m > 0):
        return float("nan")
    return (K * lam_m ** 2 * D_m ** (-1 / 3) / var_rad2) ** (3 / 5)


def seeing_from_r0(r0_m: float, lam_m: float) -> float:
    if not (r0_m > 0):
        return float("nan")
    return 0.98 * lam_m / r0_m * ARCSEC_PER_RAD


@dataclass
class DimmParams:
    D_cm: float = 2.5            # diámetro de cada orificio
    B_cm: float = 14.0           # separación entre centros de los orificios
    lambda_nm: float = 550.0     # longitud de onda efectiva
    scale_arcsec_px: Optional[float] = None  # escala de placa (″/px)
    altitude_deg: Optional[float] = None     # altura de la estrella sobre el horizonte
    exposure_ms: Optional[float] = None      # exposición de cada cuadro (ms), si se conoce
    main_value: str = "medido"               # medido, corregido (por exposición) o auto (el corregido si es larga)

    def valid_geometry(self) -> bool:
        return self.D_cm > 0 and self.B_cm > self.D_cm and self.lambda_nm > 0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class DimmResult:
    n_frames: int
    n_detected: int
    n_used: int
    mean_sep_px: float
    median_sep_px: float
    std_sep_px: float
    sigma_l_px: float
    sigma_t_px: float
    baseline_angle_deg: float
    eps_l: float = float("nan")
    eps_t: float = float("nan")
    eps: float = float("nan")
    r0_cm: float = float("nan")
    eps_zenith: float = float("nan")
    airmass: float = float("nan")
    corr_lt: float = float("nan")
    # Correlación entre el movimiento de los dos spots (sin la deriva lenta), a lo largo y perpendicular a la línea de base
    corr_spots_l: float = float("nan")
    corr_spots_t: float = float("nan")
    # Cociente σt/σl medido y el esperado por la teoría para esta máscara: √(Kt/Kl)
    sigma_ratio: float = float("nan")
    sigma_ratio_expected: float = float("nan")
    # Seeing extrapolado a exposición cero (ε₁^1,75 · ε₂^−0,75) y correlación entre cuadros consecutivos
    eps_exp: float = float("nan")
    eps_exp_l: float = float("nan")
    eps_exp_t: float = float("nan")
    eps_exp_zenith: float = float("nan")
    corr_lag1: float = float("nan")
    # Incertidumbre estadística (1 σ) del seeing: la de estimar una varianza con los cuadros usados, contando que
    # los cuadros seguidos no son del todo independientes. No incluye errores de escala, foco o exposición.
    eps_err: float = float("nan")
    # Exposición: cuánto sube el seeing con la corrección (%) y si la exposición es larga (por el dato o por esa subida)
    exp_bias_pct: float = float("nan")
    exposure_long: bool = False
    # Valor principal (el medido o el corregido por exposición, según DimmParams.main_value)
    eps_main: float = float("nan")
    eps_main_zenith: float = float("nan")
    main_kind: str = "medido"
    # Arreglos por cuadro (no se guardan en la tabla del historial)
    arrays: dict = field(default_factory=dict, repr=False)

    def summary_dict(self) -> dict:
        d = asdict(self)
        d.pop("arrays", None)
        return d


def quality_label(eps: float) -> str:
    if not math.isfinite(eps):
        return "Sin escala de placa"
    if eps <= 1.5:
        return "Excelente"
    if eps <= 3.0:
        return "Aceptable"
    return "Muy turbulento"


def _detrend(t: np.ndarray, x: np.ndarray, window_s: float = 1.0) -> np.ndarray:
    """Quita la deriva lenta (promedio móvil de ``window_s`` segundos)."""
    if x.size < 5:
        return x - np.mean(x)
    dt = np.median(np.diff(t)) if t.size > 1 else 1.0
    k = int(max(3, min(x.size, round(window_s / max(dt, 1e-6)))))
    ker = np.ones(k) / k
    pad = np.pad(x, (k // 2, k - 1 - k // 2), mode="edge")
    return x - np.convolve(pad, ker, mode="valid")


def _spot_correlations(meas, used, sgn, ux, uy) -> tuple[float, float]:
    """Correlación r entre el movimiento del spot A y el del spot B (longitudinal y transversal)."""
    if used.sum() < 10:
        return float("nan"), float("nan")
    flip = sgn < 0  # en esos cuadros los spots venían en el otro orden
    ax = np.where(flip, meas["x2"], meas["x1"])[used].astype(np.float64)
    ay = np.where(flip, meas["y2"], meas["y1"])[used].astype(np.float64)
    bx = np.where(flip, meas["x1"], meas["x2"])[used].astype(np.float64)
    by = np.where(flip, meas["y1"], meas["y2"])[used].astype(np.float64)
    t = meas["t"][used].astype(np.float64)
    al, bl = ax * ux + ay * uy, bx * ux + by * uy
    at, bt = -ax * uy + ay * ux, -bx * uy + by * ux
    rl = stats.pearson_r(_detrend(t, al), _detrend(t, bl))
    rt = stats.pearson_r(_detrend(t, at), _detrend(t, bt))
    return rl, rt


def _pair_sigmas(frames: np.ndarray, lon: np.ndarray, tra: np.ndarray, used: np.ndarray) -> tuple[float, float, int]:
    """σ longitudinal y transversal de parejas de cuadros consecutivos promediadas (exposición doble)."""
    idx = np.flatnonzero(used)
    if idx.size < 20:
        return float("nan"), float("nan"), 0
    f = frames[idx]
    a = idx[:-1][np.diff(f) == 1]  # cuadro i usado y el siguiente también
    a = a[::2] if a.size else a
    keep = []
    last = -2
    for i in a:  # parejas sin cuadros compartidos
        if i > last + 1:
            keep.append(i)
            last = i + 1
    keep = np.asarray(keep, dtype=int)
    if keep.size < 10:
        return float("nan"), float("nan"), int(keep.size)
    nxt = np.searchsorted(idx, keep) + 1
    j = idx[nxt]
    l2 = (lon[keep] + lon[j]) / 2
    t2 = (tra[keep] + tra[j]) / 2
    return float(np.std(l2, ddof=1)), float(np.std(t2, ddof=1)), int(keep.size)


def seeing_rel_error(n: int, r1: float = 0.0) -> float:
    """Error relativo (1 σ) de un seeing calculado con la varianza de ``n`` cuadros.

    La varianza de N datos independientes tiene un error relativo √(2/(N−1)); el seeing va como la varianza
    elevada a 3/5, así que su error relativo es 3/5 de ese. Si los cuadros seguidos están correlacionados (r₁),
    cuentan como N·(1−r₁²)/(1+r₁²) datos independientes.
    """
    if n < 3:
        return float("nan")
    r = min(max(r1, 0.0), 0.95) if math.isfinite(r1) else 0.0
    n_eff = n * (1 - r * r) / (1 + r * r)
    return 0.6 * math.sqrt(2.0 / max(n_eff - 1.0, 1.0))


def _lag1(frames: np.ndarray, x: np.ndarray, used: np.ndarray) -> float:
    idx = np.flatnonzero(used)
    if idx.size < 20:
        return float("nan")
    ok = np.diff(frames[idx]) == 1
    a, b = x[idx[:-1][ok]], x[idx[1:][ok]]
    if a.size < 10:
        return float("nan")
    return stats.pearson_r(a - np.mean(x[idx]), b - np.mean(x[idx]))


def analyze(meas: np.ndarray, params: DimmParams, clip_k: float = 5.0) -> DimmResult:
    """Analiza las mediciones por cuadro (arreglo estructurado de ``pipeline``)."""
    n = int(meas.size)
    det = meas["valid"].astype(bool)
    dx = (meas["x2"] - meas["x1"]).astype(np.float64)
    dy = (meas["y2"] - meas["y1"]).astype(np.float64)
    # Los spots pueden intercambiarse entre cuadros (cambia cuál es el más
    # brillante). Se orienta cada vector según el eje principal de la nube.
    if det.sum() >= 2:
        m = np.array([[np.mean(dx[det] ** 2), np.mean(dx[det] * dy[det])],
                      [np.mean(dx[det] * dy[det]), np.mean(dy[det] ** 2)]])
        w, v = np.linalg.eigh(m)
        ax, ay = v[:, int(np.argmax(w))]
        sgn = np.where(dx * ax + dy * ay < 0, -1.0, 1.0)
        dx, dy = dx * sgn, dy * sgn
    sep = np.hypot(dx, dy)
    sep = np.where(det, sep, np.nan)

    used = det & stats.sigma_clip_mask(sep, k=clip_k)
    if used.sum() < 3:
        used = det.copy()

    # Dirección media de la línea de base y proyecciones.
    mdx = float(np.nanmean(dx[used])) if used.any() else 1.0
    mdy = float(np.nanmean(dy[used])) if used.any() else 0.0
    norm = math.hypot(mdx, mdy) or 1.0
    ux, uy = mdx / norm, mdy / norm
    lon = dx * ux + dy * uy
    tra = -dx * uy + dy * ux

    s_sep = stats.summarize(sep[used])
    sl = float(np.std(lon[used], ddof=1)) if used.sum() > 1 else float("nan")
    st = float(np.std(tra[used], ddof=1)) if used.sum() > 1 else float("nan")

    res = DimmResult(
        n_frames=n,
        n_detected=int(det.sum()),
        n_used=int(used.sum()),
        mean_sep_px=s_sep.mean,
        median_sep_px=s_sep.median,
        std_sep_px=s_sep.std,
        sigma_l_px=sl,
        sigma_t_px=st,
        baseline_angle_deg=math.degrees(math.atan2(uy, ux)),
        corr_lt=stats.pearson_r(lon[used], tra[used]),
    )
    res.arrays = {"sep": sep, "dx": dx, "dy": dy, "lon": lon, "tra": tra, "used": used, "detected": det}
    if math.isfinite(sl) and sl > 0:
        res.sigma_ratio = st / sl
    if params.valid_geometry():
        kl, kt = k_coefficients(params.B_cm / params.D_cm)
        res.sigma_ratio_expected = math.sqrt(kt / kl)
    res.corr_spots_l, res.corr_spots_t = _spot_correlations(meas, used, sgn if det.sum() >= 2 else np.ones(n), ux, uy)

    scale = params.scale_arcsec_px
    if scale and scale > 0 and params.valid_geometry():
        D = params.D_cm / 100.0
        B = params.B_cm / 100.0
        lam = params.lambda_nm * 1e-9
        kl, kt = k_coefficients(B / D)
        conv = (scale / ARCSEC_PER_RAD) ** 2
        r0l = r0_from_variance(sl ** 2 * conv, kl, lam, D)
        r0t = r0_from_variance(st ** 2 * conv, kt, lam, D)
        res.eps_l = seeing_from_r0(r0l, lam)
        res.eps_t = seeing_from_r0(r0t, lam)
        vals = [v for v in (res.eps_l, res.eps_t) if math.isfinite(v)]
        res.eps = float(np.mean(vals)) if vals else float("nan")
        r0s = [v for v in (r0l, r0t) if math.isfinite(v)]
        res.r0_cm = float(np.mean(r0s)) * 100 if r0s else float("nan")
        # Corrección por exposición con parejas de cuadros consecutivos
        frames = meas["frame"].astype(np.int64) if "frame" in (meas.dtype.names or ()) else np.arange(n)
        sl2, st2, _ = _pair_sigmas(frames, lon, tra, used)
        e2l = seeing_from_r0(r0_from_variance(sl2 ** 2 * conv, kl, lam, D), lam)
        e2t = seeing_from_r0(r0_from_variance(st2 ** 2 * conv, kt, lam, D), lam)
        if math.isfinite(res.eps_l) and math.isfinite(e2l) and e2l > 0:
            res.eps_exp_l = res.eps_l ** 1.75 * e2l ** -0.75
        if math.isfinite(res.eps_t) and math.isfinite(e2t) and e2t > 0:
            res.eps_exp_t = res.eps_t ** 1.75 * e2t ** -0.75
        ve = [v for v in (res.eps_exp_l, res.eps_exp_t) if math.isfinite(v)]
        res.eps_exp = float(np.mean(ve)) if ve else float("nan")
        alt = params.altitude_deg
        if alt is not None and 5 <= alt <= 90:
            z = math.radians(90 - alt)
            res.airmass = 1.0 / math.cos(z)
            res.eps_zenith = res.eps * math.cos(z) ** (3 / 5)
            res.eps_exp_zenith = res.eps_exp * math.cos(z) ** (3 / 5)
    if n:
        frames = meas["frame"].astype(np.int64) if "frame" in (meas.dtype.names or ()) else np.arange(n)
        r1 = [_lag1(frames, a, used) for a in (lon, tra)]
        r1 = [v for v in r1 if math.isfinite(v)]
        res.corr_lag1 = float(np.mean(r1)) if r1 else float("nan")
    if math.isfinite(res.eps_l) and math.isfinite(res.eps_t):
        rel = seeing_rel_error(res.n_used, res.corr_lag1)
        res.eps_err = rel * math.hypot(res.eps_l, res.eps_t) / 2  # error de la media de dos valores casi independientes
    apply_main_value(res, params)
    return res


def apply_main_value(res: DimmResult, params: DimmParams) -> DimmResult:
    """Marca si la exposición es larga y elige el seeing principal (medido o corregido por exposición)."""
    if math.isfinite(res.eps) and math.isfinite(res.eps_exp) and res.eps > 0:
        res.exp_bias_pct = 100.0 * (res.eps_exp / res.eps - 1.0)
    exp = params.exposure_ms
    res.exposure_long = bool((exp is not None and exp >= LONG_EXPOSURE_MS)
                             or (math.isfinite(res.exp_bias_pct) and res.exp_bias_pct >= EXP_BIAS_WARN_PCT))
    mode = params.main_value if params.main_value in MAIN_VALUES else "medido"
    corr = mode == "corregido" or (mode == "auto" and res.exposure_long)
    if corr and math.isfinite(res.eps_exp):
        res.eps_main, res.eps_main_zenith, res.main_kind = res.eps_exp, res.eps_exp_zenith, "corregido"
    else:
        res.eps_main, res.eps_main_zenith, res.main_kind = res.eps, res.eps_zenith, "medido"
    return res
