"""Llena el segundo Excel de SUNAT: «Datos de la cadena de titularidad y/o cadena de control».

Se adjunta al FV 3800 cuando un beneficiario final llega a su porcentaje a través de otra empresa. La plantilla es la que publica
SUNAT con su caso práctico, sin los datos del ejemplo. Este Excel no tiene macros.
"""
from __future__ import annotations

import io
from copy import copy

from .modelo import (MINIMO, analizar, datos_socio, empresas_intermediarias, pais_origen, plano_doc, socio_por_id, tramos_a_declarar)
from .parametros import PLANTILLAS

PLANTILLA = PLANTILLAS / "CadenaTitularidad.xlsx"
HOJA, RESUMEN = "Cadena de Titularidad", "Resumen Cadena de titularidad"
PRIMERA_FILA, FILA_VACIA = 4, 203  # la última fila con formato de la plantilla
PLOMO = "FF969696"  # SUNAT deja así las dos últimas celdas de una empresa: no puede ser beneficiaria final
SIGUE = "Continuar con la evaluación hasta encontrar a los beneficiarios finales"
LLEGA, NO_LLEGA = "Accionista con el 10% del capital", "Accionista con menos del 10% del capital"


def nombre(exp: dict, periodo: str) -> str:
    """Como en el ejemplo del manual de SUNAT: FV3800_periodo_RUC_IA."""
    return f"FV3800_{periodo.replace('/', '')}_{exp['empresa']['ruc']}_IA.xlsx"


def _nombre(exp: dict, sid: str) -> str:
    return datos_socio(exp, socio_por_id(exp, sid))["nombres"].upper().strip()


def _pais(codigo: str) -> str:
    from .impresos import _pais as pais
    return pais(codigo)


def tablas(exp: dict) -> dict:
    """{'directa': filas, 'indirecta': filas, 'empresas': columnas} con lo que va en cada celda. Los porcentajes, como fracción."""
    analisis = {a["socio"]["id"]: a for a in analizar(exp)}
    fraccion = lambda pct: round((pct or 0) / 100, 5)
    numero, directa, indirecta = {}, [], []
    for i, t in enumerate(tramos_a_declarar(exp), 1):  # la numeración sigue de la propiedad directa a la indirecta
        numero[t["camino"]] = i
        a, empresa = analisis[t["socio"]], socio_por_id(exp, t["socio"])["es_empresa"]
        respuesta = "SI" if a["califica"] else "NO"
        nota = LLEGA if t["total"] >= MINIMO else ("Suma 10% o más con sus otras participaciones" if a["califica"] else NO_LLEGA)
        if t["nivel"] == 1:
            directa.append([i, "N - 1", "Titular", _nombre(exp, t["socio"]), fraccion(t["parte"]), "NO" if empresa else respuesta, SIGUE if empresa else nota])
        else:
            indirecta.append([i, f"N - {t['nivel']}", "Cadena" if empresa else "BF - Cadena", _nombre(exp, t["socio"]), numero[t["camino"][:-1]],
                              fraccion(t["parte"]), fraccion(t["total"]), None if empresa else respuesta, None if empresa else nota])
    empresas = [[s["nombres"].upper().strip(), _pais(pais_origen(s)), "PERÚ" if s["es_residente"] else _pais(s["pais_residencia"]), plano_doc(s["num_doc"]), s["domicilio"].strip()]
                for s in empresas_intermediarias(exp)]
    return {"directa": directa, "indirecta": indirecta, "empresas": empresas}


def _formato(celda, modelo) -> None:
    for parte in ("font", "border", "fill", "alignment", "protection"):
        setattr(celda, parte, copy(getattr(modelo, parte)))


def llenar(exp: dict) -> bytes:
    import openpyxl  # aquí y no arriba: si falta instalarlo, el resto de la app funciona igual
    from openpyxl.styles import Font, PatternFill
    libro, t = openpyxl.load_workbook(PLANTILLA), tablas(exp)
    hoja, resumen = libro[HOJA], libro[RESUMEN]
    for columna, filas, de_porcentaje in ((1, t["directa"], (5,)), (9, t["indirecta"], (14, 15))):
        for i, fila in enumerate(filas):
            for j, valor in enumerate(fila):
                celda = hoja.cell(PRIMERA_FILA + i, columna + j)
                _formato(celda, hoja.cell(FILA_VACIA, columna + j))
                celda.value = valor
                if columna + j in de_porcentaje:
                    celda.number_format = "0%" if round(valor * 100, 3) == round(valor * 100) else "0.000%"
                elif isinstance(valor, str):
                    alineado = copy(celda.alignment)
                    alineado.wrap_text, alineado.vertical = True, "center"
                    celda.alignment = alineado
                if columna == 9 and fila[2] == "Cadena" and j >= 7:
                    celda.fill = PatternFill("solid", fgColor=PLOMO)
                elif "SI" in fila[-2:] and j >= len(fila) - 2:  # en rojo, como resalta SUNAT a los beneficiarios finales
                    celda.font = Font(name="Calibri", size=10, bold=True, color="FFFF0000")
    for i, empresa in enumerate(t["empresas"]):
        for j, valor in enumerate(empresa):
            celda = resumen.cell(4 + j, 3 + i)
            _formato(celda, resumen.cell(4 + j, 3))
            celda.value, celda.number_format = valor, "@"
            alineado = copy(celda.alignment)
            alineado.wrap_text, alineado.vertical = True, "center"
            celda.alignment = alineado
        resumen.column_dimensions[openpyxl.utils.get_column_letter(3 + i)].width = 34
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def comprobar(datos: bytes, exp: dict) -> None:
    """Vuelve a abrir el archivo y compara. También revisa que cada % salga de multiplicar el del nivel anterior."""
    import openpyxl
    libro, t = openpyxl.load_workbook(io.BytesIO(datos)), tablas(exp)
    hoja, resumen, malas = libro[HOJA], libro[RESUMEN], []
    for columna, filas in ((1, t["directa"]), (9, t["indirecta"])):
        for i, fila in enumerate(filas + [[None] * (7 if columna == 1 else 9)]):  # y la fila que sigue, vacía
            malas += [hoja.cell(PRIMERA_FILA + i, columna + j).coordinate for j, v in enumerate(fila)
                      if hoja.cell(PRIMERA_FILA + i, columna + j).value != (v if v != "" else None)]
    for i, empresa in enumerate(t["empresas"]):
        malas += [resumen.cell(4 + j, 3 + i).coordinate for j, v in enumerate(empresa) if (resumen.cell(4 + j, 3 + i).value or "") != v]
    global_de = {f[0]: f[4] for f in t["directa"]} | {f[0]: f[6] for f in t["indirecta"]}
    malas += [f"fila {f[0]}" for f in t["indirecta"] if abs(global_de[f[4]] * f[5] - f[6]) > 0.00002]
    if malas or len(datos) > 2_000_000:
        raise ValueError("El Excel de la cadena de titularidad no quedó como se esperaba: " + (", ".join(malas) or "pesa más de 2 MB"))
