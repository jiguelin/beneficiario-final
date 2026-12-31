"""Mensaje listo para pedirle los datos al cliente, por WhatsApp o por correo."""
from __future__ import annotations

from urllib.parse import quote

import streamlit as st

from .. import sesion, solicitud, ui


def contenido(exp: dict, donde: str) -> None:
    """Elegir qué pedir y copiar. `donde` distingue la misma sección en dos pantallas."""
    k = f"pedir.{donde}.{exp['id']}"
    a, b = st.columns([1.3, 1], vertical_alignment="bottom")
    canal = a.segmented_control("Lo vas a enviar por", ["WhatsApp", "Correo"], default="WhatsApp", required=True, key=f"{k}.canal")
    todo = b.toggle("Pedir todo de nuevo", key=f"{k}.todo", help="Incluye también lo que ya tienes.")
    motivos = b.toggle("Explicar por qué se pide", value=True, key=f"{k}.motivos")
    partes = solicitud.bloques(exp, sesion.hoy(), todo)
    if not partes:
        st.success("Ya tienes todo lo que se le pide al cliente.", icon=":material/check_circle:")
        return
    elegidas = st.multiselect("Qué pedir", list(partes), default=list(partes), format_func=solicitud.PARTES.get, key=f"{k}.que.{todo}.{'-'.join(partes)}",
                              help="Quita lo que ya tienes en la oficina.")
    if not elegidas:
        st.caption("Elige al menos una cosa.")
        return
    m = solicitud.mensaje(exp, sesion.hoy(), {p: partes[p] for p in partes if p in elegidas}, sesion.autor(), canal == "WhatsApp", motivos)
    if nota := solicitud.nota_interna(exp, sesion.hoy()):
        st.warning(f"**Solo para el equipo, no va en el mensaje.** {nota}", icon=":material/lock:")
    _copiar(m, canal)


def _copiar(m: dict, canal: str) -> None:
    if canal == "Correo":
        st.caption("Asunto")
        st.code(m["asunto"], language=None, wrap_lines=True)
        st.caption("Mensaje")
    st.code(m["texto"], language=None, wrap_lines=True)
    if canal == "WhatsApp":
        st.link_button("Abrir en WhatsApp", f"https://wa.me/?text={quote(m['texto'])}", icon=":material/chat:",
                       help="Se abre con el mensaje escrito. Tú eliges el contacto y lo envías.")


def formatos(exp: dict, socios: list[dict]) -> None:
    """Mensaje que acompaña los formatos para que los lleven a la notaría."""
    with st.expander("Mensaje para enviar los formatos", icon=":material/forward_to_inbox:", key=f"formatos.sec.{exp['id']}"):
        canal = st.segmented_control("Lo vas a enviar por", ["WhatsApp", "Correo"], default="WhatsApp", required=True, key=f"formatos.canal.{exp['id']}")
        _copiar(solicitud.mensaje_formatos(exp, socios, sesion.autor(), canal == "WhatsApp"), canal)
        st.caption("Adjunta los PDF de los formatos. Su respuesta confirmando que los recibieron sirve de constancia: guarda la captura.")


@st.dialog("Pedir datos al cliente", width="large")
def ventana(exp: dict) -> None:
    contenido(exp, "ventana")


def boton(exp: dict) -> None:
    if st.button("Pedir al cliente", key=f"pedir.boton.{exp['id']}", icon=":material/forward_to_inbox:", help="Arma un mensaje para WhatsApp o correo con lo que falta."):
        ventana(exp)


def seccion(exp: dict) -> None:
    with st.expander("Pedir datos al cliente", icon=":material/forward_to_inbox:", expanded=False, key=f"pedir.sec.{exp['id']}"):
        st.write(ui.md("Un mensaje listo para copiar, con lo que falta de esta empresa y por qué se necesita."))
        contenido(exp, "documentos")
