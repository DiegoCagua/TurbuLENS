# Componentes de terceros

La licencia de TurbuLENS (PolyForm Noncommercial 1.0.0) cubre únicamente el código de TurbuLENS. Los ejecutables incluyen estos componentes, cada uno con su propia licencia, que no cambia:

| Componente | Licencia | Fuente |
|---|---|---|
| Qt 6 / PySide6 | LGPL v3 | https://www.qt.io · https://code.qt.io/cgit/pyside/pyside-setup.git |
| FFmpeg (a través de PyAV) | LGPL v2.1 o posterior | https://ffmpeg.org · https://github.com/PyAV-Org/PyAV |
| NumPy | BSD-3-Clause | https://numpy.org |
| Pillow | MIT-CMU (HPND) | https://python-pillow.org |
| openpyxl | MIT | https://foss.heptapod.net/openpyxl/openpyxl |
| pyfive 0.5.1 (incluido en `turbulens/_vendor/pyfive`, lector de NetCDF4/HDF5 para el modo Satélite) | BSD-3-Clause, © 2016 Jonathan J. Helmus y colaboradores (texto completo en `turbulens/_vendor/pyfive/LICENSE.txt`) | https://github.com/NCAS-CMS/pyfive |
| Natural Earth (costas, fronteras y divisiones internas en `turbulens/data/mapa_ne.npz`, simplificadas) | Dominio público | https://www.naturalearthdata.com |
| AT-HYG v3.2 de David Nash (catálogo de estrellas para la escala de placa, en versión compacta en `turbulens/data/catalogo_estrellas.npz` y `turbulens/data/estrellas_con_nombre.json`; construido con `scripts/construir_catalogo.py`). Reúne datos de Tycho-2 (ESA, 1997, ESA SP-1200), Hipparcos, Gaia DR3 (ESA/Gaia/DPAC) y el Catálogo de Estrellas Brillantes de Yale | CC BY-SA 4.0 (los dos archivos derivados se distribuyen con la misma licencia) | https://github.com/astronexus/ATHYG-Database |
| libxcb y xcb-util (solo Linux) | MIT/X11 | https://xcb.freedesktop.org |
| Python | PSF License | https://www.python.org |

Las bibliotecas LGPL se distribuyen como bibliotecas dinámicas separadas dentro del ejecutable, y pueden reemplazarse por otras versiones compatibles.
