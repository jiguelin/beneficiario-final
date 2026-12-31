"""Revisar, corregir y confirmar los datos."""
from __future__ import annotations

import streamlit as st

from .. import carga, sesion, ui
from ..modelo import (ETIQUETAS, FUERA_DE_LISTA, MINIMO, TIPOS_EMPRESA, accionistas, agregar_dueno, agregar_socio, analizar, cadena, declarar_pareja, desde_regimen, empresa_socia_de, escribir_a_mano, fmt,
                      forma_de_presentar, lleva_cadena, marcar_pariente, nombre_corto, nombre_de, nombre_parentesco, nombre_valores, objeto_de, pareja_declarada,
                      pareja_es_socia, pueden_ser_duenos, quitar_dueno, quitar_socio, plano_doc, resolver, sin_resolver, traer_duenos, socio_por_id, valores_por_cadena)
from ..parametros import CATALOGOS, enlace
from ..reglas import a_fecha, corta
from ..validaciones import clave_hallazgo, en_palabras, pendientes, revisar
from . import pedir

CIVIL_CON_PAREJA = ("02", "05")


def mostrar() -> None:
    exp = sesion.exp()
    _conflictos(exp)
    izquierda, derecha = st.columns([2.5, 1], gap="medium")
    with derecha, st.container(key="panel"):
        _que_falta(exp)
    with izquierda:
        if pendientes(exp):
            st.caption(f"{ui.MARCA} Por confirmar: lo leyó Claude o lo calculó la app. Pasa el cursor por el signo de pregunta para ver de dónde salió cada dato.")
        _empresa(exp)
        _representante(exp)
        _socios(exp)


# ── Datos distintos entre documentos ──────────────────────────────────────────
def _legible(campo: str, valor) -> str:
    catalogo = {"relacion": "relacion", "estado_civil": "estado_civil", "regimen": "regimen", "tipo_valor": "tipo_valor", "tipo_doc": "tipo_doc"}.get(campo)
    if catalogo:
        return CATALOGOS[catalogo].get(valor, str(valor))
    if campo == "tipo":
        return TIPOS_EMPRESA.get(valor, valor)
    if campo in ("acciones", "valor_nominal", "porcentaje", "capital"):
        return ui.con_miles(valor)
    return corta(valor) if a_fecha(valor) else str(valor)


def _conflictos(exp: dict) -> None:
    if not exp["conflictos"]:
        return
    st.subheader("Los documentos no coinciden")
    st.caption("Elige qué dato vale. La app no decide por ti.")
    for i, c in enumerate(list(exp["conflictos"])):
        if objeto_de(exp, c["donde"]) is None:
            exp["conflictos"].remove(c)
            continue
        with st.container(border=True):
            nombre = "Representante legal" if c.get("persona") else f"{nombre_de(exp, c['donde'])}: {ETIQUETAS.get(c['campo'], c['campo']).lower()}"
            st.markdown(f"**{ui.md(nombre)}**")
            for col, usar, valor, doc in zip(st.columns(2), (False, True), (c["actual"], c["nuevo"]), (c["doc_actual"], c["doc_nuevo"])):
                texto = _legible(c["campo"], valor)
                if c.get("persona"):
                    texto = c["persona"].get("nombres", texto).title() if usar else exp["representante"]["nombres"].title()
                col.caption(ui.md(f"Según {doc}"))
                col.markdown(ui.md(texto))
                if col.button("Usar este", icon=":material/check:", key=f"conf.{exp['id']}.{st.session_state.vuelta}.{i}.{usar}"):
                    resolver(exp, i, usar)
                    sesion.cambio(f"Eligió {nombre.lower()}: {texto}")
                    sesion.refrescar()
                    st.rerun()


