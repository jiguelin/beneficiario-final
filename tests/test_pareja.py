"""Pareja de un socio, formulario simplificado y buenos contribuyentes. Todo inventado."""
import copy

import pytest

from bf import carga, impresos, lectores, modelo, paquete, validaciones
from bf.reglas import vencimiento

import pdfs


@pytest.fixture
def casado(exp):
    """Ana tiene 98.5% y es la gerente. Luis tiene 1.5% y no es su pareja. Llega el DNI de Hugo, pareja de Ana."""
    ana, luis = exp["socios"]
    luis["parientes"] = []
    ana.update(acciones=9850.0, estado_civil="", conyuge="", doc_conyuge="", regimen="")
    luis.update(acciones=150.0, estado_civil="", conyuge="", doc_conyuge="", regimen="")
    exp["representante"]["domicilio"] = "CALLE INVENTADA 480 URB. FICTICIA, LIMA LIMA MIRAFLORES"
    exp["documentos"] = []
    hugo = {"tipo_doc": "01", "num_doc": "70000099", "nombres": "HUGO SUPUESTO FICTICIO", "nacimiento": "1983-07-09",
            "domicilio": "JR. INVENTADA 480 URB. FICTICIA, LIMA, LIMA, MIRAFLORES", "estado_civil": "02"}
    carga.aplicar(exp, [{"nombre": "dni.jpg", "carpeta": "", "huella": "h1", "lectura": {"tipo": "dni", "via": "claude", "personas": [hugo]}}])
    return exp


def test_reconoce_a_la_pareja_por_la_direccion(casado):
    assert len(casado["personas_sueltas"]) == 1
    socio, _ = modelo.pareja_probable(casado, casado["personas_sueltas"][0])
    assert socio is casado["socios"][0]


@pytest.mark.parametrize("cambio", [{"estado_civil": "01"}, {"domicilio": "JR. INVENTADA 999 URB. FICTICIA, LIMA, LIMA, MIRAFLORES"}, {"domicilio": ""}])
def test_no_adivina_sin_pistas(casado, cambio):
    p = {**casado["personas_sueltas"][0], **cambio}
    assert modelo.pareja_probable(casado, p) is None
    assert [s["id"] for s in modelo.posibles_parejas(casado, p)] == [casado["socios"][0]["id"]]  # Luis no llega a 10%


def test_anotar_pareja_llena_la_ficha_del_socio(casado):
    ana = casado["socios"][0]
    modelo.anotar_pareja(casado, 0, ana["id"])
    assert (ana["estado_civil"], ana["doc_conyuge"], ana["conyuge"], ana["regimen"]) == ("02", "70000099", "HUGO SUPUESTO FICTICIO", "01")
    assert "regimen" in ana["pendientes"]  # gananciales es lo usual, pero lo confirma una persona
    assert casado["personas_sueltas"] == [] and len(casado["socios"]) == 2
    assert "pareja de" in casado["documentos"][0]["tomado"][0]


def test_socio_suelto_y_descartado(casado):
    otro = copy.deepcopy(casado)
    modelo.anotar_socio_suelto(otro, 0)
    assert otro["socios"][2]["num_doc"] == "70000099" and not otro["personas_sueltas"]
    modelo.descartar_suelta(casado, 0)
    assert not casado["personas_sueltas"] and "no va en esta declaración" in casado["documentos"][0]["tomado"][0]


def test_un_solo_socio_con_diez_va_por_el_simplificado(casado, hoy):
    forma = modelo.forma_de_presentar(casado)
    assert forma["simple"] is True and "1.5%" in forma["motivo"]
    modelo.anotar_pareja(casado, 0, casado["socios"][0]["id"])
    assert modelo.forma_de_presentar(casado)["simple"] is True  # los datos de la pareja no agregan otro beneficiario
    guia = dict(paquete.guia_simplificada(casado))
    assert ("Documento del cónyuge", "70000099") in guia["Beneficiario final"]


def test_forma_segun_el_caso(exp):
    assert modelo.forma_de_presentar(exp)["simple"] is False
    assert modelo.forma_de_presentar(modelo.nuevo())["simple"] is None
    exp["socios"][0].update(acciones=None, porcentaje=None)
    assert modelo.forma_de_presentar(exp)["simple"] is None


