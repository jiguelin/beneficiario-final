"""PDF que acompañan la declaración: el formato que firma cada beneficiario y la hoja de sustento."""
from __future__ import annotations

import io
from datetime import date

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .modelo import (analizar, cadena, cambios, datos_socio, desde_regimen, falta_su_firma, fmt, forma_de_presentar, foto, lleva_cadena, nombre_corto,
                     nombre_parentesco, pais_origen, pareja_declarada, pareja_es_socia, plano_doc, socio_por_id, titulo, tramos_a_declarar, valores_por_cadena)
from .parametros import CATALOGOS, FUENTES
from .reglas import ETIQUETA_SUMA, calcular_ingresos, corta, corte, estado_plazo, larga, nombre_periodo, un_punto

AZUL, GRIS, LINEA = colors.HexColor("#1e3a5f"), colors.HexColor("#f1f4f8"), colors.HexColor("#c5ced9")
ANCHO = A4[0] - 36 * mm
NORMAL = ParagraphStyle("normal", fontName="Helvetica", fontSize=9, leading=11.5)
CHICO = ParagraphStyle("chico", parent=NORMAL, fontSize=7.5, leading=9.5, textColor=colors.HexColor("#44505f"))
TITULO = ParagraphStyle("titulo", fontName="Helvetica-Bold", fontSize=11.5, leading=15, alignment=TA_CENTER, textColor=AZUL)
SUBTITULO = ParagraphStyle("subtitulo", parent=CHICO, alignment=TA_CENTER, spaceAfter=6)
SECCION = ParagraphStyle("seccion", fontName="Helvetica-Bold", fontSize=9.5, leading=12, textColor=colors.white)
APARTADO = ParagraphStyle("apartado", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=AZUL, spaceBefore=9, spaceAfter=3)
NEGRITA = ParagraphStyle("negrita", parent=NORMAL, fontName="Helvetica-Bold", fontSize=8.5)
CENTRO = ParagraphStyle("centro", parent=NORMAL, alignment=TA_CENTER)


def esc(texto) -> str:
    return un_punto(texto).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def P(texto, estilo=NORMAL) -> Paragraph:
    return Paragraph(texto, estilo)


def casilla(marcada: bool) -> str:
    return '<font face="Helvetica-Bold">[X]</font>' if marcada else "[&nbsp;&nbsp;]"


def _banda(texto: str) -> Table:
    t = Table([[P(esc(texto), SECCION)]], colWidths=[ANCHO])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), AZUL), ("LEFTPADDING", (0, 0), (-1, -1), 6),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def _tabla(filas: list[list], anchos: list[float], encabezado: bool = False) -> Table:
    t = Table([[c if isinstance(c, Paragraph) else P(esc(c), NEGRITA if encabezado and i == 0 else NORMAL) for c in f]
               for i, f in enumerate(filas)], colWidths=[a * ANCHO for a in anchos],
              repeatRows=1 if encabezado else 0)
    estilo = [("GRID", (0, 0), (-1, -1), 0.5, LINEA), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
              ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("LEFTPADDING", (0, 0), (-1, -1), 5)]
    estilo.append(("BACKGROUND", (0, 0), (-1, 0), GRIS) if encabezado else ("BACKGROUND", (0, 0), (0, -1), GRIS))
    t.setStyle(TableStyle(estilo))
    return t


def _armar(piezas: list, nombre: str, pie: str) -> bytes:
    salida = io.BytesIO()

    class ConTotal(Canvas):
        """Pone «Página 1 de 2»: el total recién se sabe al terminar."""

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.hojas = []

        def showPage(self):
            self.hojas.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            for hoja in self.hojas:
                self.__dict__.update(hoja)
                self.setFont("Helvetica", 7.5)
                self.setFillColor(colors.HexColor("#44505f"))
                self.drawString(18 * mm, 10 * mm, pie[:120])
                self.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Página {self._pageNumber} de {len(self.hojas)}")
                super().showPage()
            super().save()

    doc = SimpleDocTemplate(salida, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=14 * mm, bottomMargin=17 * mm,
                            title=nombre, author="Contadeus")
    doc.build(piezas, canvasmaker=ConTotal)
    return salida.getvalue()


