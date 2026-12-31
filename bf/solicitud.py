"""Mensaje para pedirle al cliente lo que falta, con el motivo de cada cosa. No usa Streamlit.

Cada motivo lo lee el cliente: tiene que ser corto y cierto. Salen del instructivo del FV 3800, del formato del D.S. 003-2019-EF
y de las preguntas frecuentes de SUNAT.
"""
from __future__ import annotations

from datetime import date

from .carga import que_falta
from .modelo import MINIMO, analizar, datos_socio, desde_regimen, es_simplificado, mismas_palabras, nombre_corto, pareja_es_socia, sin_resolver
from .reglas import UIT, corta, estado_plazo, multa, que_me_toca

PARTES = {
    "personas": "Datos de las personas", "pareja": "Cónyuge o conviviente", "capital": "Capital y acciones", "socio_empresa": "Socio que es empresa",
    "parentesco": "Parentesco entre socios", "ingresos": "Ingresos de 2024", "contacto": "Contacto de la empresa", "anterior": "Declaración anterior",
}
CON_ACCIONES = ("SA", "SAC", "SAA", "")
CORRIGE = ("sustitutoria", "rectificatoria")


def _punto(pide: str, para: str, extra: str = "") -> dict:
    """Algo que se pide: qué, para qué (se puede ocultar) y una indicación que va siempre."""
    return {"pide": pide, "para": para, "extra": extra}


def _tiene_dni(exp: dict, persona: dict) -> bool:
    """¿Ya se subió su DNI?"""
    textos = [t.removeprefix("datos de ") for d in exp["documentos"] if d["tipo"] == "dni" for t in d["tomado"] if t.startswith("datos de ")]
    return any(t == persona["num_doc"] or (persona["nombres"] and mismas_palabras(t, persona["nombres"])) for t in textos)


def _personas(exp: dict) -> list[tuple[str, dict, dict | None]]:
    """(nombre, datos, socio) de cada persona a quien hay que pedirle algo; socio es None si es el gerente y no se declara como beneficiario.

    A un socio con menos de 10% no se le pide nada.
    """
    lista = []
    for a in analizar(exp):
        s = a["socio"]
        if not s["es_empresa"] and (a["califica"] or not (a["total"] or s["sin_acciones"] or s["detras"])):
            lista.append((nombre_corto(exp, s) + (", gerente" if s["es_rep"] else ""), datos_socio(exp, s), s))
    rep = exp["representante"]
    if not any(s["es_rep"] for _, _, s in lista) and (rep["nombres"] or exp["socios"]):
        lista.append((rep["nombres"].title() or "el gerente general", rep, None))
    return lista


def _de_las_personas(exp: dict, todo: bool) -> list[dict]:
    if not exp["socios"]:
        return [{"titulo": "Socios y gerente general", "puntos": [
            _punto("Nombres completos de todos los socios, con su número de acciones o porcentaje", "para saber quiénes tienen 10% o más y deben declararse."),
            _punto("Foto del DNI de cada socio y del gerente, por ambas caras", "para declarar sus datos tal como figuran en el documento."),
            _punto("Domicilio actual, teléfono y correo de cada socio y del gerente", "SUNAT los pide de cada persona que se declara."),
            _punto("Estado civil de cada socio", "SUNAT lo pide de cada beneficiario final.")]}]
    simple, grupos = es_simplificado(exp), {}
    for nombre, p, s in _personas(exp):
        fuera = not p["es_residente"]
        puntos, documento = [], "Documento de identidad o pasaporte, por ambas caras" if fuera else \
            "Foto del DNI, por ambas caras" if p["tipo_doc"] in ("", "01") else "Foto de su documento de identidad, por ambas caras"
        if todo or not _tiene_dni(exp, p):
            puntos.append(_punto(documento, "para declarar sus datos tal como figuran en el documento." if s else "SUNAT pide identificar al representante legal."))
        if s and (todo or not s["estado_civil"]):
            puntos.append(_punto("Estado civil actual (soltero, casado, conviviente, divorciado o viudo)", "SUNAT lo pide de cada beneficiario final."))
        if s or not simple:  # el formulario simplificado pide del gerente solo su documento y su nombre
            if fuera:
                puntos += _de_afuera(None if todo else p)
            elif todo or not p["domicilio"]:
                puntos.append(_punto("Domicilio actual, si es distinto al del DNI", "va en la declaración."))
            contacto = [t for t, c in (("teléfono", "telefono"), ("correo electrónico", "correo")) if todo or not p[c]]
            if contacto:
                varios = len(contacto) > 1
                puntos.append(_punto(" y ".join(contacto).capitalize(), f"{'van' if varios else 'va'} en el formato que firmará ante notario." if simple
                                     else f"SUNAT {'los' if varios else 'lo'} pide como dato de contacto."))
        if puntos:
            clave = (bool(s), tuple(x["pide"] for x in puntos))
            grupos.setdefault(clave, {"titulo": "Datos personales" if s else "Datos del gerente", "de": [], "puntos": puntos})["de"].append(nombre)
    return list(grupos.values())


