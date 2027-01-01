"""Control de anteriores: lo que ya se declaró, revisado sin mezclarlo con lo que hay que declarar ahora."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from .. import sesion, ui
from ..control import RESULTADOS, empresa_nueva, en_control, leer_lista, revisar
from ..modelo import titulo
from ..parametros import enlace
from ..reglas import corta
from . import documentos


def mostrar(todas: list[dict], hoy: date) -> None:
    a, b = st.columns([1.15, 1], gap="large")
    with a:
        documentos.subir(False, "Arrastra constancias y declaraciones anuales de una o varias empresas, sueltas o en ZIP", control=True)
    with b:
        st.markdown("**¿Declaró, en el periodo que le tocaba y a tiempo?**  \nCon la constancia y las anuales de 2021 y 2022 la app lo comprueba. "
                    f"SUNAT da por no presentada la que se hizo en otro periodo ({enlace('emprender')}).")
        _pegar_lista({f["datos"]["empresa"]["ruc"] for f in todas})
    if aviso := st.session_state.pop("aviso_lista", ""):
        st.success(ui.md(aviso), icon=":material/check_circle:")
    documentos.mostrar_resultado()
    filas = [f for f in todas if en_control(f["datos"])]
    if not filas:
        st.info("Aquí saldrán las empresas que declararon antes o fuera de esta app.", icon=":material/fact_check:")
        return
    revision = {f["id"]: revisar(f["datos"], hoy) for f in filas}
    cuantos = {c: sum(r["clave"] == c for r in revision.values()) for c in RESULTADOS}
    buscar, filtro = st.columns([1, 2.2], vertical_alignment="bottom")
    texto = buscar.text_input("Buscar", placeholder="Nombre o RUC", key="buscar.control").strip().lower()
    elegidos = filtro.pills("Resultado", [c for c in RESULTADOS if cuantos[c]], format_func=lambda c: f"{RESULTADOS[c]} ({cuantos[c]})", selection_mode="multi",
                            key="filtro.control")
    orden = list(RESULTADOS)
    visibles = [f for f in filas if (not texto or texto in titulo(f["datos"]).lower() or texto in f["datos"]["empresa"]["ruc"])
                and (not elegidos or revision[f["id"]]["clave"] in elegidos)]
    visibles.sort(key=lambda f: (orden.index(revision[f["id"]]["clave"]), titulo(f["datos"]).lower()))
    if not visibles:
        st.write("Ninguna empresa coincide con la búsqueda.")
        return
    evento = st.dataframe(pd.DataFrame([_fila(f["datos"], revision[f["id"]]) for f in visibles]), hide_index=True, on_select="rerun", selection_mode="single-row",
                          key=f"tabla.control.{st.session_state.get('vuelta', 0)}", column_config={"Empresa": st.column_config.TextColumn(width=175), "Vencía": st.column_config.TextColumn(width=95)})
    st.caption("Marca una fila para ver el detalle. La tabla se puede descargar desde su esquina superior derecha.")
    if evento.selection.rows:
        elegida = visibles[evento.selection.rows[0]]["id"]
        sesion.abrir_id(elegida, sesion.PASOS[0] if revision[elegida]["clave"] == "sin" else sesion.PASOS[1])
        st.rerun()


def _fila(exp: dict, r: dict) -> dict:
    falta = r["falta"] or (f"Le tocaba {r['toca']}" if r["clave"] == "mal" and r["toca"] else "") or (exp["control_nota"] if r["clave"] == "revisada" else "")
    return {"Empresa": titulo(exp), "RUC": exp["empresa"]["ruc"], "Resultado": RESULTADOS[r["clave"]], "Qué falta o detalle": falta, "Periodo": r["envio"].get("periodo", ""),
            "Presentada": corta(r["envio"].get("fecha")), "Vencía": corta(r["vence"]), "N.° de orden": r["envio"].get("orden", "")}


def _pegar_lista(conocidos: set[str]) -> None:
    n = st.session_state.get("n_lista", 0)
    with st.popover("Pegar la lista de clientes", icon=":material/playlist_add:", key=f"pegar.lista.{n}"):  # otra clave: se cierra al terminar
        st.caption("Una empresa por línea, con su RUC y su nombre. Sirve para ver de quién falta la constancia.")
        texto = st.text_area("Lista", key=f"lista.{n}", height=160, label_visibility="collapsed", placeholder="20123456789 EJEMPLO S.A.C.")
        if not st.button("Agregar al control", type="primary", key="agregar.lista") or not texto.strip():
            return
        empresas, malas = leer_lista(texto)
        nuevas = [(ruc, nombre) for ruc, nombre in empresas if ruc not in conocidos]
        with st.spinner("Guardando…"):
            for ruc, nombre in nuevas:
                sesion.almacen().guardar(empresa_nueva(ruc, nombre), sesion.autor(), "La agregó al control de anteriores")
        partes = [f"Empresas agregadas: {len(nuevas)}."]
        if len(empresas) > len(nuevas):
            partes.append(f"Ya estaban en la app: {len(empresas) - len(nuevas)}.")
        if malas:
            partes.append(f"Sin un RUC válido: {'; '.join(m[:60] for m in malas[:5])}{'…' if len(malas) > 5 else ''}")
        st.session_state.aviso_lista, st.session_state.n_lista = " ".join(partes), n + 1
        st.rerun()
