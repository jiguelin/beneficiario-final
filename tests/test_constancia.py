"""La constancia de SUNAT marca la empresa como presentada. Todo inventado."""
from datetime import date

import pdfs
from test_app import abrir, app, boton  # noqa: F401

from bf import carga, lectores, modelo
from bf import validaciones as V


def subir(e, *archivos):
    return carga.aplicar(e, carga.leer_archivos(list(archivos)))


def test_lee_la_constancia_del_buzon():
    r = lectores.leer("constancia.pdf", pdfs.constancia_3800())
    c = r["constancia"]
    assert (r["empresa"], c["orden"], c["periodo"], c["fecha"], c["simplificado"]) == ({"ruc": pdfs.RUC, "razon_social": pdfs.RAZON}, "123456", "2026/07", "2026-09-09", False)
    assert c["archivos"] == [f"FV3800_202607_{pdfs.RUC}_{x}.zip" for x in ("CT_20260909_195629", "GE_20260909_195633")]


def test_con_la_constancia_ya_sabe_que_declaro(hoy):
    e = modelo.nuevo()
    subir(e, ("constancia.pdf", pdfs.constancia_3800()))
    assert e["situacion"] == "sin_cambios" and V.estado(e, hoy)["clave"] == "presentado" and V.estado(e, hoy)["periodo"] == "2026/07"


def test_guarda_lo_declarado_si_se_preparo_aqui(exp):
    exp["situacion"] = ""
    subir(exp, ("constancia.pdf", pdfs.constancia_3800()))
    assert exp["historial"][-1]["foto"]["socios"]


def test_no_cambia_una_correccion_en_marcha_y_le_da_el_numero(exp):
    exp["situacion"] = "error"
    subir(exp, ("constancia.pdf", pdfs.constancia_3800()))
    assert (exp["situacion"], exp["periodo_anterior"], exp["orden_anterior"]) == ("error", "2026/07", "123456")


def test_la_que_se_leyo_mal_antes_se_puede_volver_a_subir(hoy):
    e = modelo.nuevo()
    archivo = ("constancia.pdf", pdfs.constancia_3800())
    subir(e, archivo)
    e["historial"] = [{"orden": "", "periodo": "", "doc": "constancia.pdf"}]
    e["situacion"], e["empresa"]["razon_social"] = "", ": " + pdfs.RAZON
    modelo.al_dia(e)
    assert not e["historial"] and not e["documentos"] and e["empresa"]["razon_social"] == pdfs.RAZON
    subir(e, archivo)
    assert V.estado(e, hoy)["clave"] == "presentado"


def test_desde_la_constancia_se_empieza_a_corregir(app, exp):  # noqa: F811
    exp["situacion"], exp["declarado_antes"] = "", {**modelo.foto(exp), "periodo": "2026/07", "doc": "anterior.xlsm"}
    exp["declarado_antes"]["socios"][0]["domicilio"] = "Dirección anterior"
    subir(exp, ("constancia.pdf", pdfs.constancia_3800()))
    for paso in ("Qué me toca", "Archivos"):
        abrir(app, exp, paso)
        assert any("Había un error" in b.label for b in app.button)
    boton(app, "Había un error").click().run()
    e = app.session_state["exp"]
    assert not app.exception and (e["situacion"], e["periodo_anterior"], e["orden_anterior"]) == ("error", "2026/07", "123456")
    assert e["declarado_antes"]["socios"][0]["domicilio"] == "Dirección anterior" and modelo.cambios(e["declarado_antes"], modelo.foto(e))
    assert V.que_me_toca(e, date(2026, 12, 31))["tipo"] == "rectificatoria"
