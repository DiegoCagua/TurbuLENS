# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
"""Equipos del Observatorio Astronómico Nacional (botón «Dispositivos (OAN y propios)» de Parámetros).

Con un telescopio, una cámara y una máscara se llenan D, B y la escala de placa:

    escala (″/px) = 206,265 × píxel (µm) ÷ focal (mm)

En las cámaras de fotos y los celulares (Nikon, Canon) el píxel que vale es el **efectivo**: el ancho del sensor
dividido entre el ancho del video, porque la cámara reduce la imagen completa del sensor al tamaño del video.
Las cámaras astronómicas (QHY, SBIG) graban con los píxeles reales del sensor.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Telescope:
    key: str
    name: str
    aperture_mm: float
    focal_mm: float
    note: str = ""

    @property
    def f_ratio(self) -> float:
        return self.focal_mm / self.aperture_mm


@dataclass(frozen=True)
class Camera:
    key: str
    name: str
    sensor_w_mm: float
    sensor_h_mm: float
    width_px: int  # resolución de foto (sensor completo)
    height_px: int
    video: bool  # True: cámara de fotos o celular, que reduce la imagen del sensor al grabar video
    video_widths: tuple = ()
    note: str = ""

    @property
    def pixel_um(self) -> float:
        return self.sensor_w_mm * 1000.0 / self.width_px

    def effective_pixel_um(self, video_width: Optional[int] = None) -> float:
        """El píxel de la imagen que se mide: el del sensor, o el efectivo si la cámara reduce el sensor en video."""
        if self.video:
            w = video_width or (self.video_widths[0] if self.video_widths else self.width_px)
            return self.sensor_w_mm * 1000.0 / w
        return self.pixel_um


@dataclass(frozen=True)
class Mask:
    key: str
    name: str
    D_cm: Optional[float]
    B_cm: Optional[float]
    note: str = ""


TELESCOPES = [
    Telescope("8se", "Celestron NexStar 8SE", 203.2, 2032.0,
              "Schmidt-Cassegrain de 8 pulgadas, f/10. Es el telescopio de las mediciones del grupo."),
    Telescope("cpc925", "Celestron CPC 9.25″", 235.0, 2350.0,
              "Schmidt-Cassegrain de 9,25 pulgadas, f/10. En el OAN se usa con la SBIG ST-402ME."),
    Telescope("meade10", "Meade 10″ (LX200)", 254.0, 2500.0,
              "Schmidt-Cassegrain de 10 pulgadas, f/10. En el OAN se usa con la Nikon D5600, la Canon T5i o la "
              "QHY174M-GPS. Comprueba la focal en la etiqueta del tubo: con un reductor f/6,3 es de unos 1600 mm."),
    Telescope("cge11", "Celestron CGE Pro 1100 (11″)", 279.4, 2800.0,
              "Schmidt-Cassegrain de 11 pulgadas, f/10. En el OAN se usa con la SBIG ST-2000XM."),
    Telescope("cge11r", "Celestron CGE Pro 1100 + reductor f/6,3", 279.4, 1801.0,
              "Con el reductor f/6,3 del OAN. Focal efectiva medida con astrometría de 13 estrellas (Tycho-2/Gaia): "
              "1,6945″/px con la SBIG ST-2000XM en binning 2 × 2, es decir 1801 mm (f/6,4)."),
]

CAMERAS = [
    Camera("d5600", "Nikon D5600", 23.5, 15.6, 6000, 4000, True, (1920, 1280),
           "APS-C de 24 Mpx. En video Full HD reduce los 6000 px del sensor a 1920 px."),
    Camera("t5i", "Canon T5i (700D)", 22.3, 14.9, 5184, 3456, True, (1920, 1280),
           "APS-C de 18 Mpx. En video Full HD reduce los 5184 px del sensor a 1920 px."),
    Camera("qhy174", "QHY174M-GPS", 11.25, 7.03, 1920, 1200, False, (),
           "Cámara astronómica monocromática (sensor Sony IMX174, píxeles de 5,86 µm). Graba con los píxeles reales."),
    Camera("st402", "SBIG ST-402ME", 6.885, 4.59, 765, 510, False, (),
           "CCD monocromática (Kodak KAF-0402ME, 765 × 510 píxeles de 9 µm). En el OAN se usa con filtros BVI y con "
           "el espectrógrafo DSS-7."),
    Camera("st2000", "SBIG ST-2000XM", 11.84, 8.88, 1600, 1200, False, (),
           "CCD monocromática (Kodak KAI-2020M, 1600 × 1200 píxeles de 7,4 µm)."),
]

# Montajes del OAN: el telescopio con cada cámara con la que se usa.
MONTAGES = [
    ("8se", "d5600"),
    ("cpc925", "st402"),
    ("meade10", "d5600"),
    ("meade10", "t5i"),
    ("meade10", "qhy174"),
    ("cge11", "st2000"),
]

MASKS = [
    Mask("grupo8", "Del grupo · 4,2 / 14,4 cm", 4.2, 14.4, "Orificios de 4,2 cm separados 14,4 cm entre centros."),
    Mask("protocolo8", "Protocolo 8″ · 2,5 / 14 cm", 2.5, 14.0,
         "La del protocolo «Determina la nitidez del cielo nocturno» (ANDEAN ROAD, 2026): 2,5 cm y 14 cm."),
    Mask("propia", "Conservar D y B", None, None, "No cambia los valores de D y B que ya escribiste."),
]


def by_key(items, key):
    for it in items:
        if it.key == key:
            return it
    return None


def plate_scale(tel: Telescope, cam: Camera, video_width: Optional[int] = None) -> float:
    """Escala de placa en ″/px."""
    return 206.265 * cam.effective_pixel_um(video_width) / tel.focal_mm


# ---------------------------------------------------------------------------------------------- equipos propios
# Los equipos que agrega el usuario se guardan como JSON en la configuración («equipos/propios») y aparecen junto a
# los del OAN. Sus claves empiezan con «u:» para no chocar con las del OAN.

def custom_from_json(text: str) -> tuple[list, list, list]:
    import json

    try:
        data = json.loads(text or "{}")
    except (ValueError, TypeError):
        data = {}
    tels, cams, masks = [], [], []
    for t in data.get("telescopios", []):
        try:
            tels.append(Telescope(str(t["key"]), str(t["name"]), float(t["aperture_mm"]), float(t["focal_mm"]),
                                  "Telescopio propio."))
        except (KeyError, TypeError, ValueError):
            pass
    for c in data.get("camaras", []):
        try:
            w = int(c["width_px"])
            sw = float(c["sensor_w_mm"])
            vw = tuple(int(v) for v in c.get("video_widths", []) if int(v) > 0)
            cams.append(Camera(str(c["key"]), str(c["name"]), sw, float(c.get("sensor_h_mm", sw * 2 / 3)), w,
                               int(c.get("height_px", round(w * 2 / 3))), bool(c.get("video")), vw, "Cámara propia."))
        except (KeyError, TypeError, ValueError):
            pass
    for m in data.get("mascaras", []):
        try:
            masks.append(Mask(str(m["key"]), str(m["name"]), float(m["D_cm"]), float(m["B_cm"]), "Máscara propia."))
        except (KeyError, TypeError, ValueError):
            pass
    return tels, cams, masks


def custom_to_json(tels, cams, masks) -> str:
    import json

    return json.dumps({
        "telescopios": [{"key": t.key, "name": t.name, "aperture_mm": t.aperture_mm, "focal_mm": t.focal_mm} for t in tels],
        "camaras": [{"key": c.key, "name": c.name, "sensor_w_mm": c.sensor_w_mm, "sensor_h_mm": c.sensor_h_mm,
                     "width_px": c.width_px, "height_px": c.height_px, "video": c.video,
                     "video_widths": list(c.video_widths)} for c in cams],
        "mascaras": [{"key": m.key, "name": m.name, "D_cm": m.D_cm, "B_cm": m.B_cm} for m in masks],
    }, ensure_ascii=False)


def new_key(existing) -> str:
    keys = {x.key for x in existing}
    i = 1
    while f"u:{i}" in keys:
        i += 1
    return f"u:{i}"
