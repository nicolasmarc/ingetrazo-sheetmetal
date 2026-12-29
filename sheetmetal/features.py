# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""Features added to a sheet part: holes and slots, welded gussets, pressed ribs,
tabs and slots between two parts, the bill of sheets.

Pure Python + numpy (no Qt).

Stored in the part dict (JSON-safe):

* ``holes``: ``[{"panel": pid, "c": [x, y], "d": Ø}]`` round holes, or
  ``{"panel": pid, "c": [x, y], "w": .., "h": .., "a": angle}`` rectangular slots,
  in the panel's own 2D frame (folded parts). Surface parts get their holes cut
  into their faces at once.
* ``ribs`` on a flange: ``[{"at": 0..1 along the bend, "w": width, "h": depth}]``.
* ``tabs``: ``[{"edge": i, "s": along the edge from vertex i, "w": .., "h": ..}]``
  on the base panel's edges.
* ``role``: ``"gusset"`` for a welded gusset plate; ``uid``: a part's own id, used by
  the tab-and-slot joints (``joints``: ``[{"with": uid, "edge": i}]``).
"""
from __future__ import annotations

import copy
import math
import uuid

import numpy as np

HOLE_SEGMENTS = 32


# --------------------------------------------------------------------------- polygons
def area2(P) -> float:
    P = np.asarray(P, float)
    x, y = P[:, 0], P[:, 1]
    return float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)) / 2.0


def inside(p, P) -> bool:
    """Point in polygon (even-odd)."""
    x, y = p; c = False; n = len(P)
    for i in range(n):
        x0, y0 = P[i]; x1, y1 = P[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            if x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                c = not c
    return c


def dist_to_border(p, P) -> float:
    p = np.asarray(p, float); best = 1e18; n = len(P)
    for i in range(n):
        a = np.asarray(P[i], float); b = np.asarray(P[(i + 1) % n], float)
        d = b - a; L = float(d @ d)
        s = 0.0 if L < 1e-30 else min(1.0, max(0.0, float((p - a) @ d) / L))
        best = min(best, float(np.linalg.norm(a + s * d - p)))
    return best


def hole_outline(h, segments=HOLE_SEGMENTS):
    """A hole's outline in its panel frame, clockwise (a hole in a CCW outer loop)."""
    c = np.asarray(h["c"], float)
    if "d" in h:
        r = float(h["d"]) / 2.0
        a = np.linspace(0, 2 * math.pi, segments, endpoint=False)
        P = np.c_[c[0] + r * np.cos(a), c[1] + r * np.sin(a)]
    else:
        w, hh = float(h["w"]) / 2.0, float(h["h"]) / 2.0
        ca, sa = math.cos(h.get("a", 0.0)), math.sin(h.get("a", 0.0))
        R = np.array([[ca, -sa], [sa, ca]])
        P = np.array([[-w, -hh], [w, -hh], [w, hh], [-w, hh]]) @ R.T + c
    return P[::-1]


def hole_radius(h) -> float:
    """How far a hole reaches from its centre."""
    if "d" in h:
        return float(h["d"]) / 2.0
    return math.hypot(float(h["w"]), float(h["h"])) / 2.0


def _seg_cross(a, b, c, d) -> bool:
    """Proper crossing of segments ab and cd (touching ends do not count)."""
    def o(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    d1, d2, d3, d4 = o(c, d, a), o(c, d, b), o(a, b, c), o(a, b, d)
    return (d1 * d2 < -1e-24) and (d3 * d4 < -1e-24)


def _on_seg(q, a, b, eps=1e-12) -> bool:
    d = b - a; L = float(d @ d)
    if L < 1e-30:
        return False
    s = float((q - a) @ d) / L
    if s <= 0 or s >= 1:
        return False
    return float(np.linalg.norm(a + s * d - q)) < eps * max(1.0, math.sqrt(L)) + 1e-12


def triangulate(outer, holes=()):
    """Triangles of a polygon with holes: ``(points (N, 2), [(i, j, k)])``, counter-clockwise.

    ``outer`` counter-clockwise; each hole any way round. Holes are joined to the outer
    loop by bridges, then ears are clipped. Every outer point is kept (the panel's
    points are shared with its bends)."""
    outer = [np.asarray(p, float) for p in outer]
    if area2(outer) < 0:
        outer = outer[::-1]
    pts = list(outer)
    ring = list(range(len(outer)))
    hs = []
    for H in holes:
        H = [np.asarray(p, float) for p in H]
        if area2(H) > 0:
            H = H[::-1]
        base = len(pts); pts += H
        hs.append(list(range(base, base + len(H))))
    hs.sort(key=lambda h: -max(pts[i][0] for i in h))
    PA0 = np.asarray(pts, float)
    for h in hs:
        m = max(range(len(h)), key=lambda k: pts[h[k]][0])
        Mi = h[m]; M = PA0[Mi]
        edges = [(ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring))]
        for h2 in hs:
            if h2 is not h:
                edges += [(h2[i], h2[(i + 1) % len(h2)]) for i in range(len(h2))]
        edges += [(h[i], h[(i + 1) % len(h)]) for i in range(len(h))]
        E = np.asarray(edges)
        E0, E1 = PA0[E[:, 0]], PA0[E[:, 1]]
        cand = sorted(range(len(ring)), key=lambda pos: float(np.linalg.norm(PA0[ring[pos]] - M)))
        best = None
        for pos in cand:
            vi = ring[pos]; P = PA0[vi]
            if np.allclose(P, M):
                continue
            keep = (E[:, 0] != vi) & (E[:, 1] != vi) & (E[:, 0] != Mi) & (E[:, 1] != Mi)
            c0, c1 = E0[keep], E1[keep]

            def orient(p, q, r):
                return (q[..., 0] - p[..., 0]) * (r[..., 1] - p[..., 1]) - (q[..., 1] - p[..., 1]) * (r[..., 0] - p[..., 0])
            d1 = orient(c0, c1, M); d2 = orient(c0, c1, P)
            d3 = orient(M, P, c0); d4 = orient(M, P, c1)
            if np.any((d1 * d2 < -1e-24) & (d3 * d4 < -1e-24)):
                continue
            # no other point on the bridge
            d = P - M; L = float(d @ d)
            others = np.ones(len(PA0), bool); others[[vi, Mi]] = False
            others &= np.any(np.abs(PA0 - P) > 1e-12, axis=1) & np.any(np.abs(PA0 - M) > 1e-12, axis=1)
            Q = PA0[others]
            sq = (Q - M) @ d / L
            near = np.linalg.norm(M + np.outer(sq, d) - Q, axis=1)
            if np.any((sq > 0) & (sq < 1) & (near < 1e-12 * max(1.0, math.sqrt(L)) + 1e-12)):
                continue
            mid = (M + P) / 2
            if not inside(mid, outer) or any(inside(mid, [pts[i] for i in h2]) for h2 in hs):
                continue
            # a point met twice on the ring (where an earlier hole was joined): the bridge
            # must leave it inside that copy's corner, or the joined loop would cross itself
            Pp = PA0[ring[pos - 1]]; Pn = PA0[ring[(pos + 1) % len(ring)]]
            u = Pn - P; v = Pp - P; w = M - P
            cr = lambda a, b: a[0] * b[1] - a[1] * b[0]                    # noqa: E731
            if cr(u, v) >= 0:                                              # convex corner
                inside_wedge = cr(u, w) >= -1e-18 and cr(w, v) >= -1e-18
            else:                                                          # reflex corner
                inside_wedge = not (cr(v, w) > 1e-18 and cr(w, u) > 1e-18)
            if not inside_wedge:
                continue
            best = pos
            break
        if best is None:
            raise ValueError("hole cannot be joined to the outline")
        pos = best
        loop = h[m:] + h[:m] + [h[m]]
        ring = ring[:pos + 1] + loop + ring[pos:]
    tris = []
    V = list(ring)
    PA = np.asarray(pts, float)
    i = 0; fails = 0
    while len(V) > 3:
        n = len(V); i %= n
        a, b, c = V[i - 1], V[i], V[(i + 1) % n]
        A, B, C = PA[a], PA[b], PA[c]
        cr = (B[0] - A[0]) * (C[1] - A[1]) - (B[1] - A[1]) * (C[0] - A[0])
        ok = cr > 1e-18
        if ok:
            idx = np.asarray(V)
            Q = PA[idx]
            m = (idx != a) & (idx != b) & (idx != c)
            for P_ in (A, B, C):
                m &= np.any(np.abs(Q - P_) > 1e-12, axis=1)
            if m.any():
                Q = Q[m]
                d1 = (B[0] - A[0]) * (Q[:, 1] - A[1]) - (B[1] - A[1]) * (Q[:, 0] - A[0])
                d2 = (C[0] - B[0]) * (Q[:, 1] - B[1]) - (C[1] - B[1]) * (Q[:, 0] - B[0])
                d3 = (A[0] - C[0]) * (Q[:, 1] - C[1]) - (A[1] - C[1]) * (Q[:, 0] - C[0])
                ok = not bool(np.any((d1 >= -1e-18) & (d2 >= -1e-18) & (d3 >= -1e-18)))
        if ok:
            tris.append((a, b, c)); del V[i]; fails = 0
            i = max(i - 1, 0)
            continue
        i += 1; fails += 1
        if fails > len(V):                             # only flat corners left
            n = len(V)
            k = min(range(n), key=lambda k: abs(
                (PA[V[k]][0] - PA[V[k - 1]][0]) * (PA[V[(k + 1) % n]][1] - PA[V[k - 1]][1])
                - (PA[V[k]][1] - PA[V[k - 1]][1]) * (PA[V[(k + 1) % n]][0] - PA[V[k - 1]][0])))
            tris.append((V[k - 1], V[k], V[(k + 1) % n])); del V[k]; fails = 0
    if len(V) == 3:
        tris.append(tuple(V))
    tris = [t for t in tris if abs(area2([pts[t[0]], pts[t[1]], pts[t[2]]])) > 1e-20]
    return np.asarray(pts), tris