# ── Panel de lo que falta ─────────────────────────────────────────────────────
def _que_falta(exp: dict) -> None:
    hallazgos, por_confirmar = revisar(exp, sesion.hoy()), pendientes(exp)
    faltan = [h for h in hallazgos if h["nivel"] == "falta"]
    alertas = [h for h in hallazgos if h["nivel"] == "revisar"]
    notas = [h for h in hallazgos if h["nivel"] == "nota"]
    sin_ver = [h for h in alertas if clave_hallazgo(h) not in exp["revisados"]]
    if not faltan and not por_confirmar and not exp["conflictos"] and not sin_ver:
        st.success("Todo está completo. Sigue a «Archivos».", icon=":material/check_circle:")
    if por_confirmar:
        with st.container(border=True):
            st.markdown(f"**Por confirmar: {len(por_confirmar)}**")
            grupos: dict[str, list[str]] = {}
            for donde, campo in por_confirmar:
                grupos.setdefault(donde, []).append(ETIQUETAS.get(campo, campo).lower())
            for donde, campos in grupos.items():
                st.markdown(ui.md(f"{nombre_de(exp, donde)}: {', '.join(campos)}"))
                if st.button("Están bien", key=f"ok.{exp['id']}.{donde}", icon=":material/check:"):
                    objeto = objeto_de(exp, donde)
                    objeto["pendientes"] = []
                    sesion.cambio(f"Confirmó datos de {nombre_de(exp, donde)}")
                    sesion.refrescar()
                    st.rerun()
    if faltan:
        with st.container(border=True):
            st.markdown("**Falta**")
            for linea in en_palabras(exp, faltan):
                st.markdown(ui.md(linea))
            pedir.boton(exp)
    if para_formato := [h for h in hallazgos if h["nivel"] == "formato"]:
        with st.expander("Para el formato firmado", expanded=False):
            st.caption("El formulario simplificado no pide estos datos. Son del formato que firma el beneficiario; lo que falte sale en blanco para llenarlo a mano.")
            for linea in en_palabras(exp, para_formato):
                st.markdown(ui.md(linea))
            if not faltan:  # si falta algo más, el botón ya está arriba
                pedir.boton(exp)
    if alertas:
        with st.container(border=True):
            st.markdown(f"**Alertas: {len(alertas)}**")
            st.caption("No bloquean, pero conviene mirarlas. Marca las que ya revisaste.")
            for h in alertas:
                _alerta(exp, h)
    if notas:
        with st.expander(f"Notas: {len(notas)}"):
            for h in notas:
                st.markdown(f"- {ui.md(h['texto'])}")


def _alerta(exp: dict, h: dict) -> None:
    clave = clave_hallazgo(h)
    quien = "" if h["donde"] in ("socios", "periodo") or nombre_de(exp, h["donde"]) in h["texto"] else f"{nombre_de(exp, h['donde'])}: "
    k = f"al.{exp['id']}.{st.session_state.vuelta}.{clave}"
    visto = st.checkbox(ui.md(quien + h["texto"]), value=clave in exp["revisados"], key=k)
    if visto != (clave in exp["revisados"]):
        exp["revisados"] = [x for x in exp["revisados"] if x != clave] + ([clave] if visto else [])
        sesion.cambio(f"{'Revisó' if visto else 'Desmarcó'} una alerta: {h['texto'][:120]}")
    if h.get("arreglo") and not visto and st.button(h["arreglo"]["texto"], key=f"ar.{k}"):
        if "pariente" in h["arreglo"]:
            marcar_pariente(exp, h["donde"], h["arreglo"]["pariente"], h["arreglo"]["relacion"])
            sesion.cambio(f"Indicó parentesco de {nombre_de(exp, h['donde'])}")
        else:
            escribir_a_mano(exp, h["donde"], h["arreglo"]["campo"], h["arreglo"]["valor"])
            sesion.cambio(f"Corrigió {ETIQUETAS[h['arreglo']['campo']].lower()} de {nombre_de(exp, h['donde'])}")
        sesion.refrescar()
        st.rerun()


# ── Fichas ────────────────────────────────────────────────────────────────────
def _empresa(exp: dict) -> None:
    st.subheader("Empresa")
    with st.container(border=True):
        a, b, c = st.columns([1.2, 2.4, 1.1])
        with a:
            ui.texto("empresa", "ruc", maximo=11)
        with b:
            ui.texto("empresa", "razon_social", maximo=100)
        with c:
            ui.lista("empresa", "tipo", TIPOS_EMPRESA)
        a, b, c = st.columns([1.2, 2.4, 1.1])
        with a:
            ui.texto("empresa", "celular", ayuda="9 dígitos.")
        with b:
            ui.texto("empresa", "correo", maximo=50)
        with c:
            ui.numero("empresa", "capital", "Capital (S/)", "Según la escritura o el balance. Sirve para comprobar las acciones.")


