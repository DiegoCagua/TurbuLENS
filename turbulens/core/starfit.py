# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Ajuste de una estrella para medir su ancho (σ y FWHM) y, con la escala de placa, el seeing.

Modelos:

* ``gauss``: gaussiana elíptica alineada con los ejes,
  I = B + A · exp(−[(x − x₀)² / (2σx²) + (y − y₀)² / (2σy²)]).
* ``gauss_rot``: gaussiana elíptica con sus ejes girados un ángulo θ.
* ``moffat``: perfil de Moffat (1969) elíptico y girado, I = B + A · [1 + (u/αa)² + (v/αb)²]^(−β); sus alas
  son más anchas que las de una gaussiana y describe mejor una estrella real. FWHM = 2α·√(2^(1/β) − 1).

* σ es el radio en el que el brillo cae al 60,7 % del pico (e^(−1/2)): el «primer sigma».
* FWHM = 2√(2 ln 2) · σ ≈ 2,3548 σ es el ancho a media altura (50 % del pico).
* En una exposición larga, el FWHM de una estrella en segundos de arco (FWHM_px × escala) es el seeing.

Con estrellas de pocos píxeles de ancho, evaluar el modelo en el centro de cada píxel lo hace parecer más ancho; por
eso el modelo se **integra sobre el píxel** (se promedia en una rejilla de ``oversample`` × ``oversample`` puntos).

El ajuste es de Levenberg–Marquardt, solo con NumPy. :func:`measure_all` detecta todas las estrellas de una imagen,
descarta las saturadas, las que tienen vecinas y las que caen en el halo de una brillante, y ajusta cada una.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np

FWHM_FACTOR = 2.0 * math.sqrt(2.0 * math.log(2.0))  # 2,3548
MODELS = {"gauss": "Gaussiana (ejes x, y)", "gauss_rot": "Gaussiana girada", "moffat": "Moffat"}


@dataclass
class StarFit:
    ok: bool
    x0: float = float("nan")  # en píxeles de la imagen completa (columna, desde 0)
    y0: float = float("nan")
    amp: float = float("nan")
    bg: float = float("nan")
    sx: float = float("nan")
    sy: float = float("nan")
    rms: float = float("nan")
    iterations: int = 0
    message: str = ""
    model_name: str = "gauss"
    theta: float = 0.0  # ángulo de los ejes (radianes), para gauss_rot y moffat
    beta: float = float("nan")  # exponente de Moffat
    oversample: int = 1

    def _axis_fwhm(self, w: float) -> float:
        if self.model_name == "moffat":
            return 2.0 * w * math.sqrt(2.0 ** (1.0 / self.beta) - 1.0)
        return FWHM_FACTOR * w

    @property
    def sigma(self) -> float:
        """σ promedio (media geométrica de los dos ejes), en píxeles; en Moffat, el σ de una gaussiana del mismo FWHM."""
        return self.fwhm / FWHM_FACTOR if self.ok else float("nan")

    @property
    def fwhm(self) -> float:
        return math.sqrt(self.fwhm_x * self.fwhm_y) if self.ok else float("nan")

    @property
    def fwhm_x(self) -> float:
        """FWHM a lo largo del primer eje (x en la gaussiana alineada)."""
        return self._axis_fwhm(self.sx)

    @property
    def fwhm_y(self) -> float:
        return self._axis_fwhm(self.sy)

    @property
    def sigma_a(self) -> float:
        """σ equivalente a lo largo de cada eje (para dibujar las elipses)."""
        return self.fwhm_x / FWHM_FACTOR

    @property
    def sigma_b(self) -> float:
        return self.fwhm_y / FWHM_FACTOR

    @property
    def ellipticity(self) -> float:
        if not self.ok:
            return float("nan")
        a, b = max(self.sx, self.sy), min(self.sx, self.sy)
        return 1.0 - b / a

    def model(self, x, y):
        return _eval(self.model_name, self._params(), np.asarray(x, float), np.asarray(y, float))

    def _params(self):
        if self.model_name == "moffat":
            return np.array([self.amp, self.x0, self.y0, self.sx, self.sy, self.theta, self.beta, self.bg])
        if self.model_name == "gauss_rot":
            return np.array([self.amp, self.x0, self.y0, self.sx, self.sy, self.theta, self.bg])
        return np.array([self.amp, self.x0, self.y0, self.sx, self.sy, self.bg])


