"""PDF inventados con la misma forma que los de SUNAT."""
import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet

P = getSampleStyleSheet()["Normal"]
RUC, RAZON = "20999999906", "EMPRESA DE EJEMPLO S.A.C."


def _tabla(filas, anchos):
    t = Table(filas, colWidths=anchos)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black), ("FONTSIZE", (0, 0), (-1, -1), 6.5), ("SPAN", (0, 0), (-1, 0))]))
    return t


def _armar(piezas) -> bytes:
    b = io.BytesIO()
    SimpleDocTemplate(b, pagesize=A4, leftMargin=30, rightMargin=30).build(piezas)
    return b.getvalue()


def ficha_ruc(buen_desde: str = "", socia_extranjera: bool = False) -> bytes:
    datos = [["Información General del Contribuyente", "", ""], ["Apellidos y Nombres ó Razón Social", ":", RAZON],
             ["Tipo de Contribuyente", ":", "39-SOCIEDAD ANONIMA CERRADA"], ["Fecha de Inscripción", ":", "10/05/2019"],
             ["Teléfono Móvil 1", ":", "1 - 900000001"], ["Correo Electrónico 1", ":", "EMPRESA@EJEMPLO.PE"]]
    rep = [["Representantes Legales", "", "", "", "", ""],
           ["Tipo y Número\nde Documento", "Apellidos y Nombres", "Cargo", "Fecha de\nNacimiento", "Fecha Desde", "Nro. Orden de\nRepresentación"],
           ["DOC. NACIONAL\nDE IDENTIDAD\n-70000001", "PRUEBA INVENTADA ANA", "GERENTE GENERAL", "12/03/1985", "30/04/2019", "-"],
           ["", "Dirección", "Ubigeo", "Teléfono", "Correo", ""],
           ["", "AV. INVENTADA 123", "LIMA LIMA MIRAFLORES", "15 -\n900000002", "ana@ejemplo.pe", ""]]
    enc = ["Tipo y\nNro.Doc.", "Apellidos y Nombres", "Vinculo", "Fecha de\nNacimiento", "Fecha Desde", "Origen", "Porcentaje"]
    vinc = [["Otras Personas Vinculadas"] + [""] * 6, enc,
            ["DOC.\nNACIONAL\n-70000001", "PRUEBA INVENTADA ANA", "SOCIO", "12/03/1985", "30/04/2019", "-", "95.000000000"], enc,
            ["DOC.\nNACIONAL\n-70000002", "MUESTRA EJEMPLO LUIS", "SOCIO", "01/07/1982", "30/04/2019", "-", "5.000000000"]]
    if socia_extranjera:  # como la escribe SUNAT cuando la socia es una empresa de otro país
        vinc = [vinc[0], enc, ["DOC.TRIB.\nNO.DOM.SIN.\nRUC\n-210000000019", "EMPRESA FICTICIA DEL SUR SRL", "SOCIO", "-", "19/09/2024", "-", "99.000000000"],
                ["", "País de Residencia", "País de Constitución", "", "", "", ""], ["", "URUGUAY", "-", "", "", "", ""], enc,
                ["DOC.\nNACIONAL\n-70000001", "PRUEBA INVENTADA ANA", "SOCIO", "12/03/1985", "30/04/2019", "-", "1.000000000"]]
    buen = [Paragraph(f"Incorporado al Régimen de Buenos Contribuyentes (D. Leg 912) a partir del {buen_desde}", P)] if buen_desde else []
    return _armar([Paragraph(f"FICHA RUC : {RUC}", P), Paragraph(RAZON, P), *buen, Spacer(1, 8), _tabla(datos, [200, 10, 320]), Spacer(1, 8),
                   _tabla(rep, [80, 130, 90, 70, 90, 75]), Spacer(1, 8), _tabla(vinc, [65, 130, 60, 65, 65, 45, 75])])


def fv621(periodo: str, presentada: str, ventas: float, netos: float, orden: str, clase: str = "Original") -> bytes:
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    c.setFont("Helvetica", 9)
    y = 800
    for linea in (f"PDT IGV - RENTA MENSUAL    RUC {RUC}", f"Razón Social {RAZON} Período {periodo}",
                  f"0621 Número de Orden {orden} Fecha de Presentación {presentada}", f"Tipo de Declaración {clase}"):
        c.drawString(40, y, linea)
        y -= 16
    for etiqueta, casilla, monto in (("Ventas netas", "100", ventas), ("Ventas netas Ley 31556", "154", None), ("Descuentos", "102", 100.0),
                                     ("Exportaciones", "127", None), ("Ingresos netos", "301", netos)):
        c.drawString(40, y, etiqueta)
        c.drawString(300, y, casilla)
        # una casilla vacía va seguida del número de la casilla siguiente
        c.drawString(330, y, f"{monto:,.2f}" if monto is not None else "155")
        y -= 16
    c.save()
    return b.getvalue()


def resumen_3800(orden="123456", periodo="2025/10", fecha="25/11/2025 10:08:49", archivos=()) -> bytes:
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    c.setFont("Helvetica", 10)
    for i, linea in enumerate(["Resumen", 'Sr. contribuyente en breve se le enviará la Constancia de Presentación al "Buzón Mensajes".',
                               f"Nro Orden: {orden}", "Nro Formulario: FV3800 - Beneficiario Final", f"RUC: {RUC}", f"Razón Social: {RAZON}",
                               f"Periodo: {periodo}", f"Fecha: {fecha}", *archivos]):
        c.drawString(40, 800 - 18 * i, linea)
    c.save()
    return b.getvalue()


def escaneo() -> bytes:
    """Un PDF sin texto, como una copia literal escaneada."""
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    c.rect(100, 100, 300, 500)
    c.save()
    return b.getvalue()


def constancia_3800(orden="123456", periodo="2026/07", fecha="09/09/2026 23:25") -> bytes:
    """Como la que llega al Buzón: los títulos y los datos se dibujan por separado, y el nombre del archivo se parte en dos líneas."""
    b, p = io.BytesIO(), periodo.replace("/", "")
    c = canvas.Canvas(b, pagesize=A4)
    c.setFont("Helvetica", 9)
    filas = [("Nro Orden", orden), ("Tipo de declaración", "Formulario Virtual"), ("Nro Formulario", "FV3800 - Beneficiario Final"), ("RUC", RUC), ("Razón Social", RAZON),
             ("Periodo", periodo), ("Fecha de Presentación", fecha)]
    for x, columna in ((40, [t for t, _ in filas]), (190, [":"] * len(filas)), (200, [d for _, d in filas])):
        for i, texto in enumerate(columna):
            c.drawString(x, 760 - 20 * i, texto)
    c.drawString(220, 800, "Constancia de Presentación")
    for i, (tipo, sigue, clase, hora) in enumerate((("Archivo de Control", "", "CT", "195629"), ("Archivo Plano", "General", "GE", "195633"))):
        y = 560 - 40 * i
        c.drawString(40, y, tipo), c.drawString(160, y, f"FV3800_{p}_{RUC}_{clase}_2"), c.drawString(360, y, "archivo de control"), c.drawString(500, y, "1")
        c.drawString(40, y - 12, sigue), c.drawString(160, y - 12, f"0260909_{hora}.zip")
    c.save()
    return b.getvalue()
