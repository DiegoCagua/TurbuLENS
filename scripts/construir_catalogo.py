# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
"""Construye el catálogo de estrellas que usa la escala de placa por astrometría.

Fuente: AT-HYG v3.2 (Augmented Tycho-HYG, https://github.com/astronexus/ATHYG-Database, CC BY-SA 4.0), con
posiciones de Tycho-2 y Gaia DR3. Uso::

    git clone --depth 1 https://github.com/astronexus/ATHYG-Database
    python scripts/construir_catalogo.py ATHYG-Database/data

Escribe ``turbulens/data/catalogo_estrellas.npz`` (las 2,55 millones de estrellas: declinación ordenada en
microgrados, guardada como diferencias; ascensión recta en microgrados; magnitud en décimas desde −2) y
``turbulens/data/estrellas_con_nombre.json`` (nombre propio o designación de Bayer, para elegir la estrella).
"""
import gzip
import json
import os
import sys

import numpy as np
import pandas as pd

GREEK = {"Alp": "α", "Bet": "β", "Gam": "γ", "Del": "δ", "Eps": "ε", "Zet": "ζ", "Eta": "η", "The": "θ", "Iot": "ι",
         "Kap": "κ", "Lam": "λ", "Mu": "μ", "Nu": "ν", "Xi": "ξ", "Omi": "ο", "Pi": "π", "Rho": "ρ", "Sig": "σ",
         "Tau": "τ", "Ups": "υ", "Phi": "φ", "Chi": "χ", "Psi": "ψ", "Ome": "ω"}
SUP = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def bayer_label(b, con):
    if not isinstance(b, str) or not isinstance(con, str):
        return ""
    base, _, num = b.partition("-")
    g = GREEK.get(base, base)
    return f"{g}{num.translate(SUP)} {con}"


def main(src):
    hdr = gzip.open(os.path.join(src, "athyg_v32-1.csv.gz"), "rt").readline().strip().split(",")
    cols = ["ra", "dec", "mag", "proper", "bayer", "con", "hip", "pm_ra", "pm_dec"]
    parts = [pd.read_csv(os.path.join(src, "athyg_v32-1.csv.gz"), usecols=cols, low_memory=False),
             pd.read_csv(os.path.join(src, "athyg_v32-2.csv.gz"), header=None, names=hdr, usecols=cols,
                         low_memory=False)]
    cat = pd.concat(parts, ignore_index=True)
    cat = cat[(cat["proper"] != "Sol")].dropna(subset=["ra", "dec", "mag"])
    ra = cat["ra"].to_numpy() * 15.0
    dec = cat["dec"].to_numpy()
    mag = cat["mag"].to_numpy()
    o = np.argsort(dec, kind="stable")
    dec_u = np.round(dec[o] * 1e6).astype(np.int64)
    out = os.path.join(os.path.dirname(__file__), "..", "turbulens", "data")
    # Movimiento propio (mas/año, μα·cos δ y μδ) solo de las estrellas que se mueven más de 20 mas/año: en 25 años
    # son más de 0,5″. Las posiciones del catálogo son de la época J2000.
    pmra = np.nan_to_num(cat["pm_ra"].to_numpy()[o])
    pmdec = np.nan_to_num(cat["pm_dec"].to_numpy()[o])
    fast = np.nonzero(np.hypot(pmra, pmdec) > 20)[0]
    np.savez_compressed(os.path.join(out, "catalogo_estrellas.npz"),
                        dec=np.diff(dec_u, prepend=0).astype(np.int32),
                        ra=np.round(ra[o] * 1e6).astype(np.int32),
                        mag=np.clip(np.round((mag[o] + 2.0) * 10), 0, 255).astype(np.uint8),
                        pm_idx=fast.astype(np.int32),
                        pm_ra=np.clip(np.round(pmra[fast]), -32767, 32767).astype(np.int16),
                        pm_dec=np.clip(np.round(pmdec[fast]), -32767, 32767).astype(np.int16),
                        fuente=np.array("AT-HYG v3.2 (Tycho-2 y Gaia DR3), CC BY-SA 4.0; posiciones J2000"))
    named = []
    for r in cat[(cat["proper"].notna()) | ((cat["bayer"].notna()) & (cat["mag"] <= 5.0))].itertuples():
        b = bayer_label(r.bayer, r.con)
        name = r.proper if isinstance(r.proper, str) else ""
        label = f"{name} ({b})" if name and b else (name or b)
        if label:
            pmra_ = 0.0 if not np.isfinite(r.pm_ra) else float(r.pm_ra)
            pmdec_ = 0.0 if not np.isfinite(r.pm_dec) else float(r.pm_dec)
            named.append([label, round(r.ra * 15.0, 6), round(r.dec, 6), round(float(r.mag), 2), round(pmra_, 1),
                          round(pmdec_, 1)])
    named.sort(key=lambda x: x[0].lower())
    with open(os.path.join(out, "estrellas_con_nombre.json"), "w", encoding="utf-8") as fh:
        json.dump(named, fh, ensure_ascii=False, separators=(",", ":"))
    print(len(dec_u), "estrellas;", len(named), "con nombre")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "ATHYG-Database/data")
