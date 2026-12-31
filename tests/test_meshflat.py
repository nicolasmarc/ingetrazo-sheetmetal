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


# --------------------------------------------------------------------------- thickness side, symmetry
def _L(a=0.1, b=0.06, W=0.05):
    from sheetmetal import meshflat as MF
    polys = [[(-a, 0, 0), (0, 0, 0), (0, W, 0), (-a, W, 0)], [(0, 0, 0), (0, 0, b), (0, W, b), (0, W, 0)]]
    p = MF.new_surface(polys, t=0.002); p["r"] = 0.002; p["k"] = 0.44
    return p


def test_thickness_side_gives_the_classic_flat_length():
    import math
    from sheetmetal import meshflat as MF, rules
    p = _L(); t, r, k = 0.002, 0.002, 0.44
    BA = rules.bend_allowance(math.pi / 2, r, t, k)
    want = {"neutral": 0.16, "mid": 0.16 - 2 * (r + t / 2) + BA,
            "pos": 0.16 - 2 * (r + t) + BA,            # the L bends toward its normal: metal inside, faces drawn outside
            "neg": 0.16 - 2 * r + BA}
    for side, L in want.items():
        rp = MF.report(dict(p, side=side))
        assert rp["size"][0] == pytest.approx(L, abs=1e-9), side
        assert rp["mismatch"] < 1e-9
    # a bend line made of several edges moves as one
    polys = []
    for j in range(3):
        y0, y1 = 0.05 * j / 3, 0.05 * (j + 1) / 3
        polys += [[(-0.1, y0, 0), (0, y0, 0), (0, y1, 0), (-0.1, y1, 0)], [(0, y0, 0), (0, y0, 0.06), (0, y1, 0.06), (0, y1, 0)]]
    q = MF.new_surface(polys, t=0.002); q["r"] = 0.002; q["k"] = 0.44; q["side"] = "neg"
    rp = MF.report(q)
    assert rp["size"][0] == pytest.approx(want["neg"], abs=1e-9) and rp["mismatch"] < 1e-9


def test_thickness_side_puts_the_metal_on_one_side():
    from sheetmetal import meshflat as MF
    for side, lo, hi in (("pos", 0.0, 0.002), ("neg", -0.002, 0.0), ("mid", -0.001, 0.001)):
        V, F = MF.solid(dict(_L(), side=side))
        V = np.asarray(V)
        flat_leg = V[V[:, 0] < -0.02]                   # on the leg lying in z = 0
        assert flat_leg[:, 2].min() == pytest.approx(lo, abs=1e-9), side
        assert flat_leg[:, 2].max() == pytest.approx(hi, abs=1e-9), side
    f = MF.flip(dict(_L(), side="pos"))
    V, _F = MF.solid(f); V = np.asarray(V)
    assert V[V[:, 0] < -0.02][:, 2].min() == pytest.approx(-0.002, abs=1e-9)
    from sheetmetal import dxf
    txt = dxf.dxf_text(dict(_L(), side="pos"))
    assert "R2" in txt


def test_moebius_strip_has_no_side():
    from sheetmetal import meshflat as MF
    n = 6
    tris = []
    for i in range(n):
        a, b = 2 * i, 2 * i + 1
        c, d = (2 * i + 2, 2 * i + 3) if i < n - 1 else (1, 0)     # the last quad closes with a twist
        tris += [[a, c, b], [b, c, d]]
    assert not MF.orientable(tris)
    assert MF.orientable(_L()["tris"])


def _U():
    from sheetmetal import meshflat as MF
    a, b, W = 0.1, 0.06, 0.2
    polys = [[(-W / 2, 0, 0), (W / 2, 0, 0), (W / 2, a, 0), (-W / 2, a, 0)][::-1],
             [(-W / 2, 0, 0), (-W / 2, 0, b), (W / 2, 0, b), (W / 2, 0, 0)][::-1],
             [(-W / 2, a, 0), (W / 2, a, 0), (W / 2, a, b), (-W / 2, a, b)][::-1]]
    p = MF.new_surface(polys, t=0.002); p["side"] = "pos"
    return p


def test_cut_weld_and_live_symmetry():
    from sheetmetal import meshflat as MF, symmetry as SY
    p = _U(); whole = MF.report(p)
    pl = SY.plane((0.03, 0, 0), (1, 0, 0))
    A, B = SY.cut(p, pl)
    aa = SY.area(np.asarray(A["points"]), A["tris"]); ab = SY.area(np.asarray(B["points"]), B["tris"])
    assert aa + ab == pytest.approx(SY.area(np.asarray(p["points"]), p["tris"]))
    assert aa < ab
    w, seam = SY.weld(A, B)
    assert seam > 0
    rw = MF.report(w)
    assert rw["size"] == pytest.approx(whole["size"]) and rw["pieces"] == 1
    _w, none = SY.weld(A, dict(B, points=(np.asarray(B["points"]) + [0, 0, 1.0]).tolist()))
    assert none == 0
    # live: the larger half kept, mirrored about x = 0
    m = SY.set_mirror(p, SY.plane((0, 0, 0), (1, 0, 0)))
    assert max(q[0] for q in m["points"]) <= 1e-12 or min(q[0] for q in m["points"]) >= -1e-12
    rm = MF.report(m)
    assert rm["size"] == pytest.approx(whole["size"]) and rm["pieces"] == 1 and rm["mismatch"] < 1e-9
    V, F = MF.solid(m)
    assert len(F) > 0
    b = SY.bake(m)
    assert "mirror" not in b and len(b["tris"]) == 2 * len(m["tris"])
    with pytest.raises(ValueError):
        SY.cut(p, SY.plane((5, 0, 0), (1, 0, 0)))