# --------------------------------------------------------------------------- holes
def new_uid() -> str:
    return uuid.uuid4().hex[:12]


def holes_of(part, pid):
    """The holes cut inside panel ``pid`` (notches, open on an edge, are part of the outline)."""
    return [h for h in part.get("holes", []) if int(h.get("panel", 0)) == pid and not h.get("notch")]


def row_of_holes(centre, axis, d, count=1, pitch=0.0):
    """``count`` round holes Ø ``d`` on a line through ``centre`` along ``axis`` (2D)."""
    c = np.asarray(centre, float); ax = np.asarray(axis, float)
    ax = ax / max(np.linalg.norm(ax), 1e-18)
    out = []
    for i in range(int(count)):
        s = (i - (count - 1) / 2.0) * float(pitch)
        out.append((c + s * ax).tolist())
    return [{"c": q, "d": float(d)} for q in out]


def add_holes(part, pid, holes) -> dict:
    p = copy.deepcopy(part)
    p.setdefault("holes", [])
    for h in holes:
        h = dict(h); h["panel"] = int(pid); p["holes"].append(h)
    return p


def _fits(H, poly) -> bool:
    """A hole outline wholly inside a panel outline."""
    return all(inside(q, poly) and dist_to_border(q, poly) > 1e-9 for q in H)


def _overlap2(H, K) -> bool:
    if any(inside(q, K) for q in H) or any(inside(q, H) for q in K):
        return True
    n, m = len(H), len(K)
    return any(_seg_cross(H[i], H[(i + 1) % n], K[j], K[(j + 1) % m]) for i in range(n) for j in range(m))


def holes_fit(part, pid, new):
    """Why the holes ``new`` cannot go on panel ``pid`` ("hole_edge", "hole_overlap"), or None."""
    from . import model as M
    pans, _b = M.panels(part)
    pan = pans.get(pid)
    if pan is None:
        return "hole_edge"
    old = [hole_outline(h, 16) for h in holes_of(part, pid)]
    placed = []
    for h in new:
        H = hole_outline(h, 16)
        if not _fits(H, pan.poly):
            return "hole_edge"
        if any(_overlap2(H, K) for K in old + placed):
            return "hole_overlap"
        placed.append(H)
    return None


def hole_checks(part):
    """Holes outside their panel, crossing its border, overlapping, too near a bend:
    ``[(code, value)]``."""
    from . import model as M
    if part.get("kind") != "folded" or not part.get("holes"):
        return []
    pans, bends = M.panels(part)
    t = float(part["t"]); r = float(part["r"])
    out = []
    outl = [hole_outline(h, 16) for h in part["holes"]]
    for k, h in enumerate(part["holes"]):
        if h.get("notch"):
            continue
        pan = pans.get(int(h.get("panel", 0)))
        if pan is None:
            out.append(("hole_lost", None)); continue
        H = outl[k]
        if not _fits(H, pan.poly):
            out.append(("hole_edge", None)); continue
        if any(j != k and int(o.get("panel", 0)) == pan.id and not o.get("notch") and _overlap2(H, outl[j])
               for j, o in enumerate(part["holes"])):
            out.append(("hole_overlap", None)); continue
        lines = []
        if pan.flange is not None:
            lines.append((pan.attach[0], pan.attach[1]))
        for f in M.children(part, pan.id):
            bd = bends[f["id"]]; lines.append((bd["a1"], bd["b1"]))
        need = r + 2 * t
        for a, b in lines:
            if np.linalg.norm(b - a) < 1e-12:
                continue
            if min(dist_to_border(q, [a, b]) for q in H) < need - 1e-9:
                out.append(("hole_bend", need)); break
    return out


# --------------------------------------------------------------------------- picking
def ray_panel(part, O, D):
    """Where a ray first meets a folded part's panels: ``(distance, pid, (x, y))`` or None."""
    from . import model as M
    O = np.asarray(O, float); D = np.asarray(D, float)
    pans, _ = M.panels(part)
    t = float(part["t"])
    best = None
    for pid, pan in pans.items():
        den = float(D @ pan.N)
        if abs(den) < 1e-12:
            continue
        for side in (t / 2, -t / 2, 0.0):
            s = float((pan.O + side * pan.N - O) @ pan.N) / den
            if s <= 0:
                continue
            q = O + s * D - pan.O
            uv = (float(q @ pan.X), float(q @ pan.Y))
            if inside(uv, pan.poly) and (best is None or s < best[0]):
                best = (s, pid, uv)
                break
    return best


def ray_surface(part, O, D):
    """Where a ray meets a surface part: ``(distance, triangle index, point 3D)`` or None."""
    P = np.asarray(part["points"], float)
    return ray_tris([(P[i], P[j], P[k]) for i, j, k in part["tris"]], O, D)


