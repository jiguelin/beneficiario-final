"""Necesita un Postgres de prueba: BF_POSTGRES_PRUEBA=postgresql://... pytest"""
import os

import pytest

from bf.almacen import Almacen, CambioAjeno

URL = os.environ.get("BF_POSTGRES_PRUEBA")
pytestmark = pytest.mark.skipif(not URL, reason="sin base de prueba")


def test_guardar_leer_y_no_pisar(exp):
    a = Almacen(URL)
    a.crear_tablas()
    try:
        assert a.guardar(exp, "Ana", "Creó") == 1
        otra = a.uno(exp["id"])
        assert otra["empresa"] == exp["empresa"] and otra["version"] == 1
        otra["empresa"]["celular"] = "911111111"
        a.guardar(otra, "Luis", "Cambió celular")
        with pytest.raises(CambioAjeno):
            a.guardar(exp, "Ana")
        assert a.uno(exp["id"])["empresa"]["celular"] == "911111111"
        assert [m["autor"] for m in a.movimientos(exp["id"])] == ["Luis", "Ana"]
        assert exp["id"] in {f["id"] for f in a.todos()}
    finally:
        a.borrar(exp["id"], "Ana", "prueba")
    assert a.uno(exp["id"]) is None
