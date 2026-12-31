"""Holes, gussets, ribs, tabs and slots, brake lines, bill of sheets (no Qt)."""
import math

import numpy as np
import pytest

from sheetmetal import dxf
from sheetmetal import features as FT
from sheetmetal import loft as LO
from sheetmetal import meshflat as MF
from sheetmetal import model as M


def _closed(V, F):
    use = {}
    for f in F:
        for k in range(len(f)):
            e = (f[k], f[(k + 1) % len(f)]); use[e] = use.get(e, 0) + 1
    return all(n == 1 and use.get((b, a), 0) == 1 for (a, b), n in use.items())


def _vol(V, F):
    V = np.asarray(V); v = 0.0
    for f in F:
        for k in range(1, len(f) - 1):
            v += np.dot(V[f[0]], np.cross(V[f[k]], V[f[k + 1]]))
    return v / 6


def _tray():
    p = M.rectangle(0.3, 0.2, t=0.002)
    p, fid = M.add_flange(p, 0, 1, math.pi / 2, 0.05)
    return p, fid


def test_triangulate_keeps_area_and_points():
    sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
    hole = FT.hole_outline({"c": [0.5, 0.5], "d": 0.4})
    pts, tris = FT.triangulate(sq, [hole])
    area = sum(abs(FT.area2([pts[a], pts[b], pts[c]])) for a, b, c in tris)
    assert area == pytest.approx(1 - abs(FT.area2(hole)), rel=1e-9)
    assert all(FT.area2([pts[a], pts[b], pts[c]]) > 0 for a, b, c in tris)
    used = {i for t in tris for i in t}
    assert set(range(4)) <= used


def test_holes_in_a_folded_part():
    p, fid = _tray()
    a0 = M.flat_report(p)["area"]
    p = FT.add_holes(p, 0, FT.row_of_holes((0.15, 0.1), (1, 0), 0.01, 3, 0.04))
    p = FT.add_holes(p, fid, [{"c": [0.15, 0.03], "w": 0.02, "h": 0.004, "a": 0.0}])
    V, F = M.solid(p)
    assert _closed(V, F)
    cut = 3 * abs(FT.area2(FT.hole_outline({"c": [0, 0], "d": 0.01}))) + 0.02 * 0.004
    assert M.flat_report(p)["area"] == pytest.approx(a0 - cut, rel=1e-9)
    assert _vol(*M.flat_solid(p)) == pytest.approx((a0 - cut) * 0.002, rel=1e-6)
    assert _vol(V, F) == pytest.approx((a0 - cut) * 0.002, rel=2e-3)      # the bend: K < 0.5
    d = dxf.flat_drawing(p)
    assert len(d["outline"]) == 1 and len(d["hole"]) == 4
    assert M.checks(p) == []


def test_hole_near_a_bend_is_flagged():
    p, fid = _tray()
    p = FT.add_holes(p, fid, [{"c": [0.15, 0.004], "d": 0.004}])
    assert any(c == "hole_bend" for c, _f, _v in M.checks(p))


def test_holes_cut_into_a_surface():
    polys = [[(0, 0, 0), (0.3, 0, 0), (0.3, 0.2, 0), (0, 0.2, 0)],
             [(0, 0.2, 0), (0.3, 0.2, 0), (0.3, 0.2, 0.05), (0, 0.2, 0.05)]]
    p = MF.new_surface(polys)
    hit = FT.ray_surface(p, (0.15, 0.1, 1), (0, 0, -1))
    pt = hit[2]

    def holes(a, X, Y, border):
        c = (float((pt - a) @ X), float((pt - a) @ Y))
        return [FT.hole_outline(h) for h in FT.row_of_holes(c, FT.longest_edge_dir(border), 0.01, 3, 0.05)]
    q = FT.cut_surface_holes(p, hit[1], holes)
    r0, r1 = MF.report(p), MF.report(q)
    assert r0["area"] - r1["area"] == pytest.approx(3 * abs(FT.area2(FT.hole_outline({"c": [0, 0], "d": 0.01}))), rel=1e-6)
    assert r1["mismatch"] < 1e-9 and len(r1["bends"]) == 1
    assert _closed(*MF.solid(q))
    assert len(dxf.flat_drawing(q)["hole"]) == 3
    with pytest.raises(ValueError):
        FT.cut_surface_holes(p, hit[1], lambda a, X, Y, b: [FT.hole_outline({"c": (0.0, 0.0), "d": 0.02})])