# ── Formato del beneficiario final (anexo del D.S. 003-2019-EF) ───────────────
def _pais(codigo: str) -> str:
    return "PERÚ" if codigo == "PE" else CATALOGOS["paises"].get(codigo, codigo).strip()


def formato_bf(exp: dict, socio: dict) -> bytes:
    d, e = datos_socio(exp, socio), exp["empresa"]
    analisis = analizar(exp)
    yo = next(a for a in analisis if a["socio"]["id"] == socio["id"])
    tipo, civil, regimen = d["tipo_doc"], socio["estado_civil"], socio["regimen"]
    parientes = [(p, socio_por_id(exp, p["socio"])) for p in socio["parientes"] if socio_por_id(exp, p["socio"])]
    familia = bool(parientes) and yo["familia"] > 0
    indirecta, llega = familia or bool(yo["cadena"]), yo["total"] + yo["familia"] >= 10
    por_quien = ["a) " + f"{esc(datos_socio(exp, t)['nombres'].upper())}: {esc(nombre_parentesco(p['relacion']))}, documento {esc(datos_socio(exp, t)['num_doc'])}"
                 for p, t in parientes] if familia else []
    caminos = [t["camino"] for t in cadena(exp) if t["nivel"] > 1 and t["socio"] == socio["id"]]
    medio = {i for c in caminos for i in c[:-1]}
    por_quien += ["b) Persona jurídica: " + esc(s["nombres"].upper()) for s in exp["socios"] if s["id"] in medio]
    marca = lambda opciones, actual: "&nbsp;&nbsp; ".join(f"{casilla(actual == c)} {n}" for c, n in opciones)
    raya = "_" * 14
    ayuda = lambda texto: f'<font size="7.5" color="#44505f">{texto}</font>'
    dato = lambda valor: valor or P("_" * 34)  # lo que falta se ve como espacio para escribir
    civil_sabido = civil not in ("02", "05") and bool(civil)
    piezas = [
        P("FORMATO DE LA PERSONA NATURAL QUE CALIFICA COMO BENEFICIARIO FINAL", TITULO),
        P("Literal a) del párrafo 7.1 del artículo 7 del Reglamento del Decreto Legislativo N.° 1372 (D.S. 003-2019-EF)", SUBTITULO),
        _tabla([["Fecha del formato", corta(socio["fecha_formato"]) or P(f"{'_' * 5} / {'_' * 5} / {'_' * 8}")],
                ["Persona jurídica a la que se entrega", f"{e['razon_social']}, RUC {e['ruc']}"],
                ["Condición de beneficiario final",
                 P(f"{casilla(True)} Por propiedad: tiene 10% o más del capital {ayuda('(PPNN - PPJJ, literal a)')}<br/>"
                   f"{casilla(False)} Por control de la empresa {ayuda('(PPNN - PPJJ, literal b)')}<br/>"
                   f"{casilla(False)} Por ocupar el puesto administrativo superior {ayuda('(PPNN - PPJJ, literal c)')}<br/>"
                   f"{casilla(False)} De un ente jurídico {ayuda('(PPNN - Ente jurídico)')}")]], [.32, .68]),
        Spacer(1, 6), _banda("1. Datos de identificación de la persona natural"),
        _tabla([
            ["a) Nombres y apellidos completos", dato(d["nombres"].upper())],
            ["b) País de residencia", "PERÚ" if d["es_residente"] else dato(_pais(d["pais_residencia"]))],
            ["c) Fecha de nacimiento", dato(corta(d["nacimiento"]))],
            ["d) Nacionalidad", dato(_pais(d["nacionalidad"]))],
            ["e) Documento de identidad", P(marca([("01", "DNI"), ("04", "Carné de extranjería"), ("07", "Pasaporte")], tipo) +
                                            f"<br/>Número: {esc(d['num_doc'] if tipo in ('01', '04', '07') else '') or raya}")],
            ["f) NIT, si es extranjero", d["num_doc"] if tipo in ("08", "09") else "No corresponde" if d["es_residente"] and d["nacionalidad"] == "PE" else P(f"{raya}  {ayuda('(solo si tiene)')}")],
            ["g) RUC, si lo tiene", d["num_doc"] if tipo == "06" else P(f"{raya}  {ayuda('(solo si tiene)')}")],
            ["h) Estado civil", P(marca([("01", "Soltero/a"), ("02", "Casado/a"), ("04", "Divorciado/a"), ("03", "Viudo/a"), ("05", "Unión de hecho")], civil))],
            ["i) Cónyuge o pareja de unión de hecho", "No corresponde" if civil_sabido else dato(socio["conyuge"].upper())],
            ["j) Documento del cónyuge o pareja", "No corresponde" if civil_sabido else dato(socio["doc_conyuge"])],
            ["k) Régimen patrimonial", "No corresponde" if civil_sabido else P(marca([("01", "Sociedad de gananciales"), ("02", "Separación de patrimonios"), ("03", "Unión de hecho")], regimen) +
                                        (f"<br/>Desde: {corta(desde_regimen(exp, socio))}" if desde_regimen(exp, socio) else
                                         f"<br/>Desde: {'_' * 5} / {'_' * 5} / {'_' * 8}  " + ayuda({"01": "normalmente, la fecha del matrimonio", "02": "cuando empezó la separación",
                                                                     "03": "cuando empezó la unión de hecho"}.get(regimen, "en gananciales, normalmente la del matrimonio"))))],
            ["l) Relación con la persona jurídica", dato(CATALOGOS["relacion"].get(socio["relacion"], ""))],
            ["m) Correo electrónico y teléfono", P(f"{esc(d['correo']) or '_' * 28} &nbsp;&nbsp;/&nbsp;&nbsp; {esc(d['telefono']) or raya}")],
            ["n) Dirección", dato(d["domicilio"])]], [.32, .68]),
        Spacer(1, 6),
        KeepTogether([_banda("2. Beneficiario final por propiedad directa"),
                      _tabla([["Número de acciones, participaciones o derechos", "% de participación", "Valor nominal de cada una (S/)", "Tipo de acciones", "Fecha cierta: desde cuándo las tiene",
                               "Lugar de depósito o custodia"],
                              ["No corresponde", "", "", "", "", ""] if not yo["directo"] else
                              [fmt(socio["acciones"]), f"{fmt(yo['directo'])}%", fmt(socio["valor_nominal"]), socio["tipo_acciones"],
                               corta(socio["fecha_cierta"]), _pais(socio["custodia"])]], [.2, .15, .13, .2, .14, .18], True)]),
        PageBreak(),  # la firma queda en una hoja con contenido y ninguna sección se corta
        KeepTogether([
            _banda("3. Beneficiario final por propiedad indirecta"),
            _tabla([["¿Posee indirectamente, a través de otras personas, 10% o más del capital?",
                     P(f"{casilla(indirecta and llega)} SÍ&nbsp;&nbsp;&nbsp;&nbsp; {casilla(not (indirecta and llega))} NO")],
                    ["3.1 A través de quién", P("<br/>".join(por_quien)) if indirecta else "No corresponde"]], [.42, .58]),
            Spacer(1, 3), P("3.2.1 Personas que conforman el capital de la persona jurídica", CHICO), Spacer(1, 2),
            _tabla([["N.°", "Fecha cierta", "Nombres y apellidos, o razón social", "Valor nominal total (S/)", "% directo", "¿Es beneficiario final?"]] +
                   [[str(i + 1), corta(a["socio"]["fecha_cierta"]), datos_socio(exp, a["socio"])["nombres"].upper(),
                     f"{(a['socio']['acciones'] or 0) * (a['socio']['valor_nominal'] or 0):,.2f}", f"{fmt(a['directo'])}%", "Sí" if a["califica"] else "No"]
                    for i, a in enumerate(x for x in analisis if not x["socio"]["sin_acciones"] and not x["socio"]["detras"])], [.06, .14, .38, .16, .11, .15], True),
            Spacer(1, 3), P("3.2.2 Cadena de titularidad y 3.3 Datos de personas jurídicas intermediarias" + (":" if caminos else ": no corresponde."), CHICO)]),
        *_cadena_del_formato(exp, socio["id"], medio),
        KeepTogether([Spacer(1, 6), _banda("4. Beneficiario final por control"), _tabla([["Tipo de control", "No corresponde"]], [.32, .68])]),
        KeepTogether([Spacer(1, 6), _banda("5. Beneficiario final de un ente jurídico"), _tabla([["Calidad que ostenta", "No corresponde"]], [.32, .68])]),
        KeepTogether([Spacer(1, 40), P("_" * 46, CENTRO), P("Firma del beneficiario final", CENTRO),
                      P(f"{esc(d['nombres'].upper())}<br/>N.° de documento: {esc(d['num_doc'])}", CENTRO), Spacer(1, 10),
                      P("La firma se certifica ante notario o cónsul, salvo que se use otro medio que permita identificar con certeza a quien firma. "
                        "La empresa conserva este formato; no se envía a SUNAT.", CHICO)]),
    ]
    return _armar(piezas, f"Formato de beneficiario final - {d['nombres'].title()}", f"{e['razon_social']} - RUC {e['ruc']}")


