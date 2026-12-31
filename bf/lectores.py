"""Lectura de documentos con texto (SUNAT) y del Excel FV 3800. Aquí no interviene la IA."""
from __future__ import annotations

import csv
import hashlib
import io
import re
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET

import pdfplumber
import pypdfium2

from .modelo import codigo_pais, nombres_primero, parece_empresa, plano, relacion_cargo, relacion_socio, tipo_empresa
from .parametros import PARAMETROS
from .reglas import CASILLAS_710, CORTE_DECLARACIONES, RESTA_621, SUMA_621, a_fecha, corta

NOMBRES_TIPO = {
    "ficha_ruc": "Ficha RUC", "reporte": "Reporte tributario", "fv710": "Declaración anual (FV 710)",
    "fv621": "Declaración mensual (FV 621)", "envio_3800": "Envío del FV 3800", "excel_3800": "Excel FV 3800",
    "errores_3800": "Reporte de errores del Excel", "dni": "Documento de identidad", "copia_literal": "Copia literal",
    "escritura": "Escritura o testimonio", "matricula": "Matrícula de acciones o transferencia",
    "formato_bf": "Formato del beneficiario final", "utilitario": "Utilitario de SUNAT sin llenar",
    "archivo_sunat": "Archivo ya generado para SUNAT", "sin_uso": "No se usa en esta declaración", "escaneo": "Escaneo o foto",
    "nota": "Mensaje del cliente", "tabla_socios": "Hoja de socios y acciones", "acta_matrimonio": "Acta de matrimonio",
}

IMAGENES = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif")


# ── Abrir archivos y ZIP ──────────────────────────────────────────────────────
MAX_ARCHIVOS, MAX_POR_ARCHIVO, MAX_TOTAL = 600, 60_000_000, 700_000_000


def expandir(nombre: str, datos: bytes, carpeta: str = "", nivel: int = 0, usado: list | None = None) -> list[dict]:
    """Devuelve [{nombre, carpeta, datos}]. Abre los ZIP por dentro, con límites de tamaño."""
    usado = usado if usado is not None else [0, 0]
    base = nombre.rsplit("/", 1)[-1]
    if not base.lower().endswith(".zip") or nivel > 2:
        return [{"nombre": base, "carpeta": carpeta, "datos": datos}]
    if re.match(r"FV3800_\d{6}_\d{11}_(CT|GE)_", base) or es_utilitario(datos):
        return [{"nombre": base, "carpeta": carpeta, "datos": datos}]
    try:
        z = zipfile.ZipFile(io.BytesIO(datos))
    except zipfile.BadZipFile:
        return [{"nombre": base, "carpeta": carpeta, "datos": datos}]
    salida = []
    for info in z.infolist():
        ruta = info.filename.replace("\\", "/")
        hoja = ruta.rsplit("/", 1)[-1]
        if info.is_dir() or "__MACOSX" in ruta or hoja.startswith((".", "~$")) or hoja.lower().endswith(".exe"):
            continue
        usado[0] += 1
        usado[1] += info.file_size
        if usado[0] > MAX_ARCHIVOS or usado[1] > MAX_TOTAL:
            raise ValueError("El ZIP es demasiado grande. Súbelo por partes.")
        if info.file_size > MAX_POR_ARCHIVO:
            continue
        dentro = "/".join(x for x in (carpeta, PurePosixPath(base).stem, ruta.rsplit("/", 1)[0] if "/" in ruta else "") if x)
        salida += expandir(hoja, z.read(info), dentro, nivel + 1, usado)
    return salida


def es_utilitario(datos: bytes) -> bool:
    return hashlib.sha256(datos).hexdigest() in {u["sha256_zip"] for u in PARAMETROS["utilitarios"]}


# ── Reconocer el documento ────────────────────────────────────────────────────
def texto_rapido(datos: bytes, paginas: int = 3) -> tuple[str, int, int]:
    """Texto de las primeras páginas, número de páginas y promedio de letras por página."""
    pdf = pypdfium2.PdfDocument(datos)
    try:
        total = len(pdf)
        textos = [pdf[i].get_textpage().get_text_range() for i in range(min(total, paginas))]
    finally:
        pdf.close()
    return "\n".join(textos), total, sum(len(t) for t in textos) // max(1, len(textos))


def reconocer(nombre: str, datos: bytes) -> str:
    n = nombre.lower()
    if re.match(r"fv3800_\d{6}_\d{11}_(ct|ge)_", n):
        return "archivo_sunat"
    if n.endswith(".txt"):
        return "errores_3800" if "errores" in n else "sin_uso" if n.startswith("leeme") else "nota"
    if n.endswith((".xlsm", ".xlsx")):
        if "fv3800utilitario" in n or es_excel_3800(datos):
            return "excel_3800"
        return "sin_uso" if n.startswith("fv3800") else "tabla_socios"  # lo primero, el Excel de la cadena de titularidad
    if n.endswith((".ods", ".csv")):
        return "tabla_socios"
    if n.endswith(".zip"):
        return "utilitario" if es_utilitario(datos) else "sin_uso"
    if n.endswith(IMAGENES):
        return "escaneo"
    if not n.endswith(".pdf"):
        return "sin_uso"
    texto, _, letras = texto_rapido(datos)
    t = plano(texto)
    if "FICHA RUC" in t and "INFORMACION GENERAL DEL CONTRIBUYENTE" in t:
        return "ficha_ruc"
    if "REPORTE TRIBUTARIO" in t and "REGISTRO UNICO DE CONTRIBUYENTES" in t:
        return "reporte"
    if "FV3800" in t.replace(" ", "") and ("NRO ORDEN" in t or "NUMERO DE ORDEN" in t or "CONSTANCIA" in t):
        return "envio_3800"
    if "FORMULARIO 710" in t or re.search(r"FORMULARIO\s*-?\s*0710", t):
        return "fv710"
    if re.search(r"IGV\s*-?\s*RENTA MENSUAL", t) and "0621" in t:
        return "fv621"
    if re.search(r"CONSTANCIA FORMULARIO\s*-\s*0\d{3}", t):
        return "sin_uso"
    if letras < 200:
        return "escaneo"
    if "REGISTRO DE PERSONAS JURIDICAS" in t or "ESCRITURA PUBLICA" in t or "MATRICULA DE ACCIONES" in t:
        return "escaneo"  # tiene texto, pero hay que interpretarlo: lo lee Claude
    return "sin_uso"


