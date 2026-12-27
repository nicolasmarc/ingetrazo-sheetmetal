# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""A folded sheet-metal part: a base plate and a tree of flanges, its solid and its flat pattern.

Pure Python + numpy (no Qt), so it is tested on its own.

The part is a plain JSON-safe dict, saved in the group's ``ext["sheetmetal"]``:

    {"v": 1, "kind": "folded", "t": 0.002, "r": 0.002, "k": 0.44, "material": "steel",
     "flat": False, "base": {"origin": [x, y, z], "u": [..], "v": [..],
                             "poly": [[x, y], ...]},            # CCW seen from +u×v
     "flanges": [{"id": 1, "parent": 0, "edge": 2, "angle": 1.5708,
                  "length": 0.03, "ia": 0.0, "ib": 0.0}, ...],
     "next_id": 2}

Every gesture changes this dict; the mesh is always rebuilt from it, so the
flat pattern (and later the STEP export) works from exact numbers, never from
the facets.

Conventions
-----------
* Lengths in metres, angles in radians. ``r`` is the INNER bend radius.
* A panel is a planar polygon of the mid-surface (the neutral layer in the
  3D sense, half the thickness each side). Panel 0 is the base.
* A flange hangs on edge ``edge`` of panel ``parent`` (edge i runs from
  vertex i to i+1). ``angle`` > 0 folds towards the parent's normal (up).
* ``length`` is the straight part after the bend (tangent to free edge).
* ``ia`` / ``ib``: how far the flange stops short of the edge's start / end
  (corner gaps), measured along the edge.
* A flange panel is the rectangle (0, 0) (w, 0) (w, L) (0, L) in its own
  frame; edge 0 is the bend, edge 2 the free far edge, 1 and 3 the sides.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from . import rules

BEND_STEPS_PER_90 = 8


# --------------------------------------------------------------------------- creation
def new_plate(origin, u, v, poly, t=0.002, material="steel", r=None, k=None) -> dict:
    """A flat base plate: ``poly`` 2D points in the frame (origin, u, v)."""
    u = np.asarray(u, float); u = u / np.linalg.norm(u)
    v = np.asarray(v, float); v = v - u * np.dot(u, v); v = v / np.linalg.norm(v)
    pts = [list(map(float, p)) for p in poly]
    if _signed_area(pts) < 0:
        pts = pts[::-1]
    mat = rules.material(material)
    return {"v": 1, "kind": "folded", "t": float(t), "material": material,
            "r": float(r) if r is not None else mat["rmin"] * float(t),
            "k": float(k) if k is not None else mat["k"],
            "flat": False,
            "base": {"origin": list(map(float, origin)), "u": u.tolist(), "v": v.tolist(),
                     "poly": pts},
            "flanges": [], "next_id": 1}


def rectangle(width, depth, origin=(0.0, 0.0, 0.0), **kw) -> dict:
    """A width × depth plate lying on the XY plane, its corner at ``origin``."""
    return new_plate(origin, (1, 0, 0), (0, 1, 0),
                     [(0, 0), (width, 0), (width, depth), (0, depth)], **kw)


def _signed_area(pts) -> float:
    a = 0.0
    for i in range(len(pts)):
        x0, y0 = pts[i]; x1, y1 = pts[(i + 1) % len(pts)]
        a += x0 * y1 - x1 * y0
    return a / 2.0


# --------------------------------------------------------------------------- panels
class Panel:
    """One planar panel: its 2D polygon and where it sits (3D frame and flat frame)."""
    __slots__ = ("id", "poly", "O", "X", "Y", "N", "fO", "fX", "fY", "flange")

    def world(self, p):
        return self.O + p[0] * self.X + p[1] * self.Y

    def flat(self, p):
        return self.fO + p[0] * self.fX + p[1] * self.fY

    def edge(self, i):
        n = len(self.poly)
        return np.asarray(self.poly[i], float), np.asarray(self.poly[(i + 1) % n], float)


def flange_by_id(part, fid):
    for f in part["flanges"]:
        if f["id"] == fid:
            return f
    return None


def children(part, pid):
    return [f for f in part["flanges"] if f["parent"] == pid]


def _edge_frames(panel, i):
    """3D and flat data of edge ``i`` of ``panel``: a, b (2D), e, d (3D unit), e/d flat."""
    a, b = panel.edge(i)
    e2 = (b - a) / np.linalg.norm(b - a)
    o2 = np.array([e2[1], -e2[0]])                       # outward for a CCW polygon
    e3 = e2[0] * panel.X + e2[1] * panel.Y
    d3 = o2[0] * panel.X + o2[1] * panel.Y
    ef = e2[0] * panel.fX + e2[1] * panel.fY
    df = o2[0] * panel.fX + o2[1] * panel.fY
    return a, b, e2, e3, d3, ef, df


