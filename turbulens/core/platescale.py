# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Escala de placa medida con las estrellas de un video enfocado (o de una imagen) y un catálogo.

La escala que sale de la focal nominal falla si el telescopio tiene un reductor o una Barlow, o si la cámara recorta
o reduce la imagen. Este módulo la mide en el mismo montaje del DIMM: con un video corto de las estrellas
**enfocadas**, grabado antes de desenfocar y poner la máscara.

1. Se promedian los cuadros y se detectan las estrellas del campo, con su centroide.
2. Se busca en el catálogo (AT-HYG v3.2, posiciones de Tycho-2 y Gaia DR3, 2,55 millones de estrellas hasta la
   magnitud 12–13) la región alrededor de la estrella objetivo, en proyección gnomónica (segundos de arco).
3. La estrella objetivo es la más brillante del cuadro. Para cada par (estrella detectada, estrella del catálogo) la
   distancia y el ángulo respecto de la objetivo dan una escala y una rotación; la pareja correcta las repite y se
   ve como un pico en el histograma de votos (se prueban la imagen normal y la espejada, por el espejo diagonal).
4. Con las estrellas emparejadas se ajusta por mínimos cuadrados una transformación de semejanza (escala, rotación,
   espejo y desplazamiento), descartando las que se alejan más de 3 σ.
5. Para la incertidumbre se repite el ajuste en bloques de cuadros: la escala es el promedio de los bloques y su
   error, la desviación estándar entre bloques dividida por √n (con una sola imagen, el error del ajuste).
"""

from __future__ import annotations

import json
import math
import os
import sys
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

ARCSEC_PER_DEG = 3600.0


def _data_dir() -> str:
    """Carpeta de los datos: dentro del paquete o, en el ejecutable, la carpeta ``data`` junto a él."""
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    d = os.path.join(base, "data")
    if not os.path.isdir(d):
        d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
    return d


DATA_DIR = _data_dir()
CATALOG_FILE = os.path.join(DATA_DIR, "catalogo_estrellas.npz")
NAMES_FILE = os.path.join(DATA_DIR, "estrellas_con_nombre.json")
IMAGE_EXTENSIONS = ("fits", "fit", "fts", "png", "tif", "tiff", "jpg", "jpeg", "bmp")
MIN_MATCHES = 4

_CAT = None
_NAMES = None


# --------------------------------------------------------------------------------------- catálogo
CATALOG_EPOCH = 2000.0


def catalog() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(ascensión recta °, declinación °, magnitud) de todas las estrellas (J2000), ordenadas por declinación."""
    global _CAT
    if _CAT is None:
        with np.load(CATALOG_FILE) as z:
            dec = np.cumsum(z["dec"].astype(np.int64)) / 1e6
            ra = z["ra"].astype(np.float64) / 1e6
            mag = z["mag"].astype(np.float64) / 10.0 - 2.0
            pmra = np.zeros(ra.size, np.float32)
            pmdec = np.zeros(ra.size, np.float32)
            if "pm_idx" in z.files:
                pmra[z["pm_idx"]] = z["pm_ra"]
                pmdec[z["pm_idx"]] = z["pm_dec"]
        _CAT = (ra, dec, mag, pmra, pmdec)
    return _CAT[:3]


def at_epoch(ra: np.ndarray, dec: np.ndarray, pmra, pmdec, epoch: float) -> tuple[np.ndarray, np.ndarray]:
    """Posiciones J2000 llevadas a ``epoch`` (año decimal) con el movimiento propio en mas/año (μα·cos δ, μδ)."""
    dt = (epoch or CATALOG_EPOCH) - CATALOG_EPOCH
    dec2 = np.asarray(dec) + np.asarray(pmdec) * dt / 3.6e6
    ra2 = np.asarray(ra) + np.asarray(pmra) * dt / 3.6e6 / np.maximum(np.cos(np.radians(dec2)), 1e-6)
    return ra2, dec2


