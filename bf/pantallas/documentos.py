"""Subir y leer documentos."""
from __future__ import annotations

import streamlit as st

from .. import carga, ia, sesion, ui
from ..control import aparte
from ..lectores import NOMBRES_TIPO
from ..modelo import (anotar_dueno_suelto, anotar_pareja, anotar_socio_suelto, cambiar_representante, descartar_suelta, describir_datos, grupos_de_pareja,
                      nombre_corto, nombre_de, nuevo, pareja_probable, plano_doc, posibles_parejas, resolver_datos, solo_de_pareja, titulo)
from ..validaciones import pendientes
from . import pedir

TIPOS_ARCHIVO = ["pdf", "zip", "jpg", "jpeg", "png", "webp", "heic", "heif", "xlsm", "xlsx", "ods", "csv", "txt"]


def hay_claude() -> bool:
    return bool(sesion.secreto("ANTHROPIC_API_KEY"))


@st.cache_resource(show_spinner=False)
def _cliente(clave: str):
    import anthropic
    return anthropic.Anthropic(api_key=clave, timeout=240.0, max_retries=2)


def _leer_ia(grupo: list[dict]) -> list[dict]:
    return ia.leer(grupo, _cliente(sesion.secreto("ANTHROPIC_API_KEY")), sesion.secreto("ANTHROPIC_MODEL") or ia.MODELO)


def _completar_escaneos(docs: list[dict], linea) -> list[dict]:
    if not carga.escaneos(docs):
        return docs
    if not hay_claude():
        aviso = "Falta configurar la clave de Claude para leer escaneos, fotos y mensajes; escribe los datos a mano."
        return [carga.sin_leer(d, aviso) if d["lectura"]["tipo"] == "escaneo" else d for d in docs]
    return carga.con_claude(docs, _leer_ia, ia.grupos, lambda n: linea.write(ui.md(f"Claude está leyendo {n}…")))


def _anotar(resumen: dict, destino: dict, docs: list[dict], linea, es_abierto: bool, nueva: bool) -> None:
    """Mezcla los documentos en su empresa, la guarda y suma al resumen."""
    anotados = carga.aplicar(destino, _completar_escaneos(docs, linea))
    accion = f"Subió {len(anotados)} documento{'s' if len(anotados) != 1 else ''}"
    if es_abierto:
        sesion.cambio(accion if anotados else "")
        sesion.refrescar()
    elif anotados:
        sesion.almacen().guardar(destino, sesion.autor(), accion)
    previo = next((e for e in resumen["empresas"] if e["id"] == destino["id"]), None)
    if previo:
        previo["anotados"] += anotados
    else:
        previo = {"id": destino["id"], "nombre": titulo(destino), "abierta": es_abierto, "nueva": nueva, "anotados": anotados,
                  "repetidos": 0 if anotados else len(docs)}
        resumen["empresas"].append(previo)
    previo.update(confirmar=0 if aparte(destino) else len(pendientes(destino)), conflictos=len(destino["conflictos"]))


def procesar(subidos: list[tuple[str, bytes]], dentro: bool, control: bool = False) -> None:
    """Lee los archivos, los reparte por empresa y deja un resumen en la sesión. control: las empresas nuevas van al control de anteriores."""
    abierto = sesion.exp() if dentro else None
    resumen = {"empresas": [], "sueltos": [], "sin_uso": 0, "error": ""}
    with st.status("Leyendo documentos…", expanded=True) as estado:
        barra, linea = st.progress(0.0), st.empty()
        try:
            leidos = carga.leer_archivos(subidos, lambda i, n, nombre: (barra.progress(i / n), linea.write(ui.md(nombre))))
        except ValueError as e:
            estado.update(label=str(e), state="error")
            resumen["error"] = str(e)
            st.session_state.resultado = resumen
            return
        barra.progress(1.0)
        resumen["sin_uso"] = sum(x["lectura"]["tipo"] in carga.SIN_DATOS for x in leidos)
        utiles = [x for x in leidos if x["lectura"]["tipo"] not in carga.SIN_DATOS]
        ruc_abierto = abierto["empresa"]["ruc"] if abierto else ""
        socias = {plano_doc(s["num_doc"]) for s in abierto["socios"] if s["es_empresa"] and s["num_doc"]} if ruc_abierto else set()
        rucs = {carga.ruc_de(x) for x in utiles} - {""} - socias
        if abierto and not ruc_abierto and len(rucs) == 1:
            ruc_abierto = next(iter(rucs))
        grupos = carga.repartir(utiles, ruc_abierto, bool(abierto) and (bool(ruc_abierto) or not rucs), socias)
        guardados = {f["datos"]["empresa"]["ruc"]: f["id"] for f in sesion.otros()} if len(grupos) > 1 or not abierto else {}
        tocados: dict[str, dict] = {}
        for ruc, docs in grupos.items():
            if not ruc and not (abierto and (not rucs or not ruc_abierto)):
                resumen["sueltos"] += docs
                continue
            es_abierto = bool(abierto) and ruc == ruc_abierto
            existe = guardados.get(ruc)
            destino = abierto if es_abierto else (sesion.almacen().uno(existe) if existe else nuevo())
            if control and not existe:
                destino["control"] = True
            _anotar(resumen, destino, docs, linea, es_abierto, nueva=not es_abierto and not existe)
            tocados[destino["id"]] = destino
        if resumen["sueltos"] and hay_claude():  # un escaneo suelto puede decir de qué empresa es
            leidos_ia = _completar_escaneos(resumen["sueltos"], linea)
            todas = {**{f["id"]: f["datos"] for f in sesion.otros()}, **tocados}
            asignados, resumen["sueltos"] = carga.reclamar(leidos_ia, list(todas.values()))
            for eid, docs in asignados.items():
                _anotar(resumen, todas[eid], docs, linea, bool(abierto) and eid == abierto["id"], nueva=False)
        estado.update(label="Lectura terminada", state="complete", expanded=False)
    st.session_state.resultado = resumen


