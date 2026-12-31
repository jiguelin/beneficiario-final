"""Revisión antes de generar: lo que falta (bloquea), lo que conviene mirar y lo que solo se avisa.

El Excel de SUNAT revisa el formato de cada celda. Esta revisión además mira si los datos tienen sentido entre sí.
"""
from __future__ import annotations

import re
from datetime import date

from .modelo import (CAMPOS_PERSONA, ETIQUETAS, MINIMO, FUERA_DE_LISTA, TIPOS_EMPRESA, accionistas, analizar, cadena, cambios, datos_socio, empresas_intermediarias,
                     falta_su_firma, fecha_que_va,
                     es_simplificado, fmt, foto, nombre_cortado, nombre_corto, nombre_de, nombre_parentesco, nombre_valores, plano, plano_doc, porcentaje_por_socio, porcentaje_total,
                     sin_resolver, socio_por_id)
from .reglas import a_fecha, corta, corte, estado_plazo, nombre_periodo, que_me_toca, ruc_valido, vencimiento

CORREO = re.compile(r"[^@\s,;]+@[^@\s,;]+\.[A-Za-z]{2,}")
DOBLES_VALIDAS = {"ISAAC", "AARON", "SAAVEDRA", "LEE", "ROOSEVELT", "JOOST", "SAAD", "DEE", "ZOOEY", "COOPER"}
CAPITAL_BAJO = 500


class Hallazgos(list):
    def falta(self, donde: str, texto: str, campo: str = "") -> None:
        self.append({"nivel": "falta", "donde": donde, "texto": texto, "campo": campo})

    def revisar(self, donde: str, texto: str, campo: str = "", arreglo: dict | None = None) -> None:
        self.append({"nivel": "revisar", "donde": donde, "texto": texto, "campo": campo, "arreglo": arreglo})

    def nota(self, donde: str, texto: str) -> None:
        self.append({"nivel": "nota", "donde": donde, "texto": texto, "campo": ""})


def _documento_mal(tipo: str, numero: str) -> str:
    n = plano_doc(numero)
    if tipo == "01" and not re.fullmatch(r"\d{8}", n):
        return "El DNI tiene 8 dígitos."
    if tipo == "06" and not ruc_valido(n):
        return "El RUC no es válido."
    if tipo in ("04", "07") and not re.fullmatch(r"[A-Z0-9-]{4,12}", n):
        return "El carné o pasaporte lleva hasta 12 letras y números."
    if tipo in ("08", "09") and not re.fullmatch(r"[A-Z0-9-]{3,30}", n):
        return "El TIN o ID lleva hasta 30 letras y números."
    return ""


def _persona(h: Hallazgos, p: dict, donde: str, hoy: date) -> None:
    exigidos = ["num_doc", "nombres", "nacimiento", "nacionalidad", "domicilio", "relacion", "telefono", "correo"]
    for campo in exigidos + ([] if p["es_residente"] else ["pais_residencia"]):
        if not p.get(campo):
            h.falta(donde, f"Falta: {ETIQUETAS[campo].lower()}.", campo)
    if p["num_doc"] and (mal := _documento_mal(p["tipo_doc"], p["num_doc"])):
        h.falta(donde, mal, "num_doc")
    if p["es_residente"] and p["tipo_doc"] in ("08", "09"):
        h.falta(donde, "El TIN y el ID son para personas que no residen en Perú.", "tipo_doc")
    if not p["es_residente"] and p["tipo_doc"] in ("01", "04", "06", "07"):
        h.falta(donde, "Si no reside en Perú, el Excel pide TIN o ID.", "tipo_doc")
    if not p["es_residente"] and p["pais_residencia"] == "PE":
        h.falta(donde, "El país de residencia no puede ser Perú si no reside en Perú.", "pais_residencia")
    for campo, maximo in (("nombres", 150), ("domicilio", 150), ("telefono", 30), ("correo", 50)):
        if len(p.get(campo) or "") > maximo:
            h.falta(donde, f"{ETIQUETAS[campo]}: tiene {len(p[campo])} caracteres y SUNAT acepta {maximo}.", campo)
    if p["correo"] and not CORREO.fullmatch(p["correo"].strip()):
        h.falta(donde, "El correo no está bien escrito.", "correo")
    nacimiento = a_fecha(p["nacimiento"])
    if p["nacimiento"] and not nacimiento:
        h.falta(donde, "La fecha de nacimiento no es válida.", "nacimiento")
    elif nacimiento and (hoy - nacimiento).days < 18 * 365.25:
        h.revisar(donde, f"Nació el {corta(nacimiento)}: sería menor de edad.", "nacimiento")
    for palabra in plano(p["nombres"]).split():
        if re.search(r"([AEIOU])\1|(\w)\2\2", palabra) and palabra not in DOBLES_VALIDAS:
            h.revisar(donde, f"«{palabra}» parece tener una letra repetida. Compáralo con el DNI.", "nombres")


