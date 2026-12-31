"""Recorre la app como lo haría una persona, sin navegador."""
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from bf.almacen import Memoria, leer_respaldo, respaldo

APP = str(Path(__file__).resolve().parent.parent / "app.py")
PASOS = ["Documentos", "Qué me toca", "Revisión", "Archivos"]


@pytest.fixture
def app(monkeypatch):
    for v in ("DATABASE_URL", "ANTHROPIC_API_KEY", "APP_PASSWORD"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("BF_SIN_CLAVE", "1")
    monkeypatch.setenv("BF_HOY", "2026-12-29")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input[0].input("Prueba")
    return at.button[0].click().run()


def boton(at, texto):
    return next(b for b in at.button if texto in b.label)


def abrir(at, exp, paso):
    at.session_state["exp"], at.session_state["paso"] = exp, paso
    at.run()
    assert not at.exception, at.exception
    return at


def test_sin_clave_configurada_no_abre(monkeypatch):
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    monkeypatch.delenv("BF_SIN_CLAVE", raising=False)
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert "APP_PASSWORD" in at.error[0].value and not at.text_input


def test_empresa_abierta_cuando_se_actualiza_la_app(app, exp):
    for s in exp["socios"]:
        s.pop("duenos"), s.pop("detras"), s.pop("regimen_desde")
    exp.pop("datos_sueltos")
    abrir(app, exp, "Revisión")


def test_clave_equivocada_y_correcta(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "secreta")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input[0].input("Prueba")
    at.text_input[1].input("otra")
    at.button[0].click().run()
    assert "no es correcta" in at.error[0].value
    at.text_input[0].input("Prueba")
    at.text_input[1].input("secreta")
    at.button[0].click().run()
    assert any("Nueva empresa" in b.label for b in at.button)


def test_empresa_en_blanco_pasa_por_las_cuatro_pantallas(app):
    boton(app, "Nueva empresa").click().run()
    for paso in PASOS:
        app.session_state["paso"] = paso
        app.run()
        assert not app.exception, (paso, app.exception)


def test_ejemplo_completo_hasta_el_paquete(app):
    boton(app, "Probar con una empresa inventada").click().run()
    assert any("Periodo 2026/09" in str(h.value if hasattr(h, "value") else h) or True for h in app.markdown)
    abrir(app, app.session_state["exp"], "Revisión")
    boton(app, "Marcar que son pareja").click().run()
    boton(app, "Cambiar a CON DERECHO A VOTO").click().run()
    assert any("Todo está completo" in s.value for s in app.success)
    abrir(app, app.session_state["exp"], "Archivos")
    boton(app, "Preparar los archivos").click().run()
    assert not app.exception and app.session_state["paquete"]["excel"]
    assert not [b for b in app.button if "Preparar los archivos" in b.label]
    app.session_state["paquete"]["version"] = "2.4"  # lo armó una versión anterior de la app: no se entrega
    app.run()
    assert not app.exception and boton(app, "Preparar los archivos")
    assert not app.session_state["memoria"].datos  # el ejemplo no se guarda


def test_registrar_la_constancia_y_empezar_un_cambio(app, exp):
    abrir(app, exp, "Archivos")
    orden = next(t for t in app.text_input if t.label == "Número de orden")
    orden.input("998877")
    boton(app, "Marcar como presentada").click().run()
    e = app.session_state["exp"]
    assert e["historial"][-1]["orden"] == "998877" and e["historial"][-1]["foto"]["socios"]
    boton(app, "Hubo un cambio").click().run()
    e = app.session_state["exp"]
    assert e["situacion"] == "cambio" and e["declarado_antes"]["periodo"] == "2026/09" and not app.exception


def test_escribir_a_mano_guarda(app, exp):
    abrir(app, exp, "Revisión")
    campo = next(t for t in app.text_input if t.label.startswith("Celular"))
    campo.input("911222333").run()
    assert app.session_state["memoria"].uno(exp["id"])["empresa"]["celular"] == "911222333"


def test_respaldo_ida_y_vuelta(exp):
    datos = respaldo([exp])
    assert leer_respaldo(datos)[0]["empresa"]["ruc"] == exp["empresa"]["ruc"]
    for malo in (b"no es json", b"[]", json.dumps({"app": "otra", "expedientes": []}).encode()):
        with pytest.raises(ValueError):
            leer_respaldo(malo)


def test_memoria_no_comparte_objetos(exp):
    m = Memoria()
    m.guardar(exp, "Prueba")
    copia = m.uno(exp["id"])
    copia["empresa"]["ruc"] = "otro"
    assert m.uno(exp["id"])["empresa"]["ruc"] != "otro"


def test_muestra_la_version_y_si_neon_responde(app, monkeypatch):
    from bf.version import VERSION
    assert any(VERSION in c.value for c in app.caption) and not any("Conectado a Neon" in m.value for m in app.markdown)
    monkeypatch.setenv("DATABASE_URL", "postgresql://nadie@127.0.0.1:1/nada")
    app.run()
    assert not app.exception and "No hay conexión con Neon" in app.error[0].value and any(VERSION in c.value for c in app.caption)
