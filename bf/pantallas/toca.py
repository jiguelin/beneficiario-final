"""Qué periodo le toca, por qué y qué hacer si ya venció."""
from __future__ import annotations

import streamlit as st

from .. import sesion, ui
from ..control import aparte
from ..modelo import declarado_en, forma_de_presentar
from ..parametros import PARAMETROS, enlace
from ..reglas import (ETIQUETA_SUMA, FIN_NUEVAS, INICIO_NUEVAS, SITUACIONES, UIT, a_fecha, calcular_ingresos, comprobar_periodo, corta, estado_plazo,
                      fechas_vencimiento, larga, multa, nombre_periodo, partes, que_me_toca, tramo_anterior, tramos)
from ..validaciones import presentada
from . import archivos

TIPO = {"original": "Declaración original", "actualizacion": "Nueva declaración por cambio de datos", "sustitutoria": "Sustitutoria",
        "rectificatoria": "Rectificatoria"}


def mostrar() -> None:
    exp, hoy = sesion.exp(), sesion.hoy()
    izquierda, derecha = st.columns([1, 1.15], gap="large")
    with izquierda:
        _preguntas(exp)
    with derecha:
        toca = que_me_toca(exp, hoy)
        _resultado(exp, toca, hoy)
        if toca["periodo"] and not presentada(exp, toca):
            ui.presentacion(forma_de_presentar(exp))
        _explicaciones(exp, toca)


# ── Preguntas ─────────────────────────────────────────────────────────────────
def _preguntas(exp: dict) -> None:
    st.subheader("Cuéntame de la empresa")
    if aparte(exp) and not exp["historial"]:
        st.info("Está en «Control de anteriores». Si ya declaró, sube la constancia en «Documentos». Si nunca declaró, elige «Es la primera vez que declara» "
                "y pasará a «Por declarar».", icon=":material/fact_check:")
    if exp["historial"]:
        u = exp["historial"][-1]
        st.info(f"Ya hay un envío registrado: {'N.° ' + u['orden'] + ', ' if u.get('orden') else ''}periodo {u['periodo'] or 'sin dato'}"
                f"{', del ' + corta(u['fecha']) if u.get('fecha') else ''}.", icon=":material/history:")
    elif exp["declarado_antes"]:
        st.info(f"Subiste un Excel anterior del periodo {exp['declarado_antes']['periodo']}. Si ya se envió, esta no es la primera vez.", icon=":material/history:")
    ui.opcion_suelta("situacion", "¿La empresa ya presentó la declaración de beneficiario final?", SITUACIONES)
    situacion = exp["situacion"]
    if situacion in ("primera", "otro_periodo"):
        _primera(exp)
    elif situacion == "cambio":
        ui.fecha_suelta("fecha_cambio", "¿Cuándo fue el cambio?", "Fecha de la transferencia de acciones, del nuevo domicilio o del nuevo gerente.")
        ui.fecha_suelta("fecha_comunicacion", "¿Cuándo entregó el socio su nuevo formato?",
                        "Si aún no lo entrega, la fecha en que se le comunicó por escrito que debe hacerlo. Si cambió el gerente, la fecha en que se comunicó. De esta fecha sale el periodo.")
    elif situacion == "error":
        _error(exp)
    if situacion and situacion != "sin_cambios":
        with st.expander("Usar otro periodo"):
            st.caption("Solo si tu contador tiene una razón. SUNAT considera no presentada una declaración hecha en un periodo que no toca.")
            opciones = {p: f"{p} · {nombre_periodo(p)}" for p in _periodos()}
            ui.opcion_suelta("periodo_manual", "Periodo", opciones, radio=False)
            if exp["periodo_manual"]:
                ui.texto_suelto("motivo_manual", "Motivo", "Queda escrito en la hoja de sustento.")
                if st.button("Volver al periodo que dan las reglas"):
                    exp["periodo_manual"] = exp["motivo_manual"] = ""
                    sesion.cambio("Volvió al periodo de las reglas")
                    sesion.refrescar()
                    st.rerun()


