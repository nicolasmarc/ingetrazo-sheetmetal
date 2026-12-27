# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""Cuts in the outline of a sheet part: corners broken (chamfer or round), notches in a
free edge, and lanced tabs (a U cut in a face, the tongue folded out of it).

Stored in the part:

* ``corners``: ``[{"panel": pid, "v": i, "kind": "chamfer", "a": d_prev, "b": d_next}]``
  or ``{"kind": "round", "r": r}`` — vertex ``i`` of the panel's polygon; ``a`` runs back
  along edge i-1, ``b`` on along edge i.
* ``notches``: ``[{"panel": pid, "edge": i, "s": s, "w": w, "d": d, "shape": "rect"|"u"}]``
  — ``s``: the notch's middle, from the edge's start.
* a lanced tab is a flange of its own, hung on a line inside its parent instead of an
  edge: ``{"line": [[x, y], [x, y]], "edge": -1, "lance": {"rt": r_tip, "g": gap}}``.
  Its panel is the tongue, the opening it leaves in the parent is cut as a hole there
  (the same outline folded and flat: in the flat pattern the tongue and its bend fill it
  back, leaving the cut ``g`` wide).

Pure Python + numpy, no Qt."""
from __future__ import annotations

import copy
import math

import numpy as np

from . import rules

ARC_STEPS_PER_90 = 6
CORNER_KINDS = ("chamfer", "round")
NOTCH_SHAPES = ("rect", "u")


def _arc_pts(c, r, a0, a1, steps=None):
    """Points of an arc of centre ``c`` from angle a0 to a1 (ends included)."""
    n = steps or max(2, int(math.ceil(abs(a1 - a0) / (math.pi / 2) * ARC_STEPS_PER_90)))
    return [np.asarray(c, float) + r * np.array([math.cos(a0 + (a1 - a0) * k / n),
                                                  math.sin(a0 + (a1 - a0) * k / n)])
            for k in range(n + 1)]


# --------------------------------------------------------------------------- corners
def corners_of(part, pid):
    return [c for c in part.get("corners", []) if int(c["panel"]) == int(pid)]


def corner_cut(poly, v, c):
    """The points replacing vertex ``v`` of ``poly`` for corner ``c``, and the distances it
    eats along the previous and the next edge. ``None`` when the corner cannot take it
    (reflex corner, too big for its edges)."""
    n = len(poly)
    P = np.asarray(poly[v], float)
    A = np.asarray(poly[(v - 1) % n], float); B = np.asarray(poly[(v + 1) % n], float)
    la = float(np.linalg.norm(P - A)); lb = float(np.linalg.norm(B - P))
    if la < 1e-12 or lb < 1e-12:
        return None
    ea = (P - A) / la; eb = (B - P) / lb
    turn = ea[0] * eb[1] - ea[1] * eb[0]
    if turn <= 1e-9:
        return None                                          # straight or reflex corner
    if c["kind"] == "chamfer":
        da, db = float(c["a"]), float(c["b"])
        if da <= 0 or db <= 0 or da > la + 1e-12 or db > lb + 1e-12:
            return None
        return [P - ea * da, P + eb * db], da, db
    r = float(c["r"])
    th = math.acos(max(-1.0, min(1.0, float(-ea @ eb))))     # interior angle
    tl = r / math.tan(th / 2)
    if r <= 0 or tl > la + 1e-12 or tl > lb + 1e-12:
        return None
    p1 = P - ea * tl; p2 = P + eb * tl
    nin = np.array([-ea[1], ea[0]])                           # inward (left) normal
    cen = p1 + nin * r
    a0 = math.atan2(*(p1 - cen)[::-1]); a1 = math.atan2(*(p2 - cen)[::-1])
    while a1 < a0:
        a1 += 2 * math.pi
    return _arc_pts(cen, r, a0, a1), tl, tl


def apply_corners(part, pan, edge_pts):
    """Break the panel's corners in its outline. ``edge_pts[i]``: the points of edge i, its
    start vertex first. Changes the lists in place; returns the corners that could not be
    cut (``[(v, reason)]``)."""
    bad = []
    n = len(pan.poly)
    for c in corners_of(part, pan.id):
        v = int(c["v"]) % n
        if pan.flange is not None and v in (0, 1):
            bad.append((v, "corner_bend")); continue
        got = corner_cut(pan.poly, v, c)
        if got is None:
            bad.append((v, "corner_size")); continue
        pts, da, db = got
        P = np.asarray(pan.poly[v], float)
        prev = edge_pts[(v - 1) % n]; nxt = edge_pts[v]
        # nothing else of the outline may lie on the part the corner takes off
        ea = P - np.asarray(pan.poly[(v - 1) % n], float); ea /= np.linalg.norm(ea)
        eb = np.asarray(pan.poly[(v + 1) % n], float) - P; eb /= np.linalg.norm(eb)
        clash = any(float((P - q) @ ea) < da - 1e-9 for q in prev[1:]) or \
            any(float((q - P) @ eb) < db - 1e-9 for q in nxt[1:])
        if clash:
            bad.append((v, "corner_clash")); continue
        edge_pts[v] = [np.asarray(q, float) for q in pts] + nxt[1:]
    return bad


def corner_lines(part, pan, v, c):
    """The broken corner's outline (2D, panel frame) for a preview."""
    got = corner_cut(pan.poly, v, c)
    return None if got is None else got[0]