def test_declarar_tambien_a_la_pareja(casado, hoy):
    ana = casado["socios"][0]
    modelo.anotar_pareja(casado, 0, ana["id"])
    hugo = modelo.declarar_pareja(casado, ana["id"])
    assert modelo.pareja_declarada(casado, ana) is hugo
    forma = modelo.forma_de_presentar(casado)
    assert forma["simple"] is False and "2 beneficiarios" in forma["motivo"]
    assert modelo.porcentaje_por_socio(casado) == {ana["id"]: 98.5, casado["socios"][1]["id"]: 1.5, hugo["id"]: 0.0}
    faltan = {h["campo"] for h in validaciones.revisar(casado, hoy) if h["donde"] == hugo["id"] and h["nivel"] == "falta"}
    assert faltan == {"relacion", "telefono", "correo", "fecha_formato"}  # nada de acciones
    hugo.update(relacion="04", telefono="900000099", correo="hugo@ejemplo.pe", fecha_formato=ana["fecha_formato"])
    filas = [f for f in modelo.filas(casado) if f["F"] == "70000099"]
    assert len(filas) == 1
    titular = casado["representante"]["num_doc"]
    assert (filas[0]["R"], filas[0]["S"], filas[0]["U"], filas[0]["AA"], filas[0]["P"]) == ("02", "08", titular, "98.5", titular)

    for x in (casado["empresa"], casado["representante"], *casado["socios"]):
        x["pendientes"] = []
    lectura = lectores.leer_excel_3800(paquete.armar(casado, "Prueba", hoy)["excel"])  # el Excel lleno se puede volver a subir
    nuevo = modelo.nuevo()
    modelo.fusionar(nuevo, lectura, "anterior.xlsm")
    vuelta = next(s for s in nuevo["socios"] if s["num_doc"] == "70000099")
    assert vuelta["sin_acciones"] and vuelta["parientes"][0]["relacion"] == "08"
    assert {s["num_doc"] for s in nuevo["declarado_antes"]["socios"]} == {titular, "70000099"}
    assert any("suman 98.5%" in h["texto"] for h in validaciones.revisar(nuevo, hoy))  # Luis no salía en el Excel
    assert impresos.formato_bf(casado, hugo).startswith(b"%PDF")


def test_cunado_no_suma(casado, hoy):
    ana, luis = casado["socios"]
    luis["nombres"] = "LUIS SUPUESTO FICTICIO"
    modelo.anotar_pareja(casado, 0, ana["id"])
    notas = [h["texto"] for h in validaciones.revisar(casado, hoy) if h["donde"] == luis["id"] and h["nivel"] == "nota"]
    assert any("cuñados" in n for n in notas)


def test_buen_contribuyente_sale_de_la_ficha():
    datos = pdfs.ficha_ruc("01/03/2018")
    lectura = lectores.leer("ficha.pdf", datos)
    assert lectura["buen_contribuyente"] == "2018-03-01"
    assert "buen_contribuyente" not in lectores.leer("ficha.pdf", pdfs.ficha_ruc())
    e = modelo.nuevo()
    x = {"nombre": "ficha.pdf", "carpeta": "", "huella": "f", "lectura": lectura}
    carga.aplicar(e, [x])
    assert e["buen_contribuyente"] and e["buen_desde"] == "2018-03-01"
    assert vencimiento("2026/11", "20000000001", True) > vencimiento("2026/11", "20000000001", False)
    e["buen_contribuyente"] = False  # lo que decide la persona no se vuelve a pisar
    carga.aplicar(e, [x])
    assert not e["buen_contribuyente"]


def test_expediente_guardado_antes_toma_el_dato_al_volver_a_subir_la_ficha():
    e = modelo.nuevo()
    x = {"nombre": "ficha.pdf", "carpeta": "", "huella": "f", "lectura": lectores.leer("ficha.pdf", pdfs.ficha_ruc("01/03/2018"))}
    carga.aplicar(e, [x])
    e.update(buen_contribuyente=False, buen_desde="")
    assert carga.aplicar(e, [x]) == [] and e["buen_contribuyente"] and len(e["documentos"]) == 1


def test_eirl_con_solo_la_ficha_va_por_el_simplificado(hoy):
    e = modelo.nuevo()
    e["empresa"].update(razon_social="EJEMPLO E.I.R.L.", tipo="EIRL")
    titular = {"tipo_doc": "01", "num_doc": "70000001", "nombres": "ANA PRUEBA INVENTADA", "relacion": "41", "porcentaje": 100.0}
    modelo.fusionar(e, {"tipo": "ficha_ruc", "via": "texto", "socios": [titular], "representante": {"num_doc": "70000001", "relacion": "10"}}, "ficha.pdf")
    assert modelo.forma_de_presentar(e)["simple"] is True
    s = e["socios"][0]
    assert s["es_rep"] and s["tipo_valor"] == "03"
    assert "Falta: derechos." in {h["texto"] for h in validaciones.revisar(e, hoy)}
