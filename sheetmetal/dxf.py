# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""The flat pattern as a DXF drawing (R12, plain text, read by every CAD program).

Layers: ``OUTLINE`` (the cut outline, closed polylines), ``HOLE`` (holes and slots inside it),
``BEND`` (bend centre lines), ``BRAKE`` (a loft's press-brake lines, when gathered),
``RIB`` (pressed ribs), ``FORM`` (louvre and emboss tool footprints, with their size),
``BEND_LIMIT`` (where each bend starts and ends), ``RULING`` (a loft's straight lines,
for rolling), ``TEXT`` (each bend's angle and direction). Coordinates are in the
document's unit, which ``$INSUNITS`` names: metric units as they are, inch forms in
inches, decimal feet in feet.
"""
from __future__ import annotations

import math

import numpy as np

from . import loft as LO
from . import meshflat as MF
from . import model as M

INNER_BEND_DEG = 0.5          # a face edge folded more than this is drawn as a bend line

INSUNITS = {"mm": 4, "cm": 5, "m": 6, "in": 1, "ft": 2}
PER_METRE = {"mm": 1000.0, "cm": 100.0, "m": 1.0, "in": 1.0 / 0.0254, "ft": 1.0 / 0.3048}


def file_unit(doc_unit: str) -> str:
    if doc_unit in ("ft-in", "in-frac", "ft-in-frac", "in"):
        return "in"
    return doc_unit if doc_unit in INSUNITS else "mm"


def _loops(pts, loops):
    """The outer border (and holes) of pieces sharing edges: chains of the edges used once."""
    count = {}
    for lp in loops:
        for j in range(len(lp)):
            a, b = lp[j], lp[(j + 1) % len(lp)]
            count.setdefault((min(a, b), max(a, b)), []).append((a, b))
    nxt = {}
    for uses in count.values():
        if len(uses) == 1:
            a, b = uses[0]
            nxt.setdefault(a, []).append(b)
    out = []
    seen = set()
    for start in list(nxt):
        for first in nxt[start]:
            if (start, first) in seen:
                continue
            chain = [start]; a, b = start, first
            while True:
                seen.add((a, b)); chain.append(b)
                if b == start:
                    break
                cands = [c for c in nxt.get(b, []) if (b, c) not in seen]
                if not cands:
                    break
                a, b = b, cands[0]
            if chain[-1] == start:
                out.append([pts[i] for i in chain[:-1]])
    return out


def _clean(poly, eps=1e-9):
    """Drop points on a straight run (the bend tangent points stay in the BEND layers)."""
    out = []
    n = len(poly)
    for i in range(n):
        a, b, c = poly[i - 1], poly[i], poly[(i + 1) % n]
        cr = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(cr) > eps * max(1.0, np.linalg.norm(c - a)) ** 2 or np.dot(b - a, c - b) < 0:
            out.append(b)
    return out


KEYS = ("outline", "hole", "form", "bend", "brake", "limit", "ruling", "rib", "text")


def _empty():
    return {k: [] for k in KEYS}


def _roll_lines(part, zones, src, res, P, h, labels, out, per_metre=1000.0):
    """The rounded bends a folded sheet brought: in the flat pattern, the bend line in the
    middle of each bend zone, its two limits, and its angle and radius."""
    uv_of = {}
    for ti, t3 in enumerate(src):
        for m, v in enumerate(t3):
            uv_of.setdefault(v, res["uv"][ti][m])
    by = MF._edges(src)
    oriented = MF.orient(P, src)
    t = float(part["t"])
    for z in zones:
        lines = z["lines"]
        n = len(lines) - 1
        a0, b0 = (np.asarray(q, float) for q in lines[0]); e = b0 - a0
        ends = []
        for which in (z["start"], z["end"]):
            vs = sorted({v for key in which for v in key}, key=lambda v: float((P[v] - a0) @ e))
            ends.append((vs[0], vs[-1]) if vs else None)
        if ends[0] is None or ends[1] is None:
            continue
        (s0, s1), (e0, e1) = ends
        S0, S1, E0, E1 = (np.asarray(uv_of[v], float) for v in (s0, s1, e0, e1))
        out["limit"] += [(S0, S1), (E0, E1)]
        a, b = (S0 + E0) / 2, (S1 + E1) / 2
        out["bend"].append((a, b))
        # its sign: as a sharp edge would have it, from the faces on either side of its end
        key = next(iter(z["end"]))
        ts = by.get(key, [])
        ang = z["phi"]; is_up = True
        if len(ts) == 2:
            i, j = key
            n0 = MF._normal(P, oriented[ts[0]])
            c1 = sum(P[x] for x in oriented[ts[1]]) / 3
            sgn = 1.0 if float((c1 - P[i]) @ n0) > 0 else -1.0
            ang = sgn * z["phi"]
            T0 = src[ts[0]]; uv0 = res["uv"][ts[0]]
            nd = np.cross(P[T0[1]] - P[T0[0]], P[T0[2]] - P[T0[0]])
            nd = nd / max(np.linalg.norm(nd), 1e-30)
            area = (uv0[1][0] - uv0[0][0]) * (uv0[2][1] - uv0[0][1]) - (uv0[1][1] - uv0[0][1]) * (uv0[2][0] - uv0[0][0])
            if area < 0:
                nd = -nd
            c1 = sum(P[x] for x in src[ts[1]]) / 3
            is_up = float((c1 - P[i]) @ nd) > 0
        _label(a, b, h, bend_text(ang, is_up, labels) + f" R{z['r'] * per_metre:.4g}", out)


def FT_form_label(fm, fmt):
    from . import features as FT
    return FT.form_label(fm, fmt)


def _split_holes(out, loops):
    """The largest loop is the outline; any other loop is a hole."""
    loops = [lp for lp in loops if len(lp) >= 3]
    if not loops:
        return
    areas = [abs(float(np.dot(np.asarray(lp)[:, 0], np.roll(np.asarray(lp)[:, 1], -1))
                       - np.dot(np.roll(np.asarray(lp)[:, 0], -1), np.asarray(lp)[:, 1]))) for lp in loops]
    o = int(np.argmax(areas))
    out["outline"].append(loops[o])
    out["hole"] += [lp for k, lp in enumerate(loops) if k != o]


def bend_text(ang, is_up, labels):
    """A bend's label: ``90°`` / ``-125°`` (signed: minus = DOWN), or ``90° UP``.

    ``labels["style"]``: "signed" (default) or "updown"; ``labels["measure"]``: "bend"
    (how far the sheet turns, default) or "included" (the angle left between the faces)."""
    a = math.degrees(abs(ang))
    if labels.get("measure") == "included":
        a = 180.0 - a
    num = f"{a:.1f}".rstrip("0").rstrip(".")
    if labels.get("style", "signed") == "updown":
        return f"{num}%%d {labels.get('up', 'UP') if is_up else labels.get('down', 'DOWN')}"
    return f"{'' if is_up else '-'}{num}%%d"


def _label(a, b, h, txt, out):
    d = np.asarray(b) - np.asarray(a)
    rot = math.degrees(math.atan2(d[1], d[0]))
    if rot > 90 or rot < -90:
        rot += 180
    out["text"].append(((np.asarray(a) + np.asarray(b)) / 2, h, txt, rot))


def flat_drawing(part, labels=None, per_metre=1000.0):
    """``{"outline": [polygons], "bend": [segments], "limit": [...], "ruling": [...],
    "text": [(point, height, text, angle_deg)]}`` in metres, 2D."""
    labels = labels or {}
    from . import convert as CV
    orig = part
    part = CV.shown(part)                                # a folded half with its live symmetry
    up = labels.get("up", "UP"); down = labels.get("down", "DOWN")
    out = _empty()
    t = float(part["t"])
    if part.get("kind") == "loft":
        fa, fb = LO.unfold(part)
        pts, tris = LO._flat_outline(fa, fb)
        _split_holes(out, [_clean(np.asarray(lp)) for lp in _loops(list(pts), [list(x) for x in tris])])
        out["hole"] += [list(H) for H in LO.hole_outlines(part)]
        _A, _B, seq, folds = LO.rulings(part)
        for s in range(1, len(seq) - 1):
            (out["bend"] if s in folds else out["ruling"]).append((fa[s], fb[s]))
        step = float(labels.get("brake_step", 0.0) or 0.0)
        h = max(t * 2.0, 0.0025)
        for s, ang, is_up in LO.brake_lines(part, step):
            if step > 0:
                out["brake"].append((fa[s], fb[s]))
            _label(fa[s], fb[s], h, bend_text(ang, is_up, labels), out)
        return out
    if part.get("kind") == "surface":
        part = MF.full(part)
        pts, tris, res = MF.flat_mesh(part)
        _split_holes(out, [_clean(np.asarray(lp)) for lp in _loops(list(pts), tris)])
        P = np.asarray(part["points"], float)
        src = [tuple(t) for t in part["tris"]]          # the unfolding's own triangle order
        by_edge = {}
        for ti, t3 in enumerate(src):
            for k_ in range(3):
                e = (min(t3[k_], t3[(k_ + 1) % 3]), max(t3[k_], t3[(k_ + 1) % 3]))
                by_edge.setdefault(e, []).append(ti)
        h = max(t * 2.0, 0.0025)
        zones = MF.roll_zones(part)
        in_roll = set().union(*[z["inside"] for z in zones]) if zones else set()
        if zones:
            _roll_lines(part, zones, src, res, P, h, labels, out, per_metre)
        for i, j, ang in MF.bends(part, INNER_BEND_DEG):
            ts = by_edge.get((min(i, j), max(i, j)), [])
            if len(ts) != 2 or (min(i, j), max(i, j)) in in_roll:
                continue
            t0, t1 = ts
            T0 = src[t0]; uv0 = res["uv"][t0]
            a = uv0[list(T0).index(i)]; b = uv0[list(T0).index(j)]
            line = res.get("lines", {}).get((min(i, j), max(i, j)))
            if line is not None:                       # a real bend: its middle line
                a, b = line
                if float((b - a) @ (uv0[list(T0).index(j)] - uv0[list(T0).index(i)])) < 0:
                    a, b = b, a
            # the face the flat pattern shows: the 3D normal of t0 as drawn
            n0 = np.cross(P[T0[1]] - P[T0[0]], P[T0[2]] - P[T0[0]])
            n0 = n0 / max(np.linalg.norm(n0), 1e-30)
            area = (uv0[1][0] - uv0[0][0]) * (uv0[2][1] - uv0[0][1]) - (uv0[1][1] - uv0[0][1]) * (uv0[2][0] - uv0[0][0])
            if area < 0:
                n0 = -n0
            c1 = sum(P[x] for x in src[t1]) / 3
            is_up = float((c1 - P[i]) @ n0) > 0
            (out["bend"] if math.degrees(abs(ang)) >= MF.BEND_DEG else out["brake"]).append((a, b))
            txt = bend_text(ang, is_up, labels)
            if line is not None:
                txt += f" R{float(part.get('r', t)) * per_metre:.4g}"
            _label(a, b, h, txt, out)
        if orig is not part and orig.get("kind") == "folded":
            fmt = lambda v: f"{float(v) * per_metre:.4g}"                   # noqa: E731
            forms, ribs = CV.view_marks(orig)
            for Q, fm in forms:
                out["form"].append(Q)
                out["text"].append((np.mean(Q, axis=0), h, FT_form_label(fm, fmt), 0.0))
            for a, b in ribs:
                out["rib"].append((a, b))
                _label(a, b, h, labels.get("rib", "RIB"), out)
        return out
    pts, loops, lines = M.flat_pieces(part)
    _split_holes(out, [_clean(np.asarray(lp)) for lp in _loops(list(pts), loops)])
    from . import features as FT
    for a, b in FT.rib_marks(part):
        out["rib"].append((a, b))
        _label(a, b, max(t * 2.0, 0.0025), labels.get("rib", "RIB"), out)
    if part.get("forms"):
        pans, _bd = M.panels(part)
        fmt = lambda v: f"{float(v) * per_metre:.4g}"                       # noqa: E731
        for fm in part["forms"]:
            pan = pans.get(int(fm["panel"]))
            if pan is None:
                continue
            Q = [pan.flat(q) for q in FT.form_outline(fm)]
            out["form"].append(Q)
            c = np.mean(Q, axis=0)
            out["text"].append((c, max(t * 2.0, 0.0025), FT.form_label(fm, fmt), 0.0))
    for fid, a, b, kind in lines:
        if kind == "centre":
            out["bend"].append((a, b))
            f = M.flange_by_id(part, fid)
            d = b - a
            ang = math.degrees(math.atan2(d[1], d[0]))
            if ang > 90 or ang < -90:
                ang += 180
            txt = bend_text(f["angle"], f["angle"] > 0, labels) + f" R{float(f.get('r', part['r'])) * per_metre:.4g}"
            out["text"].append(((a + b) / 2, max(t * 2.5, 0.003), txt, ang))
        else:
            out["limit"].append((a, b))
    return out


def _shift(dr, dx, dy):
    """A copy of a drawing moved by (dx, dy)."""
    d = np.array([dx, dy])
    out = _empty()
    for k in ("outline", "hole", "form"):
        out[k] = [[np.asarray(p) + d for p in poly] for poly in dr[k]]
    for k in ("bend", "brake", "limit", "ruling", "rib"):
        out[k] = [(np.asarray(a) + d, np.asarray(b) + d) for a, b in dr[k]]
    out["text"] = [(np.asarray(p) + d, h, txt, ang) for p, h, txt, ang in dr["text"]]
    return out


def _bounds(dr):
    pts = [p for poly in dr["outline"] for p in poly]
    if not pts:
        return np.zeros(2), np.zeros(2)
    P = np.asarray(pts, float)
    return P.min(0), P.max(0)


def layout(parts, labels=None, per_metre=1000.0):
    """Several flat patterns side by side, each with its name under it: one drawing.

    ``parts``: ``[(part, name)]``. The gap between two patterns is 50 mm (or a tenth of the
    largest pattern, whichever is more)."""
    drawings = [(flat_drawing(p, labels, per_metre), name) for p, name in parts]
    sizes = [(_bounds(d)[1] - _bounds(d)[0]) for d, _n in drawings]
    gap = max(0.05, 0.1 * max([max(sz) for sz in sizes] or [0.0]))
    out = _empty()
    x = 0.0
    for (dr, name), sz in zip(drawings, sizes):
        lo, _hi = _bounds(dr)
        moved = _shift(dr, x - lo[0], -lo[1])
        for k in out:
            out[k] += moved[k]
        h = max(0.006, 0.03 * max(sz))
        if name:
            out["text"].append((np.array([x + sz[0] / 2, -1.6 * h]), h, name, 0.0))
        x += sz[0] + gap
    return out


def dxf_text(part, doc_unit="mm", labels=None) -> str:
    """The flat pattern of one part as DXF text."""
    unit = file_unit(doc_unit)
    return _write(flat_drawing(part, labels, PER_METRE[unit]), unit, _circles(labels))


def dxf_text_many(parts, doc_unit="mm", labels=None) -> str:
    """Several parts' flat patterns in one DXF, side by side: ``parts`` = ``[(part, name)]``."""
    unit = file_unit(doc_unit)
    return _write(layout(parts, labels, PER_METRE[unit]), unit, _circles(labels))


def _circles(labels):
    return not (labels or {}).get("hole_polylines", False)


def as_circle(poly, rel=2e-3):
    """``(centre, radius)`` when a closed polygon is a round hole drawn with straight
    sides (at least 8 corners, all as far from the middle, evenly spread), else None.
    A cutting program follows a true circle at an even speed and knows it for a hole."""
    P = np.asarray(poly, float)
    n = len(P)
    if n < 8:
        return None
    c = P.mean(axis=0)
    r = np.linalg.norm(P - c, axis=1)
    R = float(r.mean())
    if R <= 0 or float(np.abs(r - R).max()) > rel * R:
        return None
    a = np.sort(np.arctan2(P[:, 1] - c[1], P[:, 0] - c[0]))
    gaps = np.diff(np.concatenate([a, [a[0] + 2 * math.pi]]))
    if float(gaps.max()) > 1.5 * 2 * math.pi / n:
        return None
    return c, R


def _write(dr, unit, circles=True) -> str:
    k = PER_METRE[unit]
    L = []

    def w(code, val):
        L.append(f"{code}\n{val}")

    def num(x):
        return f"{x * k:.6f}"

    w(0, "SECTION"); w(2, "HEADER")
    w(9, "$ACADVER"); w(1, "AC1009")
    w(9, "$DWGCODEPAGE"); w(3, "ANSI_1252")
    w(9, "$INSUNITS"); w(70, INSUNITS[unit])
    w(9, "$MEASUREMENT"); w(70, 0 if unit in ("in", "ft") else 1)
    w(0, "ENDSEC")
    w(0, "SECTION"); w(2, "TABLES"); w(0, "TABLE"); w(2, "LAYER"); w(70, 9)
    for name, color, ltype in (("OUTLINE", 7, "CONTINUOUS"), ("HOLE", 4, "CONTINUOUS"),
                               ("FORM", 3, "CONTINUOUS"),
                               ("BEND", 1, "CONTINUOUS"), ("BRAKE", 6, "CONTINUOUS"),
                               ("RIB", 2, "CONTINUOUS"),
                               ("BEND_LIMIT", 8, "CONTINUOUS"), ("RULING", 8, "CONTINUOUS"),
                               ("TEXT", 3, "CONTINUOUS")):
        w(0, "LAYER"); w(2, name); w(70, 0); w(62, color); w(6, ltype)
    w(0, "ENDTAB"); w(0, "ENDSEC")
    w(0, "SECTION"); w(2, "ENTITIES")
    for layer, key in (("OUTLINE", "outline"), ("HOLE", "hole"), ("FORM", "form")):
        for poly in dr[key]:
            ci = as_circle(poly) if circles and key == "hole" else None
            if ci is not None:
                (cx, cy), R = ci
                w(0, "CIRCLE"); w(8, layer); w(10, num(cx)); w(20, num(cy)); w(30, "0.0"); w(40, num(R))
                continue
            w(0, "POLYLINE"); w(8, layer); w(66, 1); w(70, 1)
            w(10, "0.0"); w(20, "0.0"); w(30, "0.0")
            for p in poly:
                w(0, "VERTEX"); w(8, layer); w(10, num(p[0])); w(20, num(p[1])); w(30, "0.0")
            w(0, "SEQEND"); w(8, layer)
    for layer, key in (("BEND", "bend"), ("BRAKE", "brake"), ("BEND_LIMIT", "limit"),
                       ("RULING", "ruling"), ("RIB", "rib")):
        for a, b in dr[key]:
            w(0, "LINE"); w(8, layer)
            w(10, num(a[0])); w(20, num(a[1])); w(30, "0.0")
            w(11, num(b[0])); w(21, num(b[1])); w(31, "0.0")
    for p, h, txt, ang in dr["text"]:
        w(0, "TEXT"); w(8, "TEXT"); w(10, num(p[0])); w(20, num(p[1])); w(30, "0.0")
        w(40, num(h)); w(1, txt); w(50, f"{ang:.3f}"); w(72, 1); w(11, num(p[0])); w(21, num(p[1])); w(31, "0.0")
    w(0, "ENDSEC"); w(0, "EOF")
    return "\n".join(L) + "\n"


def save(path, text):
    """Write DXF text in the code page the header names (accents in part names survive)."""
    with open(path, "w", encoding="cp1252", errors="replace", newline="\n") as fh:
        fh.write(text)