def test_gusset_sits_in_the_corner_and_clears_the_radius():
    p, fid = _tray()
    gs = FT.gussets(p, fid, 2)
    assert len(gs) == 2 and all(g["role"] == "gusset" for g in gs)
    for g in gs:
        V, F = M.solid(g)
        assert _closed(V, F)
        found = FT.contacts(g, p)
        assert sorted(pid for _e, pid, *_r in found) == [0, fid]     # one leg on each face
    prof = FT.gusset_profile(p, fid, 0.035, 0.035)
    r, t = p["r"], p["t"]
    # the cut corner stays clear of the inner bend (centre at (0, r + t/2), radius r)
    C = np.array([0.0, r + t / 2])
    for q in prof:
        assert np.linalg.norm(q - C) > r - 1e-12
    with pytest.raises(ValueError):
        q, f2 = M.add_flange(M.rectangle(0.2, 0.1), 0, 1, math.radians(10), 0.03)
        FT.gussets(q, f2)


def test_ribs_show_and_are_marked_flat():
    p, fid = _tray()
    q = FT.add_ribs(p, fid, 3)
    V, F = M.solid(q)
    V0, F0 = M.solid(p)
    assert len(V) == len(V0) + 3 * 6 and _vol(V, F) > _vol(V0, F0)
    d = dxf.flat_drawing(q, {"rib": "RIB"})
    assert len(d["rib"]) == 3 and sum(1 for x in d["text"] if x[2] == "RIB") == 3
    assert M.flat_report(q)["area"] == pytest.approx(M.flat_report(p)["area"])


def test_tabs_and_slots_between_a_gusset_and_its_part():
    p, fid = _tray()
    g = FT.gussets(p, fid, 1)[0]
    na, nb, info = FT.tab_joint(g, p, 2)
    assert info["edges"] == 2 and info["count"] == 4
    assert len(na["tabs"]) == 4 and len([h for h in nb["holes"] if h.get("joint")]) == 4
    assert _closed(*M.solid(na)) and _closed(*M.solid(nb))
    assert FT.joint_ok(na, nb)
    # tab area = slot area less the clearance
    assert M.flat_report(na)["area"] > M.flat_report(g)["area"]
    moved = M.move_base_edge(nb, 1, 0.01) if False else nb
    far = dict(na); far["base"] = dict(na["base"]); far["base"]["origin"] = (np.asarray(na["base"]["origin"]) + [0, 0, 0.05]).tolist()
    assert not FT.joint_ok(far, moved)
    with pytest.raises(ValueError):
        FT.tab_joint(M.rectangle(0.1, 0.1, origin=(1, 1, 1)), p)


def test_loft_ruling_bends_go_round_once():
    p = LO.new_loft({"shape": "rect", "w": 0.4, "d": 0.4}, {"shape": "circle", "dia": 0.26}, 0.32)
    b = LO.ruling_bends(p)
    tot = sum(a for _s, a, _u in b)
    assert math.degrees(tot) == pytest.approx(360, abs=6)          # the seam ruling is not inside
    assert len({u for _s, _a, u in b}) == 1                         # a funnel bends one way
    few = LO.brake_lines(p, 30)
    assert len(few) < len(b) and sum(a for _s, a, _u in few) == pytest.approx(tot)
    d = dxf.flat_drawing(p, {"brake_step": 30})
    assert len(d["brake"]) == len(few) and len(d["text"]) == len(few)
    assert len(dxf.flat_drawing(p)["text"]) == len(b)