def _persona(donde: str, con_relacion: bool = True) -> None:
    p = objeto_de(sesion.exp(), donde)
    residente = bool(p["es_residente"])
    a, b, c = st.columns([1.1, 1.1, 2.4])
    with a:
        ui.lista(donde, "tipo_doc", "tipo_doc", "Documento", solo=["01", "04", "06", "07"] if residente else ["08", "09"])
    with b:
        ui.texto(donde, "num_doc", "Número", maximo=30)
    with c:
        ui.texto(donde, "nombres", ayuda="Primero los nombres y luego los apellidos, como en el DNI.", maximo=150)
    ui.texto(donde, "domicilio", ayuda="Con distrito, provincia y departamento.", maximo=150)
    a, b, c = st.columns(3)
    with a:
        ui.fecha(donde, "nacimiento")
    with b:
        ui.lista(donde, "nacionalidad", "paises")
    with c:
        ui.texto(donde, "telefono", maximo=30)
    a, b, c = st.columns(3, vertical_alignment="bottom")
    with a:
        ui.texto(donde, "correo", maximo=50)
    if con_relacion:
        with b:
            ui.lista(donde, "relacion", "relacion", "Cargo")
    with c if con_relacion else b:
        ui.si_no(donde, "es_residente", "Reside en Perú")
    if not residente:
        ui.lista(donde, "pais_residencia", "paises")


def _representante(exp: dict) -> None:
    st.subheader("Representante legal")
    with st.container(border=True):
        _persona("rep")
        if exp["representante"]["num_doc"] and not any(s["es_rep"] for s in exp["socios"]):
            if st.button("También es socio", icon=":material/person_add:", help="Crea su ficha de socio sin volver a pedir sus datos."):
                agregar_socio(exp)["es_rep"] = True
                sesion.cambio("Agregó al representante como socio")
                sesion.refrescar()
                st.rerun()


def _socios(exp: dict) -> None:
    st.subheader("Socios", help=ui.EXPLICA["beneficiario"])
    analisis = analizar(exp)
    if analisis:
        filas = "| Socio | Acciones | % | ¿Se declara? |\n|---|--:|--:|---|\n"
        for a in analisis:
            respuesta = ":green[Sí]" if a["califica"] else ":gray[No]"
            sangria = "↳ " if a["socio"]["detras"] else ""
            filas += (f"| {sangria}{ui.md(nombre_corto(exp, a['socio']))} | {ui.con_miles(a['socio']['acciones'])} | {fmt(a['total'])} | "
                      f"{respuesta}. {ui.md(a['motivo'])} |\n")
        st.markdown(filas)
        if all((s["acciones"] or 0) > 0 for s in accionistas(exp)):
            st.caption("El porcentaje se calcula con las acciones, hasta 3 decimales.")
        ui.presentacion(forma_de_presentar(exp))
        if lleva_cadena(exp):
            _calculo(exp)
    for a in analisis:
        s = a["socio"]
        detalle = f"↳ {ui.md(nombre_corto(exp, s))}, por {ui.md(_de_quien(exp, s))}" if s["detras"] else ui.md(nombre_corto(exp, s))
        with _ficha(f"ficha.{exp['id']}.{s['id']}", f"{detalle} · {fmt(a['total']) or '0'}%", len(analisis) <= 2):
            _socio(exp, s, a)
    a, b = st.columns(2)
    if a.button("Agregar socio", icon=":material/person_add:", width="stretch"):
        agregar_socio(exp)
        sesion.cambio("Agregó un socio")
        sesion.refrescar()
        st.rerun()
    if b.button("Agregar socio que es empresa", icon=":material/domain:", width="stretch"):
        agregar_socio(exp, es_empresa=True)
        sesion.cambio("Agregó un socio que es empresa")
        sesion.refrescar()
        st.rerun()


def _ficha(k: str, titulo: str, abierta: bool):
    """Ficha desplegable que sigue como estaba cuando cambia su título. Sola, Streamlit la cerraría al escribir el porcentaje."""
    fichas = st.session_state.setdefault("fichas", {})
    previa = fichas.get(k)
    if previa:
        abierta = previa["inicial"] if previa["titulo"] == titulo else previa["abierta"]
    ficha = st.expander(titulo, expanded=abierta, key=k, on_change="rerun")
    fichas[k] = {"titulo": titulo, "inicial": abierta, "abierta": bool(ficha.open)}
    return ficha


