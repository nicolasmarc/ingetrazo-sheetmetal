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


def _dedup(P, tol=1e-9):
    out = [P[0]]
    for q in P[1:]:
        if np.linalg.norm(q - out[-1]) > tol:
            out.append(q)
    return np.array(out)


def new_loft_open(bottom, top, t=0.002, material="steel", k=None) -> dict:
    """A sheet loft between two OPEN curves drawn in the model (world points, metres, each
    in drawing order). The sheet runs from the two curves' starts to their ends."""
    A = np.asarray(bottom, float); B = np.asarray(top, float)
    mat = rules.material(material)
    return {"v": 1, "kind": "loft", "open": True, "t": float(t), "material": material,
            "k": float(k) if k is not None else mat["k"], "r": mat["rmin"] * float(t),
            "flat": False, "bottom3": A.tolist(), "top3": B.tolist(), "seam": 0,
            "origin": [float(A[:, 0].mean()), float(A[:, 1].mean()),
                       float(min(A[:, 2].min(), B[:, 2].min()))]}


def _tangents(P):
    """Unit tangent at each point of an open polyline (central differences)."""
    T = np.zeros_like(P)
    for i in range(len(P)):
        a = P[max(i - 1, 0)]; b = P[min(i + 1, len(P) - 1)]
        d = b - a
        T[i] = d / max(np.linalg.norm(d), 1e-18)
    return T


def _open_walk(A, B):
    """Rulings between two open curves: from the starts to the ends, each step along the
    curve where the new ruling best holds both tangents in one plane (the developable
    condition); a tie goes to the shorter ruling."""
    tA, tB = _tangents(A), _tangents(B)

    def err(i, j):
        r = B[j] - A[i]; ln = np.linalg.norm(r)
        c = np.cross(tA[i], tB[j]); lc = np.linalg.norm(c)
        if ln < 1e-18:
            return 0.0, 0.0
        e = 0.0 if lc < 1e-9 else abs(float(np.dot(r / ln, c / lc))) * lc
        return e, ln

    seq = [(0, 0)]
    i = j = 0
    while i < len(A) - 1 or j < len(B) - 1:
        if i == len(A) - 1:
            j += 1
        elif j == len(B) - 1:
            i += 1
        else:
            ea, la = err(i + 1, j); eb, lb = err(i, j + 1)
            if abs(ea - eb) > 1e-9:
                if ea < eb:
                    i += 1
                else:
                    j += 1
            elif la <= lb:
                i += 1
            else:
                j += 1
        seq.append((i, j))
    return seq


