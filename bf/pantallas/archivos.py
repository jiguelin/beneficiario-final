"""Generar el paquete, subirlo a SOL y guardar la constancia."""
from __future__ import annotations

import io
import zipfile

import streamlit as st

from .. import impresos, paquete, sesion, ui
from ..modelo import analizar, anotar_envio, cambios, datos_socio, declarado_en, desde_regimen, es_simplificado, falta_su_firma, foto, nombre_corto, titulo
from ..reglas import a_fecha, corta, que_me_toca
from ..validaciones import alertas_sin_revisar, bloqueos, clave_hallazgo, en_palabras, estado, presentada
from ..version import VERSION
from . import documentos, pedir

MIME_ZIP, MIME_XLSM = "application/zip", "application/vnd.ms-excel.sheet.macroEnabled.12"
MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def mostrar() -> None:
    exp, hoy = sesion.exp(), sesion.hoy()
    toca = que_me_toca(exp, hoy)
    if toca["nada"] and exp["historial"]:
        ultimo = exp["historial"][-1]
        ui.tarjeta(ui.VERDE, "Presentado", [f"Periodo {ultimo.get('periodo') or 'sin dato'}, N.° de orden {ultimo.get('orden') or 'sin dato'}"
                                            f"{', el ' + corta(ultimo['fecha']) if ultimo.get('fecha') else ''}.", "No tienes que presentar nada más, salvo que algo cambie o tenga un error."])
        _por_firmar(exp)
        siguiente(exp, ultimo)
        return
    if toca["nada"]:
        ui.tarjeta(ui.VERDE, "No tiene que presentar nada", [toca["motivo"]])
        return
    if toca["periodo"] and (enviado := presentada(exp, toca)):
        ui.tarjeta(ui.VERDE, "Presentado", [f"Periodo {enviado['periodo']}, N.° de orden {enviado.get('orden') or 'sin dato'}"
                                            f"{', el ' + corta(enviado['fecha']) if enviado.get('fecha') else ''}."])
        _por_firmar(exp)
        siguiente(exp, enviado)
        if not st.toggle("Ver los archivos de esta declaración"):
            return
    _formatos(exp)
    simple = es_simplificado(exp)
    if simple:
        _simplificado(exp, toca, hoy)
    else:
        _generar(exp, toca, hoy)
    if toca["periodo"]:
        if not simple:
            _subir(exp, toca)
        _constancia(exp, toca, 3 if simple else 4)


def _por_firmar(exp: dict) -> None:
    """Declaración presentada con la fecha de la comunicación: seguimiento de los formatos firmados. No cambia que ya esté presentada."""
    documentos.mostrar_resultado()
    if recibidos := [f"{nombre_corto(exp, a['socio'])} ({corta(a['socio']['fecha_formato'])})" for a in analizar(exp)
                     if a["califica"] and a["socio"]["fecha_comunicado"] and a["socio"]["fecha_formato"]]:
        st.markdown(f":green[:material/check_circle:] Formato firmado recibido: {ui.md(', '.join(recibidos))}.")
    if not (faltan := falta_su_firma(exp)):
        return
    with st.container(border=True):
        st.markdown(":orange[:material/draw:] **Falta recibir el formato firmado.** La declaración ya está presentada: esto es solo seguimiento.")
        documentos.subir(True, "Sube el escaneo del formato legalizado, y la app anota la fecha")
        for s in faltan:
            dias = (sesion.hoy() - a_fecha(s["fecha_comunicado"])).days
            ui.fecha(s["id"], "fecha_formato", f"{nombre_corto(exp, s)}, comunicado el {corta(s['fecha_comunicado'])}" + (f", hace {dias} día{'s' if dias != 1 else ''}" if dias > 0 else ""))
        _descargar(exp, faltan, "seguimiento")
        pedir.formatos(exp, faltan)
        st.caption("También puedes escribir la fecha a mano. La app no guarda el archivo: conserva el escaneo y el original en la carpeta de la empresa.")