def _de_quien(exp: dict, s: dict) -> str:
    return " y ".join(nombre_corto(exp, e) for e in exp["socios"] if any(d["socio"] == s["id"] for d in e["duenos"]))


def _calculo(exp: dict) -> None:
    """Cómo sale el % de quienes están detrás de una empresa socia."""
    with st.expander("Cómo se calcula el porcentaje de quienes están detrás"):
        filas = "| Dueño | De la empresa | Cálculo | % en esta empresa |\n|---|---|--:|--:|\n"
        for t in cadena(exp):
            if t["nivel"] > 1:
                dueno, empresa = (ui.md(nombre_corto(exp, socio_por_id(exp, x["socio"]))) for x in (t, t["previo"]))
                filas += f"| {dueno} | {empresa} | {fmt(t['previo']['total'])}% × {fmt(t['parte']) or '¿?'}% | {fmt(t['total'])} |\n"
        st.markdown(filas)
        st.caption("Se multiplica en cada nivel. Si alguien llega por varios caminos, o además tiene acciones a su nombre, se suma. Con 10% o más se declara.")


def _empresa_socia(exp: dict, s: dict) -> None:
    """Datos de una empresa que está en medio. Van en el Excel de la cadena de titularidad."""
    sid = s["id"]
    x, y = st.columns([1.2, 2.4])
    with x:
        ui.texto(sid, "num_doc", "RUC" if s["es_residente"] else "Número tributario de su país", maximo=30)
    with y:
        ui.texto(sid, "nombres", "Razón social", maximo=150)
    ui.texto(sid, "domicilio", "Dirección", "Calle, número, distrito o localidad, provincia y código postal.", maximo=150)
    x, y, z = st.columns(3, vertical_alignment="bottom")
    with x:
        ui.si_no(sid, "es_residente", "Es empresa peruana")
    if not s["es_residente"]:
        with y:
            ui.lista(sid, "pais_residencia", "paises")
        with z:
            ui.lista(sid, "pais_origen", "paises", ayuda="Donde se constituyó. Déjalo vacío si es el mismo de residencia.")


def _duenos(exp: dict, s: dict, a: dict) -> None:
    """Quiénes son los dueños de la empresa socia y con qué porcentaje."""
    sid, nombre = s["id"], nombre_corto(exp, s)
    st.markdown(f"**Dueños de {ui.md(nombre)}**")
    if 0 < a["total"] < MINIMO:
        st.caption("Tiene menos de 10% de esta empresa: no hace falta poner a sus dueños, salvo que alguno también sea socio aquí.")
    elif not s["duenos"]:
        st.caption("SUNAT pide llegar a las personas. Agrega a cada dueño con su porcentaje; si uno es otra empresa, después agrega a los dueños de esa.")
    for d in list(s["duenos"]):
        dueno = socio_por_id(exp, d["socio"])
        x, y, z = st.columns([2.4, 1, .9], vertical_alignment="bottom")
        with x:
            if dueno["es_rep"]:
                st.text_input("Representante legal", value=nombre_corto(exp, dueno), disabled=True, key=ui.clave(f"{sid}>{dueno['id']}", "rep"))
            else:
                ui.texto(dueno["id"], "nombres", "Razón social" if dueno["es_empresa"] else "Nombres y apellidos", maximo=150, sitio=sid)
        with y:
            ui.numero(f"{sid}>{dueno['id']}", "porcentaje", "% que tiene", f"Su parte de {nombre}, no de esta empresa.")
        with z, st.popover("Quitar", icon=":material/delete:"):
            st.write(ui.md(f"¿Quitar a {nombre_corto(exp, dueno)} de los dueños de {nombre}?"))
            if st.button("Sí, quitar", key=f"qd.{exp['id']}.{sid}.{dueno['id']}", type="primary"):
                quitar_dueno(exp, sid, dueno["id"])
                _hecho(f"Quitó a un dueño de {nombre}")
    suma = sum(d["porcentaje"] or 0 for d in s["duenos"])
    if s["duenos"]:
        st.caption(f"Suman {fmt(suma)}%." + (" Falta completar a los demás dueños." if sid in sin_resolver(exp) else "") + " Los demás datos de cada uno van en su ficha, más abajo.")
    if s["es_residente"] and not (0 < a["total"] < MINIMO):
        _traer_duenos(exp, s)
    conocidos = pueden_ser_duenos(exp, sid)
    x, y = st.columns(2)
    if x.button("Agregar persona", key=f"dp.{exp['id']}.{sid}", icon=":material/person_add:", width="stretch"):
        agregar_dueno(exp, sid)
        _hecho(f"Agregó un dueño de {nombre}")
    if y.button("Agregar otra empresa", key=f"de.{exp['id']}.{sid}", icon=":material/domain:", width="stretch"):
        agregar_dueno(exp, sid, es_empresa=True)
        _hecho(f"Agregó una empresa dueña de {nombre}")
    if conocidos:
        with st.popover("Alguien que ya está en este expediente", icon=":material/group:"):
            opciones = {c["id"]: nombre_corto(exp, c) for c in conocidos}
            elegido = st.selectbox("¿Quién también es dueño?", list(opciones), format_func=opciones.get, index=None, placeholder="Elegir",
                                   key=f"dc.{exp['id']}.{st.session_state.vuelta}.{sid}")
            if st.button("Agregar", key=f"dca.{exp['id']}.{sid}", disabled=not elegido):
                agregar_dueno(exp, sid, sid=elegido)
                _hecho(f"Agregó un dueño de {nombre}")


