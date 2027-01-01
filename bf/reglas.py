"""Reglas fijas: periodo, vencimiento, plazos, multa y porcentajes. Aquí no interviene la IA."""
from __future__ import annotations

import re
from datetime import date, timedelta

from .parametros import PARAMETROS

UIT = {int(k): v for k, v in PARAMETROS["uit"].items()}
UIT_2024 = UIT[2024]
CORTE_DECLARACIONES = date(2025, 10, 31)  # solo cuentan las DJ 2024 presentadas hasta esta fecha
INICIO_NUEVAS = date(2025, 1, 1)
FIN_NUEVAS = date(2026, 11, 30)

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "setiembre", "octubre", "noviembre", "diciembre"]

# Posición de cada último dígito del RUC en el cronograma (7 columnas; la última es de buenos contribuyentes)
COLUMNA = {0: 0, 1: 1, 2: 2, 3: 2, 4: 3, 5: 3, 6: 4, 7: 4, 8: 5, 9: 5}


# ── Fechas ────────────────────────────────────────────────────────────────────
def un_punto(texto) -> str:
    """«Alfa S.A.C..» → «Alfa S.A.C.». No toca los puntos suspensivos."""
    return re.sub(r"(?<!\.)\.\.(?!\.)", ".", str(texto if texto is not None else ""))


def a_fecha(valor) -> date | None:
    """Acepta date, 'AAAA-MM-DD' o 'dd/mm/aaaa'."""
    if isinstance(valor, date):
        return valor
    texto = str(valor or "").strip()
    try:
        if len(texto) >= 10 and texto[4] == "-":
            return date.fromisoformat(texto[:10])
        if texto.count("/") == 2:
            d, m, a = texto.split("/")
            return date(int(a), int(m), int(d))
    except ValueError:
        pass
    return None


def corta(valor) -> str:
    f = a_fecha(valor)
    return f.strftime("%d/%m/%Y") if f else ""


def larga(valor) -> str:
    f = a_fecha(valor)
    return f"{f.day} de {MESES[f.month - 1]} de {f.year}" if f else ""


def _pascua(anio: int) -> date:
    a, b, c = anio % 19, anio // 100, anio % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    r = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * r) // 451
    mes = (h + r - 7 * m + 114) // 31
    dia = (h + r - 7 * m + 114) % 31 + 1
    return date(anio, mes, dia)


def feriados(anio: int) -> set[date]:
    pascua = _pascua(anio)
    desde = PARAMETROS["feriados_desde"]  # feriados creados hace poco: no cuentan para años anteriores
    dias = {date(anio, int(f[:2]), int(f[3:])) for f in PARAMETROS["feriados_fijos"] if anio >= desde.get(f, 0)}
    dias |= {pascua - timedelta(3), pascua - timedelta(2)}
    dias |= {date.fromisoformat(f) for f in PARAMETROS["feriados_extra"] if f.startswith(str(anio))}
    return dias


def es_habil(dia: date) -> bool:
    return dia.weekday() < 5 and dia not in feriados(dia.year)


def sumar_habiles(desde: date, cantidad: int) -> date:
    """Cuenta días hábiles a partir del día siguiente."""
    dia = desde
    while cantidad > 0:
        dia += timedelta(1)
        if es_habil(dia):
            cantidad -= 1
    return dia


# ── Periodo y vencimiento ─────────────────────────────────────────────────────
def periodo_de(fecha: date) -> str:
    return f"{fecha.year}/{fecha.month:02d}"


def partes(periodo: str) -> tuple[int, int]:
    return int(periodo[:4]), int(periodo[5:7])


def nombre_periodo(periodo: str) -> str:
    anio, mes = partes(periodo)
    return f"{MESES[mes - 1]} de {anio}"


def corte(periodo: str) -> date:
    """Último día del periodo: a esa fecha se miran los socios."""
    anio, mes = partes(periodo)
    siguiente = date(anio + 1, 1, 1) if mes == 12 else date(anio, mes + 1, 1)
    return siguiente - timedelta(1)


def fechas_vencimiento(periodo: str) -> tuple[list[date], bool]:
    """Las 7 fechas del cronograma y si vienen de la tabla oficial (True) o de la regla (False)."""
    oficiales = PARAMETROS["vencimientos_oficiales"].get(periodo)
    if oficiales:
        return [date.fromisoformat(f) for f in oficiales], True
    dia, fechas, habiles = corte(periodo), [], 0
    while len(fechas) < 7:  # días hábiles 11.º a 17.º del mes siguiente
        dia += timedelta(1)
        if es_habil(dia):
            habiles += 1
            if habiles >= 11:
                fechas.append(dia)
    return fechas, False


