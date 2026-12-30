"""Mensaje para pedirle al cliente lo que falta, con el motivo de cada cosa. No usa Streamlit."""
from __future__ import annotations

from datetime import date

from .carga import que_falta
from .modelo import analizar, datos_socio, es_simplificado, mismas_palabras, nombre_corto, pareja_es_socia, porcentaje_por_socio
from .reglas import corta, estado_plazo, que_me_toca

PARTES = {
    "personas": "Datos de las personas", "pareja": "Cónyuge o conviviente", "capital": "Capital y acciones", "socio_empresa": "Socio que es empresa",
    "parentesco": "Parentesco entre socios", "ingresos": "Ingresos de 2024", "contacto": "Contacto de la empresa", "anterior": "Declaración anterior",
}
CON_ACCIONES = ("SA", "SAC", "SAA", "")


def _tiene_dni(exp: dict, persona: dict) -> bool:
    """¿Ya se subió su DNI?"""
    textos = [t.removeprefix("datos de ") for d in exp["documentos"] if d["tipo"] == "dni" for t in d["tomado"] if t.startswith("datos de ")]
    return any(t == persona["num_doc"] or (persona["nombres"] and mismas_palabras(t, persona["nombres"])) for t in textos)


def _personas(exp: dict) -> list[tuple[str, dict, dict | None, bool]]:
    """(nombre, datos, socio, es_beneficiario) de cada persona a quien hay que pedirle algo. Un socio con menos de 10% no hace falta."""
    lista, porcentajes = [], porcentaje_por_socio(exp)
    for a in analizar(exp):
        s = a["socio"]
        if not s["es_empresa"] and (a["califica"] or (not porcentajes.get(s["id"]) and not s["sin_acciones"])):
            lista.append((nombre_corto(exp, s) + (", gerente" if s["es_rep"] else ""), datos_socio(exp, s), s, True))
    rep = exp["representante"]
    if not any(s and s["es_rep"] for _, _, s, _ in lista) and (rep["nombres"] or exp["socios"]):
        lista.append((f"{rep['nombres'].title()}, gerente" if rep["nombres"] else "el gerente general", rep, None, False))
    return lista


def _de_las_personas(exp: dict, todo: bool) -> list[dict]:
    if not exp["socios"]:
        return [{"titulo": "Socios y gerente general", "puntos": [
            "Nombres completos de todos los socios, con su número de acciones o porcentaje.", "Foto del DNI de cada socio y del gerente, por ambas caras.",
            "Estado civil, domicilio actual, teléfono y correo de cada socio."],
            "motivo": "SUNAT pide identificar a cada persona que tiene 10% o más de la empresa."}]
    grupos: dict[tuple, list[str]] = {}
    for nombre, p, s, beneficiario in _personas(exp):
        puntos = []
        if todo or not _tiene_dni(exp, p):
            puntos.append("Foto del DNI, por ambas caras." if p["tipo_doc"] in ("", "01") else "Foto de su documento de identidad, por ambas caras.")
        if beneficiario:
            if todo or not s["estado_civil"]:
                puntos.append("Estado civil actual: soltero(a), casado(a), conviviente, divorciado(a) o viudo(a).")
            if todo or not p["domicilio"]:
                puntos.append("Domicilio actual, si es distinto al del DNI.")
            contacto = [t for t, c in (("teléfono", "telefono"), ("correo electrónico", "correo")) if todo or not p[c]]
            if contacto:
                puntos.append(f"{' y '.join(contacto).capitalize()}.")
        if puntos:
            grupos.setdefault(tuple(puntos), []).append(nombre)
    motivo = "SUNAT pide los datos del gerente y de cada persona que tiene 10% o más de la empresa, tal como figuran en su documento."
    if es_simplificado(exp):
        motivo += " El teléfono y el correo van en el formato que firma el beneficiario."
    bloques = [{"titulo": "Datos personales", "de": nombres, "puntos": list(puntos)} for puntos, nombres in grupos.items()]
    if bloques:
        bloques[-1]["motivo"] = motivo
    return bloques