def _traer_duenos(exp: dict, s: dict) -> None:
    """La empresa socia ya declaró o también es cliente: sus dueños no se escriben de nuevo."""
    sid, nombre = s["id"], nombre_corto(exp, s)
    k = f"td.{exp['id']}.{st.session_state.vuelta}.{sid}"
    if aviso := st.session_state.pop(f"traido.{sid}", None):
        (st.success if aviso[0] else st.warning)(ui.md(aviso[1]))
    with st.popover("¿Ya declaró su beneficiario final? Trae sus datos", icon=":material/download:", width="stretch", key=f"{k}.pop"):
        st.markdown("**Con su Excel FV 3800.** Sube el Excel lleno de esa declaración. Los archivos CT y GE no sirven: SUNAT los cifra.")
        archivo = st.file_uploader("Excel FV 3800", type=["xlsm", "xlsx", "zip"], key=f"{k}.xls", label_visibility="collapsed")
        st.markdown("**Si también está en esta app,** no hace falta el Excel.")
        buscar = st.button("Traer de su ficha en la app", key=f"{k}.app", icon=":material/search:", disabled=not s["num_doc"])
    if archivo:
        _aviso_de_traer(sid, *_duenos_del_excel(exp, s, archivo.name, archivo.getvalue()))
    if buscar:
        ruc = plano_doc(s["num_doc"])
        otro = next((f["datos"] for f in sesion.otros() if f["datos"]["empresa"]["ruc"] == ruc), None)
        if not otro or not accionistas(otro):
            _aviso_de_traer(sid, False, f"{nombre} no está en la app{' con sus socios' if otro else ''}. Sube su Excel o agrega a sus dueños.")
        traer_duenos(exp, sid, otro)
        _aviso_de_traer(sid, True, f"Se tomaron los dueños de {nombre} desde su expediente. Confirma que siguen siendo los mismos.")


def _duenos_del_excel(exp: dict, s: dict, archivo: str, datos: bytes) -> tuple[bool, str]:
    nombre = nombre_corto(exp, s)
    try:
        leidos = [x for x in carga.leer_archivos([(archivo, datos)]) if x["lectura"]["tipo"] == "excel_3800" and x["lectura"].get("empresa")]
    except ValueError as e:
        return False, str(e)
    if not leidos:
        return False, "Ese archivo no es un Excel FV 3800 con datos."
    suyos = [x for x in leidos if (empresa_socia_de(exp, x["lectura"]) or {}).get("id") == s["id"]]
    if not suyos:
        e = leidos[0]["lectura"]["empresa"]
        return False, f"Ese Excel es de {e.get('razon_social', 'otra empresa')} (RUC {e.get('ruc', '')}) y aquí se espera el de {nombre}"
    anotados = carga.aplicar(exp, suyos)
    if not anotados:
        return False, "Ese Excel ya estaba leído."
    return True, " ".join([f"Se tomó: {'; '.join(t for d in anotados for t in d['tomado'])}.", *(x for d in anotados for x in d["avisos"])])


