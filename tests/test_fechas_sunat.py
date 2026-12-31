"""Las fechas del Excel, como las trata la macro de SUNAT. Todo inventado.

La macro lee con Trim(celda.Value), exige dd/mm/aaaa (fValidarFecha) y vuelve a escribir la fecha cierta y la del formato como texto. Al generar
pasa dos veces por cada fila: una para validar y otra para escribir el archivo.
"""
import io
from datetime import date, timedelta

import openpyxl
import pytest

from bf import excel_sunat as X
from bf import lectores, paquete
from bf.modelo import fusionar, nuevo
from bf.reglas import que_me_toca

WINDOWS = {"d/MM/yyyy": "{0.day}/{0.month:02d}/{0.year}", "dd/MM/yyyy": "{0:%d/%m/%Y}", "d/M/yyyy": "{0.day}/{0.month}/{0.year}"}


def releida(texto: str):
    """celda.Value = "07/03/2016" en una celda con formato de fecha: Excel la entiende como mes/día. Con 25/05/2024 no puede, y queda como texto."""
    primero, segundo, anio = map(int, texto.split("/"))
    try:
        return date(anio, primero, segundo)
    except ValueError:
        return texto


def generar(valor, formato: str, windows: str, reescribe: bool) -> str:
    """Un clic en «Generar Archivos Planos»: lo que sale en el archivo, o ERROR."""
    leido = ""
    for pasada in ("validar", "escribir"):
        leido = valor if isinstance(valor, str) else WINDOWS[windows].format(valor)
        if pasada == "validar" and not (len(leido) == 10 and leido[2] == leido[5] == "/"):
            return "ERROR"
        if reescribe:
            valor = leido if formato == "@" else releida(leido)
    return leido


def test_la_imitacion_repite_lo_que_paso():
    assert generar(date(1990, 3, 5), "mm-dd-yy", "d/MM/yyyy", False) == "ERROR"  # el nacimiento que SUNAT rechazó
    assert generar("07/03/2016", "mm-dd-yy", "d/MM/yyyy", True) == "3/07/2016"  # 7 de marzo salía como 3 de julio, sin aviso
    assert generar("25/05/2024", "mm-dd-yy", "d/MM/yyyy", True) == "25/05/2024"


@pytest.mark.parametrize("windows", WINDOWS)
def test_todos_los_dias_del_anio_salen_bien(windows):
    for n in range(366):
        dia = date(2000, 1, 1) + timedelta(n)
        for reescribe in (False, True):
            assert generar(X._valor_celda(dia), "@", windows, reescribe) == f"{dia:%d/%m/%Y}"


def test_las_tres_fechas_del_excel(exp, hoy):
    exp["representante"]["nacimiento"] = "1990-03-05"
    for s in exp["socios"]:
        s.update(fecha_cierta="2016-03-07", fecha_formato="2026-10-05")
        if not s["es_rep"]:
            s["nacimiento"] = "1985-03-09"
    listo = paquete.excel_lleno(exp, que_me_toca(exp, hoy))
    hoja = openpyxl.load_workbook(io.BytesIO(listo), read_only=True)["BENEFICIARIOS"]
    vistas = []
    for fila in hoja["C8:AF11"]:
        for c in (fila[X.COLUMNAS.index(x)] for x in X.FECHAS):
            if c.value:
                assert isinstance(c.value, str) and c.number_format == "@" and c.fill.fgColor.rgb == "FFFFFFFF" and not c.protection.locked
                vistas += [generar(c.value, c.number_format, w, c.column_letter != "I") for w in WINDOWS]
    assert set(vistas) == {"05/03/1990", "09/03/1985", "07/03/2016", "05/10/2026"}


def test_advierte_si_la_pc_usa_mes_dia_anio(exp, hoy):
    listo = paquete.excel_lleno(exp, que_me_toca(exp, hoy))
    celda = openpyxl.load_workbook(io.BytesIO(listo), read_only=True)["BENEFICIARIOS"]["C2"]
    assert celda.value == "=" + X.AVISO_REGION and celda.font.color.rgb == "FFFF0000"
    assert max(len(t) for t in X.AVISO_REGION.split('"')) <= 255  # el máximo de Excel para un texto dentro de una fórmula


def test_no_entrega_un_excel_con_la_fecha_en_formato_de_fecha(exp, hoy, monkeypatch):
    toca = que_me_toca(exp, hoy)
    base, g, f = X.utilitario(), paquete.general(exp, toca), paquete.filas(exp)
    with monkeypatch.context() as m:
        m.setattr(X, "FECHA_EN_TEXTO", "94")
        malo = X.llenar(base["xlsm"], g, f)
    with pytest.raises(X.ErrorPlantilla, match="I8"):
        X.comprobar(malo, g, f)


def test_un_excel_anterior_con_la_fecha_volteada_avisa(exp, hoy, monkeypatch):
    toca = que_me_toca(exp, hoy)
    monkeypatch.setattr(X, "_valor_celda", lambda v: 45422 if isinstance(v, date) else v)  # 10/05/2024 como número, igual que lo deja la macro
    lectura = lectores.leer_excel_3800(X.llenar(X.utilitario()["xlsm"], paquete.general(exp, toca), paquete.filas(exp)))
    assert any("la fecha cierta dice 10/05/2024" in a and "05/10/2024" in a for a in lectura["avisos"])
    otro = nuevo()
    fusionar(otro, lectura, "excel")
    assert all(s["fecha_cierta"] == "2024-05-10" and "fecha_cierta" in s["pendientes"] for s in otro["socios"])


@pytest.mark.parametrize("celda, otra", [("45422", "2024-10-05"), ("45512", ""), ("45437", ""), ("25/05/2024", ""), ("07/03/2016", ""), ("", "")])
def test_cuando_una_fecha_puede_estar_volteada(celda, otra):
    assert lectores._al_reves(celda) == otra  # 08/08/2024 y 25/05/2024 no dan lugar a duda; las de texto están bien
