"""Valores que cambian con el tiempo (UIT, vencimientos, catálogos). Viven en la carpeta datos/."""
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _leer(nombre: str) -> dict:
    return json.loads((RAIZ / "datos" / nombre).read_text(encoding="utf-8"))


PARAMETROS = _leer("parametros.json")
CATALOGOS = _leer("catalogos.json")
PLANTILLAS = RAIZ / "plantilla"

# Fuentes que la app muestra al usuario
FUENTES = {
    "tramos": ("R.S. 000168-2025/SUNAT", "https://www.sunat.gob.pe/legislacion/superin/2025/000168-2025.pdf"),
    "tramos_antes": ("R.S. 000041-2022/SUNAT", "https://www.sunat.gob.pe/legislacion/superin/2022/041-2022.pdf"),
    "forma": ("R.S. 185-2019/SUNAT", "https://www.sunat.gob.pe/legislacion/superin/2019/185-2019.pdf"),
    "reglamento": ("D.S. 003-2019-EF", "https://www.mef.gob.pe/en/por-instrumento/decreto-supremo/18954-decreto-supremo-n-003-2019-ef/file"),
    "preguntas": ("Preguntas frecuentes de SUNAT", "https://orientacion.sunat.gob.pe/7155-09-preguntas"),
    "emprender": ("Beneficiario final, SUNAT", "https://emprender.sunat.gob.pe/declaracion-pagos/declaracion/beneficiario-final"),
}


def enlace(clave: str) -> str:
    texto, url = FUENTES[clave]
    return f"[{texto}]({url})"