# --------------------------------------------------------------------------- notches
def notches_of(part, pid, edge=None):
    return [x for x in part.get("notches", [])
            if int(x["panel"]) == int(pid) and (edge is None or int(x["edge"]) == int(edge))]


def notch_points(nt, a, b):
    """The points of one notch along edge a→b (the panel lies on its left)."""
    a = np.asarray(a, float); b = np.asarray(b, float)
    L = float(np.linalg.norm(b - a)); e = (b - a) / L
    inn = np.array([-e[1], e[0]])
    s, w, d = float(nt["s"]), float(nt["w"]), float(nt["d"])
    p0 = a + e * (s - w / 2); p1 = a + e * (s + w / 2)
    if nt.get("shape") == "u" and d > w / 2:
        r = w / 2
        cen = a + e * s + inn * (d - r)
        # from the p0 side, round the bottom, back up the p1 side
        ang0 = math.atan2(*(-e)[::-1])
        arc = _arc_pts(cen, r, ang0, ang0 - math.pi)
        return [p0, *arc, p1]
    return [p0, p0 + inn * d, p1 + inn * d, p1]


def edge_notch_points(part, pan, i, a, b):
    """All the notches of edge i, in order along it."""
    out = []
    for nt in sorted(notches_of(part, pan.id, i), key=lambda x: float(x["s"])):
        out += notch_points(nt, a, b)
    return out


def notches_fit(part, pan, i, nts):
    """Why notches cannot go on edge i (None if they fit)."""
    a, b = pan.edge(i)
    L = float(np.linalg.norm(b - a))
    t = float(part["t"])
    xs = sorted(nts, key=lambda x: float(x["s"]))
    for k, nt in enumerate(xs):
        s, w, d = float(nt["s"]), float(nt["w"]), float(nt["d"])
        if w <= 0 or d <= 0:
            return "notch_size"
        if s - w / 2 < t - 1e-12 or s + w / 2 > L - t + 1e-12:
            return "notch_edge"
        if k and float(xs[k - 1]["s"]) + float(xs[k - 1]["w"]) / 2 + t > s - w / 2 + 1e-12:
            return "notch_overlap"
    return None


# --------------------------------------------------------------------------- lanced tabs
def lance_poly(w, L, rt, steps=None):
    """The tongue in its flange frame: (0, 0)-(w, 0) is the bend, the tip at y = L, its
    corners rounded ``rt`` (w/2: a full round end)."""
    rt = max(0.0, min(float(rt), w / 2, L))
    if rt < 1e-9:
        return [[0.0, 0.0], [w, 0.0], [w, L], [0.0, L]]
    pts = [[0.0, 0.0], [w, 0.0]]
    for q in _arc_pts((w - rt, L - rt), rt, 0.0, math.pi / 2, steps):
        pts.append([float(q[0]), float(q[1])])
    arc2 = _arc_pts((rt, L - rt), rt, math.pi / 2, math.pi, steps)
    if abs(rt - w / 2) < 1e-12:
        arc2 = arc2[1:]                                      # the two arcs meet at the tip
    for q in arc2:
        pts.append([float(q[0]), float(q[1])])
    return pts