def test_bill_of_sheets_counts_same_parts():
    p, fid = _tray()
    gs = FT.gussets(p, fid, 3)
    rows = FT.bom_rows([("tray", p)] + [(f"g{i}", g) for i, g in enumerate(gs)], M.flat_report)
    assert len(rows) == 2
    gr = [r for r in rows if r["role"] == "gusset"][0]
    assert gr["qty"] == 3 and gr["names"] == ["g0", "g1", "g2"]


def test_dxf_has_the_new_layers():
    p, fid = _tray()
    p = FT.add_holes(p, 0, [{"c": [0.1, 0.1], "d": 0.01}])
    txt = dxf.dxf_text(FT.add_ribs(p, fid, 1))
    for layer in ("HOLE", "BRAKE", "RIB"):
        assert f"\n2\n{layer}\n" in txt
    ez = pytest.importorskip("ezdxf")
    import io
    doc = ez.read(io.StringIO(txt))
    holes = doc.modelspace().query('CIRCLE[layer=="HOLE"]')        # a round hole: a true circle
    assert len(holes) == 1 and abs(holes[0].dxf.radius - 5.0) < 1e-6
    doc = ez.read(io.StringIO(dxf.dxf_text(FT.add_ribs(p, fid, 1), labels={"hole_polylines": True})))
    assert len(doc.modelspace().query('POLYLINE[layer=="HOLE"]')) == 1


def test_holes_that_do_not_fit_are_refused():
    p, fid = _tray()
    assert FT.holes_fit(p, 0, [{"c": [0.299, 0.1], "d": 0.01}]) == "hole_edge"
    q = FT.add_holes(p, 0, [{"c": [0.1, 0.1], "d": 0.02}])
    assert FT.holes_fit(q, 0, [{"c": [0.105, 0.1], "d": 0.02}]) == "hole_overlap"
    bad = FT.add_holes(q, 0, [{"c": [0.105, 0.1], "d": 0.02}])
    assert any(c == "hole_overlap" for c, _f, _v in M.checks(bad))
    V, F = M.solid(bad)                                  # still builds
    assert len(F) > 0


def test_surface_inner_bends_carry_angle_and_direction():
    # a faceted half cone between a straight edge and an arc, with a rim folded the other way
    a = [np.array([math.cos(x), math.sin(x), 0.0]) * 0.2 for x in np.linspace(0.3, math.pi - 0.3, 9)]
    apex = np.array([0.0, -0.1, 0.25])
    polys = [[apex, a[k], a[k + 1]] for k in range(8)]
    p = MF.new_surface(polys)
    d = dxf.flat_drawing(p, {"style": "updown", "up": "UP", "down": "DOWN"})
    assert len(d["brake"]) == 7 and not d["bend"] and len(d["text"]) == 7
    assert len({x[2].split()[1] for x in d["text"]}) == 1            # all the same way


def _loft_with_holes():
    p = LO.new_loft({"shape": "rect", "w": 0.4, "d": 0.4}, {"shape": "circle", "dia": 0.26}, 0.32)
    fac = LO.facets(p)
    k = max(range(len(fac)), key=lambda k: np.linalg.norm(np.cross(fac[k][0][1] - fac[k][0][0],
                                                                   fac[k][0][2] - fac[k][0][0])))
    T3 = fac[k][0]; p3 = T3.mean(0)
    ax = np.cross(np.cross(T3[1] - T3[0], T3[2] - T3[0]), T3[1] - T3[0]); ax /= np.linalg.norm(ax)
    holes = [{"p3": p3.tolist(), "ax3": ax.tolist(), "off": o, "d": 0.02} for o in (-0.04, 0.0, 0.04)]
    return p, holes