def _nombres_distintos(h: Hallazgos, exp: dict) -> None:
    """El mismo documento de identidad con el nombre escrito de dos maneras."""
    personas = {exp["representante"]["num_doc"]: "rep"}
    personas.update({datos_socio(exp, s)["num_doc"]: s["id"] for s in exp["socios"] if not s["es_rep"]})
    for numero, vistos in exp["nombres_vistos"].items():
        formas = {}
        for nombre, docs in vistos.items():
            if not any(nombre_cortado(nombre, otro) for otro in vistos):
                formas.setdefault(" ".join(sorted(re.findall(r"\w+", nombre))), (nombre, docs[0]))
        if len(formas) > 1 and numero in personas:
            detalle = "; ".join(f"«{n.title()}» en {d}" for n, d in formas.values())
            h.revisar(personas[numero], f"El nombre del documento {numero} está escrito de {len(formas)} maneras: {detalle}.", "nombres")


def _mismo_dia_otro_anio(fechas: list[date]) -> bool:
    return any(a != b and (a.day, a.month) == (b.day, b.month) for i, a in enumerate(fechas) for b in fechas[i + 1:])


def _son_parientes(s: dict, t: dict) -> bool:
    return any(p["socio"] == t["id"] for p in s["parientes"])


def _esposos(exp: dict, s: dict, t: dict) -> bool:
    """Uno puso el documento del otro como cónyuge o pareja."""
    a, b = plano_doc(datos_socio(exp, s)["num_doc"]), plano_doc(datos_socio(exp, t)["num_doc"])
    return bool(b and plano_doc(s["doc_conyuge"]) == b) or bool(a and plano_doc(t["doc_conyuge"]) == a)


def _comparten_apellidos(exp: dict, s: dict, t: dict, porcentajes: dict) -> bool:
    """Los dos apellidos iguales, o uno solo si alguno de los dos no llega a 10%."""
    a, b = (plano(datos_socio(exp, x)["nombres"]).split()[-2:] for x in (s, t))
    comunes = len(set(a) & set(b)) if len(a) == len(b) == 2 else 0
    alguno_bajo = any((porcentajes.get(x["id"]) or 100) < MINIMO for x in (s, t))
    return comunes == 2 or (comunes == 1 and alguno_bajo)


def _pareja_o_parientes(h: Hallazgos, exp: dict, s: dict, t: dict, porcentajes: dict) -> None:
    """Los porcentajes de cónyuges y parientes se suman. Avisa si nadie lo ha indicado."""
    if _son_parientes(s, t) or _son_parientes(t, s) or any(x["sin_acciones"] or x["es_empresa"] for x in (s, t)):
        return
    if _esposos(exp, s, t):
        bajos = [(x, y) for x, y in ((s, t), (t, s)) if (porcentajes.get(x["id"]) or 100) < MINIMO]
        for x, y in bajos:
            h.revisar(x["id"], f"{nombre_corto(exp, x)} es cónyuge o pareja de {nombre_corto(exp, y)}, que también es socio. SUNAT suma sus porcentajes: "
                               "así llega a 10% y se declara.", "", {"pariente": y["id"], "relacion": "08", "texto": "Marcar que son pareja"})
        if not bajos:
            h.nota("socios", f"{nombre_corto(exp, s)} y {nombre_corto(exp, t)} son pareja y socios. Cada uno se declara por su propiedad directa. "
                             "Si tu criterio es agregar también la indirecta, indícalo en la ficha de cada socio.")
    elif _comparten_apellidos(exp, s, t, porcentajes):
        h.nota("socios", f"{nombre_corto(exp, s)} y {nombre_corto(exp, t)} comparten apellidos. Si son parientes, sus porcentajes se suman. "
                         "Puedes indicarlo en la ficha de cada socio.")


