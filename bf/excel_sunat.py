"""Llena el Excel oficial FV 3800 sin tocar sus macros, sus hojas ni sus controles.

El .xlsm es un ZIP de archivos XML. Aquí se cambian solo las celdas de datos, y el resto se copia tal cual. Lo único que se agrega es
un aviso en la fila 2 de BENEFICIARIOS, vacía en la plantilla y que la macro no lee.
Los archivos CT y GE los genera el botón de SUNAT, dentro de Excel: esta app no imita ese cifrado.
"""
from __future__ import annotations

import hashlib
import html
import io
import re
import zipfile
from datetime import date

from .parametros import PARAMETROS, PLANTILLAS
from .reglas import partes

COLUMNAS = ["C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X",
            "Y", "Z", "AA", "AB", "AC", "AD", "AE", "AF"]
PRIMERA_FILA = 8
GRIS = "64"  # estilo de las celdas que el Excel de SUNAT bloquea
BLANCO = "30"  # celda de texto habilitada
# Las tres fechas van como texto dd/mm/aaaa, en celdas con formato de texto. La macro lee la celda con Trim(.Value) y exige 10 caracteres:
# una fecha de verdad le llega con el formato corto de Windows, que en el Perú es 5/03/1990, y la rechaza. Además vuelve a escribir AD y AF
# como texto: si la celda tiene formato de fecha, Excel la entiende como mes/día y la voltea sin avisar cuando el día es 12 o menor.
FECHAS = ("I", "AD", "AF")
FECHA_EN_TEXTO = "93"  # estilo de la hoja BENEFICIARIOS: texto, centrado y habilitado
# La macro pasa el nacimiento a aaaa/mm/dd con el orden de fecha de Windows. En una PC en mes/día/año saldría volteado sin ningún error:
# por eso el Excel lo advierte junto al botón. TODAY() hace que se calcule de nuevo al abrir.
ROJO = "20"
AVISO_REGION = ('IF(MONTH(DATEVALUE("01/02/2000"))+0*TODAY()=2,"","ESTA PC USA LA FECHA COMO MES/DÍA/AÑO. No generes los archivos aquí: '
                'los nacimientos saldrían con el día y el mes cambiados. Usa una PC con la fecha en día/mes/año.")')
HOJA_GENERAL, HOJA_BF, TEXTOS = "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml", "xl/sharedStrings.xml"


class ErrorPlantilla(Exception):
    pass


# ── Plantilla oficial ─────────────────────────────────────────────────────────
def abrir_utilitario(datos: bytes) -> dict:
    """Comprueba que el ZIP sea un utilitario conocido y devuelve su Excel y su programa."""
    try:
        z = zipfile.ZipFile(io.BytesIO(datos))
        excel = next(n for n in z.namelist() if n.lower().endswith(".xlsm"))
        programa = next(n for n in z.namelist() if n.lower().endswith("aesshell.exe"))
    except (zipfile.BadZipFile, StopIteration):
        raise ErrorPlantilla("Ese archivo no es el utilitario del FV 3800.") from None
    contenido = z.read(excel)
    huella = hashlib.sha256(contenido).hexdigest()
    conocido = next((u for u in PARAMETROS["utilitarios"] if u["sha256_xlsm"] == huella), None)
    if not conocido:
        raise ErrorPlantilla("Es una versión del utilitario que esta app todavía no conoce. No la uses para llenar datos hasta revisarla.")
    return {"xlsm": contenido, "exe": z.read(programa), "version": conocido["version"]}


def utilitario() -> dict:
    return abrir_utilitario((PLANTILLAS / PARAMETROS["utilitarios"][-1]["archivo"]).read_bytes())


# ── Celdas ────────────────────────────────────────────────────────────────────
class _Textos:
    """Tabla de textos del libro. Agrega los nuevos al final, como hace Excel."""

    def __init__(self, xml: str):
        self.xml = xml
        self.total = len(re.findall(r"<si>|<si/>", xml))
        self.nuevos: list[str] = []
        self.indices: dict[str, int] = {"": self._vacio()}
        self.referencias = 0

    def _vacio(self) -> int:
        for i, si in enumerate(re.finditer(r"<si/>|<si>(.*?)</si>", self.xml, re.S)):
            if not re.sub(r"<[^>]+>", "", si.group(1) or ""):
                return i
        raise ErrorPlantilla("La plantilla no tiene la estructura esperada.")

    def indice(self, texto: str) -> int:
        if texto not in self.indices:
            self.indices[texto] = self.total + len(self.nuevos)
            self.nuevos.append(texto)
        return self.indices[texto]

    def guardar(self) -> bytes:
        agregados = "".join(f'<si><t xml:space="preserve">{html.escape(t, quote=False)}</t></si>' for t in self.nuevos)
        xml = self.xml.replace("</sst>", agregados + "</sst>")
        xml = re.sub(r'uniqueCount="\d+"', f'uniqueCount="{self.total + len(self.nuevos)}"', xml, count=1)
        xml = re.sub(r'(<sst[^>]*? )count="(\d+)"', lambda m: f'{m[1]}count="{int(m[2]) + self.referencias}"', xml, count=1)
        return xml.encode("utf-8")