def vencimiento(periodo: str, ruc: str, buen_contribuyente: bool = False) -> date | None:
    if not periodo or not str(ruc or "")[-1:].isdigit():
        return None
    fechas, _ = fechas_vencimiento(periodo)
    return fechas[6] if buen_contribuyente else fechas[COLUMNA[int(str(ruc)[-1])]]


# ── Ingresos netos de 2024 ────────────────────────────────────────────────────
CASILLAS_710 = ["461", "473", "475", "476", "477"]
SUMA_621 = ["100", "105", "112", "127", "160"]
RESTA_621 = ["102", "126", "162"]


def calcular_ingresos(ing: dict) -> dict:
    """Las tres sumas de la R.S. 000168-2025, art. 4. Se usa la mayor."""
    anual = ing.get("fv710") or {}
    meses = ing.get("fv621") or {}
    sumas = {}
    if any(anual.get(c) is not None for c in CASILLAS_710):
        sumas["anual"] = sum(anual.get(c) or 0 for c in CASILLAS_710) + (ing.get("rer") or 0)
    con_ventas = [m for m in meses.values() if any(m.get(c) is not None for c in SUMA_621)]
    if con_ventas:
        sumas["ventas"] = sum(sum(m.get(c) or 0 for c in SUMA_621) - sum(m.get(c) or 0 for c in RESTA_621)
                              for m in con_ventas)
    con_301 = [m["301"] for m in meses.values() if m.get("301") is not None]
    if con_301:
        sumas["ingresos_netos"] = sum(con_301)
    rapido = ing.get("reporte") or {}
    if "anual" not in sumas and rapido.get("anual") is not None:
        sumas["reporte_anual"] = rapido["anual"]
    if "ingresos_netos" not in sumas and rapido.get("mensual") is not None:
        sumas["reporte_mensual"] = rapido["mensual"]
    if ing.get("manual") is not None:
        sumas["manual"] = ing["manual"]
    if not sumas:
        return {"monto": None, "sumas": {}, "usada": None}
    # lo escrito a mano manda sobre lo leído
    usada = "manual" if "manual" in sumas else max(sumas, key=sumas.get)
    return {"monto": sumas[usada], "sumas": sumas, "usada": usada}


ETIQUETA_SUMA = {
    "anual": "Declaración anual 2024 (casillas 461 + 473 + 475 + 476 + 477)",
    "ventas": "Mensuales 2024, ventas (casillas 100 + 105 + 112 + 127 + 160 − 102 − 126 − 162)",
    "ingresos_netos": "Mensuales 2024, ingresos netos (casilla 301)",
    "reporte_anual": "Reporte tributario, ingresos del año 2024",
    "reporte_mensual": "Reporte tributario, suma de los meses de 2024",
    "manual": "Monto escrito a mano",
}


def tramos() -> list[dict]:
    lista = []
    for t in PARAMETROS["tramos_2024"]:
        desde, hasta = t["mas_de_uit"] * UIT_2024, (t["hasta_uit"] * UIT_2024 if t["hasta_uit"] else None)
        if hasta is None:
            texto = f"más de S/ {desde:,.0f} ({t['mas_de_uit']} UIT)"
        elif desde == 0:
            texto = f"hasta S/ {hasta:,.0f} ({t['hasta_uit']} UIT)"
        else:
            texto = f"más de S/ {desde:,.0f} hasta S/ {hasta:,.0f} ({t['mas_de_uit']} a {t['hasta_uit']} UIT)"
        lista.append({"desde": desde, "hasta": hasta, "periodo": t["periodo"], "texto": texto})
    return lista


def tramo_de(monto: float) -> dict:
    for t in tramos():
        if monto > t["desde"] or t["desde"] == 0:
            return t
    raise AssertionError


def cerca_de_limite(monto: float, margen: float = 0.10) -> float | None:
    """Límite que queda a menos de 10% del monto, para pedir las declaraciones completas."""
    for t in tramos():
        if t["desde"] and abs(monto - t["desde"]) <= margen * t["desde"]:
            return t["desde"]
    return None


def tramo_anterior(ingresos_anio: dict) -> dict | None:
    """Con los ingresos de 2021 o 2022 del reporte tributario, sugiere si ya estaba obligada antes de 2025."""
    for t in PARAMETROS["tramos_anteriores"]:
        monto = (ingresos_anio or {}).get(str(t.get("anio")))
        if monto and monto > t["mas_de_uit"] * UIT[t["anio"]]:
            return {**t, "monto": monto}
    return None