def _hermano_de_la_pareja(exp: dict, s: dict, t: dict) -> bool:
    """¿Tiene los dos apellidos de la pareja de t? Solo es una pista."""
    a, b = plano(datos_socio(exp, s)["nombres"]).split(), plano(t["conyuge"]).split()
    return t["estado_civil"] in ("02", "05") and len(a) > 2 and len(b) > 2 and a[-2:] == b[-2:] and a != b


def _socios(h: Hallazgos, exp: dict, periodo: str | None, hoy: date) -> None:
    socios, tipo = exp["socios"], exp["empresa"]["tipo"]
    if not socios:
        h.falta("socios", "Falta agregar a los socios.")
        return
    analisis = analizar(exp)
    fin = corte(periodo) if periodo else None
    porcentajes, totales = porcentaje_por_socio(exp), porcentaje_total(exp)

    recientes = [s for s in socios if set(s["fuentes"]) - {"copia_literal", "escritura"}]
    for s in socios:
        if recientes and s["fuentes"] and s not in recientes:
            h.revisar(s["id"], f"{nombre_corto(exp, s)} figura solo como fundador en la copia literal. Los documentos más recientes no lo mencionan: "
                               "si vendió sus acciones, quítalo.")
    for i, s in enumerate(socios):
        for t in socios[i + 1:]:
            _pareja_o_parientes(h, exp, s, t, totales)
    if tipo == "EIRL" and len(accionistas(exp)) != 1:
        h.revisar("socios", f"Una E.I.R.L. tiene un solo titular y aquí hay {len(accionistas(exp))}.")
    if tipo in ("SAC", "SA", "SRL") and len(accionistas(exp)) == 1:
        h.revisar("socios", f"Una {TIPOS_EMPRESA[tipo]} tiene por lo menos 2 socios y aquí hay uno. Revisa si falta alguien.")
    documentos = [datos_socio(exp, s)["num_doc"] for s in socios if datos_socio(exp, s)["num_doc"]]
    for repetido in {d for d in documentos if documentos.count(d) > 1}:
        h.falta("socios", f"El documento {repetido} está en dos socios.")

    for a in analisis:
        s = a["socio"]
        quien = nombre_corto(exp, s)
        if s["es_empresa"]:
            _empresa_socia(h, exp, a, hoy, fin)
            continue
        if s["sin_acciones"] and not a["califica"]:
            h.falta(s["id"], f"{quien} no tiene acciones y su pareja no llega a 10%: no se declara. Quítala de la lista.")
            continue
        if not a["califica"]:
            if s["detras"] and not a["total"]:
                pass  # su porcentaje se pide en la ficha de la empresa
            elif not a["total"]:
                h.falta(s["id"], f"Falta el número de acciones o el porcentaje de {quien}.", "acciones")
            elif cunado := next((t for t in socios if t is not s and _hermano_de_la_pareja(exp, s, t)), None):
                h.nota(s["id"], f"{quien} tiene los mismos apellidos que {cunado['conyuge'].title()}, pareja de {nombre_corto(exp, cunado)}. Si son hermanos, "
                                f"con {nombre_corto(exp, cunado)} son cuñados: segundo grado de afinidad. SUNAT suma afinidad solo hasta el primero, "
                                f"así que su {fmt(a['total'])}% no se suma y no se declara.")
            elif not any(_esposos(exp, s, t) for t in socios if t is not s):
                h.nota(s["id"], f"{quien} tiene {fmt(a['total'])}% y no se declara. Si es cónyuge, conviviente o pariente de otro "
                                "socio, márcalo: sus porcentajes se suman.")
            continue
        if not s["es_rep"]:
            _persona(h, s, s["id"], hoy)
        elif not s["relacion"]:
            h.falta(s["id"], "Falta: relación con la empresa.", "relacion")
        if not s["estado_civil"]:
            h.falta(s["id"], f"Falta: {ETIQUETAS['estado_civil'].lower()}.", "estado_civil")
        if not fecha_que_va(s):
            h.falta(s["id"], "Falta la fecha en que entregó su formato firmado o, si aún no lo entrega, la fecha en que se le comunicó por escrito que debe hacerlo.", "fecha_formato")
        if a["directo"]:
            _valores(h, s, hoy, fin)
        if s["estado_civil"] in ("02", "05"):
            for campo in ("doc_conyuge", "regimen"):
                if not s[campo]:
                    h.falta(s["id"], f"Falta: {ETIQUETAS[campo].lower()}.", campo)
            if s["regimen"] and (s["regimen"] == "03") != (s["estado_civil"] == "05"):
                h.falta(s["id"], "El régimen no corresponde al estado civil: casado usa gananciales o separación; unión de hecho usa unión de hecho.", "regimen")
            if len(plano_doc(s["doc_conyuge"])) > 15:
                h.falta(s["id"], "El documento del cónyuge lleva hasta 15 caracteres.", "doc_conyuge")
        if (desde := a_fecha(s["regimen_desde"])) and desde > hoy:
            h.revisar(s["id"], "La fecha del matrimonio o de la unión de hecho es posterior a hoy.", "regimen_desde")
        cierta = a_fecha(s["fecha_cierta"])
        for campo, cual in (("fecha_formato", "El formato"), ("fecha_comunicado", "La comunicación")):
            if (f := a_fecha(s[campo])) and f > hoy:
                h.falta(s["id"], f"{cual} no puede tener una fecha posterior a hoy.", campo)
            if f and cierta and f < cierta and a_fecha(fecha_que_va(s)) == f:
                h.revisar(s["id"], f"{cual} tiene fecha {corta(f)}, antes de la fecha cierta ({corta(cierta)}).", campo)
        if s in falta_su_firma(exp):
            h.nota(s["id"], f"{quien} todavía no entrega su formato firmado. Se declara con la fecha de la comunicación ({corta(s['fecha_comunicado'])}). Guarda el cargo o la captura con su conformidad.")
        if a["total"] < MINIMO and s["parientes"] and all(p["relacion"] in FUERA_DE_LISTA for p in s["parientes"]):
            h.revisar(s["id"], f"{quien} llega a 10% sumando a sus parientes, pero la lista de SUNAT no trae ese vínculo "
                               f"({nombre_parentesco(s['parientes'][0]['relacion']).lower()}). El Excel sale solo con su propiedad directa. Consulta a SUNAT cómo indicarlo.")
        for p in s["parientes"]:
            if p["fila"] and not p["relacion"]:
                h.falta(s["id"], "Falta indicar el parentesco con el otro socio.")

    if not any(a["califica"] for a in analisis) and not sin_resolver(exp) and not any(s["es_empresa"] and not totales[s["id"]] for s in socios):
        h.falta("socios", "Ningún socio llega a 10%. En ese caso se declara a quien controla la empresa o a su gerente, y esta versión no arma ese archivo.")

    for campo, nombre in (("fecha_cierta", "La fecha cierta"), ("fecha_formato", "La fecha del formato")):
        fechas = [f for a in analisis if a["califica"] and (f := a_fecha(a["socio"][campo]))]
        if _mismo_dia_otro_anio(fechas):
            h.revisar("socios", f"{nombre} tiene el mismo día y mes, pero distinto año, entre socios: {', '.join(corta(f) for f in fechas)}. Revisa el año.", campo)

    _capital(h, exp, porcentajes)