def _limpio(texto: str) -> str:
    """Quita los caracteres de control, que romperían el Excel."""
    return re.sub(r"[\x00-\x1f]+", " ", str(texto)).strip()


def _poner(xml: str, celda: str, valor, textos: _Textos, estilo: str | None = None) -> str:
    patron = re.compile(rf'<c r="{celda}"(?: s="(\d+)")?(?: t="(\w+)")?(?:/>|>.*?</c>)', re.S)
    m = patron.search(xml)
    if not m:
        raise ErrorPlantilla(f"La plantilla no tiene la celda {celda}.")
    s = f' s="{estilo or m.group(1)}"' if (estilo or m.group(1)) else ""
    era_texto = m.group(2) == "s"
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        nuevo, es_texto = f'<c r="{celda}"{s}><v>{valor}</v></c>', False
    else:
        nuevo, es_texto = f'<c r="{celda}"{s} t="s"><v>{textos.indice(_limpio(valor))}</v></c>', True
    textos.referencias += int(es_texto) - int(era_texto)
    return xml[:m.start()] + nuevo + xml[m.end():]


def apagadas(fila: dict) -> set[str]:
    """Celdas que el Excel deja en plomo según el rol y las respuestas de la fila."""
    if fila["C"] == "01":
        gris = set(COLUMNAS[COLUMNAS.index("O"):])
    else:
        gris = {"V", "W", "X"}
        if fila.get("O") not in ("02", "05"):
            gris |= {"P", "Q"}
        if fila.get("R") not in ("02", "04"):
            gris |= {"S", "T", "U"}
        elif fila.get("S") == "09":
            gris |= {"T", "U"}
    if fila.get("D") == "1":
        gris.add("H")
    return gris


def _valor_celda(valor):
    return valor.strftime("%d/%m/%Y") if isinstance(valor, date) else valor


def _con_aviso(xml: str) -> str:
    formula = html.escape(AVISO_REGION, quote=False)
    xml, veces = re.subn(r'(<row r="2"[^>]*?)/>', lambda m: f'{m[1]}><c r="C2" s="{ROJO}" t="str"><f>{formula}</f><v></v></c></row>', xml, count=1)
    if not veces:
        raise ErrorPlantilla("La fila 2 de la hoja BENEFICIARIOS no está vacía.")
    return xml


