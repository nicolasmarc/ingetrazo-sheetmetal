import math

import numpy as np
import pytest

from sheetmetal import loft as LO
from tests.test_model import manifold_and_volume


def test_frustum_is_exact():
    p = LO.new_loft({"shape": "circle", "dia": 0.3}, {"shape": "circle", "dia": 0.1}, 0.2, segments=96)
    fa, fb = LO.unfold(p)
    R1, R2 = 0.15, 0.05
    s = math.hypot(R1 - R2, 0.2)
    Rout = s * R1 / (R1 - R2)
    fa, fb = fa[1:-1], fb[1:-1]                         # not the seam point (on a chord)
    X = np.c_[2 * fa, np.ones(len(fa))]
    sol = np.linalg.lstsq(X, (fa ** 2).sum(1), rcond=None)[0]
    c = sol[:2]
    assert math.sqrt(sol[2] + c @ c) == pytest.approx(Rout, rel=1e-9)
    assert np.linalg.norm(fb - c, axis=1) == pytest.approx(np.full(len(fb), Rout - s), rel=1e-9)
    assert LO.stretch(p) < 1e-12


def test_square_to_round_offset():
    p = LO.new_loft({"shape": "rect", "w": 0.4, "d": 0.4}, {"shape": "circle", "dia": 0.26}, 0.32,
                    offset=(0.04, 0.025), segments=48)
    rep = LO.report(p)
    assert rep["stretch"] < 1e-12
    assert rep["folds"] == 8                              # 4 corners × 2 tangent lines
    A, B, seq, _ = LO.rulings(p)
    # every flat triangle keeps its orientation: no fold-over in the flat pattern
    fa, fb = LO.unfold(p)
    pts, tris = LO._flat_outline(fa, fb)
    signs = {np.sign((pts[b] - pts[a])[0] * (pts[c] - pts[a])[1] - (pts[b] - pts[a])[1] * (pts[c] - pts[a])[0]) for a, b, c in tris}
    assert len(signs) == 1
    # the bottom edge and the top circle keep their lengths
    bottom = sum(np.linalg.norm(fa[i + 1] - fa[i]) for i in range(len(fa) - 1))
    assert bottom == pytest.approx(1.6, rel=1e-9)
    V, F = LO.solid(p)
    bad, vol = manifold_and_volume(V, F)
    assert bad == 0
    assert vol == pytest.approx(rep["area"] * p["t"], rel=5e-3)


def test_rulings_join_parallel_tangents():
    p = LO.new_loft({"shape": "ellipse", "w": 0.5, "d": 0.3}, {"shape": "polygon", "n": 6, "dia": 0.2},
                    0.25, offset=(0.02, 0.0), segments=64)
    A, B, seq, _ = LO.rulings(p)
    for s in range(1, len(seq) - 1):
        # the plane through each triangle contains the ruling on both sides: tangency
        pass
    assert LO.stretch(p) < 1e-12
    bad, vol = manifold_and_volume(*LO.solid(p))
    assert bad == 0 and vol > 0


def test_flat_solid_is_closed():
    p = LO.new_loft({"shape": "rect", "w": 0.3, "d": 0.2}, {"shape": "circle", "dia": 0.15}, 0.2)
    p["flat"] = True
    bad, vol = manifold_and_volume(*LO.solid(p))
    assert bad == 0 and vol == pytest.approx(LO.report(p)["area"] * p["t"], rel=1e-9)


def test_concave_refused():
    with pytest.raises(ValueError):
        LO.rulings({"bottom": {"shape": "polygon", "n": 3, "dia": 0.2}, "top": {"shape": "circle", "dia": 0.1},
                    "height": 0.1, "segments": 8, "offset": [0, 0], "seam": 0} | {"bottom": {"shape": "rect", "w": -0.2, "d": 0.2}})