def _valores(h: Hallazgos, s: dict, hoy: date, fin: date | None) -> None:
    """Las acciones que tiene a su nombre en la empresa que declara."""
    for campo in ("acciones", "valor_nominal", "tipo_acciones", "fecha_cierta", "custodia"):
        if not s.get(campo):
            nombre = nombre_valores(s["tipo_valor"]) if campo == "acciones" else ETIQUETAS[campo]
            h.falta(s["id"], f"Falta: {nombre.lower()}.", campo)
    for campo in ("acciones", "valor_nominal"):
        if s.get(campo) and not 0 < s[campo] < 10_000_000_000:
            h.falta(s["id"], f"{ETIQUETAS[campo]}: debe ser mayor que 0.", campo)
    tipo_acciones = plano(s["tipo_acciones"])
    if len(tipo_acciones) > 30:
        h.falta(s["id"], "El tipo de acciones lleva hasta 30 caracteres.", "tipo_acciones")
    elif tipo_acciones and "VOTO" not in tipo_acciones:
        h.revisar(s["id"], f"El tipo de acciones dice «{s['tipo_acciones']}». SUNAT pide indicar si tienen derecho a voto.", "tipo_acciones",
                  {"campo": "tipo_acciones", "valor": "CON DERECHO A VOTO", "texto": "Cambiar a CON DERECHO A VOTO"})
    cierta = a_fecha(s["fecha_cierta"])
    if cierta and cierta >= hoy:
        h.falta(s["id"], "La fecha cierta debe ser anterior a hoy.", "fecha_cierta")
    elif cierta and fin and cierta > fin:
        h.revisar(s["id"], f"Su fecha cierta es {corta(cierta)}, después del corte ({corta(fin)}). A esa fecha todavía no era socio.", "fecha_cierta")