def comunicacion(exp: dict, socio: dict) -> bytes:
    """Carta en que la empresa le pide su formato al beneficiario, con cargo de recepción. Su fecha es la que admite SUNAT si aún no firma."""
    d, e, rep = datos_socio(exp, socio), exp["empresa"], exp["representante"]
    fecha = corta(socio["fecha_comunicado"]) or f"{'_' * 5} / {'_' * 5} / {'_' * 8}"
    ante = "notario" if d["es_residente"] else "notario o, si está fuera del Perú, en el consulado peruano"
    aire, firma = Spacer(1, 8), lambda *lineas: [Spacer(1, 42), P("_" * 46, CENTRO)] + [P(x, CENTRO) for x in lineas]
    return _armar([
        P("COMUNICACIÓN AL BENEFICIARIO FINAL", TITULO),
        P("Literal b) del párrafo 7.1 del artículo 7 del Reglamento del Decreto Legislativo N.° 1372 (D.S. 003-2019-EF)", SUBTITULO),
        _tabla([["Fecha", P(fecha)], ["Para", f"{d['nombres'].upper()}, documento {d['num_doc']}"], ["Domicilio", d["domicilio"] or P("_" * 34)],
                ["De", f"{e['razon_social']}, RUC {e['ruc']}"]], [.2, .8]), aire,
        P("De nuestra consideración:"), aire,
        P("Según la información de la empresa, usted califica como su beneficiario final, porque posee 10% o más de su capital, directa o indirectamente. "
          "Por eso le pedimos que nos entregue lo antes posible:"), aire,
        P(f"1. El «Formato de la persona natural que califica como beneficiario final», que va adjunto, completo y con su firma certificada ante {ante}."), Spacer(1, 4),
        P("2. Copia de los documentos que sustentan esos datos, como su documento de identidad y la escritura o transferencia por la que adquirió su participación."), aire,
        P("Revise los datos del formato y avísenos si alguno no es correcto. La empresa debe informar a SUNAT quiénes son sus beneficiarios finales, "
          "aunque el formato todavía no se haya entregado (literal c del mismo párrafo)."), aire,
        P("Si más adelante cambia alguno de esos datos, debe informarlo a la empresa dentro de los 30 días hábiles siguientes (párrafo 8.4 del artículo 8)."), aire,
        P("Atentamente,"),
        KeepTogether(firma(esc(rep["nombres"].upper()) or "Representante legal", "Representante legal", esc(e["razon_social"]))), Spacer(1, 22),
        KeepTogether([_banda("Cargo de recepción"), Spacer(1, 6), P("Recibí esta comunicación y el formato adjunto."), Spacer(1, 8),
                      P(f"Fecha de recepción: {'_' * 5} / {'_' * 5} / {'_' * 8}")] +
                     firma(esc(d["nombres"].upper()), f"N.° de documento: {esc(d['num_doc'])}") +
                     [Spacer(1, 8), P("La empresa conserva este cargo firmado; no se envía a SUNAT.", CHICO)])],
        f"Comunicación al beneficiario final - {d['nombres'].title()}", f"{e['razon_social']} - RUC {e['ruc']}")


