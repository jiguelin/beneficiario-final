"""Lo que el cliente contesta en texto: su fecha de matrimonio y otros datos. Todo inventado."""
import pytest
from test_app import abrir, app, boton  # noqa: F401
from test_cadena import texto_pdf
from test_ia import Cliente, documento

from bf import carga, ia, impresos, lectores, modelo


def subir(exp, texto, nombre="Mensaje.txt", cliente=None):
    leidos = carga.leer_archivos([(nombre, texto.encode())])
    if cliente:
        leidos = carga.con_claude(leidos, lambda g: ia.leer(g, cliente), ia.grupos)
    return carga.aplicar(exp, leidos)


@pytest.mark.parametrize("texto, fecha", [
    ("La fecha de nuestro matrimonio . 15/08/2012", "2012-08-15"), ("Nos casamos el 5 de setiembre del 2010", "2010-09-05"), ("Me casé el 5-9-10", "2010-09-05"),
    ("Matrimonio: 05.09.1998", "1998-09-05"), ("Vivimos en unión de hecho desde el 3/4/2015", "2015-04-03"), ("casados 14 diciembre 1999", "1999-12-14")])
def test_formas_de_escribir_la_fecha(texto, fecha):
    r = lectores.leer("x.txt", texto.encode())
    assert (r["tipo"], r["via"], r["datos"]["datos"]) == ("nota", "texto", {"regimen_desde": fecha})


def test_la_fecha_llega_al_formato_que_se_firma(exp):
    ana = exp["socios"][0]
    assert "Desde: _" in texto_pdf(impresos.formato_bf(exp, ana))
    d, = subir(exp, "La fecha de nuestro matrimonio . 15/08/2012")
    assert d["tomado"] == ["fecha de matrimonio 15/08/2012, de Ana Inventada Prueba y Luis Ejemplo Muestra"] and ana["regimen_desde"] == "2012-08-15"
    t = texto_pdf(impresos.formato_bf(exp, ana))
    assert "Desde: 15/08/2012" in t and "Desde: _" not in t
    d, = subir(exp, "Perdón, nos casamos el 16/08/2012")  # otra fecha no pisa la primera: se muestra para elegir
    assert ana["regimen_desde"] == "2012-08-15" and exp["conflictos"][0]["campo"] == "regimen_desde"


def test_si_los_dos_son_pareja_y_socios_va_en_ambos(exp):
    for s in exp["socios"]:
        s["acciones"] = 5000.0
    subir(exp, "nuestro matrimonio fue el 15/08/2012")
    assert [s["regimen_desde"] for s in exp["socios"]] == ["2012-08-15"] * 2 and not exp["datos_sueltos"]


def dos_parejas(exp):
    ana, luis = exp["socios"]
    ana.update(acciones=5000.0, conyuge="HUGO SUPUESTO", doc_conyuge="70000098", parientes=[])
    luis.update(acciones=5000.0, conyuge="EVA FICTICIA", doc_conyuge="70000099", parientes=[])
    return ana, luis


def test_con_dos_parejas_pregunta_y_no_adivina(exp):
    ana, luis = dos_parejas(exp)
    d, = subir(exp, "nuestro matrimonio fue el 15/08/2012")
    assert "Falta decir de quién es" in d["tomado"][0] and not ana["regimen_desde"] and not luis["regimen_desde"]
    modelo.resolver_datos(exp, 0, [luis["id"]])
    assert luis["regimen_desde"] == "2012-08-15" and not exp["datos_sueltos"] and "Luis" in exp["documentos"][-1]["tomado"][0]


def test_si_el_mensaje_nombra_a_alguien_lo_reconoce(exp):
    _, luis = dos_parejas(exp)
    nombre = luis["nombres"].split()
    subir(exp, f"{nombre[0]} {nombre[1]} y yo nos casamos el 15/08/2012")
    assert luis["regimen_desde"] == "2012-08-15"


def test_mensaje_antes_que_los_socios(hoy):
    e = modelo.nuevo()
    subir(e, "nos casamos el 15/08/2012")
    assert len(e["datos_sueltos"]) == 1
    modelo.fusionar(e, {"tipo": "ficha_ruc", "via": "texto", "empresa": {"ruc": "20000000001", "razon_social": "EJEMPLO E.I.R.L."},
                        "socios": [{"tipo_doc": "01", "num_doc": "70000001", "nombres": "ANA INVENTADA", "porcentaje": 100.0}]}, "ficha.pdf")
    s, = e["socios"]
    assert (s["regimen_desde"], s["estado_civil"], e["datos_sueltos"]) == ("2012-08-15", "02", []) and "estado_civil" in s["pendientes"]


def test_mensaje_con_mas_datos_lo_lee_claude(exp):
    texto = "Hola, nos casamos el 15/08/2012. Mi correo nuevo es nuevo@ejemplo.pe"
    c = Cliente(documento(clase="MENSAJE DEL CLIENTE", personas=[dict(fecha_matrimonio="15/08/2012", correo="nuevo@ejemplo.pe")]))
    d, = subir(exp, texto, cliente=c)
    assert texto in c.pedidos[0]["messages"][0]["content"][1]["text"]
    suelto, = exp["datos_sueltos"]  # el correo puede ser de cualquiera: se pregunta
    assert suelto["datos"] == {"correo": "nuevo@ejemplo.pe", "regimen_desde": "2012-08-15"} and "Falta decir" in d["tomado"][0]
    modelo.resolver_datos(exp, 0, [exp["socios"][1]["id"]])
    assert exp["socios"][1]["regimen_desde"] == "2012-08-15"