def catalog_at(idx: np.ndarray, epoch: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(ra, dec, mag) de las estrellas ``idx`` en la época ``epoch`` (Altair, por ejemplo, se movió 17″ desde 2000)."""
    catalog()
    ra, dec, mag, pmra, pmdec = _CAT
    r2, d2 = at_epoch(ra[idx], dec[idx], pmra[idx], pmdec[idx], epoch)
    return r2, d2, mag[idx]


def target_at(row, epoch: float) -> tuple[float, float]:
    """Posición de una estrella de :func:`named_stars` en ``epoch``."""
    pmra = row[4] if len(row) > 4 else 0.0
    pmdec = row[5] if len(row) > 5 else 0.0
    r2, d2 = at_epoch(np.array([row[1]]), np.array([row[2]]), pmra, pmdec, epoch)
    return float(r2[0]), float(d2[0])


def current_epoch() -> float:
    import datetime as _dt

    now = _dt.datetime.now(_dt.timezone.utc)
    start = _dt.datetime(now.year, 1, 1, tzinfo=_dt.timezone.utc)
    return now.year + (now - start).total_seconds() / (365.25 * 86400)


def named_stars() -> list:
    """[[nombre, ascensión recta °, declinación °, magnitud], …] ordenadas por nombre."""
    global _NAMES
    if _NAMES is None:
        with open(NAMES_FILE, encoding="utf-8") as fh:
            _NAMES = json.load(fh)
    return _NAMES


def find_named(text: str) -> Optional[tuple]:
    """La estrella con ese nombre (o designación de Bayer): (nombre, ra °, dec °, mag, μα*, μδ), o None (J2000)."""
    t = (text or "").strip().lower()
    if not t:
        return None
    rows = named_stars()
    for r in rows:
        if r[0].lower() == t:
            return tuple(r)
    for r in rows:  # «altair» encuentra «Altair (α Aql)»; «α aql» también
        lab = r[0].lower()
        if lab.startswith(t) or f"({t})" in lab or lab.split(" (")[0] == t:
            return tuple(r)
    return None


def parse_angle(text: str, hours: bool = False) -> Optional[float]:
    """Ángulo en grados desde «19 50 47», «19h50m47s», «19:50:47», «297,69» o «−08 52 06». ``hours``: es una AR."""
    t = (text or "").strip().replace(",", ".").replace("−", "-")
    for ch in "hHdD°mM'′sS\"″:":
        t = t.replace(ch, " ")
    parts = t.split()
    if not parts:
        return None
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return None
    sign = -1.0 if parts[0].startswith("-") else 1.0
    v = abs(nums[0]) + (abs(nums[1]) / 60 if len(nums) > 1 else 0) + (abs(nums[2]) / 3600 if len(nums) > 2 else 0)
    v *= sign
    if hours and not (len(nums) == 1 and abs(nums[0]) > 24):  # un solo número mayor que 24 ya está en grados
        v *= 15.0
    return v


def cone(ra0: float, dec0: float, radius_deg: float, mag_max: float = 13.0) -> np.ndarray:
    """Índices de las estrellas del catálogo a menos de ``radius_deg`` de (ra0, dec0) y con magnitud ≤ ``mag_max``."""
    ra, dec, mag = catalog()
    i0, i1 = np.searchsorted(dec, [dec0 - radius_deg, dec0 + radius_deg])
    idx = np.arange(i0, i1)
    if not idx.size:
        return idx
    d2r = math.pi / 180
    cosd = (np.sin(dec[idx] * d2r) * math.sin(dec0 * d2r)
            + np.cos(dec[idx] * d2r) * math.cos(dec0 * d2r) * np.cos((ra[idx] - ra0) * d2r))
    ok = (cosd >= math.cos(radius_deg * d2r)) & (mag[idx] <= mag_max)
    return idx[ok]


def gnomonic(ra: np.ndarray, dec: np.ndarray, ra0: float, dec0: float) -> tuple[np.ndarray, np.ndarray]:
    """Proyección gnomónica alrededor de (ra0, dec0): ξ (hacia el este) y η (hacia el norte), en segundos de arco."""
    d2r = math.pi / 180
    a, d = (np.asarray(ra) - ra0) * d2r, np.asarray(dec) * d2r
    d0 = dec0 * d2r
    den = np.sin(d) * math.sin(d0) + np.cos(d) * math.cos(d0) * np.cos(a)
    xi = np.cos(d) * np.sin(a) / den
    eta = (np.sin(d) * math.cos(d0) - np.cos(d) * math.sin(d0) * np.cos(a)) / den
    k = 180 / math.pi * ARCSEC_PER_DEG
    return xi * k, eta * k


# --------------------------------------------------------------------------------------- imágenes
def _centroid(img: np.ndarray, x: float, y: float, r: int = 4, iters: int = 3) -> tuple[float, float, float]:
    """Centroide pesado por la luz sobre el fondo local en una ventana de ±r px. Devuelve (x, y, flujo)."""
    h, w = img.shape
    flux = 0.0
    for _ in range(iters):
        xi, yi = int(round(x)), int(round(y))
        x0, x1, y0, y1 = max(0, xi - r), min(w, xi + r + 1), max(0, yi - r), min(h, yi + r + 1)
        if x1 - x0 < 3 or y1 - y0 < 3:
            return float("nan"), float("nan"), 0.0
        win = img[y0:y1, x0:x1].astype(np.float64)
        ring = np.concatenate([win[0], win[-1], win[:, 0], win[:, -1]])
        v = win - np.median(ring)
        v[v < 0] = 0
        flux = float(v.sum())
        if flux <= 0:
            return float("nan"), float("nan"), 0.0
        yy, xx = np.mgrid[y0:y1, x0:x1]
        x, y = float((v * xx).sum() / flux), float((v * yy).sum() / flux)
    return x, y, flux


def _star_window(img: np.ndarray, x: float, y: float, bg: float, sd: float) -> int:
    """Radio de la ventana que contiene toda la luz de la estrella: crece hasta que el borde queda en el fondo."""
    h, w = img.shape
    xi, yi = int(round(x)), int(round(y))
    for r in (3, 4, 6, 8, 11, 15, 20, 26, 34):
        x0, x1, y0, y1 = max(0, xi - r), min(w, xi + r + 1), max(0, yi - r), min(h, yi + r + 1)
        win = img[y0:y1, x0:x1]
        ring = np.concatenate([win[0], win[-1], win[:, 0], win[:, -1]])
        if float(np.median(ring)) - bg < 2.0 * sd:
            return r
    return 34


def detect_stars(img: np.ndarray, k_sigma: float = 5.0, max_n: int = 80, border: int = 6) -> np.ndarray:
    """Estrellas de una imagen: arreglo (x, y, flujo, radio) con centroides subpíxel, de la más a la menos brillante.

    La ventana de cada estrella crece hasta que su borde queda en el fondo, así que el flujo de una estrella
    saturada (meseta, columnas de carga) cuenta entera y la estrella objetivo queda primera.
    """
    from .starfit import find_stars, local_background

    a = np.asarray(img, dtype=np.float64)
    good = np.isfinite(a)
    a = np.where(good, a, float(np.median(a[good])))
    pk = find_stars(a, k_sigma=k_sigma)
    bg_map, sd_map = local_background(a)
    h, w = a.shape
    out = []
    for x, y, p in pk[: max_n * 5]:
        if x < border or y < border or x >= w - border or y >= h - border:
            continue
        xi, yi = int(x), int(y)
        # Una estrella grande o saturada da varios picos: se queda la primera (la de pico más alto)
        if any((x - o[0]) ** 2 + (y - o[1]) ** 2 < (o[3] + 3) ** 2 for o in out):
            continue
        r = _star_window(a, x, y, bg_map[yi, xi], sd_map[yi, xi])
        cx, cy, f = _centroid(a, x, y, r=r)
        if not (math.isfinite(cx) and f > 0):
            continue
        if any((cx - o[0]) ** 2 + (cy - o[1]) ** 2 < (o[3] + 3) ** 2 for o in out):
            continue
        out.append((cx, cy, f, float(r)))
    out.sort(key=lambda r_: -r_[2])
    return np.array(out[:max_n]) if out else np.zeros((0, 4))


def read_blocks(path: str, seconds: float = 3.0, start_s: float = 0.0, n_blocks: int = 10, max_frames: int = 900,
                progress: Optional[Callable[[int, int], bool]] = None) -> tuple[list[np.ndarray], list[int], float]:
    """Promedios por bloques de cuadros de un video, o las imágenes de un FITS/PNG/TIFF/JPG.

    Devuelve (imágenes float32, cuadros en cada una, cuadros por segundo; 0 si es imagen). Se acumula por bloques
    para no guardar todos los cuadros en memoria (90 cuadros Full HD en float64 ocuparían 1,5 GB).
    """
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    if ext in IMAGE_EXTENSIONS:
        from . import imageio

        a = imageio.read_stack(path) if ext in ("fits", "fit", "fts") else imageio.read_image(path)
        a = np.asarray(a, dtype=np.float32)
        if a.ndim == 3 and a.shape[-1] in (3, 4) and ext not in ("fits", "fit", "fts"):
            a = a[..., :3].mean(axis=-1)
        imgs = [a[k] for k in range(a.shape[0])] if a.ndim == 3 else [a]
        return imgs, [1] * len(imgs), 0.0
    from .video import VideoReader

    with VideoReader(path) as r:
        fps = float(r.info.fps or 30.0)
        i0 = max(0, min(int(round(start_s * fps)), r.info.n_frames - 1))
        n = max(1, min(int(round(seconds * fps)), max_frames, r.info.n_frames - i0))
        nb = max(1, min(n_blocks, n))
        edges = np.linspace(0, n, nb + 1).astype(int)
        sums: list = [None] * nb
        counts = [0] * nb
        b = 0
        for k, (_, fr) in enumerate(r.iter_frames(i0, i0 + n - 1)):
            while b < nb - 1 and k >= edges[b + 1]:
                b += 1
            f32 = fr.astype(np.float32)
            sums[b] = f32 if sums[b] is None else sums[b] + f32
            counts[b] += 1
            if progress is not None and not progress(k + 1, n):
                break
    imgs = [sm / c for sm, c in zip(sums, counts) if c]
    return imgs, [c for c in counts if c], fps


def read_stack(path: str, seconds: float = 3.0, start_s: float = 0.0, **kw) -> tuple[list[np.ndarray], float]:
    """Compatibilidad: las imágenes por bloques (cada una es el promedio de varios cuadros) y los cuadros por segundo."""
    imgs, _, fps = read_blocks(path, seconds, start_s, **kw)
    return imgs, fps


# --------------------------------------------------------------------------------------- solución
@dataclass
class ScaleResult:
    ok: bool = False
    message: str = ""
    message_args: tuple = ()
    scale: float = float("nan")          # ″/px
    scale_err: float = float("nan")      # 1 σ
    rotation_deg: float = float("nan")   # ángulo del norte en la imagen, desde arriba y en sentido horario
    mirrored: bool = False               # imagen espejada (por ejemplo con un espejo diagonal)
    rms_arcsec: float = float("nan")     # residuo de las estrellas emparejadas
    n_detected: int = 0
    n_catalog: int = 0
    n_matched: int = 0
    n_frames: int = 0
    n_blocks: int = 0
    block_scales: list = field(default_factory=list)
    matched: list = field(default_factory=list)   # [(x, y, ξ, η, mag)]
    detections: Optional[np.ndarray] = None
    image: Optional[np.ndarray] = None            # promedio de los cuadros (para la vista previa)
    target: str = ""

    def focal_mm(self, pixel_um: float) -> float:
        """Focal efectiva que da esta escala con un píxel (efectivo) de ``pixel_um``."""
        return 206.265 * pixel_um / self.scale if self.scale > 0 and pixel_um > 0 else float("nan")


def _vote(d: np.ndarray, c: np.ndarray, s_lo: float, s_hi: float, parity: int):
    """Mejor (votos, escala, ángulo) para vectores detectados ``d`` (px) y del catálogo ``c`` (″), con espejo ``parity``."""
    dd = d * np.array([1.0, parity])
    rd = np.hypot(dd[:, 0], dd[:, 1])
    rc = np.hypot(c[:, 0], c[:, 1])
    ok_d, ok_c = rd > 4, rc > 1
    dd, rd, c, rc = dd[ok_d], rd[ok_d], c[ok_c], rc[ok_c]
    if not len(dd) or not len(c):
        return 0, float("nan"), float("nan")
    s = rc[None, :] / rd[:, None]
    th = (np.arctan2(c[:, 1], c[:, 0])[None, :] - np.arctan2(dd[:, 1], dd[:, 0])[:, None]) % (2 * math.pi)
    m = (s >= s_lo) & (s <= s_hi)
    if not m.any():
        return 0, float("nan"), float("nan")
    ls, tt = np.log(s[m]), np.degrees(th[m])
    nb_s = max(8, int(math.ceil((math.log(s_hi) - math.log(s_lo)) / 0.008)))
    H, es, et = np.histogram2d(ls, tt, bins=[nb_s, 360], range=[[math.log(s_lo), math.log(s_hi)], [0, 360]])
    # Suma de cada celda con sus vecinas (el ángulo da la vuelta): tolera errores de centroide de la objetivo
    Hp = np.pad(H, ((1, 1), (0, 0)))
    Hp = np.concatenate([Hp[:, -1:], Hp, Hp[:, :1]], axis=1)
    S = sum(Hp[1 + i:1 + i + H.shape[0], 1 + j:1 + j + H.shape[1]] for i in (-1, 0, 1) for j in (-1, 0, 1))
    i, j = np.unravel_index(int(np.argmax(S)), S.shape)
    sel = (ls >= es[max(0, i - 1)]) & (ls <= es[min(len(es) - 1, i + 2)])
    dt_ = (tt - (et[j] + 0.5)) % 360
    sel &= (dt_ <= 1.6) | (dt_ >= 358.4)
    if not sel.any():
        return int(S[i, j]), math.exp((es[i] + es[i + 1]) / 2), math.radians(et[j] + 0.5)
    s_best = math.exp(float(np.median(ls[sel])))
    ang = np.radians(tt[sel])
    th_best = math.atan2(float(np.mean(np.sin(ang))), float(np.mean(np.cos(ang))))
    return int(S[i, j]), s_best, th_best


def _fit_similarity(px: np.ndarray, cs: np.ndarray, parity: int):
    """Mínimos cuadrados de ξ = a·x − b·p·y + c, η = b·x + a·p·y + d. Devuelve (a, b, c, d, residuos, cov)."""
    x, y = px[:, 0], px[:, 1] * parity
    n = len(x)
    A = np.zeros((2 * n, 4))
    A[:n, 0], A[:n, 1], A[:n, 2] = x, -y, 1
    A[n:, 0], A[n:, 1], A[n:, 3] = y, x, 1
    rhs = np.concatenate([cs[:, 0], cs[:, 1]])
    sol, *_ = np.linalg.lstsq(A, rhs, rcond=None)
    res = rhs - A @ sol
    r = np.hypot(res[:n], res[n:])
    dof = max(1, 2 * n - 4)
    s2 = float((res ** 2).sum() / dof)
    try:
        cov = s2 * np.linalg.inv(A.T @ A)
    except np.linalg.LinAlgError:
        cov = np.full((4, 4), np.nan)
    return sol, r, cov


def _match(px: np.ndarray, sol, parity: int, cxy: np.ndarray, tol: float):
    """Pares (índice detectado, índice del catálogo) a menos de ``tol`` segundos de arco con la transformación."""
    a, b, c, d = sol
    x, y = px[:, 0], px[:, 1] * parity
    pxi, peta = a * x - b * y + c, b * x + a * y + d
    pairs, used = [], set()
    for i in np.argsort(np.arange(len(px))):
        dist = np.hypot(cxy[:, 0] - pxi[i], cxy[:, 1] - peta[i])
        j = int(np.argmin(dist)) if len(dist) else -1
        if j >= 0 and dist[j] <= tol and j not in used:
            pairs.append((int(i), j))
            used.add(j)
    return pairs


def _transform(px: np.ndarray, sol, parity: int) -> np.ndarray:
    a, b, c, d = sol
    x, y = px[:, 0], px[:, 1] * parity
    return np.column_stack([a * x - b * y + c, b * x + a * y + d])


def _ransac(px: np.ndarray, cxy: np.ndarray, parity: int, sol0, s_lo: float, s_hi: float, tol_cand: float,
            tol_in: float, max_cand: int = 300):
    """Semejanza que explica más parejas (detección, catálogo) entre las cercanas a la solución aproximada ``sol0``."""
    pred = _transform(px, sol0, parity)
    D = np.hypot(pred[:, None, 0] - cxy[None, :, 0], pred[:, None, 1] - cxy[None, :, 1])
    cand = np.argwhere(D < tol_cand)
    if len(cand) < 2:
        return sol0
    if len(cand) > max_cand:
        cand = cand[np.argsort(D[cand[:, 0], cand[:, 1]])[:max_cand]]
    z = px[cand[:, 0], 0] + 1j * parity * px[cand[:, 0], 1]
    w = cxy[cand[:, 1], 0] + 1j * cxy[cand[:, 1], 1]
    P, Q = np.triu_indices(len(cand), 1)
    ok = (cand[P, 0] != cand[Q, 0]) & (cand[P, 1] != cand[Q, 1]) & (np.abs(z[Q] - z[P]) > 15)
    P, Q = P[ok], Q[ok]
    if not len(P):
        return sol0
    A = (w[Q] - w[P]) / (z[Q] - z[P])
    keep = (np.abs(A) >= s_lo) & (np.abs(A) <= s_hi)
    P, Q, A = P[keep], Q[keep], A[keep]
    if not len(A):
        return sol0
    B = w[P] - A * z[P]
    best_n, best = 0, None
    for k0 in range(0, len(A), 4000):  # por partes, para no llenar la memoria
        Ak, Bk = A[k0:k0 + 4000, None], B[k0:k0 + 4000, None]
        n_in = (np.abs(Ak * z[None, :] + Bk - w[None, :]) < tol_in).sum(axis=1)
        k = int(np.argmax(n_in))
        if n_in[k] > best_n:
            best_n, best = int(n_in[k]), (Ak[k, 0], Bk[k, 0])
    if best is None or best_n < 3:
        return sol0
    a_, b_ = best
    return np.array([a_.real, a_.imag, b_.real, b_.imag])


def solve_image(img: np.ndarray, ra0: float, dec0: float, scale_guess: Optional[float] = None,
                range_factor: float = 2.5, k_sigma: float = 5.0, epoch: Optional[float] = None) -> ScaleResult:
    """Escala, rotación y espejo de una imagen con la estrella objetivo (ra0, dec0, ya en la época) en el campo.

    El catálogo se lleva a ``epoch`` (año decimal; por defecto, hoy) con el movimiento propio.
    """
    res = ScaleResult(image=img)
    det = detect_stars(img, k_sigma=k_sigma)
    res.detections = det
    res.n_detected = len(det)
    if len(det) < MIN_MATCHES:
        res.message = ("Solo se detectaron {} estrellas: hacen falta al menos {}. Graba más segundos o con más "
                       "ganancia y revisa el foco; si la estrella está lejos de la Vía Láctea, apunta el mismo montaje "
                       "a una estrella brillante de un campo con más estrellas y elígela aquí.")
        res.message_args = (len(det), MIN_MATCHES)
        return res
    if scale_guess and scale_guess > 0:
        s_lo, s_hi = scale_guess / range_factor, scale_guess * range_factor
    else:
        s_lo, s_hi = 0.2, 20.0
    h, w = img.shape
    radius = math.hypot(w, h) * s_hi / ARCSEC_PER_DEG  # el campo cabe aunque la objetivo no esté centrada
    idx = cone(ra0, dec0, min(radius, 6.0) + 0.02)
    ra_e, dec_e, cmag = catalog_at(idx, epoch or current_epoch())
    xi, eta = gnomonic(ra_e, dec_e, ra0, dec0)
    cxy = np.column_stack([xi, eta])
    order = np.argsort(cmag)
    cxy, cmag = cxy[order], cmag[order]
    res.n_catalog = len(cxy)
    if len(cxy) < MIN_MATCHES:
        res.message = "El catálogo no tiene estrellas alrededor de esas coordenadas: revisa la estrella elegida."
        return res
    # La objetivo es la detección más brillante; por si no lo es, se prueban las tres más brillantes.
    best = None
    for k in range(min(3, len(det))):
        anchor = det[k, :2]
        d = np.delete(det[:, :2], k, axis=0)[:40] - anchor
        # Del catálogo, las estrellas más brillantes que caben en el campo (hasta 400), sin la objetivo
        c_all = cxy[np.hypot(cxy[:, 0], cxy[:, 1]) > 1]
        for parity in (1, -1):
            votes, s, th = _vote(d, c_all[:400], s_lo, s_hi, parity)
            if math.isfinite(s) and (best is None or votes > best[0]):
                best = (votes, s, th, parity, anchor)
    if best is None or best[0] < MIN_MATCHES - 1:
        res.message = "No se encontró una escala que haga coincidir las estrellas con el catálogo."
        return res
    _, s, th, parity, anchor = best
    a, b = s * math.cos(th), s * math.sin(th)
    sol = np.array([a, b, -(a * anchor[0] - b * parity * anchor[1]), -(b * anchor[0] + a * parity * anchor[1])])
    px = det[:, :2]
    # El voto da una solución aproximada (el centroide de la objetivo saturada puede estar corrido unos píxeles).
    # Se afina con RANSAC: cada dos parejas candidatas definen una semejanza; gana la que más estrellas explica.
    tol_in = max(1.5 * s, 2.0)
    sol = _ransac(px, cxy, parity, sol, s_lo, s_hi, tol_cand=25.0 * s, tol_in=tol_in)
    pairs = []
    tol = tol_in
    for _ in range(5):
        pairs = _match(px, sol, parity, cxy, tol)
        if len(pairs) < MIN_MATCHES:
            break
        P = np.array([px[i] for i, _ in pairs])
        C = np.array([cxy[j] for _, j in pairs])
        sol, r, cov = _fit_similarity(P, C, parity)
        rms = float(np.sqrt(np.mean(r ** 2)))
        keep = r <= max(3 * rms, 0.5 * tol_in)
        if keep.sum() >= MIN_MATCHES and not keep.all():
            pairs = [p for p, k_ in zip(pairs, keep) if k_]
            sol, r, cov = _fit_similarity(P[keep], C[keep], parity)
        tol = max(4.0 * float(np.sqrt(np.mean(r ** 2))), tol_in)
    if len(pairs) < MIN_MATCHES:
        res.message = ("Solo {} estrellas coinciden con el catálogo: hacen falta al menos {}. Revisa la estrella "
                       "elegida y la escala aproximada.")
        res.message_args = (len(pairs), MIN_MATCHES)
        return res
    P = np.array([px[i] for i, _ in pairs])
    C = np.array([cxy[j] for _, j in pairs])
    sol, r, cov = _fit_similarity(P, C, parity)
    a, b = float(sol[0]), float(sol[1])
    res.scale = math.hypot(a, b)
    # error de la escala desde la covarianza de (a, b)
    ga, gb = a / res.scale, b / res.scale
    var = ga * ga * cov[0, 0] + gb * gb * cov[1, 1] + 2 * ga * gb * cov[0, 1]
    res.scale_err = math.sqrt(var) if var > 0 else float("nan")
    res.mirrored = parity < 0
    res.rms_arcsec = float(np.sqrt(np.mean(r ** 2)))
    res.n_matched = len(pairs)
    res.matched = [(float(px[i, 0]), float(px[i, 1]), float(cxy[j, 0]), float(cxy[j, 1]), float(cmag[j]))
                   for i, j in pairs]
    # Dirección del norte en la imagen: el vector de píxeles que sube η sin cambiar ξ
    M = np.array([[a, -b * parity], [b, a * parity]])
    try:
        north = np.linalg.solve(M, [0.0, 1.0])
        res.rotation_deg = (math.degrees(math.atan2(north[0], -north[1]))) % 360  # desde arriba, sentido horario
    except np.linalg.LinAlgError:
        pass
    res.ok = True
    res._solution = (sol, parity)  # para los bloques
    return res


def _block_scale(img: np.ndarray, res: ScaleResult) -> float:
    """Escala de un bloque: recentra las estrellas emparejadas en ese bloque y repite el ajuste."""
    sol, parity = res._solution
    m = np.array(res.matched)
    # Desplazamiento del bloque (el seguimiento deriva): con la estrella emparejada más brillante, ventana amplia
    b0 = int(np.argmin(m[:, 4]))
    x0, y0, _ = _centroid(img, m[b0, 0], m[b0, 1], r=15)
    if not math.isfinite(x0):
        return float("nan")
    dx, dy = x0 - m[b0, 0], y0 - m[b0, 1]
    pts, cs = [], []
    for x, y, xi, eta, _ in m:
        cx, cy, f = _centroid(img, x + dx, y + dy, r=5)
        if math.isfinite(cx) and f > 0 and abs(cx - x - dx) < 3 and abs(cy - y - dy) < 3:
            pts.append((cx, cy))
            cs.append((xi, eta))
    if len(pts) < MIN_MATCHES:
        return float("nan")
    s2, r, _ = _fit_similarity(np.array(pts), np.array(cs), parity)
    return float(math.hypot(s2[0], s2[1]))


def measure_scale(frames: list[np.ndarray], ra0: float, dec0: float, scale_guess: Optional[float] = None,
                  n_blocks: int = 10, target: str = "", progress: Optional[Callable[[str], None]] = None,
                  epoch: Optional[float] = None, counts: Optional[list[int]] = None) -> ScaleResult:
    """Escala de placa: solución con el promedio de todo y repetición en cada bloque para el error.

    ``frames`` son cuadros o, con ``counts``, promedios de bloques de cuadros (como los da :func:`read_blocks`).
    """
    if not frames:
        r = ScaleResult()
        r.message = "No hay cuadros para medir."
        return r
    counts = list(counts) if counts else [1] * len(frames)
    if progress:
        progress("Promediando los cuadros")
    w = np.asarray(counts, dtype=np.float64)
    stack = np.zeros(frames[0].shape, np.float64)
    for f, c in zip(frames, w):
        stack += f * c
    stack /= w.sum()
    if progress:
        progress("Buscando las estrellas y comparando con el catálogo")
    res = solve_image(stack, ra0, dec0, scale_guess, epoch=epoch)
    res.n_frames = int(w.sum())
    res.target = target
    if not res.ok:
        return res
    if len(frames) >= 3:
        blocks = frames
        if len(frames) > n_blocks:  # cuadros sueltos: se agrupan en n_blocks bloques
            edges = np.linspace(0, len(frames), n_blocks + 1).astype(int)
            blocks = [np.mean(np.stack(frames[edges[k]:edges[k + 1]]), axis=0) for k in range(n_blocks)]
        if progress:
            progress("Repitiendo el ajuste en cada bloque de cuadros")
        sc = [_block_scale(np.asarray(b_, np.float64), res) for b_ in blocks]
        sc = [v for v in sc if math.isfinite(v)]
        res.block_scales = sc
        res.n_blocks = len(sc)
        if len(sc) >= 3:
            res.scale_err = float(np.std(sc, ddof=1) / math.sqrt(len(sc)))
            res.scale = float(np.mean(sc))
    return res