def _aviso_de_traer(sid: str, bien: bool, texto: str) -> None:
    st.session_state[f"traido.{sid}"] = (bien, texto)
    if bien:
        _hecho("Trajo a los dueños de una empresa socia")
    sesion.refrescar()
    st.rerun()


def _hecho(accion: str) -> None:
    sesion.cambio(accion)
    sesion.refrescar()
    st.rerun()


def _firma(sid: str, a, b) -> None:
    """Las dos fechas posibles de la última columna del Excel. Basta con una."""
    with a:
        ui.fecha(sid, "fecha_formato", ayuda="Cuándo entregó a la empresa su formato firmado. " + ui.EXPLICA["formato"])
    with b:
        ui.fecha(sid, "fecha_comunicado", ayuda=ui.EXPLICA["comunicado"])


def _detras(exp: dict, s: dict, a: dict) -> None:
    """Persona que solo participa a través de una empresa socia: no tiene acciones a su nombre."""
    x, y, z = st.columns(3)
    with x:
        ui.lista(s["id"], "relacion", "relacion", ayuda="Qué es en la empresa que declara. Si no tiene cargo ahí, «Tercero No Vinculado» u «Otros».")
    _firma(s["id"], y, z)
    if a["califica"] and a["cadena"]:
        v = valores_por_cadena(exp, s["id"])
        st.caption(f"En el Excel sale como «Indirecta Cadena de Titularidad», con {fmt(a['cadena'])}% y {ui.con_miles(v['acciones']) or '0'} "
                   f"{nombre_valores(v['tipo_valor']).lower()}: la parte que le toca de las que tiene la empresa socia. SUNAT no explica cómo llenar esa columna; "
                   "es el criterio de la app y se puede cambiar en el Excel antes de generar los archivos.")
    _parientes(exp, s, a)


def _socio(exp: dict, s: dict, a: dict) -> None:
    sid = s["id"]
    if s["es_empresa"]:
        _empresa_socia(exp, s)
    elif s["es_rep"]:
        st.caption("Es el representante legal: sus datos personales están arriba.")
    else:
        _persona(sid, con_relacion=False)
    if not s["es_empresa"]:
        _familia(exp, s, a)
    if s["detras"]:
        if s["es_empresa"]:
            _duenos(exp, s, a)
        else:
            _detras(exp, s, a)
        return
    if s["sin_acciones"]:
        _solo_pareja(exp, s)
        return
    if exp["empresa"]["tipo"] == "EIRL" and not s["acciones"]:
        st.caption("Una E.I.R.L. no tiene acciones. Lo práctico es poner como derechos el capital de la escritura, con valor nominal de S/ 1. "
                   "Va en el formato que firma el titular; el formulario simplificado no lo pide.")
    x, y, z = st.columns(3)
    with x:
        ui.numero(sid, "acciones", nombre_valores(s["tipo_valor"]),
                  "En una E.I.R.L., el capital en soles." if exp["empresa"]["tipo"] == "EIRL" else "Cuántas tiene.")
    with y:
        ui.numero(sid, "valor_nominal", "Valor nominal (S/)", ui.EXPLICA["valor_nominal"])
    with z:
        if (s["acciones"] or 0) > 0:
            st.text_input("Porcentaje", value=fmt(a["directo"]), disabled=True, key=ui.clave(sid, f"pct.{fmt(a['directo'])}"), help="Sale de las acciones de todos los socios.")
        else:
            ui.numero(sid, "porcentaje", ayuda="Úsalo solo si no sabes el número de acciones.")
    if s["es_empresa"]:
        x, y, z = st.columns(3)
        with x:
            ui.fecha(sid, "fecha_cierta", ayuda="Desde cuándo es dueña de esas acciones. " + ui.EXPLICA["fecha_cierta"])
        with y:
            ui.texto(sid, "tipo_acciones", ayuda=ui.EXPLICA["tipo_acciones"], maximo=30)
        with z:
            ui.lista(sid, "custodia", "paises", ayuda=ui.EXPLICA["custodia"])
        _duenos(exp, s, a)
        _quitar(exp, s, "Quitar esta empresa")
        return
    x, y, z = st.columns(3)
    with x:
        ui.fecha(sid, "fecha_cierta", ayuda=ui.EXPLICA["fecha_cierta"])
    _firma(sid, y, z)
    w, x, y, z = st.columns([1, .85, 1.5, .85])
    with w:
        ui.lista(sid, "relacion", "relacion", "Relación", ayuda="Qué es en la empresa. La app propone accionista en S.A. y S.A.C., socio en S.R.L. y titular en E.I.R.L.")
    with x:
        ui.lista(sid, "tipo_valor", "tipo_valor")
    with y:
        ui.texto(sid, "tipo_acciones", ayuda=ui.EXPLICA["tipo_acciones"], maximo=30)
    with z:
        ui.lista(sid, "custodia", "paises", ayuda=ui.EXPLICA["custodia"])
    if len(exp["socios"]) == 1:
        _quitar(exp, s)
        return
    x, y, _ = st.columns([1.5, 1, 1])
    with x:
        _parientes(exp, s, a)
    with y:
        _quitar(exp, s)