def subir(dentro: bool, rotulo: str, control: bool = False) -> None:
    """Zona de carga. Procesa al soltar los archivos y luego se vacía."""
    n = st.session_state.get("n_carga", 0)
    with st.container(key="subir"):
        subidos = st.file_uploader(rotulo, type=TIPOS_ARCHIVO, accept_multiple_files=True, key=f"carga.{dentro}.{control}.{n}")
    if subidos:
        procesar([(a.name, a.getvalue()) for a in subidos], dentro, control)
        st.session_state.n_carga = n + 1
        if dentro:
            sesion.guardar()
        st.rerun()


def mostrar_resultado() -> None:
    r = st.session_state.get("resultado")
    if not r:
        return
    with st.container(border=True):
        if r["error"]:
            st.error(r["error"])
        for i, e in enumerate(r["empresas"]):
            partes = []
            leidos = sum(bool(d["tomado"]) for d in e["anotados"])
            for cuantos, uno, varios in ((leidos, "1 documento leído", "{} documentos leídos"), (len(e["anotados"]) - leidos, "1 sin leer", "{} sin leer"),
                                         (e["repetidos"], "1 ya estaba", "{} ya estaban"), (e["conflictos"], "1 dato que no coincide", "{} datos que no coinciden"),
                                         (e["confirmar"], "1 dato por confirmar", "{} datos por confirmar")):
                if cuantos:
                    partes.append(uno if cuantos == 1 else varios.format(cuantos))
            a, b = st.columns([5, 1], vertical_alignment="center")
            a.markdown(f"**{ui.md(e['nombre'])}**{' (nueva)' if e['nueva'] else ''}: {', '.join(partes) or 'sin documentos nuevos'}.")
            if not e["abierta"] and b.button("Abrir", key=f"abrir.res.{i}", width="stretch"):
                st.session_state.pop("resultado")
                sesion.abrir_id(e["id"], sesion.PASOS[1] if st.session_state.get("vista") == "control" else sesion.PASOS[0])
                st.rerun()
        if r["sin_uso"]:
            st.caption(f"{r['sin_uso']} archivo(s) no hacen falta para esta declaración y no se usaron.")
        _sueltos(r)
        if st.button("Entendido", key="cerrar.res"):
            st.session_state.pop("resultado")
            st.rerun()


def _sueltos(r: dict) -> None:
    """Archivos de un ZIP que no dicen de qué empresa son."""
    if not r["sueltos"]:
        return
    st.markdown("**No se sabe de qué empresa son estos archivos:**")
    empresas = {f["id"]: titulo(f["datos"]) for f in sesion.otros()}
    carpetas: dict[str, list[dict]] = {}
    for d in r["sueltos"]:
        carpetas.setdefault(d["carpeta"], []).append(d)
    for i, (carpeta, docs) in enumerate(carpetas.items()):
        nombres = ", ".join(d["nombre"] for d in docs[:4]) + ("…" if len(docs) > 4 else "")
        motivos = " ".join(a for d in docs for a in d["lectura"].get("avisos", []))
        a, b, c = st.columns([4, 2.4, 1], vertical_alignment="bottom")
        a.markdown(ui.md(f"{carga.carpeta_visible(carpeta) or 'Sueltos'}: {nombres}"))
        if motivos:
            a.caption(ui.md(motivos))
        if all(d["lectura"]["tipo"] == "excel_3800" and not d["lectura"].get("empresa") for d in docs) or not empresas:
            continue
        elegida = b.selectbox("Empresa", list(empresas), format_func=empresas.get, index=None, placeholder="Elige la empresa", key=f"suelto.{i}")
        if c.button("Asignar", key=f"asignar.{i}", disabled=not elegida, width="stretch"):
            with st.spinner("Leyendo…"):
                _anotar(r, sesion.almacen().uno(elegida), docs, st.empty(), False, nueva=False)
            r["sueltos"] = [d for d in r["sueltos"] if d["carpeta"] != carpeta]
            st.rerun()


