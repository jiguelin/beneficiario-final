"""Archivos que se suben juntos: el DNI por los dos lados y una nota con el celular y el correo. Todo inventado."""
import pytest

from bf import carga, lectores, modelo

NOTA = b"celular:  900000123\r\nemail: Contacto77@ejemplo.pe"
FICHA = {"tipo": "ficha_ruc", "via": "texto", "empresa": {"ruc": "20000000001", "razon_social": "EJEMPLO S.A.C."},
         "representante": {"tipo_doc": "01", "num_doc": "70000001", "nombres": "PRUEBA INVENTADA ANA", "telefono": "911111111"},
         "socios": [{"tipo_doc": "01", "num_doc": n, "nombres": x, "acciones": 50.0} for n, x in (("70000001", "PRUEBA INVENTADA ANA"), ("70000002", "MUESTRA EJEMPLO LUIS"))]}


def dni(num="", nombres="", nombre="cara.jpg", **k):
    return {"nombre": nombre, "carpeta": "", "huella": nombre, "datos": b"", "lectura": {"tipo": "dni", "via": "claude", "avisos": [], "personas": [
        {"num_doc": num, "nombres": nombres, **({"tipo_doc": "01"} if num else {}), **k}]}}


def ficha():
    return {"nombre": "ficha.pdf", "carpeta": "", "huella": "f", "datos": b"", "lectura": FICHA}


def nota(texto=NOTA, nombre="Nuevo documento de texto.txt"):
    x, = carga.leer_archivos([(nombre, texto)])
    return x


def socio(exp, num):
    return modelo.datos_socio(exp, next(s for s in exp["socios"] if modelo.datos_socio(exp, s)["num_doc"] == num))


@pytest.mark.parametrize("texto, datos", [
    (NOTA.decode(), {"telefono": "900000123", "correo": "contacto77@ejemplo.pe"}), ("Cel. +51 900 000 123", {"telefono": "900000123"}),
    ("mi correo es a.b@ejemplo.com.pe y mi celular 900-000-123", {"telefono": "900000123", "correo": "a.b@ejemplo.com.pe"}),
    ("900000123 / 900000124", None), ("celular de mi esposa: 900000123", None), ("cel 900000123, DNI 70000001", None)])
def test_celular_y_correo_se_leen_sin_claude(texto, datos):
    x = lectores.leer_nota("n.txt", texto.encode())
    assert (x["datos"]["datos"] if x["tipo"] == "nota" else None) == datos


def test_dni_por_los_dos_lados_y_la_nota(hoy):
    e = modelo.nuevo()
    r = carga.aplicar(e, [nota(), dni(nombre="sello.jpg", domicilio="CALLE INVENTADA 100"), ficha(), dni("70000001", "ANA PRUEBA INVENTADA", estado_civil="01")])
    ana = socio(e, "70000001")
    assert (ana["telefono"], ana["correo"], ana["domicilio"]) == ("900000123", "contacto77@ejemplo.pe", "CALLE INVENTADA 100")
    assert not e["datos_sueltos"] and not e["personas_sueltas"] and not socio(e, "70000002")["telefono"]
    assert any("teléfono 900000123" in t and "Ana" in t for d in r for t in d["tomado"])


def test_con_dos_dni_manda_el_nombre_del_correo_y_si_no_pregunta():
    dos = [dni("70000001", "ANA PRUEBA INVENTADA", "a.jpg"), dni("70000002", "LUIS MUESTRA EJEMPLO", "b.jpg")]
    e = modelo.nuevo()
    carga.aplicar(e, [ficha(), *dos, nota(b"cel 900000123 luis.muestra@ejemplo.pe")])
    assert socio(e, "70000002")["telefono"] == "900000123" and not e["datos_sueltos"]
    e = modelo.nuevo()
    carga.aplicar(e, [ficha(), *dos, nota()])
    assert len(e["datos_sueltos"]) == 1 and not socio(e, "70000002")["telefono"]


def test_el_dni_que_aun_no_es_de_un_socio_conserva_la_nota():
    e = modelo.nuevo()
    carga.aplicar(e, [dni("70000001", "ANA PRUEBA INVENTADA"), nota()])
    assert e["personas_sueltas"][0]["telefono"] == "900000123" and not e["datos_sueltos"]
    carga.aplicar(e, [ficha()])
    assert socio(e, "70000001")["correo"] == "contacto77@ejemplo.pe" and not e["personas_sueltas"]


def test_el_dni_de_la_pareja_no_se_lleva_los_datos():
    e = modelo.nuevo()
    carga.aplicar(e, [ficha()])
    e["socios"][1].update(conyuge="EVA FICTICIA", doc_conyuge="70000099", estado_civil="02")
    carga.aplicar(e, [dni("70000099", "EVA FICTICIA"), nota()])
    assert len(e["datos_sueltos"]) == 1


def test_lo_escrito_a_mano_no_se_pisa():
    e = modelo.nuevo()
    carga.aplicar(e, [ficha()])
    modelo.escribir_a_mano(e, "rep", "telefono", "922222222")
    carga.aplicar(e, [dni("70000001", "ANA PRUEBA INVENTADA"), nota()])
    assert socio(e, "70000001")["telefono"] == "922222222" and socio(e, "70000001")["correo"] == "contacto77@ejemplo.pe"


def test_sueltos_en_la_pantalla_de_inicio_van_a_la_misma_empresa():
    e = modelo.nuevo()
    carga.aplicar(e, [ficha()])
    asignados, resto = carga.reclamar([nota(), dni("70000001", "ANA PRUEBA INVENTADA")], [e])
    assert len(asignados[e["id"]]) == 2 and not resto
