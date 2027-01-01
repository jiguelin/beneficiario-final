"""Beneficiario final (FV 3800 de SUNAT). App de Contadeus en Streamlit."""
import hmac
import os
import time

import streamlit as st

from bf import sesion, ui
from bf.control import aparte
from bf.modelo import al_dia, titulo
from bf.pantallas import archivos, documentos, empresas, revision, toca
from bf.reglas import corta
from bf.version import FECHA, VERSION
from bf.validaciones import ESTADOS, estado, pendientes

st.set_page_config(page_title="Beneficiario final", page_icon=":material/account_balance:", layout="wide")
st.html(ui.ESTILO)


# ── Entrada ───────────────────────────────────────────────────────────────────
@st.cache_resource
def _intentos() -> list[float]:
    return []


def entrar() -> bool:
    if st.session_state.get("adentro"):
        return True
    clave = sesion.secreto("APP_PASSWORD")
    ui.cabeza("Beneficiario final", "Declaración FV 3800 de SUNAT")
    if not clave and os.environ.get("BF_SIN_CLAVE") != "1":
        st.error("Falta poner la clave del equipo. En Streamlit: Settings, Secrets, y agrega APP_PASSWORD. Sin ella la app no abre, porque guarda datos personales.")
        return False
    with st.form("entrada"):
        autor = st.text_input("Tu nombre", help="Queda anotado en cada cambio que hagas.", max_chars=40)
        escrita = st.text_input("Clave del equipo", type="password") if clave else ""
        if st.form_submit_button("Entrar", type="primary"):
            fallos = _intentos()
            fallos[:] = [t for t in fallos if time.time() - t < 300]
            if len(fallos) >= 10:
                st.error("Demasiados intentos. Espera cinco minutos.")
            elif not autor.strip():
                st.error("Escribe tu nombre.")
            elif clave and not hmac.compare_digest(escrita.encode(), clave.encode()):
                fallos.append(time.time())
                st.error("La clave no es correcta.")
            else:
                st.session_state.update(adentro=True, autor=autor.strip())
                st.rerun()
    return False


if not entrar():
    st.stop()
if sesion.hay_base() and not sesion.conectado():
    ui.cabeza("Beneficiario final", "Declaración FV 3800 de SUNAT")
    st.error("No hay conexión con Neon, la base de datos. Tus empresas guardadas siguen ahí. Si estabas escribiendo, no cierres esta pestaña: vuelve a intentar en un minuto.")
    st.button("Volver a intentar", icon=":material/refresh:", type="primary")
    st.caption(f"Versión {VERSION}, {FECHA}")
    st.stop()
if (abierta := sesion.exp()) and "datos_sueltos" not in abierta:
    al_dia(abierta)  # la app se actualizó mientras esta empresa estaba abierta


# ── Barra lateral ─────────────────────────────────────────────────────────────
def barra() -> None:
    exp = sesion.exp()
    with st.sidebar:
        if exp:
            if st.button("Todas las empresas", icon=":material/arrow_back:", width="stretch"):
                sesion.cerrar()
                st.rerun()
            r = estado(exp, sesion.hoy())
            st.markdown(f"### {ui.md(titulo(exp))}")
            if exp["empresa"]["ruc"]:
                st.caption(f"RUC {exp['empresa']['ruc']}")
            if r["periodo"]:
                st.markdown(f"**Periodo {r['periodo']}**" + (f"  \nVence {corta(r['vence'])}" if r["vence"] else ""))
            solo_control = aparte(exp) and not exp["historial"]
            color = "gray" if solo_control else {"presentado": "green", "listo": "green", "nada": "green", "alertas": "orange", "falta": "red", "espera": "gray"}[r["clave"]]
            st.markdown(f":{color}-badge[{'En control de anteriores' if solo_control else ESTADOS[r['clave']]}]")
            _guardado(exp)
            st.divider()
        st.caption(ui.md(f"Entraste como {sesion.autor()}"))
        if not sesion.hay_base():
            st.warning("Sin base de datos: lo que hagas se pierde al cerrar la pestaña. Descarga el respaldo antes de salir.")
        if st.button("Salir", icon=":material/logout:"):
            sesion.cerrar()
            st.session_state.clear()
            st.rerun()
        if sesion.hay_base():
            st.markdown(":green-badge[:material/database: Conectado a Neon]")
        st.caption(f"Versión {VERSION}, {FECHA}")


