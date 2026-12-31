"""Cadena de titularidad: una empresa es dueña de parte de la que declara. Personas y números de documento inventados.

La estructura «caso_sunat» repite los porcentajes del caso práctico que publica SUNAT, para comparar con sus resultados.
"""
import io
import zipfile
from datetime import date

import openpyxl
import pytest

from bf import excel_cadena, excel_sunat, impresos, lectores, modelo, paquete, solicitud, validaciones
from bf.lectores import texto_rapido
from bf.modelo import agregar_dueno, agregar_socio, analizar
from bf.reglas import que_me_toca


def texto_pdf(datos):
    return " ".join(texto_rapido(datos, 9)[0].split())


def persona(s, numero, nombres, **mas):
    s.update({"tipo_doc": "01" if s["es_residente"] else "08", "num_doc": numero, "nombres": nombres, "nacimiento": "1980-01-02", "domicilio": "Calle Inventada 1, Lima",
              "telefono": "900000009", "correo": "x@ejemplo.pe", "relacion": "04", "estado_civil": "01", "fecha_formato": "2026-12-01", **mas})
    return s


def empresa(s, numero, nombres, **mas):
    s.update(num_doc=numero, nombres=nombres, domicilio="Av. Inventada 9, Lima", tipo_doc="06" if s["es_residente"] else "08", **mas)
    return s


def dueno(exp, eid, porcentaje, es_empresa=False, sid=""):
    s = agregar_dueno(exp, eid, es_empresa, sid)
    next(d for d in modelo.socio_por_id(exp, eid)["duenos"] if d["socio"] == s["id"])["porcentaje"] = porcentaje
    return s


COMUN = {"fecha_cierta": "2020-01-15", "valor_nominal": 1.0}


@pytest.fixture
def caso_sunat(exp):
    exp["socios"], exp["capitales"] = [], []
    zinc = empresa(agregar_socio(exp, True), "20999999914", "EMPRESA ZETA S.A.C.", acciones=200.0, **COMUN)
    directo = persona(agregar_socio(exp), "70000011", "PERSONA DIRECTA UNO", acciones=200.0, **COMUN)
    cerro = empresa(agregar_socio(exp, True), "20999999922", "EMPRESA CE S.A.C.", acciones=600.0, **COMUN)
    cobre = empresa(dueno(exp, zinc["id"], 80.0, True), "20999999931", "EMPRESA COBA S.A.C.")
    persona(dueno(exp, zinc["id"], 20.0), "70000012", "PERSONA DOS PRUEBA")
    gold = empresa(dueno(exp, cerro["id"], 60.0, True), "20999999949", "EMPRESA GE S.A.C.")
    mina = empresa(dueno(exp, cerro["id"], 40.0, True), "20999999957", "EMPRESA GEMA S.A.C.")
    for i, parte in enumerate((35.0, 25.0, 40.0)):
        persona(dueno(exp, cobre["id"], parte), f"7000002{i}", f"PERSONA COBA {'ABC'[i]}")
    persona(dueno(exp, gold["id"], 100.0), "70000031", "PERSONA GE UNICA")
    persona(dueno(exp, mina["id"], 30.0), "70000041", "PERSONA GEMA A")
    persona(dueno(exp, mina["id"], 70.0), "70000042", "PERSONA GEMA B")
    return exp, directo


def test_mismos_resultados_que_el_caso_de_sunat(caso_sunat):
    exp, _ = caso_sunat
    t = excel_cadena.tablas(exp)
    assert [(f[0], f[4], f[5]) for f in t["directa"]] == [(1, 0.2, "NO"), (2, 0.2, "SI"), (3, 0.6, "NO")]
    assert [(f[0], f[1], f[2], f[4], f[5], f[6], f[7]) for f in t["indirecta"]] == [
        (4, "N - 2", "Cadena", 1, 0.8, 0.16, None), (5, "N - 2", "BF - Cadena", 1, 0.2, 0.04, "NO"),
        (6, "N - 2", "Cadena", 3, 0.6, 0.36, None), (7, "N - 2", "Cadena", 3, 0.4, 0.24, None),
        (8, "N - 3", "BF - Cadena", 4, 0.35, 0.056, "NO"), (9, "N - 3", "BF - Cadena", 4, 0.25, 0.04, "NO"), (10, "N - 3", "BF - Cadena", 4, 0.4, 0.064, "NO"),
        (11, "N - 3", "BF - Cadena", 6, 1.0, 0.36, "SI"), (12, "N - 3", "BF - Cadena", 7, 0.3, 0.072, "NO"), (13, "N - 3", "BF - Cadena", 7, 0.7, 0.168, "SI")]
    assert len(t["empresas"]) == 5