# ── 1. Formatos para firmar ───────────────────────────────────────────────────
def _formatos(exp: dict) -> None:
    st.subheader("1. Formatos para firmar")
    declara = [a["socio"] for a in analizar(exp) if a["califica"]]
    if not declara:
        st.write("Cuando haya socios con su porcentaje, aquí salen los formatos para que los firmen.")
        return
    simple, sin_firma = es_simplificado(exp), [s for s in declara if not s["fecha_formato"]]
    fecha = "No se sube a SUNAT." if simple else "Esa fecha va en la declaración."
    fuera = " o, si está fuera del Perú, en el consulado peruano," if any(not datos_socio(exp, s)["es_residente"] for s in declara) else ""
    st.write(f"Cada beneficiario firma el suyo ante notario{fuera} y lo entrega a la empresa. {fecha} Lo que falte sale en blanco para llenarlo a mano.")
    if sin_firma and not simple:
        st.info("**¿Todavía no firman?** Puedes declarar antes. Pídeles el formato por escrito y pon esa fecha en «Revisión», en «Se le comunicó por escrito». "
                "En esta descarga viene la carta con su cargo; si lo haces por WhatsApp, guarda la captura con su conformidad. El formato firmado se pide igual y se guarda después.", icon=":material/mail:")
    if sin_fecha := [nombre_corto(exp, s) for s in declara if s["estado_civil"] in ("02", "05") and not desde_regimen(exp, s)]:
        st.caption(ui.md(f"Sin fecha de matrimonio o de unión de hecho: {', '.join(sin_fecha)}. Si te la dieron, súbela en «Documentos» o escríbela en «Revisión». "
                         "Si no, la escriben a mano en «Desde» antes de firmar. Solo va en este formato: SUNAT no la pide en la declaración."))
    _descargar(exp, declara, "paso1")
    if sin_firma and not (falta_su_firma(exp) and estado(exp, sesion.hoy())["clave"] == "presentado"):  # ahí ya sale arriba, en el seguimiento
        pedir.formatos(exp, sin_firma)


def _descargar(exp: dict, declara: list[dict], donde: str) -> None:
    salida, sin_firma = io.BytesIO(), [s for s in declara if not s["fecha_formato"]]
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        for s in declara:
            z.writestr(f"Formato - {paquete.nombre_seguro(datos_socio(exp, s)['nombres'].title() or 'Socio')}.pdf", impresos.formato_bf(exp, s))
        for s in sin_firma:
            z.writestr(f"Comunicación - {paquete.nombre_seguro(datos_socio(exp, s)['nombres'].title() or 'Socio')}.pdf", impresos.comunicacion(exp, s))
    st.download_button(f"Descargar {len(declara)} formato{'s' if len(declara) != 1 else ''}" +
                       (f" y {len(sin_firma)} comunicaci{'ones' if len(sin_firma) != 1 else 'ón'}" if sin_firma else ""), salida.getvalue(),
                       f"Formatos - {paquete.nombre_seguro(titulo(exp))}.zip", MIME_ZIP, icon=":material/download:", key=f"formatos.{donde}")


# ── 2. Paquete ────────────────────────────────────────────────────────────────
def _sin_pendientes(exp: dict, toca: dict, hoy) -> bool:
    """Muestra lo que falta o las alertas sin revisar. True si ya se puede seguir."""
    faltan = bloqueos(exp, hoy)
    if faltan:
        with st.container(border=True):
            st.markdown("**Antes falta resolver esto:**")
            st.markdown("\n".join(f"- {ui.md(f)}" for f in faltan))
            if st.button("Ir a Revisión", icon=":material/arrow_back:"):
                st.session_state.paso = sesion.PASOS[2]
                st.rerun()
        return False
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
        return False
    return True


def _preparado() -> dict | None:
    """El paquete ya armado. El que quedó de una versión anterior de la app no se entrega: se prepara de nuevo."""
    listo = st.session_state.get("paquete")
    return listo if listo and listo.get("version") == VERSION else None


def _simplificado(exp: dict, toca: dict, hoy) -> None:
    """Los datos en el mismo orden del formulario web, cada uno con su botón de copiar."""
    st.subheader("2. Llenar el formulario simplificado")
    if not _sin_pendientes(exp, toca, hoy):
        return
    st.markdown("\n".join(f"{i}. {ui.md(p)}" for i, p in enumerate(paquete.pasos_sol(exp, toca["periodo"]), 1)))
    st.caption("Los campos están en el mismo orden que en SUNAT. Usa el botón de la derecha para copiar cada dato; las listas se eligen allá.")
    for bloque, datos in paquete.guia_simplificada(exp):
        with st.container(border=True, key=f"guia.{bloque.split()[-1]}", gap="small"):
            st.markdown(f"**{bloque}**")
            for etiqueta, valor, es_lista in datos:
                a, b = st.columns([1, 1.9], vertical_alignment="center")
                a.markdown(ui.md(etiqueta))
                if es_lista:
                    b.markdown(f":gray[Elige:] {ui.md(valor)}")
                    if etiqueta == "Régimen Patrimonial" and valor != "Unión de Hecho":
                        b.caption("SUNAT también muestra «Unión de Hecho», pero es para convivientes que no se casaron.")
                else:
                    b.code(valor, language=None, wrap_lines=True)
    listo = _preparado()
    if listo:
        st.download_button("Descargar la guía, el formato y la hoja de sustento", listo["zip"], listo["nombre"], MIME_ZIP, icon=":material/download:")
    elif st.button("Preparar la carpeta para el archivo de la empresa", icon=":material/folder_zip:", help="La guía, el formato para firmar y la hoja de sustento."):
        st.session_state.paquete = paquete.armar(exp, sesion.autor(), hoy)
        st.rerun()