def test_holes_in_a_loft():
    p, holes = _loft_with_holes()
    assert LO.holes_fit(p, holes) is None
    q = dict(p, holes=holes)
    cut = 3 * abs(FT.area2(FT.hole_outline({"c": [0, 0], "d": 0.02})))
    assert LO.report(p)["area"] - LO.report(q)["area"] == pytest.approx(cut, rel=1e-6)
    V, F = LO.solid(q)
    assert _closed(V, F)
    assert _vol(V, F) == pytest.approx(LO.report(q)["area"] * p["t"], rel=3e-3)
    Vf, Ff = LO.solid(dict(q, flat=True))
    assert _closed(Vf, Ff) and _vol(Vf, Ff) == pytest.approx(LO.report(q)["area"] * p["t"], rel=1e-9)
    assert len(dxf.flat_drawing(q)["hole"]) == 3
    assert LO.hole_checks(q) == []
    # the same holes again overlap; a hole on the seam crosses the border
    assert LO.holes_fit(q, holes[:1]) == "hole_overlap"
    A, _n, B, _m = LO.sections(p)
    seam = [{"p3": ((A[0] + B[0]) / 2).tolist(), "ax3": [1.0, 0.0, 0.0], "off": 0.0, "d": 0.02}]
    assert LO.holes_fit(p, seam) == "hole_edge"


def test_loft_holes_survive_a_rigid_move():
    from sheetmetal import ui
    p, holes = _loft_with_holes()
    q = dict(p, holes=holes)
    a = math.radians(30); R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    m = ui.transform_part(q, R, np.array([1.0, 2.0, 0.0]))
    assert LO.report(m)["area"] == pytest.approx(LO.report(q)["area"], rel=1e-9)
    H0 = LO.hole_outlines(q); H1 = LO.hole_outlines(m)
    c0 = [np.mean(h, axis=0) for h in H0]; c1 = [np.mean(h, axis=0) for h in H1]
    d0 = [np.linalg.norm(c0[i] - c0[j]) for i in range(3) for j in range(i)]
    d1 = [np.linalg.norm(c1[i] - c1[j]) for i in range(3) for j in range(i)]
    assert d0 == pytest.approx(d1, abs=1e-9)


def test_tabs_at_the_partners_edge_become_notches():
    # a plate butting on the foot of a standing plate (the case of tenons_et_mortaises.igz)
    a = M.rectangle(0.3, 0.2, t=0.002, origin=(0.0063, 0, -0.0013))
    b = M.new_plate((0.3073, 0, -0.0023), (0, 0, 1), (0, 1, 0), [(0, 0), (0.3, 0), (0.3, 0.2), (0, 0.2)], t=0.002)
    na, nb, info = FT.tab_joint(a, b, 2)
    assert info["count"] == 2 and all(h.get("notch") for h in nb["holes"])
    assert _closed(*M.solid(na)) and _closed(*M.solid(nb))
    d = dxf.flat_drawing(nb)
    assert len(d["outline"]) == 1 and not d["hole"] and len(d["outline"][0]) == 4 + 2 * 4
    cut = M.flat_report(b)["area"] - M.flat_report(nb)["area"]
    tabs = M.flat_report(na)["area"] - M.flat_report(a)["area"]
    assert cut > tabs > 0                                      # the notches have the clearance


def test_hinge_between_two_plates():
    p1 = M.rectangle(0.2, 0.1, t=0.002)
    p2 = M.rectangle(0.2, 0.1, t=0.002, origin=(0, 0.101, 0))
    h1, h2, info = FT.hinge_plan(p1, p2, d=0.003, k=0.01, gap=0.0005)
    assert info["count"] % 2 == 1 and info["count"] >= 3
    n1 = sum(len(h["own"]) for h in h1["hinges"]); n2 = sum(len(h["own"]) for h in h2["hinges"])
    assert n1 == n2 + 1
    for q in (h1, h2):
        assert _closed(*M.solid(q)) and _closed(*M.solid(dict(q, flat=True)))
    # same axis; the knuckles take turns along it
    t1, t2 = FT.hinge_tubes(h1), FT.hinge_tubes(h2)
    assert np.allclose(t1[0][0][1:], t2[0][0][1:])
    spans = sorted([tuple(sorted((a[0][0], a[1][0]))) for a in t1 + t2])
    assert all(spans[k][1] <= spans[k + 1][0] + 1e-12 for k in range(len(spans) - 1))
    # the flat knuckle is the run plus the rolled length
    hg = h1["hinges"][0]
    flat_w = M.flat_report(h1)["size"][1]
    assert flat_w == pytest.approx(0.1 + hg["run"] + FT.curl_length(h1, hg), rel=1e-6)
    with pytest.raises(ValueError):
        FT.hinge_plan(p1, M.rectangle(0.2, 0.1, origin=(0, 0.3, 0.05)))


