"""El expediente de una empresa: datos, de qué documento salió cada uno y qué falta confirmar."""
from __future__ import annotations

import re
import unicodedata
import uuid

from .parametros import CATALOGOS
from .reglas import a_fecha, corta, porcentajes

ETIQUETAS = {
    "ruc": "RUC", "razon_social": "Razón social", "tipo": "Tipo de empresa", "celular": "Celular", "correo": "Correo",
    "fecha_inscripcion": "Fecha de inscripción en el RUC", "fecha_activacion": "Fecha de activación",
    "tipo_doc": "Tipo de documento", "num_doc": "Número de documento", "nombres": "Nombres y apellidos",
    "nacimiento": "Nacimiento", "nacionalidad": "Nacionalidad", "domicilio": "Domicilio",
    "relacion": "Relación con la empresa", "telefono": "Teléfono", "estado_civil": "Estado civil",
    "conyuge": "Nombre del cónyuge", "doc_conyuge": "Documento del cónyuge", "regimen": "Régimen patrimonial", "regimen_desde": "Régimen patrimonial desde",
    "acciones": "Acciones", "porcentaje": "Porcentaje", "valor_nominal": "Valor nominal",
    "tipo_acciones": "Tipo de acciones", "fecha_cierta": "Fecha cierta", "custodia": "Lugar de custodia",
    "fecha_formato": "Entregó su formato firmado", "fecha_comunicado": "Se le comunicó por escrito", "tipo_valor": "Tipo de valor", "es_residente": "Reside en Perú",
    "pais_residencia": "País de residencia", "pais_origen": "País de origen", "capital": "Capital social",
}

CAMPOS_PERSONA = ["es_residente", "tipo_doc", "num_doc", "nombres", "pais_residencia", "nacimiento", "nacionalidad",
                  "domicilio", "telefono", "correo"]
CAMPOS_SOCIO = ["relacion", "estado_civil", "conyuge", "doc_conyuge", "regimen", "regimen_desde", "tipo_valor", "acciones", "porcentaje",
                "valor_nominal", "tipo_acciones", "fecha_cierta", "custodia", "fecha_formato"]
MINIMO = 10.0  # % del capital que convierte a alguien en beneficiario final por propiedad


def persona_vacia() -> dict:
    return {"es_residente": True, "tipo_doc": "01", "num_doc": "", "nombres": "", "pais_residencia": "",
            "nacimiento": "", "nacionalidad": "PE", "domicilio": "", "relacion": "", "telefono": "", "correo": "",
            "origen": {}, "pendientes": []}


def socio_vacio() -> dict:
    s = persona_vacia()
    s.update(id=uuid.uuid4().hex[:6], es_rep=False, es_empresa=False, estado_civil="", conyuge="", doc_conyuge="",
             regimen="", regimen_desde="", tipo_valor="01", acciones=None, porcentaje=None, valor_nominal=1.0,
             tipo_acciones="CON DERECHO A VOTO", fecha_cierta="", custodia="PE", fecha_formato="", fecha_comunicado="", parientes=[], fuentes=[],
             sin_acciones=False, pareja={}, detras=False, duenos=[], pais_origen="")
    return s


def nuevo() -> dict:
    return {
        "id": uuid.uuid4().hex[:8], "version": 0, "situacion": "", "buen_contribuyente": False, "buen_desde": "", "notificada": "",
        "empresa": {"ruc": "", "razon_social": "", "tipo": "", "fecha_inscripcion": "", "fecha_activacion": "",
                    "celular": "", "correo": "", "capital": None, "origen": {}, "pendientes": []},
        "obligada_antes": False, "periodo_anterior_2025": "", "sin_declaraciones_2024": False,
        "ingresos_2024": {"fv710": {}, "fv621": {}, "reporte": {}, "rer": 0.0, "manual": None},
        "fecha_cambio": "", "fecha_comunicacion": "", "periodo_anterior": "", "orden_anterior": "", "base_orden": "",
        "periodo_manual": "", "motivo_manual": "",
        "representante": persona_vacia(), "socios": [], "capitales": [], "nombres_vistos": {}, "personas_sueltas": [], "datos_sueltos": [],
        "documentos": [], "conflictos": [], "historial": [], "declarado_antes": None, "revisados": [], "generados": [], "ingresos_anio": {},
        "meses_anio": {}, "ingresos_mano": {}, "control": False, "control_nota": "",
    }


def al_dia(exp: dict) -> dict:
    """Completa un expediente guardado con una versión anterior de la app."""
    def completar(base: dict, dato: dict) -> dict:
        for clave, valor in base.items():
            dato.setdefault(clave, valor)
        return dato

    completar(nuevo(), exp)
    completar(nuevo()["empresa"], exp["empresa"])
    completar(nuevo()["ingresos_2024"], exp["ingresos_2024"])
    completar(persona_vacia(), exp["representante"])
    for s in exp["socios"]:
        completar(socio_vacio(), s)
        _corregir_empresa(s)
    _quitar_constancias_mal_leidas(exp)
    if any(not p.get("num_doc") and not p.get("nombres") for p in exp["personas_sueltas"]):
        reacomodar(exp)
        for d in exp["documentos"]:
            for x in exp["datos_sueltos"]:
                if d["nombre"] == x["doc"]:
                    d["tomado"] = [f"{describir_datos(x)}. Falta decir de quién es" if t.startswith("documento de ,") else t for t in d["tomado"]]
    return exp


def _quitar_constancias_mal_leidas(exp: dict) -> None:
    """Una versión anterior guardaba la constancia de SUNAT sin su número ni su periodo. Se retira para poder subirla de nuevo."""
    malas = {h.get("doc") for h in exp["historial"] if h.get("doc") and not h.get("orden") and not h.get("periodo")}
    exp["historial"] = [h for h in exp["historial"] if h.get("doc") not in malas or h.get("orden")]
    exp["documentos"] = [d for d in exp["documentos"] if d["nombre"] not in malas]
    exp["empresa"]["razon_social"] = exp["empresa"]["razon_social"].lstrip(": ")
    exp["conflictos"] = [c for c in exp["conflictos"] if not (c["campo"] == "razon_social" and str(c["nuevo"]).startswith(":"))]


def _corregir_empresa(s: dict) -> None:
    """Una versión anterior guardaba a la empresa extranjera de la Ficha RUC como si fuera una persona con DNI."""
    if s["es_empresa"] or s["es_rep"] or s["nacimiento"] or s["tipo_doc"] != "01" or len(s["num_doc"]) == 8 or not parece_empresa(s["nombres"]):
        return
    palabras = s["nombres"].split()
    if palabras[0].replace(".", "").upper() in FORMAS_DE_EMPRESA and len(palabras) > 2:
        s["nombres"] = " ".join(palabras[-2:] + palabras[:-2])  # se había puesto el nombre antes que los apellidos
    s.update(es_empresa=True, tipo_doc="08", es_residente=False)
    s["pendientes"] = []


def titulo(exp: dict) -> str:
    e = exp["empresa"]
    return e["razon_social"] or (f"RUC {e['ruc']}" if e["ruc"] else "Empresa sin nombre")


# ── Texto ─────────────────────────────────────────────────────────────────────
def plano(texto) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "").upper())
    return re.sub(r"\s+", " ", "".join(c for c in t if not unicodedata.combining(c))).strip()


def mismas_palabras(a: str, b: str) -> bool:
    return sorted(re.findall(r"\w+", plano(a))) == sorted(re.findall(r"\w+", plano(b)))


def nombre_cortado(a: str, b: str) -> bool:
    """«ANA DEL CA PRUEBA» y «ANA DEL CARMEN PRUEBA»: SUNAT corta los nombres largos en sus formularios."""
    x, y = sorted((plano(a).split(), plano(b).split()), key=lambda n: len("".join(n)))
    distintas = [(c, larga) for c, larga in zip(x, y) if c != larga]
    return len(x) == len(y) > 2 and len(distintas) == 1 and distintas[0][1].startswith(distintas[0][0]) and len(distintas[0][0]) > 1


PARTICULAS = {"DE", "DEL", "LA", "LAS", "LOS", "SAN", "SANTA", "VDA", "Y"}


FORMAS_DE_EMPRESA = set("SRL SA SAC SAA SAS SRLTDA LTDA EIRL LLC LLP LTD LIMITED INC CORP GMBH AG BV NV PLC SL SLU SPA SCA SICAV".split())
PAIS_EN_ESPANOL = {"ESPANA": "ES", "ESTADOS UNIDOS": "US", "ESTADOS UNIDOS DE AMERICA": "US", "BRASIL": "BR", "REINO UNIDO": "GB", "ALEMANIA": "DE",
                   "FRANCIA": "FR", "ITALIA": "IT", "SUIZA": "CH", "PAISES BAJOS": "NL", "HOLANDA": "NL", "BELGICA": "BE", "JAPON": "JP", "COREA DEL SUR": "KR",
                   "REPUBLICA DOMINICANA": "DO", "SUECIA": "SE", "LUXEMBURGO": "LU", "IRLANDA": "IE", "ISLAS CAIMAN": "KY", "SINGAPUR": "SG", "PERU": "PE"}


def parece_empresa(nombre: str) -> bool:
    """«ECCO SUR S.R.L.» sí; una persona no. Sirve cuando el documento no lo dice claro."""
    palabras = plano(nombre).replace(".", "").replace(",", " ").split()
    return len(palabras) > 1 and (palabras[-1] in FORMAS_DE_EMPRESA or palabras[0] in FORMAS_DE_EMPRESA)


def codigo_pais(nombre: str) -> str:
    """Código ISO de un país escrito en español o como lo tiene SUNAT. Vacío si no lo reconoce."""
    n = plano(nombre)
    return PAIS_EN_ESPANOL.get(n) or next((c for c, x in CATALOGOS["paises"].items() if plano(x) == n), "") if n.strip("- ") else ""


def nombres_primero(apellidos_nombres: str) -> str:
    """'PRUEBA INVENTADA ANA' → 'ANA PRUEBA INVENTADA'. Supone dos apellidos; por eso se pide confirmar."""
    piezas, actual = [], []
    for palabra in apellidos_nombres.replace(",", " ").split():
        actual.append(palabra)
        if palabra.upper() not in PARTICULAS:
            piezas.append(" ".join(actual))
            actual = []
    if actual:
        piezas.append(" ".join(actual))
    if len(piezas) < 3:
        return " ".join(piezas)
    return " ".join(piezas[2:] + piezas[:2])


