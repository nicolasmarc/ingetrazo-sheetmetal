# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""A folded sheet turned into a sheet made from faces, for the tools that work on faces
(symmetry, cut, weld): its middle surface, the bends kept round, each remembered
(``rolls``) so the flat pattern still gets the folded part's own bend allowance.

Ribs, forms (louvres, embosses) and hinge knuckles are solids added on the sheet, not
part of its surface: they are dropped, and said so. Pure Python + numpy, no Qt."""
from __future__ import annotations

import copy
import math

import numpy as np

from . import meshflat as MF
from . import model as M


def lost_features(part):
    """What a folded part has that a sheet from faces cannot keep."""
    out = []
    if any(f.get("ribs") for f in part.get("flanges", [])):
        out.append("ribs")
    if part.get("forms"):
        out.append("forms")
    if part.get("hinges"):
        out.append("hinges")
    return out


def to_surface(part, steps=None):
    """The folded ``part`` as a sheet made from faces (kind ``surface``, side ``mid``)."""
    if part.get("kind") != "folded":
        raise ValueError("not_folded")
    p = copy.deepcopy(part); p["flat"] = False
    vt, loops = M.mid_pieces(p, steps)
    pos = np.asarray(vt.pos, float)
    polys = [[pos[i] for i in lp] for lp in loops]
    q = MF.new_surface(polys, t=float(p["t"]), material=p.get("material", "steel"), k=p.get("k"))
    for key in ("k_mode", "k_table", "rules", "name"):
        if key in p:
            q[key] = copy.deepcopy(p[key])
    q["k"] = float(p.get("k", q["k"]))
    q["r"] = float(p["r"]); q["side"] = "mid"
    pans, bends = M.panels(p)
    rolls = []
    for fid, bd in bends.items():
        par = pans[bd["parent"]]
        nseg = max(2, int(math.ceil(bd["phi"] / (math.pi / 2) * (steps or M.BEND_STEPS_PER_90))))
        A = par.world(bd["a1"]); B = par.world(bd["b1"])
        lines = []
        for j in range(nseg + 1):
            ph = bd["phi"] * j / nseg
            off = bd["d3"] * bd["Rm"] * math.sin(ph) + bd["s"] * bd["n3"] * bd["Rm"] * (1 - math.cos(ph))
            lines.append([(A + off).tolist(), (B + off).tolist()])
        f = M.flange_by_id(p, fid)
        rolls.append({"lines": lines, "phi": float(bd["phi"]), "r": float(f.get("r", p["r"])),
                      "ba": float(bd["ba"])})
    q["rolls"] = rolls
    q["from_folded"] = p
    return q


# --------------------------------------------------------------------------- live symmetry
_VIEWS = {}


def mirror_view(part):
    """A folded sheet with a live symmetry plane (``part["mirror"]``, the kept half on its
    positive side) as what it shows and lays flat: the folded half, still edited with its
    handles, cut at the plane and welded to its mirror image (a sheet from faces, its
    bends exact). Kept while the part does not change."""
    import json
    from . import symmetry as SY
    key = json.dumps(part, sort_keys=True, default=str)
    hit = _VIEWS.get(key)
    if hit is not None:
        return hit
    half = dict(part); pl = half.pop("mirror")
    flat = bool(half.get("flat")); half["flat"] = False
    q = to_surface(half)
    q.pop("from_folded", None)
    P, tris = SY.clip(np.asarray(q["points"], float), q["tris"], pl, 1.0)
    if not tris:
        raise ValueError("mirror_empty")
    q["points"] = np.asarray(P, float).tolist(); q["tris"] = [list(map(int, t)) for t in tris]
    q["mirror"] = pl
    q = SY.open_if_closed(q, SY.mirror_lines(q))
    q["flat"] = flat
    if len(_VIEWS) > 8:
        _VIEWS.clear()
    _VIEWS[key] = q
    return q


def shown(part):
    """What a part shows and lays flat: itself, or its live symmetry's view."""
    if part.get("kind") == "folded" and part.get("mirror"):
        return mirror_view(part)
    return part