def ray_tris(tris, O, D):
    """Where a ray first meets triangles ``[(a, b, c)]``: ``(distance, index, point)`` or None."""
    O = np.asarray(O, float); D = np.asarray(D, float)
    best = None
    for ti, (a, b, c) in enumerate(tris):
        a, b, c = np.asarray(a, float), np.asarray(b, float), np.asarray(c, float)
        e1, e2 = b - a, c - a
        h = np.cross(D, e2); det = float(e1 @ h)
        if abs(det) < 1e-18:
            continue
        f = 1.0 / det; s = O - a
        u = f * float(s @ h)
        if u < -1e-9 or u > 1 + 1e-9:
            continue
        q = np.cross(s, e1); v = f * float(D @ q)
        if v < -1e-9 or u + v > 1 + 1e-9:
            continue
        dist = f * float(e2 @ q)
        if dist > 0 and (best is None or dist < best[0]):
            best = (dist, ti, O + dist * D)
    return best


# --------------------------------------------------------------------------- holes in a surface
def _plane_region(P, tris, start, tol=1e-6):
    """Triangles coplanar with ``start`` and joined to it by edges."""
    def nrm(t):
        a, b, c = P[t[0]], P[t[1]], P[t[2]]
        n = np.cross(b - a, c - a); return n / max(np.linalg.norm(n), 1e-30)
    n0 = nrm(tris[start]); p0 = P[tris[start][0]]
    edge_tris = {}
    for ti, t in enumerate(tris):
        for k in range(3):
            e = (min(t[k], t[(k + 1) % 3]), max(t[k], t[(k + 1) % 3]))
            edge_tris.setdefault(e, []).append(ti)
    size = float(np.ptp(P, axis=0).max()) or 1.0
    seen = {start}; todo = [start]
    while todo:
        ti = todo.pop(); t = tris[ti]
        for k in range(3):
            e = (min(t[k], t[(k + 1) % 3]), max(t[k], t[(k + 1) % 3]))
            for tj in edge_tris[e]:
                if tj in seen:
                    continue
                n = nrm(tris[tj])
                if abs(abs(float(n @ n0)) - 1.0) < 1e-9 and \
                        all(abs(float((P[v] - p0) @ n0)) < tol * size for v in tris[tj]):
                    seen.add(tj); todo.append(tj)
    return sorted(seen), n0


def cut_surface_holes(part, ti, holes2d_at):
    """Cut holes in the flat face of a surface part that holds triangle ``ti``.

    ``holes2d_at(origin, X, Y, border)`` returns hole outlines (lists of 2D points) in the
    plane frame given (``border``: the face's outline in that frame). Returns the new part, or raises ValueError (hole across the face's border)."""
    p = copy.deepcopy(part)
    P = np.asarray(p["points"], float); tris = [tuple(t) for t in p["tris"]]
    region, n0 = _plane_region(P, tris, ti)
    a = P[tris[region[0]][0]]
    X = P[tris[region[0]][1]] - a; X = X / np.linalg.norm(X)
    Y = np.cross(n0, X)
    # the region's border loops (edges used once), in vertex indices
    count = {}
    for r in region:
        t = tris[r]
        for k in range(3):
            u_, v_ = t[k], t[(k + 1) % 3]
            count.setdefault((min(u_, v_), max(u_, v_)), []).append((u_, v_))
    nxt = {}
    for uses in count.values():
        if len(uses) == 1:
            nxt[uses[0][0]] = uses[0][1]
    loops = []; left = set(nxt)
    while left:
        s = left.pop(); lp = [s]; q = nxt[s]
        while q != s:
            lp.append(q); left.discard(q); q = nxt[q]
        loops.append(lp)
    uv = lambda i: np.array([float((P[i] - a) @ X), float((P[i] - a) @ Y)])  # noqa: E731
    areas = [area2([uv(i) for i in lp]) for lp in loops]
    o = int(np.argmax(np.abs(areas)))
    outer = loops[o]; inner = [lp for k, lp in enumerate(loops) if k != o]
    O2 = [uv(i) for i in outer]
    flip = areas[o] < 0
    new_holes = holes2d_at(a, X, Y, O2)
    for H in new_holes:
        for q in H:
            if not inside(q, O2) or dist_to_border(q, O2) < 1e-6:
                raise ValueError("hole_edge")
    holes = [[uv(i) for i in lp] for lp in inner] + [list(H) for H in new_holes]
    pts2, t2 = triangulate(O2[::-1] if flip else O2, holes)
    # map the triangulation's points back to vertex indices (old ones kept, new ones added)
    order = (outer[::-1] if flip else outer) + [i for lp in inner for i in lp]
    idx = list(order)
    for H in new_holes:
        for q in H:
            idx.append(len(P)); P = np.vstack([P, a + q[0] * X + q[1] * Y])
    # triangulate() reorders hole points: match by position
    lookup = {}
    for k, i in enumerate(idx):
        lookup[tuple(np.round(np.array([float((P[i] - a) @ X), float((P[i] - a) @ Y)]) / 1e-9).astype(np.int64))] = i
    def vid(q):
        return lookup[tuple(np.round(np.asarray(q) / 1e-9).astype(np.int64))]
    want = 1.0 if float(np.cross(X, Y) @ n0) > 0 else -1.0
    keep_sign = np.cross(P[tris[region[0]][1]] - P[tris[region[0]][0]],
                         P[tris[region[0]][2]] - P[tris[region[0]][0]]) @ n0
    new_t = []
    for t in t2:
        tri = [vid(pts2[k]) for k in t]
        if keep_sign * want < 0:
            tri = tri[::-1]
        new_t.append(tuple(tri))
    rest = [t for k, t in enumerate(tris) if k not in set(region)]
    p["points"] = P.tolist(); p["tris"] = [list(t) for t in rest + new_t]
    return p


# --------------------------------------------------------------------------- welded gusset
def gusset_profile(part, fid, leg_a, leg_b, clear=None):
    """The gusset's outline in the bend's cross-section: 2D points ``(x along the parent's
    outward direction, y along the side the flange folds to)``, origin on the bend start
    (mid-surface). The corner is cut so the plate clears the inner radius."""
    from . import model as M
    f = M.flange_by_id(part, fid)
    t = float(part["t"]); r = float(part["r"]); phi = abs(float(f["angle"]))
    if phi < math.radians(20) or phi > math.radians(160):
        raise ValueError("gusset_angle")
    Rm = r + t / 2.0
    C = np.array([0.0, Rm])
    na = np.array([0.0, -1.0]); nb = np.array([math.sin(phi), -math.cos(phi)])
    bis = (na + nb) / np.linalg.norm(na + nb)
    P = C + bis * (r / math.cos(phi / 2.0))          # the inner skins' sharp corner
    da = np.array([-1.0, 0.0])                         # back over the parent
    db = np.array([math.cos(phi), math.sin(phi)])      # up the flange
    c = r * math.tan(phi / 2.0) + t if clear is None else float(clear)
    c = min(c, 0.45 * min(leg_a, leg_b))
    # leg along the parent runs back from the bend; along the flange up from it
    return [P + c * da, P + leg_a * da, P + leg_b * db, P + c * db]