def _open_by_chords(A, B):
    """Rulings between two open convex curves, exact: each curve is closed by its chord, the
    closed sheet between them is built with supporting planes, and the steps along the two
    chords are left out. None when that does not give one strip from end to end."""
    if len(A) < 2 or len(B) < 2:
        return None
    try:
        part = {"bottom3": A.tolist(), "top3": B.tolist(), "seam": len(A) - 1, "segments": 0}
        Ac, _na, Bc, _nb = sections(part)
        Ac2, Bc2, seqc, _f = rulings(part)
    except Exception:                                    # noqa: BLE001
        return None

    def index_of(P, q):
        d = np.linalg.norm(P - q, axis=1)
        k = int(np.argmin(d))
        return k if d[k] < 1e-9 else None

    ia = [index_of(A, q) for q in Ac2]                   # None for the seam's middle point
    ib = [index_of(B, q) for q in Bc2]
    if any(x is None for x in ib):
        return None
    nA, nB = len(A) - 1, len(B) - 1

    def on_chord(a0, a1, n):
        return a0 is None or a1 is None or {a0, a1} == {0, n}

    steps = []
    for s_ in range(len(seqc) - 1):
        (i0, j0), (i1, j1) = seqc[s_], seqc[s_ + 1]
        if i1 != i0:
            cut = on_chord(ia[i0], ia[i1], nA)
        else:
            cut = on_chord(ib[j0], ib[j1], nB)
        steps.append(not cut)
    if not any(steps):
        return None
    # the kept steps must form one run (round the loop)
    n = len(steps)
    starts = [k for k in range(n) if steps[k] and not steps[k - 1]]
    if len(starts) != 1:
        return None
    k0 = starts[0]
    out = []
    k = k0
    while steps[k % n]:
        a, b = seqc[k % n]
        out.append((ia[a], ib[b]))
        k += 1
        if k - k0 > n:
            return None
    a, b = seqc[k % n]
    out.append((ia[a], ib[b]))
    if any(x[0] is None for x in out):
        return None
    if out[0][0] != 0:                                    # run it from the curves' starts
        out = out[::-1]
    if out[0] != (0, 0) or out[-1] != (nA, nB):
        return None
    return out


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
    if "bottom3" in part and part.get("open"):
        A = _dedup(np.asarray(part["bottom3"], float)); B = _dedup(np.asarray(part["top3"], float))
        if len(A) < 2 or len(B) < 2:
            raise ValueError("a curve needs two points or more")
        # the top runs the same way as the bottom (start with start, end with end)
        if (np.linalg.norm(A[0] - B[-1]) + np.linalg.norm(A[-1] - B[0])
                < np.linalg.norm(A[0] - B[0]) + np.linalg.norm(A[-1] - B[-1])):
            B = B[::-1]
        return A, None, B, None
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
    if part.get("open"):
        seq = _open_by_chords(A, B)
        if seq is None:
            seq = _open_walk(A, B)
        folds = []
        for s_ in range(1, len(seq) - 1):
            moved_a = seq[s_][0] != seq[s_ - 1][0]
            moves_a = seq[s_ + 1][0] != seq[s_][0]
            if moved_a != moves_a:
                folds.append(s_)
        return A, B, seq, folds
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
        # outward: away from the line joining the two section centres (an open sheet keeps
        # the strip's own winding, the same for every triangle)
        ax = axis_t - axis_b; w = cen - axis_b
        radial = w - ax * np.dot(w, ax) / max(np.dot(ax, ax), 1e-18)
        if not part.get("open") and np.dot(nn, radial) < 0:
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
    if part.get("holes"):
        return holed_flat_solid(part) if part.get("flat") else holed_solid(part)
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
        if (s_ == 0 or s_ == S - 1) and not part.get("open"):   # the seam: both sides of it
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
    if part.get("open"):                                   # the two end walls
        for s_ in (0, S - 1):
            (i0, j0), n0 = seq[s_], Nr[s_]
            faces.append([vid(A[i0] + n0 * h), vid(B[j0] + n0 * h), vid(B[j0] - n0 * h),
                          vid(A[i0] - n0 * h)])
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
    if part.get("holes"):
        from . import features as FT
        area -= sum(abs(FT.area2(H)) for H in hole_outlines(part))
    return {"size": (max(best), min(best)), "area": area,
            "mass": area * t * rules.material(part.get("material", "steel"))["density"],
            "stretch": stretch(part), "seam": seam, "folds": len(folds)}


def ruling_bends(part):
    """The bend at each inner ruling of the flat pattern: ``[(s, angle rad, up)]``.

    ``up``: the next facet rises towards whoever looks at the flat pattern as drawn."""
    A, B, seq, _f = rulings(part)
    fa, fb = unfold(part)
    out = []

    def tri3(s):
        (i0, j0), (i1, j1) = seq[s], seq[s + 1]
        if i1 != i0:
            return [A[i0], B[j0], A[i1]], [fa[s], fb[s], fa[s + 1]]
        return [A[i0], B[j0], B[j1]], [fa[s], fb[s], fb[s + 1]]

    def normal(s):
        P, Q = tri3(s)
        n = np.cross(P[1] - P[0], P[2] - P[0])
        ln = np.linalg.norm(n)
        if ln < 1e-18:
            return None, P
        a2 = (Q[1][0] - Q[0][0]) * (Q[2][1] - Q[0][1]) - (Q[1][1] - Q[0][1]) * (Q[2][0] - Q[0][0])
        return n / ln * (1.0 if a2 >= 0 else -1.0), P

    for s in range(1, len(seq) - 1):
        n1, _P1 = normal(s - 1); n2, P2 = normal(s)
        if n1 is None or n2 is None:
            continue
        ang = math.acos(max(-1.0, min(1.0, float(n1 @ n2))))
        if ang < math.radians(0.01):
            continue
        third = P2[2]
        up = float((third - A[seq[s][0]]) @ n1) > 0
        out.append((s, ang, up))
    return out


