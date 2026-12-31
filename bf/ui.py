"""Piezas de pantalla que se repiten: encabezado, campos con origen, tarjetas y explicaciones."""
from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date

import streamlit as st

from . import sesion
from .modelo import ETIQUETAS, escribir_a_mano, fmt, nombre_de, objeto_de, reacomodar
from .parametros import CATALOGOS
from .reglas import a_fecha, un_punto

ESTILO = """
<style>
.bf-cabeza {background: linear-gradient(90deg, #1e3a5f, #2d6a9f); color: #fff; padding: 1.05rem 1.4rem; border-radius: .6rem; margin-bottom: .9rem}
.bf-cabeza h1 {color: #fff; font-size: 1.45rem; margin: 0; padding: 0; line-height: 1.25}
.bf-cabeza p {margin: .15rem 0 0; color: #dbe7f3; font-size: .92rem}
.bf-toca {border-left: .35rem solid var(--bf); background: color-mix(in srgb, var(--bf) 8%, transparent); border-radius: .4rem; padding: .9rem 1.15rem; margin: .3rem 0 .8rem}
.bf-toca .grande {font-size: 1.75rem; font-weight: 700; line-height: 1.2}
.bf-toca .linea {margin-top: .25rem}
.block-container {padding-top: 2.6rem; max-width: 1240px}
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] p {font-size: 0}
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] p::after {content: "Elegir archivos"; font-size: .9rem}
[data-testid="stFileUploaderDropzoneInstructions"] span {font-size: 0}
[data-testid="stFileUploaderDropzoneInstructions"] span::after {content: "Hasta 200 MB por archivo"; font-size: .85rem}
.st-key-subir [data-testid="stFileUploaderDropzoneInstructions"] span::after {content: "PDF, fotos, Excel, hojas de cálculo, ZIP o texto. Hasta 200 MB por archivo"}
@media (max-width: 640px) {
  .block-container {padding-top: 4.4rem}
  [data-testid="stColumn"]:has(.st-key-panel) {order: -1}
  .st-key-cifras [data-testid="stHorizontalBlock"] {flex-wrap: wrap; gap: .6rem}
  .st-key-cifras [data-testid="stColumn"] {min-width: calc(50% - .6rem); flex: 1 1 calc(50% - .6rem)}
}
[data-testid="stCode"] > div, [data-testid="stCode"] > div * {opacity: 1 !important; visibility: visible !important}
@media (min-width: 900px) {[data-testid="stColumn"]:has(> div > .st-key-panel), [data-testid="stColumn"]:has(.st-key-panel) {position: sticky; top: 4rem; align-self: flex-start}}
</style>
"""

EXPLICA = {
    "beneficiario": "Persona natural que tiene 10% o más del capital, directa o indirectamente. Si nadie llega, se mira quién controla la empresa.",
    "periodo": "El mes cuya foto de socios se declara. No es la fecha en que presentas.",
    "fecha_cierta": "La fecha de la escritura pública o del documento notarial que prueba la propiedad. No siempre es la de inscripción en SUNARP.",
    "tipo_acciones": "SUNAT pregunta si dan derecho a voto. No pregunta si son comunes o preferentes.",
    "formato": "Hoja que cada beneficiario firma ante notario. La guarda la empresa; no se sube a SUNAT.",
    "comunicado": "Úsala si todavía no firma. Es el día en que la empresa le pidió por escrito su formato. Lo más seguro es la carta con cargo "
                  "que sale en «Archivos». Si fue por WhatsApp, guarda la captura con su conformidad.",
    "anual": "No. Se presenta una vez y se repite solo si algo cambia.",
    "custodia": "País donde están guardadas las acciones o el libro de matrícula.",
    "union": "Convivientes sin casarse: pareja estable, sin impedimento para casarse y con dos años continuos o más juntos. "
             "Para SUNAT tiene efectos plenos si está en escritura pública e inscrita en SUNARP, o declarada por un juez.",
    "gananciales": "Casados que comparten lo que adquieren durante el matrimonio. Es lo que rige si no eligieron otra cosa.",
    "separacion": "Casados que firmaron una escritura pública de separación de patrimonios, inscrita en SUNARP. Cada uno es dueño de lo suyo.",
    "valor_nominal": "Lo que vale cada acción según la escritura, en soles.",
}


def md(texto) -> str:
    """Escapa lo que Markdown interpretaría como formato: _CT_, correos con guion bajo, nombres con asteriscos."""
    return re.sub(r"([\\`*_{}\[\]<>|~$#:])", r"\\\1", un_punto(texto))


def cabeza(titulo: str, detalle: str) -> None:
    from html import escape
    st.html(f'<div class="bf-cabeza"><h1>{escape(titulo)}</h1><p>{escape(detalle)}</p></div>')


