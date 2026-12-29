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

from . import cuts as CU
from . import features as FT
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
    __slots__ = ("id", "poly", "O", "X", "Y", "N", "fO", "fX", "fY", "flange", "attach")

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


def children(part, pid, lances=False):
    """The flanges on the edges of panel ``pid`` (with ``lances``: the lanced tabs cut in
    it too)."""
    return [f for f in part["flanges"] if f["parent"] == pid and (lances or f.get("line") is None)]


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
    """Where a flange's bend starts and its panel frame (3D and flat). A flange may have
    its own inner radius ``r`` (a hem)."""
    t, r = float(part["t"]), float(f.get("r", part["r"]))
    k = rules.k_factor(part)
    if f.get("line") is not None:                      # a lanced tab: on a line inside the parent
        a, b, e2, o2 = CU.lance_frame(f)
        e3 = e2[0] * parent.X + e2[1] * parent.Y
        d3 = o2[0] * parent.X + o2[1] * parent.Y
        ef = e2[0] * parent.fX + e2[1] * parent.fY
        df = o2[0] * parent.fX + o2[1] * parent.fY
        a1, b1 = a, b
    else:
        a, b, e2, e3, d3, ef, df = _edge_frames(parent, f["edge"])
        a1 = a + e2 * float(f.get("ia", 0.0))
        b1 = b - e2 * float(f.get("ib", 0.0))
    ang = float(f["angle"]); s = 1.0 if ang >= 0 else -1.0; phi = abs(ang)
    Rm = r + t / 2.0
    n3 = parent.N
    pan = Panel()
    pan.id = f["id"]; pan.flange = f
    w = float(np.linalg.norm(b1 - a1)); L = float(f["length"])
    eb = float(f.get("eb", 0.0)); ea = float(f.get("ea", 0.0))
    ta, tb = (float(x) for x in f.get("taper", (0.0, 0.0)))      # mitred ends (lips in a corner)
    if f.get("lance") is not None:
        pan.poly = CU.lance_poly(w, L, float(f["lance"].get("rt", 0.0)))
    else:
        pan.poly = [[-eb, 0.0], [w + ea, 0.0], [w + ea - tb, L], [-eb + ta, L]]
    pan.attach = (np.array([0.0, 0.0]), np.array([w, 0.0]))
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
    base.id = 0; base.flange = None; base.attach = None
    base.poly = [list(p) for p in b["poly"]]
    base.O = np.asarray(b["origin"], float)
    base.X = np.asarray(b["u"], float); base.Y = np.asarray(b["v"], float)
    base.N = np.cross(base.X, base.Y)
    base.fO = np.zeros(2); base.fX = np.array([1.0, 0.0]); base.fY = np.array([0.0, 1.0])
    out = {0: base}; bends = {}
    todo = [0]
    while todo:
        pid = todo.pop(0)
        for f in children(part, pid, lances=True):
            pan, bend = flange_geometry(part, out[pid], f)
            out[f["id"]] = pan; bends[f["id"]] = bend
            todo.append(f["id"])
    return out, bends


# --------------------------------------------------------------------------- edits
def free_edges(part, pid):
    """Edges of panel ``pid`` with no flange on them (flange panels: never edge 0)."""
    pans, _ = panels(part)
    if pans[pid].flange is not None and pans[pid].flange.get("line") is not None:
        return []                                      # a lanced tab's tongue: nothing hangs on it
    n = len(pans[pid].poly)
    taken = {f["edge"] for f in children(part, pid)}
    first = 1 if pid != 0 else 0
    return [i for i in range(first, n) if i not in taken]


def add_flange_auto(part, pid, edge, angle, length) -> tuple[dict, int]:
    """:func:`add_flange`, and on a flange's side edge (a flange on the edge of a bend) the
    new flange starts past the bend it stands by, so the two bends do not meet."""
    p, fid = add_flange(part, pid, edge, angle, length)
    if pid != 0 and edge in (1, 3):
        f = flange_by_id(p, fid)
        par = flange_by_id(p, pid)
        clear = float(par.get("r", p["r"])) + float(p["t"])
        f["ia" if edge == 1 else "ib"] = clear
    return p, fid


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