def _de_la_pareja(exp: dict, todo: bool) -> list[dict]:
    tranquilidad = "" if any(s["sin_acciones"] for s in exp["socios"]) else " No necesitamos su teléfono, correo ni domicilio."
    dni = "SUNAT pide el número; el nombre va en el formato que firma el socio." + tranquilidad
    regimen = _punto("Régimen patrimonial (sociedad de gananciales o separación de patrimonios)",
                     "SUNAT lo pide. Si no firmaron nada distinto, es sociedad de gananciales.")
    # La fecha del régimen no se pide: la declaración no la lleva. En el formato es «Desde: dd/mm/aaaa» y la escribe quien firma.
    bloques, sin_saber = [], []
    for nombre, p, s in _personas(exp):
        if not s or s["estado_civil"] in ("01", "03", "04"):
            continue
        if not s["estado_civil"]:
            sin_saber.append(nombre)
        elif todo or not (s["regimen"] and s["doc_conyuge"] and s["conyuge"]):
            casado = s["estado_civil"] == "02"
            puntos = [] if pareja_es_socia(exp, s) else [_punto(f"{'Foto del DNI' if p['es_residente'] else 'Documento de identidad'} de su {'cónyuge' if casado else 'conviviente'}, por ambas caras", dni)]
            if casado and (todo or not s["regimen"]):
                puntos.append(regimen)
            if not casado:
                puntos.append(_punto("Si inscribieron la unión de hecho en SUNARP, copia de la inscripción", "la sustenta."))
            if puntos:
                bloques.append({"titulo": "Cónyuge" if casado else "Conviviente", "de": [nombre], "puntos": puntos})
    if sin_saber or not exp["socios"]:
        bloques.append({"titulo": "Solo si está casado(a) o es conviviente", "de": sin_saber, "puntos": [
            _punto("Foto del DNI de su cónyuge o conviviente, por ambas caras", dni), regimen]})
    return bloques


def _del_capital(exp: dict, todo: bool) -> list[dict]:
    tipos, tipo, puntos = {d["tipo"] for d in exp["documentos"]}, exp["empresa"]["tipo"], []
    if todo or not tipos & {"copia_literal", "escritura"}:
        puntos.append(_punto("Copia literal o escritura pública de constitución, y los aumentos de capital si los hubo",
                             "sustenta cuánto tiene cada socio y desde cuándo." if tipo != "EIRL" else "sustenta el capital y desde cuándo es titular."))
    if tipo in CON_ACCIONES and (todo or "matricula" not in tipos):
        puntos.append(_punto("¿Hubo venta o transferencia de acciones desde la constitución?", "SUNARP no inscribe esas ventas y debemos declarar a los dueños actuales.",
                             "Si la hubo, envíennos el libro de matrícula de acciones."))
    return [{"titulo": "Capital y acciones" if tipo != "EIRL" else "Capital", "puntos": puntos}] if puntos else []