# ── Hoja de cálculo con los socios, hecha por el equipo ───────────────────────
MAX_FILAS, MAX_COLUMNAS = 400, 60
_DE_LA_FICHA = re.compile(r"FICHA|SUNAT|RUC|ANTERIOR|ERRAD|INCORRECT")  # «porcentaje según Ficha RUC»: es lo que se está corrigiendo
_NO_ES_SOCIO = re.compile(r"^(SUB ?)?TOTAL|^DIFERENCIA|^SUMA|^NOTA|^CAPITAL")


def _hojas_de_calculo(nombre: str, datos: bytes) -> list[list[list[str]]]:
    """Cada hoja como filas de textos. Lee .ods, .xlsx, .xlsm y .csv; de las fórmulas, su resultado."""
    n = nombre.lower()
    if n.endswith(".csv"):
        t = texto_plano(datos)
        return [[f[:MAX_COLUMNAS] for f in csv.reader(io.StringIO(t), delimiter=max(";,\t", key=t.count))][:MAX_FILAS]]
    z = zipfile.ZipFile(io.BytesIO(datos))
    if n.endswith(".ods"):
        return [_filas_ods(h) for h in ET.fromstring(z.read("content.xml")).iter(_T + "table")]
    textos = []
    if "xl/sharedStrings.xml" in z.namelist():
        textos = ["".join(t.text or "" for t in si.iter(N + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(N + "si")]
    hojas = []
    for ruta in _hojas(z).values():
        filas = [[""] * MAX_COLUMNAS for _ in range(MAX_FILAS)]
        for celda, valor in _celdas(z, ruta, textos, MAX_FILAS).items():
            letras, fila = re.fullmatch(r"([A-Z]+)(\d+)", celda).groups()
            columna = 0
            for x in letras:
                columna = columna * 26 + ord(x) - 64
            if columna <= MAX_COLUMNAS:
                filas[int(fila) - 1][columna - 1] = valor
        hojas.append(filas)
    return hojas


_T, _O, _X = (f"{{urn:oasis:names:tc:opendocument:xmlns:{x}:1.0}}" for x in ("table", "office", "text"))


def _filas_ods(hoja) -> list[list[str]]:
    filas = []
    for f in hoja.iter(_T + "table-row"):
        fila = []
        for c in f:
            if c.tag not in (_T + "table-cell", _T + "covered-table-cell"):
                continue
            valor = c.get(_O + "value") or " ".join("".join(p.itertext()) for p in c.iter(_X + "p")).strip()
            fila += [valor] * min(int(c.get(_T + "number-columns-repeated", 1)), MAX_COLUMNAS - len(fila))
        filas += [fila + [""] * (MAX_COLUMNAS - len(fila))] * min(int(f.get(_T + "number-rows-repeated", 1)), MAX_FILAS - len(filas))
    return filas


def _columnas(fila: list[str]) -> dict[str, int]:
    """Qué hay en cada columna, por su título. El porcentaje que se copió de la Ficha RUC no cuenta."""
    c: dict[str, int] = {}
    for i, titulo in enumerate(plano(x) for x in fila):
        if not titulo or len(titulo) > 60:
            continue
        if re.search(r"VALOR NOMINAL|V\.? ?N\.?$", titulo):
            c.setdefault("valor_nominal", i)
        elif re.search(r"PORCENTAJE|%|PARTICIPACION$", titulo):
            if not _DE_LA_FICHA.search(titulo):
                c.setdefault("porcentaje", i)
        elif re.search(r"ACCIONES|PARTICIPACIONES|DERECHOS", titulo) and "TIPO" not in titulo and not _DE_LA_FICHA.search(titulo):
            c.setdefault("acciones", i)
        elif re.search(r"\bDNI\b|DOCUMENTO|N.? ?DOC", titulo):
            c.setdefault("num_doc", i)
        elif re.search(r"SOCIO|ACCIONISTA|NOMBRE|TITULAR|PARTICIPACIONISTA", titulo):
            c.setdefault("nombres", i)
    return c


def leer_tabla(nombre: str, datos: bytes) -> dict:
    """Busca una tabla con una columna de socios y otra de acciones o porcentaje."""
    nada = {"tipo": "sin_uso", "via": "", "avisos": []}
    try:
        hojas = _hojas_de_calculo(nombre, datos)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, csv.Error):
        return nada
    for filas in hojas:
        for i, fila in enumerate(filas):
            c = _columnas(fila)
            if "nombres" in c and ("acciones" in c or "porcentaje" in c):
                if socios := _filas_de_socios(filas[i + 1:], c):
                    return _tabla_leida(socios, filas[i + 1:], c)
    return nada


def _filas_de_socios(filas: list[list[str]], c: dict[str, int]) -> list[dict]:
    socios = []
    for f in filas:
        quien = f[c["nombres"]].strip()
        acciones, parte = (_monto(f[c[k]]) if k in c else None for k in ("acciones", "porcentaje"))
        if _NO_ES_SOCIO.search(plano(quien)) or not quien and socios:
            break
        if quien and (acciones or parte):
            num = re.sub(r"\D", "", f[c["num_doc"]].removesuffix(".0")) if "num_doc" in c else ""
            socios.append({"nombres": plano(quien), "num_doc": num.zfill(8) if 6 <= len(num) <= 8 else num, "acciones": acciones, "porcentaje": parte,
                           "valor_nominal": _monto(f[c["valor_nominal"]]) if "valor_nominal" in c else None})
    return socios


def _tabla_leida(socios: list[dict], filas: list[list[str]], c: dict[str, int]) -> dict:
    avisos = []
    if con_acciones := all(s["acciones"] for s in socios):
        total = next((_monto(f[c["acciones"]]) for f in filas if plano(f[c["nombres"]]).startswith("TOTAL")), None)
        suma = sum(s["acciones"] for s in socios)
        if total and abs(total - suma) > 0.001:
            avisos.append(f"En la hoja, el total dice {total:,.0f} acciones y los socios suman {suma:,.0f}. Revísala.")
    elif 0.99 < sum(s["porcentaje"] or 0 for s in socios) < 1.01:  # Excel guarda 66.67% como 0.6667
        for s in socios:
            s["porcentaje"] = (s["porcentaje"] or 0) * 100
    for s in socios:
        s["porcentaje"] = None if con_acciones or not s["porcentaje"] else round(s["porcentaje"], 3)
    return {"tipo": "tabla_socios", "via": "texto", "avisos": avisos, "tabla": socios}


# ── Mensajes del cliente en texto ─────────────────────────────────────────────
MATRIMONIO = re.compile(r"MATRIMONI|CASAM|CASAR|CASAD|\bCASE\b|BODA|UNION DE HECHO|CONVIV")
DATOS_PERSONALES = re.compile(r"@|\bDNI\b|DOCUMENTO|CORREO|MAIL|TELEF|CELULAR|DOMICILIO|DIRECCION|VIVO EN|NACI|SOLTER|DIVORCI|VIUD|CONYUG|ESPOS|GANANCIALES|"
                              r"SEPARACION DE|PARENTESCO|HERMAN|PADRE|MADRE|HIJ[OA]|ACCIONES|\d{8}")
_MESES = "ENERO FEBRERO MARZO ABRIL MAYO JUNIO JULIO AGOSTO SE[PT]T?IEMBRE OCTUBRE NOVIEMBRE DICIEMBRE".split()
_FECHA = re.compile(r"\b(?P<d>\d{1,2})\s?[/.-]\s?(?P<m>\d{1,2})\s?[/.-]\s?(?P<a>\d{4}|\d{2})\b|"
                    r"\b(?P<d2>\d{1,2})\s+(?:DE\s+)?(?P<mes>" + "|".join(_MESES) + r")\s+(?:DEL?\s+)?(?:ANO\s+)?(?P<a2>\d{4})\b")


def texto_plano(datos: bytes) -> str:
    """Un .txt puede venir del Bloc de notas, del celular o copiado de WhatsApp."""
    if datos[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return datos.decode("utf-16", errors="replace")
    try:
        return datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        return datos.decode("cp1252", errors="replace")


def _fechas(t: str) -> list[date]:
    lista = []
    for m in _FECHA.finditer(t):
        anio = int(m["a"] or m["a2"])
        if anio < 100:
            anio += 2000 if anio <= date.today().year % 100 else 1900
        mes = int(m["m"]) if m["m"] else next(i for i, n in enumerate(_MESES, 1) if re.fullmatch(n, m["mes"]))
        try:
            lista.append(date(anio, mes, int(m["d"] or m["d2"])))
        except ValueError:
            continue
    return lista


_CORREO = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_CELULAR = re.compile(r"(?<!\d)(?:\+?\s?51[\s-]?)?(9\d{2})[\s.-]?(\d{3})[\s.-]?(\d{3})(?!\d)")
_ROTULOS = set("CELULAR CEL TELEFONO TELEFONOS TELEF TELF TEL FONO MOVIL WHATSAPP WSP NUMERO NUM NRO N NO CORREO CORREOS E MAIL EMAIL GMAIL ELECTRONICO "
               "CONTACTO DATOS MI MIS SU EL LA DE DEL ES SON Y A".split())


def _contacto(texto: str) -> dict:
    """Celular y correo de una nota que no trae nada más. Si dice otra cosa, la lee Claude."""
    correos, celulares = set(_CORREO.findall(texto)), {"".join(m) for m in _CELULAR.findall(_CORREO.sub(" ", texto))}
    resto = plano(_CELULAR.sub(" ", _CORREO.sub(" ", texto)))
    if len(correos) > 1 or len(celulares) > 1 or re.search(r"\d", resto) or set(re.findall(r"[^\W\d_]+", resto)) - _ROTULOS:
        return {}
    return {k: v for k, v in (("telefono", next(iter(celulares), "")), ("correo", next(iter(correos), "").lower())) if v}


def leer_nota(nombre: str, datos: bytes) -> dict:
    """Un mensaje del cliente. La fecha de matrimonio se lee sin IA; si el mensaje trae más datos, lo lee Claude."""
    texto = texto_plano(datos)
    if contacto := _contacto(texto):
        return {"tipo": "nota", "via": "texto", "avisos": [], "datos": {"datos": contacto, "union": False, "menciona": plano(nombre.rpartition(".")[0])}}
    t, titulo = plano(texto), plano(re.sub(r"[_\-.]", " ", nombre.rpartition(".")[0]))
    basica, sobre = {}, f"{titulo} {t}"
    fechas = [f for f in _fechas(t) if date(1930, 1, 1) <= f <= date.today()]
    if MATRIMONIO.search(sobre) and len(fechas) == 1 and not re.search("DIVORCI|VIUD|SEPARACION|SEPARAD", t):
        basica = {"tipo": "nota", "via": "texto", "avisos": [], "datos": {
            "datos": {"regimen_desde": fechas[0].isoformat()}, "union": "UNION DE HECHO" in sobre or "CONVIV" in sobre, "menciona": t[:2000]}}
    resto = _FECHA.sub(" ", t)
    if basica and not DATOS_PERSONALES.search(resto) and not re.search(r"\d", resto):
        return basica
    if basica or MATRIMONIO.search(sobre) or DATOS_PERSONALES.search(t):
        return {"tipo": "escaneo", "via": "", "avisos": [], "basica": basica}
    return {"tipo": "sin_uso", "via": "", "avisos": []}


# ── Utilidades de lectura ─────────────────────────────────────────────────────
def _monto(texto: str) -> float | None:
    t = str(texto or "").replace(",", "").strip()
    signo = -1 if t.startswith("(") or t.startswith("-") else 1
    t = t.strip("()-")
    return signo * float(t) if re.fullmatch(r"\d+(\.\d+)?", t) else None


def _limpio(celda) -> str:
    t = re.sub(r"\s+", " ", str(celda or "")).strip()
    return "" if re.fullmatch(r"[-\s]*", t) else t


def _filas(pdf) -> list[tuple]:
    """Todas las filas de todas las tablas, en orden: (página, tabla, índice de fila, celdas)."""
    filas = []
    for p in pdf.pages:
        for t in p.find_tables():
            for i, celdas in enumerate(t.extract()):
                filas.append((p, t, i, [_limpio(c) for c in celdas]))
    return filas


def _documento(texto: str) -> tuple[str, str]:
    t = plano(texto)
    if re.search(r"NO\W*DOM", t):  # «DOC.TRIB.NO.DOM.SIN.RUC»: número tributario de otro país
        tipo = "08"
    elif "CONTRIBUYENTES" in t or t.startswith("RUC"):
        tipo = "06"
    elif "EXTRANJERIA" in t or t.startswith("CE"):
        tipo = "04"
    elif "PASAPORTE" in t:
        tipo = "07"
    else:
        tipo = "01"
    numeros = re.findall(r"[A-Z]*\d{6,}", t)
    return tipo, numeros[-1] if numeros else ""


def _iso(texto: str) -> str:
    f = a_fecha(texto)
    return f.isoformat() if f else ""


# ── Ficha RUC (los dos formatos que emite SUNAT) ──────────────────────────────
def leer_ficha_ruc(datos: bytes) -> dict:
    emp, representantes, socios, seccion, ultimo = {}, [], [], "", None
    with pdfplumber.open(io.BytesIO(datos)) as pdf:
        primera = pdf.pages[0].extract_text() or ""
        m = re.search(r"\b((?:10|15|16|17|20)\d{9})\b", primera)
        if m:
            emp["ruc"] = m.group(1)
        lineas = [x.strip() for x in primera.splitlines() if x.strip()]
        filas = _filas(pdf)
        encabezado = None
        for p, t, i, celdas in filas:
            valores = [c for c in celdas if c and c != ":"]
            if not valores:
                continue
            titulo = plano(valores[0])
            if titulo.startswith("REPRESENTANTES LEGALES"):
                seccion, encabezado = "rep", None
                continue
            if titulo.startswith("OTRAS PERSONAS VINCULADAS"):
                seccion, encabezado = "vinc", None
                continue
            if len(valores) == 1 and titulo.startswith(("DATOS DE", "DOMICILIO FISCAL", "REGISTRO DE TRIBUTOS",
                                                        "INFORMACION GENERAL", "IMPORTANTE")):
                seccion = ""
                continue
            if not seccion:
                if len(valores) >= 2:
                    etiqueta, valor = titulo, valores[1]
                    if etiqueta.startswith("APELLIDOS Y NOMBRES O RAZON"):
                        emp["razon_social"] = valor
                    elif "TIPO DE CONTRIBUYENTE" in etiqueta:
                        emp["tipo"] = tipo_empresa(valor) or "OTRO"
                    elif etiqueta == "FECHA DE INSCRIPCION":
                        emp["fecha_inscripcion"] = _iso(valor)
                    elif etiqueta.startswith("TELEFONO MOVIL") and "celular" not in emp:
                        cel = re.search(r"9\d{8}", valor)
                        if cel:
                            emp["celular"] = cel.group(0)
                    elif etiqueta.startswith("CORREO ELECTRONICO") and "correo" not in emp and "@" in valor:
                        emp["correo"] = valor.lower()
                continue
            fila_plana = [plano(c) for c in celdas]
            if any(c.startswith("TIPO Y N") for c in fila_plana):
                encabezado = "persona"
                continue
            if "DIRECCION" in fila_plana:
                encabezado = "contacto"
                continue
            if any(c.startswith("PAIS DE RESIDENCIA") for c in fila_plana):
                encabezado = "pais"
                continue
            if encabezado == "pais" and ultimo is not None:
                ultimo["pais"] = next((x for x in map(codigo_pais, celdas) if x), "")
                encabezado = None
                continue
            if encabezado == "persona" and len(celdas) >= 5 and celdas[0]:
                tipo, numero = _documento(celdas[0])
                persona = {"tipo_doc": tipo, "num_doc": numero, "apellidos_nombres": celdas[1], "cargo": celdas[2],
                           "nacimiento": _iso(celdas[3]), "desde": _iso(celdas[4])}
                if seccion == "vinc":
                    pct = next((c for c in celdas[5:] if re.fullmatch(r"\d{1,3}(\.\d+)?", c)), "")
                    if not pct:  # la última columna a veces queda fuera de la tabla
                        x0, y0, x1, y1 = t.rows[i].bbox
                        fuera = p.crop((min(x1 - 2, p.width - 5), y0, p.width, y1)).extract_text() or ""
                        hallado = re.search(r"\d{1,3}\.\d{2,}", fuera)
                        pct = hallado.group(0) if hallado else ""
                    persona["porcentaje"] = float(pct) if pct else None
                    socios.append(persona)
                else:
                    representantes.append(persona)
                ultimo = persona
                encabezado = None
            elif encabezado == "contacto" and ultimo is not None:
                partes = celdas[1:] if len(celdas) >= 5 else celdas
                direccion, ubigeo, telefono, correo = (partes + ["", "", "", ""])[:4]
                if direccion:
                    ultimo["domicilio"] = f"{direccion}, {ubigeo}" if ubigeo else direccion
                cel = re.search(r"9\d{8}", telefono.replace(" ", ""))
                if cel:
                    ultimo["telefono"] = cel.group(0)
                if "@" in correo:
                    ultimo["correo"] = correo.lower()
                encabezado = None
    if "razon_social" not in emp and emp.get("ruc"):
        for a, b in zip(lineas, lineas[1:]):
            if b.startswith(emp["ruc"]) and not a.startswith(("Lima", "Reporte")):
                emp["razon_social"] = a
    tipo = emp.get("tipo", "")
    lectura = {"tipo": "ficha_ruc", "via": "texto", "empresa": emp, "socios": [], "avisos": []}
    if buen := re.search(r"INCORPORADO AL REGIMEN DE BUENOS CONTRIBUYENTES.{0,40}?A PARTIR DEL (\d{2}/\d{2}/\d{4})", plano(primera)):
        lectura["buen_contribuyente"] = _iso(buen.group(1))

    def persona(d: dict) -> dict:
        p = {"tipo_doc": d["tipo_doc"], "num_doc": d["num_doc"], "nombres": nombres_primero(d["apellidos_nombres"]),
             "nacimiento": d.get("nacimiento", ""), "domicilio": d.get("domicilio", ""),
             "telefono": d.get("telefono", ""), "correo": d.get("correo", ""), "_via": {"nombres": "orden"}}
        return {k: v for k, v in p.items() if v}

    gerente = next((r for r in representantes if "GERENTE GENERAL" in plano(r["cargo"])), None) \
        or next((r for r in representantes if "TITULAR" in plano(r["cargo"]) or "GERENTE" in plano(r["cargo"])), None) \
        or (representantes[0] if representantes else None)
    if gerente:
        lectura["representante"] = {**persona(gerente), "relacion": relacion_cargo(gerente["cargo"])}
        otros = [r["apellidos_nombres"].title() for r in representantes if r is not gerente]
        if otros:
            lectura["avisos"].append(f"La Ficha RUC tiene más representantes: {', '.join(otros)}. Se tomó al gerente general.")
    for s in socios:
        vinculo = plano(s["cargo"])
        if not vinculo.startswith(("SOCIO", "TITULAR", "ACCIONISTA")):
            continue
        d = persona(s)
        empresa = s["tipo_doc"] == "06" or (not s["nacimiento"] and (s["tipo_doc"] == "08" or parece_empresa(s["apellidos_nombres"])))
        if empresa:
            d.update(es_empresa=True, nombres=s["apellidos_nombres"])
            d.pop("nacimiento", None)
        if s["tipo_doc"] == "08":
            d.update(es_residente=False, pais_residencia=s.get("pais", ""))
        d["porcentaje"] = s["porcentaje"] if s["porcentaje"] is not None else (100.0 if tipo == "EIRL" else None)
        d["relacion"] = relacion_socio(tipo)
        d["fecha_cierta"] = s.get("desde", "")
        d["_via"] = {"fecha_cierta": "sugerida", "relacion": "sugerida"} | ({} if empresa else {"nombres": "orden"})
        lectura["socios"].append({k: v for k, v in d.items() if v not in (None, "")})
    return lectura


# ── Reporte tributario ────────────────────────────────────────────────────────
NOMBRE_MES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SETIEMBRE", "OCTUBRE",
              "NOVIEMBRE", "DICIEMBRE"]


def leer_reporte(datos: bytes) -> dict:
    emp, por_anio, mensual, socios, capital = {}, {}, {}, {}, None
    with pdfplumber.open(io.BytesIO(datos)) as pdf:
        texto = pdf.pages[0].extract_text() or ""
        m = re.search(r"\n(.+)\nRUC:\s*(\d{11})", texto)
        if m:
            emp["razon_social"], emp["ruc"] = m.group(1).strip(), m.group(2)
        emitido = re.search(r"Emitido el (\d{2}/\d{2}/\d{4})", texto)
        for p, t, i, celdas in _filas(pdf):
            etiqueta = plano(celdas[0]) if celdas else ""
            if etiqueta == "FECHA DE INSCRIPCION" and len(celdas) > 1:
                emp["fecha_inscripcion"] = _iso(celdas[1])
            elif etiqueta.startswith(("INGRESOS NETOS DEL PERIODO", "OTROS INGRESOS DECLARADOS", "CAPITAL SOCIAL")):
                anios = _anios_encabezado(t)
                montos = [_monto(c) for c in celdas[1:] if _monto(c) is not None or c in ("S", "N")]
                montos = [x for x in montos if x is not None] if len(montos) != len(anios) else montos
                for anio, valor in zip(anios, montos):
                    if valor is None:
                        continue
                    if etiqueta.startswith("CAPITAL"):
                        capital = capital if capital is not None else valor
                    else:
                        por_anio[anio] = por_anio.get(anio, 0) + valor
            elif etiqueta.startswith("PERSONA ") and len(celdas) >= 6:
                anio = _anio_de_fila(t, i)
                tipo, numero = _documento(f"{celdas[2]} {celdas[3]}")
                socios.setdefault(anio, []).append({
                    "tipo_doc": "06" if len(numero) == 11 else tipo, "num_doc": numero, "nombres": celdas[1],
                    "porcentaje": _monto(celdas[4]), "fecha_cierta": _iso(celdas[5]),
                    "es_empresa": "JURIDICA" in etiqueta, "_via": {"nombres": "orden", "fecha_cierta": "sugerida"}})
        for p in pdf.pages:
            mensual.update(_meses_reporte(p))
    lectura = {"tipo": "reporte", "via": "texto", "empresa": emp, "avisos": [], "socios": []}
    if capital:
        emp["capital"] = capital
    if socios:
        ultimo = max(socios)
        for s in socios[ultimo]:
            if not s["es_empresa"]:
                s.pop("es_empresa")
            lectura["socios"].append({k: v for k, v in s.items() if v not in (None, "")})
        lectura["avisos"].append(f"Los socios del reporte son los de la declaración anual {ultimo}. Confirma que sigan igual.")
        if len(socios[ultimo]) == 5:
            lectura["avisos"].append("El reporte muestra como máximo 5 socios. Puede haber más.")
    anuales = {a: v for a, v in por_anio.items()}
    meses = {a: sum(v.values()) for a, v in mensual.items()}
    lectura["ingresos_anio"] = {str(a): max(anuales.get(a, 0), meses.get(a, 0)) for a in set(anuales) | set(meses)}
    rapido = {}
    if 2024 in anuales:
        rapido["anual"] = anuales[2024]
    if 2024 in meses:
        rapido["mensual"] = meses[2024]
    if rapido:
        lectura["ingresos_2024"] = {"reporte": rapido}
    else:
        vistos = ", ".join(str(a) for a in sorted(set(anuales) | set(meses)))
        lectura["avisos"].append(f"Este reporte no trae 2024 (muestra {vistos})." +
                                 (f" Se emitió el {emitido.group(1)}." if emitido else ""))
    return lectura


def _anios_encabezado(tabla) -> list[int]:
    for celdas in tabla.extract()[:6]:
        anios = [int(c) for c in map(_limpio, celdas) if re.fullmatch(r"20\d{2}", c)]
        if anios:
            return anios
    return []


def _anio_de_fila(tabla, indice: int) -> int:
    for celdas in reversed(tabla.extract()[:indice]):
        primera = _limpio(celdas[0])
        if re.fullmatch(r"20\d{2}", primera):
            return int(primera)
    return 0


def _meses_reporte(pagina) -> dict[int, dict[int, float]]:
    """Ingresos netos por mes. Las tablas vienen de a dos por fila, cada una con su año."""
    palabras = pagina.extract_words(y_tolerance=2)
    titulos = []
    for i, w in enumerate(palabras):
        if w["text"] == "EJERCICIO" and i + 2 < len(palabras) and palabras[i + 1]["text"] in ("ANTERIOR", "CORRIENTE"):
            anio = re.search(r"20\d{2}", palabras[i + 2]["text"])
            if anio:
                titulos.append((w["x0"], w["top"], int(anio.group(0))))
    salida = {}
    for x, y, anio in titulos:
        derecha = min([a for a, b, _ in titulos if a > x + 50 and abs(b - y) < 5] or [pagina.width]) - 5
        abajo = min([b for a, b, _ in titulos if b > y + 20] or [pagina.height])
        meses = {}
        for w in palabras:
            if w["text"] in NOMBRE_MES and x - 5 <= w["x0"] < derecha and y < w["top"] < abajo:
                nums = sorted((v for v in palabras if abs(v["top"] - w["top"]) < 3 and w["x1"] < v["x0"] < derecha),
                              key=lambda v: v["x0"])
                valores = [_monto(v["text"]) for v in nums]
                if len(valores) >= 2 and valores[1] is not None:
                    meses[NOMBRE_MES.index(w["text"]) + 1] = valores[1]
        if meses:
            salida[anio] = meses
    return salida


# ── FV 710 y FV 621 ───────────────────────────────────────────────────────────
def _casillas(pdf, patron: str) -> dict[str, float]:
    """Pares casilla → monto: el monto es lo primero que hay a la derecha, en la misma línea."""
    halladas = {}
    for p in pdf.pages:
        palabras = p.extract_words(x_tolerance=1.5, y_tolerance=2)
        for w in palabras:
            if not re.fullmatch(r"\d{3}", w["text"]):
                continue
            centro = (w["top"] + w["bottom"]) / 2
            derecha = sorted((z for z in palabras if z["x0"] > w["x1"] and abs((z["top"] + z["bottom"]) / 2 - centro) < 4),
                             key=lambda z: z["x0"])
            if derecha and re.fullmatch(patron, derecha[0]["text"]):
                halladas.setdefault(w["text"], _monto(derecha[0]["text"]))
    return halladas


def leer_fv710(datos: bytes) -> dict:
    with pdfplumber.open(io.BytesIO(datos)) as pdf:
        texto = "\n".join(p.extract_text() or "" for p in pdf.pages)
        cas = _casillas(pdf, r"\(?-?\d[\d,]*(\.\d+)?\)?")
        rep = {}
        previa = ""
        for _, _, _, celdas in _filas(pdf):
            t = plano(celdas[0]) if celdas else ""
            if t.startswith("DATOS DEL "):
                previa = t
            if previa.startswith("DATOS DEL REPRESENTANTE") and len(celdas) >= 2:
                if t == "DOCUMENTO DE IDENTIDAD" and len(celdas) > 2:
                    rep["num_doc"] = celdas[2]
                elif t == "APELLIDOS Y NOMBRES":
                    rep["nombres"] = nombres_primero(celdas[1])
                elif t == "TIPO DE DOCUMENTO" and len(celdas) > 2:
                    rep["tipo_doc"] = _documento(celdas[2])[0]
    ruc = re.search(r"\b((?:10|20)\d{9})\b", texto)
    razon = re.search(r"Raz[oó]n Social\s*:\s*(.+)", texto)
    periodo = re.search(r"\b(20\d{2})13\b", texto)
    anio = int(periodo.group(1)) if periodo else 0
    emp = {"ruc": ruc.group(1) if ruc else "", "razon_social": razon.group(1).strip() if razon else "",
           "capital": cas.get("414") or None}
    lectura = {"tipo": "fv710", "via": "texto", "empresa": {k: v for k, v in emp.items() if v}, "avisos": []}
    if rep.get("num_doc"):
        lectura["representante"] = {**rep, "_via": {"nombres": "orden"}}
    if anio == 2024:
        lectura["ingresos_2024"] = {"fv710": {c: cas.get(c, 0.0) for c in CASILLAS_710}}
    elif anio not in (2021, 2022):
        lectura["avisos"].append(f"Es la declaración anual {anio}. El tramo se define con la de 2024; esta sirve para el capital y el representante legal.")
    if anio:
        lectura["ingresos_anio"] = {str(anio): sum(cas.get(c) or 0 for c in CASILLAS_710)}
    return lectura


def leer_fv621(datos: bytes) -> dict:
    with pdfplumber.open(io.BytesIO(datos)) as pdf:
        cas = _casillas(pdf, r"-?\d{1,3}(,\d{3})*\.\d{2}")
        textos = [pdf.pages[0].extract_text() or "", texto_rapido(datos, 1)[0]]  # hay dos diseños de este formulario
    textos = [re.sub(r"\s+", " ", t) for t in textos]

    def dato(patron: str) -> str:
        return next((m[1].strip() for m in (re.search(patron, t) for t in textos) if m), "")
    periodo = dato(r"Per[ií]odo\s+(20\d{4})")
    presentada = a_fecha(dato(r"Fecha de Presentaci[oó]n\s+(\d{2}/\d{2}/\d{4})"))
    anio, mes = periodo[:4], periodo[4:]
    nombres = [m[1].strip() for t in textos for m in re.finditer(r"Raz[oó]n Social\s+((?:(?!N[uú]mero de Orden).)+?)\s+Per[ií]odo", t)]
    lectura = {"tipo": "fv621", "via": "texto", "avisos": [],
               "empresa": {"ruc": dato(r"RUC\s+(\d{11})"), "razon_social": max(nombres, key=len, default="")}}
    lectura["empresa"] = {k: v for k, v in lectura["empresa"].items() if v}
    registro = {c: cas.get(c) for c in SUMA_621 + RESTA_621 + ["301"] if cas.get(c) is not None}
    registro.update(orden=dato(r"N[uú]mero de Orden\s+(\d+)"), presentada=presentada.isoformat() if presentada else "",
                    clase=dato(r"Tipo de Declaraci[oó]n\s+(\w+)"))
    lectura["mes_621"] = {"periodo": f"{anio}/{mes}", **registro}
    if anio == "2024":
        if presentada and presentada > CORTE_DECLARACIONES:
            lectura["avisos"].append("Se presentó después del 31/10/2025, así que no cuenta para el tramo.")
        else:
            lectura["ingresos_2024"] = {"fv621": {mes: registro}}
    elif anio in ("2021", "2022"):  # deciden si le tocaba declarar en 2022 o 2023
        lectura["meses_anio"] = {anio: {mes: registro}}
    else:
        lectura["avisos"].append(f"Es de {mes}/{anio}. Para el tramo se necesitan los meses de 2024.")
    return lectura


# ── Envío del FV 3800 (pantalla Resumen o constancia) ─────────────────────────
def leer_envio(datos: bytes) -> dict:
    with pdfplumber.open(io.BytesIO(datos)) as pdf:  # por líneas: en la constancia, los títulos y los datos vienen en columnas separadas
        return interpretar_envio("\n".join(p.extract_text() or "" for p in pdf.pages[:5]))


def interpretar_envio(texto: str) -> dict:
    t = re.sub(r"[ \t]+", " ", texto)
    # el nombre largo se parte en dos líneas, con las otras columnas en medio: «…_CT_2 archivo de control 1 / 0260909_195629.zip»
    t = re.sub(r"(FV3800_\d{6}_\d{11}_[A-Z]{2}_\d*)(?![\w.])([^\n]*)\n(?:[A-Za-z ]* )?(\d*_?\d+\.\w+)", r"\1\3\2", t)
    dato = lambda patron: (re.search(patron, t, re.I) or [None, ""])[1].strip()
    archivos = sorted(set(re.findall(r"FV3800_\d{6}_\d{11}_(?:CT|GE|IA)[\w]*\.\w+", t)))
    periodo = dato(r"Per[ií]odo ?:?\s*(20\d{2}/?\d{2})")
    fecha = a_fecha(dato(r"Fecha[^:\n]*:?\s*(\d{2}/\d{2}/\d{4})"))
    return {"tipo": "envio_3800", "via": "texto", "avisos": [],
            "empresa": {k: v for k, v in {"ruc": dato(r"RUC ?:?\s*(\d{11})"),
                                          "razon_social": dato(r"Raz[oó]n Social ?:?\s*(.+)")}.items() if v},
            "constancia": {"orden": dato(r"(?:Nro|N[uú]mero)\.?\s*(?:de\s*)?Orden ?:?\s*(\d+)"),
                           "periodo": periodo if "/" in periodo else (f"{periodo[:4]}/{periodo[4:]}" if periodo else ""),
                           "fecha": fecha.isoformat() if fecha else "", "archivos": archivos,
                           "simplificado": not archivos, "es_resumen": "en breve se le enviar" in t.lower()}}


# ── Excel FV 3800 lleno ───────────────────────────────────────────────────────
N = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _hojas(z: zipfile.ZipFile) -> dict[str, str]:
    libro = ET.fromstring(z.read("xl/workbook.xml"))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    return {s.get("name"): "xl/" + rels[s.get(rid)].lstrip("/").removeprefix("xl/") for s in libro.iter(N + "sheet")}


def es_excel_3800(datos: bytes) -> bool:
    try:
        return {"DATOS GENERALES", "BENEFICIARIOS"} <= set(_hojas(zipfile.ZipFile(io.BytesIO(datos))))
    except Exception:
        return False


def _celdas(z: zipfile.ZipFile, hoja: str, textos: list[str], hasta: int, estilos: dict[str, str] | None = None) -> dict[str, str]:
    """Celda → valor. Si se pasa «estilos», anota ahí el número de estilo de cada celda con valor."""
    salida = {}
    for _, el in ET.iterparse(z.open(hoja), events=("end",)):
        if el.tag == N + "row" and el.get("r"):
            if int(el.get("r")) > hasta:
                break
            for c in el.findall(N + "c"):
                v, tipo = c.find(N + "v"), c.get("t")
                valor = "".join(x.text or "" for x in c.iter(N + "t")) if tipo == "inlineStr" else \
                    (textos[int(v.text)] if tipo == "s" and v is not None else (v.text if v is not None else ""))
                if valor not in ("", None):
                    salida[c.get("r")] = valor
                    if estilos is not None:
                        estilos[c.get("r")] = c.get("s", "")
            el.clear()
    return salida


def _fecha_excel(valor: str) -> str:
    if re.fullmatch(r"\d{4,6}(\.0+)?", valor or ""):
        return (date(1899, 12, 30) + timedelta(int(float(valor)))).isoformat()
    return _iso(valor)


def _al_reves(valor: str) -> str:
    """La otra lectura posible de una fecha que el Excel de SUNAT pudo voltear. Vacío si no hay duda.

    Su macro vuelve a escribir la fecha cierta y la del formato, y Excel las relee como mes/día. Solo quedan como número las que tienen el día 12
    o menor; las demás quedan como texto y están bien.
    """
    if not re.fullmatch(r"\d{4,6}(\.0+)?", valor or ""):
        return ""
    f = a_fecha(_fecha_excel(valor))
    return "" if f.day > 12 or f.day == f.month else date(f.year, f.day, f.month).isoformat()


def leer_excel_3800(datos: bytes) -> dict:
    z = zipfile.ZipFile(io.BytesIO(datos))
    hojas = _hojas(z)
    textos = ["".join(t.text or "" for t in si.iter(N + "t"))
              for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(N + "si")]
    g = _celdas(z, hojas["DATOS GENERALES"], textos, 26)
    b = _celdas(z, hojas["BENEFICIARIOS"], textos, 300)
    lectura = {"tipo": "excel_3800", "via": "excel", "avisos": [], "socios": []}
    if not g.get("F12"):
        lectura["avisos"].append("El Excel está en blanco: no tiene RUC ni beneficiarios.")
        return lectura
    ruc = str(int(float(g["F12"])))
    periodo = f"{2018 + int(float(g.get('D13', 1)))}/{int(float(g.get('G13', 1))):02d}"
    lectura["empresa"] = {"ruc": ruc, "razon_social": g.get("F18", ""), "celular": g.get("F20", ""),
                          "correo": g.get("F21", ""), "tipo": tipo_empresa(g.get("F18", ""))}
    lectura["empresa"] = {k: v for k, v in lectura["empresa"].items() if v}
    por_cadena: list[dict] = []
    for r in range(8, 301):
        f = defaultdict(str, {m[1]: v for k, v in b.items() if (m := re.fullmatch(rf"([A-Z]+){r}", k))})
        if not f["C"]:
            continue
        p = {"es_residente": f["D"] != "0", "tipo_doc": f["E"], "num_doc": f["F"], "nombres": f["G"],
             "pais_residencia": f["H"], "nacimiento": _fecha_excel(f["I"]), "nacionalidad": f["J"], "domicilio": f["K"],
             "relacion": f["L"], "telefono": f["M"], "correo": f["N"]}
        p = {k: v for k, v in p.items() if v != ""}
        if f["C"] == "01":
            lectura["representante"] = p
        elif f["C"] == "02" and f["R"] == "02" and f["U"]:
            p.update({k: v for k, v in {"estado_civil": f["O"], "doc_conyuge": f["P"], "regimen": f["Q"],
                                        "fecha_formato": _fecha_excel(f["AF"])}.items() if v})
            lectura.setdefault("parentescos", []).append({"num_doc": f["F"], "relacion": f["S"], "num_doc_titular": f["U"], "persona": p})
        elif f["C"] == "02" and f["R"] == "03":  # a través de otra empresa; de cuál, lo dice el otro Excel
            p.update({k: v for k, v in {"estado_civil": f["O"], "doc_conyuge": f["P"], "regimen": f["Q"], "fecha_formato": _fecha_excel(f["AF"])}.items() if v})
            por_cadena.append({**p, "porcentaje": _monto(f["AA"]) or 0.0})
        elif f["C"] == "02" and f["R"] in ("", "01"):
            p.update({k: v for k, v in {
                "estado_civil": f["O"], "doc_conyuge": f["P"], "regimen": f["Q"], "tipo_valor": f["Y"],
                "acciones": _monto(f["Z"]), "porcentaje": _monto(f["AA"]), "valor_nominal": _monto(f["AB"]), "tipo_acciones": f["AC"],
                "fecha_cierta": _fecha_excel(f["AD"]), "custodia": f["AE"], "fecha_formato": _fecha_excel(f["AF"]),
            }.items() if v not in ("", None)})
            for columna, campo, cual, con in (("AD", "fecha_cierta", "fecha cierta", "la escritura"), ("AF", "fecha_formato", "fecha del formato", "el formato firmado")):
                if otra := _al_reves(f[columna]):
                    if campo == "fecha_cierta":
                        p["_via"] = {campo: "sugerida"}  # queda por confirmar
                    lectura["avisos"].append(f"{f['G'].title()}: la {cual} dice {corta(p[campo])}, pero el Excel de SUNAT a veces cambia el día por el mes "
                                             f"y podría ser {corta(otra)}. Compárala con {con}.")
            lectura["socios"].append(p)
        else:
            lectura["avisos"].append(f"La fila {r - 7} usa un rol o un tipo de propiedad que esta versión no arma. Revísala a mano.")
    rep, directos = lectura.get("representante", {}), {x["num_doc"] for x in lectura["socios"]}
    indirectos = {x["num_doc"]: x["persona"] for x in lectura.get("parentescos", []) if x["num_doc"] not in directos}
    declarados = {x["num_doc"]: {k: x.get(k, "") for k in ("num_doc", "nombres", "porcentaje", "domicilio", "estado_civil")}
                  for x in [*lectura["socios"], *indirectos.values()]}
    for x in por_cadena:  # se compara el total de cada persona: lo directo más lo que tiene por otras empresas
        previo = declarados.setdefault(x["num_doc"], {k: x.get(k, "") for k in ("num_doc", "nombres", "domicilio", "estado_civil")} | {"porcentaje": 0.0})
        previo["porcentaje"] = round((previo["porcentaje"] or 0.0) + x["porcentaje"], 3)
    if por_cadena:
        lectura["personas"] = [{k: v for k, v in x.items() if k != "porcentaje"} for x in por_cadena if x["num_doc"] not in directos]
        lectura["avisos"].append("Hay beneficiarios a través de otra empresa. El Excel no dice de cuál: agrega la empresa socia y a sus dueños en «Revisión».")
    lectura["declarado"] = {
        "periodo": periodo, "representante": {"num_doc": rep.get("num_doc", ""), "nombres": rep.get("nombres", "")},
        "socios": list(declarados.values())}
    return lectura


# ── Reporte de errores del Excel ──────────────────────────────────────────────
def leer_errores(datos: bytes) -> list[dict]:
    texto = datos.decode("utf-8", errors="replace")
    errores = []
    for linea in texto.splitlines():
        partes = linea.split("|", 2)
        if len(partes) == 3 and partes[0].strip().isdigit():
            errores.append({"fila": int(partes[0]), "campo": partes[1].strip(), "mensaje": partes[2].strip()})
    return errores


LECTORES = {"ficha_ruc": leer_ficha_ruc, "reporte": leer_reporte, "fv710": leer_fv710, "fv621": leer_fv621,
            "envio_3800": leer_envio, "excel_3800": leer_excel_3800}


def leer_archivo_sunat(nombre: str) -> dict:
    """El nombre del CT o GE dice periodo, RUC y cuándo se generó. El contenido está cifrado y no se abre."""
    m = re.match(r"FV3800_(\d{4})(\d{2})_(\d{11})_(CT|GE)_(\d{8})_(\d{6})", nombre, re.I)
    if not m:
        return {"tipo": "sin_uso", "via": "", "avisos": []}
    anio, mes, ruc, clase, dia, hora = m.groups()
    return {"tipo": "archivo_sunat", "via": "texto", "avisos": [], "empresa": {"ruc": ruc},
            "generado": {"nombre": nombre, "clase": clase.upper(), "periodo": f"{anio}/{mes}", "hora": hora,
                         "fecha": f"{dia[:4]}-{dia[4:6]}-{dia[6:]}"}}


def leer(nombre: str, datos: bytes) -> dict:
    """Reconoce y lee un archivo. Si es escaneo o foto, lo deja marcado para Claude."""
    tipo = reconocer(nombre, datos)
    if tipo == "nota":
        return leer_nota(nombre, datos)
    if tipo == "tabla_socios":
        return leer_tabla(nombre, datos)
    if tipo == "archivo_sunat":
        return leer_archivo_sunat(nombre)
    if tipo in LECTORES:
        return LECTORES[tipo](datos)
    if tipo == "errores_3800":
        return {"tipo": tipo, "via": "texto", "errores": (lista := leer_errores(datos)), "avisos": [], "resumen": f"{len(lista)} errores que encontró el Excel"}
    return {"tipo": tipo, "via": "", "avisos": []}