def brake_lines(part, step_deg=0.0):
    """Press-brake lines: the ruling bends gathered so each line takes about ``step_deg``
    (0: one line per ruling). ``[(s, angle rad, up)]`` with ``s`` the ruling to bend on."""
    bends = ruling_bends(part)
    if step_deg <= 0:
        return bends
    step = math.radians(step_deg)
    out = []; group = []

    def close():
        if not group:
            return
        tot = sum(a for _s, a, _u in group)
        half = tot / 2; acc = 0.0; at = group[-1][0]
        for s_, a_, _u in group:
            acc += a_
            if acc >= half - 1e-12:
                at = s_; break
        out.append((at, tot, group[0][2]))
        group.clear()

    last = None
    for s_, a_, u_ in bends:
        if group and (u_ != group[0][2] or (last is not None and s_ != last + 1)):
            close()
        cur = sum(a for _s, a, _u in group)
        if group and cur + a_ - step > step - cur:         # nearer the step without this one
            close()
        group.append((s_, a_, u_)); last = s_
        if sum(a for _s, a, _u in group) >= step - 1e-9:
            close()
    close()
    return out


# --------------------------------------------------------------------------- holes
def facets(part):
    """Each facet of the sheet: ``(3D corners (3, 3), flat corners (3, 2))``, in the walk's
    order (the flat pattern as :func:`unfold` gives it)."""
    A, B, seq, _f = rulings(part)
    fa, fb = unfold(part)
    out = []
    for s in range(len(seq) - 1):
        (i0, j0), (i1, j1) = seq[s], seq[s + 1]
        if i1 != i0:
            out.append((np.array([A[i0], B[j0], A[i1]]), np.array([fa[s], fb[s], fa[s + 1]])))
        else:
            out.append((np.array([A[i0], B[j0], B[j1]]), np.array([fa[s], fb[s], fb[s + 1]])))
    return out


def _bary(P, q):
    """Barycentric weights of ``q`` (projected) in triangle ``P`` (3D or 2D), and the distance."""
    a, b, c = P
    v0, v1, v2 = b - a, c - a, q - a
    d00, d01, d11 = v0 @ v0, v0 @ v1, v1 @ v1
    d20, d21 = v2 @ v0, v2 @ v1
    den = d00 * d11 - d01 * d01
    if abs(den) < 1e-30:
        return None, 1e18
    v = (d11 * d20 - d01 * d21) / den; w = (d00 * d21 - d01 * d20) / den
    u = 1 - v - w
    lam = np.clip([u, v, w], 0, 1); lam = lam / lam.sum()
    near = lam[0] * a + lam[1] * b + lam[2] * c
    return np.array([u, v, w]), float(np.linalg.norm(q - near))


def to_flat(part, p3, d3=None, fac=None):
    """A point of the sheet (and a direction along it) in flat-pattern coordinates."""
    fac = fac if fac is not None else facets(part)
    best = None
    for k, (T3, T2) in enumerate(fac):
        w, dist = _bary(T3, np.asarray(p3, float))
        if w is not None and (best is None or dist < best[0]):
            best = (dist, k, w)
    _d, k, w = best
    T3, T2 = fac[k]
    q = w[0] * T2[0] + w[1] * T2[1] + w[2] * T2[2]
    if d3 is None:
        return q, None
    # the direction in the facet's edge basis, then laid flat
    e1, e2 = T3[1] - T3[0], T3[2] - T3[0]
    G = np.array([[e1 @ e1, e1 @ e2], [e1 @ e2, e2 @ e2]])
    rhs = np.array([np.asarray(d3) @ e1, np.asarray(d3) @ e2])
    try:
        x, y = np.linalg.solve(G, rhs)
    except np.linalg.LinAlgError:
        return q, np.array([1.0, 0.0])
    d2 = x * (T2[1] - T2[0]) + y * (T2[2] - T2[0])
    return q, d2 / max(np.linalg.norm(d2), 1e-18)


def hole_outlines(part, fac=None):
    """The loft's holes, laid out in flat-pattern coordinates (counter-clockwise lists)."""
    from . import features as FT
    holes = part.get("holes") or []
    if not holes:
        return []
    fac = fac if fac is not None else facets(part)
    out = []
    for h in holes:
        c, ax = to_flat(part, h["p3"], h["ax3"], fac)
        c = c + ax * float(h.get("off", 0.0))
        hh = dict(h); hh["c"] = c.tolist()
        if "d" not in h:
            hh["a"] = math.atan2(ax[1], ax[0])
        out.append(FT.hole_outline(hh)[::-1])
    return out