def _generar(exp: dict, toca: dict, hoy) -> None:
    st.subheader("2. Archivos para SUNAT")
    if not _sin_pendientes(exp, toca, hoy):
        return
    listo = _preparado()
    if not listo:
        if st.button("Preparar los archivos", type="primary", icon=":material/folder_zip:"):
            with st.spinner("Llenando el Excel de SUNAT y comprobando celda por celda…"):
                st.session_state.paquete = paquete.armar(exp, sesion.autor(), hoy)
            st.rerun()
        return
    a, b = st.columns(2)
    a.download_button("Descargar el paquete completo", listo["zip"], listo["nombre"], MIME_ZIP, type="primary", icon=":material/download:", width="stretch")
    b.download_button("Solo el Excel lleno", listo["excel"], "FV3800UtilitarioExcel.xlsm", MIME_XLSM, icon=":material/table_view:", width="stretch",
                      help="Para reemplazar el Excel en una carpeta del utilitario que ya tienes.")
    if cadena := listo.get("cadena"):
        st.download_button("Solo el Excel de la cadena de titularidad", cadena, listo["nombre_cadena"], MIME_XLSX, icon=":material/account_tree:",
                           help="Ya viene en el paquete. No tiene macros: se adjunta tal como está.")
    st.caption(f"{'Los dos Excel se volvieron' if cadena else 'El Excel se volvió'} a abrir después de llenar{'los' if cadena else 'lo'} "
               "y todas las celdas coinciden con los datos.")
    with st.expander("Cómo generar los archivos CT y GE en Excel", expanded=True):
        st.markdown("\n".join(f"{i}. {ui.md(p)}" for i, p in enumerate(paquete.PASOS_EXCEL, 1)))
        st.caption("SUNAT cifra esos dos archivos con su propio programa, por eso este paso se hace en su Excel, en una PC con Windows.")


# ── 3. Subir a SOL ────────────────────────────────────────────────────────────
def _subir(exp: dict, toca: dict) -> None:
    st.subheader("3. Subir a SUNAT")
    st.markdown("\n".join(f"{i}. {ui.md(p)}" for i, p in enumerate(paquete.pasos_sol(exp, toca["periodo"]), 1)))
    with st.expander("Comprobar los archivos CT y GE antes de subirlos"):
        st.caption("Mira que sean de esta empresa, de este periodo y de la misma generación. No se guardan.")
        archivos = st.file_uploader("Los dos ZIP que generó el Excel", type="zip", accept_multiple_files=True, key=f"ctge.{exp['id']}")
        if archivos:
            for r in paquete.revisar_archivos(exp, toca["periodo"], [(a.name, a.size) for a in archivos]):
                (st.success if r["bien"] else st.error)(ui.md(r["texto"]))


# ── 4. Constancia ─────────────────────────────────────────────────────────────
def _constancia(exp: dict, toca: dict, numero: int) -> None:
    st.subheader(f"{numero}. Guardar la constancia")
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


def siguiente(exp: dict, ultimo: dict) -> None:
    """Desde una declaración presentada: empezar una actualización o una corrección."""
    a, b = st.columns(2)
    if a.button("Hubo un cambio", icon=":material/update:", width="stretch"):
        _empezar(exp, "cambio", ultimo)
    if b.button("Había un error", icon=":material/edit:", width="stretch"):
        _empezar(exp, "error", ultimo)


def _empezar(exp: dict, situacion: str, ultimo: dict) -> None:
    exp["declarado_antes"] = {**(ultimo.get("foto") or declarado_en(exp, ultimo.get("periodo", "")) or foto(exp)), "periodo": ultimo["periodo"], "doc": f"envío {ultimo.get('orden', '')}"}
    exp.update(situacion=situacion, base_orden=ultimo.get("orden", ""), periodo_manual="", motivo_manual="", fecha_cambio="", fecha_comunicacion="", notificada="", revisados=[])
    exp["periodo_anterior"], exp["orden_anterior"] = (ultimo["periodo"], ultimo.get("orden", "")) if situacion == "error" else ("", "")
    sesion.cambio("Empezó una " + ("actualización" if situacion == "cambio" else "corrección"))
    sesion.refrescar()
    st.session_state.paso = sesion.PASOS[1]
    st.rerun()