def tipo_empresa(texto: str) -> str:
    t = plano(texto).replace(".", "").replace(",", "")
    if re.search(r"\bEIRL\b|INDIVIDUAL DE RESP", t):
        return "EIRL"
    if re.search(r"\bSAC\b|ANONIMA CERRADA", t):
        return "SAC"
    if re.search(r"\bSRL(TDA)?\b|\bSCRL\b|RESPONS.*L(IMI)?T", t):
        return "SRL"
    if re.search(r"\bSAA?\b|SOCIEDAD ANONIMA", t):
        return "SA"
    return ""


TIPOS_EMPRESA = {"SAC": "S.A.C.", "SA": "S.A.", "SRL": "S.R.L.", "EIRL": "E.I.R.L.", "OTRO": "Otra"}


def relacion_socio(tipo: str) -> str:
    return {"SAC": "30", "SA": "30", "SRL": "25", "EIRL": "41"}.get(tipo, "25")


def valor_segun_tipo(tipo: str) -> str:
    """Acciones en S.A. y S.A.C.; participaciones en S.R.L.; derechos en E.I.R.L."""
    return {"SRL": "02", "EIRL": "03"}.get(tipo, "01")


def nombre_valores(tipo_valor: str) -> str:
    return {"02": "Participaciones", "03": "Derechos"}.get(tipo_valor, "Acciones")


def relacion_cargo(cargo: str) -> str:
    c = plano(cargo)
    for patron, codigo in (("TITULAR", "10"), ("GERENTE GENERAL", "05"), ("SUB ?GERENTE", "07"), ("GERENTE", "06"),
                           ("APODERADO", "24"), ("PRESIDENTE", "21"), ("DIRECTOR", "01"), ("LIQUIDADOR", "26"),
                           ("ADMINISTRADOR", "40")):
        if re.search(patron, c):
            return codigo
    return "99" if c else ""


# ── Personas del expediente ───────────────────────────────────────────────────
def datos_socio(exp: dict, socio: dict) -> dict:
    """Si el socio también es el representante legal, sus datos personales se toman de allí."""
    if not socio.get("es_rep"):
        return socio
    rep = exp["representante"]
    return {**socio, **{c: rep.get(c) for c in CAMPOS_PERSONA}}


def nombre_corto(exp: dict, socio: dict) -> str:
    d = datos_socio(exp, socio)
    if d["nombres"]:
        return d["nombres"].title()
    return f"Socio {exp['socios'].index(socio) + 1}" if socio in exp["socios"] else "Socio"


def socio_por_id(exp: dict, sid: str) -> dict | None:
    return next((s for s in exp["socios"] if s["id"] == sid), None)


def buscar_socio(exp: dict, num_doc: str, nombres: str = "") -> dict | None:
    for s in exp["socios"]:
        if num_doc and datos_socio(exp, s)["num_doc"] == num_doc:
            return s
    for s in exp["socios"]:
        d = datos_socio(exp, s)
        if nombres and d["nombres"] and mismas_palabras(d["nombres"], nombres) and not (num_doc and d["num_doc"]):
            return s
    return None


def accionistas(exp: dict) -> list[dict]:
    """Los socios de verdad: sin la pareja que se declara solo por propiedad indirecta ni los dueños de una empresa socia."""
    return [s for s in exp["socios"] if not s["sin_acciones"] and not s["detras"]]


def objeto_de(exp: dict, donde: str) -> dict | None:
    """'empresa', 'rep', el id de un socio o «empresa>dueño» → el diccionario donde vive el dato."""
    if donde == "empresa":
        return exp["empresa"]
    if donde == "rep":
        return exp["representante"]
    if ">" in donde:
        eid, sid = donde.split(">")
        return next((d for d in (socio_por_id(exp, eid) or {"duenos": []})["duenos"] if d["socio"] == sid), None)
    return socio_por_id(exp, donde)


def nombre_de(exp: dict, donde: str) -> str:
    if donde == "empresa":
        return "Empresa"
    if donde == "rep":
        return "Representante legal"
    if ">" in donde:
        eid, sid = donde.split(">")
        return f"{nombre_de(exp, sid)} en {nombre_de(exp, eid)}"
    s = socio_por_id(exp, donde)
    return nombre_corto(exp, s) if s else "Socio retirado"


# ── Mezclar lo leído ──────────────────────────────────────────────────────────
NUMERICOS = ("acciones", "porcentaje", "valor_nominal", "capital")
SUPUESTOS = {("tipo_doc", "01"), ("tipo_doc", "08"), ("es_residente", False), ("nacionalidad", "PE"), ("valor_nominal", 1.0), ("tipo_valor", "01"),
             ("tipo_acciones", "CON DERECHO A VOTO"), ("custodia", "PE"), ("es_residente", True)}
POR_CONFIRMAR = ("claude", "orden", "calculo")


def _razon_base(texto: str) -> str:
    """'EJEMPLO SOCIEDAD ANONIMA CERRADA' y 'EJEMPLO S.A.C.' son la misma empresa."""
    t = plano(texto).split(" - ")[0].replace(".", "").replace(",", "")
    return re.sub(r"\s*\b(SOCIEDAD ANONIMA CERRADA|SOCIEDAD ANONIMA|SOCIEDAD COMERCIAL DE RESPONSABILIDAD LIMITADA|"
                  r"EMPRESA INDIVIDUAL DE RESPONSABILIDAD LIMITADA|SAC|SAA|SA|SRL|SCRL|SRLTDA|EIRL)\b\s*$", "", t).strip()


def iguales(campo: str, a, b) -> bool:
    if campo in NUMERICOS:
        try:
            return abs(float(a) - float(b)) < 0.005
        except (TypeError, ValueError):
            return False
    if campo in ("nombres", "conyuge"):
        return mismas_palabras(a, b) or nombre_cortado(a, b)
    if campo == "razon_social":
        return _razon_base(a) == _razon_base(b)
    if campo == "domicilio":  # la misma dirección se escribe de muchas maneras
        x, y = set(re.findall(r"\w+", plano(a))), set(re.findall(r"\w+", plano(b)))
        return bool(x and y) and len(x & y) / min(len(x), len(y)) >= 0.6
    if campo.startswith("fecha") or campo == "nacimiento":
        return a_fecha(a) == a_fecha(b)
    return plano(a) == plano(b)


def _vacio(campo: str, valor, objeto: dict) -> bool:
    if valor in (None, "", [], 0, 0.0) and valor is not False:
        return True
    # valores que la app pone de entrada y nadie ha confirmado
    return campo not in objeto["origen"] and (campo, valor) in SUPUESTOS


def poner(exp: dict, donde: str, campo: str, valor, doc: str, via: str) -> None:
    """Guarda un dato leído. Si ya hay otro distinto, no elige: deja el conflicto a la vista."""
    objeto = objeto_de(exp, donde)
    if objeto is None or valor in (None, ""):
        return
    actual, origen, pendientes = objeto.get(campo), objeto["origen"], objeto["pendientes"]
    via_actual = origen.get(campo, {}).get("via", "")

    def escribir() -> None:
        objeto[campo] = valor
        origen[campo] = {"doc": doc, "via": via}
        if via in POR_CONFIRMAR or (via == "sugerida" and campo == "fecha_cierta"):  # la de la Ficha RUC no es la de la escritura
            if campo not in pendientes:
                pendientes.append(campo)
        elif campo in pendientes:
            pendientes.remove(campo)

    if _vacio(campo, actual, objeto):
        escribir()
    elif iguales(campo, actual, valor):
        if campo == "nombres" and via_actual == "orden" and via != "orden":
            escribir()  # el DNI separa nombres y apellidos; la Ficha RUC no
        elif campo == "nombres" and nombre_cortado(actual, valor) and len(plano(valor)) > len(plano(actual)):
            escribir()
        elif via in ("texto", "excel") and via_actual in ("claude", "calculo") and campo in pendientes:
            pendientes.remove(campo)  # un segundo documento dice lo mismo
    elif via_actual in ("calculo", "sugerida") and via not in ("calculo", "sugerida"):
        escribir()  # lo leído vale más que lo calculado por la app
    elif via not in ("calculo", "sugerida") and campo not in ("telefono", "correo", "celular"):  # tener dos teléfonos es normal
        if not any(c["donde"] == donde and c["campo"] == campo and iguales(campo, c["nuevo"], valor) for c in exp["conflictos"]):
            exp["conflictos"].append({"donde": donde, "campo": campo, "actual": actual, "nuevo": valor, "doc_nuevo": doc,
                                      "doc_actual": origen.get(campo, {}).get("doc", "lo escrito a mano"), "via": via})


def escribir_a_mano(exp: dict, donde: str, campo: str, valor) -> bool:
    """Lo que escribe la persona manda: borra el pendiente y el conflicto de ese dato."""
    objeto = objeto_de(exp, donde)
    if objeto is None or objeto.get(campo) == valor:
        return False
    objeto[campo] = valor
    objeto["origen"][campo] = {"doc": "escrito a mano", "via": "mano"}
    if campo in objeto["pendientes"]:
        objeto["pendientes"].remove(campo)
    exp["conflictos"] = [c for c in exp["conflictos"] if not (c["donde"] == donde and c["campo"] == campo)]
    return True


def resolver(exp: dict, indice: int, usar_nuevo: bool) -> None:
    c = exp["conflictos"].pop(indice)
    objeto = objeto_de(exp, c["donde"])
    if objeto is None:
        return
    if c.get("persona"):  # cambió el representante legal completo
        if usar_nuevo:
            cambiar_representante(exp, c["persona"], c["doc_nuevo"], c.get("via", "texto"))
        return
    if usar_nuevo:
        objeto[c["campo"]] = c["nuevo"]
        objeto["origen"][c["campo"]] = {"doc": c["doc_nuevo"], "via": "elegido"}
    if c["campo"] in objeto["pendientes"]:
        objeto["pendientes"].remove(c["campo"])
    exp["conflictos"] = [x for x in exp["conflictos"] if not (x["donde"] == c["donde"] and x["campo"] == c["campo"]
                                                              and iguales(c["campo"], x["nuevo"], objeto[c["campo"]]))]