def side_offset(part, fid, end) -> float:
    """How far flange ``fid``'s side at ``end`` ("a" or "b") reaches past its bend end
    (> 0: extension beyond the edge; < 0: the flange stops short of it)."""
    f = flange_by_id(part, fid)
    return float(f.get("e" + end, 0.0)) - float(f.get("i" + end, 0.0))


def set_side(part, fid, end, offset) -> dict:
    """Move a flange's side: a negative offset narrows the flange (and its bend), a positive
    one extends the straight part past the bend end (for a corner joint)."""
    p = copy.deepcopy(part)
    f = flange_by_id(p, fid)
    f["e" + end] = max(float(offset), 0.0)
    f["i" + end] = max(-float(offset), 0.0)
    return p


def flange_width(part, fid) -> float:
    f = flange_by_id(part, fid)
    pans, _ = panels(part)
    a, b = pans[f["parent"]].edge(f["edge"])
    return float(np.linalg.norm(b - a)) - float(f.get("ia", 0.0)) - float(f.get("ib", 0.0))


JOINTS = ("open", "a_over_b", "b_over_a")


def corners(part, pid=0):
    """Corners of panel ``pid`` where two flanges meet: ``[(vertex, fid_in, fid_out)]``.
    ``fid_in`` hangs on the edge ending at the vertex, ``fid_out`` on the one leaving it."""
    pans, _ = panels(part)
    n = len(pans[pid].poly)
    by_edge = {f["edge"]: f for f in children(part, pid)}
    out = []
    for k in range(n):
        fin = by_edge.get((k - 1) % n); fout = by_edge.get(k)
        if fin is not None and fout is not None:
            out.append((k, fin["id"], fout["id"]))
    return out


def joint_of(part, pid, vertex) -> str:
    return part.get("joints", {}).get(f"{pid}:{vertex}", "open")


def can_join(part, pid, vertex):
    """``(True, None)`` when a corner joint can close this corner, else ``(False, reason)``."""
    pans, _ = panels(part)
    pan = pans[pid]
    n = len(pan.poly)
    a, b = pan.edge((vertex - 1) % n); c, d = pan.edge(vertex)
    e1 = (b - a) / np.linalg.norm(b - a); e2 = (d - c) / np.linalg.norm(d - c)
    if abs(float(np.dot(e1, e2))) > 1e-6 or (e1[0] * e2[1] - e1[1] * e2[0]) < 0:
        return False, "corner_square"
    for k, fin, fout in corners(part, pid):
        if k == vertex:
            f1, f2 = flange_by_id(part, fin), flange_by_id(part, fout)
            if (abs(abs(f1["angle"]) - math.pi / 2) > 1e-6 or abs(abs(f2["angle"]) - math.pi / 2) > 1e-6
                    or (f1["angle"] > 0) != (f2["angle"] > 0)):
                return False, "corner_90"
            return True, None
    return False, "corner_none"


def set_joint(part, pid, vertex, kind) -> dict:
    """Close (or open) the corner at ``vertex`` of panel ``pid``.

    ``a_over_b``: the flange coming in covers the end of the one going out (it reaches its
    outer face, r + t past the corner; the other stops the corner gap short of its inner
    face, r − gap past the corner); ``b_over_a`` the other way round; ``open`` neither."""
    p = copy.deepcopy(part)
    t = float(p["t"]); r = float(p["r"]); g = float(p.get("corner_gap", rules.CORNER_GAP))
    for k, fin, fout in corners(p, pid):
        if k != vertex:
            continue
        f1, f2 = flange_by_id(p, fin), flange_by_id(p, fout)
        f1["ib"] = f2["ia"] = 0.0
        if kind == "a_over_b":
            f1["eb"], f2["ea"] = r + t, max(r - g, 0.0)
        elif kind == "b_over_a":
            f1["eb"], f2["ea"] = max(r - g, 0.0), r + t
        else:
            f1["eb"] = f2["ea"] = 0.0
        p.setdefault("joints", {})[f"{pid}:{vertex}"] = kind
    return p