def _de_las_empresas(exp: dict, todo: bool) -> list[dict]:
    """Detrás de una empresa socia con 10% o más hay que llegar a las personas. Con menos, no hace falta."""
    faltan, salida = sin_resolver(exp), []
    for a in analizar(exp):
        s = a["socio"]
        if not s["es_empresa"] or 0 < a["total"] < MINIMO or (s["detras"] and not a["total"]):
            continue
        nombre, fuera, sin_duenos = s["nombres"].strip() or "la empresa socia", not s["es_residente"], todo or not s["duenos"] or s["id"] in faltan
        puntos = [
            _punto("Contrato social o estatuto vigente, con sus modificaciones", "ahí figuran los dueños y su porcentaje.") if sin_duenos else None,
            _punto("Certificado reciente que muestre sus dueños actuales, emitido por un notario o registro de su país" if fuera else "Ficha RUC y copia literal actualizadas",
                   "para confirmar que esos datos siguen vigentes.") if sin_duenos else None,
            _punto("Constancia de su número de identificación tributaria" + (" (RUT)" if s["pais_residencia"] == "UY" else ""),
                   "SUNAT pide el número tributario de su país.") if fuera and (todo or sin_duenos or not s["num_doc"]) else None,
            _punto("Dirección completa" + (", con código postal" if fuera else ""), "SUNAT la pide de cada empresa que está en medio.") if todo or not s["domicilio"] else None]
        if puntos := [p for p in puntos if p]:
            salida.append({"titulo": f"Documentos de {nombre}", "puntos": puntos})
        if not sin_duenos:
            continue
        desde = max(10, int(MINIMO * 100 / a["total"])) if a["total"] else 10  # quien tiene menos de eso no llega a 10% de la empresa que declara
        salida.append({"titulo": f"Personas dueñas de {nombre}", "puntos": [
            _punto("Nombre y porcentaje de cada dueño", "SUNAT pide llegar hasta las personas que tienen 10% o más, aunque sea a través de otra empresa.",
                   "Si un dueño es otra empresa, necesitamos también los datos de sus dueños.")]})
        puntos = [_punto("Documento de identidad o pasaporte, por ambas caras", "para declarar sus datos tal como figuran en el documento."),
                  *(_de_afuera(None) if fuera else [_punto("Domicilio actual", "va en la declaración.")]),
                  _punto("Teléfono y correo electrónico", "SUNAT los pide como dato de contacto."),
                  _punto("Estado civil y, si está casada o es conviviente, documento de su pareja y régimen patrimonial",
                         "SUNAT pide estos datos de cada beneficiario final.")]
        salida.append({"titulo": f"De cada persona con {desde}% o más de {nombre}" if not s["duenos"] else f"De cada dueño de {nombre} que falta y tiene {desde}% o más",
                       "puntos": puntos})
    return salida


def _de_afuera(p: dict | None) -> list[dict]:
    """Lo que se pide solo a quien no reside en Perú. Con p, deja fuera lo que ya se tiene."""
    falta = lambda *campos: p is None or any(not p[c] for c in campos)
    puntos = [_punto("Número de identificación tributaria del país donde reside", "SUNAT acepta ese número o el de su documento de identidad.") if falta("num_doc") else None,
              _punto("Nacionalidad, fecha de nacimiento y país de residencia", "van en la declaración.") if falta("nacionalidad", "nacimiento", "pais_residencia") else None,
              _punto("Domicilio actual, con código postal", "va en la declaración.") if falta("domicilio") else None]
    return [x for x in puntos if x]


def bloques(exp: dict, hoy: date, todo: bool = False) -> dict[str, list[dict]]:
    """Lo que hay que pedir, por parte. Con todo=True no mira lo que ya se tiene."""
    toca, e = que_me_toca(exp, hoy), exp["empresa"]
    r = {"personas": _de_las_personas(exp, todo), "pareja": _de_la_pareja(exp, todo), "capital": _del_capital(exp, todo)}
    if empresas := _de_las_empresas(exp, todo):
        r["socio_empresa"] = empresas
    naturales = [s for s in exp["socios"] if not s["es_empresa"] and not s["sin_acciones"]]
    if len(naturales) > 1 and (todo or not any(s["parientes"] for s in naturales)):
        r["parentesco"] = [{"titulo": "Parentesco entre socios", "puntos": [
            _punto("¿Cuál es el parentesco entre los socios, si lo hay?", "SUNAT suma lo que tienen los familiares cercanos para saber a quién se declara.")]}]
    if any("anual 2024" in x["nombre"] and (todo or not x["listo"]) for x in que_falta(exp)):
        r["ingresos"] = [{"titulo": "Ingresos de 2024", "puntos": [
            _punto("Declaración anual de Renta 2024", "el monto de ingresos define la fecha en que le toca declarar a la empresa.")]}]
    if contacto := [t for t, c in (("celular", "celular"), ("correo electrónico", "correo")) if todo or not e[c]]:
        r["contacto"] = [{"titulo": "Contacto de la empresa", "puntos": [
            _punto(f"{' y '.join(contacto).capitalize()} de la empresa", f"SUNAT {'los' if len(contacto) > 1 else 'lo'} pide en el formulario.")]}]
    if toca["tipo"] in CORRIGE and not exp["orden_anterior"]:
        r["anterior"] = [{"titulo": "Declaración anterior", "puntos": [
            _punto("Constancia de la última declaración de beneficiario final", "necesitamos su número de orden para corregirla.")]}]
    return {k: r[k] for k in PARTES if r.get(k)}


