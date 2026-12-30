# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""Unfold a sheet drawn as a plain surface (faces from any tool) and make it a sheet part.

Pure Python + numpy (no Qt).

The faces are triangulated and laid flat one after the other across their shared
edges, from the largest face outwards (a breadth-first tree): each triangle keeps its
exact shape. Where the surface is not developable, the triangles that meet across an
edge NOT used by the tree no longer agree; that disagreement is the stretch reported.
Edges where the surface folds sharply are its bend lines.

The part dict (``ext["sheetmetal"]``):

    {"v": 1, "kind": "surface", "t": 0.002, "material": "steel", "k": 0.44,
     "r": 0.002, "flat": False, "points": [[x, y, z], ...], "tris": [[i, j, k], ...],
     "side": "neutral"}

``side`` says where the drawn surface lies in the thickness:

* ``"neutral"`` (old parts): the surface is the neutral fibre; its sharp edges get no
  bend correction.
* ``"mid"``: the surface is the middle of the sheet; ``"pos"``: one face of it, the metal
  on the side the normals point to (the arrow); ``"neg"``: the other face.

For the last three the drawn surface is moved to the middle of the sheet (the faces'
planes moved, sharp edges mitred), then laid flat; every sharp edge is a real bend of
the inner radius ``r``: the flat pattern gets its bend allowance less the two setbacks of
the middle skin, ``BA − 2 (r + t/2) tan(φ/2)``, across the bend line.
"""
from __future__ import annotations

import math
from collections import deque

import numpy as np

from . import rules

BEND_DEG = 20.0          # a fold sharper than this is a bend line; gentler: a rolled zone
SIDES = ("neutral", "mid", "pos", "neg")


def _newell(P):
    n = np.zeros(3)
    for i in range(len(P)):
        a, b = P[i], P[(i + 1) % len(P)]
        n += np.array([(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]),
                       (a[0] - b[0]) * (a[1] + b[1])])
    ln = np.linalg.norm(n)
    return n / ln if ln > 0 else n


def weld(polygons, tol=1e-7):
    """``(points (V, 3), triangles)`` from 3D planar faces, equal points welded.

    Each face is a list of points, or ``(outer, [holes])``: it is triangulated in its
    plane (concave outlines and holes kept), wound like its outer loop."""
    from . import features as FT
    pts = []; key = {}; tris = []

    def vid(p):
        k = tuple(np.round(np.asarray(p, float) / tol).astype(np.int64))
        if k not in key:
            key[k] = len(pts); pts.append(np.asarray(p, float))
        return key[k]

    for poly in polygons:
        if isinstance(poly, tuple):
            outer, holes = poly
        else:
            outer, holes = poly, []
        outer = [np.asarray(p, float) for p in outer]
        ids = [vid(p) for p in outer]
        keep = [k_ for k_ in range(len(ids)) if ids[k_] != ids[k_ - 1]]
        outer = [outer[k_] for k_ in keep]
        if len(outer) < 3:
            continue
        holes = [[np.asarray(p, float) for p in H] for H in (holes or []) if len(H) >= 3]
        if not holes and len(outer) == 3:
            tri = tuple(vid(p) for p in outer)
            if len(set(tri)) == 3:
                tris.append(tri)
            continue
        n = _newell(outer)
        X = outer[1] - outer[0]; X = X - n * (X @ n); X = X / max(np.linalg.norm(X), 1e-30)
        Y = np.cross(n, X)
        o = outer[0]
        flat = lambda P: [np.array([float((q - o) @ X), float((q - o) @ Y)]) for q in P]  # noqa: E731
        allp = outer + [q for H in holes for q in H]
        by2 = {}
        for q3, q2 in zip(allp, flat(allp)):
            by2[(int(round(q2[0] / 1e-10)), int(round(q2[1] / 1e-10)))] = q3
        try:
            P2, t2 = FT.triangulate(flat(outer), [flat(H) for H in holes])
        except ValueError:
            P2, t2 = FT.triangulate(flat(outer))
        for t_ in t2:
            tri = tuple(vid(by2[(int(round(P2[k][0] / 1e-10)), int(round(P2[k][1] / 1e-10)))]) for k in t_)
            if len(set(tri)) == 3:
                tris.append(tri)                        # CCW about n = the outer loop's way
    return np.array(pts), tris


def new_surface(polygons, t=0.002, material="steel", k=None) -> dict:
    P, tris = weld(polygons)
    mat = rules.material(material)
    return {"v": 1, "kind": "surface", "t": float(t), "material": material,
            "k": float(k) if k is not None else mat["k"], "r": mat["rmin"] * float(t),
            "flat": False, "points": P.tolist(), "tris": [list(x) for x in tris]}


def _edges(tris):
    by = {}
    for ti, (a, b, c) in enumerate(tris):
        for p, q in ((a, b), (b, c), (c, a)):
            by.setdefault((min(p, q), max(p, q)), []).append(ti)
    return by


def _normal(P, tri):
    a, b, c = (P[i] for i in tri)
    n = np.cross(b - a, c - a)
    ln = np.linalg.norm(n)
    return n / ln if ln > 0 else n


_FULL = {}


def full(part):
    """The whole surface: with a live mirror plane (``part["mirror"]``), the half kept
    and its mirror image welded along the plane; else the part itself."""
    pl = part.get("mirror")
    if not pl:
        return part
    P = np.asarray(part["points"], float)
    key = (P.tobytes(), str(part["tris"]), str(pl))
    hit = _FULL.get(key)
    if hit is None:
        n = np.asarray(pl["n"], float); o = np.asarray(pl["o"], float)
        R = P - 2.0 * np.outer((P - o) @ n, n)
        polys = [[P[i] for i in t] for t in part["tris"]] + [[R[i] for i in t[::-1]] for t in part["tris"]]
        size = float(np.ptp(P, axis=0).max()) or 1.0
        Q, tris = weld(polys, tol=max(1e-6 * size, 1e-9))
        hit = (Q.tolist(), [list(t) for t in tris])
        if len(_FULL) > 16:
            _FULL.clear()
        _FULL[key] = hit
    q = dict(part)
    q.pop("mirror", None)
    q["points"], q["tris"] = hit
    if part.get("rolls"):
        n = np.asarray(pl["n"], float); o = np.asarray(pl["o"], float)
        q["rolls"] = list(part["rolls"]) + [
            dict(r, lines=[[(np.asarray(a) - 2.0 * float((np.asarray(a) - o) @ n) * n).tolist(),
                            (np.asarray(b) - 2.0 * float((np.asarray(b) - o) @ n) * n).tolist()]
                           for a, b in r["lines"]]) for r in part["rolls"]]
    return q


def seam_keys(part):
    """The edges the flat pattern opens along (``part["seams"]``: 3D segments): every edge
    of the mesh lying on one of them."""
    segs = part.get("seams") or []
    if not segs:
        return set()
    P = np.asarray(part["points"], float)
    size = float(np.ptp(P, axis=0).max()) or 1.0
    tol = 1e-6 * size
    out = set()
    S = [(np.asarray(a, float), np.asarray(b, float)) for a, b in segs]

    def on(q):
        for a, b in S:
            d = b - a; L2 = float(d @ d)
            u = 0.0 if L2 < 1e-30 else min(1.0, max(0.0, float((q - a) @ d) / L2))
            if np.linalg.norm(q - (a + u * d)) < tol:
                return True
        return False
    hit = [on(q) for q in P]
    for key, ts in _edges([tuple(t) for t in part["tris"]]).items():
        if len(ts) == 2 and hit[key[0]] and hit[key[1]] and on((P[key[0]] + P[key[1]]) / 2):
            out.add(key)
    return out


def _on_segments(P, segs, tol):
    """For each point: the index of the first segment it lies on, or -1."""
    out = np.full(len(P), -1, int)
    for k, (a, b) in enumerate(segs):
        a = np.asarray(a, float); b = np.asarray(b, float); d = b - a; L2 = float(d @ d)
        if L2 < 1e-30:
            continue
        u = np.clip(((P - a) @ d) / L2, 0.0, 1.0)
        hit = np.linalg.norm(P - (a + np.outer(u, d)), axis=1) < tol
        out[(out < 0) & hit] = k
    return out


def roll_zones(part):
    """The rounded bends a folded sheet brought with it (``part["rolls"]``: per bend its
    ring lines in 3D, first the parent's tangent line, last the flange's; its angle and
    inner radius) found in the mesh: ``[{"inside": edge keys, "start": keys, "end": keys,
    "phi", "r", "delta"}]``. ``delta``: what the flat pattern gains across the bend so its
    length is the bend allowance, not the chords of the drawn arc."""
    rolls = part.get("rolls") or []
    if not rolls:
        return []
    P = np.asarray(part["points"], float)
    size = float(np.ptp(P, axis=0).max()) or 1.0
    tol = 1e-6 * size
    by = _edges([tuple(t) for t in part["tris"]])
    t = float(part["t"]); k = float(part.get("k", 0.44))
    out = []
    for r in rolls:
        lines = r["lines"]
        on = _on_segments(P, lines, tol)
        n = len(lines) - 1
        inside, start, end = set(), set(), set()
        for key, ts in by.items():
            i, j = key
            if on[i] < 0 or on[j] < 0:
                continue
            if abs(on[i] - on[j]) > 1:
                continue
            mid = (P[i] + P[j]) / 2
            inside.add(key)
            if on[i] == on[j] == 0 and _on_segments(mid[None], [lines[0]], tol)[0] == 0:
                start.add(key)
            if on[i] == on[j] == n and _on_segments(mid[None], [lines[n]], tol)[0] == 0 and len(ts) == 2:
                end.add(key)
        phi = float(r["phi"]); rr = float(r["r"])
        chords = sum(float(np.linalg.norm(np.asarray(lines[j + 1][0]) - np.asarray(lines[j][0]))) for j in range(n))
        ba = float(r["ba"]) if r.get("ba") is not None else rules.bend_allowance(phi, rr, t, k)
        delta = ba - chords
        out.append({"inside": inside, "start": start, "end": end, "phi": phi, "r": rr, "delta": delta,
                    "lines": lines})
    return out


def side_of(part):
    s = part.get("side", "neutral")
    return s if s in SIDES else "neutral"


def mitre_normals(P, tris):
    """Per vertex: the move that shifts every face plane round it by 1 along its normal
    (the faces' own normals, as oriented); at a sharp edge, the mitre."""
    P = np.asarray(P, float)
    lists = [[] for _ in range(len(P))]
    for t in tris:
        a, b, c = (P[i] for i in t)
        n = np.cross(b - a, c - a); ln = np.linalg.norm(n)
        if ln < 1e-18:
            continue
        n = n / ln
        for i in t:
            if all(float(n @ m) < 0.99999 for m in lists[i]):
                lists[i].append(n)
    X = np.zeros_like(P)
    for i, ns in enumerate(lists):
        if not ns:
            continue
        A = np.array(ns)
        x = np.linalg.pinv(A, rcond=1e-3) @ np.ones(len(ns))
        ln = float(np.linalg.norm(x))
        if ln > 3.0:
            x *= 3.0 / ln
        X[i] = x
    return X


def middle_points(part):
    """The surface moved to the middle of the sheet (as ``side`` says)."""
    part = full(part)
    P = np.asarray(part["points"], float)
    side = side_of(part)
    if side in ("neutral", "mid"):
        return P
    t = float(part["t"])
    s = t / 2 if side == "pos" else -t / 2
    return P + s * mitre_normals(P, orient(P, part["tris"]))


def bend_delta(part, angle):
    """What a sharp bend of ``angle`` adds across its line, laid flat from the middle skin."""
    if side_of(part) == "neutral":
        return 0.0
    t = float(part["t"]); r = float(part.get("r", t))
    phi = min(abs(float(angle)), math.radians(175.0))
    k = float(part.get("k", 0.44))
    return rules.bend_allowance(phi, r, t, k) - 2 * (r + t / 2) * math.tan(phi / 2)


def bend_shifts(part):
    """``{(i, j): delta}`` for every sharp bend of the part and across the end of every
    rounded one (none for ``neutral``)."""
    if side_of(part) == "neutral":
        return {}
    part = full(part)
    out = {(min(i, j), max(i, j)): bend_delta(part, a) for i, j, a in bends(part)}
    for z in roll_zones(part):
        for key in z["end"]:
            out[key] = z["delta"]
    return out


def unfold(P, tris, shifts=None, seams=None):
    """Lay the triangles flat: ``{"uv": (T, 3, 2) corner positions, "tree": set of edges,
    "mismatch": largest disagreement (m) across the edges not in the tree,
    "pieces": number of separate pieces, "lines": {edge: (a, b)} the bend lines}``.
    ``shifts``: ``{edge: delta}`` — across those edges the flat pattern grows by delta
    (shrinks if negative): what lies beyond moves away, the faces before reach out to it."""
    P = np.asarray(P, float)
    T = len(tris)
    by = _edges(tris)
    shifts = shifts or {}
    seams = seams or set()
    crossings = []
    uv = np.zeros((T, 3, 2)); done = np.zeros(T, bool)
    tree = set()
    area = [np.linalg.norm(np.cross(P[b] - P[a], P[c] - P[a])) for a, b, c in tris]
    pieces = 0
    for seed in sorted(range(T), key=lambda i: -area[i]):
        if done[seed]:
            continue
        pieces += 1
        a, b, c = (P[i] for i in tris[seed])
        ab = np.linalg.norm(b - a); ex = (b - a) / ab
        n = np.cross(b - a, c - a); ey = np.cross(n, ex); ey /= np.linalg.norm(ey)
        off = np.array([0.0, 0.0]) if pieces == 1 else np.array([0.0, 0.0])
        uv[seed] = [off, off + [ab, 0.0], off + [np.dot(c - a, ex), np.dot(c - a, ey)]]
        done[seed] = True
        dq = deque([seed])
        while dq:
            ti = dq.popleft()
            tv = tris[ti]
            for k_ in range(3):
                p, q = tv[k_], tv[(k_ + 1) % 3]
                key = (min(p, q), max(p, q))
                nb = [x for x in by[key] if x != ti]
                if len(by[key]) != 2 or done[nb[0]] or key in seams:
                    continue
                tj = nb[0]; uj = tris[tj]
                r = [x for x in uj if x not in (p, q)][0]
                Pp, Pq = uv[ti][k_], uv[ti][(k_ + 1) % 3]
                other = uv[ti][(k_ + 2) % 3]
                dp = np.linalg.norm(P[r] - P[p]); dq_ = np.linalg.norm(P[r] - P[q])
                d = np.linalg.norm(Pq - Pp)
                x = (dp ** 2 - dq_ ** 2 + d ** 2) / (2 * d)
                y = math.sqrt(max(dp ** 2 - x ** 2, 0.0))
                u = (Pq - Pp) / d; v = np.array([-u[1], u[0]])
                side = np.sign(np.dot(other - Pp, v)) or 1.0
                Pr = Pp + u * x - side * v * y             # across the edge from the parent
                dl = shifts.get(key, 0.0)
                if dl:
                    w = -side * v                          # toward the far side
                    crossings.append((key, ti, tj, dl, w))
                    pos = {p: Pp + dl * w, q: Pq + dl * w, r: Pr + dl * w}
                else:
                    pos = {p: Pp, q: Pq, r: Pr}
                uv[tj] = [pos[i] for i in uj]
                done[tj] = True; tree.add(key)
                dq.append(tj)
    lines = {}
    if crossings:
        # the faces before each bend reach out to the faces beyond: their corners on the
        # bend line move by delta (a face is the triangles joined by edges that are no bend)
        region = list(range(T))

        def find(i):
            while region[i] != i:
                region[i] = region[region[i]]; i = region[i]
            return i
        for key, ts in by.items():
            if len(ts) == 2 and key not in shifts:
                a_, b_ = find(ts[0]), find(ts[1])
                if a_ != b_:
                    region[a_] = b_
        groups = {}
        for i in range(T):
            groups.setdefault(find(i), []).append(i)
        between = {}                                       # (face, face) -> the bend's edges
        for key in shifts:
            ts = by.get(key, [])
            if len(ts) == 2:
                ra, rb = find(ts[0]), find(ts[1])
                between.setdefault((ra, rb), []).append(key)
                between.setdefault((rb, ra), []).append(key)
        moved = set()
        for _key, ti, tj, dl, w in crossings:
            A, B = find(ti), find(tj)
            if (A, B) in moved:                            # once per bend, however many edges crossed
                continue
            moved.add((A, B))
            keys = between.get((A, B), [])
            on = {v for k2 in keys for v in k2}
            for tk in groups[A]:
                for m in range(3):
                    if tris[tk][m] in on:
                        uv[tk][m] = uv[tk][m] + dl * w
            for k2 in keys:
                ta = [x for x in by[k2] if find(x) == A][0]
                i0, i1 = list(tris[ta]).index(k2[0]), list(tris[ta]).index(k2[1])
                lines[k2] = (uv[ta][i0] - dl * w / 2, uv[ta][i1] - dl * w / 2)
        # a corner where two bend lines meet (a box corner without relief): each face
        # around it moved by its own bends, so the corner point has split. Every face takes
        # the corner of the face lying on the most of those bends (the one between them).
        on_bends = {}
        for key in shifts:
            for v_ in key:
                on_bends.setdefault(v_, set()).add(key)
        for v_, ks in on_bends.items():
            if len(ks) < 2:
                continue
            best = None
            for tk in range(T):
                if v_ in tris[tk]:
                    reg = find(tk)
                    n_ = sum(1 for k2 in ks if any(find(x) == reg for x in by.get(k2, [])))
                    if best is None or n_ > best[0]:
                        best = (n_, uv[tk][list(tris[tk]).index(v_)].copy())
            for tk in range(T):
                if v_ in tris[tk]:
                    uv[tk][list(tris[tk]).index(v_)] = best[1]
    worst = 0.0
    for key, ts in by.items():
        if len(ts) != 2 or key in tree or key in seams:
            continue
        t0, t1 = ts
        for vi in key:
            a0 = uv[t0][list(tris[t0]).index(vi)]; a1 = uv[t1][list(tris[t1]).index(vi)]
            worst = max(worst, float(np.linalg.norm(a0 - a1)))
    return {"uv": uv, "tree": tree, "mismatch": worst, "pieces": pieces, "lines": lines}


def flat_mesh(part):
    """The flat pattern welded: ``(points (V, 2), triangles)`` (corners that the unfolding
    put at the same place share one point; a cut seam keeps two)."""
    part = full(part)
    P = middle_points(part); tris = [tuple(t) for t in part["tris"]]
    res = unfold(P, tris, bend_shifts(part), seam_keys(part))
    pts = []; copies = {}; out = []
    scale = max(float(np.ptp(P, axis=0).max()), 1e-9)
    # copies of one corner closer than this are one point: the unfolding of long thin
    # triangles (a face with many holes) drifts by a fraction of a micron, while a cut
    # seam opens by far more
    tol = max(scale * 1e-6, 20 * float(res["mismatch"]), 1e-9)
    for ti in range(len(tris)):
        ids = []
        for k_ in range(3):
            q = res["uv"][ti][k_]; vi = tris[ti][k_]
            hit = None
            for pid in copies.get(vi, []):
                if float(np.linalg.norm(pts[pid] - q)) <= tol:
                    hit = pid; break
            if hit is None:
                hit = len(pts); pts.append(np.array(q, float)); copies.setdefault(vi, []).append(hit)
            ids.append(hit)
        out.append(ids)
    pts = np.array(pts)
    # turn every triangle the same way (counter-clockwise)
    fixed = []
    for a, b, c in out:
        d1, d2 = pts[b] - pts[a], pts[c] - pts[a]
        fixed.append([a, b, c] if d1[0] * d2[1] - d1[1] * d2[0] > 0 else [a, c, b])
    return pts, fixed, res


def bends(part, bend_deg=BEND_DEG):
    """``[(i, j, angle)]``: edges between two faces folded by more than ``bend_deg``
    (the bend lines), angle in radians, signed (+: the surface folds towards its normal)."""
    part = full(part)
    P = np.asarray(part["points"], float); tris = [tuple(t) for t in orient(P, part["tris"])]
    seams = seam_keys(part)
    for z in roll_zones(part):
        seams = seams | z["inside"]                    # a rounded bend is no sharp edge
    out = []
    for (i, j), ts in _edges(tris).items():
        if len(ts) != 2 or (i, j) in seams:
            continue
        n0, n1 = _normal(P, tris[ts[0]]), _normal(P, tris[ts[1]])
        ang = math.acos(max(-1.0, min(1.0, float(np.dot(n0, n1)))))
        if math.degrees(ang) >= bend_deg:
            c1 = sum(P[x] for x in tris[ts[1]]) / 3
            s = 1.0 if np.dot(c1 - P[i], n0) > 0 else -1.0
            out.append((i, j, s * ang))
    return out


def orient(P, tris):
    """Turn the triangles of a connected surface all the same way (as their first one)."""
    tris = [list(t) for t in tris]
    by = _edges(tris)
    seen = [False] * len(tris)
    for s in range(len(tris)):
        if seen[s]:
            continue
        seen[s] = True; dq = deque([s])
        while dq:
            ti = dq.popleft(); t = tris[ti]
            for k_ in range(3):
                p, q = t[k_], t[(k_ + 1) % 3]
                for tj in by[(min(p, q), max(p, q))]:
                    if seen[tj]:
                        continue
                    u = tris[tj]
                    same = any((u[m], u[(m + 1) % 3]) == (p, q) for m in range(3))
                    if same:
                        tris[tj] = u[::-1]
                    seen[tj] = True; dq.append(tj)
    return tris


def orientable(tris):
    """False when the surface cannot be turned one way (a Möbius strip)."""
    tt = orient(None, tris)
    seen = {}
    for t in tt:
        for k_ in range(3):
            e = (t[k_], t[(k_ + 1) % 3])
            if e in seen:
                return False
            seen[e] = True
    return True


def flip(part):
    """The part with every face turned over (the arrow the other way)."""
    q = dict(part)
    q["tris"] = [list(t)[::-1] for t in part["tris"]]
    return q


def _normals(P, tris):
    N = np.zeros_like(P)
    for t in tris:
        a, b, c = (P[i] for i in t)
        N[list(t)] += np.cross(b - a, c - a)
    ln = np.linalg.norm(N, axis=1, keepdims=True); ln[ln < 1e-18] = 1
    return N / ln


def solid(part):
    from .loft import offset_scale
    from .model import thicken
    t = float(part["t"])
    part = full(part)
    if part.get("flat"):
        P, tris = flat_placed(part)
        N = np.tile([0.0, 0.0, 1.0], (len(P), 1))
        return thicken(P, N, tris, t)
    P = middle_points(part)
    tris = orient(P, part["tris"])
    if side_of(part) == "neutral":
        N = _normals(P, tris)
        return thicken(P, N, tris, t, offset_scale(P, N, tris))
    M = mitre_normals(P, tris)
    ln = np.linalg.norm(M, axis=1, keepdims=True); ln[ln < 1e-18] = 1
    return thicken(P, M / ln, tris, t, ln[:, 0])


def flat_placed(part):
    """The flat pattern lying on the lowest level of the surface, centred under it."""
    part = full(part)
    pts, tris, _res = flat_mesh(part)
    P = np.asarray(part["points"], float)
    lo, hi = pts.min(0), pts.max(0)
    centre = (P[:, :2].min(0) + P[:, :2].max(0)) / 2
    sh = centre - (lo + hi) / 2
    Q = np.c_[pts + sh, np.full(len(pts), P[:, 2].min())]
    return Q, tris


def report(part) -> dict:
    pts, tris, res = flat_mesh(part)
    area = 0.0
    for a, b, c in tris:
        d1, d2 = pts[b] - pts[a], pts[c] - pts[a]
        area += abs(d1[0] * d2[1] - d1[1] * d2[0]) / 2
    best = None
    for ang in np.linspace(0, math.pi, 361):
        R = np.array([[math.cos(ang), math.sin(ang)], [-math.sin(ang), math.cos(ang)]])
        q = pts @ R.T
        w, h = q.max(0) - q.min(0)
        if best is None or w * h < best[0] * best[1]:
            best = (w, h)
    overlap = _overlaps(pts, tris)
    t = float(part["t"])
    return {"size": (max(best), min(best)), "area": area,
            "mass": area * t * rules.material(part.get("material", "steel"))["density"],
            "mismatch": res["mismatch"], "pieces": res["pieces"], "overlaps": overlap,
            "bends": bends(part)}


def _overlaps(pts, tris) -> int:
    """How many pairs of flat triangles overlap (the pattern folds over itself)."""
    T = np.array([[pts[i] for i in t] for t in tris])
    lo = T.min(1); hi = T.max(1)
    n = 0

    def sep(A, B):
        for poly in (A, B):
            for k in range(3):
                e = poly[(k + 1) % 3] - poly[k]
                ax = np.array([-e[1], e[0]])
                pa = A @ ax; pb = B @ ax
                if pa.max() <= pb.min() + 1e-12 or pb.max() <= pa.min() + 1e-12:
                    return True
        return False

    for i in range(len(T)):
        cand = np.where((lo[i + 1:] < hi[i] - 1e-12).all(1) & (hi[i + 1:] > lo[i] + 1e-12).all(1))[0] + i + 1
        for j in cand:
            if len(set(tris[i]) & set(tris[j])) >= 2:
                continue
            if not sep(T[i], T[j]):
                n += 1
    return n
