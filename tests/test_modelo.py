from bf import modelo as M


def dni(numero, nombres, **mas):
    return {"tipo": "dni", "via": "claude", "personas": [{"num_doc": numero, "nombres": nombres, "tipo_doc": "01", **mas}]}


def ficha():
    orden = {"nombres": "orden", "fecha_cierta": "sugerida"}
    return {"tipo": "ficha_ruc", "via": "texto", "empresa": {"ruc": "20999999906", "razon_social": "EMPRESA DE EJEMPLO S.A.C.", "tipo": "SAC"},
            "representante": {"num_doc": "70000001", "nombres": "ANA PRUEBA INVENTADA", "relacion": "05", "_via": {"nombres": "orden"}},
            "socios": [{"num_doc": "70000001", "nombres": "ANA PRUEBA INVENTADA", "porcentaje": 95.0, "fecha_cierta": "2019-05-10", "_via": orden},
                       {"num_doc": "70000002", "nombres": "LUIS MUESTRA EJEMPLO", "porcentaje": 5.0, "fecha_cierta": "2019-05-10", "_via": orden}]}


def test_ficha_une_al_gerente_que_tambien_es_socio():
    e = M.nuevo()
    M.fusionar(e, ficha(), "ficha.pdf")
    assert [s["es_rep"] for s in e["socios"]] == [True, False]
    assert "nombres" in e["representante"]["pendientes"]  # la ficha no separa nombres y apellidos
    assert "fecha_cierta" in e["socios"][0]["pendientes"]  # y su fecha no es la de la escritura
    assert e["socios"][1]["relacion"] == "30"


def test_dni_completa_sin_pisar_y_marca_por_confirmar():
    e = M.nuevo()
    M.fusionar(e, ficha(), "ficha.pdf")
    M.fusionar(e, dni("70000002", "LUIS EJEMPLO MUESTRA", domicilio="JR. UNO 1", estado_civil="01"), "dni.jpg")
    luis = e["socios"][1]
    assert luis["domicilio"] == "JR. UNO 1" and luis["estado_civil"] == "01"
    assert {"domicilio", "estado_civil"} <= set(luis["pendientes"])
    assert luis["nombres"] == "LUIS EJEMPLO MUESTRA"  # el DNI sí separa nombres y apellidos
    assert not e["conflictos"]


def test_dato_distinto_queda_como_conflicto_y_se_elige():
    e = M.nuevo()
    M.fusionar(e, ficha(), "ficha.pdf")
    M.fusionar(e, {"tipo": "reporte", "via": "texto", "socios": [{"num_doc": "70000002", "nombres": "LUIS EJEMPLO MUESTRA", "porcentaje": 15.0}]}, "reporte.pdf")
    assert [(c["campo"], c["actual"], c["nuevo"]) for c in e["conflictos"]] == [("porcentaje", 5.0, 15.0)]
    M.resolver(e, 0, True)
    assert e["socios"][1]["porcentaje"] == 15.0 and not e["conflictos"]


def test_misma_direccion_escrita_distinto_no_es_conflicto():
    assert M.iguales("domicilio", "AV. LOS PINOS 123, LIMA LIMA SURCO", "Av. Los Pinos 123 Surco")
    assert not M.iguales("domicilio", "AV. LOS PINOS 123, LIMA LIMA SURCO", "JR. PUNO 55, LIMA LIMA CERCADO")
    assert M.iguales("razon_social", "EJEMPLO SOCIEDAD ANONIMA CERRADA", "EJEMPLO S.A.C.")


def test_lo_escrito_a_mano_confirma():
    e = M.nuevo()
    M.fusionar(e, ficha(), "ficha.pdf")
    assert M.escribir_a_mano(e, "rep", "nombres", "ANA INVENTADA PRUEBA")
    assert "nombres" not in e["representante"]["pendientes"]


def test_dni_suelto_se_usa_al_agregar_al_socio():
    e = M.nuevo()
    M.fusionar(e, dni("70000009", "EVA NUEVA SOCIA", domicilio="JR. DOS 2"), "eva.jpg")
    assert len(e["personas_sueltas"]) == 1
    s = M.agregar_socio(e)
    M.escribir_a_mano(e, s["id"], "num_doc", "70000009")
    assert M.reacomodar(e) and s["domicilio"] == "JR. DOS 2" and not e["personas_sueltas"]


def test_fundador_que_ya_no_figura_no_se_agrega():
    e = M.nuevo()
    M.fusionar(e, ficha(), "ficha.pdf")
    copia = {"tipo": "copia_literal", "via": "claude", "fundadores": True, "avisos": [],
             "socios": [{"nombres": "PEDRO FUNDADOR ANTIGUO", "acciones": 10.0}, {"nombres": "LUIS EJEMPLO MUESTRA", "fecha_cierta": "2019-04-30"}]}
    M.fusionar(e, copia, "copia.pdf")
    assert len(e["socios"]) == 2 and "Pedro Fundador Antiguo" in copia["avisos"][0]
    assert e["socios"][1]["fecha_cierta"] == "2019-04-30"  # la escritura vale más que la fecha de la ficha


