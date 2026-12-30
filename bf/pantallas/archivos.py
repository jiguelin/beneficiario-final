"""Generar el paquete, subirlo a SOL y guardar la constancia."""
from __future__ import annotations

import io
import zipfile

import streamlit as st

from .. import impresos, paquete, sesion, ui
from ..modelo import analizar, anotar_envio, cambios, datos_socio, es_simplificado, foto, titulo
from ..reglas import corta, que_me_toca
from ..validaciones import alertas_sin_revisar, bloqueos, clave_hallazgo, en_palabras, presentada

MIME_ZIP, MIME_XLSM = "application/zip", "application/vnd.ms-excel.sheet.macroEnabled.12"


def mostrar() -> None:
    exp, hoy = sesion.exp(), sesion.hoy()
    toca = que_me_toca(exp, hoy)
    if toca["nada"]:
        ui.tarjeta(ui.VERDE, "No tiene que presentar nada", [toca["motivo"]])
        return
    if toca["periodo"] and (enviado := presentada(exp, toca)):
        ui.tarjeta(ui.VERDE, "Presentado", [f"Periodo {enviado['periodo']}, N.° de orden {enviado.get('orden') or 'sin dato'}"
                                            f"{', el ' + corta(enviado['fecha']) if enviado.get('fecha') else ''}."])
        _siguiente(exp, enviado)
        if not st.toggle("Ver los archivos de esta declaración"):
            return
    _formatos(exp)
    _generar(exp, toca, hoy)
    if toca["periodo"]:
        _subir(exp, toca)
        _constancia(exp, toca)


# ── 1. Formatos para firmar ───────────────────────────────────────────────────
def _formatos(exp: dict) -> None:
    st.subheader("1. Formatos para firmar")
    declara = [a["socio"] for a in analizar(exp) if a["califica"]]
    if not declara:
        st.write("Cuando haya socios con su porcentaje, aquí salen los formatos para que los firmen.")
        return
    st.write("Cada beneficiario firma el suyo ante notario y lo entrega a la empresa. Esa fecha va en la declaración. Lo que falte sale en blanco para llenarlo a mano.")
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        for s in declara:
            z.writestr(f"Formato - {paquete.nombre_seguro(datos_socio(exp, s)['nombres'].title() or 'Socio')}.pdf", impresos.formato_bf(exp, s))
    st.download_button(f"Descargar {len(declara)} formato{'s' if len(declara) != 1 else ''}", salida.getvalue(),
                       f"Formatos - {paquete.nombre_seguro(titulo(exp))}.zip", MIME_ZIP, icon=":material/download:")


# ── 2. Paquete ────────────────────────────────────────────────────────────────
def _generar(exp: dict, toca: dict, hoy) -> None:
    st.subheader("2. Archivos para SUNAT")
    faltan = bloqueos(exp, hoy)
    if faltan:
        with st.container(border=True):
            st.markdown("**Todavía no se puede generar. Falta resolver esto:**")
            st.markdown("\n".join(f"- {ui.md(f)}" for f in faltan))
            if st.button("Ir a Revisión", icon=":material/arrow_back:"):
                st.session_state.paso = sesion.PASOS[2]
                st.rerun()
        return
    simple = es_simplificado(exp)
    lista = cambios(exp["declarado_antes"], foto(exp))
    if lista and toca["tipo"] != "original":
        with st.expander(f"Qué cambia respecto a la declaración anterior ({len(lista)})", expanded=True):
            st.markdown("\n".join(f"- {ui.md(c)}" for c in lista))
    alertas = alertas_sin_revisar(exp, hoy)
    if alertas:
        with st.container(border=True):
            st.markdown(f"**Hay {len(alertas)} alerta{'s' if len(alertas) != 1 else ''} sin revisar:**")
            st.markdown("\n".join(f"- {ui.md(x)}" for x in en_palabras(exp, alertas)))
            if st.button("Ya las revisé y los datos están bien", icon=":material/check:"):
                exp["revisados"] += [clave_hallazgo(h) for h in alertas]
                sesion.cambio(f"Revisó {len(alertas)} alerta(s) antes de generar")
                sesion.refrescar()
                st.rerun()
        return
    listo = st.session_state.get("paquete")
    if not listo:
        if simple:
            st.write("Hay un solo beneficiario, residente y con propiedad directa. Se declara en la web con el formulario simplificado, sin Excel.")
        if st.button("Preparar los archivos", type="primary", icon=":material/folder_zip:"):
            with st.spinner("Llenando el Excel de SUNAT y comprobando celda por celda…" if not simple else "Preparando la guía…"):
                st.session_state.paquete = paquete.armar(exp, sesion.autor(), hoy)
            st.rerun()
        return
    a, b = st.columns(2)
    a.download_button("Descargar el paquete completo", listo["zip"], listo["nombre"], MIME_ZIP, type="primary", icon=":material/download:", width="stretch")
    if listo["excel"]:
        b.download_button("Solo el Excel lleno", listo["excel"], "FV3800UtilitarioExcel.xlsm", MIME_XLSM, icon=":material/table_view:", width="stretch",
                          help="Para reemplazar el Excel en una carpeta del utilitario que ya tienes.")
        st.caption("El Excel se volvió a abrir después de llenarlo y todas las celdas coinciden con los datos.")
        with st.expander("Cómo generar los archivos CT y GE en Excel", expanded=True):
            st.markdown("\n".join(f"{i}. {ui.md(p)}" for i, p in enumerate(paquete.PASOS_EXCEL, 1)))
            st.caption("SUNAT cifra esos dos archivos con su propio programa, por eso este paso se hace en su Excel, en una PC con Windows.")
    else:
        with st.expander("Datos para copiar en el formulario simplificado", expanded=True):
            for bloque, datos in paquete.guia_simplificada(exp):
                st.markdown(f"**{bloque}**")
                st.markdown("| Dato | Valor |\n|---|---|\n" + "\n".join(f"| {k} | {ui.md(v)} |" for k, v in datos))