def lance_frame(f):
    """``(a, b, e2, o2)`` of a lanced tab's bend line in its parent's frame: the tongue
    goes along ``o2`` (right of a→b)."""
    a, b = (np.asarray(q, float) for q in f["line"])
    e2 = (b - a) / np.linalg.norm(b - a)
    return a, b, e2, np.array([e2[1], -e2[0]])


def lance_outline(part, f):
    """The opening a lanced tab leaves in its parent (parent 2D frame, CCW): the tongue
    and its bend, flat, grown by the cut width on its three free sides; it holds the
    bend line's two ends."""
    t = float(part["t"]); r = float(f.get("r", part["r"]))
    k = rules.k_factor(part)
    ba = rules.bend_allowance(float(f["angle"]), r, t, k)
    a, b, e2, o2 = lance_frame(f)
    w = float(np.linalg.norm(b - a)); L = float(f["length"])
    g = float(f["lance"].get("g", t)); rt = float(f["lance"].get("rt", 0.0))
    W = w + 2 * g; H = ba + L + g; R = min(rt + g, W / 2, H) if rt > 1e-9 else 0.0
    # local: u across (0 at a - g), v from the bend line toward the tip
    loc = lance_poly(W, H, R)
    out = []
    for u, v in loc:
        out.append(a - e2 * g + e2 * u + o2 * v)
    # the bend line's ends on the opening's straight side, a then b
    base = [out[0], a, b, out[1]]
    return base + out[2:]


def lances_of(part, pid):
    return [f for f in part.get("flanges", []) if f.get("line") is not None and int(f["parent"]) == int(pid)]


def lance_holes(part, pid):
    return [lance_outline(part, f) for f in lances_of(part, pid)]


def add_lance(part, pid, centre, direction, w, L, rt, g, angle, r=None):
    """A copy of ``part`` with a lanced tab in panel ``pid``: its bend line centred on
    ``centre`` (2D, panel frame), the tongue going along ``direction``; and its id."""
    p = copy.deepcopy(part)
    d = np.asarray(direction, float); d = d / np.linalg.norm(d)
    e2 = np.array([-d[1], d[0]])                              # so that right of a→b is d
    c = np.asarray(centre, float)
    a = c - e2 * w / 2; b = c + e2 * w / 2
    fid = int(p.get("next_id", 1)); p["next_id"] = fid + 1
    f = {"id": fid, "parent": int(pid), "edge": -1, "line": [a.tolist(), b.tolist()],
         "angle": float(angle), "length": float(L), "ia": 0.0, "ib": 0.0,
         "lance": {"rt": float(rt), "g": float(g)}}
    if r is not None:
        f["r"] = float(r)
    p["flanges"].append(f)
    return p, fid


def checks(part):
    """``[(code, value)]`` for corners, notches and lanced tabs that do not fit."""
    from . import features as FT
    from . import model as M
    out = []
    pans, bends = M.panels(part)
    for pid, pan in pans.items():
        n = len(pan.poly)
        edge_pts = [[np.asarray(pan.edge(i)[0], float)] for i in range(n)]
        for v, why in apply_corners(part, pan, edge_pts):
            out.append((why, (pid, v)))
        taken = {f["edge"] for f in M.children(part, pid)}
        for i in sorted({int(x["edge"]) for x in notches_of(part, pid)}):
            if i in taken or i >= n:
                out.append(("notch_flange", (pid, i))); continue
            why = notches_fit(part, pan, i, notches_of(part, pid, i))
            if why:
                out.append((why, (pid, i)))
        loop = M._panel_loop2(part, pan, bends)
        t = float(part["t"])
        for f in lances_of(part, pid):
            H = np.asarray(lance_outline(part, f), float)
            if any(not FT.inside(q, loop) or FT.dist_to_border(q, loop) < t - 1e-9 for q in H):
                out.append(("lance_edge", f["id"]))
    return out