def cambiar_representante(exp: dict, persona: dict, doc: str, via: str) -> None:
    """Pone a otra persona como representante. Si el anterior era socio, conserva sus datos en su ficha."""
    anterior = exp["representante"]
    for s in exp["socios"]:
        if s["es_rep"]:
            s["es_rep"] = False
            for c in CAMPOS_PERSONA:
                s[c] = anterior.get(c)
                if c in anterior["origen"]:
                    s["origen"][c] = anterior["origen"][c]
                if c in anterior["pendientes"]:
                    s["pendientes"].append(c)
    exp["representante"] = persona_vacia()
    for campo, valor in persona.items():
        if campo != "_via":
            poner(exp, "rep", campo, valor, doc, persona.get("_via", {}).get(campo, via))
    vincular_representante(exp)


def vincular_representante(exp: dict) -> None:
    """Si el representante figura entre los socios, une las dos fichas para no pedir los datos dos veces."""
    rep = exp["representante"]
    if not rep["num_doc"]:
        return
    for s in exp["socios"]:
        if not s["es_rep"] and not s["es_empresa"] and s["num_doc"] == rep["num_doc"]:
            for c in CAMPOS_PERSONA:
                o = s["origen"].get(c)
                if o or not _vacio(c, s.get(c), s):
                    poner(exp, "rep", c, s.get(c), (o or {}).get("doc", "ficha del socio"), (o or {}).get("via", "texto"))
            s["es_rep"] = True
            s["pendientes"] = [c for c in s["pendientes"] if c not in CAMPOS_PERSONA]


def agregar_socio(exp: dict, es_empresa: bool = False) -> dict:
    """Socio nuevo, con la relación y el tipo de valor que corresponden al tipo de empresa."""
    s, tipo = socio_vacio(), exp["empresa"]["tipo"]
    s["es_empresa"] = es_empresa
    sugerido = {"doc": "sugerido por el tipo de empresa", "via": "sugerida"}
    s.update(relacion=relacion_socio(tipo), tipo_valor=valor_segun_tipo(tipo))
    s["origen"].update(relacion=sugerido, tipo_valor=sugerido)
    exp["socios"].append(s)
    return s


def reacomodar(exp: dict) -> bool:
    """Después de escribir un documento o un nombre a mano: une al socio con el representante y usa los DNI que estaban sueltos."""
    cuenta = lambda: (sum(s["es_rep"] for s in exp["socios"]), len(exp["personas_sueltas"]), len(exp["datos_sueltos"]))
    antes = cuenta()
    vincular_representante(exp)
    sueltas, exp["personas_sueltas"] = exp["personas_sueltas"], []
    for p in sueltas:
        _acomodar_persona(exp, p, p["doc"], p["via"])
    datos, exp["datos_sueltos"] = exp["datos_sueltos"], []
    for d in datos:
        _anotar_en(exp, d, acomodar_datos(exp, d))
    return antes != cuenta()


def anotar_nombre(exp: dict, num_doc: str, nombres: str, doc: str) -> None:
    if num_doc and nombres:
        docs = exp["nombres_vistos"].setdefault(num_doc, {}).setdefault(plano(nombres), [])
        if doc not in docs:
            docs.append(doc)


def anotar_buen_contribuyente(exp: dict, lectura: dict) -> bool:
    """La Ficha RUC lo dice con su fecha. Cambia el vencimiento, así que se marca solo; se puede desmarcar."""
    desde = lectura.get("buen_contribuyente", "")
    if not desde or exp["buen_desde"] == desde:
        return False
    exp["buen_desde"], exp["buen_contribuyente"] = desde, True
    return True


def fusionar(exp: dict, lectura: dict, doc: str) -> list[str]:
    """Pasa al expediente lo leído de un documento. Devuelve, en palabras, qué se tomó."""
    via, tomado = lectura.get("via", "texto"), []
    if socia := empresa_socia_de(exp, lectura):
        return _fusionar_socia(exp, socia, lectura, doc)
    if lectura.get("tabla"):
        return _fusionar_tabla(exp, lectura, doc)

    if anotar_buen_contribuyente(exp, lectura):
        tomado.append("régimen de buenos contribuyentes")
    empresa = lectura.get("empresa") or {}
    for campo, valor in empresa.items():
        if campo == "capital":
            exp["capitales"] = [c for c in exp["capitales"] if c["doc"] != doc] + [{"valor": float(valor), "doc": doc}]
            if not exp["empresa"]["capital"]:
                exp["empresa"]["capital"] = float(valor)
                exp["empresa"]["origen"]["capital"] = {"doc": doc, "via": via}
        else:
            poner(exp, "empresa", campo, valor, doc, via)
    if empresa:
        tomado.append("datos de la empresa")
    if exp["empresa"]["razon_social"] and not exp["empresa"]["tipo"]:
        exp["empresa"]["tipo"] = tipo_empresa(exp["empresa"]["razon_social"])

    rep = lectura.get("representante")
    if rep and (rep.get("num_doc") or rep.get("nombres")):
        anotar_nombre(exp, rep.get("num_doc", ""), rep.get("nombres", ""), doc)
        actual = exp["representante"]
        if actual["num_doc"] and rep.get("num_doc") and actual["num_doc"] != rep["num_doc"]:
            exp["conflictos"].append({"donde": "rep", "campo": "num_doc", "actual": actual["num_doc"], "nuevo": rep["num_doc"],
                                      "doc_actual": actual["origen"].get("num_doc", {}).get("doc", "lo escrito a mano"),
                                      "doc_nuevo": doc, "via": via, "persona": rep})
        else:
            for campo, valor in rep.items():
                if campo != "_via":
                    poner(exp, "rep", campo, valor, doc, rep.get("_via", {}).get(campo, via))
        tomado.append("representante legal")

    socios = lectura.get("socios") or []
    for s in socios:
        anotar_nombre(exp, s.get("num_doc", ""), s.get("nombres", ""), doc)
        existente = buscar_socio(exp, s.get("num_doc", ""), s.get("nombres", ""))
        if not existente and lectura.get("fundadores") and any(set(x["fuentes"]) - {"copia_literal", "escritura"} for x in exp["socios"]):
            lectura.setdefault("avisos", []).append(
                f"{s.get('nombres', '').title()} es socio fundador, pero los documentos más recientes no lo mencionan. No se agregó.")
            continue
        existente = existente or agregar_socio(exp, bool(s.get("es_empresa")))
        if s.get("es_empresa"):
            existente.update(es_empresa=True, es_residente=s.get("es_residente", True))
        if s.get("acciones") or s.get("porcentaje"):
            existente["sin_acciones"] = existente["detras"] = False
        if lectura.get("tipo") not in existente["fuentes"]:
            existente["fuentes"].append(lectura.get("tipo"))
        for campo, valor in s.items():
            if campo == "_via" or (s.get("es_empresa") and campo in ("es_empresa", "es_residente")):
                continue
            if campo == "fecha_formato" and lectura.get("tipo") == "excel_3800" and valor == existente["fecha_comunicado"]:
                continue  # el Excel lleva una sola fecha: aquí es la de la comunicación, y el formato firmado sigue pendiente
            v = s.get("_via", {}).get(campo, via)
            destino = "rep" if existente["es_rep"] and campo in CAMPOS_PERSONA else existente["id"]
            poner(exp, destino, campo, valor, doc, v)
    if socios:
        tomado.append(f"{len(socios)} socio" + ("s" if len(socios) > 1 else ""))
    vincular_representante(exp)
    if lectura.get("generado"):
        exp["generados"] = [g for g in exp["generados"] if g["nombre"] != lectura["generado"]["nombre"]] + [lectura["generado"]]
        tomado.append(f"archivo {lectura['generado']['clase']} del periodo {lectura['generado']['periodo']}")

    for p in lectura.get("parentescos") or []:
        socio, titular = buscar_socio(exp, p["num_doc"]), buscar_socio(exp, p["num_doc_titular"])
        if titular and not socio and p.get("persona"):  # se declaró solo por propiedad indirecta
            socio = agregar_socio(exp)
            socio["sin_acciones"] = True
            for campo, valor in p["persona"].items():
                poner(exp, socio["id"], campo, valor, doc, via)
            vincular_representante(exp)
        if socio and titular and not any(x["socio"] == titular["id"] for x in socio["parientes"]):
            socio["parientes"].append({"socio": titular["id"], "relacion": p["relacion"], "fila": True})

    for p in lectura.get("personas") or []:  # un DNI o un formato firmado: completa a quien ya esté en el expediente
        anotar_nombre(exp, p.get("num_doc", ""), p.get("nombres", ""), doc)
        if texto := _acomodar_persona(exp, p, doc, via):
            tomado.append(texto)
    if rep or socios:
        reacomodar(exp)
    if lectura.get("datos"):  # un mensaje que no dice de quién es: «nuestro matrimonio fue el…»
        tomado.append(acomodar_datos(exp, {**lectura["datos"], "doc": doc, "via": via}))

    ingresos = lectura.get("ingresos_2024") or {}
    if ingresos.get("fv710"):
        exp["ingresos_2024"]["fv710"] = ingresos["fv710"]
        tomado.append("ingresos de la anual 2024")
    for mes, registro in (ingresos.get("fv621") or {}).items():
        previo = exp["ingresos_2024"]["fv621"].get(mes)
        if not previo or (registro.get("presentada") or "") >= (previo.get("presentada") or ""):
            exp["ingresos_2024"]["fv621"][mes] = registro  # entre original y rectificatorias vale la última
        tomado.append(f"ventas de {mes}/2024")
    if ingresos.get("reporte"):
        exp["ingresos_2024"]["reporte"] = ingresos["reporte"]
        tomado.append("ingresos 2024 del reporte")

    for anio, monto in (lectura.get("ingresos_anio") or {}).items():
        exp["ingresos_anio"][anio] = max(monto, exp["ingresos_anio"].get(anio, 0))
        if anio in ("2021", "2022"):
            tomado.append(f"ingresos de {anio}")
    for anio, meses in (lectura.get("meses_anio") or {}).items():
        for mes, registro in meses.items():
            previo = exp["meses_anio"].setdefault(anio, {}).get(mes)
            if not previo or (registro.get("presentada") or "") >= (previo.get("presentada") or ""):
                exp["meses_anio"][anio][mes] = registro
            tomado.append(f"ventas de {mes}/{anio}")
    if lectura.get("declarado"):
        exp["declarado_antes"] = {**lectura["declarado"], "doc": doc}
        tomado.append(f"declaración anterior, periodo {lectura['declarado'].get('periodo')}")
    if lectura.get("constancia"):
        c = {**lectura["constancia"], "doc": doc}
        anotar_envio(exp, c)
        tomado.append(f"N.° de orden {c['orden']}, periodo {c['periodo']}" if c["orden"] else "envío del FV 3800")
    if lectura.get("resumen"):
        tomado.append(lectura["resumen"])
    completar_acciones(exp)
    return tomado


