import io
import math

import numpy as np
import pytest

from sheetmetal import dxf
from sheetmetal import loft as LO
from sheetmetal import model as M

ezdxf = pytest.importorskip("ezdxf")


def _read(text):
    return ezdxf.read(io.StringIO(text))


def test_folded_flat_pattern_in_mm_and_inches():
    p = M.rectangle(0.3, 0.2)
    p, a = M.add_flange(p, 0, 0, math.pi / 2, 0.05)
    p, b = M.add_flange(p, 0, 1, -math.pi / 2, 0.04)
    rep = M.flat_report(p)
    for unit, code, k in (("mm", 4, 1000.0), ("ft-in", 1, 1 / 0.0254), ("ft", 2, 1 / 0.3048), ("cm", 5, 100.0)):
        doc = _read(dxf.dxf_text(p, unit))
        assert doc.header["$INSUNITS"] == code
        msp = doc.modelspace()
        polys = [e for e in msp if e.dxftype() == "POLYLINE"]
        assert len(polys) == 1 and polys[0].is_closed
        P = np.array([(v.dxf.location.x, v.dxf.location.y) for v in polys[0].vertices])
        w, h = P.max(0) - P.min(0)
        assert max(w, h) == pytest.approx(rep["size"][0] * k, rel=1e-6)
        assert min(w, h) == pytest.approx(rep["size"][1] * k, rel=1e-6)
        bends = [e for e in msp if e.dxftype() == "LINE" and e.dxf.layer == "BEND"]
        texts = sorted(e.dxf.text for e in msp if e.dxftype() == "TEXT")
        assert len(bends) == 2 and len(texts) == 2
    assert texts[0].startswith("-90%%d ") and texts[1].startswith("90%%d ")


def test_loft_flat_pattern():
    p = LO.new_loft({"shape": "rect", "w": 0.4, "d": 0.4}, {"shape": "circle", "dia": 0.26}, 0.32)
    doc = _read(dxf.dxf_text(p, "mm"))
    msp = doc.modelspace()
    polys = [e for e in msp if e.dxftype() == "POLYLINE"]
    assert len(polys) == 1
    P = np.array([(v.dxf.location.x, v.dxf.location.y) for v in polys[0].vertices])
    x, y = P[:, 0], P[:, 1]
    area = 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
    assert area == pytest.approx(LO.report(p)["area"] * 1e6, rel=1e-6)
    assert sum(1 for e in msp if e.dxftype() == "LINE" and e.dxf.layer == "BEND") == 8


def test_bend_label_styles():
    up = math.radians(90.0); dn = math.radians(125.0)
    assert dxf.bend_text(up, True, {}) == "90%%d"
    assert dxf.bend_text(dn, False, {}) == "-125%%d"
    assert dxf.bend_text(math.radians(53.13), False, {}) == "-53.1%%d"
    assert dxf.bend_text(dn, False, {"measure": "included"}) == "-55%%d"
    assert dxf.bend_text(up, True, {"style": "updown", "up": "HAUT"}) == "90%%d HAUT"
