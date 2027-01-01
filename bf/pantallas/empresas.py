"""Lista de empresas, con su plazo y su estado."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from .. import sesion, ui
from ..almacen import CambioAjeno, leer_respaldo, respaldo
from ..control import aparte
from ..ejemplo import empresa_ejemplo
from ..modelo import falta_su_firma, titulo
from ..reglas import corta, corte
from ..validaciones import ESTADOS, estado
from . import control, documentos

VISTAS = {"actuales": "Por declarar", "control": "Control de anteriores"}


def _plazo(r: dict) -> str:
    if r["clave"] in ("presentado", "nada") or r["dias"] is None:
        return ""
    if r["clave"] == "espera":
        return f"Se puede desde {corta(date.fromordinal(corte(r['periodo']).toordinal() + 1))}"
    if r["tipo"] == "rectificatoria":
        return "Corrección por presentar"
    n = r["dias"]
    return f"Venció hace {-n} día{'s' if n != -1 else ''}" if n < 0 else "Vence hoy" if n == 0 else f"Faltan {n} día{'s' if n != 1 else ''}"


def mostrar() -> None:
    ui.cabeza("Beneficiario final", "Declaración FV 3800 de SUNAT: de los documentos al archivo listo para subir")
    vista = st.session_state.setdefault("vista", "actuales")
    elegida = st.segmented_control("Vista", list(VISTAS), format_func=VISTAS.get, default=vista, label_visibility="collapsed", key=f"vista.{vista}", required=True)
    if elegida and elegida != vista:
        st.session_state.vista = elegida
        st.session_state.pop("resultado", None)
        st.rerun()
    hoy, todas = sesion.hoy(), sesion.otros()
    if vista == "control":
        control.mostrar(todas, hoy)
        return
    filas = [f for f in todas if not aparte(f["datos"])]  # las que solo se revisan no se mezclan con las que hay que declarar
    estados = {f["id"]: estado(f["datos"], hoy) for f in filas}

    a, b = st.columns([1, 2.2], gap="large", vertical_alignment="center")
    with a:
        if st.button("Nueva empresa", type="primary", icon=":material/add:", width="stretch"):
            sesion.empezar()
            st.rerun()
        st.caption("Empieza en blanco, con documentos o a mano.")
    with b:
        documentos.subir(False, "O arrastra documentos de una o varias empresas, sueltos o en ZIP")
    documentos.mostrar_resultado()

    if not filas:
        _bienvenida()
        _respaldo(todas)
        return

    por_firmar = {f["id"]: len(falta_su_firma(f["datos"])) if estados[f["id"]]["clave"] == "presentado" else 0 for f in filas}
    vencidas = sum(r["clave"] in ("falta", "alertas", "listo") and r["dias"] is not None and r["dias"] < 0 and r["tipo"] != "rectificatoria" for r in estados.values())
    cifras = (("Empresas", len(filas)), ("Vencidas sin presentar", vencidas),
              ("Listas para generar", sum(r["clave"] in ("listo", "alertas") for r in estados.values())),
              ("Presentadas", sum(r["clave"] == "presentado" for r in estados.values())), ("Formatos por recibir", sum(por_firmar.values())))
    with st.container(key="cifras"):
        for col, (rotulo, valor) in zip(st.columns(len(cifras)), cifras):
            col.metric(rotulo, valor, border=True)

    buscar, filtro = st.columns([1, 2.2], vertical_alignment="bottom")
    texto = buscar.text_input("Buscar", placeholder="Nombre o RUC", key="buscar").strip().lower()
    cuantos = {c: sum(r["clave"] == c for r in estados.values()) for c in ESTADOS}
    cuantos["firma"] = sum(bool(n) for n in por_firmar.values())  # siguen presentadas: es solo seguimiento
    rotulos = {**ESTADOS, "firma": "Falta un formato firmado"}
    elegidos = filtro.pills("Estado", [c for c in rotulos if cuantos[c]], format_func=lambda c: f"{rotulos[c]} ({cuantos[c]})", selection_mode="multi", key="filtro")
    prioridad = {"falta": 0, "alertas": 0, "listo": 0, "espera": 1, "presentado": 2, "nada": 3}
    visibles = [f for f in filas if (not texto or texto in titulo(f["datos"]).lower() or texto in f["datos"]["empresa"]["ruc"])
                and (not elegidos or estados[f["id"]]["clave"] in elegidos or "firma" in elegidos and por_firmar[f["id"]])]
    visibles.sort(key=lambda f: (prioridad[estados[f["id"]]["clave"]], not por_firmar[f["id"]], estados[f["id"]]["vence"] or date.max, titulo(f["datos"]).lower()))
    if not visibles:
        otras = [f for f in todas if aparte(f["datos"]) and texto and (texto in titulo(f["datos"]).lower() or texto in f["datos"]["empresa"]["ruc"])]
        st.write("Está en «Control de anteriores»." if otras else "Ninguna empresa coincide con la búsqueda.")
        return
    con_autor = {"Último cambio": lambda f: f["actualizado_por"]} if sesion.hay_base() else {}
    tabla = pd.DataFrame([{
        "Empresa": titulo(f["datos"]), "RUC": f["datos"]["empresa"]["ruc"], "Periodo": estados[f["id"]]["periodo"],
        "Vence": corta(estados[f["id"]]["vence"]), "Plazo": _plazo(estados[f["id"]]),
        "Estado": ESTADOS[estados[f["id"]]["clave"]] + (f" ({estados[f['id']]['faltan']})" if estados[f["id"]]["clave"] == "falta" else ""),
        **({"Formatos": f"Falta{'n' if por_firmar[f['id']] != 1 else ''} {por_firmar[f['id']]}" if por_firmar[f["id"]] else ""} if any(por_firmar.values()) else {}),
        **{k: v(f) for k, v in con_autor.items()}} for f in visibles])
    evento = st.dataframe(tabla, hide_index=True, on_select="rerun", selection_mode="single-row", key=f"tabla.{st.session_state.get('vuelta', 0)}",
                          column_config={"Empresa": st.column_config.TextColumn(width="medium")})
    st.caption("Marca una fila para abrir la empresa.")
    if evento.selection.rows:
        elegida = visibles[evento.selection.rows[0]]["id"]
        sesion.abrir_id(elegida, sesion.PASOS[1] if estados[elegida]["periodo"] else sesion.PASOS[0])
        st.rerun()
    _respaldo(todas)


def _bienvenida() -> None:
    st.subheader("Cómo funciona")
    pasos = (("Sube los documentos", "Ficha RUC, DNI, copia literal, declaración anual, reporte tributario. Sueltos o en ZIP."),
             ("Mira qué te toca", "La app calcula el periodo y el vencimiento, y te explica por qué."),
             ("Revisa los datos", "Cada dato dice de qué documento salió. Puedes corregir o escribir todo a mano."),
             ("Descarga y sube", "Excel oficial lleno, formatos para firmar y los pasos para subir a SOL."))
    for i, (col, (nombre, detalle)) in enumerate(zip(st.columns(4), pasos), 1):
        with col.container(border=True, height="stretch"):
            st.markdown(f"**{i}. {nombre}**")
            st.caption(detalle)
    if st.button("Probar con una empresa inventada", icon=":material/school:", help="Datos de mentira para recorrer la app. No se guarda."):
        sesion.abrir(empresa_ejemplo(), sesion.PASOS[1])
        st.rerun()


def _respaldo(filas: list[dict]) -> None:
    with st.expander("Respaldo"):
        st.caption("Un archivo con todas las empresas, para guardarlo o pasarlo a otra instalación. Tiene datos personales: cuídalo.")
        a, b = st.columns(2)
        if filas:
            a.download_button("Descargar respaldo", respaldo([f["datos"] for f in filas]), f"Respaldo beneficiario final {sesion.hoy().isoformat()}.json",
                              "application/json", icon=":material/download:")
        archivo = b.file_uploader("Recuperar un respaldo", type="json", key=f"resp.{st.session_state.get('n_carga', 0)}")
        if archivo and b.button("Recuperar", icon=":material/restore:"):
            try:
                lista = leer_respaldo(archivo.getvalue())
            except ValueError as e:
                b.error(str(e))
                return
            guardadas, omitidas = 0, 0
            for e in lista:
                e["version"] = 0
                try:
                    if sesion.almacen().uno(e["id"]):
                        raise CambioAjeno
                    sesion.almacen().guardar(e, sesion.autor(), "Recuperó de un respaldo")
                    guardadas += 1
                except CambioAjeno:
                    omitidas += 1
            st.session_state.n_carga = st.session_state.get("n_carga", 0) + 1
            st.toast(f"Empresas recuperadas: {guardadas}." + (f" Ya existían y no se tocaron: {omitidas}." if omitidas else ""))
            sesion.refrescar()
            st.rerun()