def _empresa_socia(h: Hallazgos, exp: dict, a: dict, hoy: date, fin: date | None) -> None:
    """Una empresa en medio: sus dueños tienen que estar completos y sus datos van en el Excel de la cadena."""
    s, quien = a["socio"], nombre_corto(exp, a["socio"])
    if not a["total"]:
        if not s["detras"]:
            h.falta(s["id"], f"Falta el número de acciones o el porcentaje de {quien}.", "acciones")
        return
    en_medio = any(x["id"] == s["id"] for x in empresas_intermediarias(exp))
    suma = round(sum(d["porcentaje"] or 0 for d in s["duenos"]), 3)
    if not s["duenos"]:
        if a["total"] >= MINIMO:
            h.falta(s["id"], f"{quien} es una empresa con {fmt(a['total'])}%. Hay que declarar a las personas que están detrás: agrega a sus dueños en su ficha.")
        elif not s["detras"]:
            h.revisar(s["id"], f"{quien} es una empresa. Revisa si alguno de los otros socios también participa en ella.")
    else:
        for d in s["duenos"]:
            if not d["porcentaje"]:
                h.falta(f"{s['id']}>{d['socio']}", f"Falta el porcentaje de {nombre_corto(exp, socio_por_id(exp, d['socio']))} en {quien}.", "porcentaje")
        if suma > 100.01:
            h.falta(s["id"], f"Los dueños de {quien} suman {fmt(suma)}%, más de 100%.")
        elif s["id"] in sin_resolver(exp) and all(d["porcentaje"] for d in s["duenos"]):
            h.falta(s["id"], f"Falta el {fmt(100 - suma)}% de los dueños de {quien}. Ahí puede haber alguien que llegue a 10%.")
        elif suma < 99.99 and all(d["porcentaje"] for d in s["duenos"]):
            h.revisar(s["id"], f"Los dueños de {quien} suman {fmt(suma)}%. Con lo que falta nadie llega solo a 10%, salvo que también participe por otro lado.")
    if not en_medio:
        return
    for campo, nombre in (("nombres", "razón social"), ("num_doc", "RUC" if s["es_residente"] else "número tributario de su país"), ("domicilio", "dirección")):
        if not s[campo]:
            h.falta(s["id"], f"Falta: {nombre}.", campo)
    if not s["es_residente"] and not s["pais_residencia"]:
        h.falta(s["id"], "Falta: país de residencia.", "pais_residencia")
    if s["es_residente"] and s["num_doc"] and not ruc_valido(plano_doc(s["num_doc"])):
        h.falta(s["id"], "El RUC no es válido.", "num_doc")
    if not s["detras"] and any(t["raiz"] == s["id"] and t["nivel"] > 1 for t in cadena(exp)):
        _valores(h, s, hoy, fin)  # de ellas salen los datos de quienes están detrás


def _capital(h: Hallazgos, exp: dict, porcentajes: dict) -> None:
    socios = accionistas(exp)
    con_acciones = all((s.get("acciones") or 0) > 0 for s in socios)
    total = sum(p or 0 for p in porcentajes.values())
    if con_acciones:
        leidos = [s.get("porcentaje") for s in socios]
        del_excel = any(s["origen"].get("porcentaje", {}).get("via") == "excel" for s in socios)
        incompleto = del_excel and all(leidos) and sum(leidos) < 99.9
        if incompleto:  # el Excel anterior solo trae a quienes se declararon
            h.revisar("socios", f"Los porcentajes de los documentos suman {fmt(sum(leidos))}%: falta un socio que no se declaró por tener menos de 10%. "
                                "Agrégalo, o los porcentajes que calcula la app saldrán más altos.")
        for s in socios:
            leido = s.get("porcentaje")
            if not incompleto and leido and abs(leido - porcentajes[s["id"]]) > 0.0005:
                h.nota(s["id"], f"{nombre_corto(exp, s)}: {s['origen'].get('porcentaje', {}).get('doc') or 'el documento'} dice {fmt(leido)}% y con las acciones sale "
                                f"{fmt(porcentajes[s['id']])}%. La app usa el que sale de las acciones.")
        capital = sum(s["acciones"] * (s.get("valor_nominal") or 0) for s in socios)
        if 0 < capital < CAPITAL_BAJO:
            h.revisar("socios", f"Las acciones suman un capital de S/ {capital:,.2f}. Parece muy bajo: revisa el número de acciones y el valor nominal.", "acciones")
        for c in exp["capitales"]:
            if c["valor"] and abs(c["valor"] - capital) > max(1, c["valor"] * 0.001):
                h.revisar("socios", f"Las acciones suman S/ {capital:,.2f} y el capital en {c['doc']} es S/ {c['valor']:,.2f}.", "acciones")
    elif total and abs(total - 100) > 0.01 and all(porcentajes[s["id"]] for s in socios):
        h.falta("socios", f"Los porcentajes suman {fmt(total)}%, no 100%. En la Ficha RUC suelen estar redondeados o sin actualizar: escribe las acciones de cada socio, "
                          "o sube la escritura o una hoja de cálculo con sus acciones.")