@pytest.mark.parametrize("kind", FT.HEM_KINDS)
def test_hems(kind):
    p = M.rectangle(0.3, 0.2, t=0.002)
    q, fid = FT.add_hem(p, 0, 0, kind, 0.01, 0.002)
    assert _closed(*M.solid(q)) and _closed(*M.solid(dict(q, flat=True)))
    assert M.checks(q) == []
    f = M.flange_by_id(q, fid)
    from sheetmetal import rules
    k = rules.k_factor(q)
    want = 0.2 + rules.bend_allowance(f["angle"], f["r"], 0.002, k) + 0.01
    assert M.flat_report(q)["size"][1] == pytest.approx(want, rel=1e-9)
    pans, _b = M.panels(q)
    if kind == "teardrop":                                     # the lip comes back to the sheet
        tip = pans[fid].world(np.array([0.15, 0.01]))
        assert tip[2] == pytest.approx(0.002, abs=2e-4)        # flange mid one thickness up
    else:
        assert abs(pans[fid].N @ pans[0].N) == pytest.approx(1.0)


def test_jog_offsets_the_edge():
    p = M.rectangle(0.3, 0.2, t=0.002)
    q, f2 = FT.add_jog(p, 0, 0, 0.01, 0.03)
    pans, _b = M.panels(q)
    assert pans[f2].N @ pans[0].N == pytest.approx(1.0) or pans[f2].Y @ pans[0].N == pytest.approx(0.0, abs=1e-9)
    end = pans[f2].world(np.array([0.15, 0.03]))
    assert end[2] == pytest.approx(0.01, abs=1e-9)
    assert _closed(*M.solid(q)) and M.checks(q) == []
    with pytest.raises(ValueError):
        FT.add_jog(p, 0, 0, 0.001, 0.03)


def test_flange_on_the_edge_of_a_bend_starts_past_it():
    p = M.rectangle(0.3, 0.2, t=0.002)
    q, f1 = M.add_flange(p, 0, 0, math.pi / 2, 0.05)
    q, f2 = M.add_flange_auto(q, f1, 1, math.pi / 2, 0.04)
    assert M.flange_by_id(q, f2)["ia"] == pytest.approx(q["r"] + q["t"])
    assert _closed(*M.solid(q)) and M.checks(q) == []


def test_louvres_and_embosses():
    p = M.rectangle(0.3, 0.2, t=0.002)
    fm = [{"panel": 0, "c": [0.1, 0.1], "kind": "louvre", "w": 0.04, "l": 0.01, "h": 0.004, "a": 0},
          {"panel": 0, "c": [0.2, 0.1], "kind": "emboss_round", "w": 0.03, "l": 0.03, "h": 0.003},
          {"panel": 0, "c": [0.2, 0.16], "kind": "emboss_rect", "w": 0.04, "l": 0.02, "h": 0.003}]
    assert FT.forms_fit(p, 0, fm) is None
    q = dict(p, forms=fm)
    V, F = M.solid(q); V0, F0 = M.solid(p)
    assert _closed(V, F) and _vol(V, F) > _vol(V0, F0)
    assert M.flat_report(q)["area"] == pytest.approx(M.flat_report(p)["area"])
    d = dxf.flat_drawing(q)
    assert len(d["form"]) == 3 and any(x[2].startswith("LOUVRE 40x10") for x in d["text"])
    assert "\nFORM\n" in dxf.dxf_text(q)
    assert FT.forms_fit(q, 0, [dict(fm[0])]) == "form_overlap"
    assert FT.forms_fit(p, 0, [dict(fm[0], c=[0.005, 0.1])]) == "form_edge"