def _de_la_pareja(exp: dict, todo: bool) -> list[dict]:
    sin_saber, seguros = [], []
    for nombre, _, s, beneficiario in _personas(exp):
        if not beneficiario or s["estado_civil"] in ("01", "03", "04"):
            continue
        if not s["estado_civil"]:
            sin_saber.append(nombre)
        elif todo or not (s["regimen"] and s["doc_conyuge"] and s["conyuge"]):
            seguros.append((nombre, s))
    motivo = ("SUNAT pide el documento del cónyuge o conviviente y el régimen patrimonial. El nombre y la fecha van en el formato que firma el socio."
              + ("" if any(s["sin_acciones"] for s in exp["socios"]) else " No hace falta su teléfono, correo ni domicilio."))
    regimen = "Régimen patrimonial: sociedad de gananciales (lo usual si no firmaron nada distinto) o separación de patrimonios inscrita en SUNARP."
    bloques = []
    for nombre, s in seguros:
        casado = s["estado_civil"] == "02"
        puntos = [] if pareja_es_socia(exp, s) else [f"Foto del DNI de su {'cónyuge' if casado else 'conviviente'}, por ambas caras."]
        if casado and (todo or not s["regimen"]):
            puntos.append(regimen)
        puntos.append("Fecha del matrimonio." if casado else "Fecha de la unión de hecho y, si la tienen, copia de su inscripción en SUNARP.")
        bloques.append({"titulo": "Cónyuge" if casado else "Conviviente", "de": [nombre], "puntos": puntos})
    if sin_saber or not exp["socios"]:
        bloques.append({"titulo": "Solo si está casado(a) o es conviviente", "de": sin_saber, "puntos": [
            "Foto del DNI de su cónyuge o conviviente, por ambas caras.", regimen, "Fecha del matrimonio o de la unión de hecho."]})
    if bloques:
        bloques[-1]["motivo"] = motivo
    return bloques


def _del_capital(exp: dict, todo: bool) -> list[dict]:
    tipos, tipo, puntos = {d["tipo"] for d in exp["documentos"]}, exp["empresa"]["tipo"], []
    if todo or not tipos & {"copia_literal", "escritura"}:
        puntos.append("Copia literal o escritura pública de constitución, y los aumentos de capital si los hubo.")
    if tipo in CON_ACCIONES and (todo or "matricula" not in tipos):
        puntos.append("¿Hubo venta o transferencia de acciones desde la constitución? Si la hubo, el libro de matrícula de acciones.")
    if not puntos:
        return []
    motivo = "Ahí están el capital, lo que tiene cada socio y la fecha desde la que es socio."
    if len(puntos) > 1:
        motivo += " La venta de acciones no se inscribe en SUNARP, por eso la preguntamos."
    return [{"titulo": "Capital y acciones" if tipo != "EIRL" else "Capital", "puntos": puntos, "motivo": motivo}]