def flat_border(part):
    """The flat pattern's outline (counter-clockwise), in :func:`unfold` coordinates."""
    from .dxf import _loops
    fa, fb = unfold(part)
    pts, tris = _flat_outline(fa, fb)
    loops = _loops(list(pts), [list(x) for x in tris])
    from . import features as FT
    lp = max(loops, key=lambda L: abs(FT.area2(L)))
    return lp if FT.area2(lp) > 0 else lp[::-1]


def holes_fit(part, new):
    """Why ``new`` loft holes cannot go there ("hole_edge", "hole_overlap"), or None."""
    from . import features as FT
    border = flat_border(part)
    fac = facets(part)
    old = hole_outlines(part, fac)
    q = dict(part); q["holes"] = list(new)
    placed = []
    for H in hole_outlines(q, fac):
        if not FT._fits(H, border):
            return "hole_edge"
        if any(FT._overlap2(H, K) for K in old + placed):
            return "hole_overlap"
        placed.append(H)
    return None


def hole_checks(part):
    """Loft holes crossing the flat pattern's border or overlapping: ``[(code, None)]``."""
    from . import features as FT
    if not part.get("holes"):
        return []
    border = flat_border(part)
    Hs = hole_outlines(part)
    out = []
    for k, H in enumerate(Hs):
        if not FT._fits(H, border):
            out.append(("hole_edge", None))
        elif any(FT._overlap2(H, K) for j, K in enumerate(Hs) if j != k):
            out.append(("hole_overlap", None))
    return out


def _holed(part):
    """The sheet with its holes cut: ``(flat points (N, 2), 3D points (N, 3), normals,
    loops)``, loops counter-clockwise in the flat pattern."""
    from . import features as FT
    fac = facets(part)
    holes = hole_outlines(part, fac)
    X, loops = FT.cut_pieces([(k, T2) for k, (_T3, T2) in enumerate(fac)], holes)
    P3 = np.zeros((len(X), 3)); N = np.zeros((len(X), 3)); done = np.zeros(len(X), bool)
    tn = []
    for T3, T2 in fac:
        n = np.cross(T3[1] - T3[0], T3[2] - T3[0]); n = n / max(np.linalg.norm(n), 1e-18)
        if FT.area2(T2) < 0:
            n = -n
        tn.append(n)
    for tid, lp in loops:
        T3, T2 = fac[tid]
        for i in lp:
            N[i] += tn[tid]
            if not done[i]:
                w, _d = _bary(T2, X[i])
                P3[i] = w[0] * T3[0] + w[1] * T3[1] + w[2] * T3[2]; done[i] = True
    ln = np.linalg.norm(N, axis=1, keepdims=True); ln[ln < 1e-15] = 1.0
    return X, P3, N / ln, [lp for _t, lp in loops], [t for t, _l in loops], tn


