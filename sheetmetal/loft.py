# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""Sheet loft: a developable sheet between two sections, and its flat pattern.

Pure Python + numpy (no Qt).

Both sections are convex closed outlines on parallel planes (the bottom at
the part's origin, the top ``height`` above, moved by ``offset``). Each straight
line of the sheet (a ruling) joins a point of the bottom to a point of the
top where the two outlines have PARALLEL tangents: the plane through the
ruling then touches the sheet all along it, so the sheet is developable — a
flat face between two parallel straight edges, a cone between a corner and an
arc, a cone between two arcs. Laying its triangles flat one after the other
gives the exact flat pattern (each ruling keeps its length).

The part is a JSON-safe dict saved in the group's ``ext["sheetmetal"]``:

    {"v": 1, "kind": "loft", "t": 0.002, "material": "steel", "k": 0.44, "flat": False,
     "origin": [x, y, z], "height": 0.32, "offset": [0.04, 0.025],
     "bottom": {"shape": "rect", "w": 0.4, "d": 0.4},
     "top": {"shape": "circle", "dia": 0.26},
     "segments": 48, "seam": 0}

Shapes: ``rect`` (w, d), ``circle`` (dia), ``ellipse`` (w, d), ``polygon``
(n sides, dia across the corners). ``seam``: the bottom edge (or, for a round
bottom, the quarter) whose middle the seam runs from.
"""
from __future__ import annotations

import math

import numpy as np

from . import rules

TWO_PI = 2.0 * math.pi


def new_loft(bottom, top, height, offset=(0.0, 0.0), origin=(0.0, 0.0, 0.0), t=0.002,
             material="steel", k=None, segments=48, seam=0) -> dict:
    mat = rules.material(material)
    return {"v": 1, "kind": "loft", "t": float(t), "material": material,
            "k": float(k) if k is not None else mat["k"],
            "r": mat["rmin"] * float(t), "flat": False,
            "origin": list(map(float, origin)), "height": float(height),
            "offset": list(map(float, offset)), "bottom": dict(bottom), "top": dict(top),
            "segments": int(segments), "seam": int(seam)}


def outline(sec: dict, segments: int = 48):
    """The section's points (N, 2), counter-clockwise, centred on 0."""
    shape = sec.get("shape", "rect")
    if shape == "rect":
        w, d = float(sec["w"]) / 2, float(sec["d"]) / 2
        return np.array([[w, -d], [w, d], [-w, d], [-w, -d]])
    if shape == "polygon":
        n = max(3, int(sec.get("n", 6))); R = float(sec["dia"]) / 2
        a0 = -math.pi / n
        return np.array([[R * math.cos(a0 + TWO_PI * i / n), R * math.sin(a0 + TWO_PI * i / n)]
                         for i in range(n)])
    n = max(8, int(segments))
    if shape == "ellipse":
        a, b = float(sec["w"]) / 2, float(sec["d"]) / 2
    else:
        a = b = float(sec["dia"]) / 2
    # start half a step off the axes so a rectangle's edge directions fall between samples
    return np.array([[a * math.cos(TWO_PI * (i + 0.5) / n), b * math.sin(TWO_PI * (i + 0.5) / n)]
                     for i in range(n)])


def is_convex(pts) -> bool:
    n = len(pts); sign = 0
    for i in range(n):
        a, b, c = pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
        cr = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(cr) < 1e-14:
            continue
        s = 1 if cr > 0 else -1
        if sign == 0:
            sign = s
        elif s != sign:
            return False
    return sign > 0


def _edge_angles(P):
    d = np.roll(P, -1, axis=0) - P
    return np.arctan2(d[:, 1], d[:, 0])


def top_frame(part):
    """Centre and axes (u, v, n) of the top section's plane: ``tilt`` = [about X, about Y]
    in degrees turns it about its own centre (0, 0: parallel to the bottom)."""
    O = np.asarray(part.get("origin", (0, 0, 0)), float)
    off = np.asarray(part.get("offset", (0, 0)), float)
    c = O + np.array([off[0], off[1], float(part["height"])])
    ax, ay = (math.radians(float(a)) for a in part.get("tilt", (0.0, 0.0)))
    Rx = np.array([[1, 0, 0], [0, math.cos(ax), -math.sin(ax)], [0, math.sin(ax), math.cos(ax)]])
    Ry = np.array([[math.cos(ay), 0, math.sin(ay)], [0, 1, 0], [-math.sin(ay), 0, math.cos(ay)]])
    R = Ry @ Rx
    return c, R[:, 0], R[:, 1], R[:, 2]


def _supports(P, n_own, Q, toward):
    """For each edge of the convex outline P (3D, CCW about ``n_own``): the point of Q on
    the plane that holds the edge and touches the whole sheet (the first point of Q met
    when a half-plane turns about the edge from outside, towards ``toward``)."""
    best = []
    m = len(P)
    for i in range(m):
        a, b = P[i], P[(i + 1) % m]
        e = (b - a) / np.linalg.norm(b - a)
        o = np.cross(e, n_own)                       # outward, in P's plane
        w = Q - a
        x = w @ o; y = w @ toward
        phi = np.arctan2(y, x)
        best.append(phi - phi.min())                  # 0 (to rounding) on the supporting plane
    return best


def _plane(P):
    """Centre, unit normal (Newell) and in-plane axes of a closed 3D outline."""
    P = np.asarray(P, float)
    n = np.zeros(3)
    for i in range(len(P)):
        n += np.cross(P[i], P[(i + 1) % len(P)])
    n /= max(np.linalg.norm(n), 1e-18)
    c = P.mean(0)
    u = P[0] - c; u -= n * np.dot(u, n); u /= max(np.linalg.norm(u), 1e-18)
    return c, n, u, np.cross(n, u)


def new_loft_between(bottom, top, t=0.002, material="steel", k=None, seam=0) -> dict:
    """A sheet loft between two outlines drawn in the model (world points, metres):
    the lower one (along their mean normal) is the bottom."""
    A = np.asarray(bottom, float); B = np.asarray(top, float)
    cA, nA, _u, _v = _plane(A); cB, nB, _u, _v = _plane(B)
    if np.dot(cB - cA, nA) < 0:
        nA = -nA
    if np.dot(cB - cA, nA) < 0 or (abs(np.dot(cB - cA, nA)) < 1e-9):
        raise ValueError("the two sections must lie on different planes")
    mat = rules.material(material)
    return {"v": 1, "kind": "loft", "t": float(t), "material": material,
            "k": float(k) if k is not None else mat["k"], "r": mat["rmin"] * float(t),
            "flat": False, "bottom3": A.tolist(), "top3": B.tolist(), "seam": int(seam),
            "origin": [float(cA[0]), float(cA[1]), float(min(A[:, 2].min(), B[:, 2].min()))]}


def _ccw_about(P, n):
    c = P.mean(0)
    a = 0.0
    for i in range(len(P)):
        a += np.dot(np.cross(P[i] - c, P[(i + 1) % len(P)] - c), n)
    return P if a > 0 else P[::-1]


def _convex3(P, n):
    c, _n, u, v = _plane(P)
    Q = np.c_[(P - c) @ u, (P - c) @ v]
    if np.dot(np.cross(u, v), n) < 0:
        Q = Q[::-1]
    return is_convex(Q)


def sections(part):
    """``(A, nA, B, nB)``: the bottom outline (3D, counter-clockwise about ``nA``, starting at
    the seam point) and the top one (counter-clockwise about ``nB``, both normals facing the
    same way, ``nA`` towards the top)."""
    if "bottom3" in part:
        A = np.asarray(part["bottom3"], float); B = np.asarray(part["top3"], float)
        cA, nA, _u, _v = _plane(A); cB, nB, _u, _v = _plane(B)
        if np.dot(cB - cA, nA) < 0:
            nA = -nA
        if np.dot(nB, nA) < 0:
            nB = -nB
        A = _ccw_about(A, nA); B = _ccw_about(B, nB)
        # drop points on a straight run (a drawn rectangle may carry extra points)
        def clean(P, n):
            keep = []
            for i in range(len(P)):
                a, b, c = P[i - 1], P[i], P[(i + 1) % len(P)]
                if np.linalg.norm(np.cross(b - a, c - b)) > 1e-9 * max(1e-9, np.linalg.norm(c - a)) ** 1:
                    keep.append(b)
            return np.array(keep)
        A = clean(A, nA); B = clean(B, nB)
        if not _convex3(A, nA) or not _convex3(B, nB):
            raise ValueError("sections must be convex")
        k = int(part.get("seam", 0)) % len(A)
        mid = (A[k] + A[(k + 1) % len(A)]) / 2
        A = np.vstack([A[: k + 1], [mid], A[k + 1:]])
        A = np.roll(A, -(k + 1), axis=0)
        if np.min((B - cA) @ nA) <= 1e-9:
            raise ValueError("the top section must stay above the bottom one")
        return A, nA, B, nB
    n = int(part.get("segments", 48))
    A2 = outline(part["bottom"], n)
    B2 = outline(part["top"], n)
    if not is_convex(A2) or not is_convex(B2):
        raise ValueError("sections must be convex")
    k = int(part.get("seam", 0))
    if part["bottom"].get("shape", "rect") in ("rect", "polygon"):
        k %= len(A2)
    else:
        k = (k % 4) * (len(A2) // 4)
    mid = (A2[k] + A2[(k + 1) % len(A2)]) / 2
    A2 = np.vstack([A2[: k + 1], [mid], A2[k + 1:]])
    A2 = np.roll(A2, -(k + 1), axis=0)                   # start at the seam point
    O = np.asarray(part.get("origin", (0, 0, 0)), float)
    A = np.c_[A2, np.zeros(len(A2))] + O
    c, u, v, nB = top_frame(part)
    B = c + B2[:, :1] * u + B2[:, 1:2] * v
    nA = np.array([0.0, 0.0, 1.0])
    if np.min((B - O) @ nA) <= 1e-9:
        raise ValueError("the top section must stay above the bottom one")
    return A, nA, B, nB


def rulings(part):
    """The sheet's rulings: ``(A (nA, 3), B (nB, 3), seq [(ia, ib)], fold ruling indices)``.

    ``seq`` walks once round the sheet from the seam back to it: each step moves along
    the bottom or along the top by one point. Each step's triangle lies in a plane that
    touches the sheet all along it, so the sheet is developable."""
    A, nA, B, nB = sections(part)
    sa = _supports(A, nA, B, nA)                         # for each bottom edge: a top point
    sb = _supports(B, nB, A, -nB)                        # for each top edge: a bottom point
    mA, mB = len(A), len(B)
    tol = 1e-9
    j0 = int(np.argmin(sa[0]))
    # several top points on the first edge's plane (parallel edges): start at the last one
    while sa[0][(j0 - 1) % mB] < tol and (j0 - 1) % mB != j0 and sa[0][(j0 - 1) % mB] <= sa[0][j0] + tol:
        j0 = (j0 - 1) % mB
        if j0 == int(np.argmin(sa[0])):
            break
    seq = [(0, j0)]
    i = 0; j = j0
    for _step in range(mA + mB + 2):
        if i == mA and j == j0 + mB:
            break
        okA = i < mA and sa[i % mA][j % mB] < tol
        okB = j < j0 + mB and sb[j % mB][i % mA] < tol
        if okA:
            i += 1
        elif okB:
            j += 1
        else:
            raise ValueError("no developable sheet between these sections")
        seq.append((i % mA, j % mB))
    else:
        raise ValueError("no developable sheet between these sections")
    if not (i == mA and j == j0 + mB):
        raise ValueError("no developable sheet between these sections")
    # re-index B so the walk starts at 0 (as before)
    B = np.roll(B, -j0, axis=0)
    seq = [(a_, (b_ - j0) % mB) for a_, b_ in seq]
    folds = []
    for s_ in range(1, len(seq) - 1):
        moved_a = seq[s_][0] != seq[s_ - 1][0]
        moves_a = seq[s_ + 1][0] != seq[s_][0]
        if moved_a != moves_a:                            # a flat face meets a cone
            folds.append(s_)
    return A, B, seq, folds


def triangles(A, B, seq):
    """Mid-surface triangles as point indices into the stack [A; B] (B offset by len(A))."""
    nA = len(A); tris = []
    for s in range(len(seq) - 1):
        (i0, j0), (i1, j1) = seq[s], seq[s + 1]
        if i1 != i0:
            tris.append((i0, i1, nA + j0))
        else:
            tris.append((i0, nA + j1, nA + j0))
    return tris


def _third(P, Q, dP, dQ, sgn):
    d = np.linalg.norm(Q - P)
    x = (dP ** 2 - dQ ** 2 + d ** 2) / (2 * d)
    y = math.sqrt(max(dP ** 2 - x ** 2, 0.0))
    u = (Q - P) / d; v = np.array([-u[1], u[0]])
    return P + u * x + sgn * v * y


def unfold(part):
    """The flat pattern: ``(fa (S, 2), fb (S, 2))``, the two ends of each ruling of ``seq``
    laid flat, the seam ruling first and last."""
    A, B, seq, _folds = rulings(part)
    L = lambda p, q: float(np.linalg.norm(p - q))
    fa = [np.array([0.0, 0.0])]
    fb = [np.array([0.0, L(A[seq[0][0]], B[seq[0][1]])])]
    for s in range(len(seq) - 1):
        (i0, j0), (i1, j1) = seq[s], seq[s + 1]
        pa, pb = fa[-1], fb[-1]
        if i1 != i0:                                       # along the bottom: place A[i1]
            na = _third(pa, pb, L(A[i0], A[i1]), L(B[j0], A[i1]), 1.0)
            fa.append(na); fb.append(pb)
        else:                                              # along the top: place B[j1]
            nb = _third(pa, pb, L(A[i0], B[j1]), L(B[j0], B[j1]), 1.0)
            fa.append(pa); fb.append(nb)
    return np.array(fa), np.array(fb)


def stretch(part) -> float:
    """Largest relative change of length of a triangle edge from the sheet to its flat
    pattern (0 for a developable sheet)."""
    A, B, seq, _ = rulings(part)
    fa, fb = unfold(part)
    worst = 0.0
    for s in range(len(seq)):
        l3 = np.linalg.norm(A[seq[s][0]] - B[seq[s][1]]); l2 = np.linalg.norm(fa[s] - fb[s])
        if l3 > 1e-12:
            worst = max(worst, abs(l3 - l2) / l3)
    return worst


def _flat_outline(fa, fb):
    """Flat pattern as triangles (S-1 of them) in 2D and the index of each corner."""
    pts = []; key = {}; tris = []
    def add(p):
        k = (round(p[0] / 1e-9), round(p[1] / 1e-9))
        if k not in key:
            key[k] = len(pts); pts.append(p)
        return key[k]
    for s in range(len(fa) - 1):
        a0, b0, a1, b1 = add(fa[s]), add(fb[s]), add(fa[s + 1]), add(fb[s + 1])
        if a1 != a0:
            tris.append((a0, a1, b0))
        else:
            tris.append((a0, b1, b0))
    return np.array(pts), tris


def mid_surface(part):
    """``(positions, normals, triangles)`` of the sheet's mid-surface, triangles turned
    counter-clockwise about the outward normal."""
    A, B, seq, _ = rulings(part)
    P = np.vstack([A, B])
    tris = triangles(A, B, seq)
    axis_b = A.mean(0); axis_t = B.mean(0)
    nrm = np.zeros_like(P); out = []
    for tri in tris:
        a, b, c = (P[i] for i in tri)
        nn = np.cross(b - a, c - a)
        cen = (a + b + c) / 3
        # outward: away from the line joining the two section centres
        ax = axis_t - axis_b; w = cen - axis_b
        radial = w - ax * np.dot(w, ax) / np.dot(ax, ax)
        if np.dot(nn, radial) < 0:
            tri = (tri[0], tri[2], tri[1]); nn = -nn
        out.append(tri)
        for i in tri:
            nrm[i] += nn
    lens = np.linalg.norm(nrm, axis=1, keepdims=True); lens[lens < 1e-15] = 1.0
    nrm = nrm / lens
    return P, nrm, out


def offset_scale(P, N, tris):
    """Per vertex: 1 / cos of the widest angle between its normal and a face round it."""
    sc = np.ones(len(P))
    for tri in tris:
        a, b, c = (P[i] for i in tri)
        nn = np.cross(b - a, c - a); ln = np.linalg.norm(nn)
        if ln < 1e-18:
            continue
        nn /= ln
        for i in tri:
            sc[i] = max(sc[i], 1.0 / max(float(np.dot(N[i], nn)), 0.3))
    return sc


def solid(part):
    """``(vertices, faces)``: the sheet thickened (folded), or its flat pattern as a plate."""
    from .model import thicken
    t = float(part["t"])
    if part.get("flat"):
        return flat_solid(part)
    return _ruled_solid(part, t)


def ruling_normals(part):
    """``(A, B, seq, normals)``: the outward normal of the sheet along each ruling of ``seq``
    (constant along a ruling, as the sheet is developable)."""
    A, B, seq, _ = rulings(part)
    P, _N, tris = mid_surface(part)
    tn = []
    for tri in tris:
        a, b, c = (P[i] for i in tri)
        nn = np.cross(b - a, c - a); tn.append(nn / max(np.linalg.norm(nn), 1e-18))
    S = len(seq); normals = np.zeros((S, 3))
    for s_ in range(S):
        acc = np.zeros(3)
        if s_ > 0:
            acc += tn[s_ - 1]
        if s_ < len(tn):
            acc += tn[s_]
        if s_ == 0 or s_ == S - 1:                      # the seam: both sides of it
            acc = tn[0] + tn[-1]
        normals[s_] = acc / max(np.linalg.norm(acc), 1e-18)
    return A, B, seq, normals


def _ruled_solid(part, t):
    """The sheet thickened along each ruling's own normal: exact skins at ±t/2."""
    A, B, seq, Nr = ruling_normals(part)
    verts = []; key = {}
    def vid(p):
        k = tuple(np.round(p / 1e-9).astype(np.int64))
        if k not in key:
            key[k] = len(verts); verts.append(p)
        return key[k]
    h = t / 2.0
    faces = []
    S = len(seq)
    for s_ in range(S - 1):
        (i0, j0), (i1, j1) = seq[s_], seq[s_ + 1]
        n0, n1 = Nr[s_], Nr[s_ + 1]
        a0t, b0t, a1t, b1t = (vid(A[i0] + n0 * h), vid(B[j0] + n0 * h),
                              vid(A[i1] + n1 * h), vid(B[j1] + n1 * h))
        a0b, b0b, a1b, b1b = (vid(A[i0] - n0 * h), vid(B[j0] - n0 * h),
                              vid(A[i1] - n1 * h), vid(B[j1] - n1 * h))
        for tri in ((a0t, a1t, b1t), (a0t, b1t, b0t)):
            if len(set(tri)) == 3:
                faces.append(list(tri))
        for tri in ((a0b, b1b, a1b), (a0b, b0b, b1b)):
            if len(set(tri)) == 3:
                faces.append(list(tri))
        if a0t != a1t or a0b != a1b:                     # bottom rim wall
            faces.append([q for q in (a0b, a1b, a1t, a0t)])
        if b0t != b1t or b0b != b1b:                     # top rim wall
            faces.append([q for q in (b0t, b1t, b1b, b0b)])
    V = np.array(verts)
    # turn every face outward (a closed shell: compare with the mid point side)
    out = []
    P, _N, _t = mid_surface(part)
    for f in faces:
        f = [f[0]] + [x for k_, x in enumerate(f[1:], 1) if x != f[k_ - 1]]
        if len(set(f)) < 3:
            continue
        out.append(f)
    return V, _orient(V, out)


def _orient(V, faces):
    """Make the faces of a closed shell consistent and facing out (positive volume)."""
    from collections import defaultdict, deque
    edge_faces = defaultdict(list)
    for fi, f in enumerate(faces):
        for j in range(len(f)):
            a, b = f[j], f[(j + 1) % len(f)]
            edge_faces[(min(a, b), max(a, b))].append(fi)
    flip = [None] * len(faces)
    for start in range(len(faces)):
        if flip[start] is not None:
            continue
        flip[start] = False
        dq = deque([start])
        while dq:
            fi = dq.popleft()
            f = faces[fi][::-1] if flip[fi] else faces[fi]
            dirs = {(f[j], f[(j + 1) % len(f)]) for j in range(len(f))}
            for j in range(len(f)):
                a, b = f[j], f[(j + 1) % len(f)]
                for g in edge_faces[(min(a, b), max(a, b))]:
                    if flip[g] is not None:
                        continue
                    gg = faces[g]
                    same = any((gg[k], gg[(k + 1) % len(gg)]) == (a, b) for k in range(len(gg)))
                    flip[g] = same            # a neighbour must run the shared edge the other way
                    dq.append(g)
    res = [f[::-1] if fl else list(f) for f, fl in zip(faces, flip)]
    vol = 0.0
    for f in res:
        p0 = V[f[0]]
        for j in range(1, len(f) - 1):
            vol += np.dot(p0, np.cross(V[f[j]], V[f[j + 1]]))
    if vol < 0:
        res = [f[::-1] for f in res]
    return res


def flat_placed(part):
    """The flat pattern's 2D points moved into the part's base plane, centred under the part:
    ``(points (V, 3), triangles, fa3, fb3)``."""
    fa, fb = unfold(part)
    pts, tris = _flat_outline(fa, fb)
    lo, hi = pts.min(0), pts.max(0)
    c = (lo + hi) / 2
    A, _nA, B, _nB = sections(part)
    O = np.array([0.0, 0.0, min(A[:, 2].min(), B[:, 2].min())])
    centre = (np.vstack([A, B])[:, :2].min(0) + np.vstack([A, B])[:, :2].max(0)) / 2
    sh = centre - c
    P = np.c_[pts + sh, np.full(len(pts), O[2])]
    fa3 = np.c_[fa + sh, np.full(len(fa), O[2])]; fb3 = np.c_[fb + sh, np.full(len(fb), O[2])]
    # triangles counter-clockwise seen from +z
    fixed = []
    for tri in tris:
        a, b, c3 = (P[i] for i in tri)
        if np.cross(b - a, c3 - a)[2] < 0:
            tri = (tri[0], tri[2], tri[1])
        fixed.append(list(tri))
    return P, fixed, fa3, fb3


def flat_solid(part):
    from .model import thicken
    P, tris, _fa, _fb = flat_placed(part)
    N = np.tile([0.0, 0.0, 1.0], (len(P), 1))
    return thicken(P, N, tris, float(part["t"]))


def report(part) -> dict:
    fa, fb = unfold(part)
    pts, tris = _flat_outline(fa, fb)
    area = 0.0
    for tri in tris:
        a, b, c = (pts[i] for i in tri)
        area += abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2
    best = None
    for ang in np.linspace(0, math.pi, 361):
        R = np.array([[math.cos(ang), math.sin(ang)], [-math.sin(ang), math.cos(ang)]])
        q = pts @ R.T
        w, h = q.max(0) - q.min(0)
        if best is None or w * h < best[0] * best[1]:
            best = (w, h)
    A, B, seq, folds = rulings(part)
    seam = float(np.linalg.norm(A[seq[0][0]] - B[seq[0][1]]))
    t = float(part["t"])
    return {"size": (max(best), min(best)), "area": area,
            "mass": area * t * rules.material(part.get("material", "steel"))["density"],
            "stretch": stretch(part), "seam": seam, "folds": len(folds)}
