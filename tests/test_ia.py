import base64
import io
from types import SimpleNamespace

import anthropic
import httpx2 as httpx
import pdfs
import pytest
from PIL import Image

from bf import carga, ia, modelo

VACIA = dict(papel="OTRO", nombres="", apellidos="", tipo_documento="NO FIGURA", numero_documento="", fecha_nacimiento="", nacionalidad="",
             estado_civil="NO FIGURA", nombre_conyuge="", documento_conyuge="", domicilio="", correo="", telefono="", cargo="", acciones=0, porcentaje=0,
             valor_nominal=0, fecha_cierta="", fecha_formato="", datos_dudosos=[], es_empresa=False, regimen_patrimonial="NO FIGURA", fecha_matrimonio="")
VACIO = dict(clase="OTRO", archivos=[1], razon_social="", ruc="", pais="", numero_tributario_extranjero="", domicilio_empresa="", capital=0, personas=[], cambios_posteriores=[], numero_orden="", periodo="",
             fecha_presentacion="", archivos_recibidos=[], firma_certificada=False, fecha_certificacion="")


def documento(**k):
    k["personas"] = [ia.Persona(**{**VACIA, **p}) for p in k.get("personas", [])]
    return ia.Documento(**{**VACIO, **k})


def test_lee_las_fotos_del_iphone():
    pillow_heif = pytest.importorskip("pillow_heif")
    b = io.BytesIO()
    pillow_heif.from_pillow(Image.new("RGB", (3000, 2000), "white")).save(b, quality=50)
    bloque = ia._foto(b.getvalue())["source"]
    imagen = Image.open(io.BytesIO(base64.b64decode(bloque["data"])))
    assert bloque["media_type"] == "image/jpeg" and imagen.format == "JPEG" and imagen.size == (1800, 1200)
    with pytest.raises(ia.LecturaFallida):
        ia._foto(b.getvalue()[:200])


class Cliente:
    """Se comporta como el de Anthropic, con una respuesta fija."""

    def __init__(self, *documentos, razon="end_turn", error=None):
        self.pedidos, self.error = [], error
        self.respuesta = SimpleNamespace(stop_reason=razon, parsed_output=ia.Lectura(documentos=list(documentos)))
        self.messages = SimpleNamespace(parse=self._parse)

    def _parse(self, **k):
        self.pedidos.append(k)
        if self.error:
            raise self.error
        return self.respuesta


def foto() -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (3000, 2000), "white").save(b, "PNG")
    return b.getvalue()


def test_dni_de_dos_fotos_en_un_solo_pedido():
    d = documento(clase="DNI", archivos=[1, 2], personas=[dict(papel="TITULAR DEL DOCUMENTO", nombres="Luis Ejemplo", apellidos="Muestra Dos", tipo_documento="DNI",
                  numero_documento="70000002-0", fecha_nacimiento="01/07/1982", nacionalidad="PE", estado_civil="CASADO", datos_dudosos=["domicilio: borroso"])])
    c = Cliente(d)
    archivos = [{"nombre": "frente.png", "datos": foto()}, {"nombre": "dorso.png", "datos": foto()}]
    assert ia.grupos(archivos) == [archivos]
    r, = ia.leer(archivos, c)
    p, = r["personas"]
    assert (p["num_doc"], p["nombres"], p["nacimiento"], p["estado_civil"]) == ("70000002", "LUIS EJEMPLO MUESTRA DOS", "1982-07-01", "02")
    assert r["archivos"] == ["frente.png", "dorso.png"] and "borroso" in r["avisos"][0]
    tipos = [b["type"] for b in c.pedidos[0]["messages"][0]["content"]]
    assert tipos == ["text", "image", "text", "image", "text"] and c.pedidos[0]["model"] == "claude-sonnet-5-6"


def test_copia_literal_llena_socios_y_gerente():
    d = documento(clase="COPIA LITERAL", razon_social="EJEMPLO S.A.C.", capital=10000, cambios_posteriores=["B00001: aumento de capital, 2022"], personas=[
        dict(papel="SOCIO Y GERENTE", nombres="ANA", apellidos="PRUEBA UNO", cargo="GERENTE GENERAL", acciones=9500, valor_nominal=1, fecha_cierta="30/04/2019"),
        dict(papel="SOCIO", nombres="LUIS", apellidos="MUESTRA DOS", acciones=500, valor_nominal=1, fecha_cierta="30/04/2019")])
    r, = ia.leer([{"nombre": "copia.pdf", "datos": pdfs.escaneo()}], Cliente(d))
    exp = modelo.nuevo()
    modelo.fusionar(exp, r, "copia.pdf")
    assert [s["acciones"] for s in exp["socios"]] == [9500, 500] and exp["empresa"]["capital"] == 10000
    assert exp["representante"]["nombres"] == "ANA PRUEBA UNO" and "acciones" in exp["socios"][0]["pendientes"]
    assert "aumento de capital" in r["avisos"][0]