def _linea(punto: dict, negrita, motivos: bool) -> str:
    pregunta, para = punto["pide"].endswith("?"), punto["para"]
    if not motivos:
        return " ".join(x for x in (f"- {punto['pide']}{'' if pregunta else '.'}", punto["extra"]) if x)
    if pregunta:
        return " ".join(x for x in (f"- {negrita(punto['pide'])}", punto["extra"], para[0].upper() + para[1:]) if x)
    return " ".join(x for x in (f"- {negrita(punto['pide'] + ':')}", para, punto["extra"]) if x)


def _vence(exp: dict, toca: dict, hoy: date) -> date | None:
    if not toca.get("periodo") or not exp["empresa"]["ruc"]:
        return None
    return estado_plazo(toca["periodo"], exp["empresa"]["ruc"], hoy, exp["buen_contribuyente"], toca.get("limite"))["vence"]


def nota_interna(exp: dict, hoy: date) -> str:
    """Plazo y multa, solo para el equipo. No va en el mensaje: asusta al cliente."""
    toca = que_me_toca(exp, hoy)
    if toca["tipo"] in CORRIGE:
        return ""
    vence = _vence(exp, toca, hoy)
    uit = (multa(vence) or {}).get("uit") if vence else UIT.get(hoy.year)
    plazo = f"El plazo {'venció' if vence < hoy else 'vence'} el {corta(vence)}. " if vence else ""
    return (f"{plazo}La multa por no presentar es 0.6% de los ingresos netos, con un mínimo de 5 UIT" + (f" (S/ {5 * uit:,.0f})" if uit else "") +
            ". Si se presenta antes de que SUNAT notifique, se rebaja 100%.")


def mensaje(exp: dict, hoy: date, partes: dict[str, list[dict]], autor: str = "", whatsapp: bool = True, motivos: bool = True) -> dict:
    """{'asunto', 'texto'} listo para pegar. En WhatsApp los asteriscos salen como negrita."""
    negrita = (lambda t: f"*{t}*") if whatsapp else (lambda t: t)
    empresa, toca = exp["empresa"]["razon_social"].strip() or "su empresa", que_me_toca(exp, hoy)
    vence = _vence(exp, toca, hoy)
    declaracion = f"la {negrita('Declaración de Beneficiario Final')} (Formulario Virtual 3800) de {negrita(empresa)} ante SUNAT"
    lineas = ["Estimados, buen día.", ""]
    if motivos:
        lineas += [f"Debemos presentar {declaracion}. Es obligatoria por ley (Decreto Legislativo 1372): SUNAT pide identificar a los beneficiarios finales, "
                   f"es decir, a las personas que tienen 10% o más de cada empresa o que la controlan.", "", "Por favor, envíennos lo siguiente. En cada punto les indicamos el motivo:", ""]
    else:
        lineas += [f"Para presentar {declaracion}, necesitamos que nos envíen lo siguiente:", ""]
    for i, b in enumerate((b for grupo in partes.values() for b in grupo), 1):
        lineas.append(negrita(f"{i}. {b['titulo']}"))
        if b.get("de"):
            lineas.append(f"De: {'; '.join(b['de'])}.")
        lineas += [_linea(p, negrita, motivos) for p in b["puntos"]] + [""]
    plazo = f"El plazo de SUNAT vence el {corta(vence)}. " if vence and vence >= hoy else ""
    lineas += [f"{plazo}Les agradeceremos enviarlo lo antes posible. Las fotos deben verse completas y legibles.", ""]
    if {"personas", "pareja", "socio_empresa"} & partes.keys():
        donde = " o, si está fuera del Perú, en el consulado peruano" if any(not s["es_residente"] for s in exp["socios"]) else ""
        lineas += [f"Con estos datos prepararemos el formato que cada beneficiario final debe firmar ante notario{donde}. Se lo enviaremos después.", ""]
    lineas += ["Cualquier duda, me pueden escribir o llamar con total confianza.", "", "¡Muchas gracias!"]
    return {"asunto": f"Datos para la Declaración de Beneficiario Final - {empresa}", "texto": "\n".join(lineas + ([autor] if autor else []))}


