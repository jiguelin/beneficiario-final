"""Declarar cuando el beneficiario aún no firma: vale la fecha de la comunicación. Todo inventado."""
import io
import zipfile

import pdfplumber
from test_app import abrir, app, boton  # noqa: F401

from bf import impresos, lectores, paquete
from bf.modelo import al_dia, falta_su_firma, filas, fusionar
from bf.reglas import a_fecha, que_me_toca
from bf.validaciones import bloqueos, revisar


def sin_firma(exp, comunicado="2026-10-19"):
    for s in exp["socios"]:
        s.update(fecha_formato="", fecha_comunicado=comunicado)
    return exp


def test_basta_una_de_las_dos_fechas(exp, hoy):
    assert not bloqueos(sin_firma(exp), hoy)
    assert {f["AF"] for f in filas(exp) if f["C"] == "02"} == {a_fecha("2026-10-19")} and len(falta_su_firma(exp)) == 2
    assert any("todavía no entrega su formato firmado" in h["texto"] for h in revisar(exp, hoy) if h["nivel"] == "nota")
    exp["socios"][0]["fecha_formato"] = "2026-10-20"  # la del formato firmado manda
    assert {f["AF"] for f in filas(exp) if f["C"] == "02"} == {a_fecha("2026-10-19"), a_fecha("2026-10-20")} and len(falta_su_firma(exp)) == 1
    assert any("comunicó por escrito" in b for b in bloqueos(sin_firma(exp, ""), hoy))
    assert any("posterior a hoy" in b for b in bloqueos(sin_firma(exp, "2030-01-01"), hoy))


def test_la_carta_va_en_el_paquete_y_el_formato_sale_sin_fecha(exp, hoy):
    z = zipfile.ZipFile(io.BytesIO(paquete.armar(sin_firma(exp), "Prueba", hoy)["zip"]))
    cartas = [n for n in z.namelist() if "/Comunicación - " in n]
    assert len(cartas) == 2
    with pdfplumber.open(io.BytesIO(z.read(cartas[0]))) as pdf:
        texto = pdf.pages[0].extract_text()
        assert len(pdf.pages) == 1 and "19/10/2026" in texto and "Cargo de recepción" in texto and "multa" not in texto.lower()
    with pdfplumber.open(io.BytesIO(impresos.formato_bf(exp, exp["socios"][0]))) as pdf:
        assert "19/10/2026" not in pdf.pages[0].extract_text()  # esa no es la fecha de su firma
    with pdfplumber.open(io.BytesIO(impresos.hoja_sustento(exp, que_me_toca(exp, hoy), [], "Prueba", hoy))) as pdf:
        assert "fecha de la comunicación" in " ".join(" ".join(p.extract_text().split()) for p in pdf.pages)


def test_volver_a_subir_el_excel_no_da_por_firmado(exp, hoy):
    excel = paquete.excel_lleno(sin_firma(exp), que_me_toca(exp, hoy))
    fusionar(exp, lectores.leer_excel_3800(excel), "excel")
    assert len(falta_su_firma(exp)) == 2 and not exp["conflictos"]


def test_un_expediente_guardado_antes_se_completa(exp):
    for s in exp["socios"]:
        s.pop("fecha_comunicado")
    assert not falta_su_firma(al_dia(exp)) and exp["socios"][0]["fecha_comunicado"] == ""


def test_despues_de_presentar_recuerda_lo_que_falta_firmar(app, exp):  # noqa: F811
    abrir(app, sin_firma(exp), "Revisión")
    abrir(app, exp, "Archivos")
    assert any("Todavía no firman" in i.value for i in app.info)
    next(t for t in app.text_input if t.label == "Número de orden").input("998877")
    boton(app, "Marcar como presentada").click().run()
    assert any("Falta recibir el formato firmado" in m.value for m in app.markdown)
    fechas = [d for d in app.date_input if "comunicado el 19/10/2026" in d.label]
    assert len(fechas) == 2
    fechas[0].set_value(a_fecha("2026-10-25")).run()
    assert not app.exception and len(falta_su_firma(app.session_state["exp"])) == 1
    assert any("Falta recibir el formato firmado" in m.value for m in app.markdown)