def test_captura_del_envio():
    d = documento(clase="ENVIO DEL FORMULARIO 3800", ruc="20999999906", numero_orden="241380", periodo="2025/10", fecha_presentacion="21/11/2025")
    r, = ia.leer([{"nombre": "resumen.png", "datos": foto()}], Cliente(d))
    assert r["constancia"] == {"orden": "241380", "periodo": "2025/10", "fecha": "2025-11-21", "archivos": [], "simplificado": True}


def error(clase, codigo, texto="x"):
    pedido = httpx.Request("POST", "https://api.anthropic.com")
    return clase(texto, response=httpx.Response(codigo, request=pedido), body=None)


@pytest.mark.parametrize("fallo,mensaje", [
    (error(anthropic.AuthenticationError, 401), "clave de Claude no es válida"), (error(anthropic.RateLimitError, 429), "Espera un minuto"),
    (error(anthropic.BadRequestError, 400, "Your credit balance is too low"), "no tiene saldo"), (error(anthropic.InternalServerError, 500), "error 500")])
def test_errores_en_palabras_simples(fallo, mensaje):
    with pytest.raises(ia.LecturaFallida, match=mensaje):
        ia.leer([{"nombre": "a.png", "datos": foto()}], Cliente(error=fallo))


def test_respuesta_cortada_no_se_usa():
    with pytest.raises(ia.LecturaFallida, match="incompleta"):
        ia.leer([{"nombre": "a.png", "datos": foto()}], Cliente(razon="max_tokens"))


def test_si_claude_falla_el_archivo_queda_anotado():
    leidos = [{"nombre": "dni.png", "carpeta": "", "datos": foto(), "huella": "h", "lectura": {"tipo": "escaneo", "via": "", "avisos": []}}]

    def falla(grupo):
        raise ia.LecturaFallida("La cuenta de Anthropic no tiene saldo.")

    r, = carga.con_claude(leidos, falla, ia.grupos)
    assert r["lectura"]["avisos"] == ["La cuenta de Anthropic no tiene saldo."]


def test_contrato_de_una_empresa_extranjera_llena_a_los_duenos_de_la_socia(exp):
    sur = modelo.agregar_socio(exp, es_empresa=True)
    sur.update(nombres="FICTICIA DEL SUR SRL", num_doc="210000000019", es_residente=False, tipo_doc="08", pais_residencia="UY", acciones=90000.0)
    d = documento(clase="ESCRITURA", razon_social="Ficticia del Sur S.R.L.", pais="uy", numero_tributario_extranjero="21.000000.0019", domicilio_empresa="Calle Oriental 100",
                  personas=[dict(papel="SOCIO", nombres="Maria", apellidos="Prueba Surena", tipo_documento="DOCUMENTO DE IDENTIDAD DE OTRO PAIS",
                                 numero_documento="1.234.567-8", acciones=60),
                            dict(papel="SOCIO", nombres="Norte Holding LLC", tipo_documento="NUMERO TRIBUTARIO DE OTRO PAIS", numero_documento="99-887766", es_empresa=True, acciones=40)])
    r, = ia.leer([{"nombre": "contrato.png", "datos": foto()}], Cliente(d))
    antes = len(modelo.accionistas(exp))
    modelo.fusionar(exp, r, "contrato.png")
    maria, norte = (modelo.socio_por_id(exp, x["socio"]) for x in sur["duenos"])
    assert [x["porcentaje"] for x in sur["duenos"]] == [60.0, 40.0] and len(modelo.accionistas(exp)) == antes and not exp["conflictos"]
    assert (maria["tipo_doc"], maria["num_doc"], maria["es_residente"]) == ("09", "1234567-8", False)
    assert (norte["es_empresa"], norte["tipo_doc"], sur["domicilio"], sur["pais_origen"]) == (True, "08", "Calle Oriental 100", "UY")


def test_ficha_de_la_socia_peruana_se_queda_en_el_expediente_abierto():
    leidos = [{"nombre": "a", "carpeta": "", "huella": "1", "lectura": {"tipo": "ficha_ruc", "empresa": {"ruc": "20999999914"}}}]
    assert list(carga.repartir(leidos, "20999999906", True, {"20999999914"})) == ["20999999906"]
    assert list(carga.repartir(leidos, "20999999906", True)) == ["20999999914"]