def bloques(exp: dict, hoy: date, todo: bool = False) -> dict[str, list[dict]]:
    """Lo que hay que pedir, por parte. Con todo=True no mira lo que ya se tiene."""
    toca, e = que_me_toca(exp, hoy), exp["empresa"]
    r = {"personas": _de_las_personas(exp, todo), "pareja": _de_la_pareja(exp, todo), "capital": _del_capital(exp, todo)}
    if empresas := [nombre_corto(exp, s) for s in exp["socios"] if s["es_empresa"]]:
        r["socio_empresa"] = [{"titulo": "Socio que es empresa", "de": empresas, "puntos": ["Ficha RUC o copia literal.", "Relación de sus socios, con porcentajes y DNI."],
                               "motivo": "SUNAT pide llegar hasta las personas naturales que están detrás."}]
    naturales = [s for s in exp["socios"] if not s["es_empresa"] and not s["sin_acciones"]]
    if len(naturales) > 1 and (todo or not any(s["parientes"] for s in naturales)):
        r["parentesco"] = [{"titulo": "Parentesco entre socios", "puntos": [
            "¿Los socios son familiares o pareja entre sí? Indicar el vínculo: padres, hijos, hermanos, abuelos, nietos, cónyuge, suegros o hijos de la pareja."],
            "motivo": "SUNAT suma las acciones de los familiares cercanos para saber a quién se declara."}]
    if any("anual 2024" in x["nombre"] and (todo or not x["listo"]) for x in que_falta(exp)):
        r["ingresos"] = [{"titulo": "Ingresos de 2024", "puntos": ["Declaración anual de Renta 2024."],
                          "motivo": "El monto de ingresos define en qué periodo le toca declarar a la empresa."}]
    if contacto := [t for t, c in (("celular", "celular"), ("correo electrónico", "correo")) if todo or not e[c]]:
        r["contacto"] = [{"titulo": "Contacto de la empresa", "puntos": [f"{' y '.join(contacto).capitalize()} de la empresa."],
                          "motivo": "SUNAT lo pide en el formulario."}]
    if toca["tipo"] in ("sustitutoria", "rectificatoria") and not exp["orden_anterior"]:
        r["anterior"] = [{"titulo": "Declaración anterior", "puntos": ["Constancia de la última declaración de beneficiario final."],
                          "motivo": "Se necesita su número de orden para corregirla."}]
    return {k: r[k] for k in PARTES if r.get(k)}


def mensaje(exp: dict, hoy: date, partes: dict[str, list[dict]], autor: str = "", whatsapp: bool = True, motivos: bool = True) -> dict:
    """{'asunto', 'texto'} listo para pegar. En WhatsApp los asteriscos y guiones bajos salen como negrita y cursiva."""
    negrita = (lambda t: f"*{t}*") if whatsapp else (lambda t: t)
    cursiva = (lambda t: f"_{t}_") if whatsapp else (lambda t: t)
    empresa = exp["empresa"]["razon_social"].strip() or "su empresa"
    lineas = ["Estimados, buen día.", "",
              f"Para presentar la {negrita('Declaración de Beneficiario Final')} (Formulario Virtual 3800) de {negrita(empresa)} ante SUNAT, "
              "necesitamos que nos envíen lo siguiente:", ""]
    lista = [b for grupo in partes.values() for b in grupo]
    for i, b in enumerate(lista, 1):
        lineas.append(negrita(f"{i}. {b['titulo']}"))
        if b.get("de"):
            lineas.append(f"De: {'; '.join(b['de'])}.")
        lineas += [f"- {p}" for p in b["puntos"]]
        if motivos and b.get("motivo"):
            motivo = b["motivo"] if b["motivo"].startswith("SUNAT") else b["motivo"][0].lower() + b["motivo"][1:]
            lineas.append(cursiva(f"Por qué: {motivo}"))
        lineas.append("")
    toca = que_me_toca(exp, hoy)
    periodo = toca.get("periodo")
    vence = estado_plazo(periodo, exp["empresa"]["ruc"], hoy, exp["buen_contribuyente"], toca.get("limite"))["vence"] if periodo and exp["empresa"]["ruc"] else None
    plazo = f"El plazo de SUNAT vence el {corta(vence)}. " if vence and vence >= hoy else ""
    lineas += [f"{plazo}Les agradeceremos enviarlo lo antes posible para evitar multas. Las fotos deben verse completas y legibles.", ""]
    if "personas" in partes or "pareja" in partes:
        lineas += ["Con estos datos prepararemos un formato que cada beneficiario final firma ante notario. Se lo enviaremos después.", ""]
    lineas += ["Cualquier duda, me pueden escribir o llamar con total confianza.", "", "¡Muchas gracias!"]
    return {"asunto": f"Datos para la Declaración de Beneficiario Final - {empresa}", "texto": "\n".join(lineas + ([autor] if autor else []))}