def flange_geometry(part, parent, f):
    """Where a flange's bend starts and its panel frame (3D and flat)."""
    t, r, k = float(part["t"]), float(part["r"]), float(part["k"])
    a, b, e2, e3, d3, ef, df = _edge_frames(parent, f["edge"])
    a1 = a + e2 * float(f.get("ia", 0.0))
    b1 = b - e2 * float(f.get("ib", 0.0))
    ang = float(f["angle"]); s = 1.0 if ang >= 0 else -1.0; phi = abs(ang)
    Rm = r + t / 2.0
    n3 = parent.N
    pan = Panel()
    pan.id = f["id"]; pan.flange = f
    w = float(np.linalg.norm(b1 - a1)); L = float(f["length"])
    pan.poly = [[0.0, 0.0], [w, 0.0], [w, L], [0.0, L]]
    Eb = parent.world(b1)
    pan.O = Eb + d3 * Rm * math.sin(phi) + s * n3 * Rm * (1 - math.cos(phi))
    pan.X = -e3
    pan.Y = d3 * math.cos(phi) + s * n3 * math.sin(phi)
    pan.N = np.cross(pan.X, pan.Y)
    ba = rules.bend_allowance(ang, r, t, k)
    pan.fO = parent.flat(b1) + df * ba
    pan.fX = -ef
    pan.fY = df
    bend = {"fid": f["id"], "a1": a1, "b1": b1, "e3": e3, "d3": d3, "n3": n3, "s": s,
            "phi": phi, "Rm": Rm, "ba": ba, "ef": ef, "df": df, "parent": parent.id}
    return pan, bend


def panels(part):
    """``(panels by id, bends by flange id)``, walking the flange tree from the base."""
    b = part["base"]
    base = Panel()
    base.id = 0; base.flange = None
    base.poly = [list(p) for p in b["poly"]]
    base.O = np.asarray(b["origin"], float)
    base.X = np.asarray(b["u"], float); base.Y = np.asarray(b["v"], float)
    base.N = np.cross(base.X, base.Y)
    base.fO = np.zeros(2); base.fX = np.array([1.0, 0.0]); base.fY = np.array([0.0, 1.0])
    out = {0: base}; bends = {}
    todo = [0]
    while todo:
        pid = todo.pop(0)
        for f in children(part, pid):
            pan, bend = flange_geometry(part, out[pid], f)
            out[f["id"]] = pan; bends[f["id"]] = bend
            todo.append(f["id"])
    return out, bends


# --------------------------------------------------------------------------- edits
def free_edges(part, pid):
    """Edges of panel ``pid`` with no flange on them (flange panels: never edge 0)."""
    pans, _ = panels(part)
    n = len(pans[pid].poly)
    taken = {f["edge"] for f in children(part, pid)}
    first = 1 if pid != 0 else 0
    return [i for i in range(first, n) if i not in taken]


def add_flange(part, pid, edge, angle, length) -> tuple[dict, int]:
    """A copy of ``part`` with a new flange on ``edge`` of panel ``pid``; and its id.

    Two flanges on the edges of a convex corner leave an open corner of
    (r + t) × (r + t) in plan and never meet, so the flange spans its whole
    edge; ``ia`` / ``ib`` stay for corner joints that trim it later."""
    p = copy.deepcopy(part)
    ia = ib = 0.0
    fid = int(p.get("next_id", 1))
    p["next_id"] = fid + 1
    p["flanges"].append({"id": fid, "parent": int(pid), "edge": int(edge), "angle": float(angle),
                         "length": float(length), "ia": ia, "ib": ib})
    return p, fid


def set_flange(part, fid, **changes) -> dict:
    p = copy.deepcopy(part)
    f = flange_by_id(p, fid)
    for k, v in changes.items():
        f[k] = float(v)
    return p


def remove_flange(part, fid) -> dict:
    """Take a flange off, with every flange hanging on it."""
    p = copy.deepcopy(part)
    gone = {fid}
    changed = True
    while changed:
        changed = False
        for f in p["flanges"]:
            if f["parent"] in gone and f["id"] not in gone:
                gone.add(f["id"]); changed = True
    p["flanges"] = [f for f in p["flanges"] if f["id"] not in gone]
    return p