def _solo_pareja(exp: dict, s: dict) -> None:
    """Ficha de la pareja que se declara por propiedad indirecta: no tiene acciones propias."""
    w, x, y, z = st.columns(4, vertical_alignment="bottom")
    with w:
        ui.lista(s["id"], "relacion", "relacion", ayuda="Qué es en la empresa. Si no tiene cargo ni acciones, «Tercero No Vinculado» u «Otros».")
    _firma(s["id"], x, y)
    with z:
        _quitar(exp, s)
    st.caption("No tiene acciones a su nombre. En el Excel sale con las acciones de su pareja, como propiedad indirecta por parentesco.")


def _declarar_pareja(exp: dict, s: dict) -> None:
    """¿Se declara también a la pareja que no es socia? La norma se puede leer de las dos maneras; decide el contador."""
    if pareja_es_socia(exp, s) or s["sin_acciones"]:
        return
    if pareja_declarada(exp, s):
        st.caption("Su pareja también se declara, por propiedad indirecta. Tiene su propia ficha en esta lista.")
        return
    with st.popover("¿Se declara también a su pareja?", icon=":material/family_restroom:"):
        st.markdown("**Lo que siempre va:** su documento y el régimen patrimonial, dentro de los datos del socio.")
        st.markdown(f"**Lo que es criterio del contador:** declararla además como otro beneficiario final. El {enlace('reglamento')} presume propiedad indirecta "
                    "a través del cónyuge o conviviente, pero SUNAT no explica el caso de quien no tiene acciones a su nombre. La app no la agrega sola.")
        st.markdown("Si la declaras, habrá más de un beneficiario final: se usa el Excel, no el formulario simplificado, y la pareja también firma su propio formato.")
        if st.button("Declararla también", key=f"decl.{exp['id']}.{st.session_state.vuelta}.{s['id']}", icon=":material/person_add:"):
            declarar_pareja(exp, s["id"])
            sesion.cambio(f"Decidió declarar también a la pareja de {nombre_corto(exp, s)}")
            sesion.refrescar()
            st.rerun()


def _familia(exp: dict, s: dict, a: dict) -> None:
    x, y, z = st.columns(3)
    with x:
        ui.lista(s["id"], "estado_civil", "estado_civil", ayuda="Si no están casados pero conviven como pareja: «Unión de Hecho». " + ui.EXPLICA["union"])
    if s["estado_civil"] in CIVIL_CON_PAREJA:
        with y:
            ui.texto(s["id"], "doc_conyuge", "Documento de la pareja", maximo=15)
        with z:
            ui.lista(s["id"], "regimen", "regimen", solo=["03"] if s["estado_civil"] == "05" else ["01", "02"],
                     ayuda="Al casarse rige la sociedad de gananciales, salvo que hayan elegido separación de patrimonios por escritura pública inscrita.")
        with st.expander("¿Qué régimen elijo?"):
            st.markdown(f"- **Sociedad de Gananciales:** {ui.EXPLICA['gananciales']}\n- **Separación de Patrimonios:** {ui.EXPLICA['separacion']}\n"
                        f"- **Unión de Hecho:** {ui.EXPLICA['union']}")
            st.caption("Unión de Hecho no es para casados. Si es el caso, elige primero «Unión de Hecho» en Estado civil.")
        x, y = st.columns([2, 1])
        with x:
            ui.texto(s["id"], "conyuge", "Nombre de la pareja", "Solo para el formato que firma. El Excel no lo pide.")
        with y:
            ui.fecha(s["id"], "regimen_desde", "Fecha de la unión de hecho" if s["estado_civil"] == "05" else "Fecha del matrimonio",
                     "Solo para el formato que firma, en «Desde» del régimen patrimonial. Si no la tienes, sale en blanco para escribirla a mano. "
                     "Con separación de patrimonios, pon desde cuándo rige.")
        if not s["regimen_desde"] and (suya := desde_regimen(exp, s)):
            st.caption(f"En su formato saldrá {corta(suya)}, la fecha que tiene su pareja.")
        if a["califica"] and s["doc_conyuge"]:
            _declarar_pareja(exp, s)