def _de_la_tabla(exp: dict, fila: dict, entre: list[dict]) -> dict | None:
    """«LUIS SUPUESTO» o «ANA MARIA»: basta una parte del nombre si solo le corresponde a uno."""
    if fila["num_doc"] and (igual := [s for s in entre if datos_socio(exp, s)["num_doc"] == fila["num_doc"]]):
        return igual[0]
    palabras = set(re.findall(r"\w{2,}", plano(fila["nombres"])))
    posibles = [s for s in entre if palabras and palabras <= set(re.findall(r"\w{2,}", plano(datos_socio(exp, s)["nombres"])))]
    return posibles[0] if len(posibles) == 1 else None


def _fusionar_tabla(exp: dict, lectura: dict, doc: str) -> list[str]:
    """La hoja del equipo con las acciones de cada socio. También sirve para los dueños de una empresa socia, si los nombres son los suyos."""
    tabla, avisos = lectura["tabla"], lectura.setdefault("avisos", [])
    grupos = [(None, accionistas(exp))] + [(e, [socio_por_id(exp, d["socio"]) for d in e["duenos"]]) for e in exp["socios"] if e["duenos"]]
    empresa, pares = max(((e, [(f, _de_la_tabla(exp, f, entre)) for f in tabla]) for e, entre in grupos), key=lambda g: sum(bool(s) for _, s in g[1]))
    if not any(s for _, s in pares):
        avisos.append("Los nombres de la hoja no coinciden con los socios. Sube primero la Ficha RUC o agrega a los socios, y vuelve a subir la hoja.")
        return []
    if faltan := [f["nombres"].title() for f, s in pares if not s]:
        avisos.append(f"En la hoja figura {', '.join(faltan)}, y no se reconoce entre los socios. Agrégalo o revisa el nombre.")
    if len({s["id"] for _, s in pares if s}) < sum(bool(s) for _, s in pares):
        avisos.append("Dos filas de la hoja parecen ser de la misma persona. Revisa los nombres completos.")
        return []
    partes = porcentajes([f["acciones"] for f in tabla]) if all(f["acciones"] for f in tabla) else [f["porcentaje"] for f in tabla]
    for (f, s), parte in zip(pares, partes):
        if s and empresa:
            _corregir(exp, f"{empresa['id']}>{s['id']}", "porcentaje", parte, doc)
        elif s and f["acciones"]:
            poner(exp, s["id"], "acciones", f["acciones"], doc, "texto")
            poner(exp, s["id"], "valor_nominal", f["valor_nominal"], doc, "texto")
        elif s:
            _corregir(exp, s["id"], "porcentaje", parte, doc)
    que = "acciones" if tabla[0]["acciones"] and not empresa else "porcentaje"
    return [f"{que} de {', '.join(nombre_corto(exp, s) for _, s in pares if s)}" + (f", dueños de {nombre_corto(exp, empresa)}" if empresa else "")]


def _corregir(exp: dict, donde: str, campo: str, valor, doc: str) -> None:
    """La hoja se hace para corregir el porcentaje de la Ficha RUC: vale más que él. Lo escrito a mano no se pisa."""
    objeto = objeto_de(exp, donde)
    if objeto["origen"].get(campo, {}).get("via") in ("mano", "elegido"):
        poner(exp, donde, campo, valor, doc, "texto")
    elif valor:
        escribir_a_mano(exp, donde, campo, valor)
        objeto["origen"][campo] = {"doc": doc, "via": "texto"}


def declarado_en(exp: dict, periodo: str) -> dict | None:
    """Lo que se envió en ese periodo, según el Excel que se subió."""
    antes = exp["declarado_antes"] or {}
    return antes if antes.get("socios") and antes.get("periodo") == periodo else None


def olvidar_porcentajes(exp: dict) -> None:
    """Si se saben las acciones de todos, no hay que elegir entre los porcentajes redondeados de dos documentos: ninguno se usa."""
    socios = {s["id"] for s in accionistas(exp)}
    if socios and all((socio_por_id(exp, i)["acciones"] or 0) > 0 for i in socios):
        exp["conflictos"] = [c for c in exp["conflictos"] if not (c["campo"] == "porcentaje" and c["donde"] in socios)]


def anotar_envio(exp: dict, envio: dict) -> None:
    """Agrega un envío al historial, por fecha. Si ya estaba con ese número de orden, conserva lo que se sabía de él."""
    previo = next((h for h in exp["historial"] if envio.get("orden") and h.get("orden") == envio["orden"]), {})
    completo = {**previo, **{k: v for k, v in envio.items() if v not in ("", None)}}
    exp["historial"] = sorted([h for h in exp["historial"] if h is not previo] + [completo], key=lambda h: h.get("fecha") or "")


def _acomodar_persona(exp: dict, p: dict, doc: str, via: str) -> str:
    num, nombres = p.get("num_doc", ""), p.get("nombres", "")
    if not num and not nombres:  # el reverso de un DNI: trae la dirección, pero no dice de quién es
        datos = {k: v for k, v in p.items() if k in SIN_DUENO and v}
        return acomodar_datos(exp, {"datos": datos, "union": False, "menciona": "", "doc": doc, "via": via}) if datos else ""
    rep = exp["representante"]
    socio = buscar_socio(exp, num, nombres)
    es_del_rep = bool((num and rep["num_doc"] == num) or
                      (nombres and rep["nombres"] and not (num and rep["num_doc"]) and mismas_palabras(nombres, rep["nombres"])))
    if es_del_rep:
        for campo in CAMPOS_PERSONA:
            poner(exp, "rep", campo, p.get(campo), doc, via)
    if socio:
        suyo = _para_no_residente(socio, p)
        for campo in CAMPOS_SOCIO + ([] if socio["es_rep"] else CAMPOS_PERSONA):
            poner(exp, socio["id"], campo, suyo.get(campo), doc, via)
    if es_del_rep or socio:
        return f"datos de {nombres.title() or num}"
    for s in exp["socios"]:
        if num and s["doc_conyuge"] == num or nombres and s["conyuge"] and mismas_palabras(s["conyuge"], nombres):
            poner(exp, s["id"], "doc_conyuge", num, doc, via)
            poner(exp, s["id"], "conyuge", nombres, doc, via)
            poner(exp, s["id"], "regimen_desde", p.get("regimen_desde"), doc, via)
            s["pareja"] = {k: v for k, v in p.items() if k in PROPIOS_DE_LA_PAREJA} | {"doc": doc, "via": via}
            return f"documento del cónyuge de {nombre_corto(exp, s)}"
    previa = next((x for x in exp["personas_sueltas"] if num and x.get("num_doc") == num), {})
    exp["personas_sueltas"] = [x for x in exp["personas_sueltas"] if x is not previa]
    exp["personas_sueltas"].append({**previa, **{k: v for k, v in p.items() if v not in ("", None)}, "doc": doc, "via": via})
    return f"documento de {nombres.title() or num}, que todavía no figura como socio ni gerente"


# ── Documentos de alguien que no es socio ni gerente ──────────────────────────
CON_PAREJA = ("02", "05")
SIN_DUENO = ("nacimiento", "domicilio", "correo", "telefono", "estado_civil", "conyuge", "doc_conyuge", "regimen", "regimen_desde")
PROPIOS_DE_LA_PAREJA = CAMPOS_PERSONA + ["estado_civil"]


def posibles_parejas(exp: dict, p: dict) -> list[dict]:
    """Socios de quienes esta persona puede ser pareja: con 10% o más y sin otra pareja anotada."""
    return [a["socio"] for a in analizar(exp) if a["califica"] and not a["socio"]["sin_acciones"]
            and not a["socio"]["doc_conyuge"] and a["socio"]["estado_civil"] in ("", *CON_PAREJA)
            and a["socio"]["num_doc"] != p.get("num_doc")]


def pareja_probable(exp: dict, p: dict) -> tuple[dict, str] | None:
    """El socio de quien parece ser pareja y la pista. Es una sugerencia: la confirma una persona."""
    if p.get("estado_civil") not in CON_PAREJA:
        return None
    mismas = [s for s in posibles_parejas(exp, p)
              if p.get("domicilio") and _misma_casa(p["domicilio"], datos_socio(exp, s)["domicilio"])]
    if len(mismas) != 1:
        return None
    return mismas[0], f"figura con estado civil {'casado(a)' if p['estado_civil'] == '02' else 'unión de hecho'} y vive en la misma dirección"


def _misma_casa(a: str, b: str) -> bool:
    """Misma dirección y mismo número de puerta: dos vecinos de la misma calle no cuentan."""
    numeros = lambda t: set(re.findall(r"\d+", t or ""))
    return bool(numeros(a) & numeros(b)) and iguales("domicilio", a, b)