def llenar(xlsm: bytes, general: dict, filas: list[dict]) -> bytes:
    """general: ruc, periodo, razon_social, celular, correo, rectifica (bool), orden_anterior, complementarios (bool: va el Excel de la cadena)."""
    anio, mes = partes(general["periodo"])
    if not 2019 <= anio <= 2028:
        raise ErrorPlantilla(f"El Excel de SUNAT no tiene el año {anio}.")
    entrada = zipfile.ZipFile(io.BytesIO(xlsm))
    textos = _Textos(entrada.read(TEXTOS).decode("utf-8"))
    rectifica = 1 if general.get("rectifica") else 2
    listas = {"D13": anio - 2018, "G13": mes, "D22": 1 if general.get("complementarios") else 2, "D23": rectifica}

    hoja1 = entrada.read(HOJA_GENERAL).decode("utf-8")
    for celda, valor in {"F12": int(general["ruc"]), **listas, "F18": general["razon_social"], "F20": general["celular"],
                         "F21": general["correo"]}.items():
        hoja1 = _poner(hoja1, celda, valor, textos)
    if rectifica == 1:
        # como al elegir «Sí» en la lista: si la celda sigue en gris, la macro borra el número antes de generar los archivos
        hoja1 = _poner(hoja1, "D24", "H", textos)
        hoja1 = _poner(hoja1, "F24", general["orden_anterior"], textos, BLANCO)

    # la hoja BENEFICIARIOS pesa más de 200 MB abierta: se cambia el comienzo y el resto se copia por partes
    origen = entrada.open(HOJA_BF)
    fin, inicio = f'<row r="{PRIMERA_FILA + len(filas)}"'.encode(), b""
    while fin not in inicio:
        bloque = origen.read(1 << 16)
        if not bloque:
            raise ErrorPlantilla("La hoja BENEFICIARIOS no tiene suficientes filas.")
        inicio += bloque
    corte = inicio.index(fin)
    cabeza, resto = _con_aviso(inicio[:corte].decode("utf-8")), inicio[corte:]
    for i, fila in enumerate(filas):
        gris = apagadas(fila)
        for columna in COLUMNAS:
            celda = f"{columna}{PRIMERA_FILA + i}"
            if columna in gris:
                cabeza = _poner(cabeza, celda, "", textos, GRIS)
            elif fila.get(columna) not in (None, ""):
                cabeza = _poner(cabeza, celda, _valor_celda(fila[columna]), textos, FECHA_EN_TEXTO if columna in FECHAS else None)

    controles = {f"xl/ctrlProps/ctrlProp{n}.xml": v for n, v in zip((1, 2, 3, 4), listas.values())}
    destino = io.BytesIO()
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as salida:
        for info in entrada.infolist():
            nombre = info.filename
            if nombre == HOJA_BF:
                nueva = zipfile.ZipInfo(nombre, info.date_time)
                nueva.compress_type = zipfile.ZIP_DEFLATED
                with salida.open(nueva, "w", force_zip64=True) as f:
                    f.write(cabeza.encode("utf-8"))
                    f.write(resto)
                    while bloque := origen.read(1 << 20):
                        f.write(bloque)
            elif nombre == HOJA_GENERAL:
                salida.writestr(info, hoja1.encode("utf-8"))
            elif nombre == TEXTOS:
                salida.writestr(info, textos.guardar())
            elif nombre in controles:
                xml = entrada.read(nombre).decode("utf-8")
                salida.writestr(info, re.sub(r' sel="\d+"', f' sel="{controles[nombre]}"', xml).encode("utf-8"))
            else:
                salida.writestr(info, entrada.read(nombre))
    return destino.getvalue()


def comprobar(xlsm: bytes, general: dict, filas: list[dict]) -> None:
    """Vuelve a abrir el Excel llenado y compara celda por celda con lo que se quiso escribir."""
    from .lectores import _celdas, _hojas, ET, N
    z = zipfile.ZipFile(io.BytesIO(xlsm))
    hojas = _hojas(z)
    textos = ["".join(t.text or "" for t in si.iter(N + "t")) for si in ET.fromstring(z.read(TEXTOS)).findall(N + "si")]
    g = _celdas(z, hojas["DATOS GENERALES"], textos, 26)
    estilos: dict[str, str] = {}
    b = _celdas(z, hojas["BENEFICIARIOS"], textos, PRIMERA_FILA + len(filas) + 1, estilos)
    anio, mes = partes(general["periodo"])
    esperado = {"F12": general["ruc"], "D13": str(anio - 2018), "G13": str(mes), "F18": _limpio(general["razon_social"]),
                "F20": general["celular"], "F21": _limpio(general["correo"]), "D22": "1" if general.get("complementarios") else "2", "D23": "1" if general.get("rectifica") else "2"}
    if general.get("rectifica"):
        esperado |= {"D24": "H", "F24": general["orden_anterior"]}
    malas = [k for k, v in esperado.items() if g.get(k, "") != v]
    for i, fila in enumerate(filas):
        gris = apagadas(fila)
        for columna in COLUMNAS:
            celda, valor = f"{columna}{PRIMERA_FILA + i}", "" if columna in gris else fila.get(columna)
            valor = "" if valor in (None, "") else str(_valor_celda(valor))
            fecha_mala = columna in FECHAS and valor and not (estilos.get(celda) == FECHA_EN_TEXTO and re.fullmatch(r"\d\d/\d\d/\d{4}", valor))
            if b.get(celda, "") != _limpio(valor) or fecha_mala:
                malas.append(celda)
    siguiente = PRIMERA_FILA + len(filas)
    malas += [k for k in b if re.fullmatch(rf"[C-Z]{siguiente}|A[A-F]{siguiente}", k)]
    if malas:
        raise ErrorPlantilla("El Excel no quedó como se esperaba en: " + ", ".join(malas))