def scale(part, factor) -> dict:
    """The part scaled about its base's centre: outline and flange lengths change,
    thickness, bend radius and angles stay (they are the sheet's, not the size's)."""
    p = copy.deepcopy(part)
    poly = np.asarray(p["base"]["poly"], float)
    c = poly.mean(0)
    p["base"]["poly"] = (c + (poly - c) * factor).tolist()
    for f in p["flanges"]:
        f["length"] = float(f["length"]) * factor
        for k in ("ia", "ib"):
            f[k] = float(f.get(k, 0.0)) * factor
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


def relief_size(part):
    """Bend relief notch: ``(width along the edge, depth into the panel)``."""
    t = float(part["t"]); r = float(part["r"])
    return float(part.get("relief_w", t)), float(part.get("relief_d", r + t))


def _panel_loop(part, pan, bends, world=True):
    """The panel's outline, in 3D (``world``) or in the flat pattern."""
    loop = _panel_loop2(part, pan, bends, flat=not world)
    return [pan.world(q) if world else pan.flat(q) for q in loop]


def _panel_pieces(part, pan, bends, flat=False):
    """The panel as pieces in its own 2D frame: its outline alone, or triangles when it
    has holes. ``(points, [loops])``."""
    loop = _panel_loop2(part, pan, bends, flat)
    holes = [FT.hole_outline(h) for h in FT.holes_of(part, pan.id)] + CU.lance_holes(part, pan.id)
    if not holes:
        return loop, [list(range(len(loop)))]
    return FT.panel_with_holes(loop, holes)


def _panel_loop2(part, pan, bends, flat=False):
    """The panel's outline as points: the bend starts (a1, b1) inserted, bend reliefs cut
    where a flange stops short of its edge's end, and the panel's own bend attachment."""
    loop = []
    n = len(pan.poly)
    starts = {}; plain = set()
    for f in children(part, pan.id):
        bd = bends[f["id"]]
        starts[f["edge"]] = (bd["a1"], bd["b1"])
        if f.get("auto_corner"):                   # a lip mitred in a corner: no relief notch
            plain.add(f["edge"])
    wr, dr = relief_size(part)
    use_relief = bool(part.get("relief", True))
    edge_pts = []
    for i in range(n):
        a, b = pan.edge(i)
        pts = [a]
        if i == 0 and pan.attach is not None:
            for q in pan.attach:
                if np.linalg.norm(q - a) > 1e-9 and np.linalg.norm(q - b) > 1e-9:
                    pts.append(q)
        if i in starts:
            a1, b1 = starts[i]
            e2 = (b - a) / np.linalg.norm(b - a); o2 = np.array([e2[1], -e2[0]])
            relief_here = use_relief and i not in plain
            if np.linalg.norm(a1 - a) > 1e-9:
                if relief_here:
                    p1 = a1 - e2 * min(wr, float(np.dot(a1 - a, e2)))
                    if np.linalg.norm(p1 - a) > 1e-9:
                        pts.append(p1)
                    pts += [p1 - o2 * dr, a1 - o2 * dr]
                pts.append(a1)
            if np.linalg.norm(b - b1) > 1e-9:
                pts.append(b1)
                if relief_here:
                    q1 = b1 + e2 * min(wr, float(np.dot(b - b1, e2)))
                    pts += [b1 - o2 * dr, q1 - o2 * dr]
                    if np.linalg.norm(q1 - b) > 1e-9:
                        pts.append(q1)
        else:
            pts += FT.edge_points(part, pan, i, a, b, flat)
        edge_pts.append([np.asarray(q, float) for q in pts])
    if part.get("corners"):
        CU.apply_corners(part, pan, edge_pts)
    for pts in edge_pts:
        loop += pts
    return loop