# ── Pantalla ──────────────────────────────────────────────────────────────────
def mostrar() -> None:
    exp = sesion.exp()
    subir(True, "Arrastra aquí los documentos de esta empresa, sueltos o en ZIP")
    _pegar()
    mostrar_resultado()
    if not hay_claude():
        st.info("Los PDF de SUNAT se leen sin costo. Para leer DNI, copias literales y otros escaneos falta configurar la clave de Claude.", icon=":material/info:")

    izquierda, derecha = st.columns([1.55, 1], gap="large")
    with derecha:
        st.subheader("Qué conviene subir")
        for d in carga.que_falta(exp):
            st.markdown(f":{'green' if d['listo'] else 'gray'}[:material/{'check_circle' if d['listo'] else 'radio_button_unchecked'}:] **{d['nombre']}**  \n{d['para']}")
        st.caption("Ninguno es obligatorio: todo dato también se puede escribir a mano en «Revisión».")
    with izquierda:
        if aviso := st.session_state.pop("aviso_pareja", ""):
            st.success(ui.md(aviso), icon=":material/check_circle:")
        _quienes_son(exp)
        _de_quien_son(exp)
        if not aparte(exp):
            pedir.seccion(exp)
        st.subheader("Documentos leídos")
        _lista(exp)


def _quienes_son(exp: dict) -> None:
    """Un DNI que no es de un socio ni del gerente: casi siempre es de la pareja de un socio."""
    for i, p in enumerate(exp["personas_sueltas"]):
        quien = (p.get("nombres") or "").title() or p.get("num_doc")
        probable = pareja_probable(exp, p)
        k = f"suelta.{exp['id']}.{st.session_state.vuelta}.{i}"
        with st.container(border=True):
            st.markdown(f":orange[:material/help:] **¿Quién es {ui.md(quien)}?**")
            st.write("No figura como socio ni como gerente.")
            if probable:
                socio, pista = probable
                st.write(ui.md(f"Parece ser la pareja de {nombre_corto(exp, socio)}: {pista}."))
                if st.button(ui.md(f"Sí, es la pareja de {nombre_corto(exp, socio)}"), key=f"{k}.si", type="primary", icon=":material/check:"):
                    _es_pareja(exp, i, quien, socio["id"])
            opciones = {f"pareja.{s['id']}": f"Es la pareja de {nombre_corto(exp, s)}" for s in posibles_parejas(exp, p)}
            opciones |= {f"dueno.{s['id']}": f"Es dueño(a) de {nombre_corto(exp, s)}, la empresa socia" for s in exp["socios"] if s["es_empresa"]}
            opciones |= {"socio": "Es otro socio, con acciones", "gerente": "Es el nuevo gerente", "nadie": "No va en esta declaración"}
            a, b = st.columns([2.2, 1], vertical_alignment="bottom")
            elegido = a.selectbox("Si no lo es, elige qué es en la empresa" if probable else "Elige qué es en la empresa", list(opciones), index=None, key=f"{k}.que",
                                  placeholder="Elegir", format_func=opciones.get)
            if b.button("Usar", key=f"{k}.usar", disabled=not elegido, width="stretch"):
                if elegido.startswith("pareja."):
                    _es_pareja(exp, i, quien, elegido.split(".", 1)[1])
                if elegido.startswith("dueno."):
                    anotar_dueno_suelto(exp, i, elegido.split(".", 1)[1])
                elif elegido == "socio":
                    anotar_socio_suelto(exp, i)
                elif elegido == "gerente":
                    exp["personas_sueltas"].pop(i)
                    cambiar_representante(exp, {c: v for c, v in p.items() if c not in ("doc", "via")}, p["doc"], p["via"])
                else:
                    descartar_suelta(exp, i)
                _listo(f"Indicó quién es {quien}")


def _pegar() -> None:
    """Lo que el cliente contestó por WhatsApp o correo, sin tener que guardarlo como archivo."""
    n = st.session_state.get("n_carga", 0)
    with st.popover("Pegar un mensaje del cliente", icon=":material/content_paste:", key=f"pegar.{n}"):  # con otra clave se cierra al terminar
        texto = st.text_area("Mensaje", key=f"pegado.{n}", height=160, max_chars=30_000, label_visibility="collapsed",
                             placeholder="Pega aquí lo que te respondió. Por ejemplo: Nos casamos el 15/08/2012.")
        if st.button("Leer mensaje", key=f"pegado.leer.{n}", type="primary"):
            if texto.strip():
                procesar([("Mensaje del cliente.txt", texto.encode())], True)
                st.session_state.n_carga = n + 1
                sesion.guardar()
                st.rerun()
            st.warning("Primero pega el mensaje.")