def anotar_pareja(exp: dict, indice: int, sid: str) -> str:
    """El documento suelto es de la pareja de un socio: completa los datos de la pareja en la ficha del socio."""
    p, s = exp["personas_sueltas"].pop(indice), socio_por_id(exp, sid)
    doc, via = p["doc"], p["via"]
    if s["estado_civil"] not in CON_PAREJA:
        escribir_a_mano(exp, sid, "estado_civil", p.get("estado_civil") if p.get("estado_civil") in CON_PAREJA else "02")
    s["pareja"] = {k: v for k, v in p.items() if k in PROPIOS_DE_LA_PAREJA} | {"doc": doc, "via": via}
    poner(exp, sid, "doc_conyuge", p.get("num_doc"), doc, via)
    poner(exp, sid, "conyuge", p.get("nombres"), doc, via)
    if s["estado_civil"] == "05":
        poner(exp, sid, "regimen", "03", "sale del estado civil", "sugerida")
    else:  # el Código Civil presume gananciales si no se eligió separación de patrimonios
        poner(exp, sid, "regimen", "01", "el régimen usual si no hay separación de patrimonios inscrita", "calculo")
    _cambiar_tomado(exp, p, f"documento de la pareja de {nombre_corto(exp, s)}")
    return nombre_corto(exp, s)


def anotar_socio_suelto(exp: dict, indice: int) -> str:
    p = exp["personas_sueltas"].pop(indice)
    _acomodar_en(exp, agregar_socio(exp), p)
    _cambiar_tomado(exp, p, f"datos de {(p.get('nombres') or p.get('num_doc') or '').title()}")
    return (p.get("nombres") or "").title()


def anotar_dueno_suelto(exp: dict, indice: int, eid: str) -> str:
    """El documento suelto es de un dueño de la empresa socia."""
    p = exp["personas_sueltas"].pop(indice)
    s = agregar_dueno(exp, eid)
    _acomodar_en(exp, s, _para_no_residente(s, p))
    _cambiar_tomado(exp, p, f"datos de {(p.get('nombres') or p.get('num_doc') or '').title()}")
    return (p.get("nombres") or "").title()


def descartar_suelta(exp: dict, indice: int) -> None:
    p = exp["personas_sueltas"].pop(indice)
    _cambiar_tomado(exp, p, f"documento de {(p.get('nombres') or p.get('num_doc') or '').title()}, que no va en esta declaración")


def _acomodar_en(exp: dict, s: dict, p: dict) -> None:
    for campo in CAMPOS_PERSONA + CAMPOS_SOCIO:
        poner(exp, s["id"], campo, p.get(campo), p["doc"], p["via"])


def _cambiar_tomado(exp: dict, p: dict, texto: str) -> None:
    for d in exp["documentos"]:
        if d["nombre"] == p["doc"]:
            d["tomado"] = [texto if t.startswith("documento de ") and "todavía no figura" in t else t for t in d["tomado"]]


def pareja_declarada(exp: dict, s: dict) -> dict | None:
    """La ficha de la pareja, si se decidió declararla también."""
    return next((x for x in exp["socios"] if x["sin_acciones"] and any(p["socio"] == s["id"] for p in x["parientes"])), None)


def pareja_es_socia(exp: dict, s: dict) -> bool:
    return bool(s["doc_conyuge"]) and any(plano_doc(datos_socio(exp, x)["num_doc"]) == plano_doc(s["doc_conyuge"]) for x in accionistas(exp) if x is not s)


def declarar_pareja(exp: dict, sid: str) -> dict:
    """Criterio del contador: la pareja que no figura como socia se declara por propiedad indirecta (fila R=02, S=08)."""
    s = socio_por_id(exp, sid)
    titular, datos = datos_socio(exp, s), s["pareja"]
    doc, via = datos.get("doc", f"ficha de {nombre_corto(exp, s)}"), datos.get("via", "texto")
    nueva = agregar_socio(exp)
    nueva.update(sin_acciones=True, relacion="", parientes=[{"socio": sid, "relacion": "08", "fila": True}])
    nueva["origen"].pop("relacion", None)
    suyos = {**{c: datos.get(c) for c in CAMPOS_PERSONA}, "num_doc": s["doc_conyuge"], "nombres": s["conyuge"], "estado_civil": s["estado_civil"],
             "conyuge": titular["nombres"], "doc_conyuge": titular["num_doc"], "regimen": s["regimen"], "regimen_desde": s["regimen_desde"]}
    for campo, valor in suyos.items():
        leido = campo in CAMPOS_PERSONA and campo not in ("num_doc", "nombres")  # lo demás ya se confirmó en la ficha del socio
        poner(exp, nueva["id"], campo, valor, doc, via if leido else "texto")
    return nueva


# ── Datos que llegan en un mensaje, sin decir de quién son ────────────────────
def grupos_de_pareja(exp: dict) -> list[list[dict]]:
    """Quienes se declaran, juntando en un mismo grupo a los que son pareja entre sí."""
    grupos: list[list[dict]] = []
    for a in analizar(exp):
        s = a["socio"]
        if a["califica"]:
            suyo = next((g for g in grupos if any(_son_pareja(exp, s, x) for x in g)), None)
            if suyo:
                suyo.append(s)
            else:
                grupos.append([s])
    return grupos


def _son_pareja(exp: dict, s: dict, t: dict) -> bool:
    a, b = (plano_doc(datos_socio(exp, x)["num_doc"]) for x in (s, t))
    return bool(b and plano_doc(s["doc_conyuge"]) == b) or bool(a and plano_doc(t["doc_conyuge"]) == a) or \
        any(p["socio"] == y["id"] and p["relacion"] == "08" for x, y in ((s, t), (t, s)) for p in x["parientes"])


def desde_regimen(exp: dict, s: dict) -> str:
    """Desde cuándo rige su régimen patrimonial. Si su pareja también está en el expediente, vale la fecha de cualquiera de los dos."""
    return s["regimen_desde"] or next((t["regimen_desde"] for t in exp["socios"] if t is not s and t["regimen_desde"] and _son_pareja(exp, s, t)), "")


def describir_datos(d: dict) -> str:
    """«fecha de matrimonio 15/08/2012, teléfono 900000001»."""
    nombre = {"regimen_desde": "fecha de la unión de hecho" if d.get("union") else "fecha de matrimonio"}
    valor = lambda c, v: corta(v) if c in ("regimen_desde", "nacimiento") else CATALOGOS[c].get(v, v) if c in ("regimen", "estado_civil") else v
    return ", ".join(f"{nombre.get(c, ETIQUETAS.get(c, c).lower())} {valor(c, v)}" for c, v in d["datos"].items())


def solo_de_pareja(d: dict) -> bool:
    return set(d["datos"]) <= {"regimen_desde", "regimen", "conyuge", "doc_conyuge"}


def acomodar_datos(exp: dict, d: dict) -> str:
    """Un dato de matrimonio se anota solo si no hay duda de qué pareja es. Lo demás se pregunta: queda en datos_sueltos."""
    if solo_de_pareja(d) and (grupo := _pareja_del_mensaje(exp, d)):
        return anotar_datos(exp, d, [s["id"] for s in grupo])
    exp["datos_sueltos"].append(d)
    return f"{describir_datos(d)}. Falta decir de quién es"


def _pareja_del_mensaje(exp: dict, d: dict) -> list[dict] | None:
    grupos, palabras = grupos_de_pareja(exp), set(re.findall(r"\w{3,}", plano(d.get("menciona"))))
    nombrada = lambda s: any(len(palabras & set(re.findall(r"\w{3,}", plano(n)))) >= 2 for n in (datos_socio(exp, s)["nombres"], s["conyuge"]))
    if len(con_nombre := [g for g in grupos if any(nombrada(s) for s in g)]) == 1:
        return con_nombre[0]
    casados = [g for g in grupos if any(s["estado_civil"] in CON_PAREJA for s in g)]
    sin_saber = [g for g in grupos if all(not s["estado_civil"] for s in g)]
    posibles = casados + sin_saber
    return posibles[0] if len(posibles) == 1 else None


def anotar_datos(exp: dict, d: dict, de: list[str], elegido: bool = False) -> str:
    """Pone los datos en la ficha de cada uno. elegido: lo indicó una persona, no lo dedujo la app."""
    for sid in de:
        s = socio_por_id(exp, sid)
        for campo, valor in d["datos"].items():
            donde = "rep" if s and s["es_rep"] and campo in CAMPOS_PERSONA else sid
            if len(de) > 1 and campo in ("conyuge", "doc_conyuge"):  # son pareja entre sí: cada uno tiene la suya
                continue
            if donde != "rep" or campo in CAMPOS_PERSONA:
                poner(exp, donde, campo, valor, d["doc"], d["via"])
        if s and d["datos"].get("regimen_desde") and s["estado_civil"] not in CON_PAREJA:  # si hay fecha, tiene pareja
            civil = "05" if d.get("union") else "02"
            if elegido:
                escribir_a_mano(exp, sid, "estado_civil", civil)
            else:
                poner(exp, sid, "estado_civil", civil, d["doc"], "calculo")
    return f"{describir_datos(d)}, de {' y '.join(nombre_de(exp, sid) for sid in de)}"


def resolver_datos(exp: dict, indice: int, de: list[str]) -> str:
    """Una persona indicó de quién son. Sin nadie, no van en esta declaración."""
    d = exp["datos_sueltos"].pop(indice)
    return _anotar_en(exp, d, anotar_datos(exp, d, de, elegido=True) if de else f"{describir_datos(d)}, que no va en esta declaración")


def relacionar_datos(exp: dict, juntos: dict[str, list[dict]]) -> None:
    """Los datos que no dicen de quién son se anotan solos si no hay duda. Si la hay, quedan para preguntar.

    juntos: documento → personas de los DNI que se subieron con él.
    """
    for d in [d for d in exp["datos_sueltos"] if not solo_de_pareja(d)]:
        if not (dueno := _dueno_probable(exp, d, juntos.get(d["doc"], []))):
            continue
        exp["datos_sueltos"] = [x for x in exp["datos_sueltos"] if x is not d]
        if isinstance(dueno, dict):  # su DNI todavía no es de un socio ni del gerente
            dueno.update({k: v for k, v in d["datos"].items() if k in ("telefono", "correo") or not dueno.get(k)})
            _anotar_en(exp, d, f"{describir_datos(d)}, de {(dueno.get('nombres') or dueno.get('num_doc')).title()}")
            continue
        s = socio_por_id(exp, dueno)
        objeto = objeto_de(exp, "rep" if dueno == "rep" or s["es_rep"] else dueno)
        for campo in ("telefono", "correo"):  # el que acaba de dar vale más que el de la Ficha RUC, pero no más que el escrito a mano
            if d["datos"].get(campo) and objeto["origen"].get(campo, {}).get("via") not in (None, "mano"):
                objeto[campo] = ""
        _anotar_en(exp, d, anotar_datos(exp, d, [dueno]))