def ingresos_del_anio(exp: dict, anio: int) -> tuple[float | None, bool]:
    """Ingresos netos de 2021 o 2022 y si el dato está completo. Con los FV 621, solo lo está si están los doce meses."""
    mano = exp["ingresos_mano"].get(str(anio))
    if mano is not None:
        return mano, True
    meses = exp["meses_anio"].get(str(anio)) or {}
    por_mes = calcular_ingresos({"fv621": meses})["monto"]
    anual = exp["ingresos_anio"].get(str(anio))
    montos = [m for m in (anual, por_mes) if m is not None]
    return (max(montos), anual is not None or len(meses) == 12) if montos else (None, False)


def comprobar_periodo(exp: dict, hoy: date) -> dict | None:
    """¿La primera declaración se presentó en el periodo que le tocaba según sus ingresos?

    Los tramos de 2022 y 2023 (R.S. 000041-2022) miran los ingresos de 2021 y 2022, no los de 2024. El de 2023/05 es solo para quien no estaba
    obligada antes. Devuelve nivel («bien», «mal» o «falta»), texto, filas de la tabla, los años cuyo ingreso falta y el envío que se comprobó.
    """
    envios = sorted(h["periodo"] for h in exp["historial"] if h.get("periodo") and h.get("tipo") != "actualizacion")
    if not envios:
        return None
    r = _comprobar(exp, hoy, envios[0])
    if r["nivel"] == "mal" and r["toca"] in envios:  # declaró en un periodo que no era y después en el que sí: vale la segunda
        r = _comprobar(exp, hoy, r["toca"])
    return r


def _comprobar(exp: dict, hoy: date, hecho: str) -> dict:
    empresa = exp["empresa"]
    envio = next(h for h in exp["historial"] if h.get("periodo") == hecho)
    vence, fecha = vencimiento(hecho, empresa["ruc"], exp["buen_contribuyente"]), a_fecha(envio.get("fecha"))
    r = {"filas": [], "faltan": [], "plazo": "", "envio": envio, "vence": vence, "tarde": bool(vence and fecha and fecha > vence), "toca": "", "pide": "",
         "por_confirmar": []}
    if hecho == PARAMETROS["tramos_anteriores"][0]["periodo"]:
        return {**r, "nivel": "falta", "titulo": "Esto no sale de sus ingresos", "pide": "si era PRICO en noviembre de 2019",
                "texto": f"{hecho} les tocaba solo a los principales contribuyentes (PRICO) de noviembre de 2019. Confírmalo con la empresa."}
    inicio = a_fecha(empresa["fecha_activacion"]) or a_fecha(empresa["fecha_inscripcion"])
    filas, pasa = [], {}
    for anio in (2021, 2022):
        minimo = min(t["mas_de_uit"] for t in PARAMETROS["tramos_anteriores"] if t.get("anio") == anio)
        limite = minimo * UIT[anio]
        monto, completo = ingresos_del_anio(exp, anio)
        if inicio and inicio.year > anio:
            pasa[anio], dice = False, "Aún no tenía RUC"
        elif monto is not None and monto > limite:
            pasa[anio], dice = True, "Pasa"
        elif monto is not None and completo:
            pasa[anio], dice = False, "No pasa"
        else:
            pasa[anio], dice = None, "Falta el dato" if monto is None else "Faltan meses"
        filas.append({"anio": anio, "monto": monto, "limite": limite, "uit": minimo, "dice": dice, "periodo": "2022/05 o 2022/08" if anio == 2021 else "2023/05"})
    faltan = [a for a in (2021, 2022) if pasa[a] is None]
    r.update(filas=filas, faltan=faltan)
    if vence and fecha:
        r["plazo"] = f"Se presentó el {corta(fecha)} y vencía el {corta(vence)}: " + ("a tiempo." if fecha <= vence else "fuera de plazo.")
    if pasa[2021]:
        mil = ingresos_del_anio(exp, 2021)[0] > 1000 * UIT[2021]
        toca = "2022/05" if mil else "2022/08"
        if not mil and not ingresos_del_anio(exp, 2021)[1]:
            return {**r, "nivel": "falta", "titulo": "Faltan meses de 2021", "faltan": [2021], "pide": "ingresos de 2021", "texto": "Con los que hay no se sabe si pasó de 1,000 UIT."}
    elif pasa[2022]:
        toca = "2023/05"
    elif hecho in ("2022/05", "2022/08"):
        toca = "" if pasa[2021] is None else ("otro" if pasa[2022] is None else None)
    elif hecho <= "2023/05":
        toca = "" if pasa[2022] is None else None
    else:
        toca = None
    if toca == "":
        anio = 2022 if hecho == "2023/05" or pasa[2021] is False else 2021
        return {**r, "nivel": "falta", "titulo": f"Falta un dato para comprobar {hecho}", "pide": f"ingresos de {anio}",
                "texto": f"Lo decide el ingreso neto de {anio}, que aún no está. Los ingresos de 2024 no sirven para ese periodo."}
    if toca is None:
        ahora = _segun_reglas({**exp, "situacion": "primera", "obligada_antes": False}, hoy)
        if not ahora["periodo"]:
            return {**r, "nivel": "falta", "titulo": f"Falta un dato para comprobar {hecho}", "pide": ahora["falta"], "texto": f"Se necesita {ahora['falta']}."}
        toca = ahora["periodo"]
    if toca == hecho:
        antes = [a for a in faltan if a < 2022 or hecho > "2023/05"]
        sujeto = ""
        if antes:
            topes = " y ".join(f"en {f['anio']} no pasó de S/ {f['limite']:,.0f}" for f in filas if f["anio"] in antes)
            sujeto = f" Falta confirmar que {topes}: si pasó, le tocaba antes."
        return {**r, "nivel": "bien", "por_confirmar": antes, "titulo": f"{hecho} coincide con sus ingresos", "texto": f"Es el periodo que le tocaba para su primera declaración.{sujeto}"}
    if toca == "otro":
        texto = f"Sus ingresos de 2021 no llegaban a lo que pedía {hecho}."
    else:
        texto = f"Por sus ingresos, la primera le tocaba en {toca}."
    return {**r, "nivel": "mal", "toca": "" if toca == "otro" else toca, "titulo": f"{hecho} no coincide con sus ingresos",
            "texto": texto + f" Si la de {hecho} fue por un cambio de socios o de datos, está bien. Si fue la primera, revísalo: SUNAT da por no presentada la que se hizo en otro periodo."}