def mensaje_formatos(exp: dict, socios: list[dict], autor: str = "", whatsapp: bool = True) -> dict:
    """{'asunto', 'texto'} para acompañar los formatos: que los firmen ante notario y devuelvan el escaneo."""
    negrita = (lambda t: f"*{t}*") if whatsapp else (lambda t: t)
    empresa, uno = exp["empresa"]["razon_social"].strip() or "su empresa", len(socios) == 1
    nombres = [nombre_corto(exp, s) for s in socios]
    v = lambda singular, plural: singular if uno else plural
    fuera = any(not datos_socio(exp, s)["es_residente"] for s in socios)
    casados = [s for s in socios if s["estado_civil"] in ("02", "05") and not desde_regimen(exp, s)]
    desde = f" En «Desde» va la fecha {'del matrimonio' if all(s['estado_civil'] == '02' for s in casados) else 'del matrimonio o de la unión de hecho'}." if casados else ""
    pasos = [
        v("Revise que sus datos estén correctos. Si algo no coincide, avísenos antes de firmar y lo corregimos.",
          "Revisen que sus datos estén correctos. Si algo no coincide, avísennos antes de firmar y lo corregimos."),
        v("Imprima", "Impriman") + " el formato completo y " + v("llene", "llenen") + f" a mano los espacios en blanco que correspondan.{desde}",
        v("Llévelo", "Llévenlo") + f" a la notaría{' o, si está fuera del Perú, al consulado peruano,' if fuera else ''} con su documento de identidad, "
        f"{negrita('sin firmarlo antes')}. Se firma allí y se pide legalizar la firma.",
        v("Envíenos", "Envíennos") + " el documento escaneado, con todas sus páginas. Deben verse bien la firma, los sellos y la fecha de la legalización.",
        v("Entregue", "Entreguen") + " el original a la empresa, que debe conservarlo por si SUNAT lo solicita.",
    ]
    lineas = [
        v(f"{nombres[0]}, buen día.", "Estimados, buen día."), "",
        v("Le enviamos adjunto su ", "Les enviamos adjunto el ") + f"{negrita('Formato de Beneficiario Final')} de {negrita(empresa)}" + v("" if empresa.endswith(".") else ".", f", uno para cada persona: {'; '.join(nombres)}."), "",
        "SUNAT pide a las empresas identificar a sus beneficiarios finales, es decir, a las personas que tienen 10% o más de su capital, directa o indirectamente. "
        + v("Por eso necesitamos que firme su formato, con la firma legalizada.", "Por eso necesitamos que cada uno firme el suyo, con la firma legalizada."), "",
        negrita("Los pasos son:"), *[f"{i}. {p}" for i, p in enumerate(pasos, 1)], "",
        v("Le agradeceremos enviarlo", "Les agradeceremos enviarlo") + " dentro de las próximas dos semanas. "
        + v("Por favor, confírmenos que recibió este mensaje y su formato.", "Por favor, respondan cada uno para confirmar que recibieron este mensaje y su formato."), "",
        "Cualquier duda, " + v("me puede", "me pueden") + " escribir o llamar con total confianza.", "", "¡Muchas gracias!"]
    return {"asunto": f"Formato de Beneficiario Final para firmar - {empresa}", "texto": "\n".join(lineas + ([autor] if autor else []))}