def _parientes(exp: dict, s: dict, a: dict) -> None:
    """Parentesco con otros socios: sus porcentajes se suman para llegar a 10%."""
    otros = [t for t in exp["socios"] if t["id"] != s["id"] and not t["es_empresa"]]
    s["parientes"] = [p for p in s["parientes"] if socio_por_id(exp, p["socio"])]
    if not otros:
        return
    with st.popover(f"Parientes entre los socios{': ' + str(len(s['parientes'])) if s['parientes'] else ''}", icon=":material/family_restroom:"):
        st.markdown("Si es cónyuge, conviviente o pariente de otro socio, SUNAT suma sus porcentajes para ver si llega a 10%. "
                    "Cuenta hasta hermanos, abuelos y nietos, y los padres e hijos de la pareja. Los cuñados no.")
        for t in otros:
            quien, otro = nombre_corto(exp, s), nombre_corto(exp, t)
            opciones = {"": "No son parientes", "01": "Padre", "02": "Madre", "HP": f"Hijo(a) ({quien} es el padre)", "HM": f"Hijo(a) ({quien} es la madre)"}
            opciones |= {c: nombre_parentesco(c) for c in ("08", "03", "04", "05", "06", "07", "YN", "PP")}
            actual = next((p for p in s["parientes"] if p["socio"] == t["id"]), None)
            k = f"par.{exp['id']}.{st.session_state.vuelta}.{s['id']}.{t['id']}"
            elegido = st.selectbox(ui.md(f"¿Qué es {otro} de {quien}?"), list(opciones), key=k, format_func=opciones.get,
                                   index=list(opciones).index(actual["relacion"]) if actual and actual["relacion"] in opciones else 0)
            if elegido != (actual["relacion"] if actual else ""):
                marcar_pariente(exp, s["id"], t["id"], elegido)
                sesion.cambio(f"Indicó parentesco entre {quien} y {otro}")
                sesion.refrescar()
                st.rerun()
            if actual and actual["relacion"] in FUERA_DE_LISTA:
                st.caption("Ese vínculo no está en la lista de SUNAT, así que no se puede agregar su fila. El porcentaje igual se suma para ver si llega a 10%.")
            elif actual:
                fila = st.checkbox("Agregar la fila «Indirecta Parentesco» en el Excel", value=actual["fila"], key=f"{k}.fila")
                if fila != actual["fila"]:
                    actual["fila"] = fila
                    sesion.cambio()
                    st.rerun()
        st.caption("Basta indicarlo en una ficha: la app lo anota también en la otra. Con menos de 10% directo, la fila se agrega sola porque de ella depende que "
                   f"califique. Con 10% o más es criterio del contador: SUNAT pide declarar por separado la propiedad directa y la indirecta ({enlace('preguntas')}), "
                   "pero no explica este caso.")


def _quitar(exp: dict, s: dict, rotulo: str = "Quitar") -> None:
    with st.popover(rotulo, icon=":material/delete:"):
        st.write(ui.md(f"¿Quitar a {nombre_corto(exp, s)} de los socios?"))
        if st.button("Sí, quitar", key=f"quitar.{exp['id']}.{s['id']}", type="primary"):
            nombre = nombre_corto(exp, s)
            quitar_socio(exp, s["id"])
            sesion.cambio(f"Quitó a {nombre}")
            sesion.refrescar()
            st.rerun()
