"""Datos inventados para las pruebas. Aquí no hay ni debe haber datos de clientes."""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bf.ejemplo import empresa_ejemplo  # noqa: E402

HOY = date(2026, 12, 29)


@pytest.fixture
def hoy():
    return HOY


@pytest.fixture
def exp():
    """Empresa de ejemplo con el parentesco ya indicado: queda lista para generar."""
    e = empresa_ejemplo()
    e.pop("ejemplo")
    ana, luis = e["socios"]
    luis["tipo_acciones"] = "CON DERECHO A VOTO"
    luis["parientes"] = [{"socio": ana["id"], "relacion": "08", "fila": True}]
    return e
