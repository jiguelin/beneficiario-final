"""Mensaje para pedir datos al cliente. Todo inventado."""
from datetime import date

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
    assert "De: Ana Prueba Inventada; Luis Supuesto Ficticio." in t and "*2. Datos del gerente*\nDe: Eva Imaginaria Creada." in t
    assert "Foto del DNI de su cónyuge o conviviente" in t and "No necesitamos su teléfono" in t
    assert t.endswith("Jefa Inventada") and "*EJEMPLO S.A.C.*" in t


def test_el_correo_va_sin_marcas_y_sin_motivos_si_no_se_quieren(recien, hoy):
    t = _texto(recien, hoy, whatsapp=False, motivos=False)
    assert "*" not in t and "SUNAT pide" not in t and "multa por no presentarla" not in t
    assert "- ¿Hubo venta o transferencia de acciones desde la constitución? Si la hubo, envíennos el libro" in t  # la indicación va siempre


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
    assert "todos los socios" in r["personas"][0]["puntos"][0]["pide"]
    assert "su empresa" in solicitud.mensaje(e, hoy, r)["texto"]


def test_cada_cosa_que_se_pide_dice_para_que(recien, hoy):
    for todo in (False, True):
        for b in (b for grupo in solicitud.bloques(recien, hoy, todo).values() for b in grupo):
            assert all(p["para"] for p in b["puntos"]), b["titulo"]
    t = _texto(recien, hoy)
    lineas = [x for x in t.splitlines() if x.startswith("- ")]
    assert all(x.startswith("- *") and not x.rstrip("*").endswith(":") for x in lineas)
    assert "- *Estado civil actual (soltero, casado, conviviente, divorciado o viudo):* SUNAT lo pide de cada beneficiario final." in lineas


def test_del_gerente_que_no_es_socio_se_pide_lo_que_exige_cada_formulario(recien, hoy):
    def del_gerente():
        return [p["pide"] for b in solicitud.bloques(recien, hoy)["personas"] if b["titulo"] == "Datos del gerente" for p in b["puntos"]]
    # con Excel: domicilio, teléfono y correo son obligatorios; el estado civil no
    assert del_gerente() == ["Foto del DNI, por ambas caras", "Domicilio actual, si es distinto al del DNI", "Teléfono y correo electrónico"]
    recien["socios"][0]["porcentaje"], recien["socios"][1]["porcentaje"] = 95.0, 5.0
    assert modelo.forma_de_presentar(recien)["simple"] is True
    assert del_gerente() == ["Foto del DNI, por ambas caras"]


def test_con_excel_no_falta_pedir_nada_de_lo_que_bloquea(recien, hoy):
    """Lo que la app exige de cada persona tiene que estar en el mensaje."""
    from bf import validaciones
    pedido = {"domicilio": "Domicilio", "telefono": "Teléfono", "correo": "correo", "estado_civil": "Estado civil"}
    t = {b["titulo"]: " ".join(p["pide"] for p in b["puntos"]) for b in solicitud.bloques(recien, hoy)["personas"]}
    for h in validaciones.revisar(recien, hoy):
        if h["nivel"] == "falta" and h["campo"] in pedido and h["donde"] != "empresa":
            assert pedido[h["campo"]] in t["Datos del gerente" if h["donde"] == "rep" else "Datos personales"], h


def test_la_multa_nunca_va_en_el_mensaje_al_cliente(recien, hoy):
    """Asusta al cliente: es solo para el equipo."""
    for motivos in (True, False):
        for whatsapp in (True, False):
            t = _texto(recien, hoy, motivos=motivos, whatsapp=whatsapp)
            assert "multa" not in t.lower() and "UIT" not in t
    t = _texto(recien, hoy)
    assert "Decreto Legislativo 1372" in t and "beneficiarios finales, es decir, a las personas" in t
    assert "mínimo de 5 UIT (S/ 27,500)" in solicitud.nota_interna(recien, hoy)


def test_el_parentesco_se_pregunta_de_forma_neutral(recien, hoy):
    bloque = solicitud.bloques(recien, hoy)["parentesco"][0]
    texto = " ".join(solicitud._linea(p, str, True) for p in bloque["puntos"]).lower()
    assert "¿cuál es el parentesco entre los socios, si lo hay?" in texto and "pareja" not in texto and "madre" not in texto


def test_al_corregir_se_pide_la_constancia(recien, hoy):
    recien.update(situacion="error", periodo_anterior="2026/09")
    assert "Constancia de la última declaración" in _texto(recien, hoy)
    assert solicitud.nota_interna(recien, hoy) == ""  # ya está presentada


def test_la_nota_interna_usa_la_uit_del_anio_en_que_vence(recien, hoy):
    recien.update(sin_declaraciones_2024=True)
    recien["empresa"]["fecha_inscripcion"] = "2026-12-05"  # le toca 2026/12, que vence en enero
    nota = solicitud.nota_interna(recien, hoy)
    assert "/01/2027" in nota and "(S/ 28,500)" in nota
    assert "S/" not in solicitud.nota_interna(modelo.nuevo(), date(2040, 1, 1))  # sin la UIT del año no da soles


def test_no_pide_la_fecha_del_matrimonio(exp, hoy):
    """La declaración no la lleva: en el formato la escribe quien firma."""
    for civil in ("", "02", "05"):
        for s in exp["socios"]:
            s.update(estado_civil=civil, regimen="", conyuge="", doc_conyuge="")
        for todo in (False, True):
            t = solicitud.mensaje(exp, hoy, solicitud.bloques(exp, hoy, todo))["texto"].lower()
            assert "fecha del matrimonio" not in t and "fecha de la unión" not in t
    modelo.agregar_socio(exp, es_empresa=True).update(nombres="FICTICIA DEL SUR SRL", es_residente=False)
    assert "matrimonio" not in solicitud.mensaje(exp, hoy, solicitud.bloques(exp, hoy))["texto"].lower()