def feature_solids(part):
    """The solids put on a folded sheet beside its surface (ribs, hinge knuckles,
    louvres and embosses) — with a live plane: those of the kept half and their mirror
    images. ``(V, F)``."""
    from . import features as FT
    from . import symmetry as SY
    half = dict(part); pl = half.pop("mirror", None); half["flat"] = False
    V, F = [], []
    for RV, RF in (FT.rib_solids(half), FT.hinge_solids(half), FT.form_solids(half)):
        RV = np.asarray(RV, float).reshape(-1, 3)
        if not len(RV):
            continue
        if pl is not None and float(SY.signed(RV.mean(0), pl)) < 0:
            continue                                          # beyond the plane: not shown
        base = len(V); V += RV.tolist(); F += [[i + base for i in f] for f in RF]
        if pl is not None:
            R = SY.reflect(RV, pl)
            base = len(V); V += R.tolist(); F += [[i + base for i in f[::-1]] for f in RF]
    return np.asarray(V, float).reshape(-1, 3), F


def flat_point(view, p3, res=None):
    """Where a 3D point of a sheet from faces lies in its flat pattern (None: not on it)."""
    full = MF.full(view)
    P = np.asarray(full["points"], float)
    if res is None:
        _pts, _tris, res = MF.flat_mesh(full)
    q = np.asarray(p3, float)
    best = None
    for ti, (a, b, c) in enumerate(full["tris"]):
        A, B, C = P[a], P[b], P[c]
        n = np.cross(B - A, C - A); ln = float(np.linalg.norm(n))
        if ln < 1e-18:
            continue
        n /= ln
        d = float((q - A) @ n)
        if best is not None and abs(d) >= best[0]:
            continue
        x = q - d * n
        v0, v1, v2 = B - A, C - A, x - A
        d00, d01, d11 = v0 @ v0, v0 @ v1, v1 @ v1
        d20, d21 = v2 @ v0, v2 @ v1
        den = d00 * d11 - d01 * d01
        if abs(den) < 1e-30:
            continue
        w1 = (d11 * d20 - d01 * d21) / den; w2 = (d00 * d21 - d01 * d20) / den; w0 = 1 - w1 - w2
        if min(w0, w1, w2) < -1e-6:
            continue
        uv = res["uv"][ti]
        best = (abs(d), w0 * np.asarray(uv[0]) + w1 * np.asarray(uv[1]) + w2 * np.asarray(uv[2]))
    return None if best is None else best[1]


def view_marks(part):
    """The louvres, embosses and ribs of a folded sheet with a live plane, in its view's
    flat pattern: ``(forms [(outline 2D, form)], ribs [(a, b)])``, mirror images included."""
    from . import features as FT
    from . import symmetry as SY
    view = mirror_view(part)
    full = MF.full(view)
    _pts, _tris, res = MF.flat_mesh(full)
    half = dict(part); pl = half.pop("mirror"); half["flat"] = False
    pans, bends = M.panels(half)
    forms, ribs = [], []

    def both(pts3):
        out = [pts3]
        out.append([SY.reflect(np.asarray(q, float), pl) for q in pts3])
        return out
    for fm in half.get("forms", []):
        pan = pans.get(int(fm["panel"]))
        if pan is None:
            continue
        Q3 = [pan.world(q) for q in FT.form_outline(fm)]
        if float(SY.signed(np.mean(Q3, axis=0), pl)) < 0:
            continue
        for Q in both(Q3):
            Q2 = [flat_point(view, q, res) for q in Q]
            if all(x is not None for x in Q2):
                forms.append((Q2, fm))
    for f in half.get("flanges", []):
        if not f.get("ribs") or f["id"] not in bends:
            continue
        bd = bends[f["id"]]; par = pans[bd["parent"]]
        A = par.world(bd["a1"]); B = par.world(bd["b1"])
        off = bd["d3"] * bd["Rm"] * math.sin(bd["phi"]) + bd["s"] * bd["n3"] * bd["Rm"] * (1 - math.cos(bd["phi"]))
        for rb in f["ribs"]:
            c = A + (B - A) * float(rb["at"])
            seg = [c, c + off]
            if float(SY.signed(c, pl)) < 0:
                continue
            for s3 in both(seg):
                a2, b2 = flat_point(view, s3[0], res), flat_point(view, s3[1], res)
                if a2 is not None and b2 is not None:
                    ribs.append((a2, b2))
    return forms, ribs