def _cadena_del_formato(exp: dict, sid: str, medio: set[str]) -> list:
    """Secciones 3.2.2 y 3.3: por qué empresas llega y los datos de cada una."""
    tramos = cadena(exp)
    suyos = [t for t in tramos if t["nivel"] > 1 and t["socio"] == sid]
    if not suyos:
        return []
    van = {c[:n] for c in (t["camino"] for t in suyos) for n in range(1, len(c) + 1)}
    quien = lambda i: datos_socio(exp, socio_por_id(exp, i))["nombres"].upper()
    filas = [["Nivel", "Nombres y apellidos, o razón social", "Es dueño de", "% en esa empresa", "% en la que declara"]]
    filas += [[f"N - {t['nivel']}", quien(t["socio"]), quien(t["previo"]["socio"]) if t["previo"] else exp["empresa"]["razon_social"],
               f"{fmt(t['parte'])}%", f"{fmt(t['total'])}%"] for t in tramos if t["camino"] in van]
    empresas = [["Denominación o razón social", "País de origen", "País de residencia", "NIT o RUC", "Dirección"]]
    empresas += [[s["nombres"].upper(), _pais(pais_origen(s)), "PERÚ" if s["es_residente"] else _pais(s["pais_residencia"]), plano_doc(s["num_doc"]), s["domicilio"]]
                 for s in exp["socios"] if s["id"] in medio]
    return [Spacer(1, 3), _tabla(filas, [.09, .33, .3, .14, .14], True), Spacer(1, 4), _tabla(empresas, [.3, .13, .14, .17, .26], True)]