def _empresa(h: Hallazgos, exp: dict) -> None:
    e = exp["empresa"]
    for campo in ("ruc", "razon_social", "celular", "correo"):
        if not e[campo]:
            h.falta("empresa", f"Falta: {ETIQUETAS[campo]}." if campo == "ruc" else f"Falta: {ETIQUETAS[campo].lower()}.", campo)
    if e["ruc"] and not ruc_valido(e["ruc"]):
        h.falta("empresa", "El RUC no es válido. Revisa los 11 dígitos.", "ruc")
    if len(e["razon_social"]) > 100:
        h.falta("empresa", "La razón social pasa de 100 caracteres.", "razon_social")
    if e["celular"] and not re.fullmatch(r"9\d{8}", re.sub(r"\s", "", e["celular"])):
        h.falta("empresa", "El celular tiene 9 dígitos y empieza con 9.", "celular")
    if e["correo"] and (len(e["correo"]) > 50 or not CORREO.fullmatch(e["correo"].strip())):
        h.falta("empresa", "El correo no está bien escrito o pasa de 50 caracteres.", "correo")


def _declaraciones(h: Hallazgos, exp: dict, toca: dict, hoy: date) -> None:
    """Coherencia con lo que ya se envió a SUNAT."""
    e, declara = exp["empresa"], sum(a["califica"] for a in analizar(exp))
    tocaba = que_me_toca({**exp, "situacion": "primera", "periodo_manual": ""}, hoy).get("periodo")
    if exp["declarado_antes"] and tocaba and exp["declarado_antes"].get("periodo") and exp["situacion"] in ("primera", "error", "sin_cambios") \
            and exp["declarado_antes"]["periodo"] != tocaba:
        h.revisar("periodo", f"El Excel anterior está hecho para {exp['declarado_antes']['periodo']} y a esta empresa le tocaba {tocaba}.")
    for envio in exp["historial"]:
        etiqueta = f"El envío N.° {envio['orden']}" if envio.get("orden") else "El envío registrado"
        if envio.get("simplificado") and declara > 1 and not envio.get("archivos"):
            h.revisar("periodo", f"{etiqueta} ({envio['periodo']}) no muestra archivos adjuntos, y la empresa tiene {declara} beneficiarios finales. "
                                 "Parece que se usó el formulario simplificado, que admite uno solo. Si fue así, falta corregirlo.")
        limite = vencimiento(envio["periodo"], e["ruc"], exp["buen_contribuyente"]) if envio.get("periodo") else None
        enviado = a_fecha(envio.get("fecha"))
        if limite and enviado and enviado > limite and envio.get("tipo", "original") == "original":
            h.nota("periodo", f"{etiqueta} se presentó el {corta(enviado)} y vencía el {corta(limite)}.")
    for periodo in sorted({g["periodo"] for g in exp["generados"]}):
        limite = vencimiento(periodo, e["ruc"], exp["buen_contribuyente"])
        ultima = max(g["fecha"] for g in exp["generados"] if g["periodo"] == periodo)
        if limite and a_fecha(ultima) > limite:
            h.nota("periodo", f"Los archivos de {periodo} se generaron el {corta(ultima)} y ese periodo vencía el {corta(limite)}.")
    if exp["situacion"] == "primera" and exp["historial"]:
        ultimo = exp["historial"][-1]
        h.revisar("periodo", f"Elegiste primera declaración, pero ya hay un envío del periodo {ultimo['periodo']}. "
                             "Si vas a corregirlo o actualizarlo, cambia la respuesta en «Qué me toca».")
    if toca.get("tipo") not in (None, "original") and (exp["declarado_antes"] or {}).get("socios") and not cambios(exp["declarado_antes"], foto(exp)):
        h.revisar("periodo", "La app no encuentra diferencias en socios, porcentajes, domicilio, estado civil ni gerente con lo ya declarado. "
                             "Confirma que ya escribiste el cambio.")
    if toca.get("tipo") in ("sustitutoria", "rectificatoria"):
        if not exp["orden_anterior"]:
            h.falta("periodo", "Falta el número de orden de la declaración anterior.", "orden_anterior")
        elif not re.fullmatch(r"\d{1,10}", exp["orden_anterior"].strip()):
            h.falta("periodo", "El número de orden anterior lleva solo números, hasta 10.", "orden_anterior")