def _periodos() -> list[str]:
    hoy = sesion.hoy()
    lista = [f"{a}/{m:02d}" for a in range(2019, hoy.year + 1) for m in range(1, 13)]
    return [p for p in reversed(lista) if "2019/11" <= p <= f"{hoy.year}/{hoy.month:02d}"]


def _primera(exp: dict) -> None:
    ui.fecha("empresa", "fecha_inscripcion", ayuda="Está en la Ficha RUC.")
    if exp["empresa"]["fecha_activacion"] or st.checkbox("El RUC estuvo de baja y se reactivó", key=ui.clave("exp", "reactivo")):
        ui.fecha("empresa", "fecha_activacion", "Fecha de reactivación")
    inicio = a_fecha(exp["empresa"]["fecha_activacion"]) or a_fecha(exp["empresa"]["fecha_inscripcion"])
    if not inicio or inicio >= INICIO_NUEVAS:
        return
    sugerido = tramo_anterior(exp["ingresos_anio"])
    ui.casilla_suelta("obligada_antes", "Ya estaba obligada antes de 2025",
                      "Las empresas más grandes empezaron a declarar entre 2019 y 2023. Si le tocaba y no lo hizo, declara en ese periodo.")
    if sugerido and not exp["obligada_antes"]:
        st.warning(f"Parece que sí: en {sugerido['anio']} tuvo ingresos netos de S/ {sugerido['monto']:,.0f}, más de {sugerido['mas_de_uit']:,} UIT. "
                   f"Le habría tocado {sugerido['periodo']}. Confírmalo con sus declaraciones.")
    if exp["obligada_antes"]:
        ui.opcion_suelta("periodo_anterior_2025", "¿Cuál le tocó?",
                         {t["periodo"]: f"{t['periodo']}: {t['texto']}" for t in PARAMETROS["tramos_anteriores"]})
        return
    _ingresos(exp)


def _ingresos(exp: dict) -> None:
    st.markdown("**Ingresos netos de 2024**")
    ingresos = exp["ingresos_2024"]
    ui.casilla_suelta("sin_declaraciones_2024", "No presentó ninguna declaración de 2024")
    if exp["sin_declaraciones_2024"]:
        return
    calculo = calcular_ingresos(ingresos)
    leidas = {k: v for k, v in calculo["sumas"].items() if k != "manual"}
    if leidas:
        for k, v in leidas.items():
            marca = "**" if k == calculo["usada"] else ""
            st.markdown(f"- {marca}{ETIQUETA_SUMA[k]}: S/ {v:,.2f}{marca}{' (se usa esta, la mayor)' if marca and len(leidas) > 1 else ''}")
        meses = sorted(ingresos["fv621"])
        if meses and len(meses) < 12:
            faltan = [f"{m:02d}" for m in range(1, 13) if f"{m:02d}" not in meses]
            st.caption(f":orange[Faltan las mensuales de estos meses de 2024: {', '.join(faltan)}. La suma puede quedar corta.]")
    else:
        st.caption("Sube la declaración anual 2024, los FV 621 de 2024 o un reporte tributario emitido desde 2025. También puedes escribir el monto.")
    k = ui.clave("exp", "ingreso_manual")
    st.text_input("Escribir el monto a mano (S/)", value=ui.con_miles(ingresos["manual"]), key=k, on_change=_monto, args=("manual", k),
                  help="Si lo escribes, se usa este en lugar de lo leído. Déjalo vacío para volver a lo leído.")
    if ingresos["fv710"]:
        k = ui.clave("exp", "ingreso_rer")
        st.text_input("Si tuvo meses en RER en 2024: suma de la casilla 301 de esos meses (S/)", value=ui.con_miles(ingresos["rer"] or None), key=k,
                      on_change=_monto, args=("rer", k), help="Se agrega a la declaración anual.")


def _monto(campo: str, llave: str) -> None:
    valor = ui.a_numero(st.session_state[llave])
    sesion.exp()["ingresos_2024"][campo] = valor if campo == "manual" else (valor or 0.0)
    sesion.cambio()


