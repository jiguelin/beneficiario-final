"""Los nueve casos que salieron de archivos reales, repetidos aquí con datos inventados."""
import pytest

from bf import lectores, modelo
from bf import validaciones as V


def textos(exp, hoy, nivel=None):
    return " | ".join(h["texto"] for h in V.revisar(exp, hoy) if nivel in (None, h["nivel"]))


def test_expediente_completo_esta_listo(exp, hoy):
    assert V.bloqueos(exp, hoy) == [] and V.alertas_sin_revisar(exp, hoy) == []
    assert V.estado(exp, hoy)["clave"] == "listo"


def test_1_periodo_que_no_corresponde_al_tramo(exp, hoy):
    exp["declarado_antes"] = {"periodo": "2026/07"}
    assert "hecho para 2026/07 y a esta empresa le tocaba 2026/09" in textos(exp, hoy, "revisar")


def test_2_tipo_de_acciones(exp, hoy):
    exp["socios"][0]["tipo_acciones"] = "COMUNES"
    h = next(h for h in V.revisar(exp, hoy) if "COMUNES" in h["texto"])
    assert h["arreglo"]["valor"] == "CON DERECHO A VOTO"


def test_3_formato_antes_de_la_fecha_cierta(exp, hoy):
    exp["socios"][0]["fecha_cierta"], exp["socios"][0]["fecha_formato"] = "2025-09-27", "2025-07-24"
    assert "antes de la fecha cierta" in textos(exp, hoy, "revisar")


def test_4_fecha_cierta_con_otro_anio(exp, hoy):
    exp["socios"][0]["fecha_cierta"], exp["socios"][1]["fecha_cierta"] = "2014-08-21", "2024-08-21"
    assert "mismo día y mes, pero distinto año" in textos(exp, hoy, "revisar")


def test_5_capital_que_no_es_razonable(exp, hoy):
    exp["socios"][0]["acciones"], exp["socios"][1]["acciones"], exp["capitales"] = 35.0, 35.0, []
    assert "capital de S/ 70.00" in textos(exp, hoy, "revisar")


def test_6_porcentaje_redondeado(exp, hoy):
    a, b = exp["socios"]
    a.update(acciones=1000.0, porcentaje=66.66)
    b.update(acciones=500.0, porcentaje=33.34)
    t = textos(exp, hoy, "nota")
    assert "66.66% y con las acciones sale 66.667%" in t and "33.34% y con las acciones sale 33.333%" in t


def test_7_letra_repetida_en_el_nombre(exp, hoy):
    exp["representante"]["nombres"] = "MARTIINA EJEMPLO UNO"
    assert "MARTIINA" in textos(exp, hoy, "revisar")


def test_8_generado_despues_de_vencer(exp, hoy):
    lectura = lectores.leer("FV3800_202609_20999999906_CT_20261026_100000.zip", b"")
    modelo.fusionar(exp, lectura, "CT")
    assert "se generaron el 26/10/2026 y ese periodo vencía el 22/10/2026" in textos(exp, hoy)


def test_9_excel_en_blanco():
    from bf.excel_sunat import utilitario
    lectura = lectores.leer("FV3800UtilitarioExcel.xlsm", utilitario()["xlsm"])
    assert "en blanco" in lectura["avisos"][0] and not lectura.get("empresa")


@pytest.mark.parametrize("campo,valor,mensaje", [
    ("num_doc", "123", "8 dígitos"), ("correo", "sin-arroba", "correo no está bien"), ("domicilio", "", "falta: domicilio"),
    ("nacimiento", "2015-01-01", "menor de edad"), ("telefono", "9" * 31, "SUNAT acepta 30")])
def test_datos_de_una_persona(exp, hoy, campo, valor, mensaje):
    exp["socios"][1][campo] = valor
    assert mensaje.lower() in textos(exp, hoy).lower()


def test_casado_pide_conyuge_y_regimen(exp, hoy):
    exp["socios"][1].update(doc_conyuge="", regimen="")
    assert any("documento del cónyuge, régimen patrimonial" in b for b in V.bloqueos(exp, hoy))


def test_simplificado_con_dos_beneficiarios(exp, hoy):
    exp["historial"] = [{"orden": "9", "periodo": "2026/09", "fecha": "2026-10-20", "archivos": [], "simplificado": True}]
    assert "formulario simplificado, que admite uno solo" in textos(exp, hoy, "revisar")


def test_socio_empresa_bloquea_y_explica(exp, hoy):
    s = modelo.agregar_socio(exp, es_empresa=True)
    s.update(num_doc="20999999914", nombres="OTRA EMPRESA S.A.", acciones=5000.0)
    assert any("personas que están detrás" in b for b in V.bloqueos(exp, hoy))


def test_pareja_que_tambien_es_socia(exp, hoy):
    exp["socios"][1]["parientes"] = []
    h = next(h for h in V.revisar(exp, hoy) if (h.get("arreglo") or {}).get("pariente"))
    assert "llega a 10%" in h["texto"]


def test_periodo_que_aun_no_termina(exp, hoy):
    exp["empresa"]["fecha_inscripcion"] = "2026-12-10"
    assert any("todavía no termina" in b for b in V.bloqueos(exp, hoy)) and V.estado(exp, hoy)["clave"] == "espera"


def test_presentada_y_luego_corregida(exp, hoy):
    exp["historial"] = [{"orden": "10", "periodo": "2026/09", "fecha": "2026-10-20", "archivos": ["x"]}]
    assert V.estado(exp, hoy)["clave"] == "presentado"
    exp.update(situacion="error", periodo_anterior="2026/09", orden_anterior="10", base_orden="10")
    assert V.estado(exp, hoy)["clave"] == "listo"
    exp["historial"].append({"orden": "11", "periodo": "2026/09", "fecha": "2026-12-29", "archivos": ["x"], "tipo": "rectificatoria"})
    assert V.estado(exp, hoy)["clave"] == "presentado"


def test_pendientes_bloquean(exp, hoy):
    exp["socios"][1]["pendientes"] = ["domicilio"]
    assert V.bloqueos(exp, hoy) == ["Queda un dato por confirmar."]


def test_actualizacion_sin_cambios_y_fechas_al_reves(exp, hoy):
    exp["declarado_antes"] = {**modelo.foto(exp), "periodo": "2026/09"}
    exp.update(situacion="cambio", fecha_cambio="2026-12-01", fecha_comunicacion="2026-11-15")
    t = textos(exp, hoy, "revisar")
    assert "no encuentra diferencias" in t and "anterior al cambio" in t
    exp["socios"][1]["domicilio"] = "JR. OTRO 999, AREQUIPA"
    assert "no encuentra diferencias" not in textos(exp, hoy, "revisar")