def test_shift_lips_on_every_wall_do_not_cross():
    p = M.fold_all(M.rectangle(0.3, 0.2, t=0.002), 0, 0, math.pi / 2, 0.06)
    assert len(p["flanges"]) == 4 and M.collisions(p) == []
    wall = p["flanges"][0]["id"]
    for sg, corner in ((1.0, "miter"), (1.0, "butt"), (-1.0, "miter"), (-1.0, "butt")):
        q = M.fold_all(p, wall, 2, sg * math.pi / 2, 0.02, corner)
        assert len(q["flanges"]) == 8
        assert M.collisions(q) == [] and M.checks(q) == []
        assert _closed(*M.solid(q))
    one = M.fold_all(p, wall, 1, math.pi / 2, 0.02)          # a wall's side: only that one
    assert len(one["flanges"]) == 5



def test_mitred_lips_follow_the_corner_bisector():
    base = M.new_plate((0, 0, 0), (1, 0, 0), (0, 1, 0), [(0, 0), (0.3, 0), (0.25, 0.2), (0.05, 0.2)], t=0.002)
    p = M.fold_all(base, 0, 0, math.pi / 2, 0.06)
    wall = p["flanges"][0]["id"]
    pans, _b = M.panels(p)
    cen = np.mean([pans[0].world(q) for q in pans[0].poly], axis=0)
    s = 1.0 if float(pans[wall].N @ (cen - pans[wall].O)) > 0 else -1.0
    q = M.fold_all(p, wall, 2, s * math.pi / 2, 0.03, "miter")
    assert M.collisions(q) == [] and _closed(*M.solid(q))
    lip0 = q["flanges"][4]
    a = math.atan2(0.2, 0.05)                                  # the base's angle at vertex 0... and 1
    assert sorted(lip0["taper"]) == pytest.approx(sorted([0.03 / math.tan(a / 2)] * 2), rel=1e-6)
    # all the material of the lips is kept but the corner triangles
    flat_m = M.flat_report(q)["area"]; flat_b = M.flat_report(M.fold_all(p, wall, 2, s * math.pi / 2, 0.03, "butt"))["area"]
    assert flat_m > flat_b


def test_loft_sheet_coords_round_trip_and_typed_distances():
    part = LO.new_loft({"shape": "rect", "w": 0.4, "d": 0.3}, {"shape": "circle", "dia": 0.2}, 0.3)
    fr = LO._ruling_frame(part)
    fac = LO.facets(part)
    p = fac[len(fac) // 3][0].mean(0)
    tau, mu = LO.sheet_coords(part, p, fr)
    q, _s = LO.sheet_point(part, tau, mu, fr)
    assert np.linalg.norm(q - p) < 2e-3                      # back to (nearly) the same point
    d = LO.sheet_dims(part, tau, mu, fr)
    assert all(x >= -1e-9 for x in d)
    tau2, mu2, d2 = LO.place_on_sheet(part, tau, mu, {0: ("lo", 0.1), 1: ("hi", 0.05)}, fr=fr)
    assert d2[0] == pytest.approx(0.1, abs=1e-6) and d2[3] == pytest.approx(0.05, abs=1e-6)


def test_gussets_and_ribs_at_given_distances():
    part = M.new_plate((0, 0, 0), (1, 0, 0), (0, 1, 0), [(0, 0), (0.3, 0), (0.3, 0.2), (0, 0.2)])
    part, fid = M.add_flange(part, 0, 0, math.pi / 2, 0.05)
    A, B = FT.bend_span(part, fid)
    e = (B - A) / np.linalg.norm(B - A)
    pl = FT.gussets(part, fid, 2, at=[0.04, 0.1])
    zs = sorted(float((np.asarray(g["base"]["origin"]) - A) @ e) for g in pl)
    assert zs == pytest.approx([0.04, 0.1], abs=1e-9)
    q = FT.add_ribs(part, fid, 1, at=[0.06])
    span = float(np.linalg.norm(B - A))
    assert M.flange_by_id(q, fid)["ribs"][0]["at"] * span == pytest.approx(0.06)


# --------------------------------------------------------------------------- cuts
def _closed(V, F):
    c = {}
    for f in F:
        for i in range(len(f)):
            k = (f[i], f[(i + 1) % len(f)]); c[k] = c.get(k, 0) + 1
    return all(v == 1 and c.get((k[1], k[0])) == 1 for k, v in c.items())


def _volume(V, F):
    V = np.asarray(V, float); s = 0.0
    for f in F:
        for i in range(1, len(f) - 1):
            s += float(V[f[0]] @ np.cross(V[f[i]], V[f[i + 1]]))
    return s / 6


def _flat_area(part):
    pts, loops, _l = M.flat_pieces(part)
    a = 0.0
    for lp in loops:
        P = pts[lp]
        a += 0.5 * abs(float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])))
    return a