def _error(exp: dict) -> None:
    envios = {h["periodo"]: h for h in exp["historial"] if h.get("periodo")}
    if envios and not exp["periodo_anterior"]:
        ultimo = exp["historial"][-1]
        if st.button(f"Corregir el envío {ultimo.get('orden') or ''} del periodo {ultimo['periodo']}", icon=":material/edit:"):
            exp["periodo_anterior"], exp["orden_anterior"] = ultimo["periodo"], ultimo.get("orden", "")
            sesion.cambio("Empezó una corrección")
            sesion.refrescar()
            st.rerun()
    ui.opcion_suelta("periodo_anterior", "Periodo de la declaración que vas a corregir", {p: f"{p} · {nombre_periodo(p)}" for p in _periodos()}, radio=False)
    ui.texto_suelto("orden_anterior", "Número de orden de esa declaración", "Está en la constancia. Solo números.", max_chars=10)
    st.caption("La corrección lleva toda la información, también la que no cambió.")


# ── Comprobar una declaración ya presentada ───────────────────────────────────
def _comprobacion(exp: dict, hoy) -> None:
    """Para un cliente nuevo que dice que ya declaró: ¿lo hizo en el periodo que le tocaba?"""
    if not (c := comprobar_periodo(exp, hoy)):
        return
    icono = {"bien": ":green[:material/check_circle:]", "mal": ":orange[:material/warning:]", "falta": ":gray[:material/help:]"}[c["nivel"]]
    with st.container(border=True):
        st.markdown(f"{icono} **{c['titulo']}**  \n{c['texto']}")
        if c["nivel"] != "bien" or exp["control_nota"]:
            ui.texto_suelto("control_nota", "Si ya lo revisaste y está bien, anota por qué", "En «Control de anteriores» saldrá como revisada.")
        if not c["filas"]:
            return
        if c["plazo"]:
            st.write(c["plazo"])
        st.markdown("| Año | Ingresos netos | Tocaba si pasaba de | |\n|---|---:|---:|---|\n" + "\n".join(
            f"| {f['anio']} | {'S/ ' + format(f['monto'], ',.0f') if f['monto'] is not None else '-'} | S/ {f['limite']:,.0f} ({f['uit']} UIT), en {f['periodo']} | {f['dice']} |"
            for f in c["filas"]))
        if c["faltan"] or exp["ingresos_mano"]:
            anios = sorted(set(c["faltan"]) | {int(a) for a in exp["ingresos_mano"]})
            for col, anio in zip(st.columns(2), anios):
                k = ui.clave("exp", f"ingreso_{anio}")
                col.text_input(f"Ingresos netos de {anio} (S/)", value=ui.con_miles(exp["ingresos_mano"].get(str(anio))), key=k, on_change=_monto_anio, args=(str(anio), k))
            lista = " y ".join(str(a) for a in anios)
            st.caption(f"Escríbelos aquí o sube en «Documentos» la declaración anual (FV 710) de {lista}, o sus doce FV 621. "
                       "Un reporte tributario emitido hoy ya no trae esos años.")
        st.caption(f"Reglas: {enlace('tramos_antes')}, artículos 2 y 3.")


def _monto_anio(anio: str, llave: str) -> None:
    valor, mano = ui.a_numero(st.session_state[llave]), sesion.exp()["ingresos_mano"]
    if valor is None:
        mano.pop(anio, None)
    else:
        mano[anio] = valor
    sesion.cambio()