# ── ¿Qué me toca? ─────────────────────────────────────────────────────────────
SITUACIONES = {
    "primera": "Es la primera vez que declara",
    "cambio": "Ya declaró, y cambió un socio, sus datos o el gerente",
    "error": "Ya declaró, pero había un error",
    "otro_periodo": "Ya declaró, pero en un periodo que no le tocaba",
    "sin_cambios": "Ya declaró y nada cambió",
}


def que_me_toca(exp: dict, hoy: date) -> dict:
    """Devuelve periodo, motivo y tipo de declaración. Si falta un dato, dice cuál."""
    r = _segun_reglas(exp, hoy)
    manual = exp.get("periodo_manual")
    if manual and not r["nada"] and manual != r["periodo"]:
        r["avisos"].append(f"El periodo {manual} se eligió a mano" + (f"; según las reglas sería {r['periodo']}." if r["periodo"] else "."))
        r.update(sugerido=r["periodo"], periodo=manual, falta=None, tipo=r["tipo"] or "original")
    return r


def _segun_reglas(exp: dict, hoy: date) -> dict:
    sit = exp.get("situacion")
    r = {"periodo": None, "tipo": None, "motivo": "", "falta": None, "nada": False, "avisos": []}
    ruc = (exp.get("empresa") or {}).get("ruc", "")

    if not sit:
        r["falta"] = "responder si la empresa ya declaró antes"
        return r
    if sit == "sin_cambios":
        r.update(nada=True, motivo="Esta declaración no es anual. Se presenta una vez y se repite solo si algo cambia.")
        return r

    if sit == "cambio":
        cambio, formato = a_fecha(exp.get("fecha_cambio")), a_fecha(exp.get("fecha_comunicacion"))
        r["tipo"] = "actualizacion"
        if not formato:
            r["falta"] = "la fecha en que el socio entregó su nuevo formato o, si no lo entregó, en que se le comunicó por escrito que debe hacerlo"
            return r
        r.update(periodo=periodo_de(formato), limite=sumar_habiles(formato, 30),
                 segura=sumar_habiles(cambio or formato, 30))
        r["motivo"] = (f"Es una actualización. El periodo es el mes en que se entregó el formato o, si no, en que se hizo la comunicación: "
                       f"{nombre_periodo(r['periodo'])}.")
        if cambio and formato < cambio:
            r["avisos"].append("El formato tiene fecha anterior al cambio. Revisa las dos fechas.")
        if cambio and formato > sumar_habiles(cambio, 30):
            r["avisos"].append("El socio entregó el formato después de los 30 días hábiles que tenía desde el cambio.")
        return r

    if sit == "error":
        previo = exp.get("periodo_anterior")
        if not previo:
            r["falta"] = "el periodo de la declaración que se va a corregir"
            return r
        vence = vencimiento(previo, ruc, exp.get("buen_contribuyente", False))
        sustituye = bool(vence and hoy <= vence)
        r.update(periodo=previo, tipo="sustitutoria" if sustituye else "rectificatoria")
        r["motivo"] = ("La corrección lleva el mismo periodo de la declaración original. " +
                       ("Como el plazo aún no vence, es una sustitutoria." if sustituye
                        else "Como el plazo ya venció, es una rectificatoria."))
        return r

    # primera declaración, o repetición de una hecha en un periodo que no tocaba
    r["tipo"] = "original"
    if exp.get("obligada_antes"):
        previo = exp.get("periodo_anterior_2025")
        if not previo:
            r["falta"] = "elegir cuál de los tramos anteriores a 2025 le tocó"
            return r
        r.update(periodo=previo, motivo="Le tocaba uno de los tramos anteriores a 2025.")
        return r

    inscripcion = a_fecha((exp.get("empresa") or {}).get("fecha_inscripcion"))
    activacion = a_fecha((exp.get("empresa") or {}).get("fecha_activacion")) or inscripcion
    if not inscripcion:
        r["falta"] = "la fecha de inscripción en el RUC"
        return r
    if activacion > FIN_NUEVAS:
        r.update(periodo=periodo_de(activacion))
        r["motivo"] = (f"El RUC está activo desde el {larga(activacion)}. Para las empresas con RUC posterior al "
                       f"30 de noviembre de 2026, el periodo es el mes de inscripción o activación.")
        return r
    if activacion >= INICIO_NUEVAS:
        r.update(periodo="2026/11")
        r["motivo"] = (f"El RUC está activo desde el {larga(activacion)}. A las empresas inscritas o activadas entre el "
                       f"1 de enero de 2025 y el 30 de noviembre de 2026 les toca noviembre de 2026.")
        return r
    if exp.get("sin_declaraciones_2024"):
        r.update(periodo="2026/11", motivo="No presentó declaraciones de 2024, así que le toca el último tramo: noviembre de 2026.")
        return r
    calc = calcular_ingresos(exp.get("ingresos_2024") or {})
    if calc["monto"] is None:
        r["falta"] = "el monto de ingresos netos de 2024"
        return r
    t = tramo_de(calc["monto"])
    r.update(periodo=t["periodo"], monto=calc["monto"], tramo=t)
    r["motivo"] = (f"Sus ingresos netos de 2024 fueron S/ {calc['monto']:,.0f}. "
                   f"Ese monto está en el tramo de {t['texto']}, que declara {nombre_periodo(t['periodo'])}.")
    limite = cerca_de_limite(calc["monto"])
    if limite and calc["usada"] in ("reporte_anual", "reporte_mensual", "manual"):
        r["avisos"].append(f"El monto está cerca del límite de S/ {limite:,.0f}. Confírmalo con el FV 710 y los FV 621 de 2024.")
    return r


