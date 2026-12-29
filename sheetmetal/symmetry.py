# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""Planes on a sheet made from faces: live symmetry, cutting in two, welding.

A plane is ``{"o": [x, y, z], "n": [nx, ny, nz]}`` (n of length 1).

* Live symmetry: the part keeps one half (``points``/``tris``, all on the plane's
  positive side) and ``"mirror": plane``. Everything else — solid, flat pattern, DXF,
  report — works on the half and its mirror image welded along the plane
  (:func:`sheetmetal.meshflat.full`); what is done to the half shows on both.
* Cut: the surface split along a plane, two parts.
* Weld: two parts whose borders meet become one part.

Pure Python + numpy, no Qt."""
from __future__ import annotations

import copy

import numpy as np

from . import meshflat as MF

EPS = 1e-9


def plane(o, n):
    n = np.asarray(n, float); n = n / np.linalg.norm(n)
    return {"o": [float(x) for x in o], "n": [float(x) for x in n]}


def signed(P, pl):
    return (np.asarray(P, float) - np.asarray(pl["o"], float)) @ np.asarray(pl["n"], float)


def reflect(P, pl):
    P = np.asarray(P, float)
    n = np.asarray(pl["n"], float)
    return P - 2.0 * np.outer(signed(P, pl), n) if P.ndim == 2 else P - 2.0 * float(signed(P, pl)) * n


def clip(P, tris, pl, keep=1.0, tol=None):
    """The part of a triangle mesh on one side of a plane (``keep`` +1 / -1): ``(points,
    triangles)``; the cut edges lie exactly on the plane. Points within ``tol`` of the
    plane are put on it."""
    P = np.asarray(P, float)
    n = np.asarray(pl["n"], float)
    size = float(np.ptp(P, axis=0).max()) if len(P) else 1.0
    tol = tol if tol is not None else 1e-7 * max(size, 1e-9)
    d = signed(P, pl) * keep
    Q = P.copy()
    near = np.abs(d) < tol
    Q[near] -= np.outer(signed(P[near], pl), n)
    d = np.where(near, 0.0, d)
    polys = []
    for t in tris:
        ds = [d[i] for i in t]
        if min(ds) >= 0:
            polys.append([Q[i] for i in t]); continue
        if max(ds) <= 0:
            continue
        out = []
        for k in range(3):
            i, j = t[k], t[(k + 1) % 3]
            di, dj = d[i], d[j]
            if di >= 0:
                out.append(Q[i])
            if (di > 0 and dj < 0) or (di < 0 and dj > 0):
                s = di / (di - dj)
                x = Q[i] + s * (Q[j] - Q[i])
                x = x - float((x - np.asarray(pl["o"], float)) @ n) * n
                out.append(x)
        if len(out) >= 3:
            for k in range(1, len(out) - 1):
                polys.append([out[0], out[k], out[k + 1]])
    if not polys:
        return np.zeros((0, 3)), []
    return MF.weld(polys, tol=max(tol, 1e-9))


def _with_mesh(part, P, tris):
    q = copy.deepcopy(part)
    q["points"] = np.asarray(P, float).tolist(); q["tris"] = [list(map(int, t)) for t in tris]
    q.pop("_ref", None)
    return q


def area(P, tris):
    P = np.asarray(P, float)
    return float(sum(np.linalg.norm(np.cross(P[b] - P[a], P[c] - P[a])) / 2 for a, b, c in tris))


def cut(part, pl):
    """The part cut along the plane: ``(on the positive side, on the negative side)``;
    raises ValueError("cut_miss") when the plane does not cross it."""
    full = MF.full(part)
    P = np.asarray(full["points"], float)
    a, ta = clip(P, full["tris"], pl, 1.0)
    b, tb = clip(P, full["tris"], pl, -1.0)
    if not ta or not tb:
        raise ValueError("cut_miss")
    base = dict(full); base.pop("mirror", None)
    return _with_mesh(base, a, ta), _with_mesh(base, b, tb)


def set_mirror(part, pl, keep=1.0):
    """The part made symmetric about the plane, live: the half on the ``keep`` side kept
    (what lay beyond is cut off), the other half its mirror image."""
    full = MF.full(part)
    P = np.asarray(full["points"], float)
    if keep < 0:
        pl = plane(pl["o"], -np.asarray(pl["n"], float))
    a, ta = clip(P, full["tris"], pl, 1.0)
    if not ta:
        raise ValueError("mirror_empty")
    q = _with_mesh(dict(full), a, ta)
    q["mirror"] = pl
    if not touches(q):
        raise ValueError("mirror_apart")
    return q


def touches(part):
    """Whether the half reaches the mirror plane (else the two halves stay apart)."""
    pl = part.get("mirror")
    if not pl:
        return True
    P = np.asarray(part["points"], float)
    size = float(np.ptp(P, axis=0).max()) or 1.0
    return bool((np.abs(signed(P, pl)) < 1e-6 * size).sum() >= 2)


def bake(part):
    """The live symmetry made final: one mesh, no more plane."""
    return MF.full(part)


def weld(a, b, tol=None):
    """Two sheets from faces welded into one: their meshes joined, the points that meet
    (within ``tol``) made one. Returns ``(part, seam)``: ``seam`` how many edges were
    joined (0: they do not touch)."""
    A = MF.full(a); B = MF.full(b)
    PA = np.asarray(A["points"], float); PB = np.asarray(B["points"], float)
    size = float(np.ptp(np.r_[PA, PB], axis=0).max()) or 1.0
    tol = tol if tol is not None else max(1e-6 * size, 2e-6)
    polys = [[PA[i] for i in t] for t in A["tris"]] + [[PB[i] for i in t] for t in B["tris"]]
    P, tris = MF.weld(polys, tol=tol)
    # the borders before and after: what was joined
    seam = (len(_border(A["tris"])) + len(_border(B["tris"])) - len(_border(tris))) // 2
    q = _with_mesh(dict(A), P, tris)
    q.pop("mirror", None)
    return q, seam


def _border(tris):
    c = {}
    for t in tris:
        for k in range(3):
            e = (min(t[k], t[(k + 1) % 3]), max(t[k], t[(k + 1) % 3]))
            c[e] = c.get(e, 0) + 1
    return [e for e, v in c.items() if v == 1]


def mirror_lines(part):
    """The mirror plane's trace for a preview: the welded seam's edges (3D segments)."""
    pl = part.get("mirror")
    if not pl:
        return []
    P = np.asarray(part["points"], float)
    size = float(np.ptp(P, axis=0).max()) or 1.0
    on = np.abs(signed(P, pl)) < 1e-6 * size
    return [(P[i], P[j]) for i, j in _border(part["tris"]) if on[i] and on[j]]


# --------------------------------------------------------------------------- seams
def chains(segs, tol=1e-9):
    """Segments ``[(a, b)]`` joined end to end into runs (lists of segments)."""
    segs = [(np.asarray(a, float), np.asarray(b, float)) for a, b in segs]
    left = list(range(len(segs))); runs = []
    while left:
        run = [left.pop(0)]
        grown = True
        while grown:
            grown = False
            ends = [segs[run[0]][0], segs[run[0]][1], segs[run[-1]][0], segs[run[-1]][1]]
            for k in list(left):
                a, b = segs[k]
                if any(np.linalg.norm(a - e) < tol or np.linalg.norm(b - e) < tol for e in ends):
                    run.append(k); left.remove(k); grown = True
        runs.append([[segs[k][0].tolist(), segs[k][1].tolist()] for k in run])
    return runs


def _run_length(run):
    return sum(float(np.linalg.norm(np.asarray(b) - np.asarray(a))) for a, b in run)


def open_if_closed(part, candidates, tol=1e-6):
    """A sheet that closes round on itself (a hopper, a tube) has no flat pattern without
    a seam: when its unfolding does not agree, open it along the shortest run of the
    ``candidates`` (3D segments, e.g. the weld) that makes it lie flat. Returns the part
    (unchanged when it already lies flat or no run helps)."""
    rp = MF.report(part)
    if rp["mismatch"] <= tol and not rp["overlaps"]:
        return part
    P = np.asarray(MF.full(part)["points"], float)
    size = float(np.ptp(P, axis=0).max()) or 1.0
    for run in sorted(chains(candidates, 1e-6 * size), key=_run_length):
        q = dict(part); q["seams"] = list(part.get("seams") or []) + run
        r2 = MF.report(q)
        if r2["mismatch"] <= tol and not r2["overlaps"] and r2["pieces"] == 1:
            return q
    return part


def weld_edges(a, b, tol=None):
    """The 3D segments where two parts' borders meet (what a weld joins)."""
    A = MF.full(a); B = MF.full(b)
    PA = np.asarray(A["points"], float); PB = np.asarray(B["points"], float)
    size = float(np.ptp(np.r_[PA, PB], axis=0).max()) or 1.0
    tol = tol if tol is not None else max(1e-6 * size, 2e-6)
    eb = [(PB[i], PB[j]) for i, j in _border(B["tris"])]
    out = []
    for i, j in _border(A["tris"]):
        p, q = PA[i], PA[j]
        for u, v in eb:
            if (np.linalg.norm(p - u) < tol and np.linalg.norm(q - v) < tol) or \
                    (np.linalg.norm(p - v) < tol and np.linalg.norm(q - u) < tol):
                out.append((p, q)); break
    return out