def _guardado(exp: dict) -> None:
    if st.session_state.get("guardado") and exp["version"]:
        st.caption(f"Guardado a las {st.session_state.guardado:%H:%M}")
    movimientos = sesion.almacen().movimientos(exp["id"]) if exp["version"] and st.session_state.get("ver_historial") else []
    st.checkbox("Ver historial", key="ver_historial")
    for m in movimientos:
        cuando = f"{m['fecha'].astimezone(sesion.LIMA):%d/%m/%Y %H:%M}, " if m["fecha"] else ""
        st.caption(ui.md(f"{cuando}{m['autor']}: {m['accion']}"))
    if exp["version"]:
        with st.popover("Borrar esta empresa", icon=":material/delete:"):
            st.write("Se borran sus datos y su historial de declaraciones en esta app. No cambia nada en SUNAT.")
            if st.button("Sí, borrar", type="primary", key="borrar"):
                sesion.almacen().borrar(exp["id"], sesion.autor(), titulo(exp))
                st.session_state.sucio = False
                sesion.cerrar()
                st.rerun()


st.session_state.setdefault("vuelta", 0)


# ── Pantallas ─────────────────────────────────────────────────────────────────
def empresa() -> None:
    exp = sesion.exp()
    ui.cabeza(titulo(exp), "Ejemplo con datos inventados. No se guarda." if exp.get("ejemplo") else "Declaración de beneficiario final, FV 3800")
    if st.session_state.get("ajeno"):
        st.error("Otra persona guardó cambios en esta empresa mientras la tenías abierta. Lo último que hiciste no se guardó.")
        if st.button("Cargar la versión más reciente", type="primary"):
            sesion.recargar()
            st.rerun()
        return
    pasos = {p: f"{i}. {p}" for i, p in enumerate(sesion.PASOS, 1)}
    if (por_confirmar := len(pendientes(exp)) + len(exp["conflictos"])) and not aparte(exp):
        pasos["Revisión"] += f" ({por_confirmar})"
    st.session_state.setdefault("paso", sesion.PASOS[0])
    elegido = st.segmented_control("Paso", sesion.PASOS, format_func=pasos.get, default=st.session_state.paso, label_visibility="collapsed",
                                   key=f"pasos.{st.session_state.paso}", width="stretch", required=True)
    if elegido and elegido != st.session_state.paso:
        st.session_state.paso = elegido
        st.rerun()
    {"Documentos": documentos, "Qué me toca": toca, "Revisión": revision, "Archivos": archivos}[st.session_state.paso].mostrar()
    _pie()


def _pie() -> None:
    i = sesion.PASOS.index(st.session_state.paso)
    st.divider()
    a, _, b = st.columns([1, 2, 1])
    if i and a.button(sesion.PASOS[i - 1], icon=":material/arrow_back:", width="stretch", key="atras"):
        st.session_state.paso = sesion.PASOS[i - 1]
        st.rerun()
    if i < len(sesion.PASOS) - 1 and b.button(sesion.PASOS[i + 1], icon=":material/arrow_forward:", type="primary", width="stretch", key="sigue"):
        st.session_state.paso = sesion.PASOS[i + 1]
        st.rerun()


if sesion.exp():
    empresa()
else:
    empresas.mostrar()
avisado = st.session_state.get("ajeno")
sesion.guardar()
if st.session_state.get("ajeno") and not avisado:
    st.rerun()  # otra persona guardó antes: se muestra el aviso en vez de la pantalla
barra()
