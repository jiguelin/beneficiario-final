"""Mensaje para pedir datos al cliente. Todo inventado."""
import pytest

from bf import modelo, solicitud


@pytest.fixture
def recien(hoy):
    """Una S.A.C. de la que solo se subió la Ficha RUC: dos socios con 50% y un gerente que no es socio."""
    e = modelo.nuevo()
    e["situacion"] = "primera"
    e["empresa"].update(ruc="20000000001", razon_social="EJEMPLO S.A.C.", tipo="SAC", celular="900000001", correo="empresa@ejemplo.pe", fecha_inscripcion="2019-05-10")
    socios = [{"tipo_doc": "01", "num_doc": f"7000000{i}", "nombres": n, "porcentaje": 50.0} for i, n in ((1, "ANA PRUEBA INVENTADA"), (2, "LUIS SUPUESTO FICTICIO"))]
    modelo.fusionar(e, {"tipo": "ficha_ruc", "via": "texto", "socios": socios,
                        "representante": {"tipo_doc": "01", "num_doc": "70000003", "nombres": "EVA IMAGINARIA CREADA"}}, "ficha.pdf")
    return e


def _texto(e, hoy, **k):
    return solicitud.mensaje(e, hoy, solicitud.bloques(e, hoy), "Jefa Inventada", **k)["texto"]


def test_pide_todo_lo_que_no_trae_la_ficha(recien, hoy):
    assert list(solicitud.bloques(recien, hoy)) == ["personas", "pareja", "capital", "parentesco", "ingresos"]
    t = _texto(recien, hoy)
    assert "De: Ana Prueba Inventada; Luis Supuesto Ficticio." in t and "De: Eva Imaginaria Creada, gerente." in t
    assert "Foto del DNI de su cónyuge o conviviente" in t and "No hace falta su teléfono" in t
    assert t.endswith("Jefa Inventada") and "*EJEMPLO S.A.C.*" in t


def test_el_correo_va_sin_marcas_y_sin_motivos_si_no_se_quieren(recien, hoy):
    t = _texto(recien, hoy, whatsapp=False, motivos=False)
    assert "*" not in t and "_" not in t and "Por qué" not in t


def test_deja_de_pedir_lo_que_ya_llego(recien, hoy):
    ana, luis = recien["socios"]
    recien["documentos"] += [{"nombre": "a.jpg", "tipo": "dni", "tomado": ["datos de Ana Prueba Inventada"]}, {"nombre": "c.pdf", "tipo": "copia_literal", "tomado": []}]
    ana.update(estado_civil="02", domicilio="AV. INVENTADA 1", telefono="1", correo="a@ejemplo.pe")
    luis["estado_civil"] = "01"
    r = solicitud.bloques(recien, hoy)
    assert all("Ana Prueba Inventada" not in b.get("de", []) for b in r["personas"])
    assert [b["de"] for b in r["pareja"]] == [["Ana Prueba Inventada"]]  # está casada; de Luis, soltero, no se pide nada
    assert len(r["capital"][0]["puntos"]) == 1  # queda la pregunta por la venta de acciones
    ana.update(conyuge="HUGO INVENTADO", doc_conyuge="70000099", regimen="01")
    assert "pareja" not in solicitud.bloques(recien, hoy) and "pareja" in solicitud.bloques(recien, hoy, todo=True)


def test_no_pide_nada_del_socio_que_no_llega_a_diez(recien, hoy):
    recien["socios"][0]["porcentaje"], recien["socios"][1]["porcentaje"] = 95.0, 5.0
    personas = solicitud.bloques(recien, hoy)["personas"]
    assert not any("Luis" in quien for b in personas for quien in b["de"])


def test_empresa_sin_ningun_documento(hoy):
    e = modelo.nuevo()
    r = solicitud.bloques(e, hoy)
    assert "todos los socios" in r["personas"][0]["puntos"][0]
    assert "su empresa" in solicitud.mensaje(e, hoy, r)["texto"]
