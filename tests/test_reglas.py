from datetime import date

import pytest

from bf import reglas as R
from bf.modelo import nuevo


def empresa(**cambios) -> dict:
    e = nuevo()
    e["situacion"] = "primera"
    e["empresa"].update(ruc="20999999906", fecha_inscripcion="2019-05-10")
    e["ingresos_2024"]["manual"] = cambios.pop("ingresos", None)
    e["empresa"].update({k: v for k, v in cambios.items() if k in e["empresa"]})
    e.update({k: v for k, v in cambios.items() if k in e and k not in e["empresa"]})
    return e


@pytest.mark.parametrize("monto,periodo", [
    (0, "2026/11"), (51_500, "2026/11"), (51_500.01, "2026/09"), (128_750, "2026/09"), (128_751, "2026/07"),
    (257_500, "2026/07"), (257_501, "2025/12"), (515_000, "2025/12"), (515_001, "2025/10"), (9_000_000, "2025/10")])
def test_tramos(monto, periodo, hoy):
    assert R.que_me_toca(empresa(ingresos=monto), hoy)["periodo"] == periodo


@pytest.mark.parametrize("inscripcion,periodo", [
    ("2025-01-01", "2026/11"), ("2026-11-30", "2026/11"), ("2026-12-01", "2026/12"), ("2027-02-15", "2027/02")])
def test_empresas_nuevas(inscripcion, periodo, hoy):
    assert R.que_me_toca(empresa(fecha_inscripcion=inscripcion), hoy)["periodo"] == periodo


def test_reactivada_cuenta_desde_la_reactivacion(hoy):
    assert R.que_me_toca(empresa(fecha_inscripcion="2010-01-01", fecha_activacion="2026-12-10"), hoy)["periodo"] == "2026/12"


def test_sin_declaraciones_de_2024(hoy):
    assert R.que_me_toca(empresa(sin_declaraciones_2024=True), hoy)["periodo"] == "2026/11"


def test_pide_lo_que_falta(hoy):
    assert "ingresos netos de 2024" in R.que_me_toca(empresa(), hoy)["falta"]
    assert "ya declaró" in R.que_me_toca(empresa(situacion=""), hoy)["falta"]


def test_vencimientos_oficiales_y_regla():
    oficiales = R.PARAMETROS["vencimientos_oficiales"]
    assert R.vencimiento("2025/10", "20999999906") == date(2025, 11, 21)
    assert R.vencimiento("2026/11", "20999999990") == date(2026, 12, 17)
    assert R.vencimiento("2026/11", "20999999990", True) == date(2026, 12, 28)
    distintos = []
    for periodo in list(oficiales):
        tabla = oficiales.pop(periodo)
        if [f.isoformat() for f in R.fechas_vencimiento(periodo)[0]] != tabla:
            distintos.append(periodo)
        oficiales[periodo] = tabla
    assert distintos == ["2019/11"]  # en 2019 el cronograma empezaba un día antes


def test_ingresos_usa_la_suma_mayor():
    ing = {"fv710": {"461": 100.0, "475": 50.0}, "rer": 25.0,
           "fv621": {"01": {"100": 90.0, "102": 10.0, "301": 200.0}, "02": {"105": 5.0, "301": 1.0}}}
    r = R.calcular_ingresos(ing)
    assert r["sumas"] == {"anual": 175.0, "ventas": 85.0, "ingresos_netos": 201.0}
    assert (r["usada"], r["monto"]) == ("ingresos_netos", 201.0)
    assert R.calcular_ingresos({**ing, "manual": 5.0})["monto"] == 5.0


def test_correccion_antes_y_despues_del_vencimiento():
    e = empresa(situacion="error", periodo_anterior="2026/11", orden_anterior="1")
    assert R.que_me_toca(e, date(2026, 12, 20))["tipo"] == "sustitutoria"
    assert R.que_me_toca(e, date(2026, 12, 29))["tipo"] == "rectificatoria"


def test_actualizacion_usa_el_mes_del_formato(hoy):
    e = empresa(situacion="cambio", fecha_cambio="2026-10-20", fecha_comunicacion="2026-11-05")
    r = R.que_me_toca(e, hoy)
    assert (r["periodo"], r["tipo"]) == ("2026/11", "actualizacion")
    assert r["segura"] < r["limite"]


def test_dias_habiles_saltan_feriados():
    assert R.sumar_habiles(date(2026, 12, 24), 1) == date(2026, 12, 28)
    assert R.sumar_habiles(date(2026, 4, 1), 1) == date(2026, 4, 6)  # Semana Santa


def test_periodo_a_mano_manda_y_avisa(hoy):
    r = R.que_me_toca(empresa(ingresos=100_000, periodo_manual="2026/07"), hoy)
    assert r["periodo"] == "2026/07" and "2026/09" in r["avisos"][0]


def test_obligada_antes_de_2025(hoy):
    assert R.tramo_anterior({"2021": 6_000_000})["periodo"] == "2022/05"
    assert R.tramo_anterior({"2021": 100}) is None
    assert R.que_me_toca(empresa(obligada_antes=True, periodo_anterior_2025="2022/05"), hoy)["periodo"] == "2022/05"


def test_multa_y_ruc():
    assert R.multa(date(2026, 8, 20)) == {"anio": 2026, "uit": 5500, "min": 27500, "max": 275000}
    assert R.multa(date(2027, 1, 20))["min"] == 28500  # D.S. 325-2026-EF
    assert R.multa(date(2040, 1, 20))["uit"] is None  # hasta que se publique la UIT de ese año
    assert R.ruc_valido("20999999906") and not R.ruc_valido("20999999907") and not R.ruc_valido("123")


def test_porcentajes_con_tres_decimales():
    assert R.porcentajes([1000, 500]) == [66.667, 33.333]
