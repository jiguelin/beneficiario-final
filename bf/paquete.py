"""Arma el ZIP que se lleva la persona: Excel oficial lleno, formatos para firmar, sustento e instrucciones."""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from datetime import date

from . import excel_cadena, excel_sunat, impresos
from .modelo import analizar, datos_socio, es_simplificado, filas, fmt, lleva_cadena, plano_doc, titulo
from .parametros import CATALOGOS
from .reglas import que_me_toca
from .validaciones import alertas_sin_revisar, bloqueos, clave_hallazgo, revisar
from .version import VERSION

CARPETA_EXCEL = "1 Excel de SUNAT/FV3800UtilitarioExcel"


def nombre_seguro(texto: str) -> str:
    """Solo letras, números, espacios, punto, guion y guion bajo: así Windows no cambia el nombre."""
    t = unicodedata.normalize("NFKD", texto)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"\b((?:[A-Za-z]\.){2,})", lambda m: m[0].replace(".", ""), t)  # S.A.C. → SAC
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 ._-]+", " ", t)).strip(" .-") or "Empresa"


def general(exp: dict, toca: dict) -> dict:
    e = exp["empresa"]
    return {"ruc": e["ruc"], "periodo": toca["periodo"], "razon_social": e["razon_social"].strip(), "celular": re.sub(r"\s", "", e["celular"]),
            "correo": e["correo"].strip(), "rectifica": toca["tipo"] in ("sustitutoria", "rectificatoria"),
            "orden_anterior": exp["orden_anterior"].strip(), "complementarios": lleva_cadena(exp)}


def excel_lleno(exp: dict, toca: dict) -> bytes:
    base, g, f = excel_sunat.utilitario(), general(exp, toca), filas(exp)
    listo = excel_sunat.llenar(base["xlsm"], g, f)
    excel_sunat.comprobar(listo, g, f)
    return listo


def excel_de_la_cadena(exp: dict) -> bytes:
    listo = excel_cadena.llenar(exp)
    excel_cadena.comprobar(listo, exp)
    return listo


def pasos_sol(exp: dict, periodo: str) -> list[str]:
    """Subida a SUNAT Operaciones en Línea."""
    comienzo = ["Entra a SUNAT Operaciones en Línea con la Clave SOL de la empresa.",
                "Abre «Presentación de declaraciones informativas» y elige Formulario Virtual, FV3800.",
                f"Escribe el periodo {periodo} y presiona ENTER."]
    if es_simplificado(exp):
        return comienzo + ["Elige «Presentar Formulario Simplificado». Se abre «Información a presentar».",
                           "Copia cada dato de la guía en su campo, revisa y presiona Enviar.",
                           "Descarga la constancia del Buzón Electrónico y súbela a esta app."]
    cadena = [f"Adjunta también el Excel de la cadena de titularidad, {excel_cadena.nombre(exp, periodo)}, donde el formulario pide los archivos complementarios. "
              "Va tal como está, sin comprimirlo."] if lleva_cadena(exp) else []
    return comienzo + ["Deja sin marcar «Formulario Simplificado».",
                       "En «Archivo de Control» adjunta el ZIP que dice _CT_.",
                       "En «Archivo Plano General» adjunta el ZIP que dice _GE_. Los dos deben ser de la misma generación.", *cadena,
                       "Presiona Enviar. No descomprimas ni cambies el nombre de los ZIP.",
                       "Descarga la constancia del Buzón Electrónico y súbela a esta app."]


PASOS_EXCEL = [
    "Antes de extraer: clic derecho en este ZIP, Propiedades, marca «Desbloquear» y acepta. Si no aparece esa casilla, sigue.",
    "Extrae todo el ZIP en una carpeta de una PC con Windows y Excel. Windows debe usar la fecha como día/mes/año: "
    "si no, la hoja BENEFICIARIOS muestra un aviso en rojo y hay que hacerlo en otra PC.",
    "Abre el Excel de la carpeta «1 Excel de SUNAT». Si Excel lo pide, presiona «Habilitar edición» y «Habilitar contenido».",
    "En la hoja BENEFICIARIOS mira los datos. Si algo está mal, corrígelo en la app y descarga el Excel de nuevo. Si todo está bien, presiona «Generar Archivos Planos».",
    "Si aparece un error de ruta o de aesshell, mueve la carpeta fuera de OneDrive, por ejemplo a C:\\FV3800, y repite.",
    "En la misma carpeta aparecen dos ZIP: uno dice _CT_ y el otro _GE_. Si aparece un archivo de ERRORES, súbelo a esta app para ver qué corregir.",
]


