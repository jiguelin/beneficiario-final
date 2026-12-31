import io
import zipfile

import pdfs
import pytest

from bf import carga, lectores, modelo
from bf.parametros import PARAMETROS, PLANTILLAS


def test_ficha_ruc():
    r = lectores.leer("ficha.pdf", pdfs.ficha_ruc())
    assert r["tipo"] == "ficha_ruc"
    assert r["empresa"] == {"ruc": pdfs.RUC, "razon_social": pdfs.RAZON, "tipo": "SAC", "fecha_inscripcion": "2019-05-10",
                            "celular": "900000001", "correo": "empresa@ejemplo.pe"}
    assert r["representante"]["nombres"] == "ANA PRUEBA INVENTADA" and r["representante"]["relacion"] == "05"
    assert r["representante"]["telefono"] == "900000002" and "MIRAFLORES" in r["representante"]["domicilio"]
    assert [(s["num_doc"], s["porcentaje"]) for s in r["socios"]] == [("70000001", 95.0), ("70000002", 5.0)]


def test_mensual_no_confunde_casillas_vacias():
    r = lectores.leer("igv.pdf", pdfs.fv621("202403", "15/04/2024", 5000.0, 4900.0, "111"))
    mes = r["ingresos_2024"]["fv621"]["03"]
    assert (mes["100"], mes["102"], mes["301"], mes["orden"], mes["presentada"]) == (5000.0, 100.0, 4900.0, "111", "2024-04-15")
    assert "127" not in mes and r["empresa"]["razon_social"] == pdfs.RAZON


def test_mensual_presentada_tarde_no_cuenta():
    r = lectores.leer("igv.pdf", pdfs.fv621("202403", "01/11/2025", 5000.0, 4900.0, "112", "Rectificatoria"))
    assert "ingresos_2024" not in r and "31/10/2025" in r["avisos"][0]


def test_envio_con_y_sin_archivos():
    sin = lectores.leer("resumen.pdf", pdfs.resumen_3800())["constancia"]
    assert (sin["orden"], sin["periodo"], sin["fecha"], sin["simplificado"]) == ("123456", "2025/10", "2025-11-25", True)
    con = lectores.leer("resumen.pdf", pdfs.resumen_3800(archivos=["FV3800_202510_20999999906_CT_20251125_095900.zip"]))["constancia"]
    assert not con["simplificado"] and len(con["archivos"]) == 1


def test_reporte_de_errores():
    r = lectores.leer("FV3800_202510_20999999906_ERRORES_20251121_173228.txt", b"1|Estado Civil|No es necesario ingresar un Estado Civil.\n")
    assert r["errores"] == [{"fila": 1, "campo": "Estado Civil", "mensaje": "No es necesario ingresar un Estado Civil."}]


@pytest.mark.parametrize("nombre,datos,tipo", [
    ("dni.jpg", b"x", "escaneo"), ("IMG_0001.HEIC", b"x", "escaneo"), ("copia literal.pdf", pdfs.escaneo(), "escaneo"), ("COMPRAS.xlsx", b"x", "tabla_socios"), ("nota.docx", b"x", "sin_uso")])
def test_otros(nombre, datos, tipo):
    assert lectores.reconocer(nombre, datos) == tipo


def empaquetar(archivos: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for ruta, datos in archivos.items():
            z.writestr(ruta, datos)
    return b.getvalue()


def test_zip_con_carpetas_y_zip_adentro():
    oficial = (PLANTILLAS / PARAMETROS["utilitarios"][-1]["archivo"]).read_bytes()
    datos = empaquetar({"Clientes/Uno/ficha.pdf": pdfs.ficha_ruc(), "Clientes/Uno/dni.jpg": b"foto", "Clientes/Dos/dni.jpg": b"otra",
                        "Clientes/Uno/mas.zip": empaquetar({"marzo/igv.pdf": pdfs.fv621("202403", "15/04/2024", 1.0, 1.0, "5")}),
                        "Clientes/Uno/FV3800UtilitarioExcel_1_0.zip": oficial, "__MACOSX/x.pdf": b"", "Clientes/~$abierto.xlsx": b""})
    leidos = carga.leer_archivos([("clientes.zip", datos)])
    assert sorted(x["nombre"] for x in leidos) == ["FV3800UtilitarioExcel_1_0.zip", "dni.jpg", "dni.jpg", "ficha.pdf", "igv.pdf"]
    grupos = carga.repartir([x for x in leidos if x["lectura"]["tipo"] != "utilitario"])
    assert len(grupos[pdfs.RUC]) == 4  # con una sola empresa en el ZIP, el DNI suelto también es suyo


def test_dos_empresas_se_separan_por_carpeta():
    leidos = [{"nombre": "f1", "carpeta": "Z/Uno", "lectura": {"tipo": "ficha_ruc", "empresa": {"ruc": "1"}}},
              {"nombre": "f2", "carpeta": "Z/Dos", "lectura": {"tipo": "ficha_ruc", "empresa": {"ruc": "2"}}},
              {"nombre": "dni", "carpeta": "Z/Dos/DNI", "lectura": {"tipo": "escaneo"}}, {"nombre": "suelto", "carpeta": "Z", "lectura": {"tipo": "escaneo"}}]
    g = carga.repartir(leidos)
    assert [x["nombre"] for x in g["2"]] == ["f2", "dni"] and [x["nombre"] for x in g[""]] == ["suelto"]


def test_no_repite_un_archivo_ya_leido():
    exp = modelo.nuevo()
    leidos = carga.leer_archivos([("ficha.pdf", pdfs.ficha_ruc())])
    assert len(carga.aplicar(exp, leidos)) == 1 and carga.aplicar(exp, leidos) == []


def test_archivo_danado_no_detiene_a_los_demas():
    leidos = carga.leer_archivos([("roto.pdf", b"%PDF-1.4 roto"), ("ficha.pdf", pdfs.ficha_ruc())])
    assert [x["lectura"]["tipo"] for x in leidos] == ["error", "ficha_ruc"]


def test_escaneo_suelto_encuentra_su_empresa(exp):
    x = {"nombre": "dni", "lectura": {"tipo": "dni", "personas": [{"num_doc": "70000002"}]}}
    y = {"nombre": "copia", "lectura": {"tipo": "copia_literal", "empresa": {"razon_social": "EMPRESA DE EJEMPLO SOCIEDAD ANONIMA CERRADA"}}}
    z = {"nombre": "otro", "lectura": {"tipo": "dni", "personas": [{"num_doc": "11111111"}]}}
    asignados, resto = carga.reclamar([x, y, z], [exp])
    assert asignados == {exp["id"]: [x, y]} and resto == [z]


def test_que_falta_se_apaga_con_datos(exp):
    assert {d["nombre"]: d["listo"] for d in carga.que_falta(modelo.nuevo())}["Ficha RUC"] is False
    assert {d["nombre"]: d["listo"] for d in carga.que_falta(exp)}["Ficha RUC"] is True
