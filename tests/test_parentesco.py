"""Parentesco entre socios: quién es quién, qué fila sale en el Excel. Todo inventado."""
import pytest

from bf import impresos, modelo, validaciones


@pytest.fixture
def familia(exp):
    """Ana (50%) es la madre de Luis (50%)."""
    ana, luis = exp["socios"]
    ana["parientes"], luis["parientes"] = [], []
    ana["acciones"] = luis["acciones"] = 5000.0
    return exp, ana, luis


def _indirectas(exp):
    return [(f["F"], f["S"], f["U"]) for f in modelo.filas(exp) if f.get("R") == "02"]


def test_el_codigo_dice_que_es_el_titular_del_beneficiario(familia):
    exp, ana, luis = familia
    modelo.marcar_pariente(exp, luis["id"], ana["id"], "02")
    assert _indirectas(exp) == []  # con 10% o más cada uno, la fila es criterio del contador
    luis["parientes"][0]["fila"] = True
    doc = {s["id"]: modelo.datos_socio(exp, s)["num_doc"] for s in (ana, luis)}
    assert _indirectas(exp) == [(doc[luis["id"]], "02", doc[ana["id"]])]


def test_se_anota_en_las_dos_fichas_y_se_quita_de_las_dos(familia):
    exp, ana, luis = familia
    for codigo, reves in modelo.AL_REVES.items():
        modelo.marcar_pariente(exp, luis["id"], ana["id"], codigo)
        assert [p["relacion"] for p in luis["parientes"]] == [codigo] and [p["relacion"] for p in ana["parientes"]] == [reves]
        assert modelo.AL_REVES[reves] == codigo and modelo.nombre_parentesco(codigo)
    modelo.marcar_pariente(exp, luis["id"], ana["id"], "")
    assert ana["parientes"] == luis["parientes"] == []


def test_hijo_con_menos_de_diez_agrega_su_fila(familia, hoy):
    exp, ana, luis = familia
    ana["acciones"], luis["acciones"] = 9500.0, 500.0
    modelo.marcar_pariente(exp, luis["id"], ana["id"], "02")
    assert [x[1] for x in _indirectas(exp)] == ["02"]
    assert all(a["califica"] for a in modelo.analizar(exp))


def test_madre_con_menos_de_diez_se_declara_y_avisa_que_falta_el_codigo(familia, hoy):
    exp, ana, luis = familia
    ana["acciones"], luis["acciones"] = 500.0, 9500.0
    modelo.marcar_pariente(exp, luis["id"], ana["id"], "02")
    assert all(a["califica"] for a in modelo.analizar(exp))
    ana["parientes"][0]["fila"] = True  # aunque alguien lo fuerce, no sale un código que SUNAT no tiene
    assert _indirectas(exp) == []
    assert any("no trae ese vínculo (hijo(a))" in h["texto"] for h in validaciones.revisar(exp, hoy) if h["donde"] == ana["id"])
    assert impresos.formato_bf(exp, ana).startswith(b"%PDF")
