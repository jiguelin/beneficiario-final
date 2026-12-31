"""La hoja de cálculo que arma el equipo con las acciones correctas. Todo inventado."""
import io
import zipfile

import openpyxl
import pytest

from bf import carga, lectores, modelo
from bf import validaciones as V

FILAS = [[], ["", "", "Acciones", "SOCIOS ", "PORCENTAJE SEGÚN FICHA RUC"], ["", "", 1000, "LUIS SUPUESTO", 44], ["", "", 500, "ANA MARIA", 10], ["", "", 1500, "TOTAL", 54],
         ["", "", "", "DIFERENCIA", -46], ["", "", "", "", "", "", "", 1000, 66.67, "LUIS"], ["", "NOTA:"]]


def xlsx(filas):
    libro = openpyxl.Workbook()
    for f in filas:
        libro.active.append([None if x == "" else x for x in f] or [None])
    b = io.BytesIO()
    libro.save(b)
    return b.getvalue()


def ods(filas):
    celda = lambda x: '<table:table-cell table:number-columns-repeated="1"/>' if x == "" else (
        f'<table:table-cell office:value-type="float" office:value="{x}"><text:p>{x}</text:p></table:table-cell>' if not isinstance(x, str) else
        f'<table:table-cell office:value-type="string"><text:p>{x}</text:p></table:table-cell>')
    cuerpo = "".join(f"<table:table-row>{''.join(map(celda, f))}<table:table-cell table:number-columns-repeated=\"16379\"/></table:table-row>" for f in filas)
    ns = " ".join(f'xmlns:{x}="urn:oasis:names:tc:opendocument:xmlns:{x}:1.0"' for x in ("office", "table", "text"))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("content.xml", f'<office:document-content {ns}><office:body><office:spreadsheet><table:table>{cuerpo}'
                                  '<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:number-columns-repeated="16384"/></table:table-row>'
                                  "</table:table></office:spreadsheet></office:body></office:document-content>")
    return b.getvalue()


def texto(filas):
    return "\n".join(";".join(str(x) for x in f) for f in filas).encode("cp1252")


@pytest.fixture
def con_ficha():
    e = modelo.nuevo()
    socios = [{"tipo_doc": "01", "num_doc": "70000001", "nombres": "ANA MARIA INVENTADA PRUEBA", "porcentaje": 33.0},
              {"tipo_doc": "01", "num_doc": "70000002", "nombres": "LUIS ALBERTO SUPUESTO FICTICIO", "porcentaje": 66.0}]
    modelo.fusionar(e, {"tipo": "ficha_ruc", "via": "texto", "empresa": {"ruc": "20000000001", "razon_social": "EJEMPLO S.A.C."}, "socios": socios}, "ficha.pdf")
    return e


def subir(e, nombre, datos):
    return carga.aplicar(e, carga.leer_archivos([(nombre, datos)]))


@pytest.mark.parametrize("nombre, armar", [("socios.xlsx", xlsx), ("socios.ods", ods), ("socios.csv", texto)])
def test_las_acciones_de_la_hoja_corrigen_a_la_ficha(con_ficha, hoy, nombre, armar):
    assert any("suman 99%" in h["texto"] for h in V.revisar(con_ficha, hoy))
    d, = subir(con_ficha, nombre, armar(FILAS))
    assert d["tipo"] == "tabla_socios" and d["tomado"] == ["acciones de Luis Alberto Supuesto Ficticio, Ana Maria Inventada Prueba"]
    assert list(modelo.porcentaje_por_socio(con_ficha).values()) == [33.333, 66.667] and not con_ficha["conflictos"]
    textos = [h["texto"] for h in V.revisar(con_ficha, hoy)]
    assert not any("suman 99%" in t or "falta un socio que no se declaró" in t for t in textos)


def test_solo_con_porcentajes(con_ficha):
    subir(con_ficha, "x.xlsx", xlsx([["Accionista", "% correcto", "% Ficha RUC"], ["ANA MARIA", 0.4, 0.33], ["LUIS ALBERTO", 0.6, 0.66]]))
    assert [s["porcentaje"] for s in con_ficha["socios"]] == [40.0, 60.0] and not con_ficha["conflictos"]


def test_antes_que_la_ficha_se_puede_volver_a_subir(con_ficha):
    e = modelo.nuevo()
    d, = subir(e, "socios.xlsx", xlsx(FILAS))
    assert not d["tomado"] and "Sube primero la Ficha RUC" in d["avisos"][0]
    e["socios"] = con_ficha["socios"]
    assert subir(e, "socios.xlsx", xlsx(FILAS))[0]["tomado"] and len(e["documentos"]) == 1


def test_nombre_dudoso_y_total_que_no_cuadra(con_ficha):
    d, = subir(con_ficha, "x.xlsx", xlsx([["Socio", "Acciones"], ["ANA MARIA", 500], ["PEDRO NADIE", 1000], ["TOTAL", 1600]]))
    assert "Pedro Nadie" in " ".join(d["avisos"]) and "el total dice 1,600" in " ".join(d["avisos"]) and len(con_ficha["socios"]) == 2


def test_duenos_de_una_empresa_socia(con_ficha):
    socia = modelo.agregar_socio(con_ficha, True)
    for n in ("ROSA FICTICIA UNO", "HUGO FICTICIO DOS"):
        modelo.agregar_dueno(con_ficha, socia["id"])["nombres"] = n
    subir(con_ficha, "x.xlsx", xlsx([["Socio", "Acciones"], ["ROSA FICTICIA", 1000], ["HUGO", 500]]))
    assert [d["porcentaje"] for d in socia["duenos"]] == [66.667, 33.333]


def test_acciones_distintas_a_las_de_la_escritura_se_muestran(con_ficha):
    con_ficha["socios"][0].update(acciones=700.0)
    con_ficha["socios"][0]["origen"]["acciones"] = {"doc": "escritura.pdf", "via": "claude"}
    subir(con_ficha, "socios.xlsx", xlsx(FILAS))
    assert [(c["campo"], c["actual"], c["nuevo"]) for c in con_ficha["conflictos"]] == [("acciones", 700.0, 500.0)]


def test_otras_hojas_no_se_usan():
    assert lectores.leer("compras.xlsx", xlsx([["Proveedor", "RUC", "Total"], ["X", "20", 5]]))["tipo"] == "sin_uso"
    assert lectores.leer("FV3800_202611_20999999906_IA.xlsx", xlsx(FILAS))["tipo"] == "sin_uso"
