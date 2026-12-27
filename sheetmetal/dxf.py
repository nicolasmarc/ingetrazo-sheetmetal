# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""The flat pattern as a DXF drawing (R12, plain text, read by every CAD program).

Layers: ``OUTLINE`` (the cut outline, closed polylines), ``BEND`` (bend centre lines),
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


def flat_drawing(part, labels=None, per_metre=1000.0):
    """``{"outline": [polygons], "bend": [segments], "limit": [...], "ruling": [...],
    "text": [(point, height, text, angle_deg)]}`` in metres, 2D."""
    labels = labels or {}
    up = labels.get("up", "UP"); down = labels.get("down", "DOWN")
    out = {"outline": [], "bend": [], "limit": [], "ruling": [], "text": []}
    t = float(part["t"])
    if part.get("kind") == "loft":
        fa, fb = LO.unfold(part)
        pts, tris = LO._flat_outline(fa, fb)
        out["outline"] = [_clean(np.asarray(lp)) for lp in _loops(list(pts), [list(x) for x in tris])]
        _A, _B, seq, folds = LO.rulings(part)
        for s in range(1, len(seq) - 1):
            (out["bend"] if s in folds else out["ruling"]).append((fa[s], fb[s]))
        return out
    if part.get("kind") == "surface":
        pts, tris, res = MF.flat_mesh(part)
        out["outline"] = [_clean(np.asarray(lp)) for lp in _loops(list(pts), tris)]
        P = np.asarray(part["points"], float)
        src = [tuple(t) for t in part["tris"]]          # the unfolding's own triangle order
        # flat position of each (vertex, triangle) corner
        corner = {}
        for ti, t3 in enumerate(src):
            for k_ in range(3):
                corner.setdefault(t3[k_], []).append(res["uv"][ti][k_])
        for i, j, ang in MF.bends(part):
            for ti, t3 in enumerate(src):
                if i in t3 and j in t3:                    # either side of the bend: same line
                    a = res["uv"][ti][list(t3).index(i)]; b = res["uv"][ti][list(t3).index(j)]
                    break
            out["bend"].append((a, b))
            d = b - a
            rot = math.degrees(math.atan2(d[1], d[0]))
            if rot > 90 or rot < -90:
                rot += 180
            txt = f"{math.degrees(abs(ang)):.1f}%%d {up if ang > 0 else down}"
            out["text"].append(((a + b) / 2, max(t * 2.5, 0.003), txt, rot))
        return out
    pts, loops, lines = M.flat_pieces(part)
    out["outline"] = [_clean(np.asarray(lp)) for lp in _loops(list(pts), loops)]
    for fid, a, b, kind in lines:
        if kind == "centre":
            out["bend"].append((a, b))
            f = M.flange_by_id(part, fid)
            d = b - a
            ang = math.degrees(math.atan2(d[1], d[0]))
            if ang > 90 or ang < -90:
                ang += 180
            txt = f"{math.degrees(abs(f['angle'])):.1f}%%d {up if f['angle'] > 0 else down} R{part['r'] * per_metre:.4g}"
            out["text"].append(((a + b) / 2, max(t * 2.5, 0.003), txt, ang))
        else:
            out["limit"].append((a, b))
    return out


def _shift(dr, dx, dy):
    """A copy of a drawing moved by (dx, dy)."""
    d = np.array([dx, dy])
    return {"outline": [[np.asarray(p) + d for p in poly] for poly in dr["outline"]],
            "bend": [(np.asarray(a) + d, np.asarray(b) + d) for a, b in dr["bend"]],
            "limit": [(np.asarray(a) + d, np.asarray(b) + d) for a, b in dr["limit"]],
            "ruling": [(np.asarray(a) + d, np.asarray(b) + d) for a, b in dr["ruling"]],
            "text": [(np.asarray(p) + d, h, txt, ang) for p, h, txt, ang in dr["text"]]}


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
    out = {"outline": [], "bend": [], "limit": [], "ruling": [], "text": []}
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
    return _write(flat_drawing(part, labels, PER_METRE[unit]), unit)


def dxf_text_many(parts, doc_unit="mm", labels=None) -> str:
    """Several parts' flat patterns in one DXF, side by side: ``parts`` = ``[(part, name)]``."""
    unit = file_unit(doc_unit)
    return _write(layout(parts, labels, PER_METRE[unit]), unit)


def _write(dr, unit) -> str:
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
    w(0, "SECTION"); w(2, "TABLES"); w(0, "TABLE"); w(2, "LAYER"); w(70, 5)
    for name, color, ltype in (("OUTLINE", 7, "CONTINUOUS"), ("BEND", 1, "CONTINUOUS"),
                               ("BEND_LIMIT", 8, "CONTINUOUS"), ("RULING", 8, "CONTINUOUS"),
                               ("TEXT", 3, "CONTINUOUS")):
        w(0, "LAYER"); w(2, name); w(70, 0); w(62, color); w(6, ltype)
    w(0, "ENDTAB"); w(0, "ENDSEC")
    w(0, "SECTION"); w(2, "ENTITIES")
    for poly in dr["outline"]:
        w(0, "POLYLINE"); w(8, "OUTLINE"); w(66, 1); w(70, 1)
        w(10, "0.0"); w(20, "0.0"); w(30, "0.0")
        for p in poly:
            w(0, "VERTEX"); w(8, "OUTLINE"); w(10, num(p[0])); w(20, num(p[1])); w(30, "0.0")
        w(0, "SEQEND"); w(8, "OUTLINE")
    for layer, key in (("BEND", "bend"), ("BEND_LIMIT", "limit"), ("RULING", "ruling")):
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