TIPO_EN_LA_WEB = {"01": "DOC. NACIONAL DE IDENTIDAD"}  # como lo escribe el formulario


def guia_simplificada(exp: dict) -> list[tuple[str, list[tuple[str, str, bool]]]]:
    """El formulario simplificado de SUNAT, campo por campo y en su orden: (etiqueta, valor, es_lista).

    Las listas se eligen; lo demás se copia y se pega.
    """
    rep, e = exp["representante"], exp["empresa"]
    bf = next(a for a in analizar(exp) if a["califica"])
    s, d = bf["socio"], datos_socio(exp, bf["socio"])

    def persona(p: dict) -> list[tuple[str, str, bool]]:
        pais = "PERU" if p["es_residente"] else impresos._pais(p["pais_residencia"])
        return [("Es Residente", "SI" if p["es_residente"] else "NO", True), ("País de Residencia", pais, True),
                ("Tipo Documento", TIPO_EN_LA_WEB.get(p["tipo_doc"], CATALOGOS["tipo_doc"].get(p["tipo_doc"], "")), True),
                ("Número de Documento", plano_doc(p["num_doc"]), False), ("Nombres y Apellidos", p["nombres"].upper().strip(), False)]

    beneficiario = persona(d) + [("Domicilio", d["domicilio"].strip(), False), ("Estado Civil", CATALOGOS["estado_civil"].get(s["estado_civil"], ""), True)]
    if s["estado_civil"] in ("02", "05"):
        numero = plano_doc(s["doc_conyuge"])
        tipo = s["pareja"].get("tipo_doc") or ("01" if re.fullmatch(r"\d{8}", numero) else "")
        beneficiario += [("Tipo Documento Cónyuge", TIPO_EN_LA_WEB.get(tipo, CATALOGOS["tipo_doc"].get(tipo, "El de su documento")), True),
                         ("Número de Documento Cónyuge", numero, False), ("Régimen Patrimonial", CATALOGOS["regimen"].get(s["regimen"], ""), True)]
    beneficiario.append(("% Participación PJ o Ente Jurídico", fmt(bf["directo"]), False))
    return [("Datos Generales", [("Celular", re.sub(r"\s", "", e["celular"]), False), ("Correo Electrónico", e["correo"].strip(), False)]),
            ("Datos Representante Legal", persona(rep)), ("Beneficiario Final", beneficiario)]


def leeme(exp: dict, periodo: str) -> str:
    lineas = [f"{titulo(exp)} - RUC {exp['empresa']['ruc']}", f"Beneficiario final, FV 3800, periodo {periodo}", ""]
    if es_simplificado(exp):
        lineas += ["Hay un solo beneficiario final, residente y con propiedad directa. Se declara en la web, sin Excel.", "", "DATOS PARA COPIAR"]
        for bloque, datos in guia_simplificada(exp):
            lineas += ["", bloque.upper()] + [f"  {k}: {v}" for k, v, _ in datos]
        lineas.append("")
    else:
        lineas += ["PRIMERO, EN EXCEL"] + [f"{i}. {p}" for i, p in enumerate(PASOS_EXCEL, 1)] + [""]
    lineas += ["EN SUNAT OPERACIONES EN LÍNEA"] + [f"{i}. {p}" for i, p in enumerate(pasos_sol(exp, periodo), 1)]
    lineas += ["", "PARA EL ARCHIVO DE LA EMPRESA",
               "Cada beneficiario firma su formato (carpeta «2 Formatos para firmar») con certificación notarial o consular.",
               "Si alguien aún no firma, entrégale su comunicación y haz que firme el cargo. Cuando devuelva el formato, anota la fecha en la app.",
               "Los formatos y la hoja de sustento se guardan en la empresa; no se envían a SUNAT."]
    return "\r\n".join(lineas) + "\r\n"