def tarjeta(color: str, grande: str, lineas: list[str]) -> None:
    from html import escape
    cuerpo = "".join(f'<div class="linea">{escape(x)}</div>' for x in lineas if x)
    st.html(f'<div class="bf-toca" style="--bf:{color}"><div class="grande">{escape(grande)}</div>{cuerpo}</div>')


def presentacion(forma: dict) -> None:
    """Formulario simplificado o Excel, con el motivo."""
    icono = {True: "bolt", False: "table_view", None: "hourglass_empty"}[forma["simple"]]
    with st.container(border=True):
        st.markdown(f":material/{icono}: **Cómo se presenta: {forma['titulo'][0].lower() + forma['titulo'][1:] if forma['simple'] is not None else 'por definir'}**")
        st.write(md(forma["motivo"]))


MARCA = ":orange[●]"  # dato por confirmar
ROJO, VERDE, GRIS, AMBAR = "#c0392b", "#1e8449", "#5d6d7e", "#b9770e"


# ── Campos ────────────────────────────────────────────────────────────────────
def clave(donde: str, campo: str) -> str:
    return f"c.{sesion.exp()['id']}.{st.session_state.get('vuelta', 0)}.{donde}.{campo}"


def _etiqueta(objeto: dict, campo: str, texto: str = "") -> str:
    base = texto or ETIQUETAS.get(campo, campo)
    return f"{base} {MARCA}" if campo in objeto["pendientes"] else base


def _ayuda(objeto: dict, campo: str, extra: str = "") -> str | None:
    origen = objeto["origen"].get(campo)
    partes = [extra] if extra else []
    if origen:
        if origen["via"] == "calculo":
            partes.append(f"Calculado por la app: {origen['doc']}.")
        elif origen["via"] == "mano":
            partes.append("Escrito a mano.")
        elif origen["via"] == "sugerida" and campo != "fecha_cierta":
            partes.append(f"Valor {origen['doc']}.")
        else:
            partes.append(md(f"Sale de: {origen['doc']}."))
            if origen["via"] == "sugerida":
                partes.append("SUNAT muestra desde cuándo es socio. Confírmala con la escritura pública o la transferencia.")
    return "\n\n".join(partes) or None


def _al_cambiar(donde: str, campo: str, llave: str, convertir: Callable) -> None:
    if escribir_a_mano(sesion.exp(), donde, campo, convertir(st.session_state[llave])):
        sesion.cambio(f"Cambió {ETIQUETAS.get(campo, campo).lower()} de {'la empresa' if donde == 'empresa' else nombre_de(sesion.exp(), donde)}")
        if campo == "es_residente" and not (o := objeto_de(sesion.exp(), donde))["num_doc"]:  # aún no se escribe su documento: se propone el que corresponde
            o["tipo_doc"] = "08" if not o["es_residente"] else "06" if o.get("es_empresa") else "01"
            sesion.refrescar()
        if (campo in ("num_doc", "nombres") and reacomodar(sesion.exp())) or campo == "nombres":
            sesion.refrescar()  # el nombre también se ve en otras fichas


def texto(donde: str, campo: str, etiqueta: str = "", ayuda: str = "", maximo: int | None = None, sitio: str = "", **extra) -> None:
    """sitio distingue el mismo dato cuando se puede escribir en dos lugares de la pantalla."""
    o, k = objeto_de(sesion.exp(), donde), clave(donde, campo) + sitio
    st.text_input(_etiqueta(o, campo, etiqueta), value=str(o.get(campo) or ""), key=k, help=_ayuda(o, campo, ayuda), max_chars=maximo,
                  on_change=_al_cambiar, args=(donde, campo, k, lambda v: (v or "").strip()), **extra)


def a_numero(texto_: str) -> float | None:
    """Acepta 25000, 25,000 y 25 000.50."""
    t = re.sub(r"[,\s]", "", texto_ or "").replace("S/", "").replace("%", "")
    try:
        return round(float(t), 3) if t else None
    except ValueError:
        return None


def a_porcentaje(texto_: str) -> float | None:
    """Aquí la coma es decimal: 33,333 es 33.333."""
    return a_numero((texto_ or "").replace(",", ".").replace("%", ""))


def con_miles(valor) -> str:
    if valor in (None, ""):
        return ""
    entero, _, decimales = fmt(valor).partition(".")
    return f"{int(entero or 0):,}" + (f".{decimales}" if decimales else "")