# ── Hoja de sustento ──────────────────────────────────────────────────────────
TIPO_DECLARACION = {"original": "Declaración original", "actualizacion": "Nueva declaración, por cambio de datos",
                    "sustitutoria": "Sustitutoria", "rectificatoria": "Rectificatoria"}


def hoja_sustento(exp: dict, toca: dict, alertas: list[dict], autor: str, hoy: date) -> bytes:
    e, periodo = exp["empresa"], toca["periodo"]
    plazo = estado_plazo(periodo, e["ruc"], hoy, exp["buen_contribuyente"], toca.get("limite"))
    dias = plazo["dias"]
    situacion = "En plazo" if dias is not None and dias >= 0 else f"Fuera de plazo por {-dias} día{'s' if dias != -1 else ''}"
    filas = [["Empresa", f"{e['razon_social']}, RUC {e['ruc']}"],
             ["Periodo declarado", f"{periodo} ({nombre_periodo(periodo)})"], ["Tipo", TIPO_DECLARACION.get(toca["tipo"], "")],
             ["Fecha de corte", f"{larga(corte(periodo))}. Se declara a los socios de ese día."],
             ["Vencimiento", f"{larga(plazo['vence'])}. {situacion} al {corta(hoy)}."]]
    forma = forma_de_presentar(exp)
    filas.append(["Cómo se presenta", f"{forma['titulo']}. {forma['motivo']}"])
    if exp["orden_anterior"] and toca["tipo"] in ("sustitutoria", "rectificatoria"):
        filas.append(["N.° de orden anterior", exp["orden_anterior"]])
    piezas = [P("Hoja de sustento", TITULO), P("Declaración de beneficiario final, Formulario Virtual 3800", SUBTITULO), _tabla(filas, [.24, .76]),
              P("Por qué ese periodo", APARTADO), P(esc(toca["motivo"]))]
    calculo = calcular_ingresos(exp["ingresos_2024"])
    if toca.get("monto") is not None and calculo["sumas"]:
        piezas += [Spacer(1, 4), _tabla([["Ingresos netos de 2024", "Monto (S/)", "Se usó"]] +
                                        [[ETIQUETA_SUMA[k], f"{v:,.2f}", "Sí" if k == calculo["usada"] else ""] for k, v in calculo["sumas"].items()],
                                        [.68, .2, .12], True),
                   P("La norma pide usar el monto mayor. Solo cuentan las declaraciones presentadas hasta el 31/10/2025.", CHICO)]
    if exp["periodo_manual"] and exp["motivo_manual"]:
        piezas.append(P(f"Periodo elegido a mano. Motivo: {esc(exp['motivo_manual'])}"))

    piezas += [P("Quiénes se declaran", APARTADO),
               _tabla([["Socio", "Acciones", "% total", "¿Se declara?", "Motivo"]] +
                      [[datos_socio(exp, a["socio"])["nombres"].title(), fmt(a["socio"]["acciones"]), fmt(a["total"]), "Sí" if a["califica"] else "No", a["motivo"]]
                       for a in analizar(exp)], [.32, .13, .12, .13, .30], True)]
    if lleva_cadena(exp):
        piezas += [P("Cómo se llega a las personas", APARTADO), P("El porcentaje se multiplica en cada nivel. Si alguien llega por varios caminos, se suman."), Spacer(1, 3),
                   _tabla([["Nivel", "Dueño", "De la empresa", "Cálculo", "% que se declara"]] +
                          [[f"N - {t['nivel']}", nombre_corto(exp, socio_por_id(exp, t["socio"])), nombre_corto(exp, socio_por_id(exp, t["previo"]["socio"])),
                            f"{fmt(t['previo']['total'])}% × {fmt(t['parte'])}%", f"{fmt(t['total'])}%"] for t in tramos_a_declarar(exp) if t["nivel"] > 1],
                          [.09, .29, .29, .18, .15], True)]
    criterios = []
    for a in analizar(exp):
        for p in a["socio"]["parientes"]:
            t = socio_por_id(exp, p["socio"])
            if t:
                criterios.append(f"{datos_socio(exp, a['socio'])['nombres'].title()} y {datos_socio(exp, t)['nombres'].title()}: "
                                 f"{(nombre_parentesco(p['relacion']) or 'parentesco').lower()}. " +
                                 ("Se agregó la fila de propiedad indirecta por parentesco." if p["fila"] else
                                  "No se agregó fila por parentesco: cada uno se declara por su propiedad directa."))
        s = a["socio"]
        if a["califica"] and a["cadena"]:
            v = valores_por_cadena(exp, s["id"])
            criterios.append(f"{nombre_corto(exp, s)} se declara por propiedad indirecta, cadena de titularidad, con {fmt(a['cadena'])}%. SUNAT no explica cómo llenar "
                             f"las acciones en ese caso: se puso la parte que le corresponde ({fmt(v['acciones'])}) de las acciones de la empresa socia, con el valor nominal, "
                             "la fecha cierta y la custodia de esas acciones.")
        if s in falta_su_firma(exp):
            criterios.append(f"{nombre_corto(exp, s)} aún no entregaba su formato firmado. Se consignó la fecha de la comunicación, {corta(s['fecha_comunicado'])}, "
                             "que el Excel de SUNAT admite en esa columna. Conservar la constancia de esa comunicación.")
        if a["califica"] and s["estado_civil"] in ("02", "05") and s["doc_conyuge"] and not s["sin_acciones"] and not pareja_es_socia(exp, s) \
                and not pareja_declarada(exp, s):
            criterios.append(f"La pareja de {datos_socio(exp, s)['nombres'].title()} no tiene acciones a su nombre. Se consigna su documento y el régimen "
                             "patrimonial en los datos del socio, y no se declara como otro beneficiario final.")
    lista = cambios(exp["declarado_antes"], foto(exp))
    for rotulo, textos in (("Criterios de esta declaración", criterios), ("Qué cambió desde la declaración anterior", lista),
                           ("Alertas revisadas por quien preparó", [h["texto"] for h in alertas])):
        if textos:
            piezas += [P(rotulo, APARTADO)] + [P("• " + esc(t)) for t in textos]
    documentos = [d for d in exp["documentos"] if d["tomado"]]
    mensuales = [d for d in documentos if d["tipo"] == "fv621"]
    if documentos:
        piezas += [P("Documentos usados", APARTADO)] + [P("• " + esc(d["nombre"])) for d in documentos if d["tipo"] not in ("fv621", "archivo_sunat")]
        if mensuales:
            piezas.append(P(f"• {len(mensuales)} declaraciones mensuales (FV 621)"))
    piezas += [P("Base legal", APARTADO)] + [P("• " + esc(FUENTES[k][0])) for k in ("tramos", "forma", "reglamento", "preguntas")]
    piezas += [Spacer(1, 10), P(f"Preparado por {esc(autor or 'sin nombre')} el {larga(hoy)}. Conservar 5 años junto con los formatos firmados.")]
    return _armar(piezas, f"Hoja de sustento - {titulo(exp)}", f"{titulo(exp)} - RUC {e['ruc']} - FV 3800 {periodo}")
