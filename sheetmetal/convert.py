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
