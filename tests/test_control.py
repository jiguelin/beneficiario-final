"""Control de anteriores: lo ya declarado se revisa aparte de lo que hay que declarar. Todo inventado."""
import pdfs
from test_app import app, boton  # noqa: F401
from test_comprobar_periodo import HOY, caso

from bf import carga, modelo
from bf.control import aparte, documentos, empresa_nueva, en_control, leer_lista, revisar
from bf.reglas import comprobar_periodo


def test_resultados():
    def clave(e):
        r = revisar(e, HOY)
        return r["clave"], r["falta"]
    assert clave(modelo.nuevo()) == ("sin", "Constancia del FV 3800")
    assert clave(caso()) == ("falta", "Ingresos de 2022")
    assert clave(caso(_2022=2_000_000)) == ("falta", "Ingresos de 2021")
    assert clave(caso(_2021=1, _2022=2_000_000)) == ("bien", "")
    assert clave(caso(fecha="2023-08-01", _2021=1, _2022=2_000_000)) == ("tarde", "")
    assert clave(caso(_2021=1, _2022=1)) == ("mal", "") and revisar(caso(_2021=1, _2022=1), HOY)["toca"] == "2025/10"
    assert clave(caso("2019/11", "2019-12-10")) == ("falta", "Si era PRICO en noviembre de 2019")
    e = caso(_2021=1, _2022=1)
    e["control_nota"] = "Fue por cambio de socios"
    assert clave(e) == ("revisada", "")


def test_si_la_repitio_en_el_periodo_correcto_vale_la_segunda():
    e = caso("2022/05", "2022-06-10", _2021=1, _2022=2_000_000)
    assert revisar(e, HOY)["clave"] == "mal"
    modelo.anotar_envio(e, {"orden": "998878", "periodo": "2023/05", "fecha": "2023-06-20"})
    r = comprobar_periodo(e, HOY)
    assert (r["nivel"], r["envio"]["orden"]) == ("bien", "998878")


def test_que_empresas_entran():
    e = caso()
    assert en_control(e) and not aparte(e)  # ya estaba en la lista: sale en las dos
    e["historial"][0]["foto"] = {"socios": []}
    assert not en_control(e)  # se preparó aquí
    n = empresa_nueva("20999999906", "EJEMPLO S.A.C.")
    assert aparte(n) and en_control(n) and [d["listo"] for d in documentos(n, HOY)] == [False, False]
    n["situacion"] = "primera"
    assert not aparte(n) and not en_control(n)  # nunca declaró: pasa a «Por declarar»


def test_la_constancia_completa_a_la_de_la_lista():
    n = empresa_nueva(pdfs.RUC, "Nombre corto")
    carga.aplicar(n, carga.leer_archivos([("constancia.pdf", pdfs.constancia_3800())]))
    assert n["empresa"]["razon_social"] == pdfs.RAZON and not n["conflictos"] and n["historial"][0]["orden"] == "123456" and aparte(n)


def test_lista_pegada():
    empresas, malas = leer_lista("20999999906\tEJEMPLO S.A.C.\n\nOTRA E.I.R.L. - 20999999906\n20999999901 MAL S.A.C.\nsin ruc")
    assert empresas == [("20999999906", "EJEMPLO S.A.C.")] and malas == ["20999999901 MAL S.A.C.", "sin ruc"]


def test_no_se_mezcla_con_las_actuales(app):  # noqa: F811
    memoria = app.session_state["memoria"]
    revisada, actual = caso(_2021=1, _2022=1), caso()
    revisada["control"], revisada["empresa"]["razon_social"] = True, "ANTIGUA S.A.C."
    actual["historial"], actual["situacion"], actual["empresa"]["razon_social"] = [], "primera", "ACTUAL S.A.C."
    memoria.guardar(revisada, "Prueba")
    memoria.guardar(actual, "Prueba")
    app.run()
    assert list(app.dataframe[0].value["Empresa"]) == ["ACTUAL S.A.C."]
    app.session_state["vista"] = "control"
    app.run()
    assert not app.exception and list(app.dataframe[0].value["Empresa"]) == ["ANTIGUA S.A.C."]
    assert app.dataframe[0].value["Qué falta o detalle"][0] == "Le tocaba 2025/10"
    next(t for t in app.text_area if t.key.startswith("lista.")).set_value("20999999906 X\nsin ruc").run()
    boton(app, "Agregar al control").click().run()
    assert not app.exception and any("Ya estaban en la app" in s.value and "sin ruc" in s.value for s in app.success)


def test_documentos_reconoce_las_anuales_antes_de_la_constancia():
    n = empresa_nueva("20999999906", "EJEMPLO S.A.C.")
    n["ingresos_anio"] = {"2021": 1.0, "2022": 2.0}
    assert [d["listo"] for d in documentos(n, HOY)] == [False, True]
