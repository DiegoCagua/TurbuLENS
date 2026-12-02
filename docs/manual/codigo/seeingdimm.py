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
