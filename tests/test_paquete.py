import io
import zipfile

import pytest

from bf import impresos, lectores, paquete
from bf.lectores import texto_rapido
from bf.reglas import que_me_toca


def test_paquete_completo(exp, hoy):
    r = paquete.armar(exp, "Prueba", hoy)
    assert r["nombre"] == "EMPRESA DE EJEMPLO SAC - FV3800 2026-09.zip"
    z = zipfile.ZipFile(io.BytesIO(r["zip"]))
    raiz = "EMPRESA DE EJEMPLO SAC - FV3800 2026-09"
    assert set(z.namelist()) == {f"{raiz}/{x}" for x in (
        "LEEME - pasos.txt", "1 Excel de SUNAT/FV3800UtilitarioExcel/FV3800UtilitarioExcel.xlsm", "1 Excel de SUNAT/FV3800UtilitarioExcel/aesshell.exe",
        "2 Formatos para firmar/Formato - Ana Inventada Prueba.pdf", "2 Formatos para firmar/Formato - Luis Ejemplo Muestra.pdf", "3 Sustento/Hoja de sustento.pdf")}
    leeme = z.read(f"{raiz}/LEEME - pasos.txt").decode("utf-8-sig")
    assert "Escribe el periodo 2026/09" in leeme and "_CT_" in leeme
    assert lectores.leer_excel_3800(r["excel"])["socios"]


def test_un_solo_beneficiario_va_sin_excel(exp, hoy):
    exp["socios"].pop()
    exp["socios"][0]["acciones"], exp["empresa"]["tipo"] = 10000.0, "EIRL"
    r = paquete.armar(exp, "Prueba", hoy)
    assert r["excel"] is None and not any(n.endswith(".xlsm") for n in zipfile.ZipFile(io.BytesIO(r["zip"])).namelist())
    assert "Elige «Presentar Formulario Simplificado»" in paquete.leeme(exp, r["periodo"])


def test_no_genera_si_falta_algo(exp, hoy):
    exp["socios"][0]["fecha_formato"] = ""
    with pytest.raises(ValueError, match="fecha del formato"):
        paquete.armar(exp, "Prueba", hoy)


def test_formato_y_sustento_dicen_lo_importante(exp, hoy):
    formato = " ".join(texto_rapido(impresos.formato_bf(exp, exp["socios"][1]), 5)[0].split())
    assert "FORMATO DE LA PERSONA NATURAL QUE CALIFICA COMO BENEFICIARIO FINAL" in formato and "LUIS EJEMPLO MUESTRA" in formato
    hoja = " ".join(texto_rapido(impresos.hoja_sustento(exp, que_me_toca(exp, hoy), [], "Prueba", hoy), 5)[0].split())
    assert "2026/09" in hoja and "R.S. 000168-2025/SUNAT" in hoja and "93,000.00" in hoja


def test_revisa_ct_y_ge(exp):
    ct, ge = "FV3800_202609_20999999906_CT_20261229_100000.zip", "FV3800_202609_20999999906_GE_20261229_100003.zip"
    assert paquete.revisar_archivos(exp, "2026/09", [(ct, 1000), (ge, 1000)])[0]["bien"]
    malos = {"otro RUC": [(ct.replace("20999999906", "20999999914"), 1), (ge, 1)], "otro periodo": [(ct.replace("202609", "202607"), 1), (ge, 1)],
             "otra generación": [(ct, 1), (ge.replace("100003", "110003"), 1)], "falta uno": [(ct, 1)], "muy pesado": [(ct, 3_000_000), (ge, 1)],
             "renombrado": [("control.zip", 1), (ge, 1)]}
    for motivo, archivos in malos.items():
        assert not any(r["bien"] for r in paquete.revisar_archivos(exp, "2026/09", archivos)), motivo


def test_nombres_seguros_para_windows():
    assert paquete.nombre_seguro("PEÑA & HIJOS S.A.C. / LIMA") == "PENA HIJOS SAC LIMA"