# ── 3. Subir a SOL ────────────────────────────────────────────────────────────
def _subir(exp: dict, toca: dict) -> None:
    st.subheader("3. Subir a SUNAT")
    st.markdown("\n".join(f"{i}. {ui.md(p)}" for i, p in enumerate(paquete.pasos_sol(exp, toca["periodo"]), 1)))
    if es_simplificado(exp):
        return
    with st.expander("Comprobar los archivos CT y GE antes de subirlos"):
        st.caption("Mira que sean de esta empresa, de este periodo y de la misma generación. No se guardan.")
        archivos = st.file_uploader("Los dos ZIP que generó el Excel", type="zip", accept_multiple_files=True, key=f"ctge.{exp['id']}")
        if archivos:
            for r in paquete.revisar_archivos(exp, toca["periodo"], [(a.name, a.size) for a in archivos]):
                (st.success if r["bien"] else st.error)(ui.md(r["texto"]))


# ── 4. Constancia ─────────────────────────────────────────────────────────────
def _constancia(exp: dict, toca: dict) -> None:
    st.subheader("4. Guardar la constancia")
    st.write("Con el número de orden la empresa queda como presentada, y la app parte de aquí si después hay un cambio.")
    with st.form(f"constancia.{exp['id']}", border=True):
        a, b = st.columns(2)
        orden = a.text_input("Número de orden", max_chars=12)
        fecha = b.date_input("Fecha de presentación", value=sesion.hoy(), format="DD/MM/YYYY", max_value=sesion.hoy())
        if st.form_submit_button("Marcar como presentada", icon=":material/task_alt:"):
            if not orden.strip().isdigit():
                st.error("El número de orden lleva solo números. Está en la constancia.")
            elif bloqueos(exp, sesion.hoy()):
                st.error("Faltan datos en «Revisión». Complétalos para guardar lo que se declaró.")
            else:
                registrar(exp, toca, orden.strip(), fecha)
                st.rerun()
    st.caption("También puedes subir la constancia o la captura del resumen en «Documentos».")


def registrar(exp: dict, toca: dict, orden: str, fecha) -> None:
    envio = {"orden": orden, "periodo": toca["periodo"], "fecha": fecha.isoformat(), "tipo": toca["tipo"], "archivos": [],
             "simplificado": es_simplificado(exp), "hecho_aqui": True, "foto": foto(exp)}
    anotar_envio(exp, envio)
    sesion.cambio(f"Registró la presentación {orden}, periodo {toca['periodo']}")


def _siguiente(exp: dict, ultimo: dict) -> None:
    """Desde una declaración presentada: empezar una actualización o una corrección."""
    a, b = st.columns(2)
    if a.button("Hubo un cambio: preparar una nueva", icon=":material/update:", width="stretch"):
        _empezar(exp, "cambio", ultimo)
    if b.button("Había un error: corregirla", icon=":material/edit:", width="stretch"):
        _empezar(exp, "error", ultimo)


def _empezar(exp: dict, situacion: str, ultimo: dict) -> None:
    exp["declarado_antes"] = {**(ultimo.get("foto") or foto(exp)), "periodo": ultimo["periodo"], "doc": f"envío {ultimo.get('orden', '')}"}
    exp.update(situacion=situacion, base_orden=ultimo.get("orden", ""), periodo_manual="", motivo_manual="", fecha_cambio="", fecha_comunicacion="", notificada="", revisados=[])
    exp["periodo_anterior"], exp["orden_anterior"] = (ultimo["periodo"], ultimo.get("orden", "")) if situacion == "error" else ("", "")
    sesion.cambio("Empezó una " + ("actualización" if situacion == "cambio" else "corrección"))
    sesion.refrescar()
    st.session_state.paso = sesion.PASOS[1]
    st.rerun()