# Lo que pide el formulario simplificado de SUNAT. Lo demás solo va en el formato que firma el beneficiario.
PIDE_DEL_REPRESENTANTE = {"es_residente", "pais_residencia", "tipo_doc", "num_doc", "nombres"}
PIDE_DEL_BENEFICIARIO = PIDE_DEL_REPRESENTANTE | {"domicilio", "estado_civil", "doc_conyuge", "regimen", "porcentaje"}


def _lo_pide(exp: dict, donde: str, campo: str) -> bool:
    """¿El formulario simplificado pide este dato? Solo se pregunta cuando va por el simplificado."""
    if donde in ("empresa", "socios", "periodo") or not campo:
        return True
    if donde == "rep":
        titular = next((a["socio"] for a in analizar(exp) if a["califica"]), {})
        return campo in (PIDE_DEL_BENEFICIARIO if titular.get("es_rep") else PIDE_DEL_REPRESENTANTE)
    return campo in PIDE_DEL_BENEFICIARIO


def _solo_lo_que_pide(exp: dict, hallazgos: list[dict]) -> list[dict]:
    """En el simplificado, lo que falta para el formato firmado se avisa aparte y no detiene la declaración."""
    beneficiario_es_rep = any(a["califica"] and a["socio"]["es_rep"] for a in analizar(exp))
    salida = []
    for x in hallazgos:
        if x["nivel"] == "nota" or _lo_pide(exp, x["donde"], x["campo"]):
            salida.append(x)
        elif x["donde"] != "rep" or beneficiario_es_rep:  # del gerente que no es beneficiario no se usa nada más
            salida.append({**x, "nivel": "formato"})
    return salida


def revisar(exp: dict, hoy: date) -> list[dict]:
    h = Hallazgos()
    toca = que_me_toca(exp, hoy)
    periodo = toca.get("periodo")
    if toca.get("falta"):
        h.falta("periodo", f"Para saber el periodo se necesita {toca['falta']}.")
    if periodo:
        plazo = estado_plazo(periodo, exp["empresa"]["ruc"], hoy, exp["buen_contribuyente"], toca.get("limite"))
        if not plazo["abierto"]:
            h.falta("periodo", f"El periodo {periodo} todavía no termina. El Excel de SUNAT lo acepta desde el {corta(plazo['abre'])}.")
        inscripcion = a_fecha(exp["empresa"]["fecha_inscripcion"])
        if inscripcion and corte(periodo) < inscripcion:
            h.revisar("periodo", f"La empresa se inscribió el {corta(inscripcion)}, después de {nombre_periodo(periodo)}.")
    for aviso in toca.get("avisos", []):
        h.revisar("periodo", aviso)
    _empresa(h, exp)
    _persona(h, exp["representante"], "rep", hoy)
    _socios(h, exp, periodo, hoy)
    _nombres_distintos(h, exp)
    _declaraciones(h, exp, toca, hoy)
    if exp["empresa"]["tipo"] in ("SA", "SAC") and periodo:
        h.nota("socios", f"Confirma con la matrícula de acciones que estos eran los socios el {corta(corte(periodo))}. "
                         "La venta de acciones no se inscribe en SUNARP.")
    return _solo_lo_que_pide(exp, h) if es_simplificado(exp) else list(h)


def pendientes(exp: dict) -> list[tuple[str, str]]:
    """Datos leídos por IA o calculados que nadie ha confirmado: (donde, campo)."""
    lista = [("empresa", c) for c in exp["empresa"]["pendientes"]] + [("rep", c) for c in exp["representante"]["pendientes"]]
    en_medio = {s["id"] for s in empresas_intermediarias(exp)}
    for a in analizar(exp):
        s = a["socio"]
        lista += [(f"{s['id']}>{d['socio']}", c) for d in s["duenos"] for c in d["pendientes"]]
        if a["califica"] or not a["total"] or s["id"] in en_medio:
            lista += [(s["id"], c) for c in s["pendientes"] if not (s["es_rep"] and c in CAMPOS_PERSONA)]
    return lista