def gussets(part, fid, count=1, legs=None, t=None, name_part=None, at=None):
    """Welded gusset plates in the corner of flange ``fid``'s bend: a list of plate parts
    (``kind`` folded, no flange, ``role`` gusset), evenly spread along the bend, or at the
    distances ``at`` from the bend's start."""
    from . import model as M
    from . import rules
    pans, bends = M.panels(part)
    bd = bends[fid]; par = pans[bd["parent"]]; f = M.flange_by_id(part, fid)
    tg = float(t if t is not None else part["t"])
    L = float(f["length"])
    if legs is None:
        legs = (0.7 * L, 0.7 * L)
    prof = gusset_profile(part, fid, legs[0], legs[1])
    A = par.world(bd["a1"]); B = par.world(bd["b1"])
    e = (B - A); span = float(np.linalg.norm(e)); e = e / span
    d3, n3, s = bd["d3"], bd["n3"], bd["s"]
    out = []
    count = max(1, int(count))
    margin = min(span / 2, max(tg, 0.0))
    zs = list(at) if at is not None else bend_spread(span, count, margin)
    for z in zs:
        O = A + e * z
        u = d3; v = s * n3
        poly = [(float(q[0]), float(q[1])) for q in prof]
        g = M.new_plate(O, u, v, poly, t=tg, material=part.get("material", "steel"),
                        r=part["r"], k=part.get("k"))
        for key in ("k_mode", "k_table"):
            if key in part:
                g[key] = part[key]
        g["role"] = "gusset"
        g["uid"] = new_uid()
        out.append(g)
    _ = rules
    return out


# --------------------------------------------------------------------------- pressed rib
def bend_spread(span, count, margin=0.0):
    """Where ``count`` features sit along a bend ``span`` long when spread evenly."""
    count = max(1, int(count))
    if count == 1:
        return [span / 2]
    return [margin + (i + 0.5) / count * (span - 2 * margin) for i in range(count)]


def bend_span(part, fid):
    """The bend line of flange ``fid`` on its parent: ``(start, end)`` in 3D."""
    from . import model as M
    pans, bends = M.panels(part)
    bd = bends[fid]; par = pans[bd["parent"]]
    return par.world(bd["a1"]), par.world(bd["b1"])


def add_ribs(part, fid, count=1, w=None, h=None, at=None) -> dict:
    """Pressed ribs across flange ``fid``'s bend (stiffening darts), evenly spread or at
    the distances ``at`` from the bend's start."""
    from . import model as M
    p = copy.deepcopy(part)
    f = M.flange_by_id(p, fid)
    t = float(p["t"]); r = float(p["r"])
    w = float(w if w is not None else max(6 * t, 0.008))
    h = float(h if h is not None else r + 3 * t)
    if at is None:
        f["ribs"] = [{"at": (i + 0.5) / count, "w": w, "h": h} for i in range(int(count))]
    else:
        A, B = bend_span(part, fid); span = float(np.linalg.norm(B - A))
        f["ribs"] = [{"at": float(z) / span, "w": w, "h": h} for z in at]
    return p


def rib_solids(part):
    """The ribs as small closed solids inside their bends: ``(verts (V, 3), faces)``.

    A pressed rib pushes the bend's material into its corner: shown as a wedge that fills
    the corner over the rib's width (its section is a triangle on the inner skin)."""
    from . import model as M
    pans, bends = M.panels(part)
    V = []; F = []
    t = float(part["t"]); r = float(part["r"])
    for f in part.get("flanges", []):
        if not f.get("ribs") or f["id"] not in bends:
            continue
        bd = bends[f["id"]]; par = pans[bd["parent"]]
        phi = bd["phi"]; s = bd["s"]
        A = par.world(bd["a1"]); B = par.world(bd["b1"])
        e = B - A; span = float(np.linalg.norm(e)); e = e / span
        Rm = r + t / 2.0
        C = np.array([0.0, Rm])
        ta = np.array([0.0, t / 2.0])                                   # inner arc start
        tb = C + r * np.array([math.sin(phi), -math.cos(phi)])          # inner arc end
        da = np.array([-1.0, 0.0]); db = np.array([math.cos(phi), math.sin(phi)])
        for rb in f["ribs"]:
            hh = float(rb["h"]); ww = float(rb["w"])
            sec = [ta + da * (hh - r * math.tan(phi / 2)), tb + db * (hh - r * math.tan(phi / 2)),
                   C + (r * 0.98) * np.array([math.sin(phi / 2), -math.cos(phi / 2)])]
            # section 2D → 3D: x along d3, y along s·n3; the corner wedge side is the middle
            z0 = float(rb["at"]) * span - ww / 2; z1 = z0 + ww
            base = len(V)
            for z in (z0, z1):
                for q in sec:
                    V.append(A + e * z + bd["d3"] * q[0] + s * bd["n3"] * q[1])
            F += [[base, base + 1, base + 2], [base + 3, base + 5, base + 4],
                  [base, base + 3, base + 4, base + 1], [base + 1, base + 4, base + 5, base + 2],
                  [base + 2, base + 5, base + 3, base]]
    if not V:
        return np.zeros((0, 3)), []
    V = np.asarray(V, float)
    # outward faces: flip each wedge whose volume comes out negative
    out = []
    for w0 in range(0, len(F), 5):
        fs = F[w0:w0 + 5]
        vol = 0.0
        for fc in fs:
            for k in range(1, len(fc) - 1):
                vol += float(np.dot(V[fc[0]], np.cross(V[fc[k]], V[fc[k + 1]])))
        out += [fc[::-1] for fc in fs] if vol < 0 else fs
    return V, out


def rib_marks(part):
    """Each rib in the flat pattern: ``(a, b)`` a short line across its bend zone."""
    from . import model as M
    pans, bends = M.panels(part)
    out = []
    for f in part.get("flanges", []):
        if not f.get("ribs") or f["id"] not in bends:
            continue
        bd = bends[f["id"]]; par = pans[bd["parent"]]
        A = par.flat(bd["a1"]); B = par.flat(bd["b1"])
        off = bd["df"] * bd["ba"]
        for rb in f["ribs"]:
            c = A + (B - A) * float(rb["at"])
            out.append((c - off * 0.5, c + off * 1.5))
    return out


# --------------------------------------------------------------------------- tabs and slots
def contacts(part_a, part_b):
    """Base edges of ``part_a`` standing on a panel of ``part_b``: ``[(edge, pid, ua, ub, length)]``
    (``ua``, ``ub``: the edge's ends in that panel's frame)."""
    from . import model as M
    pa, _ = M.panels(part_a); pb, _ = M.panels(part_b)
    ta, tb = float(part_a["t"]), float(part_b["t"])
    base = pa[0]
    out = []
    for i in range(len(base.poly)):
        if any(f["edge"] == i for f in M.children(part_a, 0)):
            continue
        a2, b2 = base.edge(i)
        A = base.world(a2); B = base.world(b2)
        best = None
        for pid, pan in pb.items():
            if abs(float(base.N @ pan.N)) > 0.2:                  # must stand across it
                continue
            da = float((A - pan.O) @ pan.N); db = float((B - pan.O) @ pan.N)
            if abs(da - db) > 1e-4 or abs(abs(da) - tb / 2) > max(ta, tb) * 0.6 + 1e-5:
                continue
            ua = np.array([(A - pan.O) @ pan.X, (A - pan.O) @ pan.Y])
            ub = np.array([(B - pan.O) @ pan.X, (B - pan.O) @ pan.Y])
            if not (inside(ua, pan.poly) or dist_to_border(ua, pan.poly) < 1e-6) or \
                    not (inside(ub, pan.poly) or dist_to_border(ub, pan.poly) < 1e-6):
                continue
            best = (i, pid, ua, ub, float(np.linalg.norm(B - A)))
            break
        if best is not None:
            out.append(best)
    return out