def test_filas_del_excel_principal(caso_sunat, hoy):
    exp, directo = caso_sunat
    assert validaciones.bloqueos(exp, hoy) == []
    f = modelo.filas(exp)[1:]
    assert [(x["F"], x["R"], x["AA"], x["Z"]) for x in f] == [("70000011", "01", "20", "200"), ("70000031", "03", "36", "360"), ("70000042", "03", "16.8", "168")]
    assert {"S", "T", "U"} <= excel_sunat.apagadas(f[1]) and "Z" not in excel_sunat.apagadas(f[1])
    assert str(f[1]["AD"]) == "2020-01-15" and f[1]["AE"] == "PE"  # los de la empresa socia


def test_paquete_con_los_dos_excel(caso_sunat, hoy):
    exp, _ = caso_sunat
    exp["revisados"] = [validaciones.clave_hallazgo(h) for h in validaciones.revisar(exp, hoy)]
    p = paquete.armar(exp, "Prueba", hoy)
    nombres = zipfile.ZipFile(io.BytesIO(p["zip"])).namelist()
    assert any(n.endswith(f"1 Excel de SUNAT/FV3800_{p['periodo'].replace('/', '')}_20999999906_IA.xlsx") for n in nombres)
    libro = openpyxl.load_workbook(io.BytesIO(p["cadena"]))
    assert libro.sheetnames == ["Cadena de Titularidad", "Resumen Cadena de titularidad", "Cadena de Control", "Parametros"]
    hoja = libro["Cadena de Titularidad"]
    assert (hoja["O11"].value, hoja["O11"].number_format, hoja["O8"].number_format) == (0.36, "0%", "0.000%")
    assert hoja["I14"].value is None and hoja["A7"].value is None and "INER" in hoja["E3"].comment.text
    resumen = libro["Resumen Cadena de titularidad"]
    assert [resumen.cell(r, 3).value for r in range(4, 9)] == ["EMPRESA ZETA S.A.C.", "PERÚ", "PERÚ", "20999999914", "Av. Inventada 9, Lima"]
    leido = lectores.leer("FV3800UtilitarioExcel.xlsm", p["excel"])
    assert {x["num_doc"]: x["porcentaje"] for x in leido["declarado"]["socios"]} == {"70000011": 20.0, "70000031": 36.0, "70000042": 16.8}
    assert modelo.cambios(leido["declarado"], modelo.foto(exp)) == []
    pasos = " ".join(paquete.pasos_sol(exp, p["periodo"]))
    assert "_IA.xlsx" in pasos and "archivos complementarios" in pasos


def test_avisa_en_el_excel_que_hay_adjunto(caso_sunat):
    exp, _ = caso_sunat
    assert paquete.general(exp, {"periodo": "2026/11", "tipo": "original"})["complementarios"] is True
    exp["socios"] = [s for s in exp["socios"] if s["num_doc"] == "70000011"]
    assert paquete.general(exp, {"periodo": "2026/11", "tipo": "original"})["complementarios"] is False


# ── Empresa de otro país ──────────────────────────────────────────────────────
@pytest.fixture
def con_extranjera(exp):
    """99% de una empresa de Uruguay y 1% del gerente."""
    exp["socios"], exp["capitales"] = [], []
    sur = agregar_socio(exp, True)
    sur["es_residente"] = False
    empresa(sur, "210000000019", "FICTICIA DEL SUR SRL", pais_residencia="UY", acciones=990.0, **COMUN)
    gerente = agregar_socio(exp)
    gerente.update(es_rep=True, acciones=10.0, **COMUN)
    return exp, sur, gerente


def test_sin_duenos_los_pide_y_no_genera(con_extranjera, hoy):
    exp, sur, _ = con_extranjera
    assert modelo.sin_resolver(exp) == {sur["id"]: 100.0}
    assert any("agrega a sus dueños" in b for b in validaciones.bloqueos(exp, hoy))
    partes = solicitud.bloques(exp, hoy)["socio_empresa"]
    assert any("Personas dueñas" in b["titulo"] for b in partes)