def test_corner_cuts_chamfer_and_round():
    from sheetmetal import cuts as CU
    p = M.rectangle(0.3, 0.2)
    p["corners"] = [{"panel": 0, "v": 2, "kind": "chamfer", "a": 0.05, "b": 0.03},
                    {"panel": 0, "v": 0, "kind": "round", "r": 0.02}]
    pts, loops, _l = M.flat_pieces(p)
    area = _flat_area(p)
    want = 0.3 * 0.2 - 0.05 * 0.03 / 2 - (1 - math.pi / 4) * 0.02 ** 2
    assert area == pytest.approx(want, rel=2e-3)                 # the arc is a polygon
    assert M.checks(p) == []
    p["corners"].append({"panel": 0, "v": 1, "kind": "round", "r": 0.5})
    assert any(c == "corner_size" for c, _f, _v in M.checks(p))
    assert CU.corner_cut([[0, 0], [1, 0], [1, 1], [0, 1]], 1, {"kind": "chamfer", "a": 0.1, "b": 0.2})[1:] == (0.1, 0.2)


def test_edge_notches_cut_the_outline():
    p = M.rectangle(0.3, 0.2)
    p["notches"] = [{"panel": 0, "edge": 0, "s": 0.1, "w": 0.004, "d": 0.02, "shape": "rect"},
                    {"panel": 0, "edge": 0, "s": 0.2, "w": 0.004, "d": 0.02, "shape": "u"}]
    a = _flat_area(p)
    u = 0.004 * (0.02 - 0.002) + math.pi * 0.002 ** 2 / 2
    assert a == pytest.approx(0.06 - 0.004 * 0.02 - u, rel=1e-4)
    assert M.checks(p) == []
    p["notches"].append({"panel": 0, "edge": 0, "s": 0.201, "w": 0.004, "d": 0.02})
    assert any(c == "notch_overlap" for c, _f, _v in M.checks(p))


def test_lanced_tab_folds_out_and_flattens_back():
    from sheetmetal import cuts as CU
    p = M.rectangle(0.3, 0.2, t=0.002, r=0.004)
    q, fid = CU.add_lance(p, 0, (0.15, 0.05), (0.0, 1.0), 0.04, 0.05, 0.02, 0.002, math.pi / 2)
    assert M.checks(q) == []
    V, F = M.solid(q)
    assert _closed(V, F)
    assert _volume(V, F) == pytest.approx(_flat_area(q) * 0.002, rel=3e-3)
    # the flat pattern is the plate less only the cut round the tongue
    cut = 0.3 * 0.2 - _flat_area(q)
    assert 0 < cut < 0.002 * (0.04 + 2 * 0.06 + 0.02)
    # folded: the tongue stands up off the plate, 90° about its bend line
    pans, _b = M.panels(q)
    assert abs(float(pans[fid].Y @ pans[0].N)) == pytest.approx(1.0, abs=1e-9)
    # outside its face: refused
    r_, _ = CU.add_lance(p, 0, (0.15, 0.17), (0.0, 1.0), 0.04, 0.05, 0.02, 0.002, math.pi / 2)
    assert any(c == "lance_edge" for c, _f, _v in M.checks(r_))
    assert M.free_edges(q, fid) == []