def clave_hallazgo(hallazgo: dict) -> str:
    return f"{hallazgo['donde']}|{hallazgo['texto']}"


def en_palabras(exp: dict, hallazgos: list[dict]) -> list[str]:
    """Junta en una línea lo que le falta a cada persona: «Ana Ruiz: falta domicilio, teléfono»."""
    faltan: dict[str, list[str]] = {}
    lineas = []
    for h in hallazgos:
        quien = "" if h["donde"] in ("socios", "periodo") else nombre_de(exp, h["donde"])
        if h["texto"].startswith("Falta: "):
            faltan.setdefault(quien, []).append(h["texto"].removeprefix("Falta: ").rstrip("."))
        else:
            lineas.append(h["texto"] if not quien or quien in h["texto"] else f"{quien}: {h['texto']}")
    return lineas + [f"{quien}: falta {', '.join(campos)}." for quien, campos in faltan.items()]


def bloqueos(exp: dict, hoy: date) -> list[str]:
    """Razones por las que todavía no se puede generar. Lista vacía: listo."""
    lista = en_palabras(exp, [h for h in revisar(exp, hoy) if h["nivel"] == "falta"])
    if exp["conflictos"]:
        n = len(exp["conflictos"])
        lista.append(f"{'Un dato no coincide' if n == 1 else f'{n} datos no coinciden'} entre documentos. Elige cuál vale.")
    simple = es_simplificado(exp)
    if n := sum(not simple or _lo_pide(exp, donde, campo) for donde, campo in pendientes(exp)):
        lista.append(f"{'Queda un dato' if n == 1 else f'Quedan {n} datos'} por confirmar.")
    return lista


def alertas_sin_revisar(exp: dict, hoy: date) -> list[dict]:
    return [h for h in revisar(exp, hoy) if h["nivel"] == "revisar" and clave_hallazgo(h) not in exp["revisados"]]


def otro_periodo_le_tocaba(exp: dict, envio: dict, hoy: date) -> str:
    """El periodo que le tocaba por primera vez, si no es el de su envío. Puede estar bien: una actualización va en el mes del cambio."""
    tocaba = que_me_toca({**exp, "situacion": "primera", "periodo_manual": ""}, hoy).get("periodo")
    return tocaba if tocaba and envio.get("periodo") and tocaba not in {h.get("periodo") for h in exp["historial"]} else ""


def presentada(exp: dict, toca: dict) -> dict | None:
    """El envío que ya cumple con lo que toca ahora, si existe. No cuentan los envíos de los que parte una corrección o actualización."""
    corrige = toca["tipo"] in ("sustitutoria", "rectificatoria")
    for envio in reversed(exp["historial"]):
        if envio.get("orden") and envio["orden"] in (exp["base_orden"], exp["orden_anterior"] if corrige else ""):
            return None
        if envio.get("periodo") == toca["periodo"] and envio.get("tipo", toca["tipo"]) == toca["tipo"]:
            return envio
    return None


ESTADOS = {
    "presentado": "Presentado", "listo": "Listo para generar", "alertas": "Con alertas", "falta": "Faltan datos",
    "espera": "Aún no abre", "nada": "Al día",
}


def estado(exp: dict, hoy: date) -> dict:
    """Resumen para la lista de empresas."""
    toca = que_me_toca(exp, hoy)
    periodo = toca.get("periodo")
    r = {"periodo": periodo or "", "vence": None, "dias": None, "clave": "falta", "faltan": 0, "tipo": toca["tipo"]}
    if toca["nada"]:
        ultimo = exp["historial"][-1] if exp["historial"] else {}
        return {**r, "clave": "presentado" if ultimo else "nada", "periodo": ultimo.get("periodo", "")}
    if periodo:
        plazo = estado_plazo(periodo, exp["empresa"]["ruc"], hoy, exp["buen_contribuyente"], toca.get("limite"))
        r.update(vence=plazo["vence"], dias=plazo["dias"])
        if presentada(exp, toca):
            return {**r, "clave": "presentado"}
        if not plazo["abierto"]:
            return {**r, "clave": "espera"}
    faltan = bloqueos(exp, hoy)
    r["faltan"] = len(faltan)
    r["clave"] = "falta" if faltan else ("alertas" if alertas_sin_revisar(exp, hoy) else "listo")
    return r
