import math

import numpy as np
import pytest

from sheetmetal import model as M
from sheetmetal import rules


def manifold_and_volume(V, F):
    de = {}
    for f in F:
        for j in range(len(f)):
            e = (f[j], f[(j + 1) % len(f)])
            de[e] = de.get(e, 0) + 1
    bad = sum(1 for e, c in de.items() if c != 1 or de.get((e[1], e[0]), 0) != 1)
    vol = 0.0
    for f in F:
        p0 = V[f[0]]
        for j in range(1, len(f) - 1):
            vol += np.dot(p0, np.cross(V[f[j]], V[f[j + 1]])) / 6
    return bad, vol


def test_plate_volume():
    p = M.rectangle(0.2, 0.1, t=0.002)
    bad, vol = manifold_and_volume(*M.solid(p))
    assert bad == 0 and vol == pytest.approx(0.2 * 0.1 * 0.002)


def test_l_bracket_volume_and_flat_length():
    t = 0.002
    p, _ = M.add_flange(M.rectangle(0.2, 0.1, t=t), 0, 0, math.pi / 2, 0.05)
    bad, vol = manifold_and_volume(*M.solid(p))
    r, k = p["r"], p["k"]
    bend = 0.2 * t * (math.pi / 2) * (r + t / 2)
    assert bad == 0
    assert vol == pytest.approx(0.2 * 0.1 * t + 0.2 * 0.05 * t + bend, rel=1e-3)   # bend: chords
    rep = M.flat_report(p)
    assert rep["size"][0] == pytest.approx(0.2)
    assert rep["size"][1] == pytest.approx(0.1 + 0.05 + math.pi / 2 * (r + k * t))


@pytest.mark.parametrize("angle", [30, 90, 135, -60])
def test_flat_length_any_angle(angle):
    t = 0.003
    a = math.radians(angle)
    p, _ = M.add_flange(M.rectangle(0.1, 0.1, t=t), 0, 1, a, 0.04)
    rep = M.flat_report(p)
    assert rep["size"][0] == pytest.approx(0.1 + 0.04 + abs(a) * (p["r"] + p["k"] * t))


def test_box_with_return_is_closed_and_flat_adds_up():
    t = 0.002
    p = M.rectangle(0.3, 0.2, t=t)
    p, f1 = M.add_flange(p, 0, 0, math.pi / 2, 0.05)
    p, f2 = M.add_flange(p, 0, 2, math.radians(100), 0.05)
    p, f3 = M.add_flange(p, 0, 1, math.pi / 2, 0.04)
    p, f4 = M.add_flange(p, f1, 2, -math.pi / 2, 0.015)
    bad, vol = manifold_and_volume(*M.solid(p))
    assert bad == 0 and vol > 0
    ba = lambda deg: math.radians(deg) * (p["r"] + p["k"] * t)
    rep = M.flat_report(p)
    assert rep["size"][1] == pytest.approx(0.2 + 0.05 + ba(90) + 0.015 + ba(90) + 0.05 + ba(100))
    assert rep["size"][0] == pytest.approx(0.3 + 0.04 + ba(90))
    bad, vol = manifold_and_volume(*M.flat_solid(p))
    assert bad == 0 and vol == pytest.approx(rep["area"] * t)


def test_folded_volume_equals_flat_volume_with_k_half():
    # with K = 0.5 the neutral layer is the mid-surface: folding keeps the volume
    t = 0.002
    p = M.rectangle(0.2, 0.15, t=t, k=0.5)
    p, f1 = M.add_flange(p, 0, 0, math.radians(70), 0.03)
    p, _ = M.add_flange(p, f1, 2, math.radians(-45), 0.02)
    _b, v_fold = manifold_and_volume(*M.solid(p))
    _b, v_flat = manifold_and_volume(*M.flat_solid(p))
    assert v_fold == pytest.approx(v_flat, rel=2e-3)        # bend facets: chords


def test_move_base_edge_keeps_rectangle():
    p = M.move_base_edge(M.rectangle(0.3, 0.2), 1, 0.05)
    assert np.allclose(p["base"]["poly"], [[0, 0], [0.35, 0], [0.35, 0.2], [0, 0.2]])
    p = M.move_base_edge(M.rectangle(0.3, 0.2), 0, -0.02)
    assert np.allclose(p["base"]["poly"], [[0, 0.02], [0.3, 0.02], [0.3, 0.2], [0, 0.2]])


def test_remove_flange_takes_its_children():
    p = M.rectangle(0.3, 0.2)
    p, f1 = M.add_flange(p, 0, 0, math.pi / 2, 0.05)
    p, f2 = M.add_flange(p, f1, 2, math.pi / 2, 0.02)
    p, f3 = M.add_flange(p, 0, 2, math.pi / 2, 0.05)
    q = M.remove_flange(p, f1)
    assert [f["id"] for f in q["flanges"]] == [f3]


def test_rules_clamp():
    p = M.rectangle(0.3, 0.2, t=0.002)
    L, why = rules.clamp_length(p, 0.001)
    assert L == pytest.approx(0.008) and why[0] == "flange_min"
    a, why = rules.clamp_angle(math.radians(185))
    assert math.degrees(a) == pytest.approx(179) and why[0] == "angle_max"
    a, why = rules.clamp_angle(math.radians(-0.2))
    assert math.degrees(a) == pytest.approx(-1)
    assert M.checks(p) == []
    q = M.set_material(p, r=0.0005)
    assert M.checks(q)[0][0] == "radius_min"


def test_plate_on_a_tilted_face():
    o = (1.0, 2.0, 3.0); u = (0, 1, 0); v = (0, 0, 1)
    p = M.new_plate(o, u, v, [(0, 0), (0.1, 0), (0.1, 0.1), (0, 0.1)])
    p, _ = M.add_flange(p, 0, 0, math.pi / 2, 0.03)
    V, F = M.solid(p)
    bad, vol = manifold_and_volume(V, F)
    assert bad == 0 and vol > 0
    assert V[:, 0].max() > 1.0 + 0.03                     # folded along +x (the face's normal)