def _eval(name: str, p, x, y):
    """Valor del modelo en los puntos (x, y)."""
    if name == "gauss":
        A, x0, y0, sx, sy, B = p
        return B + A * np.exp(-((x - x0) ** 2 / (2 * sx * sx) + (y - y0) ** 2 / (2 * sy * sy)))
    if name == "gauss_rot":
        A, x0, y0, sa, sb, th, B = p
        c, s = math.cos(th), math.sin(th)
        u, v = (x - x0) * c + (y - y0) * s, -(x - x0) * s + (y - y0) * c
        return B + A * np.exp(-(u * u / (2 * sa * sa) + v * v / (2 * sb * sb)))
    A, x0, y0, aa, ab, th, beta, B = p
    c, s = math.cos(th), math.sin(th)
    u, v = (x - x0) * c + (y - y0) * s, -(x - x0) * s + (y - y0) * c
    return B + A * (1.0 + u * u / (aa * aa) + v * v / (ab * ab)) ** (-beta)


def _fit_generic(name: str, p0, x, y, v, oversample: int, max_iter: int = 80):
    """Levenberg–Marquardt con jacobiano numérico; el modelo se promedia en una rejilla dentro de cada píxel."""
    if oversample > 1:
        o = (np.arange(oversample) + 0.5) / oversample - 0.5
        ox, oy = np.meshgrid(o, o)
        X = (x[:, None] + ox.ravel()[None, :])
        Y = (y[:, None] + oy.ravel()[None, :])

        def f(p):
            return _eval(name, p, X, Y).mean(axis=1)
    else:
        def f(p):
            return _eval(name, p, x, y)

    def clamp(q):
        q = q.copy()
        q[3], q[4] = max(abs(q[3]), 0.2), max(abs(q[4]), 0.2)
        if name == "moffat":
            q[6] = min(max(q[6], 1.01), 20.0)
        return q

    p = clamp(np.asarray(p0, float))
    r = v - f(p)
    cost = float(r @ r)
    lam = 1e-3
    it = 0
    for it in range(1, max_iter + 1):
        J = np.empty((v.size, p.size))
        f0 = v - r
        for k in range(p.size):
            h = 1e-5 * max(abs(p[k]), 1e-2)
            q = p.copy()
            q[k] += h
            J[:, k] = (f(q) - f0) / h
        JTJ, g = J.T @ J, J.T @ r
        improved = False
        step = np.zeros_like(p)
        for _ in range(12):
            try:
                step = np.linalg.solve(JTJ + lam * np.diag(np.diag(JTJ) + 1e-12), g)
            except np.linalg.LinAlgError:
                lam *= 10
                continue
            q = clamp(p + step)
            r2 = v - f(q)
            c2 = float(r2 @ r2)
            if c2 < cost:
                p, r, cost = q, r2, c2
                lam = max(lam / 3, 1e-9)
                improved = True
                break
            lam *= 4
        if not improved or float(np.max(np.abs(step) / (np.abs(p) + 1e-9))) < 1e-7:
            break
    return p, cost, it


def _model_jac(p, x, y):
    A, x0, y0, sx, sy, B = p
    dx, dy = x - x0, y - y0
    e = np.exp(-(dx * dx / (2 * sx * sx) + dy * dy / (2 * sy * sy)))
    f = B + A * e
    J = np.empty((x.size, 6))
    J[:, 0] = e
    J[:, 1] = A * e * dx / (sx * sx)
    J[:, 2] = A * e * dy / (sy * sy)
    J[:, 3] = A * e * dx * dx / sx ** 3
    J[:, 4] = A * e * dy * dy / sy ** 3
    J[:, 5] = 1.0
    return f, J


