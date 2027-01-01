"""De los archivos subidos a los expedientes: abrir ZIP, leer, repartir por empresa y mezclar."""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import date

from . import lectores
from .modelo import (ETIQUETAS, anotar_buen_contribuyente, buscar_socio, datos_socio, declarado_en, empresa_socia_de, foto, fusionar, iguales, nombre_corto,
                     olvidar_porcentajes, relacionar_datos)
from .reglas import corta
from .validaciones import estado

# Primero los documentos con los datos más completos y vigentes. La copia literal va al final: muestra a los fundadores.
PRIORIDAD = ["excel_3800", "ficha_ruc", "matricula", "reporte", "fv710", "fv621", "envio_3800", "archivo_sunat", "formato_bf",
             "dni", "acta_matrimonio", "nota", "copia_literal", "escritura", "tabla_socios"]
SIN_DATOS = ("sin_uso", "utilitario")


def huella(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()[:16]


def leer_archivos(subidos: list[tuple[str, bytes]], avisar: Callable[[int, int, str], None] | None = None) -> list[dict]:
    """Abre los ZIP y lee todo lo que tiene texto. Los escaneos quedan con tipo «escaneo»."""
    archivos = [a for nombre, datos in subidos for a in lectores.expandir(nombre, datos)]
    leidos = []
    for i, a in enumerate(archivos):
        if avisar:
            avisar(i, len(archivos), a["nombre"])
        try:
            lectura = lectores.leer(a["nombre"], a["datos"])
        except Exception:  # un PDF dañado o con contraseña no debe detener a los demás
            lectura = {"tipo": "error", "via": "", "avisos": ["No se pudo abrir. Puede estar dañado o tener contraseña."]}
        leidos.append({**a, "huella": huella(a["datos"]), "lectura": lectura})
    return leidos


def ruc_de(leido: dict) -> str:
    return leido.get("va_en") or (leido["lectura"].get("empresa") or {}).get("ruc", "")


def de_la_abierta(leido: dict, ruc_abierto: str) -> dict:
    return {**leido, "va_en": ruc_abierto}


def repartir(leidos: list[dict], ruc_abierto: str = "", hay_abierto: bool = False, socias: set[str] = frozenset()) -> dict[str, list[dict]]:
    """RUC → documentos. Los que no dicen su RUC (DNI, escaneos) se asignan por carpeta; '' son los que nadie reclama.

    socias: RUC de las empresas socias de la que está abierta. Sus documentos son de este expediente, no de otra empresa.
    """
    if hay_abierto:
        leidos = [de_la_abierta(x, ruc_abierto) if ruc_de(x) in socias else x for x in leidos]
    grupos: dict[str, list[dict]] = {}
    por_carpeta: dict[str, set[str]] = {}
    for x in leidos:
        ruc = ruc_de(x)
        if ruc:
            grupos.setdefault(ruc, []).append(x)
            ruta = x["carpeta"]
            while True:  # la carpeta y todas las que la contienen
                por_carpeta.setdefault(ruta, set()).add(ruc)
                if not ruta:
                    break
                ruta = ruta.rpartition("/")[0]
    unico = ruc_abierto if hay_abierto else (next(iter(grupos)) if len(grupos) == 1 else "")
    for x in leidos:
        if ruc_de(x):
            continue
        ruta, destino = x["carpeta"], ""
        while ruta and not destino:
            if len(por_carpeta.get(ruta, ())) == 1:
                destino = next(iter(por_carpeta[ruta]))
            ruta = ruta.rpartition("/")[0]
        grupos.setdefault(destino or unico, []).append(x)
    return grupos


def aplicar(exp: dict, leidos: list[dict]) -> list[dict]:
    """Mezcla los documentos en el expediente, por prioridad. Devuelve lo que se anotó de cada uno."""
    orden = lambda x: PRIORIDAD.index(x["lectura"]["tipo"]) if x["lectura"]["tipo"] in PRIORIDAD else len(PRIORIDAD)
    exp["documentos"] = [d for d in exp["documentos"] if d["tipo"] != "tabla_socios" or d["tomado"]]  # la que no se pudo usar se vuelve a intentar
    conocidos = {d["huella"] for d in exp["documentos"]}
    anotados, juntos = [], {}
    for x in sorted(leidos, key=orden):
        lectura = x["lectura"]
        if x["huella"] in conocidos and not empresa_socia_de(exp, lectura):
            anotar_buen_contribuyente(exp, lectura)  # las fichas leídas antes de que la app mirara este dato
        if lectura["tipo"] in SIN_DATOS or x["huella"] in conocidos:
            continue
        nombre = _nombre_unico(exp, x["nombre"], x["carpeta"])
        presentada = lectura["tipo"] == "formato_bf" and estado(exp, date.today())["clave"] == "presentado"
        firmas = _formato_firmado(exp, lectura, presentada) if lectura["tipo"] == "formato_bf" else []
        tomado = fusionar(exp, lectura, nombre)
        if firmas:
            tomado = firmas
            if presentada:  # no queda nada por confirmar
                for s in exp["socios"]:
                    s["pendientes"] = [c for c in s["pendientes"] if c != "fecha_formato"]
        juntos[nombre] = _personas_con(x, leidos)
        entrada = {"nombre": nombre, "tipo": lectura["tipo"], "via": lectura.get("via", ""), "tomado": tomado,
                   "avisos": list(lectura.get("avisos", [])), "errores": lectura.get("errores", []),
                   "huella": x["huella"], "fecha": date.today().isoformat()}
        exp["documentos"].append(entrada)
        conocidos.add(x["huella"])
        anotados.append(entrada)
    relacionar_datos(exp, juntos)
    olvidar_porcentajes(exp)
    for orden in {(x["lectura"].get("constancia") or {}).get("orden") for x in leidos} - {None, ""}:
        _ya_declaro(exp, orden)
    return anotados


COMPARA = ("num_doc", "nombres", "nacimiento", "domicilio", "estado_civil", "doc_conyuge", "regimen", "acciones")


def _formato_firmado(exp: dict, lectura: dict, presentada: bool) -> list[str]:
    """El escaneo del formato: cierra el pendiente solo si se ve la firma certificada y su fecha. Devuelve lo que se anotó de cada socio.

    Si la empresa ya presentó, no toca lo declarado: si el formato dice otra cosa, lo avisa.
    """
    firma, hoy, anotado = lectura.get("firma") or {}, date.today().isoformat(), []
    avisos = lectura.setdefault("avisos", [])
    for p in lectura.get("personas") or []:
        fecha = firma.get("fecha") or p.get("fecha_formato", "")
        p.pop("fecha_formato", None)
        vale = bool(firma.get("certificada") and fecha and fecha <= hoy)
        s = buscar_socio(exp, p.get("num_doc", ""), p.get("nombres", ""))
        if s:
            quien, d = nombre_corto(exp, s), {**s, **datos_socio(exp, s)}
            if presentada:
                for campo in COMPARA:
                    if p.get(campo) and d.get(campo) and not iguales(campo, d[campo], p[campo]):
                        avisos.append(f"{quien}: el formato no coincide con lo que está en la app en {ETIQUETAS[campo].lower()}. Compáralo. Si lo correcto es lo del formato, usa «Había un error».")
                for campo in set(p) - {"num_doc", "nombres"}:
                    del p[campo]
                p["num_doc"], p["nombres"] = d["num_doc"], d["nombres"]
            if vale:
                anotado.append(f"formato firmado de {quien}, del {corta(fecha)}")
            else:
                anotado.append(f"formato de {quien}, que sigue pendiente")
                avisos.append(f"{quien}: " + ("la firma está certificada, pero no se lee bien la fecha. " if firma.get("certificada") else "no se ve la firma certificada por el notario. ") +
                              "Si está bien, escribe la fecha en que lo entregó.")
            if vale and s["fecha_formato"] >= fecha:
                vale = False  # la fecha en que lo entregó, que es igual o posterior a la del notario, ya está anotada
            elif vale:
                s["fecha_formato"] = ""
        if vale:
            p["fecha_formato"] = fecha
    if presentada and anotado:
        lectura["empresa"] = {}
    return anotado


def _personas_con(x: dict, leidos: list[dict]) -> list[dict]:
    """De quiénes son los DNI que se subieron junto con este archivo: los de su carpeta o, si ahí no hay, todos."""
    dni = [(y["carpeta"], p) for y in leidos if y["lectura"]["tipo"] == "dni" for p in y["lectura"].get("personas") or [] if p.get("num_doc") or p.get("nombres")]
    return [p for carpeta, p in dni if carpeta == x["carpeta"]] or [p for _, p in dni]


def _ya_declaro(exp: dict, orden: str) -> None:
    """La constancia responde sola la pregunta «¿ya declaró?». Si se está preparando una corrección, da el número de la que se corrige."""
    from .reglas import que_me_toca
    from .validaciones import bloqueos, presentada
    envio = next((h for h in exp["historial"] if h.get("orden") == orden), None)
    if not envio or not envio.get("periodo"):
        return
    hoy = date.today()
    if exp["situacion"] == "error" and not exp["orden_anterior"] and exp["periodo_anterior"] in ("", envio["periodo"]):
        exp["periodo_anterior"], exp["orden_anterior"] = envio["periodo"], orden
    elif exp["situacion"] in ("", "primera") and not presentada(exp, que_me_toca(exp, hoy)):
        exp["situacion"] = "sin_cambios"
    if exp["situacion"] in ("primera", "sin_cambios") and not envio.get("foto") and not declarado_en(exp, envio["periodo"]) and not bloqueos(exp, hoy):
        envio["foto"] = foto(exp)  # se preparó aquí: lo declarado es lo que hay ahora


def _nombre_unico(exp: dict, nombre: str, carpeta: str) -> str:
    """«IGV RENTA MENSUAL.pdf» puede venir 12 veces: se distingue por su carpeta."""
    usados = {d["nombre"] for d in exp["documentos"]}
    if nombre not in usados:
        return nombre
    if carpeta:
        nombre = f"{carpeta.rpartition('/')[2]} - {nombre}"
    base, punto, extension = nombre.rpartition(".")
    candidato, n = nombre, 2
    while candidato in usados:
        candidato, n = f"{base or nombre} ({n}){punto if base else ''}{extension if base else ''}", n + 1
    return candidato


def carpeta_visible(carpeta: str) -> str:
    """El nombre que dice algo: «CLIENTE UNO», no «FV3800UtilitarioExcel»."""
    partes = [p for p in carpeta.split("/") if p and not p.lower().startswith("fv3800utilitario")]
    return partes[-1] if partes else ""


def reclamar(sueltos: list[dict], expedientes: list[dict]) -> tuple[dict[str, list[dict]], list[dict]]:
    """Busca dueño para lo que no venía con RUC: por razón social, o por una persona que ya figura en una sola empresa."""
    asignados, resto = {}, []
    for x in sueltos:
        empresa = x["lectura"].get("empresa") or {}
        documentos = {p.get("num_doc") for p in x["lectura"].get("personas") or []} - {None, ""}
        candidatos = []
        for e in expedientes:
            suyos = {e["representante"]["num_doc"], *(s["num_doc"] for s in e["socios"]), *(s["doc_conyuge"] for s in e["socios"])} - {""}
            if (empresa.get("ruc") and empresa["ruc"] == e["empresa"]["ruc"]) or documentos & suyos or empresa_socia_de(e, x["lectura"]) or \
                    (empresa.get("razon_social") and e["empresa"]["razon_social"] and iguales("razon_social", empresa["razon_social"], e["empresa"]["razon_social"])):
                candidatos.append(e["id"])
        if len(set(candidatos)) == 1:
            asignados.setdefault(candidatos[0], []).append(x)
        else:
            resto.append(x)
    if len(asignados) == 1:  # lo que no dice de quién es va con lo que se subió junto
        anonimos = [x for x in resto if _sin_dueno(x["lectura"])]
        next(iter(asignados.values())).extend(anonimos)
        resto = [x for x in resto if x not in anonimos]
    return asignados, resto


def _sin_dueno(lectura: dict) -> bool:
    personas = lectura.get("personas") or []
    return bool(lectura.get("datos") or personas) and not lectura.get("empresa") and not any(p.get("num_doc") or p.get("nombres") for p in personas)


def escaneos(leidos: list[dict]) -> list[dict]:
    return [x for x in leidos if x["lectura"]["tipo"] == "escaneo"]


def sin_leer(leido: dict, motivo: str) -> dict:
    """Lo que no leyó Claude queda anotado con el motivo. De un mensaje se conserva la fecha de matrimonio, que se lee sin IA."""
    if basica := leido["lectura"].get("basica"):
        return {**leido, "lectura": {**basica, "avisos": [f"Solo se tomó la fecha de matrimonio. {motivo}"]}}
    return {**leido, "lectura": {"tipo": "escaneo", "via": "", "avisos": [motivo]}}


def con_claude(leidos: list[dict], leer_ia: Callable[[list[dict]], list[dict]], agrupar: Callable[[list[dict]], list[list[dict]]],
               avisar: Callable[[str], None] | None = None) -> list[dict]:
    """Reemplaza los escaneos por lo que leyó Claude. Si algo falla, el archivo queda anotado con el motivo."""
    pendientes, salida = escaneos(leidos), [x for x in leidos if x["lectura"]["tipo"] != "escaneo"]
    for grupo in agrupar(pendientes):
        if avisar:
            avisar(", ".join(a["nombre"] for a in grupo))
        base = {"carpeta": grupo[0]["carpeta"], "datos": b""}
        try:
            lecturas = leer_ia(grupo)
        except Exception as e:
            motivo = str(e) if type(e).__name__ == "LecturaFallida" else "No se pudo leer. Escribe los datos a mano."
            salida += [sin_leer(a, motivo) for a in grupo]
            continue
        vistos = set()
        for i, lectura in enumerate(lecturas):
            nombres = lectura.pop("archivos", [])
            vistos.update(nombres)
            marca = "".join(a["huella"] for a in grupo if a["nombre"] in nombres) + str(i)
            salida.append({**base, "nombre": " + ".join(nombres), "huella": huella(marca.encode()), "lectura": lectura})
        salida += [sin_leer(a, "Claude no reconoció datos en este archivo.") for a in grupo if a["nombre"] not in vistos]
    return salida


# ── Qué documentos faltan ─────────────────────────────────────────────────────
def que_falta(exp: dict) -> list[dict]:
    """Lista corta: qué documento conviene subir todavía y para qué."""
    from .control import aparte, documentos
    from .modelo import datos_socio
    if aparte(exp):
        return documentos(exp, date.today())
    from .reglas import INICIO_NUEVAS, a_fecha, calcular_ingresos
    tipos, e = {d["tipo"] for d in exp["documentos"]}, exp["empresa"]
    lista = []

    def pedir(nombre: str, para: str, listo: bool) -> None:
        lista.append({"nombre": nombre, "para": para, "listo": listo})

    pedir("Ficha RUC", "Datos de la empresa, del gerente y de los socios.", "ficha_ruc" in tipos or bool(e["ruc"] and e["fecha_inscripcion"]))
    personas = [exp["representante"]] + [datos_socio(exp, s) for s in exp["socios"] if not s["es_rep"] and not s["es_empresa"]]
    completos = all(p["num_doc"] and p["nacimiento"] and p["domicilio"] for p in personas) and len(personas) > 0 and bool(exp["socios"])
    pedir("DNI de cada socio y del gerente", "Nombre exacto, nacimiento, estado civil y domicilio.", completos and "dni" in tipos)
    pedir("Copia literal o escritura", "Acciones, valor nominal y fecha cierta. Si hubo ventas de acciones, también la matrícula.",
          bool(tipos & {"copia_literal", "escritura", "matricula"}))
    inscripcion = a_fecha(e["fecha_activacion"]) or a_fecha(e["fecha_inscripcion"])
    nueva = bool(inscripcion and inscripcion >= INICIO_NUEVAS)
    if exp["situacion"] in ("", "primera", "otro_periodo") and not nueva and not exp["obligada_antes"]:
        pedir("Declaración anual 2024, o reporte tributario emitido desde 2025", "Ingresos de 2024: definen qué periodo le toca.",
              calcular_ingresos(exp["ingresos_2024"])["monto"] is not None or exp["sin_declaraciones_2024"])
    if exp["situacion"] in ("cambio", "error", "otro_periodo"):
        pedir("Excel y constancia de la declaración anterior", "Para partir de lo ya declarado y tener el número de orden.",
              bool(exp["declarado_antes"] or exp["historial"]))
    return lista
