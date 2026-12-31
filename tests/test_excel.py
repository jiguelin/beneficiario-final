import hashlib
import io
import re
import zipfile

import openpyxl
import pytest

from bf import excel_sunat as X
from bf import lectores, paquete
from bf.modelo import filas, fusionar, nuevo
from bf.parametros import PARAMETROS, PLANTILLAS
from bf.reglas import que_me_toca


@pytest.fixture(scope="module")
def base():
    return X.utilitario()


def celdas(xlsm: bytes, fila: int) -> dict:
    f, b = zipfile.ZipFile(io.BytesIO(xlsm)).open(X.HOJA_BF), b""
    while f'<row r="{fila + 1}"'.encode() not in b:
        b += f.read(1 << 16)
    x = b[b.index(f'<row r="{fila}"'.encode()):b.index(f'<row r="{fila + 1}"'.encode())].decode()
    return {m[1]: (m[2], m[3]) for m in re.finditer(r'<c r="([A-Z]+)\d+"(?: s="(\d+)")?(?: t="(\w+)")?', x)}


def test_llena_lo_mismo_que_lee(exp, hoy, base):
    toca = que_me_toca(exp, hoy)
    listo = paquete.excel_lleno(exp, toca)  # por dentro ya compara celda por celda
    lectura = lectores.leer_excel_3800(listo)
    assert lectura["empresa"]["ruc"] == exp["empresa"]["ruc"] and lectura["declarado"]["periodo"] == "2026/09"
    otro = nuevo()
    fusionar(otro, lectura, "excel")
    assert filas(otro) == filas(exp) and not otro["conflictos"]


def test_no_toca_macros_ni_estructura(exp, hoy, base):
    listo = paquete.excel_lleno(exp, que_me_toca(exp, hoy))
    a, b = zipfile.ZipFile(io.BytesIO(base["xlsm"])), zipfile.ZipFile(io.BytesIO(listo))
    assert a.namelist() == b.namelist()
    distintos = {n for n in a.namelist() if n != X.HOJA_BF and hashlib.sha256(a.read(n)).digest() != hashlib.sha256(b.read(n)).digest()}
    assert distintos <= {X.HOJA_GENERAL, X.TEXTOS, "xl/ctrlProps/ctrlProp1.xml", "xl/ctrlProps/ctrlProp2.xml", "xl/ctrlProps/ctrlProp3.xml", "xl/ctrlProps/ctrlProp4.xml"}
    assert "xl/vbaProject.bin" in a.namelist() and "xl/vbaProject.bin" not in distintos
    t = b.read(X.TEXTOS).decode()
    assert int(re.search(r'uniqueCount="(\d+)"', t)[1]) == len(re.findall(r"<si>|<si/>", t))


def test_celdas_que_van_en_plomo(exp, hoy):
    listo = paquete.excel_lleno(exp, que_me_toca(exp, hoy))
    rep, luis_indirecta = celdas(listo, 8), celdas(listo, 11)
    assert all(rep[c][0] == X.GRIS for c in ("H", "O", "R", "AA", "AF"))
    assert all(luis_indirecta[c][0] == X.GRIS for c in ("H", "V", "W", "X"))
    assert all(luis_indirecta[c][0] != X.GRIS for c in ("P", "Q", "S", "T", "U", "AA"))


def test_rectificatoria_lleva_orden_anterior(exp, hoy):
    exp.update(situacion="error", periodo_anterior="2026/09", orden_anterior="123456")
    listo = paquete.excel_lleno(exp, que_me_toca(exp, hoy))
    hoja = zipfile.ZipFile(io.BytesIO(listo)).read(X.HOJA_GENERAL).decode()
    assert re.search(r'<c r="D23"[^>]*><v>1</v>', hoja)
    # la macro de SUNAT borra F24 si sigue en plomo: tiene que ir en blanco y habilitada
    general = openpyxl.load_workbook(io.BytesIO(listo), read_only=True)["DATOS GENERALES"]
    assert general["F24"].value == "123456" and general["D24"].value == "H"
    assert general["F24"].fill.fgColor.rgb != "FFC0C0C0" and general["F24"].number_format == "@"


def test_ningun_dato_queda_en_una_celda_ploma(exp, hoy):
    exp.update(situacion="error", periodo_anterior="2026/09", orden_anterior="123456")
    exp["socios"][1].update(es_residente=False, tipo_doc="09", num_doc="X-1234567", pais_residencia="CL", nacionalidad="CL")
    libro = openpyxl.load_workbook(io.BytesIO(paquete.excel_lleno(exp, que_me_toca(exp, hoy))), read_only=True)
    zonas = [("DATOS GENERALES", "F12:F13"), ("DATOS GENERALES", "F18:F18"), ("DATOS GENERALES", "F20:F24"), ("BENEFICIARIOS", f"C8:AF{7 + len(filas(exp))}")]
    malas = [c.coordinate for hoja, zona in zonas for fila in libro[hoja][zona] for c in fila
             if c.value not in (None, "") and c.fill.fgColor.rgb == "FFC0C0C0"]
    assert not malas


def test_no_residente(exp, hoy):
    exp["socios"][1].update(es_residente=False, tipo_doc="09", num_doc="X-1234567", pais_residencia="CL", nacionalidad="CL")
    listo = paquete.excel_lleno(exp, que_me_toca(exp, hoy))
    luis = lectores.leer_excel_3800(listo)["socios"][1]
    assert luis["es_residente"] is False and luis["pais_residencia"] == "CL" and luis["num_doc"] == "X-1234567"


def test_textos_con_simbolos(exp, hoy):
    exp["empresa"]["razon_social"] = "PEÑA & HIJOS <LIMA> S.A.C."
    listo = paquete.excel_lleno(exp, que_me_toca(exp, hoy))
    assert lectores.leer_excel_3800(listo)["empresa"]["razon_social"] == "PEÑA & HIJOS <LIMA> S.A.C."


def test_rechaza_un_utilitario_desconocido():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("FV3800UtilitarioExcel/FV3800UtilitarioExcel.xlsm", b"otro")
        z.writestr("FV3800UtilitarioExcel/aesshell.exe", b"otro")
    with pytest.raises(X.ErrorPlantilla):
        X.abrir_utilitario(b.getvalue())


def test_la_plantilla_es_la_oficial():
    u = PARAMETROS["utilitarios"][-1]
    assert hashlib.sha256((PLANTILLAS / u["archivo"]).read_bytes()).hexdigest() == u["sha256_zip"]