def test_rectificatoria_mensual_reemplaza_a_la_original():
    e = M.nuevo()
    mes = lambda monto, dia: {"tipo": "fv621", "via": "texto", "ingresos_2024": {"fv621": {"03": {"301": monto, "presentada": dia}}}}
    M.fusionar(e, mes(20.0, "2024-06-01"), "rectificatoria.pdf")
    M.fusionar(e, mes(10.0, "2024-04-15"), "original.pdf")
    assert e["ingresos_2024"]["fv621"]["03"]["301"] == 20.0


def test_acciones_se_deducen_del_capital():
    e = M.nuevo()
    M.fusionar(e, {**ficha(), "empresa": {**ficha()["empresa"], "capital": 10000.0}}, "ficha.pdf")
    assert [s["acciones"] for s in e["socios"]] == [9500.0, 500.0] and "acciones" in e["socios"][0]["pendientes"]


def test_quien_califica(exp):
    a, b = M.analizar(exp)
    assert a["califica"] and b["califica"] and b["directo"] == 5.0 and b["familia"] == 95.0
    exp["socios"][1]["parientes"] = []
    assert [x["califica"] for x in M.analizar(exp)] == [True, False] and M.es_simplificado(exp)


def test_filas_con_parentesco(exp):
    rep, ana, luis, indirecta = M.filas(exp)
    assert rep["C"] == "01" and "O" not in rep
    assert (ana["R"], ana["AA"], ana["P"], ana["Q"]) == ("01", "95", "70000002", "01")
    assert (luis["R"], luis["AA"]) == ("01", "5")
    assert (indirecta["R"], indirecta["S"], indirecta["T"], indirecta["U"], indirecta["AA"], indirecta["Z"]) == ("02", "08", "01", "70000001", "95", "9500")


def test_cambio_de_representante_conserva_al_socio():
    e = M.nuevo()
    M.fusionar(e, ficha(), "ficha.pdf")
    otra = {"tipo": "ficha_ruc", "via": "texto", "representante": {"num_doc": "70000002", "nombres": "LUIS EJEMPLO MUESTRA", "relacion": "05"}}
    M.fusionar(e, otra, "ficha nueva.pdf")
    assert e["conflictos"][0]["persona"]["num_doc"] == "70000002"
    M.resolver(e, 0, True)
    ana, luis = e["socios"]
    assert e["representante"]["num_doc"] == "70000002" and luis["es_rep"]
    assert not ana["es_rep"] and ana["num_doc"] == "70000001"


def test_cambios_respecto_a_lo_declarado(exp):
    antes = M.foto(exp)
    exp["socios"][0]["acciones"], exp["socios"][1]["acciones"] = 5000.0, 5000.0
    exp["socios"][1]["domicilio"] = "JR. OTRO 999, AREQUIPA"
    lista = M.cambios(antes, M.foto(exp))
    assert any("pasó de 95% a 50%" in c for c in lista) and any("domicilio de Luis" in c for c in lista)


def test_un_nombre_cortado_por_sunat_no_es_otro_nombre():
    assert M.iguales("nombres", "ANA DEL CA PRUEBA INVENTADA", "Ana del Carmen Prueba Inventada")
    assert not M.iguales("nombres", "ANA PRUEBA INVENTADA", "ANA MARIA PRUEBA INVENTADA") and not M.iguales("nombres", "ANA PRUEBA LIMA", "ANA PRUEBO LIMA")
    e = M.nuevo()
    M.poner(e, "rep", "nombres", "ANA DEL CA PRUEBA INVENTADA", "710.pdf", "texto")
    M.poner(e, "rep", "nombres", "ANA DEL CARMEN PRUEBA INVENTADA", "ficha.pdf", "texto")
    assert e["representante"]["nombres"] == "ANA DEL CARMEN PRUEBA INVENTADA" and not e["conflictos"]


def test_al_actualizarse_la_app_no_queda_el_almacen_anterior(monkeypatch):
    """Guardarlo en memoria hacía que las empresas llegaran sin los campos nuevos y la lista fallara."""
    from bf import sesion
    monkeypatch.setenv("DATABASE_URL", "postgresql://prueba")
    monkeypatch.setattr(sesion, "_preparar", lambda url: True)
    class Nuevo(sesion.Almacen):
        pass
    sesion.almacen()
    monkeypatch.setattr(sesion, "Almacen", Nuevo)
    assert isinstance(sesion.almacen(), Nuevo)