def toggle_seam(part, a, b):
    """The part with the edge a-b opened in the flat pattern, or closed again if it was."""
    q = dict(part)
    segs = list(part.get("seams") or [])
    a = np.asarray(a, float); b = np.asarray(b, float)
    size = float(np.ptp(np.asarray(MF.full(part)["points"], float), axis=0).max()) or 1.0
    tol = 1e-6 * size
    keep = [s for s in segs if not ((np.linalg.norm(np.asarray(s[0]) - a) < tol and np.linalg.norm(np.asarray(s[1]) - b) < tol)
                                    or (np.linalg.norm(np.asarray(s[0]) - b) < tol and np.linalg.norm(np.asarray(s[1]) - a) < tol))]
    if len(keep) == len(segs):
        keep.append([a.tolist(), b.tolist()])
    q["seams"] = keep
    if not keep:
        q.pop("seams", None)
    return q


def plane_quad(P, pl, margin=0.06):
    """A rectangle of the plane round the points ``P`` (for showing the plane): 4 corners."""
    P = np.asarray(P, float)
    n = np.asarray(pl["n"], float); o = np.asarray(pl["o"], float)
    ea = np.cross(n, [1.0, 0.0, 0.0] if abs(n[0]) < 0.9 else [0.0, 1.0, 0.0]); ea /= np.linalg.norm(ea)
    eb = np.cross(n, ea)
    m = margin * max(float(np.ptp(P, axis=0).max()) if len(P) else 1.0, 1e-6)
    a = (P - o) @ ea; b = (P - o) @ eb
    A0, A1, B0, B1 = a.min() - m, a.max() + m, b.min() - m, b.max() + m
    return [o + ea * u + eb * v for u, v in ((A0, B0), (A1, B0), (A1, B1), (A0, B1))]