def test_suma_lo_directo_y_lo_que_viene_por_la_empresa(con_extranjera, hoy):
    exp, sur, gerente = con_extranjera
    otra = persona(dueno(exp, sur["id"], 90.0), "AR123456", "MARIA PRUEBA SURENA", pais_residencia="UY", nacionalidad="AR")
    dueno(exp, sur["id"], 10.0, sid=gerente["id"])
    a = {x["socio"]["id"]: x for x in analizar(exp)}
    assert (a[otra["id"]]["total"], a[otra["id"]]["califica"]) == (89.1, True)
    assert (a[gerente["id"]]["directo"], a[gerente["id"]]["cadena"], a[gerente["id"]]["total"], a[gerente["id"]]["califica"]) == (1.0, 9.9, 10.9, True)
    assert [(f["F"], f["R"], f["AA"]) for f in modelo.filas(exp)[1:]] == [("70000001", "01", "1"), ("70000001", "03", "9.9"), ("AR123456", "03", "89.1")]
    assert (otra["es_residente"], otra["tipo_doc"]) == (False, "08")
    t = excel_cadena.tablas(exp)
    assert [f[3] for f in t["directa"]] == ["FICTICIA DEL SUR SRL", "ANA INVENTADA PRUEBA"]
    assert t["indirecta"][1][7:] == ["SI", "Suma 10% o más con sus otras participaciones"]
    assert t["empresas"][0][1:3] == ["URUGUAY", "URUGUAY"]


def test_varios_caminos_se_suman(caso_sunat):
    exp, directo = caso_sunat
    mina = modelo.buscar_socio(exp, "20999999957")
    mina["duenos"][0]["porcentaje"] = 20.0
    dueno(exp, mina["id"], 10.0, sid=directo["id"])
    a = next(x for x in analizar(exp) if x["socio"] is directo)
    assert (a["directo"], a["cadena"], a["total"]) == (20.0, 2.4, 22.4) and "en total" in a["motivo"]


def test_duenos_incompletos(con_extranjera, hoy):
    exp, sur, _ = con_extranjera
    persona(dueno(exp, sur["id"], 60.0), "AR123456", "MARIA PRUEBA SURENA", pais_residencia="UY", nacionalidad="AR")
    assert any("Falta el 40% de los dueños" in b for b in validaciones.bloqueos(exp, hoy))
    sur["duenos"][0]["porcentaje"] = 95.0  # con el 5% que falta nadie llega a 10%
    assert not any("de los dueños" in b for b in validaciones.bloqueos(exp, hoy))
    assert any("suman 95%" in h["texto"] for h in validaciones.alertas_sin_revisar(exp, hoy))
    sur["duenos"][0]["porcentaje"] = 105.0
    assert any("más de 100%" in b for b in validaciones.bloqueos(exp, hoy))


def test_empresa_pequena_no_obliga_a_nada(con_extranjera):
    exp, sur, gerente = con_extranjera
    sur["acciones"], gerente["acciones"] = 50.0, 950.0
    assert not modelo.sin_resolver(exp) and modelo.es_simplificado(exp)


def test_no_hay_circulos_y_quitar_limpia(caso_sunat):
    exp, _ = caso_sunat
    cerro, gold = modelo.buscar_socio(exp, "20999999922"), modelo.buscar_socio(exp, "20999999949")
    assert cerro["id"] not in {s["id"] for s in modelo.pueden_ser_duenos(exp, gold["id"])}
    gold["duenos"].append({"socio": cerro["id"], "porcentaje": 5.0, "origen": {}, "pendientes": []})  # aunque llegue así de un documento, no se cuelga
    assert modelo.cadena(exp)
    modelo.quitar_socio(exp, cerro["id"])
    gold["duenos"].pop()
    numeros = {s["num_doc"] for s in exp["socios"]}
    assert "70000031" not in numeros or "20999999949" in numeros


def test_documento_de_la_socia_no_toca_a_la_que_declara(con_extranjera):
    exp, sur, _ = con_extranjera
    sur["domicilio"] = ""
    lectura = {"tipo": "escritura", "via": "claude", "fundadores": True, "empresa": {"razon_social": "FICTICIA DEL SUR S.R.L."},
               "socia": {"domicilio": "Calle Oriental 100, Montevideo", "pais_origen": "UY"}, "avisos": [],
               "socios": [{"nombres": "MARIA PRUEBA SURENA", "tipo_doc": "09", "num_doc": "AR123456", "acciones": 75.0, "valor_nominal": 100.0},
                          {"nombres": "JOSE PRUEBA SURENO", "acciones": 25.0}]}
    tomado = modelo.fusionar(exp, lectura, "contrato.pdf")
    assert exp["empresa"]["razon_social"] == "EMPRESA DE EJEMPLO S.A.C." and not exp["conflictos"] and len(modelo.accionistas(exp)) == 2
    assert [d["porcentaje"] for d in sur["duenos"]] == [75.0, 25.0] and "2 dueños" in tomado[-1]
    assert sur["domicilio"] == "Calle Oriental 100, Montevideo"
    maria = modelo.buscar_socio(exp, "AR123456")
    assert (maria["detras"], maria["tipo_doc"], maria["acciones"]) == (True, "09", None)
    assert (f"{sur['id']}>{maria['id']}", "porcentaje") in validaciones.pendientes(exp)  # lo leyó Claude: se confirma
    modelo.fusionar(exp, {"tipo": "dni", "via": "claude", "personas": [{"nombres": "JOSE PRUEBA SURENO", "tipo_doc": "07", "num_doc": "UY998877"}]}, "pasaporte.jpg")
    jose = modelo.buscar_socio(exp, "UY998877")
    assert (jose["tipo_doc"], jose["detras"]) == ("09", True)


