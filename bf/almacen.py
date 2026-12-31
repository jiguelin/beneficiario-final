"""Guarda los expedientes en Neon (Postgres). Sin base configurada, la app funciona igual y se guarda con un archivo."""
from __future__ import annotations

import json
from datetime import date

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .modelo import al_dia, titulo

ESQUEMA = """
create table if not exists bf_expedientes (
    id text primary key,
    ruc text not null default '',
    razon_social text not null default '',
    datos jsonb not null,
    version integer not null default 1,
    actualizado timestamptz not null default now(),
    actualizado_por text not null default ''
);
create index if not exists bf_expedientes_ruc on bf_expedientes (ruc);
create table if not exists bf_movimientos (
    id bigint generated always as identity primary key,
    expediente text not null,
    fecha timestamptz not null default now(),
    autor text not null,
    accion text not null
);
create index if not exists bf_movimientos_expediente on bf_movimientos (expediente, fecha desc);
"""


class CambioAjeno(Exception):
    """Otra persona guardó esta empresa después de que se abrió."""


class Almacen:
    def __init__(self, url: str):
        self.url = url

    def crear_tablas(self) -> None:
        with self._conexion() as c:
            c.execute(ESQUEMA)

    def _conexion(self) -> psycopg.Connection:
        # una conexión corta por operación: Neon se duerme y las conexiones largas se cortan
        return psycopg.connect(self.url, row_factory=dict_row, connect_timeout=15)

    def responde(self) -> bool:
        try:
            with self._conexion() as c:
                return bool(c.execute("select 1").fetchone())
        except psycopg.Error:
            return False

    def todos(self) -> list[dict]:
        with self._conexion() as c:
            filas = c.execute("select id, version, datos, actualizado, actualizado_por from bf_expedientes "
                              "order by lower(razon_social), ruc").fetchall()
        return [{**f, "datos": {**al_dia(f["datos"]), "version": f["version"]}} for f in filas]

    def uno(self, eid: str) -> dict | None:
        with self._conexion() as c:
            f = c.execute("select version, datos from bf_expedientes where id = %s", (eid,)).fetchone()
        return {**al_dia(f["datos"]), "version": f["version"]} if f else None

    def guardar(self, exp: dict, autor: str, accion: str = "") -> int:
        """Guarda solo si nadie lo cambió mientras tanto. Devuelve la nueva versión."""
        datos, e = Jsonb({k: v for k, v in exp.items() if k != "version"}), exp["empresa"]
        with self._conexion() as c:
            if exp["version"]:
                f = c.execute("update bf_expedientes set datos = %s, ruc = %s, razon_social = %s, version = version + 1, "
                              "actualizado = now(), actualizado_por = %s where id = %s and version = %s returning version",
                              (datos, e["ruc"], titulo(exp), autor, exp["id"], exp["version"])).fetchone()
            else:
                f = c.execute("insert into bf_expedientes (id, datos, ruc, razon_social, actualizado_por) values (%s, %s, %s, %s, %s) "
                              "on conflict (id) do nothing returning version",
                              (exp["id"], datos, e["ruc"], titulo(exp), autor)).fetchone()
            if not f:
                raise CambioAjeno
            if accion:
                c.execute("insert into bf_movimientos (expediente, autor, accion) values (%s, %s, %s)", (exp["id"], autor, accion))
        exp["version"] = f["version"]
        return f["version"]

    def borrar(self, eid: str, autor: str, nombre: str) -> None:
        with self._conexion() as c:
            c.execute("delete from bf_expedientes where id = %s", (eid,))
            c.execute("insert into bf_movimientos (expediente, autor, accion) values (%s, %s, %s)", (eid, autor, f"Borró {nombre}"))

    def movimientos(self, eid: str, limite: int = 30) -> list[dict]:
        with self._conexion() as c:
            return c.execute("select fecha, autor, accion from bf_movimientos where expediente = %s order by fecha desc limit %s",
                             (eid, limite)).fetchall()


class Memoria:
    """Mismo uso que Almacen, pero vive en la sesión del navegador. Al cerrar la pestaña se pierde."""

    def __init__(self):
        self.datos: dict[str, dict] = {}
        self.notas: list[dict] = []

    def todos(self) -> list[dict]:
        copias = [json.loads(json.dumps(d)) for d in self.datos.values()]
        return [{"id": d["id"], "version": d["version"], "datos": d, "actualizado": None, "actualizado_por": ""}
                for d in sorted(copias, key=lambda d: titulo(d).lower())]

    def uno(self, eid: str) -> dict | None:
        return json.loads(json.dumps(self.datos[eid])) if eid in self.datos else None

    def guardar(self, exp: dict, autor: str, accion: str = "") -> int:
        exp["version"] += 1
        self.datos[exp["id"]] = json.loads(json.dumps(exp))
        if accion:
            self.notas.insert(0, {"expediente": exp["id"], "fecha": None, "autor": autor, "accion": accion})
        return exp["version"]

    def borrar(self, eid: str, autor: str, nombre: str) -> None:
        self.datos.pop(eid, None)

    def movimientos(self, eid: str, limite: int = 30) -> list[dict]:
        return [n for n in self.notas if n["expediente"] == eid][:limite]


# ── Respaldo en archivo ───────────────────────────────────────────────────────
def respaldo(expedientes: list[dict]) -> bytes:
    return json.dumps({"app": "beneficiario-final", "fecha": date.today().isoformat(), "expedientes": expedientes},
                      ensure_ascii=False, indent=1).encode("utf-8")


def leer_respaldo(datos: bytes) -> list[dict]:
    try:
        contenido = json.loads(datos.decode("utf-8"))
        lista = contenido["expedientes"]
        if contenido.get("app") != "beneficiario-final" or not all(isinstance(e, dict) and "empresa" in e and "socios" in e for e in lista):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError("Ese archivo no es un respaldo de esta app.") from None
    return [al_dia(e) for e in lista]