# ── Resultado ─────────────────────────────────────────────────────────────────
def _resultado(exp: dict, toca: dict, hoy) -> None:
    st.subheader("Qué me toca")
    if toca["nada"] and exp["historial"]:
        ultimo = exp["historial"][-1]
        _ya_presentado(ultimo, ultimo.get("periodo") or "sin dato", None)
        _comprobacion(exp, hoy)
        if not ultimo.get("foto") and not declarado_en(exp, ultimo.get("periodo", "")):
            st.info("Sube también el Excel que se envió, en «Documentos». Así, si algo cambia, la app sabe qué se había declarado.")
        archivos.siguiente(exp, ultimo)
        return
    if toca["nada"]:
        ui.tarjeta(ui.VERDE, "No tiene que presentar nada", [toca["motivo"]])
        return
    if not toca["periodo"]:
        ui.tarjeta(ui.GRIS, "Falta un dato", [f"Para decirte el periodo se necesita {toca['falta']}."])
        return
    periodo, ruc = toca["periodo"], exp["empresa"]["ruc"]
    plazo = estado_plazo(periodo, ruc, hoy, exp["buen_contribuyente"], toca.get("limite"))
    if previo := presentada(exp, toca):
        _ya_presentado(previo, periodo, plazo["vence"] if toca["tipo"] == "original" else None)
        _comprobacion(exp, hoy)
        archivos.siguiente(exp, previo)
        st.markdown(f"**Por qué ese periodo:** {ui.md(toca['motivo'])}")
        return
    lineas = [f"{TIPO[toca['tipo']]}. Se declara a los socios que había el {larga(plazo['corte'])}."]
    if toca["tipo"] == "rectificatoria":
        color = ui.AMBAR
        lineas.append(f"El plazo de la declaración original venció el {larga(plazo['vence'])}. Corrige cuanto antes.")
    elif not plazo["abierto"]:
        color = ui.GRIS
        lineas.append(f"Todavía no se puede presentar: el Excel de SUNAT acepta este periodo desde el {larga(plazo['abre'])}.")
        if plazo["vence"]:
            lineas.append(f"Vence el {larga(plazo['vence'])}.")
    elif plazo["vence"] is None:
        color = ui.GRIS
        lineas.append("Para saber el vencimiento falta el RUC.")
    elif plazo["dias"] < 0:
        color = ui.ROJO
        n = -plazo["dias"]
        lineas.append(f"Venció el {larga(plazo['vence'])}, hace {n} día{'s' if n != 1 else ''}. Preséntala cuanto antes.")
    else:
        color = ui.VERDE
        lineas.append(f"Vence el {larga(plazo['vence'])}. " + (f"Faltan {plazo['dias']} días." if plazo["dias"] > 1 else "Falta 1 día." if plazo["dias"] else "Es hoy."))
    if toca.get("segura") and toca["segura"] < toca["limite"]:
        lineas.append(f"Fecha segura: {larga(toca['segura'])}, contando los 30 días hábiles desde el cambio.")
    ui.tarjeta(color, f"Periodo {periodo}", lineas)
    st.markdown(f"**Por qué:** {ui.md(toca['motivo'])}")
    for a in toca["avisos"]:
        st.warning(ui.md(a))
    if toca["tipo"] != "actualizacion":
        ui.casilla_suelta("buen_contribuyente", "Es buen contribuyente", "Tiene un vencimiento propio, el último día del cronograma.")
        if exp["buen_desde"]:
            st.caption(f"Lo dice su Ficha RUC, desde el {corta(exp['buen_desde'])}." if exp["buen_contribuyente"] else
                       f":orange[Su Ficha RUC dice que lo es desde el {corta(exp['buen_desde'])}.]")
    if ruc and toca["tipo"] != "actualizacion" and not fechas_vencimiento(periodo)[1] and partes(periodo)[0] >= 2025:
        st.caption("SUNAT aún no publica el cronograma de ese mes en la app; la fecha sale de la regla de los días hábiles 11 a 17.")
    if plazo["abierto"] and plazo["vence"] and plazo["dias"] < 0 and toca["tipo"] != "sustitutoria":
        _vencida(exp, plazo["vence"], toca["tipo"])


def _ya_presentado(envio: dict, periodo: str, vence) -> None:
    fecha = a_fecha(envio.get("fecha"))
    detalle = f"N.° de orden {envio['orden']}" if envio.get("orden") else "Hay un envío registrado"
    if fecha:
        detalle += f", del {larga(fecha)}"
        if vence:
            detalle += f". {'Dentro del plazo' if fecha <= vence else 'Fuera del plazo'}: vencía el {larga(vence)}"
    ui.tarjeta(ui.VERDE, f"Periodo {periodo}: ya se presentó", [detalle + ".", "Si está bien, no tienes que presentar nada más. "
               "Si algo cambió o tenía un error, prepárala de nuevo desde aquí o desde «Archivos»."])


