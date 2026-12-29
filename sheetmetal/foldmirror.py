# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""A folded sheet's live symmetry made final as a folded sheet: the half and its mirror
image as one flange tree, still edited with its handles.

The plane must stand square to the base plate (its normal in the plate's plane). The
plate is cut along the plane's line and completed with its mirror image; on the edges:

* a flange on an edge all on the kept side keeps, and gets its mirror image on the
  mirrored edge (its whole sub-tree, each flange's two ends swapped);
* a flange on an edge the plane crosses square becomes one flange the length of the
  whole edge, its far end made like its kept end (and so on up its sub-tree);
* a flange on an edge all beyond the plane goes (its mirror image replaces it).

Holes, louvres and embosses, corners, notches, ribs and lanced tabs follow. Raises
``ValueError(reason)`` when the tree cannot be mirrored as such (the caller then falls back
on a sheet made from faces). Pure Python + numpy, no Qt."""
from __future__ import annotations

import copy
import math

import numpy as np

from . import model as M

EPS = 1e-9


# --------------------------------------------------------------------------- the plate
def _clip_tagged(poly, s, eps):
    """The polygon's part where ``s >= 0``: vertices with the tag of the edge leaving
    each (an original edge index, or "L" for the cut along the line)."""
    n = len(poly)
    out = []
    for i in range(n):
        j = (i + 1) % n
        pi, pj = np.asarray(poly[i], float), np.asarray(poly[j], float)
        si, sj = s[i], s[j]
        if si >= -eps:
            out.append([pi, i])
        if (si > eps and sj < -eps) or (si < -eps and sj > eps):
            x = pi + (pj - pi) * (si / (si - sj))
            out.append([x, i if si < -eps else "L"])
        elif si > eps and abs(sj) <= eps:
            pass
    # the edge leaving a vertex on the line toward the far side is the cut
    m = len(out)
    for k in range(m):
        p, tag = out[k]
        q = out[(k + 1) % m][0]
        if tag != "L" and abs(_s_of(p, s, poly)) <= eps and abs(_s_of(q, s, poly)) <= eps:
            out[k][1] = "L"
    return out


def _s_of(p, s, poly):
    return _LINE["f"](p)


_LINE = {}


def mirror_plate(poly, f, refl, eps):
    """``(new poly, tags)``: the plate cut by the line (``f(q)`` its signed distance, kept
    side positive) and completed by its mirror image ``refl``; ``tags[k]`` says where new
    edge k comes from: ``(i, "kept" | "mirror" | "merged")``."""
    _LINE["f"] = f
    s = [f(np.asarray(q, float)) for q in poly]
    if max(s) <= eps:
        raise ValueError("mirror_empty")
    C = _clip_tagged(poly, s, eps)
    cuts = [k for k, (_p, t) in enumerate(C) if t == "L"]
    if len(cuts) != 1:
        raise ValueError("plate_cut_twice")
    k0 = cuts[0]
    C = C[k0 + 1:] + C[:k0 + 1]                       # the cut is now the last edge
    pts = [p for p, _t in C]; tags = [t for _p, t in C]
    m = len(pts) - 1                                  # pts[0] and pts[m] are on the line
    # full: pts[0..m], then the mirror of pts[m-1..1]
    F = [np.asarray(p, float) for p in pts]
    T = [(t, "kept") for t in tags[:m]]               # edge k: F[k] -> F[k+1]
    T.append((tags[m - 1], "mirror"))                 # F[m] -> refl(pts[m-1])
    for k in range(m - 1, 0, -1):
        F.append(refl(pts[k]))
        T.append((tags[k - 1], "mirror"))             # refl(pts[k]) -> refl(pts[k-1])
    # the last mirror edge ends at F[0]
    # merge where an edge meets its own mirror image in line (it crossed the line square)

    def straight(a, b, c):
        u, v = b - a, c - b
        return abs(u[0] * v[1] - u[1] * v[0]) <= 1e-9 * max(np.linalg.norm(u) * np.linalg.norm(v), 1e-30) \
            and float(u @ v) > 0
    n = len(F)
    drop = set()
    for k in (0, m):
        a, b, c = F[(k - 1) % n], F[k], F[(k + 1) % n]
        if straight(a, b, c):
            drop.add(k)
    newF, newT = [], []
    for k in range(n):
        if k in drop:
            continue
        newF.append(F[k])
        nxt = (k + 1) % n
        if nxt in drop:
            i, _kind = T[k]
            newT.append((i, "merged"))
        else:
            newT.append(T[k])
    return [q.tolist() for q in newF], newT


# --------------------------------------------------------------------------- flanges
def _swap_ends(f):
    """A flange seen in a mirror: its two ends swap (and so do those of its sub-tree)."""
    for a, b in (("ia", "ib"), ("ea", "eb")):
        f[a], f[b] = f.get(b, 0.0), f.get(a, 0.0)
        for k in (a, b):
            if not f[k]:
                f.pop(k, None)
    if "taper" in f:
        ta, tb = f["taper"]; f["taper"] = [tb, ta]
    for r in f.get("ribs", []) or []:
        r["at"] = 1.0 - float(r["at"])


def _mirror_x(x, w):
    return w - x


def _features_of(part, pid):
    out = {}
    for key in ("holes", "forms", "corners", "notches"):
        out[key] = [h for h in part.get(key, []) if int(h["panel"]) == int(pid)]
    out["lances"] = [f for f in part.get("flanges", []) if f.get("line") is not None and int(f["parent"]) == int(pid)]
    return out


def _panel_edge_len(pan, i):
    a, b = pan.edge(i)
    return float(np.linalg.norm(np.asarray(b) - np.asarray(a)))


class _Builder:
    def __init__(self, part, pans):
        self.src = part; self.pans = pans
        self.out = copy.deepcopy(part)
        self.out["flanges"] = []
        for key in ("holes", "forms", "corners", "notches"):
            self.out[key] = []
        self.out.pop("hinges", None)
        self.next_id = int(part.get("next_id", 1))
        self.lost = set()

    def new_id(self):
        i = self.next_id; self.next_id += 1
        return i

    # copy a panel's features onto a new panel, mapped by ``mapq`` (2D panel coords) and
    # the edge map; ``keep(q)`` says whether a feature at q is kept
    def features(self, pid_src, pid_new, mapq, mirrored, keep, edge_map=None, edge_len=None, mapa=None,
                 on_plane=None):
        """``on_plane(q)``: a feature centred on the plane is its own mirror image — it is
        copied once, not twice."""
        mapa = mapa or (lambda a: math.pi - a)
        if mirrored and on_plane is not None:
            keep0 = keep
            keep = lambda q, k=keep0: k(q) and not on_plane(q)                  # noqa: E731
        feats = _features_of(self.src, pid_src)
        for h in feats["holes"]:
            c = np.asarray(h.get("c", h.get("p", [0, 0])), float)
            if not keep(c):
                continue
            q = copy.deepcopy(h); q["panel"] = pid_new
            if "c" in q:
                q["c"] = mapq(c).tolist()
            if mirrored and "a" in q:
                q["a"] = mapa(float(q["a"]))
            self.out["holes"].append(q)
        for fm in feats["forms"]:
            c = np.asarray(fm["c"], float)
            if not keep(c):
                continue
            q = copy.deepcopy(fm); q["panel"] = pid_new; q["c"] = mapq(c).tolist()
            if mirrored:
                q["a"] = mapa(float(q.get("a", 0.0)))
            self.out["forms"].append(q)
        for nt in feats["notches"]:
            if edge_map is None or int(nt["edge"]) not in edge_map:
                continue
            e_new, flip = edge_map[int(nt["edge"])]
            q = copy.deepcopy(nt); q["panel"] = pid_new; q["edge"] = e_new
            if flip and edge_len is not None:
                q["s"] = edge_len(e_new) - float(nt["s"])
            self.out["notches"].append(q)
        for ln in feats["lances"]:
            a, b = (np.asarray(x, float) for x in ln["line"])
            if not keep((a + b) / 2):
                continue
            q = copy.deepcopy(ln); q["id"] = self.new_id(); q["parent"] = pid_new
            A, B = mapq(a), mapq(b)
            q["line"] = [B.tolist(), A.tolist()] if mirrored else [A.tolist(), B.tolist()]
            self.out["flanges"].append(q)
            old = ln["id"]
            for h in _features_of(self.src, old)["holes"]:   # the tongue's hole goes with it
                hh = copy.deepcopy(h); hh["panel"] = q["id"]
                if mirrored and "c" in hh:
                    w = float(np.linalg.norm(b - a))
                    hh["c"] = [w - float(hh["c"][0]), float(hh["c"][1])]
                self.out["holes"].append(hh)

    def corners(self, pid_src, pid_new, vmap):
        for c in _features_of(self.src, pid_src)["corners"]:
            v = int(c["v"])
            if v not in vmap:
                continue
            q = copy.deepcopy(c); q["panel"] = pid_new; q["v"] = vmap[v]
            if vmap.get("swap") and q.get("kind") == "chamfer":
                q["a"], q["b"] = q["b"], q["a"]
            self.out["corners"].append(q)

    # a whole sub-tree copied (mirrored: ends swapped, coordinates x -> w - x)
    def copy_tree(self, f_src, parent_new, edge_new, mirrored):
        f = copy.deepcopy(f_src)
        f.pop("auto_corner", None)
        fid_new = self.new_id()
        f["id"] = fid_new; f["parent"] = parent_new; f["edge"] = edge_new
        if mirrored:
            _swap_ends(f)
        self.out["flanges"].append(f)
        pan = self.pans[f_src["id"]]
        w = float(np.linalg.norm(np.asarray(pan.attach[1]) - np.asarray(pan.attach[0])))
        if mirrored:
            mapq = lambda q, w=w: np.array([w - q[0], q[1]])               # noqa: E731
            emap = {0: (0, True), 1: (3, True), 2: (2, True), 3: (1, True)}
            vmap = {0: 1, 1: 0, 2: 3, 3: 2, "swap": True}
        else:
            mapq = lambda q: np.asarray(q, float)                           # noqa: E731
            emap = {i: (i, False) for i in range(4)}
            vmap = {i: i for i in range(4)}
        self.features(f_src["id"], fid_new, mapq, mirrored, lambda q: True, emap,
                      lambda e, p=pan: _panel_edge_len(p, e))
        self.corners(f_src["id"], fid_new, vmap)
        for ch in M.children(self.src, f_src["id"]):
            e = int(ch["edge"])
            self.copy_tree(ch, fid_new, emap[e][0] if mirrored else e, mirrored)
        return fid_new

    # a flange the plane crosses square: one flange over the whole edge
    def merge_tree(self, f_src, parent_new, edge_new, pl):
        pan = self.pans[f_src["id"]]
        n = np.asarray(pl["n"], float); o = np.asarray(pl["o"], float)
        nx = float(n @ pan.X); ny = float(n @ pan.Y)
        if abs(abs(nx) - 1.0) > 1e-6 or abs(ny) > 1e-6:
            raise ValueError("flange_slant")
        xL = -float(n @ (pan.O - o)) / nx
        keep_a = nx > 0                                  # x grows toward the kept side: its a-end stays
        w = float(np.linalg.norm(np.asarray(pan.attach[1]) - np.asarray(pan.attach[0])))
        f = copy.deepcopy(f_src)
        f.pop("auto_corner", None)
        fid_new = self.new_id()
        f["id"] = fid_new; f["parent"] = parent_new; f["edge"] = edge_new
        if keep_a:
            f["ib"] = f.get("ia", 0.0); f["eb"] = f.get("ea", 0.0)
            if "taper" in f:
                f["taper"] = [f["taper"][1], f["taper"][1]]
            w_new = 2 * (w - xL); shift = w - w_new
        else:
            f["ia"] = f.get("ib", 0.0); f["ea"] = f.get("eb", 0.0)
            if "taper" in f:
                f["taper"] = [f["taper"][0], f["taper"][0]]
            w_new = 2 * xL; shift = 0.0
        for k in ("ia", "ib", "ea", "eb"):
            if not f.get(k):
                f.pop(k, None)
        if f.get("ribs"):
            ribs = []
            for r in f["ribs"]:
                x = float(r["at"]) * w                   # along a1 -> b1 means x from w down to 0
                xx = w - x
                if (xx > xL) == keep_a:
                    x_new = xx - shift
                    ribs += [{**r, "at": (w_new - x_new) / w_new}, {**r, "at": x_new / w_new}]
            f["ribs"] = ribs
        self.out["flanges"].append(f)

        def to_new(q):
            return np.array([float(q[0]) - shift, float(q[1])])

        tol = 1e-6 * max(w, 1e-3)

        def keep(q):
            return (float(q[0]) - xL) * (1 if keep_a else -1) > -tol

        def on(q):
            return abs(float(q[0]) - xL) <= tol

        self.features(f_src["id"], fid_new, to_new, False, keep)
        self.features(f_src["id"], fid_new, lambda q: np.array([w_new - (float(q[0]) - shift), float(q[1])]),
                      True, keep, on_plane=on)
        kept_side, gone_side = (1, 3) if keep_a else (3, 1)
        vmap_k = {1: 1, 2: 2} if keep_a else {0: 0, 3: 3}
        vmap_m = {1: 0, 2: 3, "swap": True} if keep_a else {0: 1, 3: 2, "swap": True}
        self.corners(f_src["id"], fid_new, vmap_k)
        self.corners(f_src["id"], fid_new, vmap_m)
        for ch in M.children(self.src, f_src["id"]):
            e = int(ch["edge"])
            if e == kept_side:
                self.copy_tree(ch, fid_new, kept_side, False)
                self.copy_tree(ch, fid_new, gone_side, True)
            elif e == 2:
                self.merge_tree(ch, fid_new, 2, pl)
            elif e == gone_side:
                continue
        return fid_new


def bake(part):
    """The folded half with its live plane (``part["mirror"]``) as one folded sheet."""
    if part.get("kind") != "folded" or not part.get("mirror"):
        raise ValueError("not_mirrored")
    pl = part["mirror"]
    half = copy.deepcopy(part); half.pop("mirror", None)
    if half.get("hinges"):
        raise ValueError("hinges")
    pans, _b = M.panels(half)
    base = pans[0]
    n = np.asarray(pl["n"], float); o = np.asarray(pl["o"], float)
    if abs(float(n @ base.N)) > 1e-6:
        raise ValueError("plane_not_square")
    n2 = np.array([float(n @ base.X), float(n @ base.Y)])
    c0 = float(n @ (base.O - o))
    f = lambda q: float(n2 @ np.asarray(q, float)) + c0                        # noqa: E731
    refl = lambda q: np.asarray(q, float) - 2.0 * f(q) * n2                    # noqa: E731
    size = float(np.ptp(np.asarray(base.poly, float), axis=0).max()) or 1.0
    poly, tags = mirror_plate(base.poly, f, refl, 1e-9 * size)
    B = _Builder(half, pans)
    B.out["base"]["poly"] = poly
    # the plate's features: kept ones and their mirror images
    tol = 1e-6 * size
    keep = lambda q: f(q) > -tol                                              # noqa: E731
    on = lambda q: abs(f(q)) <= tol                                           # noqa: E731
    B.features(0, 0, lambda q: np.asarray(q, float), False, keep)
    phi = math.atan2(n2[0], -n2[1])                                           # the line's direction
    B.features(0, 0, refl, True, keep, mapa=lambda a: 2 * phi - a, on_plane=on)
    new_of = {}
    for k, (i, kind) in enumerate(tags):
        if i == "L":
            continue
        new_of.setdefault(int(i), {})[kind] = k
    for fl in M.children(half, 0):
        e = int(fl["edge"])
        where = new_of.get(e, {})
        if "merged" in where:
            B.merge_tree(fl, 0, where["merged"], pl)
        elif "kept" in where and "mirror" in where:
            a, b = base.edge(e)
            if f(a) < -1e-9 * size or f(b) < -1e-9 * size:
                raise ValueError("flange_on_cut_edge")       # a flange on an edge the plane cuts slantwise
            B.copy_tree(fl, 0, where["kept"], False)
            B.copy_tree(fl, 0, where["mirror"], True)
        else:
            continue                                         # beyond the plane: its mirror image replaces it
    # the plate's corners: kept vertices and their mirror images
    for c in _features_of(half, 0)["corners"]:
        v = int(c["v"]); P = np.asarray(base.poly[v], float)
        if f(P) <= 1e-9 * size:
            continue
        for q, sw in ((P, False), (refl(P), True)):
            d = [float(np.linalg.norm(np.asarray(x) - q)) for x in poly]
            k = int(np.argmin(d))
            if d[k] < 1e-9 * size + 1e-12:
                cc = copy.deepcopy(c); cc["v"] = k
                if sw and cc.get("kind") == "chamfer":
                    cc["a"], cc["b"] = cc["b"], cc["a"]
                B.out["corners"].append(cc)
    for key in ("holes", "forms", "corners", "notches"):
        if not B.out[key]:
            B.out.pop(key, None)
    B.out["next_id"] = B.next_id
    B.out.pop("_ref", None)
    return B.out


def mirror_gusset(g_part, pl):
    """A gusset's mirror image: the same plate, its frame reflected."""
    from . import symmetry as SY
    q = copy.deepcopy(g_part); q.pop("mirror", None); q.pop("_ref", None)
    b = q["base"]
    b["origin"] = SY.reflect(np.asarray(b["origin"], float), pl).tolist()
    n = np.asarray(pl["n"], float)
    for k in ("u", "v"):
        d = np.asarray(b[k], float)
        b[k] = (d - 2.0 * float(d @ n) * n).tolist()
    # keep a right-handed frame: swap u and v and the plate's coordinates
    b["u"], b["v"] = b["v"], b["u"]
    b["poly"] = [[float(y), float(x)] for x, y in b["poly"]][::-1]
    if q.get("flanges"):
        raise ValueError("gusset_flanges")
    for h in q.get("holes", []):
        if "c" in h:
            h["c"] = [h["c"][1], h["c"][0]]
    return q
