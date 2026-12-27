import math

import numpy as np
import pytest

from sheetmetal import dxf
from sheetmetal import loft as LO
from sheetmetal import meshflat as MF
from tests.test_model import manifold_and_volume


def _hopper_half():
    """Half a hopper drawn as plain faces: round Ø300 at the bottom, 900 × 700 at the top
    (only the y ≥ 0 half), 400 high, with 35 mm horizontal rims on three sides."""
    c = np.array([3.8173, 0.0]); R = 0.15; z1 = 0.4
    arc = [(c[0] + R * math.cos(math.pi - k * math.pi / 12), R * math.sin(math.pi - k * math.pi / 12), 0.0)
           for k in range(13)]
    x0, x1, y1 = 3.3673, 4.2673, 0.35
    A, B = (x0, y1, z1), (x1, y1, z1)
    faces = []
    for k in range(6):                                   # cone at A, then the long flat face, cone at B
        faces.append([A, arc[k + 1], arc[k]])
    faces.append([A, B, arc[6]])
    for k in range(6, 12):
        faces.append([B, arc[k + 1], arc[k]])
    faces.append([arc[0], A, (x0, 0.0, z1)])
    faces.append([arc[12], (x1, 0.0, z1), B])
    faces.append([(x1, 0, z1), (x1 + 0.035, 0, z1), (x1 + 0.035, y1 - 0.035, z1), B])
    faces.append([A, (x0 - 0.035, y1 - 0.035, z1), (x0 - 0.035, 0, z1), (x0, 0, z1)])
    faces.append([B, (x1 - 0.035, y1 + 0.035, z1), (x0 + 0.035, y1 + 0.035, z1), A])
    return faces


def test_hopper_half_unfolds_exactly():
    part = MF.new_surface(_hopper_half(), t=0.002)
    rep = MF.report(part)
    assert rep["mismatch"] < 1e-9 and rep["overlaps"] == 0 and rep["pieces"] == 1
    assert sorted(round(math.degrees(abs(a)), 1) for _i, _j, a in rep["bends"]) == [53.1, 53.1, 63.4]
    # the transition alone has the area of half the parametric loft
    tr = MF.new_surface(_hopper_half()[:15])
    full = LO.new_loft({"shape": "circle", "dia": 0.3}, {"shape": "rect", "w": 0.9, "d": 0.7}, 0.4, segments=24)
    assert 2 * MF.report(tr)["area"] == pytest.approx(LO.report(full)["area"], rel=1e-3)
    bad, vol = manifold_and_volume(*MF.solid(part))
    assert bad == 0 and vol == pytest.approx(rep["area"] * 0.002, rel=0.2)   # shown thicker at sharp creases
    part["flat"] = True
    bad, vol = manifold_and_volume(*MF.solid(part))
    assert bad == 0 and vol == pytest.approx(rep["area"] * 0.002, rel=1e-9)


def test_hopper_dxf():
    import io
    ezdxf = pytest.importorskip("ezdxf")
    part = MF.new_surface(_hopper_half())
    doc = ezdxf.read(io.StringIO(dxf.dxf_text(part, "mm")))
    msp = doc.modelspace()
    assert sum(1 for e in msp if e.dxftype() == "POLYLINE") == 1
    assert sum(1 for e in msp if e.dxftype() == "LINE" and e.dxf.layer == "BEND") == 3


def test_a_dome_is_not_developable():
    faces = []
    n, m = 12, 4
    def p(i, j):
        th = math.pi / 2 * j / m; ph = 2 * math.pi * i / n
        return (math.cos(th) * math.cos(ph), math.cos(th) * math.sin(ph), math.sin(th))
    for j in range(m - 1):
        for i in range(n):
            faces.append([p(i, j), p(i + 1, j), p(i + 1, j + 1), p(i, j + 1)])
    rep = MF.report(MF.new_surface(faces))
    assert rep["mismatch"] > 0.01