def numero(donde: str, campo: str, etiqueta: str = "", ayuda: str = "") -> None:
    o, k = objeto_de(sesion.exp(), donde), clave(donde, campo)
    st.text_input(_etiqueta(o, campo, etiqueta), value=con_miles(o.get(campo)), key=k, help=_ayuda(o, campo, ayuda),
                  on_change=_al_cambiar, args=(donde, campo, k, a_porcentaje if campo == "porcentaje" else a_numero))
    if st.session_state.get(k) and a_numero(st.session_state[k]) is None:
        st.caption(":red[Escribe solo números.]")


def fecha(donde: str, campo: str, etiqueta: str = "", ayuda: str = "") -> None:
    o, k = objeto_de(sesion.exp(), donde), clave(donde, campo)
    st.date_input(_etiqueta(o, campo, etiqueta), value=a_fecha(o.get(campo)), key=k, help=_ayuda(o, campo, ayuda), format="DD/MM/YYYY",
                  min_value=date(1900, 1, 1), max_value=date(sesion.hoy().year + 1, 12, 31),
                  on_change=_al_cambiar, args=(donde, campo, k, lambda v: v.isoformat() if v else ""))


def lista(donde: str, campo: str, catalogo: str | dict, etiqueta: str = "", ayuda: str = "", solo: list[str] | None = None) -> None:
    o, k = objeto_de(sesion.exp(), donde), clave(donde, campo)
    opciones = CATALOGOS[catalogo] if isinstance(catalogo, str) else catalogo
    codigos = [c for c in opciones if solo is None or c in solo or c == o.get(campo)]
    if catalogo == "paises":
        codigos.sort(key=lambda c: (c != "PE", opciones[c]))
    actual = o.get(campo)
    st.selectbox(_etiqueta(o, campo, etiqueta), codigos, index=codigos.index(actual) if actual in codigos else None, key=k,
                 format_func=lambda c: _nombre_opcion(catalogo, opciones, c),
                 placeholder="Elige", help=_ayuda(o, campo, ayuda), on_change=_al_cambiar, args=(donde, campo, k, lambda v: v or ""))


DOCUMENTO_CORTO = {"01": "DNI", "04": "Carné de extranjería", "06": "RUC", "07": "Pasaporte", "08": "TIN", "09": "ID"}


def _nombre_opcion(catalogo, opciones: dict, codigo: str) -> str:
    if catalogo == "paises":
        return "Perú" if codigo == "PE" else opciones[codigo].strip().title()
    return DOCUMENTO_CORTO[codigo] if catalogo == "tipo_doc" else opciones[codigo]


def si_no(donde: str, campo: str, etiqueta: str, ayuda: str = "") -> None:
    o, k = objeto_de(sesion.exp(), donde), clave(donde, campo)
    st.checkbox(_etiqueta(o, campo, etiqueta), value=bool(o.get(campo)), key=k, help=_ayuda(o, campo, ayuda),
                on_change=_al_cambiar, args=(donde, campo, k, bool))


# ── Datos sueltos del expediente (no llevan origen) ───────────────────────────
def _suelto(campo: str, llave: str, convertir: Callable) -> None:
    valor = convertir(st.session_state[llave])
    if sesion.exp().get(campo) != valor:
        sesion.exp()[campo] = valor
        sesion.cambio("Cambió las respuestas de «Qué me toca»")


def fecha_suelta(campo: str, etiqueta: str, ayuda: str = "") -> None:
    k = clave("exp", campo)
    st.date_input(etiqueta, value=a_fecha(sesion.exp()[campo]), key=k, format="DD/MM/YYYY", help=ayuda or None, min_value=date(2019, 1, 1),
                  max_value=sesion.hoy(), on_change=_suelto, args=(campo, k, lambda v: v.isoformat() if v else ""))


def texto_suelto(campo: str, etiqueta: str, ayuda: str = "", **extra) -> None:
    k = clave("exp", campo)
    st.text_input(etiqueta, value=sesion.exp()[campo], key=k, help=ayuda or None, on_change=_suelto, args=(campo, k, lambda v: (v or "").strip()), **extra)


def casilla_suelta(campo: str, etiqueta: str, ayuda: str = "") -> None:
    k = clave("exp", campo)
    st.checkbox(etiqueta, value=bool(sesion.exp()[campo]), key=k, help=ayuda or None, on_change=_suelto, args=(campo, k, bool))


def opcion_suelta(campo: str, etiqueta: str, opciones: dict, ayuda: str = "", radio: bool = True, **extra) -> None:
    k, codigos, actual = clave("exp", campo), list(opciones), sesion.exp()[campo]
    comun = dict(index=codigos.index(actual) if actual in codigos else None, key=k, format_func=lambda c: opciones[c], help=ayuda or None,
                 on_change=_suelto, args=(campo, k, lambda v: v or ""), **extra)
    st.radio(etiqueta, codigos, **comun) if radio else st.selectbox(etiqueta, codigos, placeholder="Elige", **comun)