def mid_pieces(part, steps=None):
    """Mid-surface pieces of the folded part: ``(_Verts, [index loops])``, every
    loop counter-clockwise about its normal."""
    pans, bends = panels(part)
    vt = _Verts(); loops = []
    for pid, pan in pans.items():
        pts, lps = _panel_pieces(part, pan, bends)
        ids = [vt.add(pan.world(q), pan.N) for q in pts]
        loops += [[ids[i] for i in lp] for lp in lps]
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
        pts, lps = _panel_pieces(part, pan, bends, flat=True)
        ids = [vt.add(np.r_[pan.flat(q), 0.0], z) for q in pts]
        loops += [[ids[i] for i in lp] for lp in lps]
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
    V, F = thicken(vt.pos, vt.nrm, loops, t)
    for RV, RF in (FT.rib_solids(part), FT.hinge_solids(part), FT.form_solids(part)):
        if len(RV):
            F = F + [[i + len(V) for i in f] for f in RF]
            V = np.vstack([V, RV])
    return V, F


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


def _prism(pan, t, shrink=1e-6):
    """A panel as a convex prism: its corner points (both skins), face and side normals,
    edge directions. None for a concave panel (skipped by the collision check)."""
    poly = [np.asarray(q, float) for q in pan.poly]
    n = len(poly)
    for i in range(n):
        a, b, c = poly[i], poly[(i + 1) % n], poly[(i + 2) % n]
        if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) < -1e-12:
            return None
    cen = sum(poly) / n
    poly = [cen + (q - cen) * (1 - 1e-6) for q in poly]          # touching is not hitting
    h = t / 2 - shrink
    pts = [pan.world(q) + pan.N * s for q in poly for s in (h, -h)]
    axes = [pan.N]; dirs = [pan.N]
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        e2 = (b - a) / max(np.linalg.norm(b - a), 1e-18)
        e3 = e2[0] * pan.X + e2[1] * pan.Y
        dirs.append(e3)
        axes.append(np.cross(e3, pan.N))
    return np.array(pts), axes, dirs


def _overlap(P, Q):
    """Separating-axis test of two convex prisms: True when they intersect."""
    (pa, axa, da), (pb, axb, db) = P, Q
    axes = list(axa) + list(axb)
    for u in da:
        for v in db:
            c = np.cross(u, v)
            if np.linalg.norm(c) > 1e-9:
                axes.append(c / np.linalg.norm(c))
    for ax in axes:
        x = pa @ ax; y = pb @ ax
        if x.max() < y.min() - 1e-12 or y.max() < x.min() - 1e-12:
            return False
    return True


def collisions(part) -> list:
    """Pairs of panels whose material overlaps: ``[(id, id)]`` (base = 0). Panels meeting
    through their own bend are not compared; bends themselves are not checked."""
    if part.get("kind") != "folded":
        return []
    pans, _ = panels(part)
    t = float(part["t"])
    prisms = {pid: _prism(pan, t) for pid, pan in pans.items()}
    parent = {f["id"]: f["parent"] for f in part["flanges"]}
    out = []
    ids = sorted(pans)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if parent.get(b) == a or parent.get(a) == b:
                continue
            if prisms[a] is None or prisms[b] is None:
                continue
            if _overlap(prisms[a], prisms[b]):
                out.append((a, b))
    return out