def _dueno_probable(exp: dict, d: dict, juntas: list[dict]) -> str | dict | None:
    """«rep», el id del socio o la persona suelta. Primero, a quien nombran el correo o el archivo; luego, el único DNI que vino con el dato."""
    gente = [(s["id"], datos_socio(exp, s)) for s in exp["socios"] if not s["es_empresa"]]
    if not any(s["es_rep"] for s in exp["socios"]) and (exp["representante"]["num_doc"] or exp["representante"]["nombres"]):
        gente.append(("rep", exp["representante"]))
    gente += [(p, p) for p in exp["personas_sueltas"]]
    es = lambda p, num, nombres: bool(num and p.get("num_doc") == num or nombres and p.get("nombres") and mismas_palabras(p["nombres"], nombres))
    pareja = d["datos"].get("doc_conyuge"), d["datos"].get("conyuge")
    gente = [(quien, p) for quien, p in gente if (p.get("num_doc") or p.get("nombres")) and not es(p, *pareja)]
    pistas = re.sub(r"[^A-Z]", "", plano(f"{d['datos'].get('correo', '').partition('@')[0]} {d['doc'].rpartition('.')[0]}"))
    puntos = [sum(t in pistas for t in set(re.findall(r"[A-Z]{4,}", plano(p["nombres"])))) if p.get("nombres") else 0 for _, p in gente]
    if puntos and max(puntos) and puntos.count(max(puntos)) == 1:
        return gente[puntos.index(max(puntos))][0]
    if juntas:
        suyos = [quien for quien, p in gente if any(es(p, j.get("num_doc"), j.get("nombres")) for j in juntas)]
        distintas = {plano_doc(j.get("num_doc")) or plano(j.get("nombres")) for j in juntas}
        return suyos[0] if len(suyos) == len(distintas) == 1 else None
    return gente[0][0] if len(gente) == 1 and "domicilio" not in d["datos"] else None  # una dirección sola puede ser de su pareja


def _anotar_en(exp: dict, d: dict, texto: str) -> str:
    for x in exp["documentos"]:
        if x["nombre"] == d["doc"]:
            x["tomado"] = [texto if t.startswith(describir_datos(d)) else t for t in x["tomado"]]
    return texto


# ── Empresas socias: quién está detrás ────────────────────────────────────────
def es_dueno(exp: dict, sid: str) -> bool:
    """¿Figura entre los dueños de alguna empresa del expediente?"""
    return any(d["socio"] == sid for s in exp["socios"] for d in s["duenos"])


def agregar_dueno(exp: dict, eid: str, es_empresa: bool = False, sid: str = "") -> dict:
    """Dueño de una empresa socia: alguien nuevo, o alguien que ya está en el expediente (sid)."""
    empresa, s = socio_por_id(exp, eid), socio_por_id(exp, sid) if sid else None
    if not s:
        s = socio_vacio()
        s.update(detras=True, es_empresa=es_empresa)
        if not empresa["es_residente"]:  # lo usual; se cambia en su ficha
            s.update(es_residente=False, tipo_doc="08", nacionalidad="")
        elif es_empresa:
            s["tipo_doc"] = "06"
        exp["socios"].append(s)
    if not any(d["socio"] == s["id"] for d in empresa["duenos"]):
        empresa["duenos"].append({"socio": s["id"], "porcentaje": None, "origen": {}, "pendientes": []})
    return s


def pueden_ser_duenos(exp: dict, eid: str) -> list[dict]:
    """Quienes ya están en el expediente y pueden ser también dueños de esta empresa. Una empresa no puede ser dueña de sí misma, ni en cadena."""
    def debajo(sid: str, vistos: set) -> set:
        for d in (socio_por_id(exp, sid) or {"duenos": []})["duenos"]:
            if d["socio"] not in vistos:
                vistos.add(d["socio"])
                debajo(d["socio"], vistos)
        return vistos
    ya = {d["socio"] for d in socio_por_id(exp, eid)["duenos"]}
    return [s for s in exp["socios"] if s["id"] != eid and s["id"] not in ya and eid not in debajo(s["id"], set())
            and (datos_socio(exp, s)["nombres"] or datos_socio(exp, s)["num_doc"])]


def quitar_dueno(exp: dict, eid: str, sid: str) -> None:
    empresa = socio_por_id(exp, eid)
    empresa["duenos"] = [d for d in empresa["duenos"] if d["socio"] != sid]
    _limpiar_duenos(exp)


def quitar_socio(exp: dict, sid: str) -> None:
    """Lo saca de los socios. Si además es dueño de una empresa socia, su ficha queda solo como dueño."""
    s = socio_por_id(exp, sid)
    if not s["detras"] and es_dueno(exp, sid):
        s.update(detras=True, sin_acciones=False, acciones=None, porcentaje=None)
    else:
        exp["socios"] = [x for x in exp["socios"] if x["id"] != sid]
    _limpiar_duenos(exp)


def _limpiar_duenos(exp: dict) -> None:
    """Quita los vínculos con quien ya no está y las fichas que solo existían como dueños de una empresa retirada."""
    while True:
        ids = {s["id"] for s in exp["socios"]}
        for s in exp["socios"]:
            s["duenos"] = [d for d in s["duenos"] if d["socio"] in ids]
        quedan = [s for s in exp["socios"] if not s["detras"] or es_dueno(exp, s["id"])]
        if len(quedan) == len(exp["socios"]):
            break
        exp["socios"] = quedan
    exp["conflictos"] = [c for c in exp["conflictos"] if objeto_de(exp, c["donde"]) is not None]


def _para_no_residente(s: dict, p: dict) -> dict:
    """De quien no reside en Perú, el Excel acepta TIN u ID: su pasaporte o su documento de otro país va como ID. Si ya tiene TIN, se queda con el TIN."""
    if s["es_residente"] or p.get("tipo_doc") not in ("01", "04", "07", "09"):
        return p
    if s["tipo_doc"] == "08" and s["num_doc"]:
        return {k: v for k, v in p.items() if k not in ("tipo_doc", "num_doc")}
    return {**p, "tipo_doc": "09"}


def empresa_socia_de(exp: dict, lectura: dict) -> dict | None:
    """La empresa socia de la que trata el documento, si no es de la empresa que declara."""
    e, propia = lectura.get("empresa") or {}, exp["empresa"]
    ruc, razon = plano_doc(e.get("ruc") or lectura.get("socia", {}).get("num_doc")), _razon_base(e.get("razon_social", ""))
    if (ruc and ruc == propia["ruc"]) or (razon and razon == _razon_base(propia["razon_social"])):
        return None
    return next((s for s in exp["socios"] if s["es_empresa"] and ((ruc and plano_doc(s["num_doc"]) == ruc) or (razon and _razon_base(s["nombres"]) == razon))), None)


def _fusionar_socia(exp: dict, socia: dict, lectura: dict, doc: str) -> list[str]:
    """Un documento de la empresa socia (su contrato social, su Ficha RUC): completa sus datos y sus dueños. No toca a la empresa que declara."""
    via, nombre, tomado = lectura.get("via", "texto"), nombre_corto(exp, socia), []
    e = lectura.get("empresa") or {}
    datos = {"nombres": e.get("razon_social", ""), "num_doc": e.get("ruc", ""), **lectura.get("socia", {})}
    if datos["num_doc"]:
        datos["tipo_doc"] = "06" if e.get("ruc") else "08"
    for campo, valor in datos.items():
        if campo != "nombres" or not socia["nombres"]:
            poner(exp, socia["id"], campo, valor, doc, via)
    avisos = lectura.setdefault("avisos", [])
    if lectura.get("generado"):
        avisos.append(f"Este archivo de {nombre} está cifrado por SUNAT y no se puede leer. Basta con el Excel que lo generó.")
        return []
    if any(datos.values()):
        tomado.append(f"datos de {nombre}, empresa socia")
    duenos = lectura.get("socios") or []
    acciones, declarado = [d.get("acciones") or 0 for d in duenos], [d.get("porcentaje") for d in duenos]
    estan_todos = not all(declarado) or sum(declarado) > 99.9  # el Excel solo lleva a quienes tienen 10% o más: con ellos solos no sale el total
    partes = porcentajes(acciones) if duenos and all(acciones) and estan_todos else declarado
    if periodo := (lectura.get("declarado") or {}).get("periodo"):
        avisos.append(f"Son los dueños que {nombre} declaró en {periodo}. Confirma que siguen siendo los mismos.")
        if any(p.get("persona") for p in lectura.get("parentescos") or []):
            avisos.append(f"{nombre} también declaró a alguien por parentesco, sin acciones propias. Si corresponde, agrégalo en su ficha.")
    for d, parte in zip(duenos, partes):
        anotar_nombre(exp, d.get("num_doc", ""), d.get("nombres", ""), doc)
        s = buscar_socio(exp, d.get("num_doc", ""), d.get("nombres", ""))
        s = agregar_dueno(exp, socia["id"], bool(d.get("es_empresa")), s["id"] if s else "")
        if d.get("es_residente") is False and not s["es_rep"]:
            s["es_residente"] = False
        poner(exp, f"{socia['id']}>{s['id']}", "porcentaje", parte, doc, d.get("_via", {}).get("acciones", via))
        suyo = _para_no_residente(s, d)
        for campo in CAMPOS_PERSONA + ["estado_civil", "conyuge", "doc_conyuge", "regimen", "regimen_desde"]:
            if campo != "es_residente":
                poner(exp, "rep" if s["es_rep"] and campo in CAMPOS_PERSONA else s["id"], campo, suyo.get(campo), doc, d.get("_via", {}).get(campo, via))
    if duenos:
        tomado.append(f"{len(duenos)} dueño{'s' if len(duenos) != 1 else ''} de {nombre}")
        reacomodar(exp)
    return tomado


