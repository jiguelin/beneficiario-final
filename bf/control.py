"""Control de las declaraciones que ya se presentaron: ¿hay constancia, el periodo era el que tocaba y se presentó a tiempo?"""
from __future__ import annotations

import re
from datetime import date

from .modelo import nuevo
from .reglas import a_fecha, comprobar_periodo, ingresos_del_anio, ruc_valido

RESULTADOS = {
    "mal": "El periodo no coincide", "sin": "Falta la constancia", "falta": "Falta un dato", "tarde": "Periodo correcto, fuera de plazo",
    "bien": "Correcta", "revisada": "Revisada a mano",
}


def aparte(exp: dict) -> bool:
    """Se agregó solo para revisar lo ya declarado. Si resulta que hay algo que presentar, vuelve a la lista de siempre."""
    return exp["control"] and exp["situacion"] in ("", "sin_cambios")


def en_control(exp: dict) -> bool:
    """Las que se agregaron para revisar y las que declararon sin preparar la declaración en esta app."""
    return aparte(exp) or bool(exp["historial"]) and not any(h.get("foto") or h.get("hecho_aqui") for h in exp["historial"])


def _falta(c: dict) -> str:
    if c["nivel"] == "falta":
        return c["pide"][:1].upper() + c["pide"][1:]
    if c["por_confirmar"]:
        return "Ingresos de " + " y ".join(map(str, c["por_confirmar"]))
    return "" if c["envio"].get("fecha") else "Fecha de presentación"


def revisar(exp: dict, hoy: date) -> dict:
    """Una fila del control: resultado, qué falta y los datos del envío comprobado."""
    c = comprobar_periodo(exp, hoy)
    if not c:
        return {"clave": "revisada" if exp["control_nota"] else "sin", "falta": "" if exp["control_nota"] else "Constancia del FV 3800",
                "envio": {}, "vence": None, "toca": ""}
    falta = _falta(c)
    clave = "revisada" if exp["control_nota"] else "mal" if c["nivel"] == "mal" else "falta" if falta else "tarde" if c["tarde"] else "bien"
    return {"clave": clave, "falta": "" if clave in ("revisada", "mal") else falta, "envio": c["envio"], "vence": c["vence"], "toca": c["toca"]}


def documentos(exp: dict, hoy: date) -> list[dict]:
    """Qué conviene subir para el control. Es mucho menos que para preparar una declaración."""
    c, e = comprobar_periodo(exp, hoy), exp["empresa"]
    lista = [{"nombre": "Constancia del FV 3800", "para": "Número de orden, periodo y fecha en que se presentó.", "listo": bool(exp["historial"])}]
    if not c or c["filas"]:
        inicio = a_fecha(e["fecha_activacion"]) or a_fecha(e["fecha_inscripcion"])
        faltan = c["faltan"] if c else [a for a in (2021, 2022) if not ingresos_del_anio(exp, a)[1] and not (inicio and inicio.year > a)]
        lista.append({"nombre": "Declaraciones anuales de 2021 y 2022", "para": "Deciden si le tocaba en 2022 o en 2023.", "listo": not faltan})
    if c and c["envio"]["periodo"] > "2023/05":
        lista.append({"nombre": "Ficha RUC y declaración anual 2024", "para": "Deciden el periodo de las que declararon desde 2025.", "listo": not c["pide"]})
    elif not e["razon_social"]:
        lista.append({"nombre": "Ficha RUC", "para": "Nombre de la empresa y desde cuándo tiene RUC.", "listo": False})
    return lista


def leer_lista(texto: str) -> tuple[list[tuple[str, str]], list[str]]:
    """De una lista pegada, una empresa por línea: (RUC, nombre) y las líneas que no se entienden."""
    empresas, malas = {}, []
    for linea in filter(None, (x.strip() for x in texto.splitlines())):
        ruc = next((r for r in re.findall(r"(?<!\d)\d{11}(?!\d)", linea) if ruc_valido(r)), "")
        if ruc:
            empresas.setdefault(ruc, re.sub(r"\s+", " ", linea.replace(ruc, " ")).strip(" \t-,;:|"))
        else:
            malas.append(linea)
    return list(empresas.items()), malas


def empresa_nueva(ruc: str, nombre: str) -> dict:
    exp = nuevo()
    exp["control"] = True
    exp["empresa"].update(ruc=ruc, razon_social=nombre)
    for campo in ("ruc", "razon_social"):
        if exp["empresa"][campo]:
            exp["empresa"]["origen"][campo] = {"doc": "lista pegada", "via": "sugerida"}  # lo que diga la constancia vale más
    return exp