def checks(part) -> list:
    """Problems against the sheet-metal rules: ``[(code, fid or None, value)]``."""
    out = []
    if float(part["r"]) < rules.min_radius(part) - 1e-12:
        out.append(("radius_min", None, rules.min_radius(part)))
    for f in part["flanges"]:
        special = f.get("kind") in ("hem", "jog")
        if not special and float(f["length"]) < rules.min_flange(part) - 1e-12:
            out.append(("flange_min", f["id"], rules.min_flange(part)))
        if not special:
            _a, why = rules.clamp_angle(float(f["angle"]))
            if why:
                out.append((why[0], f["id"], why[1]))
    for a, b in collisions(part):
        out.append(("collision", None, (a, b)))
    for code, val in FT.hole_checks(part):
        out.append((code, None, val))
    if part.get("corners") or part.get("notches") or any(f.get("line") is not None for f in part["flanges"]):
        for code, val in CU.checks(part):
            out.append((code, None, val))
    return out


def siblings(part, fid):
    """The flanges hanging on the same panel as flange ``fid`` (itself included), in the
    order of their parent's edges."""
    par = flange_by_id(part, fid)["parent"]
    return sorted(children(part, par), key=lambda f: f["edge"])


def fold_all(part, pid, edge, angle, length, corner="miter"):
    """Shift + fold: on the base, every free edge; on a flange's far edge, the far edge of
    every flange beside it (all the walls' tops at once). Returns the new part.

    Lips folded inward over the box meet in its corners: ``corner="miter"`` cuts each one
    along the corner's bisector (45° in a square corner), ``"butt"`` shortens every other
    one at both ends so they butt instead of crossing."""
    if pid == 0:
        p = part
        for e in free_edges(part, 0):
            p, _f = add_flange_auto(p, 0, e, angle, length)
        return p
    if edge in (1, 3):                                  # a flange's side: just that one
        return add_flange_auto(part, pid, edge, angle, length)[0]
    sib = [f for f in siblings(part, pid) if 2 in free_edges(part, f["id"])]
    pans, _b = panels(part)
    me = pans[pid]
    side = 1.0 if angle >= 0 else -1.0
    # the same way round as the one picked: towards the same side of the box
    par = pans[flange_by_id(part, pid)["parent"]]
    cen = np.mean([par.world(q) for q in par.poly], axis=0)
    inward = float((me.N * side) @ (cen - me.O)) > 0
    t = float(part["t"])
    p = part
    walls_on = {f["edge"] for f in sib}
    base_mitre = corner == "miter" and flange_by_id(part, pid)["parent"] == 0
    poly = np.asarray(part["base"]["poly"], float); nb = len(poly)

    def half_cot(v):                              # cot(α/2) at base vertex v (α inside angle)
        a = poly[v - 1] - poly[v]; b = poly[(v + 1) % nb] - poly[v]
        ca = float(a @ b) / (np.linalg.norm(a) * np.linalg.norm(b))
        al = math.acos(max(-1.0, min(1.0, ca)))
        return 1.0 / math.tan(al / 2) if al > 1e-6 else 0.0

    for k, f in enumerate(sib):
        pan = pans[f["id"]]
        s = 1.0 if float(pan.N @ (cen - pan.O)) > 0 else -1.0
        s = s if inward else -s
        p, nf = add_flange_auto(p, f["id"], 2, s * abs(angle), length)
        if not inward or len(sib) < 2:
            continue
        g = flange_by_id(p, nf)
        if base_mitre:
            i = f["edge"]
            gap = t / 2
            # the lip's X = 0 end stands over base vertex i + 1, its far end over vertex i
            ta = float(length) * half_cot((i + 1) % nb) if ((i + 1) % nb) in walls_on else 0.0
            tb = float(length) * half_cot(i) if ((i - 1) % nb) in walls_on else 0.0
            g["taper"] = [ta, tb]
            if ta:
                g["ib"] = gap
            if tb:
                g["ia"] = gap
        elif k % 2 == 1:
            cut = float(g.get("r", p["r"])) + t / 2 + float(length) + t
            g["ia"] = cut; g["ib"] = cut
    return p


def _centre(part):
    pans, _b = panels(part)
    return np.mean([pans[0].world(q) for q in pans[0].poly], axis=0), pans


