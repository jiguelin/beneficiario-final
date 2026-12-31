"""Un cliente nuevo ya declaró: ¿fue en el periodo que le tocaba? Todo inventado."""
from datetime import date

import pytest
from test_app import abrir, app  # noqa: F401

from bf import modelo
from bf.reglas import comprobar_periodo

HOY = date(2026, 12, 31)


def caso(periodo="2023/05", fecha="2023-06-20", inscripcion="2018-03-01", i2024=5_000_000, **anios):
    e = modelo.nuevo()
    e["empresa"].update(ruc="20999999906", razon_social="EJEMPLO S.A.C.", fecha_inscripcion=inscripcion)
    e["historial"] = [{"orden": "998877", "periodo": periodo, "fecha": fecha}]
    e["situacion"], e["ingresos_2024"]["manual"] = "sin_cambios", i2024
    e["ingresos_anio"] = {a[1:]: v for a, v in anios.items()}
    return e


@pytest.mark.parametrize("periodo, ingresos, nivel, dice", [
    ("2023/05", {}, "falta", "ingreso neto de 2022"),  # con 2024 no basta: antes la app decía «tocaba en 2025/10»
    ("2023/05", {"_2022": 1_380_001}, "bien", "Falta confirmar que en 2021 no pasó de S/ 2,200,000"),
    ("2023/05", {"_2021": 2_200_000, "_2022": 9_000_000}, "bien", "periodo que le tocaba"),
    ("2023/05", {"_2021": 2_200_001, "_2022": 9_000_000}, "mal", "2022/08"),
    ("2023/05", {"_2021": 100, "_2022": 1_380_000}, "mal", "2025/10"),
    ("2022/05", {"_2021": 4_400_001}, "bien", ""),
    ("2022/08", {"_2021": 4_400_000}, "bien", ""),
    ("2022/08", {}, "falta", "ingreso neto de 2021"),
    ("2025/10", {"_2021": 100, "_2022": 100}, "bien", ""),
    ("2025/10", {"_2022": 2_000_000}, "mal", "2023/05"),
    ("2025/10", {}, "bien", "en 2022 no pasó de S/ 1,380,000"),
    ("2019/11", {}, "falta", "PRICO")])
def test_el_periodo_que_le_tocaba(periodo, ingresos, nivel, dice):
    c = comprobar_periodo(caso(periodo, **ingresos), HOY)
    assert c["nivel"] == nivel and dice in c["texto"]


def test_plazo_empresa_nueva_y_actualizacion():
    assert "a tiempo" in comprobar_periodo(caso(), HOY)["plazo"] and "fuera de plazo" in comprobar_periodo(caso(fecha="2023-08-01"), HOY)["plazo"]
    assert comprobar_periodo(caso("2026/11", "2026-12-10", inscripcion="2025-02-01"), HOY)["nivel"] == "bien"
    e = caso()
    e["historial"][0]["tipo"] = "actualizacion"
    assert comprobar_periodo(e, HOY) is None and comprobar_periodo(modelo.nuevo(), HOY) is None


def test_los_fv621_cuentan_si_estan_los_doce():
    e = caso()
    e["meses_anio"] = {"2022": {f"{m:02d}": {"301": 50_000.0} for m in range(1, 12)}}
    assert comprobar_periodo(e, HOY)["nivel"] == "falta"
    e["meses_anio"]["2022"]["12"] = {"301": 50_000.0}
    assert comprobar_periodo(e, HOY)["nivel"] == "mal"
    e["ingresos_mano"] = {"2022": 2_000_000.0}  # lo escrito a mano manda
    assert comprobar_periodo(e, HOY)["nivel"] == "bien"


def test_se_ve_en_la_pantalla_y_se_completa_a_mano(app):  # noqa: F811
    abrir(app, caso(), "Qué me toca")
    assert any("Falta un dato para comprobar 2023/05" in m.value for m in app.markdown) and not any("tocaba" in w.value for w in app.warning)
    next(t for t in app.text_input if "Ingresos netos de 2022" in t.label).set_value("1,900,000").run()
    assert not app.exception and any("2023/05 coincide con sus ingresos" in m.value for m in app.markdown)