def test_bracket_box_with_every_cut():
    """A box like a classic sheet-metal exercise: walls with a corner cut, ears with
    holes and round corners, lanced tabs with a hole, slots, notches: no problem, closed
    solid, folded volume = flat area × t, and the DXF has its cuts and bends."""
    import os, sys
    sys.path.insert(0, os.path.dirname(__file__))
    from bracket_box import bracket
    from sheetmetal import dxf
    for sg in (1.0, -1.0):
        p = bracket(sg)
        assert M.checks(p) == [], sg
        V, F = M.solid(p)
        assert _closed(V, F)
        assert _volume(V, F) == pytest.approx(_flat_area(p) * 0.002, rel=3e-3)
    txt = dxf.dxf_text(bracket(1.0))
    assert txt.count("HOLE") >= 8 and "BEND" in txt


def test_folded_sheet_as_faces_keeps_its_flat_pattern():
    """A folded part turned into a sheet from faces: the same flat pattern (bend allowance
    kept on its rounded bends), cut and welded back, or mirrored, still exact."""
    import os, sys
    sys.path.insert(0, os.path.dirname(__file__))
    from bracket_box import bracket
    from sheetmetal import convert as CV, meshflat as MF, symmetry as SY, dxf
    p = bracket(1.0)
    pts, _l, _b = M.flat_pieces(p)
    want = sorted([float(np.ptp(pts[:, 0])), float(np.ptp(pts[:, 1]))])
    q = CV.to_surface(p)
    r = MF.report(q)
    assert sorted(r["size"]) == pytest.approx(want, abs=1e-9)
    assert r["pieces"] == 1 and r["mismatch"] < 1e-9 and r["bends"] == []      # no sharp edge
    d, d0 = dxf.flat_drawing(q), dxf.flat_drawing(p)
    assert len(d["bend"]) == len(d0["bend"]) and not d["brake"]
    assert sorted(x[2] for x in d["text"] if "R" in x[2]) == sorted(x[2] for x in d0["text"] if "R" in x[2])
    pl = SY.plane((0.18, 0, 0), (1, 0, 0))
    a, b = SY.cut(q, pl)
    w, seam = SY.weld(a, b)
    assert seam > 0 and sorted(MF.report(w)["size"]) == pytest.approx(want, abs=1e-9)
    m = SY.set_mirror(q, pl, -1.0)
    rm = MF.report(m)
    assert rm["pieces"] == 1 and rm["mismatch"] < 1e-9 and not rm["overlaps"]
    V, F = MF.solid(m)
    assert len(F) > 0
    assert CV.lost_features(p) == []


def test_folded_symmetry_made_final_stays_folded():
    """The half and its mirror image as one flange tree: the same flat pattern as the
    live view, no problem, and the plate's features copied across."""
    import os, sys
    sys.path.insert(0, os.path.dirname(__file__))
    from bracket_box import bracket
    from sheetmetal import foldmirror as FMI, symmetry as SY, convert as CV, meshflat as MF
    p = M.rectangle(0.3, 0.2, t=0.002, r=0.002)
    for e in range(4):
        p, _ = M.add_flange(p, 0, e, math.pi / 2, 0.05)
    p = FT.add_holes(p, 0, [{"c": [0.22, 0.1], "d": 0.02}, {"c": [0.2, 0.05], "w": 0.04, "h": 0.008, "a": 0.3}])
    for half, pl in ((p, SY.plane((0.15, 0, 0), (1, 0, 0))), (p, SY.plane((0.1, 0, 0), (-1, 0, 0))),
                     (bracket(1.0), SY.plane((0.18, 0, 0), (-1, 0, 0))), (bracket(1.0), SY.plane((0.18, 0, 0), (1, 0, 0)))):
        q = dict(half); q["mirror"] = pl
        b = FMI.bake(q)
        assert b["kind"] == "folded" and "mirror" not in b
        assert M.checks(b) == []
        rv = MF.report(CV.mirror_view(q))
        assert M.flat_report(b)["area"] == pytest.approx(rv["area"], rel=1e-6)
    b = FMI.bake(dict(p, mirror=SY.plane((0.15, 0, 0), (1, 0, 0))))
    assert len(b["holes"]) == 4 and len(b["flanges"]) == 4
    with pytest.raises(ValueError):
        FMI.bake(dict(p, mirror=SY.plane((0.15, 0, 0), (0.6, 0, 0.8))))