def auto_corners(part, corner="miter"):
    """Lips on the tops of two walls that meet over a corner of the base, both folded
    inward, would cross: mitre them along the corner's bisector (``"miter"``) or shorten
    one so they butt (``"butt"``). Runs after every edit, so a lip added, lengthened or
    removed keeps its corners right. Lips with no neighbour lose the cut it gave them."""
    if part.get("kind") != "folded" or not part.get("flanges"):
        return part
    p = copy.deepcopy(part)
    try:
        cen, pans = _centre(p)
    except Exception:                                    # noqa: BLE001
        return part
    t = float(p["t"])
    poly = np.asarray(p["base"]["poly"], float); nb = len(poly)
    wall_on = {f["edge"]: f for f in children(p, 0)}
    lips = {}
    for e, w in wall_on.items():
        for f in children(p, w["id"]):
            if f["edge"] == 2 and f.get("kind") not in ("hem", "jog"):
                pan = pans[f["id"]]
                if float(pan.Y @ (cen - pan.O)) > 0:     # it heads inward, over the base
                    lips[e] = f

    def half_cot(v):
        a = poly[v - 1] - poly[v]; b = poly[(v + 1) % nb] - poly[v]
        ca = float(a @ b) / (np.linalg.norm(a) * np.linalg.norm(b))
        al = math.acos(max(-1.0, min(1.0, ca)))
        return 1.0 / math.tan(al / 2) if al > 1e-6 else 0.0

    touched = set()
    for e, f in lips.items():
        L = float(f["length"])
        nxt = lips.get((e + 1) % nb)                     # over vertex e + 1: the lip's X = 0 end
        prv = lips.get((e - 1) % nb)                     # over vertex e: its far end
        ta = tb = 0.0; ia = ib = 0.0
        if corner == "miter":
            if nxt is not None and nxt is not f:
                ta = L * half_cot((e + 1) % nb); ib = t / 2
            if prv is not None and prv is not f:
                tb = L * half_cot(e); ia = t / 2
        else:
            if prv is not None and prv is not f:         # this lip gives way at vertex e
                ia = float(prv.get("r", p["r"])) + t / 2 + float(prv["length"]) + t
        if ta or tb or ia or ib or f.get("auto_corner"):
            f["taper"] = [ta, tb]; f["ia"] = ia; f["ib"] = ib
            f["auto_corner"] = bool(ta or tb or ia or ib)
            touched.add(f["id"])
    for f in p["flanges"]:                               # lips no longer in a corner
        if f.get("auto_corner") and f["id"] not in touched:
            f["taper"] = [0.0, 0.0]; f["ia"] = 0.0; f["ib"] = 0.0; f["auto_corner"] = False
    return p


def fold_set(part, items, picked, angle, length, signs=None):
    """Fold several chosen edges at once: ``items`` = ``[(pid, edge)]``, the one dragged
    ``picked`` = ``(pid, edge, sign)``. Base edges fold the same way; flange edges fold to
    the same side of the box (inward or outward) as the one dragged, unless ``signs``
    gives each edge its own side."""
    cen, pans = _centre(part)
    pid0, e0, sign0 = picked
    inward0 = None
    if pid0 != 0:
        pan = pans[pid0]
        inward0 = float((pan.N * sign0) @ (cen - pan.O)) > 0
    p = part
    for k, (pid, e) in enumerate(items):
        if e not in free_edges(p, pid):
            continue
        if signs is not None:                     # each edge to the side its arrow showed
            s = 1.0 if signs[k] >= 0 else -1.0
        elif pid == 0 or inward0 is None:
            s = sign0
        else:
            pan = pans[pid]
            toward = 1.0 if float(pan.N @ (cen - pan.O)) > 0 else -1.0
            s = toward if inward0 else -toward
        p, _f = add_flange_auto(p, pid, e, s * abs(angle), length)
    return p