def move_base_edge(part, edge, delta) -> dict:
    """Push (delta < 0) or pull (delta > 0) one edge of the base plate along its outward normal."""
    p = copy.deepcopy(part)
    poly = [np.asarray(q, float) for q in p["base"]["poly"]]
    n = len(poly)
    a, b = poly[edge], poly[(edge + 1) % n]
    e2 = (b - a) / np.linalg.norm(b - a)
    o2 = np.array([e2[1], -e2[0]])
    # move the two ends along their neighbouring edges so the shape keeps its angles
    for idx, nb in ((edge, (edge - 1) % n), ((edge + 1) % n, (edge + 2) % n)):
        q = poly[idx]; other = poly[nb]
        along = other - q
        c = float(np.dot(along, o2))
        if abs(c) > 1e-9 * max(1.0, np.linalg.norm(along)):
            poly[idx] = q + along * (delta / c)
        else:
            poly[idx] = q + o2 * delta
    p["base"]["poly"] = [q.tolist() for q in poly]
    return p


def edge_length(part, pid, edge) -> float:
    pans, _ = panels(part)
    a, b = pans[pid].edge(edge)
    return float(np.linalg.norm(b - a))


def set_material(part, t=None, material=None, r=None, k=None) -> dict:
    p = copy.deepcopy(part)
    if material is not None:
        p["material"] = material
    if t is not None:
        p["t"] = float(t)
    if r is not None:
        p["r"] = float(r)
    if k is not None:
        p["k"] = float(k)
    return p


# --------------------------------------------------------------------------- mid surface
class _Verts:
    """Welded vertex table: positions (and normals) keyed by rounded position."""

    def __init__(self):
        self.pos = []; self.nrm = []; self.key = {}

    def add(self, p, n):
        k = tuple(np.round(np.asarray(p, float) / 1e-9).astype(np.int64))
        i = self.key.get(k)
        if i is None:
            i = len(self.pos); self.key[k] = i
            self.pos.append(np.asarray(p, float)); self.nrm.append(np.asarray(n, float))
        return i


def _panel_loop(part, pan, bends, world=True):
    """The panel's outline as points, with the bend starts (a1, b1) inserted."""
    loop = []
    n = len(pan.poly)
    starts = {}
    for f in children(part, pan.id):
        bd = bends[f["id"]]
        starts[f["edge"]] = (bd["a1"], bd["b1"])
    for i in range(n):
        a, b = pan.edge(i)
        pts = [a]
        if i in starts:
            a1, b1 = starts[i]
            if np.linalg.norm(a1 - a) > 1e-9:
                pts.append(a1)
            if np.linalg.norm(b - b1) > 1e-9:
                pts.append(b1)
        for q in pts:
            loop.append(pan.world(q) if world else pan.flat(q))
    return loop


def mid_pieces(part, steps=None):
    """Mid-surface pieces of the folded part: ``(_Verts, [index loops])``, every
    loop counter-clockwise about its normal."""
    pans, bends = panels(part)
    vt = _Verts(); loops = []
    for pid, pan in pans.items():
        loops.append([vt.add(q, pan.N) for q in _panel_loop(part, pan, bends)])
    for fid, bd in bends.items():
        par = pans[bd["parent"]]
        nseg = max(2, int(math.ceil(bd["phi"] / (math.pi / 2) * (steps or BEND_STEPS_PER_90))))
        A = par.world(bd["a1"]); B = par.world(bd["b1"])
        ring_a, ring_b = [], []
        for j in range(nseg + 1):
            ph = bd["phi"] * j / nseg
            off = bd["d3"] * bd["Rm"] * math.sin(ph) + bd["s"] * bd["n3"] * bd["Rm"] * (1 - math.cos(ph))
            nn = bd["n3"] * math.cos(ph) - bd["s"] * bd["d3"] * math.sin(ph)
            ring_a.append(vt.add(A + off, nn)); ring_b.append(vt.add(B + off, nn))
        for j in range(nseg):
            loops.append([ring_a[j], ring_b[j], ring_b[j + 1], ring_a[j + 1]][::-1])
    return vt, loops


def flat_pieces(part):
    """Flat pattern pieces (2D, in the base frame): ``(points (V, 2), loops, bend lines)``.

    Bend lines: ``(fid, p, q, kind)`` with kind "centre" or "tangent"."""
    pans, bends = panels(part)
    vt = _Verts(); loops = []; lines = []
    z = np.array([0.0, 0.0, 1.0])
    for pid, pan in pans.items():
        loops.append([vt.add(np.r_[q, 0.0], z) for q in _panel_loop(part, pan, bends, world=False)])
    for fid, bd in bends.items():
        par = pans[bd["parent"]]
        A = par.flat(bd["a1"]); B = par.flat(bd["b1"])
        off = bd["df"] * bd["ba"]
        ids = [vt.add(np.r_[q, 0.0], z) for q in (A, A + off, B + off, B)]
        loops.append(ids)
        lines.append((fid, A + off / 2, B + off / 2, "centre"))
        lines.append((fid, A, B, "tangent"))
        lines.append((fid, A + off, B + off, "tangent"))
    pts = np.array([p[:2] for p in vt.pos]) if vt.pos else np.zeros((0, 2))
    return pts, loops, lines