def holed_solid(part):
    """The sheet with its holes, thickened along each ruling's own normal (as
    :func:`_ruled_solid`): a fan's apex gets one offset point per ruling, joined by a wall."""
    from . import features as FT
    fac = facets(part)
    _A, _B, seq, Nr = ruling_normals(part)
    X, loops = FT.cut_pieces([(k, T2) for k, (_T3, T2) in enumerate(fac)], hole_outlines(part, fac))
    h = float(part["t"]) / 2.0
    # which corner of each facet is the apex (on both its rulings)
    apex = []
    for s_ in range(len(seq) - 1):
        apex.append(1 if seq[s_ + 1][0] != seq[s_][0] else 0)

    def normal_at(tid, q):
        T3, T2 = fac[tid]
        w, _d = _bary(T2, q)
        k = apex[tid]; other = 1 - k
        den = w[2] + w[other]
        if den < 1e-9:
            return None
        tau = min(1.0, max(0.0, w[2] / den))
        n = (1 - tau) * Nr[tid] + tau * Nr[tid + 1]
        return n / max(np.linalg.norm(n), 1e-18)

    def pos3(tid, q):
        T3, T2 = fac[tid]
        w, _d = _bary(T2, q)
        return w[0] * T3[0] + w[1] * T3[1] + w[2] * T3[2]

    verts = []; key = {}

    def off(vid, p, n, sgn):
        k = (vid, sgn) + tuple(np.round(n * 1e7).astype(np.int64))
        if k not in key:
            key[k] = len(verts); verts.append(p + sgn * h * n)
        return key[k]

    faces = []
    edge_use = {}
    split_walls = []
    looped = []
    for tid, lp in loops:
        corners = []                                    # per mid corner: (key in, key out) pairs
        for j, v in enumerate(lp):
            q = X[v]; p = pos3(tid, q)
            n = normal_at(tid, q)
            if n is None:
                qa = (q + X[lp[j - 1]]) / 2; qb = (q + X[lp[(j + 1) % len(lp)]]) / 2
                n_in = normal_at(tid, qa); n_out = normal_at(tid, qb)
                n_in = n_in if n_in is not None else Nr[tid]
                n_out = n_out if n_out is not None else Nr[tid + 1]
            else:
                n_in = n_out = n
            corners.append(((off(v, p, n_in, 1), off(v, p, n_in, -1)), (off(v, p, n_out, 1), off(v, p, n_out, -1))))
        top = []; bot = []
        for (ti, bi), (to, bo) in corners:
            top += [ti] if ti == to else [ti, to]
            bot += [bi] if bi == bo else [bi, bo]
            if ti != to:
                split_walls.append([ti, to, bo, bi])
        faces.append(top); faces.append(bot[::-1])
        for j, v in enumerate(lp):
            u2 = lp[(j + 1) % len(lp)]
            e = (min(v, u2), max(v, u2))
            edge_use.setdefault(e, []).append((corners[j][1], corners[(j + 1) % len(lp)][0]))
    for e, uses in edge_use.items():
        if len(uses) == 1:
            (ta, ba), (tb, bb) = uses[0]
            faces.append([tb, ta, ba, bb])
    faces += split_walls
    V = np.asarray(verts)
    clean = []
    for f in faces:
        g = [f[0]] + [x for k_, x in enumerate(f[1:], 1) if x != f[k_ - 1]]
        if len(g) > 1 and g[0] == g[-1]:
            g.pop()
        if len(set(g)) >= 3:
            clean.append(g)
    return V, _orient(V, clean)


def holed_flat_solid(part):
    from .model import thicken
    X, _P3, _N, loops, _t, _tn = _holed(part)
    fa, fb = unfold(part)
    pts, _tr = _flat_outline(fa, fb)
    lo, hi = pts.min(0), pts.max(0)
    A, _nA, B, _nB = sections(part)
    z = min(A[:, 2].min(), B[:, 2].min())
    centre = (np.vstack([A, B])[:, :2].min(0) + np.vstack([A, B])[:, :2].max(0)) / 2
    sh = centre - (lo + hi) / 2
    P = np.c_[X + sh, np.full(len(X), z)]
    Nz = np.tile([0.0, 0.0, 1.0], (len(P), 1))
    return thicken(P, Nz, loops, float(part["t"]))



# --------------------------------------------------------------------------- placing along the sheet
def _ruling_frame(part):
    """The rulings of the walk: 3D and flat ends of each, ``(A3, B3, fa, fb)`` (S each)."""
    A, B, seq, _f = rulings(part)
    fa, fb = unfold(part)
    A3 = np.array([A[i] for i, _j in seq]); B3 = np.array([B[j] for _i, j in seq])
    return A3, B3, np.asarray(fa, float), np.asarray(fb, float)


def _ruling_at(fr, tau):
    A3, B3, fa, fb = fr
    S = len(fa)
    s = min(max(int(math.floor(tau)), 0), S - 2); lam = min(max(tau - s, 0.0), 1.0)
    lerp = lambda X: X[s] + lam * (X[s + 1] - X[s])          # noqa: E731
    return lerp(A3), lerp(B3), lerp(fa), lerp(fb), s


def _along(fr, mu, tau):
    """Length along the sheet, at height ``mu`` (0 bottom, 1 top), from the seam to ``tau``."""
    _A3, _B3, fa, fb = fr
    P = fa + mu * (fb - fa)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    s = min(max(int(math.floor(tau)), 0), len(P) - 2); lam = min(max(tau - s, 0.0), 1.0)
    return float(seg[:s].sum() + lam * seg[s])


def _tau_for(fr, mu, x):
    _A3, _B3, fa, fb = fr
    P = fa + mu * (fb - fa)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    x = min(max(x, 0.0), float(cum[-1]))
    s = int(np.searchsorted(cum, x, side="right") - 1); s = min(max(s, 0), len(seg) - 1)
    return s + ((x - cum[s]) / seg[s] if seg[s] > 1e-15 else 0.0)