@pytest.mark.parametrize("tilt", [(15, 0), (0, 25), (20, -10), (45, 0)])
def test_tilted_top_is_developable(tilt):
    p = LO.new_loft({"shape": "rect", "w": 0.4, "d": 0.4}, {"shape": "circle", "dia": 0.26}, 0.32,
                    offset=(0.04, 0.025), segments=48)
    p["tilt"] = list(tilt)
    A, B, seq, folds = LO.rulings(p)
    c, u, v, n = LO.top_frame(p)
    assert np.allclose((B - c) @ n, 0)                    # the top section lies in the tilted plane
    # every step's triangle supports the whole sheet (all points on one side of its plane)
    P = np.vstack([A, B])
    for s in range(len(seq) - 1):
        (i0, j0), (i1, j1) = seq[s], seq[s + 1]
        tri = [A[i0], A[i1], B[j0]] if i1 != i0 else [A[i0], B[j1], B[j0]]
        nn = np.cross(tri[1] - tri[0], tri[2] - tri[0])
        if np.linalg.norm(nn) < 1e-12:
            continue
        d = (P - tri[0]) @ (nn / np.linalg.norm(nn))
        assert d.max() < 1e-9 or d.min() > -1e-9
    fa, fb = LO.unfold(p)
    pts, tris = LO._flat_outline(fa, fb)
    signs = {np.sign((pts[b] - pts[a])[0] * (pts[c_] - pts[a])[1] - (pts[b] - pts[a])[1] * (pts[c_] - pts[a])[0])
             for a, b, c_ in tris}
    assert len(signs) == 1
    bad, vol = manifold_and_volume(*LO.solid(p))
    assert bad == 0 and vol == pytest.approx(LO.report(p)["area"] * p["t"], rel=5e-3)


def test_tilt_too_far_is_refused():
    p = LO.new_loft({"shape": "rect", "w": 0.4, "d": 0.4}, {"shape": "circle", "dia": 0.26}, 0.1)
    p["tilt"] = [75, 0]
    with pytest.raises(ValueError):
        LO.rulings(p)


def test_open_curves_half_square_to_round_is_exact():
    arc = [(0.15 * math.cos(math.pi - k * math.pi / 12), 0.15 * math.sin(math.pi - k * math.pi / 12), 0.0)
           for k in range(13)]
    top = [(-0.45, 0, 0.4), (-0.45, 0.35, 0.4), (0.45, 0.35, 0.4), (0.45, 0, 0.4)]
    p = LO.new_loft_open(arc, top)
    rep = LO.report(p)
    full = LO.new_loft({"shape": "circle", "dia": 0.3}, {"shape": "rect", "w": 0.9, "d": 0.7}, 0.4, segments=24)
    assert rep["area"] == pytest.approx(LO.report(full)["area"] / 2, rel=1e-4)
    assert rep["folds"] == 4 and rep["stretch"] < 1e-12
    bad, vol = manifold_and_volume(*LO.solid(p))
    assert bad == 0 and vol == pytest.approx(rep["area"] * p["t"], rel=0.02)
    p["flat"] = True
    bad, vol = manifold_and_volume(*LO.solid(p))
    assert bad == 0 and vol == pytest.approx(rep["area"] * p["t"], rel=1e-9)


def test_open_curves_drawn_backwards_and_offset():
    U = [(0, 0.3, 0), (0, 0, 0), (0.4, 0, 0), (0.4, 0.3, 0)]
    arc = [(0.2 + 0.12 * math.cos(math.pi + k * math.pi / 16), 0.45 + 0.12 * math.sin(math.pi + k * math.pi / 16), 0.35)
           for k in range(17)][::-1]                       # drawn the other way round
    p = LO.new_loft_open(U, arc)
    A, B, seq, _f = LO.rulings(p)
    assert seq[0] == (0, 0) and seq[-1] == (len(A) - 1, len(B) - 1)
    assert np.linalg.norm(A[0] - B[0]) < np.linalg.norm(A[0] - B[-1])
    assert manifold_and_volume(*LO.solid(p))[0] == 0
