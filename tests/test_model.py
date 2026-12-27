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


def _box(t=0.002):
    p = M.rectangle(0.3, 0.2, t=t)
    ids = []
    for e in range(4):
        p, f = M.add_flange(p, 0, e, math.pi / 2, 0.05)
        ids.append(f)
    return p, ids


def test_open_box_does_not_collide():
    p, _ = _box()
    assert M.collisions(p) == []
    assert [k for k, _a, _b in M.corners(p)] == [0, 1, 2, 3]


def test_corner_joints_close_the_corners():
    p, ids = _box()
    q = p
    for k, _a, _b in M.corners(p):
        assert M.can_join(q, 0, k) == (True, None)
        q = M.set_joint(q, 0, k, "a_over_b")
    bad, vol = manifold_and_volume(*M.solid(q))
    assert bad == 0 and M.collisions(q) == []
    t, r, g = q["t"], q["r"], q["corner_gap"] if "corner_gap" in q else 0.0005
    f = M.flange_by_id(q, ids[0])
    assert f["eb"] == pytest.approx(r + t)
    assert M.flange_by_id(q, ids[1])["ea"] == pytest.approx(r - 0.0005)
    # a corner closed too far is a collision
    f = M.flange_by_id(q, ids[1]); f["ea"] = r + t
    assert (ids[0], ids[1]) in M.collisions(q)
    # back to open
    o = M.set_joint(q, 0, 1, "open")
    assert M.flange_by_id(o, ids[0])["eb"] == 0 and M.joint_of(o, 0, 1) == "open"


def test_joint_refused_off_square():
    p = M.rectangle(0.3, 0.2)
    p, a = M.add_flange(p, 0, 0, math.pi / 2, 0.05)
    p, b = M.add_flange(p, 0, 1, math.radians(60), 0.05)
    assert M.can_join(p, 0, 1) == (False, "corner_90")
    assert M.can_join(p, 0, 2)[0] is False


def test_narrower_flange_gets_reliefs():
    p, f = M.add_flange(M.rectangle(0.3, 0.2), 0, 0, math.pi / 2, 0.05)
    q = M.set_side(M.set_side(p, f, "a", -0.02), f, "b", -0.03)
    assert M.flange_width(q, f) == pytest.approx(0.25)
    bad, vol = manifold_and_volume(*M.solid(q))
    assert bad == 0
    pts, loops, _ = M.flat_pieces(q)
    assert len(loops[0]) == 4 + 2 + 6                        # two notches of 3 points + bend ends
    wr, dr = M.relief_size(q)
    area = M.flat_report(q)["area"]
    nore = dict(q); nore["relief"] = False
    assert M.flat_report(nore)["area"] - area == pytest.approx(2 * wr * dr)
    bad, _v = manifold_and_volume(*M.flat_solid(q))
    assert bad == 0


def test_flange_extension_beyond_its_bend():
    p, f = M.add_flange(M.rectangle(0.3, 0.2), 0, 0, math.pi / 2, 0.05)
    q = M.set_side(p, f, "b", 0.004)
    bad, vol = manifold_and_volume(*M.solid(q))
    assert bad == 0
    assert vol == pytest.approx(manifold_and_volume(*M.solid(p))[1] + 0.004 * 0.05 * q["t"])


def test_collision_of_a_return_into_the_base():
    c = M.rectangle(0.1, 0.1)
    c, a = M.add_flange(c, 0, 0, math.pi / 2, 0.05)
    c, b = M.add_flange(c, a, 2, math.pi / 2, 0.06)
    c, d = M.add_flange(c, b, 2, math.pi / 2, 0.1)
    assert (0, d) in M.collisions(c)
    assert M.checks(c)[-1][0] == "collision"
    assert M.collisions(M.set_flange(c, d, length=0.03)) == []


def test_scale_keeps_sheet():
    p, ids = _box()
    q = M.scale(p, 1.5)
    assert q["t"] == p["t"] and q["r"] == p["r"]
    assert M.edge_length(q, 0, 0) == pytest.approx(0.45)
    assert M.flange_by_id(q, ids[0])["length"] == pytest.approx(0.075)
    assert manifold_and_volume(*M.solid(q))[0] == 0


def test_k_factor_modes():
    t = 0.002
    assert rules.k_din6935(t, t) == pytest.approx(0.325)
    assert rules.k_din6935(2 * t, t) == pytest.approx((0.65 + 0.5 * math.log10(2)) / 2)
    assert rules.k_din6935(6 * t, t) == 0.5
    assert rules.HANDBOOK_K == pytest.approx(0.4469, abs=1e-4)
    tab = rules.parse_table("0,5:0.25; 1:0.33; 2:0.40")
    assert tab == [(0.5, 0.25), (1.0, 0.33), (2.0, 0.40)]
    assert rules.parse_table("1:0.3; oops") is None
    assert rules.k_from_table(tab, 1.5 * t, t) == pytest.approx(0.365)
    assert rules.k_from_table(tab, 9 * t, t) == pytest.approx(0.40)
    p, _ = M.add_flange(M.rectangle(0.2, 0.1, t=t), 0, 0, math.pi / 2, 0.05)
    for mode, k in (("din6935", 0.325), ("handbook", rules.HANDBOOK_K), ("fixed", p["k"])):
        q = dict(p); q["k_mode"] = mode
        assert M.flat_report(q)["size"][1] == pytest.approx(0.1 + 0.05 + math.pi / 2 * (p["r"] + k * t))
    q = dict(p); q["k_mode"] = "table"; q["k_table"] = [[1.0, 0.3]]
    assert M.flat_report(q)["size"][1] == pytest.approx(0.1 + 0.05 + math.pi / 2 * (p["r"] + 0.3 * t))