def test_formato_y_sustento_con_la_cadena(caso_sunat, hoy):
    exp, _ = caso_sunat
    s = modelo.buscar_socio(exp, "70000042")
    t = texto_pdf(impresos.formato_bf(exp, s))
    for esperado in ("EMPRESA GEMA S.A.C.", "20999999957", "N - 3", "16.8%", "País de origen"):
        assert esperado in t
    t = texto_pdf(impresos.hoja_sustento(exp, que_me_toca(exp, hoy), [], "Prueba", hoy))
    assert "24% × 70%" in t and "SUNAT no explica" in t


def test_expediente_guardado_antes_de_la_cadena(exp):
    for s in exp["socios"]:
        for campo in ("detras", "duenos", "pais_origen"):
            s.pop(campo)
    modelo.al_dia(exp)
    assert len(analizar(exp)) == 2 and exp["socios"][0]["duenos"] == []


# ── En la pantalla ────────────────────────────────────────────────────────────
def test_agregar_duenos_y_generar_desde_la_app(monkeypatch, con_extranjera):
    from test_app import APP, boton, abrir
    from streamlit.testing.v1 import AppTest
    for v in ("DATABASE_URL", "ANTHROPIC_API_KEY", "APP_PASSWORD"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("BF_SIN_CLAVE", "1")
    monkeypatch.setenv("BF_HOY", "2026-12-29")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input[0].input("Prueba")
    at.button[0].click().run()
    exp, sur, _ = con_extranjera
    abrir(at, exp, "Revisión")
    boton(at, "Agregar persona").click().run()
    assert not at.exception
    e = at.session_state["exp"]
    vinculo, = modelo.socio_por_id(e, sur["id"])["duenos"]
    next(t for t in at.text_input if t.label == "% que tiene").input("33,5").run()
    assert modelo.socio_por_id(e, sur["id"])["duenos"][0]["porcentaje"] == 33.5  # la coma es decimal
    persona(modelo.socio_por_id(e, vinculo["socio"]), "MI-123", "MARIA PRUEBA SURENA", pais_residencia="UY", nacionalidad="UY")
    vinculo["porcentaje"] = 100.0
    e["revisados"] = [validaciones.clave_hallazgo(h) for h in validaciones.revisar(e, date(2026, 12, 29))]
    abrir(at, e, "Archivos")
    boton(at, "Preparar los archivos").click().run()
    assert not at.exception and any("Los dos Excel se volvieron" in c.value for c in at.caption)


def test_lo_que_se_pide_cuando_ya_se_conoce_a_los_duenos(con_extranjera, hoy):
    exp, sur, _ = con_extranjera
    s = dueno(exp, sur["id"], 100.0)
    s.update(nombres="MARIA PRUEBA SURENA", pais_residencia="UY")
    t = solicitud.mensaje(exp, hoy, solicitud.bloques(exp, hoy))["texto"]
    assert "Personas dueñas de" not in t and "Maria Prueba Surena" in t and "tributaria del país donde reside" in t and "pasaporte" in t


def test_pide_solo_a_quien_puede_llegar_a_diez(con_extranjera, hoy):
    exp, sur, gerente = con_extranjera
    sur["acciones"], gerente["acciones"] = 400.0, 600.0
    assert any("25% o más" in b["titulo"] for b in solicitud.bloques(exp, hoy)["socio_empresa"])


def test_formato_claro_para_quien_firma(exp):
    """Lo que falta sale como espacio para escribir, lo que no aplica dice «No corresponde» y la firma no queda sola en una hoja."""
    s = next(x for x in exp["socios"] if x["estado_civil"] == "02")
    t = texto_pdf(impresos.formato_bf(exp, s))
    assert "normalmente, la fecha del matrimonio" in t and "Página 1 de 2" in t and "Página 2 de 2" in t
    segunda = t[t.index("Página 1 de 2"):]
    assert "3. Beneficiario final por propiedad indirecta" in segunda and "Firma del beneficiario final" in segunda
    s["estado_civil"] = "01"
    t = texto_pdf(impresos.formato_bf(exp, s))
    assert "Desde: _" not in t and t.count("No corresponde") >= 6


# ── La empresa socia ya declaró, o también es cliente ─────────────────────────
@pytest.fixture
def con_peruana(exp):
    """40% de una empresa peruana y 60% de una persona."""
    exp["socios"], exp["capitales"] = [], []
    socia = empresa(agregar_socio(exp, True), "20999999914", "SOCIA INVENTADA S.A.C.", acciones=600.0, **COMUN)
    persona(agregar_socio(exp), "70000011", "PERSONA DIRECTA UNO", acciones=900.0, **COMUN)
    return exp, socia


def declaracion(*socios):
    return {"tipo": "excel_3800", "via": "excel", "avisos": [], "empresa": {"ruc": "20999999914", "razon_social": "SOCIA INVENTADA S.A.C."},
            "declarado": {"periodo": "2026/07"}, "socios": [
                {"tipo_doc": "01", "num_doc": f"7000005{i}", "nombres": f"DUENO INVENTADO {'ABC'[i]}", "acciones": a, "porcentaje": p, "estado_civil": "02",
                 "regimen": "01", "relacion": "04", "fecha_formato": "2026-07-24"} for i, (a, p) in enumerate(socios)]}


def test_el_excel_de_la_socia_llena_a_sus_duenos(con_peruana):
    exp, socia = con_peruana
    lectura = declaracion((1000.0, 66.66), (500.0, 33.34))
    modelo.fusionar(exp, lectura, "socia.xlsm")
    assert [d["porcentaje"] for d in socia["duenos"]] == [66.667, 33.333] and not modelo.sin_resolver(exp) and not exp["conflictos"]
    a = {x["socio"]["num_doc"]: x["total"] for x in analizar(exp) if x["califica"]}
    assert a == {"70000011": 60.0, "70000050": 26.667, "70000051": 13.333}
    s = modelo.buscar_socio(exp, "70000050")
    assert modelo.valores_por_cadena(exp, s["id"])["acciones"] == 400.0  # y no 400.002
    assert s["regimen"] == "01" and not s["relacion"] and not s["fecha_formato"]  # el cargo y el formato firmado son de la otra empresa
    assert any("2026/07" in x for x in lectura["avisos"]) and exp["declarado_antes"] is None


def test_si_la_socia_no_declaro_a_todos_no_se_infla_el_porcentaje(con_peruana):
    """El Excel no lleva a quien tiene menos de 10%: 500 y 300 acciones de 1,000 son 50% y 30%, no 62.5% y 37.5%."""
    exp, socia = con_peruana
    modelo.fusionar(exp, declaracion((500.0, 50.0), (300.0, 30.0)), "socia.xlsm")
    assert [d["porcentaje"] for d in socia["duenos"]] == [50.0, 30.0]


def test_los_archivos_cifrados_de_la_socia_no_aportan(con_peruana):
    exp, socia = con_peruana
    lectura = lectores.leer("FV3800_202607_20999999914_GE_20260909_195633.zip", b"")
    assert modelo.fusionar(exp, lectura, "ge.zip") == [] and "Basta con el Excel" in lectura["avisos"][0] and not exp["generados"]


def test_sin_doble_punto_despues_de_sac():
    from bf.reglas import un_punto
    assert (un_punto("Faltan los dueños de Alfa S.A.C.. Con ellos"), un_punto("sigue...")) == ("Faltan los dueños de Alfa S.A.C. Con ellos", "sigue...")


def test_traer_de_la_ficha_de_la_socia(con_peruana):
    exp, socia = con_peruana
    otro = modelo.nuevo()
    otro["empresa"].update(ruc="20999999914", razon_social="SOCIA INVENTADA S.A.C.", tipo="SAC")
    for i, n in enumerate((700.0, 250.0, 50.0)):
        persona(agregar_socio(otro), f"7000006{i}", f"DUENO INVENTADO {'ABC'[i]}", acciones=n)
    otro["socios"][1]["pendientes"] = ["acciones"]
    modelo.traer_duenos(exp, socia["id"], otro)
    assert [d["porcentaje"] for d in socia["duenos"]] == [70.0, 25.0, 5.0] and [d["pendientes"] for d in socia["duenos"]] == [[], ["porcentaje"], []]
    assert not modelo.sin_resolver(exp) and otro["socios"][0]["acciones"] == 700.0