def tab_joint(part_a, part_b, count=2, w=None, gap=0.0002):
    """Tabs on the base edges of ``part_a`` that sit on a panel of ``part_b``, and the slots
    for them in ``part_b``. Returns ``(new_a, new_b, info)``; raises ValueError."""
    if part_a.get("kind") != "folded" or part_b.get("kind") != "folded":
        raise ValueError("tabs_kind")
    found = contacts(part_a, part_b)
    if not found:
        raise ValueError("no_contact")
    ta, tb = float(part_a["t"]), float(part_b["t"])
    na = copy.deepcopy(part_a); nb = copy.deepcopy(part_b)
    na.setdefault("uid", new_uid()); nb.setdefault("uid", new_uid())
    edges = {c[0] for c in found}
    na["tabs"] = [t_ for t_ in na.get("tabs", []) if t_["edge"] not in edges]
    nb["holes"] = [h for h in nb.get("holes", []) if h.get("joint") != na["uid"]]
    na["joints"] = [j for j in na.get("joints", []) if j.get("edge") not in edges]
    total = 0
    for i, pid, ua, ub, ln in found:
        ww = float(w if w is not None else max(min(ln / (2 * count + 1), 0.04), 3 * ta))
        n = max(1, min(int(count), int(ln // (2 * ww)) or 1))
        d = (ub - ua) / max(np.linalg.norm(ub - ua), 1e-18)
        ang = math.atan2(d[1], d[0])
        from . import model as M
        pans_b, _bb = M.panels(nb)
        for k in range(n):
            s = (k + 1) * ln / (n + 1)
            na["tabs"].append({"edge": i, "s": s, "w": ww, "h": tb})
            c = ua + d * s
            slot = {"panel": pid, "c": c.tolist(), "w": ww + 2 * gap, "h": ta + 2 * gap,
                    "a": ang, "joint": na["uid"]}
            if not _fits(hole_outline(slot, 4), pans_b[pid].poly):
                if pid != 0 or notch_cut(nb, slot) is None:
                    raise ValueError("slot_edge")
                slot["notch"] = True                     # open on the partner's edge
            nb["holes"].append(slot)
        na["joints"].append({"with": nb["uid"], "edge": i, "panel": pid})
        total += n
    return na, nb, {"count": total, "edges": len(found)}


def tab_points(part, pan, i, a, b):
    """Extra outline points for the tabs on edge ``i`` (from ``a`` to ``b``) of the base."""
    if pan.id != 0:
        return []
    tabs = sorted([t for t in part.get("tabs", []) if t["edge"] == i], key=lambda t: t["s"])
    if not tabs:
        return []
    e = (b - a) / np.linalg.norm(b - a); o = np.array([e[1], -e[0]])
    out = []
    for t in tabs:
        s0 = float(t["s"]) - float(t["w"]) / 2; s1 = s0 + float(t["w"])
        h = float(t["h"])
        out += [a + e * s0, a + e * s0 + o * h, a + e * s1 + o * h, a + e * s1]
    return out


def joint_ok(part, other) -> bool:
    """Does a tab joint still fit: each tabbed edge still sits on the partner's panel?"""
    from . import model as M
    if other is None:
        return False
    pa, _ = M.panels(part); pb, _ = M.panels(other)
    tb = float(other["t"]); ta = float(part["t"])
    for j in part.get("joints", []):
        if j["with"] != other.get("uid"):
            continue
        pan = pb.get(j["panel"])
        if pan is None:
            return False
        a2, b2 = pa[0].edge(j["edge"])
        for q in (pa[0].world(a2), pa[0].world(b2)):
            dd = float((q - pan.O) @ pan.N)
            if abs(abs(dd) - tb / 2) > max(ta, tb) * 0.6 + 1e-5:
                return False
    return True


# --------------------------------------------------------------------------- bill of sheets
def bom_rows(items, report):
    """Rows of the bill of sheets: ``items`` = ``[(name, part)]``, ``report(part)`` gives the
    flat size, area and mass. Same parts (same kind, material, thickness and flat size)
    are counted together."""
    rows = {}
    for name, part in items:
        rp = report(part)
        key = (part.get("kind"), part.get("material"), round(float(part["t"]), 6),
               round(rp["size"][0], 5), round(rp["size"][1], 5), round(rp["area"], 7),
               len(part.get("holes", [])), len(part.get("tabs", [])), part.get("role", ""))
        if key in rows:
            rows[key]["qty"] += 1
            if name not in rows[key]["names"]:
                rows[key]["names"].append(name)
        else:
            rows[key] = {"names": [name], "qty": 1, "kind": part.get("kind"),
                         "role": part.get("role", ""), "material": part.get("material", "steel"),
                         "t": float(part["t"]), "size": rp["size"], "area": rp["area"],
                         "mass": rp["mass"], "bends": rp.get("bends", 0),
                         "holes": len(part.get("holes", []))}
    return list(rows.values())


def longest_edge_dir(P):
    """Direction (2D unit) of a polygon's longest edge: the way a row of holes runs."""
    P = np.asarray(P, float); best = (0.0, np.array([1.0, 0.0]))
    for i in range(len(P)):
        d = P[(i + 1) % len(P)] - P[i]; ln = float(np.linalg.norm(d))
        if ln > best[0]:
            best = (ln, d / ln)
    return best[1]


# --------------------------------------------------------------------------- convex pieces
def clip_half(P, a, b, keep_left=True):
    """The part of convex polygon ``P`` left (or right) of the line a→b."""
    out = []
    n = len(P)
    def side(q):
        v = (b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0])
        return v if keep_left else -v
    for i in range(n):
        p, q = P[i], P[(i + 1) % n]
        sp, sq = side(p), side(q)
        if sp >= 0:
            out.append(p)
        if (sp >= 0) != (sq >= 0) and abs(sp - sq) > 1e-30:
            s_ = sp / (sp - sq)
            out.append(np.asarray(p, float) + s_ * (np.asarray(q, float) - np.asarray(p, float)))
    return out


def convex_minus(A, H, eps=1e-16):
    """Convex polygon ``A`` minus convex polygon ``H`` (both counter-clockwise), as
    disjoint convex pieces."""
    H = [np.asarray(q, float) for q in H]
    if area2(H) < 0:
        H = H[::-1]
    pieces = []; rest = [np.asarray(q, float) for q in A]
    for i in range(len(H)):
        a, b = H[i], H[(i + 1) % len(H)]
        out = clip_half(rest, a, b, keep_left=False)
        if len(out) >= 3 and abs(area2(out)) > eps:
            pieces.append(out)
        rest = clip_half(rest, a, b, keep_left=True)
        if len(rest) < 3 or abs(area2(rest)) <= eps:
            return pieces
    return pieces                                       # what is left lies inside H


def _bbox_apart(P, Q) -> bool:
    P = np.asarray(P); Q = np.asarray(Q)
    return bool(np.any(P.max(0) < Q.min(0)) or np.any(Q.max(0) < P.min(0)))


def cut_pieces(tris2, holes):
    """Flat triangles ``[(tri id, [3 points])]`` less the hole outlines: conforming convex
    pieces ``(points (N, 2), [(tri id, [vertex ids])])``, counter-clockwise, no T-junction."""
    pieces = []
    for tid, T in tris2:
        T = [np.asarray(q, float) for q in T]
        if area2(T) < 0:
            T = T[::-1]
        cur = [T]
        for H in holes:
            nxt = []
            for P in cur:
                nxt += [P] if _bbox_apart(P, H) else convex_minus(P, H)
            cur = nxt
        pieces += [(tid, P) for P in cur]
    pts = []; key = {}
    def vid(q):
        k = (int(round(q[0] / 1e-10)), int(round(q[1] / 1e-10)))
        if k not in key:
            key[k] = len(pts); pts.append(np.asarray(q, float))
        return key[k]
    loops = []
    for tid, P in pieces:
        lp = []
        for q in P:
            i = vid(q)
            if not lp or lp[-1] != i:
                lp.append(i)
        if len(lp) > 1 and lp[0] == lp[-1]:
            lp.pop()
        if len(lp) >= 3:
            loops.append((tid, lp))
    X = np.asarray(pts)
    out = []
    for tid, lp in loops:                                 # mend T-junctions
        new = []
        for k in range(len(lp)):
            a, b = lp[k], lp[(k + 1) % len(lp)]
            new.append(a)
            A_, B_ = X[a], X[b]
            d = B_ - A_; L = float(d @ d)
            if L < 1e-24:
                continue
            lo = np.minimum(A_, B_) - 1e-9; hi = np.maximum(A_, B_) + 1e-9
            cand = np.where(np.all((X >= lo) & (X <= hi), axis=1))[0]
            on = []
            for c in cand:
                if c in (a, b):
                    continue
                s_ = float((X[c] - A_) @ d) / L
                if 1e-9 < s_ < 1 - 1e-9 and np.linalg.norm(A_ + s_ * d - X[c]) < 1e-9:
                    on.append((s_, int(c)))
            new += [c for _s, c in sorted(on)]
        out.append((tid, new))
    return X, out


_PANEL_CACHE = {}


def panel_with_holes(loop, holes):
    key = (tuple(np.round(np.asarray(loop, float).ravel() / 1e-11).astype(np.int64)),
           tuple(tuple(np.round(np.asarray(H, float).ravel() / 1e-11).astype(np.int64)) for H in holes))
    hit = _PANEL_CACHE.get(key)
    if hit is None:
        hit = _panel_with_holes(loop, holes)
        if len(_PANEL_CACHE) > 256:
            _PANEL_CACHE.clear()
        _PANEL_CACHE[key] = hit
    return list(hit[0]), [list(x) for x in hit[1]]


def _panel_with_holes(loop, holes):
    """A panel outline less its holes, as triangles: ``(points, [loops])``; every outline
    point stays a corner (shared with the bends)."""
    try:
        pts, tris = triangulate(loop, holes)
    except ValueError:                       # holes that cannot be cut (the checks say why)
        return list(loop), [list(range(len(loop)))]
    return list(pts), [list(t) for t in tris]


# --------------------------------------------------------------------------- notches, hinges
def notch_cut(part, h):
    """Where a slot crossing the base outline cuts it: ``(edge, [points])`` — the edge's two
    crossings and the slot's corners inside, in the edge's order — or None."""
    from . import model as M
    pans, _b = M.panels(part)
    poly = [np.asarray(q, float) for q in pans[0].poly]
    R = [np.asarray(q, float) for q in hole_outline(h, 4)][::-1]     # counter-clockwise
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        e = b - a; L = float(np.linalg.norm(e)); e = e / L
        cross = []
        for k in range(4):
            p, q = R[k], R[(k + 1) % 4]
            d = q - p
            den = d[0] * e[1] - d[1] * e[0]
            if abs(den) < 1e-15:
                continue
            w = a - p
            tt = (w[0] * e[1] - w[1] * e[0]) / den             # along the slot's side
            ss = (w[0] * d[1] - w[1] * d[0]) / den             # along the edge
            if 0 < tt < 1 and 1e-9 < ss < L - 1e-9:
                cross.append((ss, k, p + tt * d))
        if len(cross) != 2:
            continue
        inner = [k for k in range(4) if inside(R[k], poly) and dist_to_border(R[k], poly) > 1e-12]
        if len(inner) != 2:
            return None
        cross.sort()
        (s1, k1, x1), (s2, k2, x2) = cross
        # walk the slot from the first crossing round its inside corners to the second
        path = []; k = (k1 + 1) % 4
        while k != (k2 + 1) % 4:
            path.append(R[k]); k = (k + 1) % 4
        if any(not (inside(q, poly)) for q in path):            # walked the wrong way round
            path = []; k = k1
            while k != k2:
                path.append(R[k]); k = (k - 1) % 4
        return i, [x1] + path + [x2]
    return None


def hinge_knuckles(part, i):
    """The knuckles on base edge ``i``: ``[(s0, s1, hinge)]``."""
    out = []
    for hg in part.get("hinges", []):
        if hg["edge"] == i:
            out += [(float(a), float(b), hg) for a, b in hg["own"]]
    return out


def curl_length(part, hg):
    from . import rules
    k = rules.k_factor(dict(part, r=float(hg["ri"])))
    return float(hg["wrap"]) * (float(hg["ri"]) + k * float(part["t"]))


def edge_points(part, pan, i, a, b, flat=True):
    """Every extra point on base edge ``i`` (from ``a`` to ``b``): tabs, notches, hinge
    knuckles (their whole developed length when ``flat``, the straight run in 3D) and the
    hinge's reliefs, in order along the edge."""
    e = (b - a) / np.linalg.norm(b - a); o = np.array([e[1], -e[0]])
    groups = []
    if pan.id == 0:
        tp = tab_points(part, pan, i, a, b)
        for k in range(0, len(tp), 4):
            groups.append(tp[k:k + 4])
        for h in part.get("holes", []):
            if h.get("notch") and int(h.get("panel", 0)) == 0:
                cut = notch_cut(part, h)
                if cut is not None and cut[0] == i:
                    groups.append(cut[1])
    for hg in part.get("hinges", []):
        if hg["edge"] != i or int(hg.get("panel", 0)) != pan.id:
            continue
        run = float(hg["run"])
        ln = run + (curl_length(part, hg) if flat else 0.0)
        for s0, s1 in hg["own"]:
            if ln > 1e-9:
                groups.append([a + e * s0, a + e * s0 + o * ln, a + e * s1 + o * ln, a + e * s1])
        dep = float(hg["relief"])
        if dep > 1e-9:
            for s0, s1 in hg["other"]:
                groups.append([a + e * s0, a + e * s0 - o * dep, a + e * s1 - o * dep, a + e * s1])
    from . import cuts as CU
    for nt in CU.notches_of(part, pan.id, i):
        groups.append(CU.notch_points(nt, a, b))
    groups = [g for g in groups if g]
    groups.sort(key=lambda g: float((np.asarray(g[0]) - a) @ e))
    out = []
    for q in (np.asarray(q, float) for g in groups for q in g):
        if (out and np.linalg.norm(q - out[-1]) < 1e-10) or np.linalg.norm(q - a) < 1e-10 \
                or np.linalg.norm(q - b) < 1e-10:
            continue
        out.append(q)
    return out


def hinge_leaf(part, pid, edge, width=0.05, gap=None):
    """A plate to hinge on edge ``edge`` of panel ``pid``: in the panel's plane, beyond the
    edge, as long as the edge and ``width`` wide, ``gap`` away (default one thickness)."""
    from . import model as M
    pans, _b = M.panels(part)
    pan = pans[pid]
    a2, b2 = pan.edge(edge)
    A, B = pan.world(a2), pan.world(b2)
    L = float(np.linalg.norm(B - A)); e = (B - A) / L
    o = np.cross(e, pan.N)                                 # outward, in the panel's plane
    g = float(part["t"]) if gap is None else float(gap)
    leaf = M.new_plate((A + o * g).tolist(), e.tolist(), o.tolist(),
                       [(0.0, 0.0), (L, 0.0), (L, float(width)), (0.0, float(width))],
                       t=float(part["t"]), material=part.get("material", "steel"), r=part["r"],
                       k=part.get("k"))
    for key in ("k_mode", "k_table"):
        if key in part:
            leaf[key] = part[key]
    return leaf


def hinge_plan(part_a, part_b, d=0.003, k=0.01, gap=0.0005, clear=0.0002, side=1.0, wrap=1.5 * math.pi,
               pid_a=None, edge_a=None):
    """A hinge between two plates lying edge to edge in one plane: knuckles rolled round a
    pin of Ø ``d``, ``k`` long, ``gap`` between them, alternately from each plate.

    Returns ``(new_a, new_b, info)`` with ``info["tubes"]`` (each knuckle's axis ends and
    radii, for previews); raises ValueError("hinge_none")."""
    from . import model as M
    if part_a.get("kind") != "folded" or part_b.get("kind") != "folded":
        raise ValueError("hinge_kind")
    pa, _ = M.panels(part_a); pb, _ = M.panels(part_b)
    pid_a = 0 if pid_a is None else int(pid_a)
    A0, B0 = pa[pid_a], pb[0]
    t = float(part_a["t"])
    ri = d / 2.0; rm = ri + t / 2.0
    need = math.sqrt(max((ri + t + clear) ** 2 - ri ** 2, 0.0))   # the other's knuckle clears here
    best = None
    if abs(abs(float(A0.N @ B0.N)) - 1.0) > 1e-6 or abs(float((B0.O - A0.O) @ A0.N)) > 1e-4:
        raise ValueError("hinge_none")
    for i in ([edge_a] if edge_a is not None else M.free_edges(part_a, pid_a)):
        a2, b2 = A0.edge(i)
        Aa, Ab = A0.world(a2), A0.world(b2)
        e = (Ab - Aa) / np.linalg.norm(Ab - Aa); oa = np.cross(e, A0.N)
        for j in M.free_edges(part_b, 0):
            c2, d2 = B0.edge(j)
            Ba, Bb = B0.world(c2), B0.world(d2)
            eb = (Bb - Ba) / np.linalg.norm(Bb - Ba); ob = np.cross(eb, B0.N)
            if abs(float(e @ eb)) < 0.9999 or float(oa @ ob) > -0.9999:
                continue
            g0 = float((Ba - Aa) @ oa)
            if g0 < -1e-6 or g0 > 4 * (ri + t) + 0.01 or abs(float((Bb - Aa) @ oa) - g0) > 1e-5:
                continue
            sa = sorted([0.0, float((Ab - Aa) @ e)]); sb = sorted([float((Ba - Aa) @ e), float((Bb - Aa) @ e)])
            lo, hi = max(sa[0], sb[0]), min(sa[1], sb[1])
            if hi - lo < 2 * k:
                continue
            if best is None or hi - lo > best[0]:
                best = (hi - lo, i, j, lo, hi, g0, Aa, e, oa, Ba, Bb, eb)
    if best is None:
        raise ValueError("hinge_none")
    L, i, j, lo, hi, g0, Aa, e, oa, Ba, Bb, eb = best
    n = int((L + gap) // (k + gap))
    if n % 2 == 0:
        n -= 1
    if n < 3:
        raise ValueError("hinge_short")
    total = n * k + (n - 1) * gap
    start = lo + (L - total) / 2
    segs = [(start + m * (k + gap), start + m * (k + gap) + k) for m in range(n)]
    run = g0 / 2.0
    relief = max(0.0, need - run)
    # edge parameters on each plate (A measures from its edge start, B from its own)
    def on_b(s):                                   # A's edge parameter → B's
        q = Aa + e * s
        return float((q - Ba) @ eb)
    a_own = [sg for m, sg in enumerate(segs) if m % 2 == 0]
    b_own = [sg for m, sg in enumerate(segs) if m % 2 == 1]
    widen = lambda sg: (sg[0] - gap, sg[1] + gap)                        # noqa: E731
    na = copy.deepcopy(part_a); nb = copy.deepcopy(part_b)
    na.setdefault("uid", new_uid()); nb.setdefault("uid", new_uid())
    common = {"ri": ri, "run": run, "relief": relief, "wrap": wrap, "side": float(side), "d": d}
    na["hinges"] = [h for h in na.get("hinges", [])
                    if (h["edge"], int(h.get("panel", 0))) != (i, pid_a)] + [dict(
        common, edge=i, panel=pid_a, own=[list(sg) for sg in a_own], other=[list(widen(sg)) for sg in b_own], partner=nb["uid"])]
    tob = lambda sg: sorted([on_b(sg[0]), on_b(sg[1])])                  # noqa: E731
    flip = 1.0 if float(A0.N @ B0.N) > 0 else -1.0
    nb["hinges"] = [h for h in nb.get("hinges", []) if h["edge"] != j] + [dict(
        common, side=float(side) * flip, edge=j, own=[tob(sg) for sg in b_own], other=[tob(widen(sg)) for sg in a_own], partner=na["uid"])]
    return na, nb, {"count": n, "length": L, "relief": relief}


def hinge_solids(part):
    """The knuckles rolled round their pin, as closed solids: ``(verts, faces)``."""
    from . import model as M
    if not part.get("hinges"):
        return np.zeros((0, 3)), []
    pans, _b = M.panels(part)
    t = float(part["t"])
    V = []; F = []
    for hg in part["hinges"]:
        P0 = pans.get(int(hg.get("panel", 0)))
        if P0 is None:
            continue
        a2, b2 = P0.edge(hg["edge"])
        A = P0.world(a2); B = P0.world(b2)
        e = (B - A) / np.linalg.norm(B - A); o = np.cross(e, P0.N); n = P0.N * float(hg["side"])
        ri = float(hg["ri"]); rm = ri + t / 2.0; run = float(hg["run"]); wrap = float(hg["wrap"])
        axis = A + o * run + n * rm
        steps = max(8, int(wrap / (math.pi / 12)))
        th = np.linspace(0.0, wrap, steps + 1)
        for s0, s1 in hg["own"]:
            base = len(V)
            for z in (s0, s1):
                for tt in th:
                    dirv = -n * math.cos(tt) + o * math.sin(tt)
                    for r in (rm - t / 2, rm + t / 2):
                        V.append(axis + e * z + dirv * r)
            m = len(th)
            idx = lambda zi, k, ri_: base + zi * 2 * m + 2 * k + ri_                     # noqa: E731
            fs = []
            for k in range(m - 1):
                fs.append([idx(0, k, 0), idx(0, k + 1, 0), idx(1, k + 1, 0), idx(1, k, 0)])   # inner
                fs.append([idx(0, k, 1), idx(1, k, 1), idx(1, k + 1, 1), idx(0, k + 1, 1)])   # outer
                fs.append([idx(0, k, 0), idx(0, k, 1), idx(0, k + 1, 1), idx(0, k + 1, 0)])   # side z0
                fs.append([idx(1, k, 0), idx(1, k + 1, 0), idx(1, k + 1, 1), idx(1, k, 1)])   # side z1
            fs.append([idx(0, 0, 0), idx(1, 0, 0), idx(1, 0, 1), idx(0, 0, 1)])
            fs.append([idx(0, m - 1, 0), idx(0, m - 1, 1), idx(1, m - 1, 1), idx(1, m - 1, 0)])
            VV = np.asarray(V)
            vol = 0.0
            for fc in fs:
                for q in range(1, len(fc) - 1):
                    vol += float(np.dot(VV[fc[0]], np.cross(VV[fc[q]], VV[fc[q + 1]])))
            F += [fc[::-1] for fc in fs] if vol < 0 else fs
    return np.asarray(V, float), F


def hinge_tubes(part):
    """Each knuckle for a preview: ``(axis start, axis end, outer radius)``."""
    from . import model as M
    out = []
    if not part.get("hinges"):
        return out
    pans, _b = M.panels(part); t = float(part["t"])
    for hg in part["hinges"]:
        P0 = pans.get(int(hg.get("panel", 0)))
        if P0 is None:
            continue
        a2, b2 = P0.edge(hg["edge"])
        A = P0.world(a2); B = P0.world(b2)
        e = (B - A) / np.linalg.norm(B - A); o = np.cross(e, P0.N); n = P0.N * float(hg["side"])
        rm = float(hg["ri"]) + t / 2
        axis = A + o * float(hg["run"]) + n * rm
        for s0, s1 in hg["own"]:
            out.append((axis + e * s0, axis + e * s1, float(hg["ri"]) + t, e, n, o))
    return out


# --------------------------------------------------------------------------- hem, jog
def nearest_free_edge(part, pid, uv):
    """The free edge of panel ``pid`` nearest the point ``uv`` (its frame), or None."""
    from . import model as M
    pans, _b = M.panels(part)
    pan = pans[pid]
    best = None
    for i in M.free_edges(part, pid):
        a, b = pan.edge(i)
        d = dist_to_border(uv, [a, b])
        if best is None or d < best[0]:
            best = (d, i)
    return None if best is None else best[1]


HEM_KINDS = ("flat", "open", "teardrop")


def add_hem(part, pid, edge, kind="flat", length=None, gap=None, side=1.0):
    """A hem on a free edge: the edge folded back flat on the sheet (``flat``), with a gap
    (``open``), or round into a teardrop. Returns ``(part, fid)``."""
    from . import model as M
    t = float(part["t"])
    L = float(length if length is not None else max(4 * t, 0.006))
    if kind == "flat":
        r = 0.1 * t
        ang = math.pi
    elif kind == "open":
        r = max(float(gap if gap is not None else t) / 2.0, 0.1 * t)
        ang = math.pi
    else:
        r = max(float(gap if gap is not None else 2 * t) / 2.0, 0.25 * t)
        if 2 * r >= L:
            raise ValueError("hem_short")
        ang = math.pi + math.asin(2 * r / L)          # leans back until it touches the sheet
    p, fid = M.add_flange_auto(part, pid, edge, float(side) * ang, L)
    f = M.flange_by_id(p, fid)
    f["kind"] = "hem"; f["hem"] = kind; f["r"] = r
    return p, fid


def add_jog(part, pid, edge, offset, length, angle=math.pi / 2, side=1.0):
    """A jog: two bends close together, the edge carried ``offset`` (between mid-surfaces)
    to one side then on, parallel, for ``length``. Returns ``(part, fid of the last flat)``."""
    from . import model as M
    t = float(part["t"]); r = float(part["r"]); Rm = r + t / 2.0
    th = float(angle)
    rise = 2 * Rm * (1 - math.cos(th))
    mid = (float(offset) - rise) / math.sin(th)
    if mid < 0.1 * t:
        raise ValueError("jog_small")
    p, f1 = M.add_flange_auto(part, pid, edge, float(side) * th, mid)
    M.flange_by_id(p, f1)["kind"] = "jog"
    p, f2 = M.add_flange(p, f1, 2, -float(side) * th, float(length))
    return p, f2


def min_jog(part, angle=math.pi / 2):
    t = float(part["t"]); Rm = float(part["r"]) + t / 2.0
    return 2 * Rm * (1 - math.cos(angle)) + 0.1 * t * math.sin(angle)


# --------------------------------------------------------------------------- louvres, embosses
FORM_KINDS = ("louvre", "emboss_round", "emboss_rect")


def form_outline(fm, segments=24):
    """The tool's footprint on the sheet (counter-clockwise, panel frame)."""
    c = np.asarray(fm["c"], float)
    ca, sa = math.cos(fm.get("a", 0.0)), math.sin(fm.get("a", 0.0))
    R = np.array([[ca, -sa], [sa, ca]])
    if fm["kind"] == "emboss_round":
        r = float(fm["w"]) / 2
        a = np.linspace(0, 2 * math.pi, segments, endpoint=False)
        return np.c_[c[0] + r * np.cos(a), c[1] + r * np.sin(a)]
    w, l = float(fm["w"]) / 2, float(fm["l"]) / 2
    return np.array([[-w, -l], [w, -l], [w, l], [-w, l]]) @ R.T + c


def forms_fit(part, pid, new):
    """Why louvres or embosses cannot go there, or None."""
    from . import model as M
    pans, bends = M.panels(part)
    pan = pans.get(pid)
    if pan is None:
        return "hole_edge"
    t = float(part["t"])
    others = [hole_outline(h, 16) for h in holes_of(part, pid)] + \
        [form_outline(f) for f in part.get("forms", []) if int(f["panel"]) == pid]
    placed = []
    for fm in new:
        H = form_outline(fm)
        if not _fits(H, pan.poly) or min(dist_to_border(q, pan.poly) for q in H) < 2 * t:
            return "form_edge"
        if any(_overlap2(H, K) for K in others + placed):
            return "form_overlap"
        placed.append(H)
    return None


def form_solids(part):
    """The louvres and embosses raised on their faces (shown on the model)."""
    from . import model as M
    if not part.get("forms"):
        return np.zeros((0, 3)), []
    pans, _b = M.panels(part)
    t = float(part["t"])
    V = []; F = []

    def add(vs, fs):
        base = len(V); VV = np.asarray(vs)
        vol = 0.0
        for fc in fs:
            for q in range(1, len(fc) - 1):
                vol += float(np.dot(VV[fc[0]], np.cross(VV[fc[q]], VV[fc[q + 1]])))
        V.extend(vs)
        F.extend([[base + i for i in (fc[::-1] if vol < 0 else fc)] for fc in fs])

    for fm in part["forms"]:
        pan = pans.get(int(fm["panel"]))
        if pan is None:
            continue
        side = float(fm.get("side", 1.0))
        lift = pan.N * side
        skin = lambda q: pan.world(q) + lift * (t / 2) * 0.98          # noqa: E731
        h = float(fm["h"])
        if fm["kind"] == "louvre":
            B = [skin(q) for q in form_outline(fm)]          # rear edge: corners 0, 1 (along -l)
            T2 = B[2] + lift * h; T3 = B[3] + lift * h
            vs = B + [T2, T3]
            fs = [[0, 3, 2, 1], [2, 3, 5, 4], [0, 1, 4, 5], [1, 2, 4], [0, 5, 3]]
            add(vs, fs)
            continue
        bot = form_outline(fm)
        c = np.asarray(fm["c"], float)
        shrink = [c + (q - c) * max(0.2, 1 - h / max(np.linalg.norm(q - c), 1e-9)) for q in bot]
        n = len(bot)
        vs = [skin(q) for q in bot] + [skin(q) + lift * h for q in shrink]
        fs = [list(range(n))[::-1], list(range(n, 2 * n))]
        fs += [[k, (k + 1) % n, n + (k + 1) % n, n + k] for k in range(n)]
        add(vs, fs)
    return np.asarray(V, float), F


def form_label(fm, fmt):
    if fm["kind"] == "louvre":
        return f"LOUVRE {fmt(fm['w'])}x{fmt(fm['l'])} H{fmt(fm['h'])}"
    if fm["kind"] == "emboss_round":
        return f"EMBOSS %%c{fmt(fm['w'])} H{fmt(fm['h'])}"
    return f"EMBOSS {fmt(fm['w'])}x{fmt(fm['l'])} H{fmt(fm['h'])}"

