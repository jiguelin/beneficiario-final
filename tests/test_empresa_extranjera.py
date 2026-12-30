"""Un socio que es una empresa de otro país: no es una persona ni va por el simplificado. Todo inventado."""
import pytest

from bf import carga, lectores, modelo, solicitud, validaciones

import pdfs


@pytest.fixture
def exp_uy(hoy):
    e = modelo.nuevo()
    lectura = lectores.leer("ficha.pdf", pdfs.ficha_ruc(socia_extranjera=True))
    carga.aplicar(e, [{"nombre": "ficha.pdf", "carpeta": "", "huella": "x", "lectura": lectura}])
    e.update(situacion="primera", sin_declaraciones_2024=True)
    return e


def test_la_lee_como_empresa_no_domiciliada(exp_uy):
    s = exp_uy["socios"][0]
    assert (s["es_empresa"], s["es_residente"], s["tipo_doc"], s["num_doc"]) == (True, False, "08", "210000000019")
    assert (s["nombres"], s["pais_residencia"], s["porcentaje"]) == ("EMPRESA FICTICIA DEL SUR SRL", "UY", 99.0)
    assert not exp_uy["socios"][1]["es_empresa"]


def test_nunca_va_por_el_simplificado_ni_genera(exp_uy, hoy):
    forma = modelo.forma_de_presentar(exp_uy)
    assert forma["simple"] is False and "personas que están detrás" in forma["motivo"]
    assert any("personas que están detrás" in b for b in validaciones.bloqueos(exp_uy, hoy))


def test_pide_lo_de_la_empresa_y_lo_de_sus_duenos(exp_uy, hoy):
    partes = solicitud.bloques(exp_uy, hoy)
    assert "pareja" not in partes and "parentesco" not in partes  # son de personas, no de la empresa
    t = solicitud.mensaje(exp_uy, hoy, partes)["texto"]
    for esperado in ("Contrato social", "(RUT)", "Personas dueñas de EMPRESA FICTICIA DEL SUR SRL", "pasaporte", "código postal", "consulado peruano"):
        assert esperado in t
    assert "Foto del DNI de su cónyuge" not in t
    gerente = next(b for b in partes["personas"] if b["titulo"] == "Datos del gerente")
    assert any("Teléfono" in p["pide"] or "Correo" in p["pide"] or "Foto" in p["pide"] for p in gerente["puntos"])


def test_empresa_socia_con_menos_de_diez_no_pide_a_sus_duenos(exp_uy, hoy):
    exp_uy["socios"][0]["porcentaje"], exp_uy["socios"][1]["porcentaje"] = 5.0, 95.0
    assert "socio_empresa" not in solicitud.bloques(exp_uy, hoy)


def test_corrige_lo_guardado_por_la_version_anterior():
    e = modelo.nuevo()
    s = modelo.agregar_socio(e)
    s.update(nombres="SRL ECCO SUR", num_doc="210000000019", tipo_doc="01", porcentaje=99.0, pendientes=["nombres"])
    p = modelo.agregar_socio(e)
    p.update(nombres="ANA SA PRUEBA", num_doc="70000001", tipo_doc="01")
    modelo.al_dia(e)
    assert (s["es_empresa"], s["nombres"], s["tipo_doc"], s["es_residente"]) == (True, "ECCO SUR SRL", "08", False)
    assert not p["es_empresa"]


@pytest.mark.parametrize("nombre, es", [("ECCO SUR S.R.L.", True), ("Delta Holdings LLC", True), ("ANA PRUEBA INVENTADA", False), ("SASHA LIMA DIAZ", False)])
def test_parece_empresa(nombre, es):
    assert modelo.parece_empresa(nombre) is es


def test_paises_en_espanol():
    assert [modelo.codigo_pais(x) for x in ("URUGUAY", "España", "ESTADOS UNIDOS", "-", "Narnia")] == ["UY", "ES", "US", "", ""]
