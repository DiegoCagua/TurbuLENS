# SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
# Copyright (c) 2026 Diego Fernando Cagua Lozada y Fredy Esteban Cruz Ospina — TurbuLENS (https://github.com/DiegoCagua/TurbuLENS)
import os
import sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import tempfile

import pytest

# La configuración de TurbuLENS (QSettings) de las pruebas va a una carpeta temporal: así no se mezcla con la del
# usuario ni depende de lo que otra prueba haya guardado antes.
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="turbulens-config-")


@pytest.fixture(autouse=True)
def _no_save_prompt(monkeypatch):
    """En las pruebas no hay nadie que responda «¿Guardar el análisis?»: se descarta."""
    try:
        from turbulens.gui import widgets
    except Exception:  # sin PySide6
        return
    monkeypatch.setattr(widgets, "ask_save", lambda *a, **k: "descartar")