def traer_duenos(exp: dict, eid: str, otro: dict) -> list[str]:
    """La empresa socia también es cliente y está en la app: usa los socios de su expediente. Lo que allá falta confirmar, aquí también."""
    socios = []
    for s in accionistas(otro):
        d, rep = datos_socio(otro, s), otro["representante"]
        dato = {c: d[c] for c in CAMPOS_PERSONA + ["estado_civil", "conyuge", "doc_conyuge", "regimen", "regimen_desde", "acciones", "porcentaje", "es_empresa"]}
        por_confirmar = [c for c in s["pendientes"] if not (s["es_rep"] and c in CAMPOS_PERSONA)] + (rep["pendientes"] if s["es_rep"] else [])
        socios.append({**{c: v for c, v in dato.items() if v not in ("", None)}, "_via": {c: "claude" for c in por_confirmar}})
    lectura = {"tipo": "expediente", "via": "texto", "socios": socios}
    return _fusionar_socia(exp, socio_por_id(exp, eid), lectura, f"expediente de {titulo(otro)}")


def cadena(exp: dict) -> list[dict]:
    """Quién es dueño de quién, nivel por nivel. «parte» es su % en la empresa del nivel anterior; «total», su % en la empresa que declara."""
    pct = porcentaje_por_socio(exp)
    nivel = [{"socio": s["id"], "nivel": 1, "previo": None, "raiz": s["id"], "parte": pct.get(s["id"]), "total": pct.get(s["id"]) or 0.0,
              "camino": (s["id"],)} for s in accionistas(exp)]
    salida = []
    while nivel:
        salida += nivel
        siguiente = []
        for t in nivel:
            for d in (socio_por_id(exp, t["socio"])["duenos"] if socio_por_id(exp, t["socio"])["es_empresa"] else []):
                if d["socio"] not in t["camino"] and socio_por_id(exp, d["socio"]):
                    siguiente.append({"socio": d["socio"], "nivel": t["nivel"] + 1, "previo": t, "raiz": t["raiz"], "parte": d["porcentaje"],
                                      "total": t["total"] * (d["porcentaje"] or 0) / 100, "camino": (*t["camino"], d["socio"])})
        nivel = siguiente
    return salida


def por_cadena(exp: dict) -> dict[str, float]:
    """% que cada uno tiene a través de otras empresas: se multiplica en cada nivel y se suman los caminos."""
    suma: dict[str, float] = {}
    for t in cadena(exp):
        if t["nivel"] > 1:
            suma[t["socio"]] = suma.get(t["socio"], 0.0) + t["total"]
    return {k: round(v, 3) for k, v in suma.items()}


def porcentaje_total(exp: dict) -> dict[str, float]:
    """Directo más lo que tiene por otras empresas."""
    directo, indirecto = porcentaje_por_socio(exp), por_cadena(exp)
    return {s["id"]: round((directo.get(s["id"]) or 0.0) + indirecto.get(s["id"], 0.0), 3) for s in exp["socios"]}


def sin_resolver(exp: dict) -> dict[str, float]:
    """Empresas con 10% o más donde todavía puede haber alguien con 10% que no figura: id → qué % de sus dueños falta."""
    total, faltan = porcentaje_total(exp), {}
    for s in exp["socios"]:
        if s["es_empresa"] and total[s["id"]] >= MINIMO:
            falta = round(100 - sum(d["porcentaje"] or 0 for d in s["duenos"]), 3)
            if round(total[s["id"]] * falta / 100, 3) >= MINIMO or any(not d["porcentaje"] for d in s["duenos"]):
                faltan[s["id"]] = falta
    return faltan


def tramos_a_declarar(exp: dict) -> list[dict]:
    """Los tramos que van en el Excel de la cadena: del primer nivel, quien llega a 10% o lleva a un beneficiario; debajo, todos."""
    califica = {a["socio"]["id"] for a in analizar(exp) if a["califica"]}
    todos = cadena(exp)
    llevan = {t["raiz"] for t in todos if t["nivel"] > 1 and t["socio"] in califica}
    raices = {t["socio"] for t in todos if t["nivel"] == 1 and (t["total"] >= MINIMO or t["socio"] in califica | llevan)}
    return [t for t in todos if t["raiz"] in raices]


def empresas_intermediarias(exp: dict) -> list[dict]:
    """Las que hay que identificar en la cadena: con 10% o más, o por las que se llega a un beneficiario final."""
    califica, total = {a["socio"]["id"] for a in analizar(exp) if a["califica"]}, porcentaje_total(exp)
    paso = {i for t in cadena(exp) if t["nivel"] > 1 and t["socio"] in califica for i in t["camino"][:-1]}
    return [s for s in exp["socios"] if s["es_empresa"] and (s["id"] in paso or total[s["id"]] >= MINIMO)]


def pais_origen(s: dict) -> str:
    """Donde se constituyó. Si no se escribe otro, es el mismo donde reside."""
    return s["pais_origen"] or ("PE" if s["es_residente"] else s["pais_residencia"])


def lleva_cadena(exp: dict) -> bool:
    """¿Hay que adjuntar el Excel de la cadena de titularidad?"""
    return any(a["califica"] and a["cadena"] for a in analizar(exp))


def valores_por_cadena(exp: dict, sid: str) -> dict:
    """Los valores de la empresa que declara que le corresponden a través de otras empresas.

    SUNAT no explica cómo llenar estas columnas. Criterio de la app: la parte proporcional de las acciones de la empresa socia, y de ella
    también el valor nominal, el tipo, la fecha cierta y la custodia. Si llega por varias, los datos son de la que más le aporta.
    """
    aportes: dict[str, float] = {}
    for t in cadena(exp):
        if t["nivel"] > 1 and t["socio"] == sid:
            aportes[t["raiz"]] = aportes.get(t["raiz"], 0.0) + t["total"]
    if not aportes:
        return {}
    pct = porcentaje_por_socio(exp)
    acciones = [(socio_por_id(exp, raiz)["acciones"] or 0) * parte / pct[raiz] for raiz, parte in aportes.items() if pct.get(raiz)]
    principal = socio_por_id(exp, max(aportes, key=aportes.get))
    total = sum(acciones)
    holgura = 0.00001 * sum(socio_por_id(exp, raiz)["acciones"] or 0 for raiz in aportes)  # 66.667% de 600 da 400.002, pero son 400
    total = float(round(total)) if abs(total - round(total)) <= holgura else round(total, 3)
    return {**{c: principal[c] for c in ("tipo_valor", "valor_nominal", "tipo_acciones", "fecha_cierta", "custodia")}, "acciones": total}


# ── Porcentajes y quién califica ──────────────────────────────────────────────
def porcentaje_por_socio(exp: dict) -> dict[str, float | None]:
    """Si todos tienen acciones, el porcentaje se calcula. Si no, vale el escrito o leído."""
    socios = accionistas(exp)
    acciones = [s.get("acciones") or 0 for s in socios]
    indirectos = {s["id"]: 0.0 for s in exp["socios"] if s["sin_acciones"]}
    if socios and all(a > 0 for a in acciones):
        return {s["id"]: p for s, p in zip(socios, porcentajes(acciones))} | indirectos
    return {s["id"]: s.get("porcentaje") for s in socios} | indirectos


def completar_acciones(exp: dict) -> None:
    """Con capital, valor nominal y porcentaje se deduce el número de acciones. Queda por confirmar."""
    capital = exp["empresa"]["capital"]
    if not capital:
        return
    for s in accionistas(exp):
        if not s.get("acciones") and s.get("porcentaje") and s.get("valor_nominal"):
            valor = round(capital * s["porcentaje"] / 100 / s["valor_nominal"], 3)
            poner(exp, s["id"], "acciones", valor, "capital × porcentaje", "calculo")


# Qué es el otro socio de esta persona. SUNAT habla de tener acciones «por intermedio de sus parientes»: el código nombra a ese pariente.
# Su lista no trae estos cuatro vínculos, pero cuentan igual para sumar porcentajes.
FUERA_DE_LISTA = {"HP": "Hijo(a)", "HM": "Hijo(a)", "YN": "Yerno o nuera", "PP": "Cónyuge de su padre o madre"}
AL_REVES = {"01": "HP", "HP": "01", "02": "HM", "HM": "02", "03": "03", "04": "05", "05": "04", "06": "YN", "YN": "06", "07": "PP", "PP": "07", "08": "08"}


def nombre_parentesco(codigo: str) -> str:
    return FUERA_DE_LISTA.get(codigo) or CATALOGOS["relacion_titular"].get(codigo, "")


def marcar_pariente(exp: dict, sid: str, tid: str, relacion: str) -> None:
    """tid es (padre, madre, hijo…) de sid. Lo anota en las dos fichas; relacion vacía lo quita de las dos."""
    pct = porcentaje_total(exp)
    for uno, otro, codigo in ((sid, tid, relacion), (tid, sid, AL_REVES.get(relacion, ""))):
        s = socio_por_id(exp, uno)
        s["parientes"] = [p for p in s["parientes"] if p["socio"] != otro]
        if codigo:
            s["parientes"].append({"socio": otro, "relacion": codigo, "fila": codigo not in FUERA_DE_LISTA and (pct.get(uno) or 0) < MINIMO})


def analizar(exp: dict) -> list[dict]:
    """Por socio: porcentaje directo, el que tiene por otras empresas, el de sus parientes, si es beneficiario final y por qué."""
    pct, indirecto, total = porcentaje_por_socio(exp), por_cadena(exp), porcentaje_total(exp)
    faltan, salida = sin_resolver(exp), []
    for s in exp["socios"]:
        directo, cad, propio = pct.get(s["id"]) or 0.0, indirecto.get(s["id"], 0.0), total[s["id"]]
        familia = sum(total.get(p["socio"], 0.0) for p in s["parientes"] if socio_por_id(exp, p["socio"]))
        tiene = _como_lo_tiene(exp, s["id"], directo, cad)
        if s["es_empresa"]:
            califica = False
            motivo = ("Es una empresa: faltan sus dueños." if s["id"] in faltan else "Es una empresa: se declara a sus dueños que llegan a 10%." if propio >= MINIMO
                      else "Falta su porcentaje." if not propio else "Es una empresa con menos de 10%: no hace falta ver a sus dueños.")
        elif s["sin_acciones"] and not cad:
            califica = familia >= MINIMO
            motivo = f"No tiene acciones. Se declara por las de su pareja ({fmt(familia)}%)." if califica else "No tiene acciones y su pareja no llega a 10%."
        elif propio >= MINIMO:
            califica, motivo = True, f"Tiene {tiene}."
        elif propio > 0 and round(propio + familia, 3) >= MINIMO:
            califica, motivo = True, f"Tiene {tiene} y suma {fmt(familia)}% de sus parientes."
        elif propio > 0:
            califica, motivo = False, f"Tiene {fmt(propio)}%, menos de 10%."
        else:
            califica, motivo = False, "Falta su porcentaje en la empresa socia." if s["detras"] else "Falta su porcentaje."
        salida.append({"socio": s, "directo": directo, "cadena": cad, "total": propio, "familia": round(familia, 3), "califica": califica, "motivo": motivo})
    return salida