def _vencida(exp: dict, vence, tipo: str) -> None:
    ui.opcion_suelta("notificada", "¿SUNAT ya notificó a la empresa por esta declaración?", {"no": "No", "si": "Sí", "nose": "No sé"}, horizontal=True)
    if tipo == "rectificatoria":
        st.caption("Si corriges por tu cuenta, antes de que SUNAT notifique, la multa se rebaja 100%.")
        return
    m = multa(vence)
    rango = f"va de S/ {m['min']:,.0f} (5 UIT) a S/ {m['max']:,.0f} (50 UIT)" if m["uit"] else f"va de 5 a 50 UIT de {m['anio']}"
    if exp["notificada"] == "si":
        st.warning(f"La multa por no presentar es 0.6% de los ingresos netos y {rango}. Con la notificación ya no corre la rebaja de 100%. "
                   "Revisa la carta y el plazo que da antes de presentar.")
    elif exp["notificada"] == "no":
        st.success(f"Si la presentas por tu cuenta, antes de que SUNAT notifique, la multa se rebaja 100%. Sin la rebaja, {rango}.")
    else:
        st.caption(f"De eso depende la multa: es 0.6% de los ingresos netos y {rango}. Si regularizas antes de que te notifiquen, se rebaja 100%. "
                   "Míralo en el Buzón Electrónico de la empresa.")


# ── Para entender ─────────────────────────────────────────────────────────────
def _explicaciones(exp: dict, toca: dict) -> None:
    with st.expander("Todos los tramos de la primera declaración"):
        filas = []
        for t in tramos():
            filas.append((f"Ingresos de 2024: {t['texto']}", t["periodo"]))
        filas.append(("No presentó declaraciones de 2024", "2026/11"))
        filas.append((f"RUC inscrito o activado del {corta(INICIO_NUEVAS)} al {corta(FIN_NUEVAS)}", "2026/11"))
        texto = "| Caso | Periodo | Vencimientos |\n|---|---|---|\n"
        for caso, p in filas:
            dias, _ = fechas_vencimiento(p)
            texto += f"| {caso} | **{p}** | {corta(dias[0])} al {corta(dias[-1])} |\n"
        texto += "| RUC activo desde el 01/12/2026 | Mes de inscripción | Mes siguiente |\n"
        st.markdown(texto)
        st.caption(f"UIT de 2024: S/ {UIT[2024]:,}. Fuente: {enlace('tramos')}.")
    with st.expander("Palabras que conviene entender"):
        for titulo, clave in (("Beneficiario final", "beneficiario"), ("Periodo", "periodo"), ("Fecha cierta", "fecha_cierta"),
                              ("Tipo de acciones", "tipo_acciones"), ("Formato del beneficiario final", "formato"), ("¿Se presenta cada año?", "anual")):
            st.markdown(f"**{titulo}.** {ui.EXPLICA[clave]}")
        st.caption(f"Fuentes: {enlace('preguntas')} y {enlace('reglamento')}.")
    with st.expander("Cuándo hay que volver a presentar"):
        st.markdown("| Situación | Qué se presenta | Periodo | Plazo |\n|---|---|---|---|\n"
                    "| Cambió un socio, un porcentaje o sus datos | Nueva declaración | Mes en que el socio entregó su formato o, si no, en que se le comunicó | 30 días hábiles desde el día siguiente |\n"
                    "| Cambió el gerente general | Nueva declaración | Mes en que se comunicó | 30 días hábiles desde el cambio |\n"
                    "| Había un error y aún no vence | Sustitutoria | El mismo | Hasta el vencimiento |\n"
                    "| Había un error y ya venció | Rectificatoria | El mismo | Antes de que SUNAT notifique |\n"
                    "| Se declaró en un periodo que no tocaba | Declaración original | El que corresponde | Cuanto antes |")
        st.caption(f"Fuentes: {enlace('forma')}, artículos 9 y 10, y {enlace('reglamento')}, artículos 8 y 9.")