def fit_star(img: np.ndarray, x0: int = 0, y0: int = 0, mask: Optional[np.ndarray] = None,
             max_iter: int = 60, model: str = "gauss", oversample: int = 1) -> StarFit:
    """Ajusta el modelo a ``img`` (la región recortada); ``x0, y0`` es la esquina de la región en la imagen.

    ``mask`` (booleana, del tamaño de ``img``) limita los píxeles que se usan (regiones circulares o elípticas).
    ``model``: ``gauss``, ``gauss_rot`` o ``moffat``. ``oversample`` > 1 integra el modelo sobre cada píxel.
    """
    a = np.asarray(img, dtype=np.float64)
    h, w = a.shape
    if h < 3 or w < 3:
        return StarFit(False, message="la región es demasiado pequeña (al menos 3 × 3 píxeles)")
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    use = np.isfinite(a)
    if mask is not None:
        use &= mask
    if use.sum() < 7:
        return StarFit(False, message="la región tiene muy pocos píxeles válidos")
    x, y, v = xx[use], yy[use], a[use]
    # Arranque con momentos
    B = float(np.percentile(v, 10))
    wv = np.clip(v - B, 0, None)
    S = wv.sum()
    if S <= 0:
        return StarFit(False, message="no hay una estrella en la región (todo es fondo)")
    cx, cy = float((wv * x).sum() / S), float((wv * y).sum() / S)
    sx = math.sqrt(max(0.25, float((wv * (x - cx) ** 2).sum() / S)))
    sy = math.sqrt(max(0.25, float((wv * (y - cy) ** 2).sum() / S)))
    A = float(v.max() - B)
    ipk = int(np.argmax(v))
    cx, cy = 0.5 * (cx + x[ipk]), 0.5 * (cy + y[ipk])
    p = np.array([A, cx, cy, min(sx, w / 2), min(sy, h / 2), B])
    if model != "gauss" or oversample > 1:
        return _finish_generic(model, p, x, y, v, x0, y0, w, h, oversample, max_iter)
    lam = 1e-3
    f, J = _model_jac(p, x, y)
    r = v - f
    cost = float(r @ r)
    it = 0
    for it in range(1, max_iter + 1):
        JTJ = J.T @ J
        g = J.T @ r
        improved = False
        for _ in range(12):
            Hm = JTJ + lam * np.diag(np.diag(JTJ) + 1e-12)
            try:
                step = np.linalg.solve(Hm, g)
            except np.linalg.LinAlgError:
                lam *= 10
                continue
            q = p + step
            q[3] = max(abs(q[3]), 0.2)
            q[4] = max(abs(q[4]), 0.2)
            f2, J2 = _model_jac(q, x, y)
            r2 = v - f2
            c2 = float(r2 @ r2)
            if c2 < cost:
                p, f, J, r, cost = q, f2, J2, r2, c2
                lam = max(lam / 3, 1e-9)
                improved = True
                break
            lam *= 4
        if not improved or float(np.max(np.abs(step) / (np.abs(p) + 1e-9))) < 1e-7:
            break
    A, cx, cy, sx, sy, B = p
    res = StarFit(True, x0 + cx, y0 + cy, A, B, abs(sx), abs(sy), math.sqrt(cost / max(1, v.size - 6)), it)
    if A <= 0:
        res.ok = False
        res.message = "el ajuste no encontró una estrella (amplitud negativa)"
    elif not (-0.5 <= cx <= w - 0.5 and -0.5 <= cy <= h - 0.5):
        res.ok = False
        res.message = "el centro quedó fuera de la región: encierra mejor la estrella"
    elif max(sx, sy) > max(w, h):
        res.ok = False
        res.message = "la estrella es más grande que la región: dibuja una región más amplia"
    return res


def _finish_generic(model, p, x, y, v, x0, y0, w, h, oversample, max_iter) -> StarFit:
    A, cx, cy, sx, sy, B = p
    if model == "gauss":
        q0 = p
    elif model == "gauss_rot":
        q0 = np.array([A, cx, cy, sx, sy, 0.0, B])
    else:  # Moffat con β = 3: α = FWHM / (2√(2^(1/3) − 1))
        k = FWHM_FACTOR / (2 * math.sqrt(2 ** (1 / 3) - 1))
        q0 = np.array([A, cx, cy, sx * k, sy * k, 0.0, 3.0, B])
    q, cost, it = _fit_generic(model, q0, x, y, v, max(1, int(oversample)), max_iter + 20)
    res = StarFit(True, model_name=model, oversample=max(1, int(oversample)), iterations=it)
    res.amp, res.bg = float(q[0]), float(q[-1])
    cx, cy = float(q[1]), float(q[2])
    res.x0, res.y0 = x0 + cx, y0 + cy
    res.sx, res.sy = abs(float(q[3])), abs(float(q[4]))
    if model != "gauss":
        th = float(q[5])
        if res.sy > res.sx:  # el primer eje es el mayor
            res.sx, res.sy, th = res.sy, res.sx, th + math.pi / 2
        res.theta = (th + math.pi / 2) % math.pi - math.pi / 2
    if model == "moffat":
        res.beta = float(q[6])
    res.rms = math.sqrt(cost / max(1, v.size - q.size))
    if res.amp <= 0:
        res.ok, res.message = False, "el ajuste no encontró una estrella (amplitud negativa)"
    elif not (-0.5 <= cx <= w - 0.5 and -0.5 <= cy <= h - 0.5):
        res.ok, res.message = False, "el centro quedó fuera de la región: encierra mejor la estrella"
    elif max(res.sigma_a, res.sigma_b) > max(w, h):
        res.ok, res.message = False, "la estrella es más grande que la región: dibuja una región más amplia"
    return res