def _como_lo_tiene(exp: dict, sid: str, directo: float, cad: float) -> str:
    """«40% directo», «49.5% a través de Alfa Sur Srl» o las dos cosas."""
    if not cad:
        return f"{fmt(directo)}% directo"
    raices = list(dict.fromkeys(t["raiz"] for t in cadena(exp) if t["nivel"] > 1 and t["socio"] == sid))
    por = f"{fmt(cad)}% a través de {' y '.join(nombre_corto(exp, socio_por_id(exp, r)) for r in raices)}"
    return f"{fmt(directo)}% directo y {por}: {fmt(directo + cad)}% en total" if directo else por


def es_simplificado(exp: dict) -> bool:
    """Un solo beneficiario, residente y con 10% o más directo: se declara en la web, sin Excel."""
    bf = [a for a in analizar(exp) if a["califica"]]
    return (len(bf) == 1 and bf[0]["directo"] >= MINIMO and not bf[0]["cadena"] and not any(p["fila"] for p in bf[0]["socio"]["parientes"])
            and bool(datos_socio(exp, bf[0]["socio"])["es_residente"]) and not sin_resolver(exp)
            and bool(exp["representante"]["es_residente"]))  # la web no deja cambiar el país de residencia


def forma_de_presentar(exp: dict) -> dict:
    """{'simple': True, False o None, 'titulo', 'motivo'}: formulario simplificado o Excel, y por qué. None si aún faltan datos."""
    analisis = analizar(exp)
    pct = porcentaje_por_socio(exp)
    if not analisis or any(not pct.get(s["id"]) for s in accionistas(exp)):
        return {"simple": None, "titulo": "Falta saber quiénes son los socios",
                "motivo": "Con los socios y sus porcentajes, aquí se dice si va el formulario simplificado o el Excel."}
    bf = [a for a in analisis if a["califica"]]
    nombre = lambda a: f"{nombre_corto(exp, a['socio'])} ({fmt(a['total'])}%)"
    if es_simplificado(exp):
        otros = [nombre(a) for a in analisis if not a["califica"] and not a["socio"]["detras"]]
        motivo = f"Hay un solo beneficiario final: {nombre(bf[0])}. Tiene 10% o más a su nombre y reside en Perú."
        if otros:
            motivo += f" No llega{'n' if len(otros) > 1 else ''} a 10%: {', '.join(otros)}."
        return {"simple": True, "titulo": "Formulario simplificado", "motivo": motivo + " Se llena en la web de SUNAT, sin Excel."}
    if faltan := sin_resolver(exp):
        nombres = " y ".join(nombre_corto(exp, socio_por_id(exp, i)) for i in faltan)
        motivo = (f"Una empresa es dueña de parte de esta: se declara a las personas que están detrás. Faltan los dueños de {nombres}. "
                  "Con ellos, la app llena también el Excel de la cadena de titularidad.")
    elif lleva_cadena(exp):
        motivo = "Una empresa es dueña de parte de esta: se declara a las personas que están detrás. Se adjunta además el Excel de la cadena de titularidad, que la app llena."
    elif len(bf) > 1:
        motivo = f"Hay {len(bf)} beneficiarios finales y el formulario simplificado admite uno solo."
    elif not bf:
        motivo = "Ningún socio llega a 10%."
    elif not datos_socio(exp, bf[0]["socio"])["es_residente"]:
        motivo = "El beneficiario final no reside en Perú."
    elif not exp["representante"]["es_residente"]:
        motivo = "El representante legal no reside en Perú, y el formulario simplificado no deja cambiar el país."
    else:
        motivo = "El beneficiario final también se declara por propiedad indirecta."
    return {"simple": False, "titulo": "Con el Excel de SUNAT", "motivo": motivo}


def fmt(numero) -> str:
    """Hasta 3 decimales y sin ceros de relleno: 66.667, 50, 12.5."""
    if numero in (None, ""):
        return ""
    return f"{round(float(numero), 3):.3f}".rstrip("0").rstrip(".")


# ── Filas de la hoja BENEFICIARIOS ────────────────────────────────────────────
def _fila_persona(p: dict, rol: str) -> dict:
    fila = {"C": rol, "D": "1" if p["es_residente"] else "0", "E": p["tipo_doc"], "F": plano_doc(p["num_doc"]),
            "G": p["nombres"].upper().strip(), "I": a_fecha(p["nacimiento"]), "J": p["nacionalidad"],
            "K": p["domicilio"].strip(), "L": p["relacion"], "M": p["telefono"].strip(), "N": p["correo"].strip()}
    if not p["es_residente"]:
        fila["H"] = p["pais_residencia"]
    return fila


def _valores(de: dict, porcentaje: float, fecha_formato: str) -> dict:
    return {"Y": de["tipo_valor"], "Z": fmt(de["acciones"]), "AA": fmt(porcentaje), "AB": fmt(de["valor_nominal"]),
            "AC": de["tipo_acciones"].upper().strip(), "AD": a_fecha(de["fecha_cierta"]), "AE": de["custodia"], "AF": a_fecha(fecha_formato)}


def plano_doc(numero: str) -> str:
    return re.sub(r"\s+", "", str(numero or "")).upper()


def fecha_que_va(s: dict) -> str:
    """«Fecha de presentación del formato o envío de la comunicación»: la del formato firmado o, si aún no lo entrega, la de la comunicación."""
    return s["fecha_formato"] or s["fecha_comunicado"]


def falta_su_firma(exp: dict) -> list[dict]:
    """Beneficiarios a quienes se les comunicó y todavía no entregan su formato firmado."""
    return [a["socio"] for a in analizar(exp) if a["califica"] and a["socio"].get("fecha_comunicado") and not a["socio"]["fecha_formato"]]


def filas(exp: dict) -> list[dict]:
    """Una fila por representante y por cada propiedad de cada beneficiario final."""
    pct, indirecto = porcentaje_por_socio(exp), por_cadena(exp)
    salida = [_fila_persona(exp["representante"], "01")]
    for a in analizar(exp):
        if not a["califica"]:
            continue
        s = a["socio"]
        d = datos_socio(exp, s)
        base = _fila_persona({**d, "relacion": s["relacion"]}, "02")
        base["O"] = s["estado_civil"]
        if s["estado_civil"] in ("02", "05"):
            base["P"], base["Q"] = plano_doc(s["doc_conyuge"]), s["regimen"]

        if a["directo"]:
            salida.append({**base, "R": "01", **_valores(s, a["directo"], fecha_que_va(s))})
        if a["cadena"]:
            salida.append({**base, "R": "03", **_valores(valores_por_cadena(exp, s["id"]), a["cadena"], fecha_que_va(s))})
        for p in s["parientes"]:
            titular = socio_por_id(exp, p["socio"])
            if titular and p["fila"] and p["relacion"] not in FUERA_DE_LISTA:
                t, suyo = datos_socio(exp, titular), pct.get(titular["id"])
                de, cuanto = (titular, suyo) if suyo or titular["id"] not in indirecto else (valores_por_cadena(exp, titular["id"]), indirecto[titular["id"]])
                salida.append({**base, "R": "02", "S": p["relacion"], "T": t["tipo_doc"], "U": plano_doc(t["num_doc"]),
                               **_valores(de, cuanto or 0, fecha_que_va(s))})
    return salida


# ── Comparar con lo ya declarado ──────────────────────────────────────────────
def foto(exp: dict) -> dict:
    """Resumen de lo que se declara, para comparar la próxima vez."""
    rep = exp["representante"]
    return {"representante": {"num_doc": rep["num_doc"], "nombres": rep["nombres"]},
            "socios": [{"num_doc": datos_socio(exp, a["socio"])["num_doc"], "nombres": datos_socio(exp, a["socio"])["nombres"],
                        "porcentaje": a["total"], "domicilio": datos_socio(exp, a["socio"])["domicilio"],
                        "estado_civil": a["socio"]["estado_civil"]} for a in analizar(exp) if a["califica"]]}


def cambios(antes: dict | None, ahora: dict) -> list[str]:
    if not antes or "socios" not in antes:
        return []
    lista = []
    if antes.get("representante", {}).get("num_doc") and antes["representante"]["num_doc"] != ahora["representante"]["num_doc"]:
        lista.append(f"El representante legal pasó de {antes['representante']['nombres'].title()} a {ahora['representante']['nombres'].title()}.")
    viejos, nuevos = {s["num_doc"]: s for s in antes["socios"]}, {s["num_doc"]: s for s in ahora["socios"]}
    for doc in viejos.keys() - nuevos.keys():
        lista.append(f"Ya no se declara a {viejos[doc]['nombres'].title()}.")
    for doc in nuevos.keys() - viejos.keys():
        porcentaje = nuevos[doc]["porcentaje"]
        lista.append(f"Se agrega a {nuevos[doc]['nombres'].title()}, " + (f"con {fmt(porcentaje)}%." if porcentaje else "por las acciones de su pareja."))
    for doc in viejos.keys() & nuevos.keys():
        a, b = viejos[doc], nuevos[doc]
        if not iguales("porcentaje", a.get("porcentaje") or 0, b.get("porcentaje") or 0):
            lista.append(f"{b['nombres'].title()} pasó de {fmt(a['porcentaje'])}% a {fmt(b['porcentaje'])}%.")
        for campo in ("domicilio", "estado_civil"):
            if a.get(campo) and b.get(campo) and plano(a[campo]) != plano(b[campo]):
                lista.append(f"Cambió el {ETIQUETAS[campo].lower()} de {b['nombres'].title()}.")
    return lista