def _de_quien_son(exp: dict) -> None:
    """Datos que no dicen de quién son: el reverso de un DNI, o «nuestro matrimonio fue el…» cuando hay más de una pareja posible."""
    for i, d in enumerate(exp["datos_sueltos"]):
        k = f"datos.{exp['id']}.{st.session_state.vuelta}.{i}"
        with st.container(border=True):
            st.markdown(f":orange[:material/help:] **¿De quién es?** {ui.md(describir_datos(d))}")
            st.caption(ui.md(f"Sale de {d['doc']}"))
            if solo_de_pareja(d):
                opciones = {tuple(s["id"] for s in g): " y ".join(nombre_corto(exp, s) for s in g)
                            for g in grupos_de_pareja(exp) or [[s] for s in exp["socios"] if not s["es_empresa"]]}
            else:
                opciones = {("rep",): nombre_de(exp, "rep")} if not any(s["es_rep"] for s in exp["socios"]) else {}
                opciones |= {(s["id"],): nombre_corto(exp, s) for s in exp["socios"] if not s["es_empresa"]}
            opciones[()] = "No va en esta declaración"
            a, b = st.columns([2.2, 1], vertical_alignment="bottom")
            elegido = a.selectbox("El documento no lo dice, o hay más de una posibilidad", list(opciones), index=None, key=f"{k}.que", placeholder="Elegir",
                                  format_func=opciones.get)
            if b.button("Usar", key=f"{k}.usar", disabled=elegido is None, width="stretch"):
                _listo(f"Indicó de quién es: {resolver_datos(exp, i, list(elegido))}")


def _es_pareja(exp: dict, indice: int, quien: str, sid: str) -> None:
    socio = anotar_pareja(exp, indice, sid)
    st.session_state.aviso_pareja = f"Los datos de {quien} quedaron en la ficha de {socio}. Confirma el régimen patrimonial en «Revisión»."
    _listo(f"Anotó a {quien} como pareja de {socio}")


def _listo(accion: str) -> None:
    sesion.cambio(accion)
    sesion.refrescar()
    st.rerun()


def _lista(exp: dict) -> None:
    if not exp["documentos"]:
        st.write("Todavía no hay documentos. Empieza por la Ficha RUC: con ella se llena casi todo lo de la empresa.")
        return
    mensuales = [d for d in exp["documentos"] if d["tipo"] == "fv621"]
    for d in exp["documentos"]:
        if d["tipo"] == "fv621" or d["tipo"] == "archivo_sunat" and not d["avisos"]:
            continue
        with st.container(border=True):
            icono = ":green[:material/check_circle:]" if d["tomado"] else ":orange[:material/warning:]"
            st.markdown(f"{icono} **{NOMBRES_TIPO.get(d['tipo'], 'Documento')}** · {ui.md(d['nombre'].replace('_', ' '))}")
            if d["tomado"]:
                leido = " Leído con Claude: confirma los datos en «Revisión»." if d["via"] == "claude" else ""
                st.caption(f"Se tomó: {ui.md('; '.join(d['tomado']) + '.')}{leido}")
            for a in d["avisos"]:
                st.caption(f":orange[{ui.md(a)}]")
            _errores(d)
    if mensuales:
        utiles = exp["ingresos_2024"]["fv621"]
        with st.container(border=True):
            icono = ":green[:material/check_circle:]" if utiles else ":orange[:material/warning:]"
            st.markdown(f"{icono} **Declaraciones mensuales (FV 621)** · {len(mensuales)} archivo{'s' if len(mensuales) != 1 else ''}")
            st.caption(f"Meses de 2024 leídos: {', '.join(sorted(utiles))}." if utiles else
                       ":orange[Ninguna es de 2024. Para definir el tramo se necesitan los meses de 2024.]")


def _errores(d: dict) -> None:
    """Reporte de errores que da el Excel de SUNAT, en palabras simples."""
    if not d["errores"]:
        return
    st.caption(f"El Excel de SUNAT encontró {len(d['errores'])} error(es):")
    vistos = []
    for e in d["errores"]:
        quien = f"Fila {e['fila']}" if e["fila"] else "Datos generales"
        linea = f"{quien}, {e['campo']}: {e['mensaje']}"
        if linea not in vistos:
            vistos.append(linea)
    st.markdown("\n".join(f"- {ui.md(x)}" for x in vistos[:20]))