def test_sin_claude_se_conserva_la_fecha(exp):
    x, = carga.leer_archivos([("m.txt", b"Nos casamos el 15/08/2012. Mi correo es nuevo@ejemplo.pe")])
    x = carga.sin_leer(x, "Falta configurar la clave de Claude.")
    carga.aplicar(exp, [x])
    assert exp["socios"][0]["regimen_desde"] == "2012-08-15" and "Solo se tomó la fecha" in exp["documentos"][-1]["avisos"][0]


def test_acta_de_matrimonio(exp):
    ana = exp["socios"][0]
    ana.update(conyuge="", doc_conyuge="", estado_civil="", regimen="")
    acta = documento(clase="ACTA DE MATRIMONIO", personas=[
        dict(papel="OTRO", nombres="Ana", apellidos="Inventada Prueba", tipo_documento="DNI", numero_documento="70000001", estado_civil="SOLTERO", nombre_conyuge="HUGO SUPUESTO FICTICIO",
             documento_conyuge="70000098", domicilio="Jr. Antiguo 1", fecha_matrimonio="15/08/2012"),
        dict(papel="CONYUGE", nombres="Hugo", apellidos="Supuesto Ficticio", tipo_documento="DNI", numero_documento="70000098", fecha_matrimonio="15/08/2012")])
    modelo.fusionar(exp, ia.convertir(acta), "acta.pdf")
    assert (ana["estado_civil"], ana["conyuge"], ana["doc_conyuge"], ana["regimen_desde"]) == ("02", "HUGO SUPUESTO FICTICIO", "70000098", "2012-08-15")
    assert not exp["conflictos"] and not exp["personas_sueltas"] and "regimen_desde" in ana["pendientes"]


def test_pregunta_en_la_pantalla(app, exp):  # noqa: F811
    _, luis = dos_parejas(exp)
    subir(exp, "nuestro matrimonio fue el 15/08/2012")
    abrir(app, exp, "Documentos")
    assert any("¿De quién es?" in m.value for m in app.markdown)
    caja = next(s for s in app.selectbox if "más de una posibilidad" in s.label)
    caja.set_value((luis["id"],)).run()
    boton(app, "Usar").click().run()
    assert not app.exception and modelo.socio_por_id(app.session_state["exp"], luis["id"])["regimen_desde"] == "2012-08-15"
    abrir(app, app.session_state["exp"], "Revisión")
    assert any(d.label.startswith("Fecha del matrimonio") for d in app.date_input)


def test_pegar_el_mensaje(app, exp):  # noqa: F811
    abrir(app, exp, "Documentos")
    app.text_area[0].input("Nos casamos el 15/08/2012").run()
    boton(app, "Leer mensaje").click().run()
    e = app.session_state["exp"]
    assert not app.exception and e["socios"][0]["regimen_desde"] == "2012-08-15" and e["documentos"][-1]["nombre"] == "Mensaje del cliente.txt"


def test_el_reverso_de_un_dni_que_llega_solo(app, exp):  # noqa: F811
    antes = len(exp["personas_sueltas"])
    persona = {"tipo_doc": "", "domicilio": "CALLE INVENTADA 100, LINCE"}
    carga.aplicar(exp, [{"nombre": "IMG_2.HEIC", "carpeta": "", "huella": "r1", "lectura": {"tipo": "dni", "via": "claude", "personas": [persona]}}])
    suelto, = exp["datos_sueltos"]
    assert len(exp["personas_sueltas"]) == antes and suelto["datos"] == {"domicilio": persona["domicilio"]}
    assert "Falta decir de quién es" in exp["documentos"][-1]["tomado"][0]
    sid = next(s["id"] for s in exp["socios"] if not s["es_rep"])
    exp["socios"] = [{**s, "domicilio": "" if s["id"] == sid else s["domicilio"]} for s in exp["socios"]]
    abrir(app, exp, "Documentos")
    lista = next(s for s in app.selectbox if s.key.endswith(".que"))
    lista.set_value((sid,)).run()
    boton(app, "Usar").click().run()
    e = app.session_state["exp"]
    assert not app.exception and modelo.socio_por_id(e, sid)["domicilio"] == persona["domicilio"] and not e["datos_sueltos"]


def test_recupera_el_reverso_que_una_version_anterior_dejo_suelto(exp):
    exp["personas_sueltas"] = [{"domicilio": "CALLE INVENTADA 100", "doc": "r.jpg", "via": "claude"}]
    exp["documentos"].append({"nombre": "r.jpg", "tipo": "dni", "tomado": ["documento de , que todavía no figura como socio ni gerente"]})
    modelo.al_dia(exp)
    assert not exp["personas_sueltas"] and exp["datos_sueltos"][0]["datos"] == {"domicilio": "CALLE INVENTADA 100"}
    assert exp["documentos"][-1]["tomado"] == ["domicilio CALLE INVENTADA 100. Falta decir de quién es"]