def sheet_coords(part, p3, fr=None):
    """Where a point of the sheet sits: ``(tau, mu)`` — ``tau`` along the walk of rulings
    (step index plus fraction), ``mu`` up its ruling (0 bottom, 1 top)."""
    fr = fr if fr is not None else _ruling_frame(part)
    fac = facets(part)
    q, _d = to_flat(part, p3, None, fac)
    best = None
    for k, (T3, _T2) in enumerate(fac):
        w, dist = _bary(T3, np.asarray(p3, float))
        if w is not None and (best is None or dist < best[0]):
            best = (dist, k)
    k = best[1]
    _A3, _B3, fa, fb = fr

    def side(lam):
        a = fa[k] + lam * (fa[k + 1] - fa[k]); b = fb[k] + lam * (fb[k + 1] - fb[k])
        e = b - a; w = q - a
        return e[0] * w[1] - e[1] * w[0]
    lo, hi = 0.0, 1.0
    f0 = side(lo)
    for _ in range(40):
        m = (lo + hi) / 2
        if (side(m) > 0) == (f0 > 0):
            lo = m
        else:
            hi = m
    lam = (lo + hi) / 2
    a = fa[k] + lam * (fa[k + 1] - fa[k]); b = fb[k] + lam * (fb[k + 1] - fb[k])
    e = b - a
    mu = float(np.clip((q - a) @ e / max(e @ e, 1e-30), 0.0, 1.0))
    return k + lam, mu


def sheet_point(part, tau, mu, fr=None):
    """The 3D point at ``(tau, mu)`` and the facet it lies on."""
    fr = fr if fr is not None else _ruling_frame(part)
    a3, b3, _a2, _b2, s = _ruling_at(fr, tau)
    return a3 + mu * (b3 - a3), s


def sheet_dims(part, tau, mu, fr=None):
    """Distances of a point of the sheet: ``(from the seam, to the other end, up from the
    bottom, down from the top)``, all measured on the flat pattern."""
    fr = fr if fr is not None else _ruling_frame(part)
    _a3, _b3, a2, b2, _s = _ruling_at(fr, tau)
    Lr = float(np.linalg.norm(b2 - a2))
    x = _along(fr, mu, tau); tot = _along(fr, mu, len(fr[2]) - 1)
    return x, tot - x, mu * Lr, (1 - mu) * Lr


def place_on_sheet(part, tau, mu, locks, half=0.0, snap=0.005, fr=None):
    """Move ``(tau, mu)`` to typed distances (``locks`` {0: along, 1: up}: (side, value)) or
    else to the middle / round distances. ``half``: half a row's length along the sheet,
    so the distances go to the row's end features. Returns ``(tau, mu, dims ← → ↓ ↑)``."""
    fr = fr if fr is not None else _ruling_frame(part)
    S = len(fr[2]) - 1
    for _it in range(3):
        _a3, _b3, a2, b2, _s = _ruling_at(fr, tau)
        Lr = float(np.linalg.norm(b2 - a2))
        if 1 in locks:
            side, v = locks[1]
            mu = v / Lr if side == "lo" else 1 - v / Lr
        else:
            y = mu * Lr
            if abs(y - Lr / 2) < 0.04 * Lr:
                mu = 0.5
            else:
                lo_side = y < Lr / 2
                d = round((y if lo_side else Lr - y) / snap) * snap
                mu = d / Lr if lo_side else 1 - d / Lr
        mu = min(max(mu, 0.0), 1.0)
        tot = _along(fr, mu, S); x = _along(fr, mu, tau)
        if 0 in locks:
            side, v = locks[0]
            x = half + v if side == "lo" else tot - half - v
        else:
            lo_, hi_ = half, tot - half
            if abs(x - tot / 2) < 0.04 * tot:
                x = tot / 2
            else:
                lo_side = x - lo_ < hi_ - x
                d = round(((x - lo_) if lo_side else (hi_ - x)) / snap) * snap
                x = lo_ + d if lo_side else hi_ - d
        tau = _tau_for(fr, mu, x)
    d = sheet_dims(part, tau, mu, fr)
    return tau, mu, (d[0] - half, d[1] - half, d[2], d[3])