# --------------------------------------------------------------------------- solids
def thicken(pos, nrm, loops, t, scale=None):
    """A closed solid from mid-surface pieces: skins at ±t/2 and walls on the free border.

    ``scale`` (per vertex, ≥ 1) lengthens the offset where a vertex's normal leans
    away from the faces round it, so each face stays t thick.
    Returns ``(vertices (V, 3), faces [index lists])``, faces facing outwards."""
    pos = np.asarray(pos, float); nrm = np.asarray(nrm, float)
    nv = len(pos)
    off = nrm * (t / 2.0)
    if scale is not None:
        off = off * np.asarray(scale, float)[:, None]
    top = pos + off
    bot = pos - off
    verts = np.vstack([top, bot])
    faces = []
    count = {}
    for lp in loops:
        faces.append(list(lp))                                   # top skin, CCW about +n
        faces.append([i + nv for i in lp[::-1]])                 # bottom skin
        for j in range(len(lp)):
            a, b = lp[j], lp[(j + 1) % len(lp)]
            key = (min(a, b), max(a, b))
            count.setdefault(key, []).append((a, b))
    for key, uses in count.items():
        if len(uses) == 1:
            a, b = uses[0]
            faces.append([b, a, a + nv, b + nv])
    return verts, faces


def solid(part):
    """``(vertices, faces)`` of the part: folded, or flat when ``part["flat"]``."""
    t = float(part["t"])
    if part.get("flat"):
        return flat_solid(part)
    vt, loops = mid_pieces(part)
    return thicken(vt.pos, vt.nrm, loops, t)


def flat_solid(part):
    """The flat pattern as a plate lying in the base plane (same origin and frame)."""
    pts, loops, _lines = flat_pieces(part)
    b = part["base"]
    O = np.asarray(b["origin"], float); U = np.asarray(b["u"], float); V = np.asarray(b["v"], float)
    N = np.cross(U, V)
    pos = [O + p[0] * U + p[1] * V for p in pts]
    nrm = [N] * len(pos)
    return thicken(pos, nrm, loops, float(part["t"]))


def flat_to_world(part, p2):
    b = part["base"]
    O = np.asarray(b["origin"], float); U = np.asarray(b["u"], float); V = np.asarray(b["v"], float)
    p2 = np.atleast_2d(np.asarray(p2, float))
    return O + p2[:, :1] * U + p2[:, 1:2] * V


# --------------------------------------------------------------------------- reports
def flat_report(part) -> dict:
    """Overall size, area and mass of the flat pattern."""
    pts, loops, lines = flat_pieces(part)
    area = 0.0
    for lp in loops:
        area += abs(_signed_area([pts[i] for i in lp]))
    if len(pts):
        lo, hi = pts.min(0), pts.max(0)
        # smallest bounding rectangle over the piece edge directions
        best = (hi[0] - lo[0], hi[1] - lo[1])
        for lp in loops:
            for j in range(len(lp)):
                d = pts[lp[(j + 1) % len(lp)]] - pts[lp[j]]
                ln = np.linalg.norm(d)
                if ln < 1e-9:
                    continue
                c, s = d / ln
                R = np.array([[c, s], [-s, c]])
                q = pts @ R.T
                w, h = q.max(0) - q.min(0)
                if w * h < best[0] * best[1] - 1e-12:
                    best = (w, h)
        size = (max(best), min(best))
    else:
        size = (0.0, 0.0)
    t = float(part["t"])
    mass = area * t * rules.material(part.get("material", "steel"))["density"]
    return {"size": size, "area": area, "mass": mass, "bends": len(part["flanges"])}


def checks(part) -> list:
    """Problems against the sheet-metal rules: ``[(code, fid or None, value)]``."""
    out = []
    if float(part["r"]) < rules.min_radius(part) - 1e-12:
        out.append(("radius_min", None, rules.min_radius(part)))
    for f in part["flanges"]:
        if float(f["length"]) < rules.min_flange(part) - 1e-12:
            out.append(("flange_min", f["id"], rules.min_flange(part)))
        _a, why = rules.clamp_angle(float(f["angle"]))
        if why:
            out.append((why[0], f["id"], why[1]))
    return out