def armar(exp: dict, autor: str, hoy: date) -> dict:
    """Devuelve {nombre, zip, excel, cadena}. excel es None si corresponde el formulario simplificado; cadena, si no hay una empresa en medio."""
    faltan = bloqueos(exp, hoy)
    if faltan:
        raise ValueError("Todavía no se puede generar: " + faltan[0])
    toca = que_me_toca(exp, hoy)
    periodo, simple = toca["periodo"], es_simplificado(exp)
    excel = None if simple else excel_lleno(exp, toca)
    cadena = excel_de_la_cadena(exp) if lleva_cadena(exp) else None
    revisadas = [h for h in revisar(exp, hoy) if h["nivel"] == "revisar" and clave_hallazgo(h) in exp["revisados"]]
    revisadas += [h for h in alertas_sin_revisar(exp, hoy) if h not in revisadas]
    base = f"{nombre_seguro(titulo(exp))} - FV3800 {periodo.replace('/', '-')}"
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr(f"{base}/LEEME - pasos.txt", "\ufeff" + leeme(exp, periodo))
        if excel:
            z.writestr(f"{base}/{CARPETA_EXCEL}/FV3800UtilitarioExcel.xlsm", excel)
            z.writestr(f"{base}/{CARPETA_EXCEL}/aesshell.exe", excel_sunat.utilitario()["exe"])
        if cadena:
            z.writestr(f"{base}/1 Excel de SUNAT/{excel_cadena.nombre(exp, periodo)}", cadena)
        for a in analizar(exp):
            if a["califica"]:
                quien = nombre_seguro(datos_socio(exp, a["socio"])["nombres"].title())
                z.writestr(f"{base}/2 Formatos para firmar/Formato - {quien}.pdf", impresos.formato_bf(exp, a["socio"]))
                if not a["socio"]["fecha_formato"]:
                    z.writestr(f"{base}/2 Formatos para firmar/Comunicación - {quien}.pdf", impresos.comunicacion(exp, a["socio"]))
        z.writestr(f"{base}/3 Sustento/Hoja de sustento.pdf", impresos.hoja_sustento(exp, toca, revisadas, autor, hoy))
    return {"nombre": f"{base}.zip", "zip": salida.getvalue(), "excel": excel, "cadena": cadena, "nombre_cadena": excel_cadena.nombre(exp, periodo), "periodo": periodo, "version": VERSION}


# ── Antes de subir a SOL ──────────────────────────────────────────────────────
def revisar_archivos(exp: dict, periodo: str, archivos: list[tuple[str, int]]) -> list[dict]:
    """Mira nombre y peso de los CT y GE. No abre su contenido, que está cifrado."""
    patron, vistos, avisos = re.compile(r"FV3800_(\d{6})_(\d{11})_(CT|GE)_(\d{8})_(\d{6})\.zip$", re.I), {}, []
    for nombre, peso in archivos:
        m = patron.search(nombre)
        if not m:
            avisos.append({"bien": False, "texto": f"{nombre}: no tiene el nombre que pone SUNAT. No lo renombres."})
            continue
        per, ruc, clase, dia, hora = m.groups()
        clase = clase.upper()
        vistos[clase] = (dia, hora)
        if ruc != exp["empresa"]["ruc"]:
            avisos.append({"bien": False, "texto": f"{nombre}: es del RUC {ruc}, no de esta empresa."})
        if per != periodo.replace("/", ""):
            avisos.append({"bien": False, "texto": f"{nombre}: es del periodo {per[:4]}/{per[4:]}, no de {periodo}."})
        if peso > 2_000_000:
            avisos.append({"bien": False, "texto": f"{nombre}: pesa más de 2 MB y SUNAT no lo acepta."})
    faltan = {"CT", "GE"} - vistos.keys()
    if faltan:
        avisos.append({"bien": False, "texto": f"Falta el archivo {' y el '.join(sorted(faltan))}."})
    elif vistos["CT"][0] != vistos["GE"][0] or abs(_segundos(vistos["CT"][1]) - _segundos(vistos["GE"][1])) > 120:
        avisos.append({"bien": False, "texto": "El CT y el GE no son de la misma generación. Vuelve a generar los dos juntos."})
    if not avisos:
        avisos.append({"bien": True, "texto": f"Los dos archivos son de esta empresa, del periodo {periodo} y de la misma generación. Listos para subir."})
    return avisos


def _segundos(hora: str) -> int:
    return int(hora[:2]) * 3600 + int(hora[2:4]) * 60 + int(hora[4:])