def _hopper():
    from sheetmetal import meshflat as MF
    T = [(-0.2, -0.15, 0.25), (0.2, -0.15, 0.25), (0.2, 0.15, 0.25), (-0.2, 0.15, 0.25)]
    B = [(-0.05, -0.05, 0), (0.05, -0.05, 0), (0.05, 0.05, 0), (-0.05, 0.05, 0)]
    p = MF.new_surface([[B[i], B[(i + 1) % 4], T[(i + 1) % 4], T[i]] for i in range(4)], t=0.002)
    p["side"] = "pos"
    return p


def test_a_hopper_opens_along_a_seam():
    from sheetmetal import meshflat as MF, symmetry as SY
    p = _hopper()
    assert MF.report(p)["mismatch"] > 0.1                      # closed round: no flat pattern as is
    pl = SY.plane((0, 0, 0), (1, 0, 0))
    m = SY.set_mirror(p, pl)
    o = SY.open_if_closed(m, SY.mirror_lines(m))
    r = MF.report(o)
    assert o.get("seams") and r["mismatch"] < 1e-9 and r["pieces"] == 1 and not r["overlaps"]
    assert len(r["bends"]) >= 4                                # the 4 corners stay bends, the seam does not
    # by hand: open one corner edge of the whole hopper
    P = np.asarray(p["points"], float)
    i = int(np.argmin(np.linalg.norm(P - [0.05, -0.05, 0], axis=1)))
    j = int(np.argmin(np.linalg.norm(P - [0.2, -0.15, 0.25], axis=1)))
    q = SY.toggle_seam(p, P[i], P[j])
    rq = MF.report(q)
    assert rq["mismatch"] < 1e-9 and rq["pieces"] == 1 and len(rq["bends"]) == 3
    assert "seams" not in SY.toggle_seam(q, P[j], P[i])        # clicked again: closed


def _mitred_hopper(n_holes=7):
    """Half an open hopper: three sloped walls and flat flanges round the top, mitred
    to meet at the two corners without relief, the back flange drilled."""
    import math as _m
    z = 0.4
    back = [(0.3, 0.15, 0), (0.6, 0.15, 0), (0.9, 0.35, z), (0.0, 0.35, z)]
    right = [(0.6, 0.0, 0), (0.9, 0.0, z), (0.9, 0.35, z), (0.6, 0.15, 0)]
    left = [(0.3, 0.15, 0), (0.0, 0.35, z), (0.0, 0.0, z), (0.3, 0.0, 0)]
    fb = [(0.0, 0.35, z), (0.9, 0.35, z), (0.865, 0.385, z), (0.035, 0.385, z)]
    holes = []
    for k in range(n_holes):
        cx = 0.09 + k * 0.12
        holes.append([(cx + 0.006 * _m.cos(a), 0.37 + 0.006 * _m.sin(a), z)
                      for a in [2 * _m.pi * j / 12 for j in range(12)]])
    fr = [(0.9, 0.0, z), (0.935, 0.0, z), (0.935, 0.315, z), (0.9, 0.35, z)]
    fl = [(0.0, 0.0, z), (0.0, 0.35, z), (-0.035, 0.315, z), (-0.035, 0.0, z)]
    return [back, right, left, (fb, holes), fr, fl]


def test_two_bends_at_a_corner_keep_one_corner_and_a_clean_outline():
    """Where two bend lines meet (a hopper's top corner, flanges mitred without relief),
    each face used to move its copy of the corner by its own bend only: the corner split,
    the flat pattern overlapped itself and the DXF outline broke into pieces. And a face
    with many holes (long thin triangles) drifted by a fraction of a micron, enough to
    chain its holes together."""
    from sheetmetal import dxf as DX
    part = MF.new_surface(_mitred_hopper(), t=0.003, k=0.3)
    part["r"] = 0.0032
    for side in ("neg", "pos", "mid", "neutral"):
        part["side"] = side
        assert MF.report(part)["overlaps"] == 0, side
        dr = DX.flat_drawing(part)
        assert len(dr["outline"]) == 1 and len(dr["hole"]) == 7, (side, len(dr["outline"]), len(dr["hole"]))
        assert len(dr["bend"]) == len(MF.bends(part))


def test_round_holes_are_true_circles_in_the_dxf():
    """Cutting programs follow a CIRCLE best; a hole drawn with straight sides (here 12)
    is written as one, unless the user asks for polylines. Slots and squares stay."""
    from sheetmetal import dxf as DX
    part = MF.new_surface(_mitred_hopper(), t=0.003, k=0.3)
    part["r"] = 0.0032; part["side"] = "neg"
    txt = DX.dxf_text(part, "mm")
    assert txt.count("\nCIRCLE\n") == 7
    i = txt.index("\nCIRCLE\n")
    r = float(txt[i:].split("\n40\n")[1].split("\n")[0])
    assert abs(r - 6.0) < 1e-6
    poly = DX.dxf_text(part, "mm", {"hole_polylines": True})
    assert "\nCIRCLE\n" not in poly and poly.count("\nPOLYLINE\n") == 8
    assert DX.as_circle([(0, 0), (1, 0), (1, 1), (0, 1)]) is None
    slot = [(math.cos(a) * 2, math.sin(a)) for a in [2 * math.pi * j / 16 for j in range(16)]]
    assert DX.as_circle(slot) is None