def local_background(a: np.ndarray, cell: int = 32) -> tuple[np.ndarray, np.ndarray]:
    """Fondo (mediana) y ruido (desviación robusta) en celdas de ``cell`` píxeles, interpolados a toda la imagen."""
    h, w = a.shape
    ny, nx = max(1, -(-h // cell)), max(1, -(-w // cell))
    cy = (np.arange(ny) + 0.5) * cell - 0.5
    cx = (np.arange(nx) + 0.5) * cell - 0.5
    yy, xx = np.arange(h), np.arange(w)

    def up(g):  # de los centros de las celdas a cada píxel, interpolando en x y en y
        rows = np.array([np.interp(xx, cx, g[j]) for j in range(ny)])
        return np.array([np.interp(yy, cy, rows[:, i]) for i in range(w)]).T

    def cells(img, f):
        return np.array([[f(img[j * cell:(j + 1) * cell, i * cell:(i + 1) * cell].ravel()) for i in range(nx)]
                         for j in range(ny)])

    bg = up(cells(a, lambda c: float(np.median(c))))
    # El ruido se mide después de quitar el fondo: si no, la pendiente del halo dentro de una celda contaría como ruido.
    res = a - bg
    sd = cells(res, lambda c: 1.4826 * float(np.median(np.abs(c - np.median(c)))))
    gsd = float(np.median(sd)) or 1.0
    sd = np.maximum(sd, 0.5 * gsd)  # una celda casi plana (saturada) no baja el umbral a cero
    return bg, up(sd)


SHARP_MIN = 0.1  # vecinos/pico por debajo de esto: un píxel suelto (caliente o rayo cósmico), no una estrella


def find_stars(img: np.ndarray, k_sigma: float = 5.0, box: int = 7, with_rejected: bool = False):
    """Picos que sobresalen ``k_sigma`` desviaciones robustas del fondo: arreglo de (x, y, pico sobre el fondo).

    Se ignoran los píxeles sueltos: en una estrella los cuatro píxeles vecinos del pico también tienen luz (con un FWHM
    de 1,5 px, un 30 % del pico); en un píxel caliente o un rayo cósmico quedan en el fondo. Con ``with_rejected``
    devuelve también cuántos se ignoraron.
    """
    a = np.asarray(img, dtype=np.float64)
    good = np.isfinite(a)
    gmed = float(np.median(a[good]))
    b = np.where(good, a, gmed)
    # Fondo y ruido locales (por celdas): en el halo de una estrella brillante el fondo sube, y con un umbral de toda
    # la imagen el ruido del halo pasaría por cientos de estrellas.
    med, sd = local_background(b)
    r = box // 2
    pad = np.pad(b, r, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, (box, box))
    mx = win.max(axis=(2, 3))
    peaks = (b == mx) & (b > med + k_sigma * sd)
    ys, xs = np.nonzero(peaks)
    n_sharp = 0
    if xs.size:
        p1 = np.pad(b, 1, mode="edge")
        m0 = med[ys, xs]
        neigh = (p1[ys, xs + 1] + p1[ys + 2, xs + 1] + p1[ys + 1, xs] + p1[ys + 1, xs + 2]) / 4.0 - m0
        keep = neigh >= SHARP_MIN * (b[ys, xs] - m0)
        n_sharp = int(np.count_nonzero(~keep))
        ys, xs = ys[keep], xs[keep]
    out = np.column_stack([xs, ys, b[ys, xs] - med[ys, xs]]) if xs.size else np.zeros((0, 3))
    out = out[np.argsort(-out[:, 2])] if len(out) else out
    return (out, n_sharp) if with_rejected else out


@dataclass
class StarTable:
    fits: list  # StarFit de cada estrella medida
    rejected: dict  # motivo → cuántas
    n_found: int = 0
    n_hot: int = 0  # píxeles sueltos (calientes o rayos cósmicos) que no se tomaron por estrellas

    @property
    def fwhm(self) -> np.ndarray:
        return np.array([f.fwhm for f in self.fits])


def measure_all(img: np.ndarray, model: str = "gauss", oversample: int = 3, k_sigma: float = 5.0,
                saturation: Optional[float] = None, radius: int = 0, max_stars: int = 400,
                progress=None) -> StarTable:
    """Detecta y mide todas las estrellas útiles de una imagen (el método de promediar muchas estrellas).

    Se descartan: las saturadas (pico ≥ 95 % de ``saturation``, o del máximo de la imagen si no se da), las que tienen
    otra estrella a menos de 2,5 radios, las que caen en el halo de una mucho más brillante, las del borde y los ajustes
    que fallan o salen con elipticidad mayor que 0,5.
    """
    a = np.asarray(img, dtype=np.float64)
    h, w = a.shape
    pk, n_hot = find_stars(a, k_sigma, with_rejected=True)
    rej = {"saturada": 0, "vecina": 0, "halo": 0, "borde": 0, "ajuste": 0}
    if not len(pk):
        return StarTable([], rej, 0, n_hot)
    top = float(np.nanmax(a))
    sat = saturation * 0.95 if saturation else top * 0.999  # sin nivel en la cabecera: solo las de pico plano en el máximo

    def saturated(x, y):
        if a[y, x] < sat:
            return False
        if saturation:
            return True
        win = a[max(0, y - 1):y + 2, max(0, x - 1):x + 2]
        return int(np.count_nonzero(win >= sat)) >= 3  # un pico recortado es plano
    if not radius:  # radio de la caja según el ancho típico: un ajuste rápido a las 10 más brillantes no saturadas
        trial = []
        for x, y, amp in pk[:30]:
            x, y = int(x), int(y)
            if saturated(x, y) or not (8 <= x < w - 8 and 8 <= y < h - 8):
                continue
            f = fit_star(a[y - 7:y + 8, x - 7:x + 8], x - 7, y - 7)
            if f.ok and f.fwhm < 12:
                trial.append(f.fwhm)
            if len(trial) >= 10:
                break
        radius = int(np.clip(round(2.5 * (np.median(trial) if trial else 3.0)), 4, 25))
    sep = 2.5 * radius
    fits = []
    for i, (x, y, amp) in enumerate(pk):
        if len(fits) >= max_stars:
            break
        x, y = int(x), int(y)
        if saturated(x, y):
            rej["saturada"] += 1
            continue
        if not (radius <= x < w - radius and radius <= y < h - radius):
            rej["borde"] += 1
            continue
        d = np.hypot(pk[:, 0] - x, pk[:, 1] - y)
        others = (d > 0.5)
        if np.any(others & (d < sep)):
            rej["vecina"] += 1
            continue
        bright = others & (pk[:, 2] > 20 * amp)  # halo: dentro de un radio que crece con el brillo de la vecina
        if np.any(bright & (d < sep * np.sqrt(pk[:, 2] / max(amp, 1e-9)) / 3)):
            rej["halo"] += 1
            continue
        cut = a[y - radius:y + radius + 1, x - radius:x + radius + 1]
        yy, xx = np.mgrid[-radius:radius + 1, -radius:radius + 1]
        f = fit_star(cut, x - radius, y - radius, mask=xx * xx + yy * yy <= radius * radius, model=model,
                     oversample=oversample)
        if not f.ok or not np.isfinite(f.fwhm) or f.fwhm > radius * 1.6 or f.ellipticity > 0.5:
            rej["ajuste"] += 1
            continue
        fits.append(f)
        if progress and i % 10 == 0:
            progress(i, len(pk))
    return StarTable(fits, rej, int(len(pk)), n_hot)


def radial_profile(img: np.ndarray, fit: StarFit, x0: int = 0, y0: int = 0, step: float = 0.5,
                   mask: Optional[np.ndarray] = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Perfil radial alrededor del centro ajustado: (radio de cada píxel, valor) y (radios, promedio por anillo)."""
    a = np.asarray(img, dtype=np.float64)
    h, w = a.shape
    yy, xx = np.mgrid[0:h, 0:w]
    rr = np.hypot(xx + x0 - fit.x0, yy + y0 - fit.y0)
    use = np.isfinite(a) if mask is None else (np.isfinite(a) & mask)
    r, v = rr[use], a[use]
    if r.size == 0:
        return r, v, np.zeros((0, 2))
    edges = np.arange(0, r.max() + step, step)
    idx = np.digitize(r, edges) - 1
    prof = [((edges[i] + edges[i + 1]) / 2, float(np.mean(v[idx == i]))) for i in range(len(edges) - 1) if np.any(idx == i)]
    return r, v, np.array(prof)
