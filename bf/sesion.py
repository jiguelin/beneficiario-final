"""Lo que recuerda la app mientras alguien la usa: empresa abierta, autor y guardado."""
from __future__ import annotations

import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

import streamlit as st

from .almacen import Almacen, CambioAjeno, Memoria
from .modelo import nuevo, titulo

LIMA = ZoneInfo("America/Lima")
PASOS = ["Documentos", "Qué me toca", "Revisión", "Archivos"]


def secreto(nombre: str, defecto: str = "") -> str:
    try:
        return str(st.secrets[nombre]).strip()
    except (KeyError, FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return os.environ.get(nombre, defecto).strip()


def hoy() -> date:
    fijo = os.environ.get("BF_HOY")  # solo para pruebas
    return date.fromisoformat(fijo) if fijo else datetime.now(LIMA).date()


@st.cache_resource(show_spinner="Conectando con la base de datos…")
def _preparar(url: str) -> bool:
    """Crea las tablas una sola vez. No guarda el Almacen: al actualizarse la app seguiría usando el código anterior."""
    Almacen(url).crear_tablas()
    return True


def hay_base() -> bool:
    return bool(secreto("DATABASE_URL"))


@st.cache_data(ttl=60, show_spinner=False)
def _responde(url: str) -> bool:
    return Almacen(url).responde()


def conectado() -> bool:
    """¿Neon responde? Se pregunta a lo más una vez por minuto, y de nuevo enseguida si falló."""
    if not hay_base():
        return False
    bien = _responde(secreto("DATABASE_URL"))
    if not bien:
        _responde.clear()
    return bien


def almacen() -> Almacen | Memoria:
    if hay_base():
        url = secreto("DATABASE_URL")
        _preparar(url)
        return Almacen(url)
    if "memoria" not in st.session_state:
        st.session_state.memoria = Memoria()
    return st.session_state.memoria


def autor() -> str:
    return st.session_state.get("autor", "")


def exp() -> dict | None:
    return st.session_state.get("exp")


def abrir(expediente: dict, paso: str = PASOS[0]) -> None:
    guardar()
    st.session_state.exp = expediente
    st.session_state.paso = paso
    st.session_state.pop("paquete", None)
    refrescar()


def abrir_id(eid: str, paso: str = PASOS[0]) -> None:
    encontrado = almacen().uno(eid)
    if encontrado:
        abrir(encontrado, paso)


def empezar() -> None:
    abrir(nuevo())


def cerrar() -> None:
    guardar()
    for clave in ("exp", "paquete", "resultado"):
        st.session_state.pop(clave, None)


def cambio(accion: str = "") -> None:
    """Marca que hay algo por guardar. El guardado ocurre al final de la vuelta."""
    st.session_state.sucio = True
    st.session_state.pop("paquete", None)
    if accion:
        st.session_state.accion = accion


def refrescar() -> None:
    """Cambia la clave de los campos para que muestren los valores nuevos del expediente."""
    st.session_state.vuelta = st.session_state.get("vuelta", 0) + 1


def guardar() -> None:
    e = exp()
    if not e or not st.session_state.get("sucio") or e.get("ejemplo"):
        return
    st.session_state.sucio = False
    accion = st.session_state.pop("accion", "")
    if not e["version"] and not e["empresa"]["ruc"] and not e["empresa"]["razon_social"] and not e["documentos"]:
        return  # una empresa recién abierta y vacía no se guarda
    try:
        almacen().guardar(e, autor(), accion)
        st.session_state.guardado = datetime.now(LIMA)
        st.session_state.pop("ajeno", None)
    except CambioAjeno:
        st.session_state.ajeno = True


def recargar() -> None:
    e = exp()
    st.session_state.sucio = False
    st.session_state.pop("ajeno", None)
    fresco = almacen().uno(e["id"]) if e else None
    st.session_state.exp = fresco
    refrescar()


def otros() -> list[dict]:
    """Todas las empresas guardadas."""
    return almacen().todos()


def nombre_abierto() -> str:
    return titulo(exp()) if exp() else ""