def estado_plazo(periodo: str, ruc: str, hoy: date, buen: bool = False, limite: date | None = None) -> dict:
    """Vence, días de diferencia y si el periodo ya se puede declarar."""
    vence = limite or vencimiento(periodo, ruc, buen)
    abierto = hoy > corte(periodo) if not limite else True
    return {"vence": vence, "dias": (vence - hoy).days if vence else None, "abierto": abierto,
            "corte": corte(periodo), "abre": corte(periodo) + timedelta(1)}


def multa(vence: date) -> dict | None:
    """Rango de la multa por no presentar: 0.6% de los ingresos netos, mínimo 5 UIT y máximo 50 UIT."""
    anio = (vence + timedelta(1)).year
    uit = UIT.get(anio)
    return {"anio": anio, "uit": uit, "min": 5 * uit, "max": 50 * uit} if uit else {"anio": anio, "uit": None}


# ── Porcentajes ───────────────────────────────────────────────────────────────
def porcentajes(acciones: list[float]) -> list[float]:
    total = sum(a or 0 for a in acciones)
    return [round((a or 0) / total * 100, 3) if total else 0.0 for a in acciones]


def ruc_valido(ruc: str) -> bool:
    ruc = str(ruc or "")
    if len(ruc) != 11 or not ruc.isdigit() or ruc[:2] not in ("10", "15", "16", "17", "20"):
        return False
    suma = sum(int(d) * f for d, f in zip(ruc, (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)))
    return (11 - suma % 11) % 10 == int(ruc[-1])
