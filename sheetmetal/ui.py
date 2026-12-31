# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""The Sheet Metal panel and its direct-manipulation tool inside IngeTrazo.

Gestures on a selected sheet part, the SubD way (drag a handle, type the value):

* yellow arrow on a free edge, in the sheet's plane: pull or push the edge
  (base plate: the edge moves; flange: its length changes);
* blue arrows on a free edge, across the sheet: fold a new flange there
  (90°, towards the side dragged), its length following the mouse;
* orange arc on a bend: turn the flange about its bend line (the bend angle);
* after a drag, type a number: the gesture is redone with exactly that value;
* Delete over a bend's arc: take that flange (and what hangs on it) off.

Every gesture is clamped to the sheet-metal rules (minimum flange, angle range);
the handle turns orange and says why when a value is held back.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from . import convert as CV
from . import foldmirror as FMI
from . import cuts as CU
from . import loft as LO
from . import symmetry as SY
from . import meshflat as MF
from . import model as M
from . import features as FT
from . import rules, valuetag
from .icons import icon
from .lang import T

KEY = "sheetmetal"
STEEL_COLOR = (0.70, 0.74, 0.78)


# --------------------------------------------------------------------------- units
def _units():
    try:
        from core import units
        return units
    except Exception:                                        # noqa: BLE001
        return None


def doc_unit() -> str:
    """The document's length unit for the spin boxes (inch forms → in)."""
    u = _units()
    try:
        unit = u.model_unit()
    except Exception:                                        # noqa: BLE001
        return "mm"
    if unit in ("ft-in", "in-frac", "ft-in-frac"):
        return "in"
    return unit if unit in ("m", "cm", "mm", "in", "ft") else "mm"


def to_number(metres: float, unit: str) -> float:
    u = _units()
    try:
        return float(u.length_number(float(metres), unit))
    except Exception:                                        # noqa: BLE001
        return float(metres) * 1000.0


def from_number(number: float, unit: str) -> float:
    u = _units()
    try:
        return float(u.metres_from_number(float(number), unit))
    except Exception:                                        # noqa: BLE001
        return float(number) / 1000.0


def suffix(unit: str) -> str:
    u = _units()
    try:
        s = u.length_suffix(unit)
        return s if s.startswith(" ") else " " + s
    except Exception:                                        # noqa: BLE001
        return " mm"


def fmt_len(metres: float) -> str:
    return valuetag.format_length(metres)


def fmt_fine(metres: float) -> str:
    """A small length (thickness, radius) with enough decimals to read."""
    u = _units()
    try:
        return u.fmt_len_fine(float(metres))
    except Exception:                                        # noqa: BLE001
        return f"{metres * 1000.0:.2f} mm"


def fmt_area(m2: float) -> str:
    u = _units()
    try:
        return u.fmt_area(m2)
    except Exception:                                        # noqa: BLE001
        return f"{m2:.4f} m²"


# --------------------------------------------------------------------------- commands
def _command_base():
    from core.history import Command
    return Command


def merge_coplanar(verts, faces):
    """The faces lying in one plane and touching joined into one face: ``[[outer ring,
    hole rings...], ...]`` (vertex indices). A flat skin cut by holes is then one face with
    its holes, not a fan of triangles — no stray edges in an exported STEP. Where the
    joined outline is not plain (a vertex where it touches itself), the faces stay apart."""
    V = np.asarray(verts, float)
    F = [list(map(int, f)) for f in faces]
    n = len(F)
    if not n:
        return []
    scale = float(np.ptp(V, axis=0).max()) if len(V) else 1.0
    N = np.zeros((n, 3)); d = np.zeros(n)
    for k, f in enumerate(F):
        P = V[f]
        nn = np.cross(P - P.mean(0), np.roll(P, -1, axis=0) - P.mean(0)).sum(0)
        ln = float(np.linalg.norm(nn))
        N[k] = nn / ln if ln > 1e-300 else 0.0
        d[k] = float(N[k] @ P[0])
    par = list(range(n))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]; i = par[i]
        return i
    by = {}
    for k, f in enumerate(F):
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            by.setdefault((min(a, b), max(a, b)), []).append(k)
    tol_d = 1e-9 * max(scale, 1e-9)
    for ks in by.values():
        if len(ks) == 2:
            a, b = ks
            if float(N[a] @ N[b]) > 1 - 1e-10 and abs(d[a] - d[b]) < tol_d:
                ra, rb = find(a), find(b)
                if ra != rb:
                    par[ra] = rb
    groups = {}
    for k in range(n):
        groups.setdefault(find(k), []).append(k)
    out = []
    for ks in groups.values():
        if len(ks) == 1:
            out.append([F[ks[0]]]); continue
        directed = {}
        for k in ks:
            f = F[k]
            for i in range(len(f)):
                e = (f[i], f[(i + 1) % len(f)])
                directed[e] = directed.get(e, 0) + 1
        border = [e for e, c in directed.items() if c == 1 and (e[1], e[0]) not in directed]
        nxt = {}
        ok = True
        for a, b in border:
            if a in nxt:
                ok = False; break
            nxt[a] = b
        loops = []
        if ok:
            seen = set()
            for a0 in list(nxt):
                if a0 in seen:
                    continue
                loop = [a0]; seen.add(a0); a = nxt[a0]
                while a != a0:
                    if a in seen or a not in nxt:
                        ok = False; break
                    loop.append(a); seen.add(a); a = nxt[a]
                if not ok:
                    break
                loops.append(loop)
        if ok and loops:
            nrm = N[ks[0]]
            ea = np.cross(nrm, [1.0, 0, 0] if abs(nrm[0]) < 0.9 else [0, 1.0, 0]); ea /= np.linalg.norm(ea)
            eb = np.cross(nrm, ea)

            def area(lp):
                Q = V[lp]; x = Q @ ea; y = Q @ eb
                return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
            ar = [area(lp) for lp in loops]
            outer = [i for i, a in enumerate(ar) if a > 0]
            if len(outer) == 1 and all(a < 0 for i, a in enumerate(ar) if i != outer[0]):
                o = outer[0]
                out.append([loops[o]] + [lp for i, lp in enumerate(loops) if i != o])
                continue
        out += [[F[k]] for k in ks]
    return out


def mesh_of(verts, faces, crease_deg=30.0):
    """An IngeTrazo mesh: edges between faces closer than ``crease_deg`` are soft (bends
    shade round, the sheet's sharp edges stay drawn). Faces in one plane are one face."""
    try:
        from core.mesh import Mesh
        V = np.asarray(verts, float)
        merged = merge_coplanar(V, faces)
        rings = [r for fc in merged for r in fc]
        m = Mesh()
        m.add_faces_bulk(V[np.concatenate([np.asarray(r, np.int64) for r in rings])],
                         np.array([len(r) for r in rings], np.int64),
                         np.array([len(fc) for fc in merged], np.int64))
        if not m.faces:
            raise ValueError("empty")
    except Exception:                                        # noqa: BLE001
        m = None
    if m is None:
        try:
            from core.history import mesh_from_arrays        # IngeTrazo 0.6.6+
            m = mesh_from_arrays(np.asarray(verts, float), [list(f) for f in faces], smooth=False)
        except ImportError:                                  # older IngeTrazo: face by face
            from core.mesh import Mesh
            from PySide6.QtGui import QVector3D
            m = Mesh()
            V = np.asarray(verts, float)
            for f in faces:
                m.add_face([QVector3D(*map(float, V[i])) for i in f])
    cos_lim = math.cos(math.radians(crease_deg))
    for e in m.edges:
        if len(e.faces) == 2:
            try:
                n0 = e.faces[0].normal(); n1 = e.faces[1].normal()
                if (n0.x() * n1.x() + n0.y() * n1.y() + n0.z() * n1.z()) > cos_lim:
                    e.soft = True
            except Exception:                                # noqa: BLE001
                pass
    return m


def solid_of(part, quick=False):
    """The part's solid. A folded half with a live symmetry: the half cut at the plane and
    welded to its mirror image; ``quick`` (while dragging): the half and its mirror image
    as they are, not cut nor welded."""
    if part.get("kind") == "loft":
        return LO.solid(part)
    if part.get("kind") == "surface":
        return MF.solid(part)
    if part.get("mirror"):
        if quick:
            half = dict(part); pl = half.pop("mirror")
            V, F = M.solid(half)
            V = np.asarray(V, float)
            R = SY.reflect(V, pl)
            return np.r_[V, R], [list(f) for f in F] + [[i + len(V) for i in f[::-1]] for f in F]
        try:
            V, F = MF.solid(CV.mirror_view(part))
            if not part.get("flat"):
                RV, RF = CV.feature_solids(part)
                if len(RV):
                    base = len(V); V = np.r_[np.asarray(V, float), RV]
                    F = list(F) + [[i + base for i in f] for f in RF]
            return V, F
        except ValueError:
            half = dict(part); half.pop("mirror")
            return M.solid(half)
    return M.solid(part)


def build_mesh(part, quick=False):
    V, F = solid_of(part, quick)
    return mesh_of(V, F)


def is_sheet(group) -> bool:
    ext = getattr(group, "ext", None)
    return isinstance(ext, dict) and isinstance(ext.get(KEY), dict)


def part_of(group):
    """The group's sheet part, where the group now is: when the host's Move or Rotate tool
    carried the group (its vertices) since the part was built, the part follows."""
    if not is_sheet(group):
        return None
    return follow(group, group.ext[KEY])


def ref_of(mesh):
    """Four well-spread vertices of a freshly built mesh (indices and positions), to see
    later whether the host moved or turned the group."""
    vs = mesh.vertices
    n = len(vs)
    if n < 4:
        return None
    P = np.array([[v.position.x(), v.position.y(), v.position.z()] for v in vs]) \
        if hasattr(vs[0], "position") else None
    if P is None:
        return None
    i0 = 0
    i1 = int(np.argmax(np.linalg.norm(P - P[i0], axis=1)))
    d = P[i1] - P[i0]; d = d / max(np.linalg.norm(d), 1e-18)
    w = P - P[i0]; off = w - np.outer(w @ d, d)
    i2 = int(np.argmax(np.linalg.norm(off, axis=1)))
    nrm = np.cross(d, P[i2] - P[i0]); nrm = nrm / max(np.linalg.norm(nrm), 1e-18)
    i3 = int(np.argmax(np.abs((P - P[i0]) @ nrm)))
    idx = [i0, i1, i2, i3]
    return {"n": n, "idx": idx, "pts": P[idx].tolist()}


def _kabsch(X, Y):
    """Rotation R and shift t with R·X + t ≈ Y (rows are points); and the largest miss."""
    cx, cy = X.mean(0), Y.mean(0)
    H = (X - cx).T @ (Y - cy)
    U, _S, Vt = np.linalg.svd(H)
    D = np.diag([1.0, 1.0, np.sign(np.linalg.det(Vt.T @ U.T))])
    R = Vt.T @ D @ U.T
    t = cy - R @ cx
    miss = float(np.max(np.linalg.norm((X @ R.T + t) - Y, axis=1)))
    return R, t, miss


def follow(group, part):
    ref = part.get("_ref")
    if not ref:
        return part
    vs = getattr(group.mesh, "vertices", [])
    if len(vs) != ref["n"]:
        return part
    try:
        Y = np.array([[vs[i].position.x(), vs[i].position.y(), vs[i].position.z()] for i in ref["idx"]])
    except Exception:                                        # noqa: BLE001
        return part
    X = np.asarray(ref["pts"], float)
    if float(np.max(np.linalg.norm(X - Y, axis=1))) < 1e-7:
        return part
    R, t, miss = _kabsch(X, Y)
    size = max(float(np.ptp(X, axis=0).max()), 1e-9)
    if miss > 1e-5 * size + 1e-7:
        return part                                          # not a rigid move: leave it
    return transform_part(part, R, t)


def transform_part(part, R, t):
    """A copy of ``part`` moved by the rigid motion x → R·x + t."""
    p = copy.deepcopy(part)
    R = np.asarray(R, float); t = np.asarray(t, float)
    P = lambda q: (R @ np.asarray(q, float) + t).tolist()          # noqa: E731
    D = lambda q: (R @ np.asarray(q, float)).tolist()              # noqa: E731
    kind = p.get("kind")
    if p.get("mirror") and kind != "surface":
        p["mirror"] = {"o": P(p["mirror"]["o"]), "n": D(p["mirror"]["n"])}
    if kind == "folded":
        b = p["base"]
        b["origin"] = P(b["origin"]); b["u"] = D(b["u"]); b["v"] = D(b["v"])
    elif kind == "surface":
        p["points"] = [P(q) for q in p["points"]]
        if p.get("mirror"):
            p["mirror"] = {"o": P(p["mirror"]["o"]), "n": D(p["mirror"]["n"])}
        if p.get("seams"):
            p["seams"] = [[P(a), P(b)] for a, b in p["seams"]]
        if p.get("rolls"):
            for r_ in p["rolls"]:
                r_["lines"] = [[P(a), P(b)] for a, b in r_["lines"]]
        if p.get("from_folded"):
            p["from_folded"] = transform_part(p["from_folded"], R, t)
    elif kind == "loft":
        if "bottom3" not in p:                              # parametric: becomes drawn outlines
            A, _nA, B, _nB = LO.sections(p)
            A = np.delete(A, 0, axis=0)                      # the seam point goes...
            p["bottom3"] = A.tolist(); p["top3"] = B.tolist()
            p["seam"] = len(A) - 1                           # ...its edge is now the last one
        for h in p.get("holes", []):
            h["p3"] = P(h["p3"]); h["ax3"] = D(h["ax3"])
        p["bottom3"] = [P(q) for q in p["bottom3"]]
        p["top3"] = [P(q) for q in p["top3"]]
        p["origin"] = P(p.get("origin", (0, 0, 0)))
    p.pop("_ref", None)
    return p


def make_edit_command(group, part):
    """One undo step: the group gets ``part`` and the mesh rebuilt from it."""
    Command = _command_base()

    class SheetEdit(Command):
        def __init__(self):
            self.group = group
            self.new_mesh = build_mesh(part)
            stored = copy.deepcopy(part); stored["_ref"] = ref_of(self.new_mesh)
            self.new_ext = dict(group.ext or {}); self.new_ext[KEY] = stored
            self.old_ext = group.ext; self.old_mesh = group.mesh

        def do(self, scene):
            self.group.ext = self.new_ext; self.group.mesh = self.new_mesh
            scene.version += 1

        def undo(self, scene):
            self.group.ext = self.old_ext; self.group.mesh = self.old_mesh
            scene.version += 1

    return SheetEdit()


def new_group(part, name):
    from core.group import Group
    mesh = build_mesh(part)
    g = Group(mesh=mesh, name=name)
    stored = copy.deepcopy(part); stored["_ref"] = ref_of(mesh)
    g.ext = {KEY: stored}
    g.material = {"color": STEEL_COLOR}
    return g


# --------------------------------------------------------------------------- tool
class Tool:
    """Handles drawn over a selected sheet part, and the drags on them."""

    ARROW_PX = 46.0
    PICK_PX = 9.0

    def __init__(self, app, panel):
        self.app = app
        self.panel = panel
        self.drag = None          # the gesture in progress
        self.hover = None
        self.last = None          # the last gesture, for typing its value
        self.message = None       # why a value was held back
        self._editor = None
        self.enabled = True
        self.mode = None          # "hole", "gusset", "rib": the next click places them
        self.picked = []          # arrows chosen with Ctrl + click: dragged together
        self.ghost = None         # what that click would place: {"lines", "ok", "text"}
        self.ghost_at = None
        # typed placement dimensions: the one being typed (0 ←, 1 →, 2 ↓, 3 ↑), the digits,
        # the distances fixed so far ({axis: (side, metres)}), the ray the preview froze on
        self.dims = {"target": 0, "buf": "", "locks": {}, "frozen": None}
        self._dim_rects = []
        self.in_view = False                  # the pointer is over the view

    # ---- the part under the tool
    @property
    def vp(self):
        return self.app.viewport

    def group(self):
        try:
            sel = list(self.vp.scene.selection)
        except Exception:                                    # noqa: BLE001
            return None
        groups = [g for g in sel if is_sheet(g)]
        if len(groups) == 1 and len(sel) == 1:
            return groups[0]
        if self.drag is not None:
            return self.drag["group"]
        return None

    def groups(self):
        """Every sheet part in the selection (a box selection may hold other things too)."""
        try:
            sel = list(self.vp.scene.selection)
        except Exception:                                    # noqa: BLE001
            return []
        out = [g for g in sel if is_sheet(g)]
        if not out and self.group() is not None:
            out = [self.group()]
        return out

    def commit_many(self, items):
        items = [(g, self.finish(p)) for g, p in items]
        """Several parts changed in ONE undo step: ``items`` = ``[(group, part)]``."""
        if len(items) == 1:
            return self.commit(*items[0])
        Command = _command_base()
        cmds = [make_edit_command(g, p) for g, p in items]

        class Many(Command):
            def do(self, scene):
                for c in cmds:
                    c.do(scene)

            def undo(self, scene):
                for c in reversed(cmds):
                    c.undo(scene)

        cmd = Many()
        if not self.vp.history.execute(cmd):
            return None
        try:
            self.vp.notify_scene_changed()
        except Exception:                                    # noqa: BLE001
            pass
        self.vp.update()
        return cmd

    @staticmethod
    def world(group, p):
        xf = getattr(group, "xform", None)
        p = np.asarray(p, float)
        if xf is None:
            return p
        from PySide6.QtGui import QVector3D
        q = xf.map(QVector3D(*map(float, p)))
        return np.array([q.x(), q.y(), q.z()])

    @staticmethod
    def world_dir(group, d):
        xf = getattr(group, "xform", None)
        d = np.asarray(d, float)
        if xf is None:
            return d
        from PySide6.QtGui import QVector3D
        q = xf.mapVector(QVector3D(*map(float, d)))
        v = np.array([q.x(), q.y(), q.z()])
        return v / max(np.linalg.norm(v), 1e-18)

    def px(self, pts):
        pts = np.atleast_2d(np.asarray(pts, float))
        x, y, front = self.app.world_to_pixels(pts)
        return np.c_[x, y], np.asarray(front, bool)

    def world_per_px(self, p):
        """Metres per pixel at the point ``p`` (for handles of a steady screen size)."""
        o = np.asarray(p, float)
        a, _f = self.px([o])
        try:
            r = self.ray_at(float(a[0, 0]) + 50.0, float(a[0, 1]))
            r0 = self.ray_at(float(a[0, 0]), float(a[0, 1]))
        except Exception:                                    # noqa: BLE001
            r = r0 = None
        if not r or not r0:
            return 0.001
        o0, d0 = np.asarray(r0[0]), np.asarray(r0[1])
        o1, d1 = np.asarray(r[0]), np.asarray(r[1])
        dist = np.dot(o - o0, d0)
        q0 = o0 + d0 * dist; q1 = o1 + d1 * (np.dot(o - o1, d1))
        return max(float(np.linalg.norm(q1 - q0)) / 50.0, 1e-6)

    # ---- handles
    def host_free(self):
        """The host's own tool leaves the sheet to us: only with Select (or no tool) do the
        handles show and take clicks; with Move, Rotate, a drawing tool… they step aside."""
        vp = self.vp
        tool = getattr(vp, "active_tool", None) if vp is not None else None
        if tool is None:
            return True
        return getattr(tool, "name", "") in ("Select", "Lasso Select") or \
            type(tool).__name__ in ("SelectTool", "LassoSelectTool")

    def handles(self, group=None):
        g = group or self.group()
        if g is None or not self.enabled or not self.host_free():
            return []
        part = part_of(g)
        if part is None or part.get("flat") or part.get("kind") != "folded":
            return []
        out = []
        pans, bends = M.panels(part)
        for pid, pan in pans.items():
            free = M.free_edges(part, pid)
            for i in free:
                a, b = pan.edge(i)
                if pid != 0 and i in (1, 3):                 # a flange's side: narrower / longer
                    mid = pan.world((a + b) / 2)
                    e2 = (b - a) / np.linalg.norm(b - a); o2 = np.array([e2[1], -e2[0]])
                    d = o2[0] * pan.X + o2[1] * pan.Y
                    out.append({"kind": "side", "pid": pid, "edge": i, "end": "a" if i == 1 else "b",
                                "o": self.world(g, mid), "dir": self.world_dir(g, d), "color": "#e0b000"})
                    far = pan.world(a + (b - a) * (0.8 if i == 1 else 0.2))      # near the far end
                    Nn = self.world_dir(g, pan.N)
                    for sg in (1.0, -1.0):
                        out.append({"kind": "fold", "pid": pid, "edge": i, "o": self.world(g, far),
                                    "dir": Nn * sg, "sign": sg, "color": "#2f7de1"})
                    continue
                mid = pan.world((a + b) / 2)
                e2 = (b - a) / np.linalg.norm(b - a); o2 = np.array([e2[1], -e2[0]])
                d = o2[0] * pan.X + o2[1] * pan.Y
                M0 = self.world(g, mid); D = self.world_dir(g, d); Nn = self.world_dir(g, pan.N)
                out.append({"kind": "pull", "pid": pid, "edge": i, "o": M0, "dir": D, "color": "#e0b000"})
                out.append({"kind": "fold", "pid": pid, "edge": i, "o": M0, "dir": Nn, "sign": 1.0,
                            "color": "#2f7de1"})
                out.append({"kind": "fold", "pid": pid, "edge": i, "o": M0, "dir": -Nn, "sign": -1.0,
                            "color": "#2f7de1"})
        base = pans[0]
        for k, _fin, _fout in M.corners(part, 0):
            q = np.asarray(base.poly[k], float)
            out.append({"kind": "corner", "pid": 0, "vertex": k,
                        "o": self.world(g, base.world(q) + base.N * float(part["t"])),
                        "color": "#8e44ad"})
        poly = np.asarray(base.poly, float); cen = poly.mean(0)
        far = int(np.argmax(np.linalg.norm(poly - cen, axis=1)))
        dir2 = poly[far] - cen; dist = float(np.linalg.norm(dir2))
        d3 = (dir2[0] * base.X + dir2[1] * base.Y) / max(dist, 1e-12)
        out.append({"kind": "scale", "pid": 0, "o": self.world(g, base.world(poly[far])),
                    "dir": self.world_dir(g, d3), "dist": dist, "color": "#2b8a3e"})
        for fid, bd in bends.items():
            if M.flange_by_id(part, fid).get("kind") == "hem":
                continue                                     # a hem keeps its own angle
            par = pans[bd["parent"]]
            midE = par.world((bd["a1"] + bd["b1"]) / 2)
            ph = bd["phi"] / 2
            arc_mid = midE + bd["d3"] * bd["Rm"] * math.sin(ph) + bd["s"] * bd["n3"] * bd["Rm"] * (1 - math.cos(ph))
            centre = midE + bd["s"] * bd["n3"] * bd["Rm"]
            out.append({"kind": "angle", "fid": fid, "o": self.world(g, arc_mid),
                        "centre": self.world(g, centre), "axis": self.world_dir(g, bd["e3"]),
                        "d": self.world_dir(g, bd["d3"]), "n": self.world_dir(g, bd["n3"]),
                        "s": bd["s"], "color": "#e88c14"})
        if part.get("mirror"):                           # what lies beyond the plane is not shown
            pl = part["mirror"]
            out = [h for h in out if float(SY.signed(np.asarray(h["o"], float), pl)) > -1e-6]
        return out

    def _screen(self, h):
        """Screen geometry of a handle: ``(base, tip)`` pixels (arrows) or ``centre`` (arcs)."""
        if h["kind"] in ("angle", "corner"):
            p, f = self.px([h["o"]])
            return p[0], None, bool(f[0])
        L = self.ARROW_PX * self.world_per_px(h["o"])
        base = h["o"] + h["dir"] * L * 0.15
        tip = h["o"] + h["dir"] * L
        p, f = self.px([base, tip])
        return p[0], p[1], bool(f[0] and f[1])

    def handle_at(self, pos):
        x, y = float(pos.x()), float(pos.y())
        best, bd = None, self.PICK_PX
        for h in self.handles():
            a, b, front = self._screen(h)
            if not front:
                continue
            if b is None:
                dist = math.hypot(x - a[0], y - a[1]) - 4
            else:
                ab = b - a; t = np.clip(np.dot([x - a[0], y - a[1]], ab) / max(np.dot(ab, ab), 1e-9), 0, 1)
                q = a + ab * t
                dist = math.hypot(x - q[0], y - q[1])
            if dist < bd:
                best, bd = h, dist
        return best

    # ---- drag maths
    def ray_at(self, x, y):
        """``(origin, direction)`` through a view pixel (public call in 0.6.6+, else the
        viewport's own)."""
        if hasattr(self.app, "pixel_to_ray"):
            r = self.app.pixel_to_ray(float(x), float(y))
            if not r:
                return None
            return np.asarray(r[0], float), np.asarray(r[1], float)
        o, d = self.vp._pixel_to_ray(float(x), float(y))
        if o is None or d is None:
            return None
        return (np.array([o.x(), o.y(), o.z()]), np.array([d.x(), d.y(), d.z()]))

    def _ray(self, pos):
        r = self.ray_at(pos.x(), pos.y())
        if not r:
            return None, None
        return r

    @staticmethod
    def _line_param(o, u, P, D):
        """Parameter along the line P + s·D closest to the ray o + λu."""
        w = o - P
        b = float(np.dot(u, D))
        den = 1.0 - b * b
        if den < 1e-9:
            return None
        return (float(np.dot(w, D)) - b * float(np.dot(w, u))) / den

    def _angle_at(self, h, pos):
        o, u = self._ray(pos)
        if o is None:
            return None
        ax = h["axis"]; c = h["centre"]
        den = float(np.dot(u, ax))
        if abs(den) < 1e-6:
            return None
        lam = float(np.dot(c - o, ax)) / den
        q = o + u * lam - c
        # angle measured in the plane (d, s·n) from the radius pointing back at the edge
        x = float(np.dot(q, -h["s"] * h["n"]))
        y = float(np.dot(q, h["d"]))
        return math.atan2(y, x)

    def _value(self, pos):
        dr = self.drag; h = dr["h"]
        if h["kind"] == "angle":
            a = self._angle_at(h, pos)
            if a is None:
                return None
            return dr["start_value"] + (a - dr["start_angle"]) * h["s"]
        o, u = self._ray(pos)
        if o is None:
            return None
        s = self._line_param(o, u, h["o"], h["dir"])
        if s is None:
            return None
        part = dr["part"]
        if h["kind"] == "scale":
            return max((h["dist"] + s - dr["grab"]) / max(h["dist"], 1e-12), 1e-3)
        if h["kind"] == "side":
            return M.side_offset(part, h["pid"], h["end"]) + s - dr["grab"]
        if h["kind"] == "fold":
            return s - (float(part["r"]) + float(part["t"]) / 2.0)
        if h["pid"] != 0:
            return float(M.flange_by_id(part, h["pid"])["length"]) + s - dr["grab"]
        return s - dr["grab"]

    def apply(self, part, h, value):
        """The part after the gesture ``h`` with ``value``, the value kept and why it was held.

        ``value``: the base edge's move (pull on the base), the flange's straight
        length (pull on a flange, or a new fold), the bend angle (arc)."""
        why = None
        if h["kind"] == "pull" and h.get("set"):
            p = part
            L, why = rules.clamp_length(part, value)
            for pid, e in h["set"]:
                if pid == 0:
                    p = M.move_base_edge(p, e, value)
                else:
                    p = M.set_flange(p, pid, length=L)
            if any(pid == 0 for pid, _e in h["set"]):
                lens = [M.edge_length(p, 0, i) for i in range(len(p["base"]["poly"]))]
                if min(lens) < rules.min_flange(part) or M._signed_area(p["base"]["poly"]) <= 0:
                    return None, value, ("edge_min", rules.min_flange(part))
            return p, (value if all(pid == 0 for pid, _e in h["set"]) else L), why
        if h["kind"] == "fold" and h.get("set"):
            L, why = rules.clamp_length(part, value)
            return M.fold_set(part, h["set"], (h["pid"], h["edge"], h["sign"]), math.pi / 2, L,
                              signs=h.get("signs")), L, why
        if h["kind"] == "pull":
            if h["pid"] == 0:
                p = part
                for e in (range(len(part["base"]["poly"])) if h.get("all") else [h["edge"]]):
                    p = M.move_base_edge(p, e, value)
                lens = [M.edge_length(p, 0, i) for i in range(len(p["base"]["poly"]))]
                if min(lens) < rules.min_flange(part) or M._signed_area(p["base"]["poly"]) <= 0:
                    return None, value, ("edge_min", rules.min_flange(part))
                return p, value, None
            L, why = rules.clamp_length(part, value)
            if h.get("all"):                                 # every wall beside it the same
                p = part
                for f in M.siblings(part, h["pid"]):
                    p = M.set_flange(p, f["id"], length=L)
                return p, L, why
            return M.set_flange(part, h["pid"], length=L), L, why
        if h["kind"] == "fold":
            L, why = rules.clamp_length(part, value)
            if h.get("all"):
                corner = "miter"
                try:
                    corner = self.panel.lip_corner.currentData() or "miter"
                except Exception:                            # noqa: BLE001
                    pass
                return M.fold_all(part, h["pid"], h["edge"], h["sign"] * math.pi / 2, L, corner), L, why
            p, _fid = M.add_flange_auto(part, h["pid"], h["edge"], h["sign"] * math.pi / 2, L)
            return p, L, why
        if h["kind"] == "side":
            lo = rules.min_flange(part)
            f = M.flange_by_id(part, h["pid"])
            other = "b" if h["end"] == "a" else "a"
            pans, _ = M.panels(part)
            a, b = pans[f["parent"]].edge(f["edge"])
            edge = float(np.linalg.norm(b - a))
            room = edge - max(-M.side_offset(part, h["pid"], other), 0.0) - lo
            off = value
            if -off > room:
                off, why = -room, ("width_min", lo)
            return M.set_side(part, h["pid"], h["end"], off), off, why
        if h["kind"] == "scale":
            lo = rules.min_flange(part)
            lens = [M.edge_length(part, 0, i) for i in range(len(part["base"]["poly"]))]
            lens += [float(f["length"]) for f in part["flanges"]]
            fmin = lo / max(min(lens), 1e-12)
            fac = float(value)
            if fac < fmin:
                fac, why = fmin, ("flange_min", lo)
            return M.scale(part, fac), fac, why
        if h["kind"] == "angle":
            f = M.flange_by_id(part, h["fid"])
            sgn = 1.0 if float(f["angle"]) >= 0 else -1.0
            a = abs(value)
            deg = math.degrees(a)
            snap = round(deg / 15.0) * 15.0
            deg = snap if abs(deg - snap) < 2.0 else round(deg)
            ang, why = rules.clamp_angle(sgn * math.radians(deg))
            return M.set_flange(part, h["fid"], angle=ang), abs(ang), why
        return None, value, None

    def value_kind(self, h):
        return {"angle": "angle", "scale": "scale"}.get(h["kind"], "length")

    # ---- events
    def press(self, ev):
        from PySide6.QtCore import Qt
        if ev.button() != Qt.LeftButton:
            return False
        if self.mode is not None:
            x, y = float(ev.position().x()), float(ev.position().y())
            for k, x0, y0, x1, y1 in self._dim_rects:
                if x0 <= x <= x1 and y0 <= y <= y1:       # a dimension of the label: type it
                    self.dims["target"] = k; self.dims["buf"] = ""
                    if self.dims["frozen"] is None:
                        self.dims["frozen"] = getattr(self, "last_ray", None)
                    self.vp.update()
                    return True
            if self.dims["frozen"] is not None:            # placed where the dimensions say
                o, u = self.dims["frozen"]
            else:
                o, u = self._ray(ev.position())
                if o is None:
                    return False
            self.panel.pick(np.asarray(o, float), np.asarray(u, float))
            self.end_dims()
            self.ghost = None
            self.vp.update()
            return True
        h = self.handle_at(ev.position())
        if h is None:
            if self.picked:
                self.picked = []; self.vp.update()
            return False
        if h["kind"] in ("fold", "pull") and (ev.modifiers() & Qt.ControlModifier):
            # a fold arrow is picked with its side: Ctrl + click the other arrow of the same
            # edge to fold that edge the other way, the same arrow again to drop it
            key = (h["kind"], h["pid"], h["edge"])
            same = [x for x in self.picked if (x["kind"], x["pid"], x["edge"]) == key]
            self.picked = [x for x in self.picked if x["kind"] == h["kind"]
                           and (x["kind"], x["pid"], x["edge"]) != key]
            if not same or (h["kind"] == "fold" and same[0].get("sign") != h.get("sign")):
                self.picked.append(h)
            self.vp.update()
            return True
        chosen = [x for x in self.picked if x["kind"] == h["kind"]]
        in_set = h["kind"] in ("fold", "pull") and any(
            (x["pid"], x["edge"]) == (h["pid"], h["edge"]) for x in chosen)
        if not in_set:
            self.picked = []
        g = self.group()
        part = copy.deepcopy(part_of(g))
        self.close_editor()
        if h["kind"] == "corner":
            ok, why = M.can_join(part, 0, h["vertex"])
            if not ok:
                self.message = (why, None); self.last = None
                self.vp.update()
                return True
            cur = M.joint_of(part, 0, h["vertex"])
            nxt = M.JOINTS[(M.JOINTS.index(cur) + 1) % len(M.JOINTS)]
            self.message = None
            self.commit(g, M.set_joint(part, 0, h["vertex"], nxt))
            self.last = None
            self.panel.refresh()
            return True
        dr = {"h": h, "group": g, "part": part, "old_mesh": g.mesh, "value": 0.0, "new": None}
        self.drag = dr
        if h["kind"] == "angle":
            f = M.flange_by_id(part, h["fid"])
            dr["start_value"] = abs(float(f["angle"]))
            dr["start_angle"] = self._angle_at(h, ev.position()) or 0.0
            dr["value"] = dr["start_value"]
        else:
            o, u = self._ray(ev.position())
            s = self._line_param(o, u, h["o"], h["dir"]) if o is not None else None
            dr["grab"] = s if s is not None else 0.0
            if h["kind"] == "fold":
                dr["grab"] = 0.0                              # the length is measured from the edge
            if h["kind"] in ("fold", "pull"):
                dr["h"] = dict(h, all=bool(ev.modifiers() & Qt.ShiftModifier))
                if in_set and len(chosen) > 1:
                    dr["h"]["set"] = [(x["pid"], x["edge"]) for x in chosen]
                    if h["kind"] == "fold":                  # each edge folds the side it was picked
                        dr["h"]["signs"] = [x.get("sign", 1) for x in chosen]
        self.message = None
        return True

    def move(self, ev):
        if self.mode is not None:
            self.take_keys()
            if self.dims["frozen"] is not None:               # typing: the preview stays put
                return False
            o, u = self._ray(ev.position())
            self.last_ray = (np.asarray(o, float), np.asarray(u, float)) if o is not None else None
            try:
                self.ghost = self.panel.ghost(*self.last_ray) if o is not None else None
            except Exception:                                # noqa: BLE001 — a preview never breaks the tool
                self.ghost = None
            self.ghost_at = (float(ev.position().x()), float(ev.position().y()))
            self.vp.update()
            return False
        if self.drag is None:
            h = self.handle_at(ev.position())
            if (h is None) != (self.hover is None) or (h and self.hover and h["kind"] != self.hover["kind"]):
                self.hover = h
                self.vp.update()
            else:
                self.hover = h
            return False
        from PySide6.QtCore import Qt
        if self.drag["h"]["kind"] in ("fold", "pull") and not self.drag["h"].get("set"):
            self.drag["h"] = dict(self.drag["h"], all=bool(ev.modifiers() & Qt.ShiftModifier))
        v = self._value(ev.position())
        if v is None:
            return True
        self.preview(v)
        return True

    def preview(self, v):
        dr = self.drag
        p, shown, why = self.apply(dr["part"], dr["h"], v)
        if p is None:
            self.message = why
            self.vp.update()
            return
        p = self.finish(p)
        dr["new"] = p; dr["value"] = shown
        if why is None:
            hits = M.collisions(p)
            if hits:
                why = ("collision", hits[0])
        self.message = why
        try:
            dr["group"].mesh = build_mesh(p, quick=True)
            self.vp.scene.version += 1
        except Exception:                                    # noqa: BLE001
            pass
        self.vp.update()

    def release(self, ev):
        if self.drag is None:
            return False
        dr = self.drag; self.drag = None
        g = dr["group"]; g.mesh = dr["old_mesh"]
        self.vp.scene.version += 1
        if dr["new"] is None:
            self.vp.update()
            return True
        cmd = self.commit(g, dr["new"])
        self.last = {"h": dr["h"], "part": dr["part"], "group": g, "cmd": cmd,
                     "value": dr["value"], "kind": self.value_kind(dr["h"])}
        self.panel.refresh()
        return True

    def cancel(self):
        if self.drag is None:
            return False
        dr = self.drag; self.drag = None
        dr["group"].mesh = dr["old_mesh"]; self.vp.scene.version += 1
        self.message = None
        self.vp.update()
        return True

    DIM_MODES = ("hole", "form", "gusset", "rib", "corner", "notch", "lance", "mirror", "cut")

    def take_keys(self):
        """With a placing tool armed and the pointer over the view, what is typed goes to
        its dimensions, wherever the keyboard was (the panel's button, a field)."""
        from PySide6.QtCore import Qt
        vp = self.vp
        if self.mode in self.DIM_MODES and vp is not None and not vp.hasFocus():
            win = vp.window()
            if win is not None and not win.isActiveWindow():
                win.activateWindow()                         # a floating toolbar had the keyboard
            vp.setFocus(Qt.OtherFocusReason)

    def end_dims(self):
        self.dims = {"target": 0, "buf": "", "locks": {}, "frozen": None, "vals": {}}
        self._dim_rects = []

    def refresh_ghost(self):
        ray = self.dims["frozen"] or getattr(self, "last_ray", None)
        if ray is None:
            return
        try:
            self.ghost = self.panel.ghost(*ray)
        except Exception:                                    # noqa: BLE001
            self.ghost = None
        self.vp.update()

    def dim_key(self, ev):
        """Typing a placement dimension: digits, Tab to the next one, Enter to fix it (Enter
        again, nothing typed: place), Backspace, Esc to drop what was typed. True if used."""
        from PySide6.QtCore import Qt
        if self.mode not in self.DIM_MODES or not (self.ghost and self.ghost.get("dims")):
            return False
        d = self.dims
        k = ev.key(); txt = ev.text()
        if k in (Qt.Key_Tab, Qt.Key_Backtab):
            if d["frozen"] is None:
                d["frozen"] = getattr(self, "last_ray", None)
            nd = len(self.ghost["dims"])
            d["target"] = (d["target"] + (nd - 1 if k == Qt.Key_Backtab else 1)) % nd
            d["buf"] = ""
            self.vp.update(); return True
        if txt and (txt.isdigit() or txt in ".,-"):
            if d["frozen"] is None:
                d["frozen"] = getattr(self, "last_ray", None)
            d["buf"] += "." if txt == "," else txt
            self.vp.update(); return True
        if k == Qt.Key_Backspace and d["buf"]:
            d["buf"] = d["buf"][:-1]; self.vp.update(); return True
        if k in (Qt.Key_Return, Qt.Key_Enter):
            if d["buf"]:
                try:
                    v = from_number(float(d["buf"]), doc_unit())
                except ValueError:
                    d["buf"] = ""; self.vp.update(); return True
                nd = len(self.ghost["dims"])
                if self.ghost.get("dim_labels"):              # sizes (a chamfer, a radius): one each
                    d.setdefault("vals", {})[d["target"]] = v
                    d["buf"] = ""
                    d["target"] = (d["target"] + 1) % nd
                    self.refresh_ghost()
                    return True
                axis = 0 if d["target"] < 2 else 1
                d["locks"][axis] = ("lo" if d["target"] % 2 == 0 else "hi", v)
                d["buf"] = ""
                d["target"] = (d["target"] + 2) % nd         # on to the other direction
                self.refresh_ghost()
                return True
            if d["frozen"] is not None or d["locks"] or d.get("vals"):
                ray = d["frozen"] or getattr(self, "last_ray", None)
                if ray is not None:
                    self.panel.pick(*ray)
                self.end_dims(); self.ghost = None; self.vp.update()
                return True
            return False
        if k == Qt.Key_Escape and (d["buf"] or d["locks"] or d.get("vals") or d["frozen"] is not None):
            self.end_dims(); self.refresh_ghost()
            return True
        return False

    def corner_mode(self):
        try:
            return self.panel.lip_corner.currentData() or "miter"
        except Exception:                                    # noqa: BLE001
            return "miter"

    def finish(self, part):
        """Every edit ends here: lips meeting in a corner get their cut."""
        return M.auto_corners(part, self.corner_mode()) if part and part.get("kind") == "folded" else part

    def commit(self, group, part):
        part = self.finish(part)
        cmd = make_edit_command(group, part)
        hist = self.vp.history
        if not hist.execute(cmd):
            return None
        try:
            self.vp.notify_scene_changed()
        except Exception:                                    # noqa: BLE001
            pass
        self.vp.update()
        return cmd

    # ---- typing the value
    def tag_wants_key(self, ev):
        if self.last is None or self.drag is not None:
            return False
        txt = ev.text() or ""
        return len(txt) == 1 and txt in valuetag.START_CHARS and self.group() is self.last["group"]

    def open_editor(self, first=None):
        last = self.last
        if last is None:
            return
        a, b, _f = self._screen(last["h"])
        pos = b if b is not None else a
        kind = last["kind"]

        def done(val):
            self._editor = None
            if val is None:
                return
            self.retype(val)

        parser = None
        if kind == "scale":
            size = max(M.edge_length(last["part"], 0, i) for i in range(len(last["part"]["base"]["poly"])))
            parser = lambda text: valuetag.parse_scale(text, size)          # noqa: E731
        ed = valuetag.make_editor(self.vp, kind, last["value"], first, done, parser=parser)
        ed.move(int(pos[0]) + 14, int(pos[1]) - 12)
        ed.show(); ed.setFocus()
        self._editor = ed

    def close_editor(self):
        if self._editor is not None:
            try:
                self._editor.hide()
            except Exception:                                # noqa: BLE001
                pass
            self._editor = None

    def retype(self, val):
        last = self.last
        hist = self.vp.history
        if last["cmd"] is not None and hist.undo_stack and hist.undo_stack[-1] is last["cmd"]:
            hist.undo()
        h = last["h"]
        if h["kind"] == "angle":
            val = abs(val)
        p, shown, why = self.apply(last["part"], h, val)
        self.message = why
        if p is None:
            self.vp.update()
            return
        last["cmd"] = self.commit(last["group"], p)
        last["value"] = shown
        self.panel.refresh()

    def delete_hovered(self):
        h = self.hover
        g = self.group()
        if h is None or h["kind"] != "angle" or g is None:
            return False
        self.commit(g, M.remove_flange(part_of(g), h["fid"]))
        self.hover = None; self.last = None
        self.panel.refresh()
        return True

    # ---- drawing
    def _paint_ghost(self, p):
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QFont, QPen, QPolygonF
        gh = self.ghost
        if self.mode is None or not gh:
            return
        col = QColor("#1c7ed6") if gh.get("ok", True) else QColor("#e03131")
        fill = QColor(col); fill.setAlpha(60)
        p.setRenderHint(p.RenderHint.Antialiasing)
        for poly in gh.get("lines", []):
            q, f = self.px(poly)
            if not f.all():
                continue
            pen = QPen(col, 2.0)
            p.setPen(pen); p.setBrush(fill if gh.get("fill", True) else Qt.NoBrush)
            p.drawPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in q]))
        txt = gh.get("text")
        dims = gh.get("dims")
        self._dim_rects = []
        if dims is not None:
            d = self.dims
            parts = []
            names = gh.get("dim_labels") or ("←", "→", "↓", "↑")
            for k, (arrow, val) in enumerate(zip(names, dims)):
                if gh.get("dim_labels"):
                    fixed = k in d.get("vals", {})
                else:
                    axis = 0 if k < 2 else 1
                    lock = d["locks"].get(axis)
                    fixed = lock is not None and lock[0] == ("lo" if k % 2 == 0 else "hi")
                if k == d["target"] and d["buf"]:
                    s_ = f"{arrow} {d['buf']}▏"
                else:
                    s_ = f"{arrow} {fmt_len(val)}" + (" ■" if fixed else "")
                parts.append((k, s_, k == d["target"] and (d["frozen"] is not None or d["buf"])))
            gh = dict(gh); gh["_parts"] = parts
            hint = T("Type a dimension · Tab: next · Enter: fix it, Enter again: place")
            txt = (txt or "") + "\n" + "\u2003" * 0 + "{dims}" + "\n" + hint
        if txt and not self.ghost_at and gh.get("lines"):
            q, f = self.px([np.mean(np.asarray(gh["lines"][0], float), axis=0)])
            if f.all():
                self.ghost_at = (float(q[0][0]), float(q[0][1]))
        if txt and self.ghost_at:
            f = QFont(); f.setPointSize(10); p.setFont(f); fm = p.fontMetrics()
            lines = txt.split("\n")
            seg_w = sum(fm.horizontalAdvance(sg) + 14 for _k, sg, _a in gh.get("_parts", [])) if gh.get("_parts") else 0
            w = max([fm.horizontalAdvance(x) for x in lines if x != "{dims}"] + [seg_w]) + 16
            h = 18 * len(lines) + 8
            x0 = min(self.ghost_at[0] + 18, self.vp.width() - w - 6)
            y0 = min(self.ghost_at[1] + 18, self.vp.height() - h - 6)
            r = QRectF(max(x0, 6), max(y0, 6), w, h)
            p.setPen(Qt.NoPen); p.setBrush(QColor(255, 255, 255, 235)); p.drawRoundedRect(r, 5, 5)
            p.setPen(col)
            for k, x in enumerate(lines):
                yb = r.top() + 18 + 18 * k
                if x == "{dims}" and gh.get("_parts"):
                    xx = r.left() + 8
                    for kk, seg, active in gh["_parts"]:
                        wseg = fm.horizontalAdvance(seg)
                        box = QRectF(xx - 3, yb - 14, wseg + 6, 18)
                        if active:
                            p.setPen(Qt.NoPen); p.setBrush(QColor(col.red(), col.green(), col.blue(), 45))
                            p.drawRoundedRect(box, 3, 3)
                        p.setPen(col); p.drawText(QPointF(xx, yb), seg)
                        self._dim_rects.append((kk, box.left(), box.top(), box.right(), box.bottom()))
                        xx += wseg + 14
                    continue
                if gh.get("_parts") and k == len(lines) - 1:
                    p.setPen(QColor(110, 110, 110))
                p.drawText(QPointF(r.left() + 8, yb), x)

    def paint(self, vp, p):
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QFont, QPen, QPolygonF
        self._paint_ghost(p)
        try:
            self._paint_planes(p)
        except Exception:                                    # noqa: BLE001 — drawing never breaks the view
            pass
        g = self.group()
        if g is None:
            return
        part = part_of(g)
        p.setRenderHint(p.RenderHint.Antialiasing)
        if part.get("flat"):
            self._paint_flat_lines(g, part, p)
        elif part.get("kind") == "surface":
            self._paint_side_arrows(g, part, p)
            if part.get("mirror"):
                from PySide6.QtCore import QPointF
                from PySide6.QtGui import QColor, QPen
                from PySide6.QtCore import Qt as _Qt
                pen = QPen(QColor("#7048e8"), 1.6); pen.setStyle(_Qt.DashDotLine); p.setPen(pen)
                for q0, q1 in SY.mirror_lines(part):
                    xy, fr = self.px([q0, q1])
                    if fr[0] and fr[1]:
                        p.drawLine(QPointF(*xy[0]), QPointF(*xy[1]))
            if part.get("seams"):
                from PySide6.QtCore import QPointF
                from PySide6.QtGui import QColor, QPen
                p.setPen(QPen(QColor("#e8590c"), 2.6))
                for q0, q1 in part["seams"]:
                    xy, fr = self.px([q0, q1])
                    if fr[0] and fr[1]:
                        p.drawLine(QPointF(*xy[0]), QPointF(*xy[1]))
        picks = {(x["kind"], x["pid"], x["edge"], x.get("sign") if x["kind"] == "fold" else None)
                 for x in self.picked}
        for h in self.handles(g):
            a, b, front = self._screen(h)
            if not front:
                continue
            hk = (h.get("kind"), h.get("pid"), h.get("edge"), h.get("sign") if h.get("kind") == "fold" else None)
            if picks and hk in picks:
                q = b if b is not None else a
                p.setPen(QPen(QColor("#ffffff"), 5)); p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(float(q[0]), float(q[1])), 11, 11)
                p.setPen(QPen(QColor("#e8590c"), 2.5))
                p.drawEllipse(QPointF(float(q[0]), float(q[1])), 11, 11)
            hot = self.hover is not None and self._same(h, self.hover)
            active = self.drag is not None and self._same(h, self.drag["h"])
            col = QColor("#e8590c") if (active and self.message) else QColor(h["color"])
            w = 3.2 if (hot or active) else 2.2
            if h["kind"] == "corner":
                kind = M.joint_of(part, 0, h["vertex"])
                r = 7 if (hot or active) else 5.5
                p.setPen(QPen(col, 2)); p.setBrush(col if kind != "open" else QColor(255, 255, 255, 200))
                p.drawRect(QRectF(a[0] - r, a[1] - r, 2 * r, 2 * r))
                continue
            if b is None:
                pen = QPen(col, w); p.setPen(pen); p.setBrush(Qt.NoBrush)
                r = 9 if (hot or active) else 7
                p.drawArc(QRectF(a[0] - r, a[1] - r, 2 * r, 2 * r), 30 * 16, 120 * 16)
                p.drawArc(QRectF(a[0] - r, a[1] - r, 2 * r, 2 * r), 210 * 16, 120 * 16)
                p.setBrush(col); p.drawEllipse(QPointF(a[0], a[1]), 2.6, 2.6)
                continue
            p.setPen(QPen(col, w)); p.drawLine(QPointF(*a), QPointF(*b))
            d = b - a; ln = max(np.linalg.norm(d), 1e-6); d = d / ln; n = np.array([-d[1], d[0]])
            s = 9 if (hot or active) else 7
            p.setBrush(col); p.setPen(Qt.NoPen)
            if h["kind"] == "scale":
                p.drawRect(QRectF(b[0] - s * 0.6, b[1] - s * 0.6, s * 1.2, s * 1.2))
                continue
            tri = [b + d * 3, b - d * s + n * s * 0.55, b - d * s - n * s * 0.55]
            p.drawPolygon(QPolygonF([QPointF(*q) for q in tri]))
        # value tag
        tag = None
        if self.drag is not None and self.drag["new"] is not None:
            tag = (self.drag["h"], self.drag["value"])
        elif self.last is not None and self.last["group"] is g and self._editor is None:
            tag = (self.last["h"], self.last["value"])
        if tag is None and self.message and self.hover is not None:
            a, b, _f = self._screen(self.hover)
            pos = b if b is not None else a
            f = QFont(); f.setPointSize(10); p.setFont(f); fm = p.fontMetrics()
            msg = self.reason_text(self.message)
            r2 = QRectF(pos[0] + 14, pos[1] + 14, fm.horizontalAdvance(msg) + 14, 22)
            p.setBrush(QColor("#e8590c")); p.setPen(Qt.NoPen); p.drawRoundedRect(r2, 4, 4)
            p.setPen(QColor("white")); p.drawText(r2, Qt.AlignCenter, msg)
        if tag is not None:
            h, val = tag
            a, b, _f = self._screen(h)
            pos = b if b is not None else a
            kind = self.value_kind(h)
            text = valuetag.text_of(kind, val)
            f = QFont(); f.setPointSize(10); f.setBold(True); p.setFont(f)
            fm = p.fontMetrics(); w = fm.horizontalAdvance(text) + 14
            r = QRectF(pos[0] + 14, pos[1] - 12, w, 22)
            p.setPen(Qt.NoPen); p.setBrush(QColor("#1f6fd1")); p.drawRoundedRect(r, 4, 4)
            p.setPen(QColor("white")); p.drawText(r, Qt.AlignCenter, text)
            if self.message:
                msg = self.reason_text(self.message)
                f.setBold(False); p.setFont(f); fm = p.fontMetrics()
                r2 = QRectF(pos[0] + 14, pos[1] + 14, fm.horizontalAdvance(msg) + 14, 22)
                p.setBrush(QColor("#e8590c")); p.setPen(Qt.NoPen); p.drawRoundedRect(r2, 4, 4)
                p.setPen(QColor("white")); p.drawText(r2, Qt.AlignCenter, msg)

    @staticmethod
    def _same(h1, h2):
        keys = ("kind", "pid", "edge", "fid", "sign", "vertex")
        return all(h1.get(k) == h2.get(k) for k in keys)

    def _paint_planes(self, p):
        """The symmetry planes: every live one, filled; and, while the symmetry section is
        open or its tool armed, the plane it would use on the selection (dashed)."""
        from PySide6.QtCore import QPointF, Qt as _Qt
        from PySide6.QtGui import QBrush, QColor, QPen, QPolygonF
        if self.vp is None:
            return
        p.setRenderHint(p.RenderHint.Antialiasing)
        try:
            hidden = not self.panel.sy_show.isChecked()
        except Exception:                                    # noqa: BLE001
            hidden = False
        if hidden and self.mode not in ("mirror", "cut"):
            return

        def quad(pts, fill, pen):
            xy, fr = self.px(pts)
            if not all(fr):
                return None
            poly = QPolygonF([QPointF(*q) for q in xy])
            p.setPen(pen); p.setBrush(QBrush(fill)); p.drawPolygon(poly)
            p.setBrush(_Qt.NoBrush)
            return xy
        for g in self.vp.scene.groups:
            if not is_sheet(g) or getattr(g, "visible", True) is False:
                continue
            part = g.ext[KEY]
            if part.get("kind") not in ("surface", "folded") or not part.get("mirror") or part.get("flat") \
                    or part.get("of_group"):
                continue                                     # a gusset's plane is its sheet's
            part = part_of(g)
            try:
                full = MF.full(CV.shown(part))
            except ValueError:
                continue
            pen = QPen(QColor("#7048e8"), 1.4); pen.setStyle(_Qt.DashLine)
            quad(SY.plane_quad(full["points"], part["mirror"]), QColor(112, 72, 232, 38), pen)
        panel = self.panel
        show = self.mode in ("mirror", "cut") and self.ghost is None
        try:
            show = show or (self.mode is None and panel.sy_axis.isVisible())
        except Exception:                                    # noqa: BLE001
            pass
        if show and self.mode is None:
            sel = panel._selected_surfaces()
            if sel and all(part_of(g).get("mirror") for g in sel):
                show = False                                 # its own plane is drawn already
        if not show:
            return
        got = panel.auto_plane()
        if got is None:
            return
        pl, P = got
        pen = QPen(QColor("#e8590c"), 1.6); pen.setStyle(_Qt.DashLine)
        xy = quad(SY.plane_quad(P, pl), QColor(232, 89, 12, 30), pen)
        if xy is not None:
            from PySide6.QtGui import QFont
            f = QFont(p.font()); f.setPointSizeF(max(8.0, f.pointSizeF() * 0.95)); p.setFont(f)
            p.setPen(QColor("#c2410c"))
            p.drawText(QPointF(*np.asarray(xy[1], float)) + QPointF(6, -6), T("Plane of the selection"))

    def _side_arrows(self, part):
        """Where the metal goes, a few arrows ``(foot, tip)`` in 3D (none for the neutral
        fibre): one on the largest triangle of each face, at most 8."""
        key = (id(part), self.vp.scene.version if self.vp is not None else 0)
        if getattr(self, "_arrow_key", None) == key:
            return self._arrows
        side = MF.side_of(part)
        out = []
        if side != "neutral":
            P = np.asarray(part["points"], float)
            tris = MF.orient(P, part["tris"])
            sharp = {(min(i, j), max(i, j)) for i, j, _a in MF.bends(part)}
            region = list(range(len(tris)))

            def find(i):
                while region[i] != i:
                    region[i] = region[region[i]]; i = region[i]
                return i
            for key_, ts in MF._edges(tris).items():
                if len(ts) == 2 and key_ not in sharp:
                    a_, b_ = find(ts[0]), find(ts[1])
                    if a_ != b_:
                        region[a_] = b_
            best = {}
            for ti, t3 in enumerate(tris):
                a, b, c = (P[i] for i in t3)
                n = np.cross(b - a, c - a); ar = float(np.linalg.norm(n))
                r_ = find(ti)
                if ar > best.get(r_, (0.0,))[0]:
                    best[r_] = (ar, (a + b + c) / 3, n / max(ar, 1e-30))
            size = float(np.ptp(P, axis=0).max()) or 1.0
            L = 0.08 * size
            for _ar, c, n in sorted(best.values(), key=lambda x: -x[0])[:8]:
                if side == "pos":
                    out.append((c, c + n * L))
                elif side == "neg":
                    out.append((c, c - n * L))
                else:
                    out.append((c - n * L / 2, c + n * L / 2))
        self._arrow_key = key; self._arrows = (side, out)
        return self._arrows

    def _paint_side_arrows(self, g, part, p):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QPen
        try:
            side, arrows = self._side_arrows(part)
        except Exception:                                    # noqa: BLE001
            return
        col = QColor("#7048e8")
        for foot, tip in arrows:
            xy, fr = self.px([foot, tip])
            if not (fr[0] and fr[1]):
                continue
            a = np.asarray(xy[0], float); b = np.asarray(xy[1], float)
            d = b - a; ln = float(np.linalg.norm(d))
            if ln < 4:
                continue
            d /= ln; n = np.array([-d[1], d[0]])
            p.setPen(QPen(col, 2.4)); p.drawLine(QPointF(*a), QPointF(*b))
            for end, sgn in ((b, 1.0), (a, -1.0)) if side == "mid" else ((b, 1.0),):
                h1 = end - sgn * d * 9 + n * 5; h2 = end - sgn * d * 9 - n * 5
                p.drawLine(QPointF(*end), QPointF(*h1)); p.drawLine(QPointF(*end), QPointF(*h2))

    def _paint_flat_lines(self, g, part, p):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPen
        t = float(part["t"])
        key = (id(g), getattr(self.vp.scene, "version", None))
        if getattr(self, "_flat_cache", (None,))[0] == key:
            segs = self._flat_cache[1]
        else:
            segs = self._flat_segments(part)
            self._flat_cache = (key, segs)
        self._draw_flat_segments(g, part, p, segs, t)

    def _flat_segments(self, part):
        segs = []
        if part.get("kind") == "surface":
            from . import dxf as DX
            dr = DX.flat_drawing(part)
            Q, _tr = MF.flat_placed(part)
            pts2, _t2, _r = MF.flat_mesh(part)
            sh = Q[0, :2] - pts2[0]
            z = Q[0, 2]
            for a, b in dr["bend"]:
                segs.append((np.r_[a + sh, z], np.r_[b + sh, z], "centre"))
        elif part.get("kind") == "loft":
            A, B, seq, folds = LO.rulings(part)
            _P, _tr, fa3, fb3 = LO.flat_placed(part)
            for s in folds:
                segs.append((fa3[s], fb3[s], "fold"))
        else:
            _pts, _loops, lines = M.flat_pieces(part)
            for _fid, a, b, kind in lines:
                if kind == "centre":
                    A3, B3 = M.flat_to_world(part, [a, b])
                    segs.append((A3, B3, "centre"))
        return segs

    def _draw_flat_segments(self, g, part, p, segs, t):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPen
        if not segs:
            return
        N = np.array([0.0, 0.0, 1.0])
        if part.get("kind") == "folded":
            N = np.cross(np.asarray(part["base"]["u"]), np.asarray(part["base"]["v"]))
        for a3, b3, kind in segs:
            a3 = self.world(g, np.asarray(a3) + N * t / 2 * 1.02)
            b3 = self.world(g, np.asarray(b3) + N * t / 2 * 1.02)
            q, f = self.px([a3, b3])
            if not (f[0] and f[1]):
                continue
            pen = QPen(QColor("#e88c14"), 2.0)
            if kind == "centre":
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(*q[0]), QPointF(*q[1]))

    @staticmethod
    def reason_text(why):
        code, val = why
        if code == "flange_min":
            return T("Shortest flange: {v}", v=fmt_len(val))
        if code == "edge_min":
            return T("Edge too short: at least {v}", v=fmt_len(val))
        if code == "angle_min":
            return T("Smallest bend: {v}", v=valuetag.format_angle(val))
        if code == "angle_max":
            return T("Largest bend: {v} (beyond: hem)", v=valuetag.format_angle(val))
        if code == "radius_min":
            return T("Smallest inner radius: {v}", v=fmt_fine(val))
        if code == "width_min":
            return T("Narrowest flange: {v}", v=fmt_len(val))
        if code == "collision":
            return T("Collision between panels {a} and {b}", a=val[0], b=val[1])
        if code == "corner_square":
            return T("Corner joint: square corners only")
        if code == "corner_90":
            return T("Corner joint: two 90° flanges folded the same way")
        if code == "corner_none":
            return T("Corner joint: a flange on each edge first")
        if code == "hole_edge":
            return T("A hole crosses its face's border")
        if code == "hole_overlap":
            return T("Two holes overlap")
        if code == "form_overlap":
            return T("Two tools overlap (or touch a hole): widen the pitch")
        if code == "form_edge":
            return T("A tool crosses the face's border or comes within two thicknesses of it")
        if code == "hole_lost":
            return T("A hole lost its face (the flange was removed)")
        if code == "hole_bend":
            return T("A hole too near a bend: it will deform (keep {v} from the bend)", v=fmt_fine(val))
        if code == "corner_bend":
            return T("A corner at a bend cannot be cut")
        if code == "corner_size":
            return T("A corner cut too big for its edges (or a corner that is not convex)")
        if code == "corner_clash":
            return T("A corner cut takes off a notch, a tab or a relief on its edges")
        if code == "notch_flange":
            return T("A notch on an edge that carries a flange")
        if code == "notch_edge":
            return T("A notch too near the end of its edge (keep a thickness)")
        if code == "notch_overlap":
            return T("Two notches too close together")
        if code == "notch_size":
            return T("A notch needs a width and a depth")
        if code == "lance_edge":
            return T("The lanced tab's cut must stay inside its face, a thickness from its border")
        if code == "text":
            return val
        return code


class DragFilter:
    """Event filter on the viewport: handles win over the host's own tools."""

    def __init__(self, tool):
        from PySide6.QtCore import QObject

        outer = self

        class _F(QObject):
            def eventFilter(self, obj, ev):                   # noqa: N802
                try:
                    if obj is not outer.tool.vp:             # another project's view, behind
                        return False
                    return outer.filter(ev)
                except Exception:                            # noqa: BLE001
                    import traceback
                    traceback.print_exc()
                    return False

        class _K(QObject):
            """Application-wide: with the pointer over the view and a placing tool armed,
            what is typed goes to its dimensions, wherever the keyboard is (a floating
            toolbar's window, the panel's button or field)."""
            def eventFilter(self, obj, ev):                   # noqa: N802
                try:
                    from PySide6.QtCore import QEvent
                    if ev.type() not in (QEvent.ShortcutOverride, QEvent.KeyPress):
                        return False
                    tl = outer.tool
                    if obj is tl.vp or not getattr(tl, "in_view", False):
                        return False                         # the view's own filter has it
                    return outer.dim_keys(ev)
                except Exception:                            # noqa: BLE001
                    return False

        self.tool = tool
        self.obj = _F()
        self.keys_obj = _K()
        self._on = []                                        # the views it watches
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.instance().installEventFilter(self.keys_obj)
        except Exception:                                    # noqa: BLE001
            pass

    def dim_keys(self, ev):
        """Typing a placement dimension (see :meth:`Tool.dim_key`). True if the key is used."""
        from PySide6.QtCore import QEvent, Qt
        tl = self.tool
        if not (tl.mode in tl.DIM_MODES and tl.ghost and tl.ghost.get("dims")):
            return False
        k = ev.key()
        if ev.type() == QEvent.ShortcutOverride:
            if (ev.text() and (ev.text().isdigit() or ev.text() in ".,-")) or k in (
                    Qt.Key_Tab, Qt.Key_Backtab, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Backspace) \
                    or (k == Qt.Key_Escape and (tl.dims["buf"] or tl.dims["locks"] or tl.dims.get("vals")
                                               or tl.dims["frozen"] is not None)):
                ev.accept(); return True
            return False
        if tl.dim_key(ev):
            ev.accept(); return True
        return False

    def hook(self, app):
        """Watch every project's view: each tab has its own, the ones opened later too."""
        try:
            views = list(app.window.all_viewports())
        except Exception:                                    # noqa: BLE001
            views = []
        if app.viewport is not None and all(v is not app.viewport for v in views):
            views.append(app.viewport)
        for v in views:
            if v is not None and all(v is not w for w in self._on):
                v.installEventFilter(self.obj)
                self._on.append(v)

    def filter(self, ev):
        from PySide6.QtCore import QEvent, Qt
        tl = self.tool
        t = ev.type()
        if t == QEvent.MouseButtonPress:
            return tl.press(ev)
        if t == QEvent.MouseMove:
            tl.in_view = True
            return tl.move(ev)
        if t in (QEvent.Leave, QEvent.Hide):
            tl.in_view = False
            return False
        if t == QEvent.MouseButtonRelease:
            return tl.release(ev)
        if t in (QEvent.ShortcutOverride, QEvent.KeyPress):
            k = ev.key()
            if self.dim_keys(ev):
                return True
            if k == Qt.Key_Escape and tl.picked and tl.drag is None and tl.mode is None:
                if t == QEvent.KeyPress:
                    tl.picked = []; tl.vp.update()
                ev.accept(); return True
            if k == Qt.Key_Escape and tl.mode is not None:
                if t == QEvent.KeyPress:
                    tl.mode = None; tl.ghost = None; tl.end_dims(); tl.panel.refresh(); tl.vp.update()
                ev.accept(); return True
            if k == Qt.Key_Escape and tl.drag is not None:
                if t == QEvent.KeyPress:
                    tl.cancel()
                ev.accept(); return True
            if k in (Qt.Key_Delete, Qt.Key_Backspace) and tl.hover is not None \
                    and tl.hover["kind"] == "angle" and tl.drag is None:
                if t == QEvent.KeyPress:
                    tl.delete_hovered()
                ev.accept(); return True
            if tl.tag_wants_key(ev):
                if t == QEvent.KeyPress:
                    tl.open_editor(ev.text())
                ev.accept(); return True
        return False


# --------------------------------------------------------------------------- panel
MATERIAL_KEYS = ("steel", "stainless", "aluminium", "galvanised", "copper")
MATERIAL_NAMES = {"steel": "Steel", "stainless": "Stainless steel", "aluminium": "Aluminium",
                  "galvanised": "Galvanised steel", "copper": "Copper"}
SHAPES = ("rect", "circle", "ellipse", "polygon")
SHAPE_NAMES = {"rect": "Rectangle", "circle": "Circle", "ellipse": "Ellipse", "polygon": "Polygon"}


def make_panel(app):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox,
                                   QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout,
                                   QWidget, QScrollArea, QToolButton)

    class LenBox(QDoubleSpinBox):
        """A length in metres, shown and typed in the document's unit."""

        def __init__(self, metres, lo=0.0, hi=100.0):
            super().__init__()
            self._m = float(metres); self._lo = lo; self._hi = hi; self._unit = None
            self.setMinimumWidth(60)
            self.setKeyboardTracking(False)
            self.valueChanged.connect(self._typed)
            self.refresh()

        def _typed(self, v):
            if self._unit:
                self._m = from_number(v, self._unit)

        def refresh(self):
            unit = doc_unit()
            self._unit = unit
            dec = {"m": 4, "cm": 2, "mm": 1, "in": 3, "ft": 4}.get(unit, 2)
            self.blockSignals(True)
            self.setDecimals(dec)
            self.setRange(to_number(self._lo, unit), to_number(self._hi, unit))
            self.setSuffix(suffix(unit))
            self.setValue(to_number(self._m, unit))
            self.blockSignals(False)

        def metres(self):
            return self._m

        def set_metres(self, m):
            self._m = float(m); self.refresh()

    class Panel(QWidget):
        def __init__(self):
            super().__init__()
            self.app = app
            self.tool = Tool(app, self)
            self.boxes = []
            self.sections = {}
            outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0)
            sc = QScrollArea(); sc.setWidgetResizable(True); outer.addWidget(sc)
            self._scroll = sc
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            body = QWidget(); sc.setWidget(body)
            lay = QVBoxLayout(body)
            self.cb_bar = QCheckBox(T("Show the Sheet Metal toolbar"))
            self.cb_bar.setToolTip(T("All the tools in one row; drag it to any side of the window."))
            self.cb_bar.setVisible(False)                    # until the toolbar exists
            lay.addWidget(self.cb_bar)

            def L(m, lo=0.0, hi=100.0):
                b = LenBox(m, lo, hi); self.boxes.append(b); return b

            # new sheet
            g, gl = self._section(T("New sheet"), "new", QVBoxLayout, True); lay.addWidget(g)
            row = QHBoxLayout(); gl.addLayout(row)
            self.btn_plate = QPushButton(icon("plate"), T("Base plate"))
            self.btn_loft = QPushButton(icon("loft"), T("Sheet loft"))
            row.addWidget(self.btn_plate); row.addWidget(self.btn_loft)
            self.btn_convert = QPushButton(icon("stretch"), T("Make the selected faces a sheet"))
            self.btn_convert.setToolTip(T("Faces drawn by hand or imported (a funnel, a hopper...): "
                                          "they become a sheet part you can unfold and export."))
            gl.addWidget(self.btn_convert)
            row = QHBoxLayout(); gl.addLayout(row)              # right under the button it goes with
            row.addWidget(QLabel(T("Thickness of the faces")))
            from PySide6.QtCore import QSettings as _QS
            self.sf_side = QComboBox()
            self.sf_side.addItem(T("On the middle"), "mid")
            self.sf_side.addItem(T("On the arrow's side"), "pos")
            self.sf_side.addItem(T("Away from the arrow"), "neg")
            self.sf_side.addItem(T("Neutral fibre, no bend correction"), "neutral")
            self.sf_side.setToolTip(T("Where the drawn faces lie in the sheet. The arrows on the part show "
                                      "the side. Each sharp edge is then a real bend of the inner radius: "
                                      "the flat pattern gets its bend allowance less the setbacks."))
            i_ = self.sf_side.findData(_QS().value("sheetmetal/surface_side", "mid") or "mid")
            self.sf_side.setCurrentIndex(i_ if i_ >= 0 else 0)
            self.sf_flip = QPushButton(T("Flip the arrow"))
            self.sf_flip.setToolTip(T("Turns the faces over: the metal goes to the other side."))
            row.addWidget(self.sf_side); row.addWidget(self.sf_flip)
            self.sf_side.currentIndexChanged.connect(lambda *_a: self._surface_side())
            self.sf_flip.clicked.connect(lambda *_a: self._surface_flip())
            f = QFormLayout(); gl.addLayout(f)
            self.w = L(0.3, 0.001); self.d = L(0.2, 0.001)
            f.addRow(T("Width"), self.w); f.addRow(T("Depth"), self.d)
            hint = QLabel(T("A flat face selected in the model is used as the plate's outline. "
                            "Two outlines selected (a rectangle and a circle, at two heights) "
                            "make the sheet loft between them; two open curves too."))
            hint.setWordWrap(True); hint.setStyleSheet("color:#666"); gl.addWidget(hint)

            # material
            g, f = self._section(T("Material"), "material", QFormLayout, True); lay.addWidget(g)
            self.mat = QComboBox()
            for k in MATERIAL_KEYS:
                self.mat.addItem(T(MATERIAL_NAMES[k]), k)
            self.t = L(0.002, 0.0001, 0.1)
            self.r = L(0.002, 0.0, 1.0)
            self.k = QDoubleSpinBox(); self.k.setDecimals(3); self.k.setRange(0.0, 1.0); self.k.setSingleStep(0.01)
            self.k.setValue(0.44)
            from PySide6.QtCore import QSettings
            from PySide6.QtWidgets import QLineEdit
            self.kmode = QComboBox()
            for key, name in (("din6935", T("Automatic: DIN 6935")),
                              ("handbook", T("Automatic: Machinery's Handbook")),
                              ("table", T("My table (r/t : K)")),
                              ("fixed", T("Fixed value"))):
                self.kmode.addItem(name, key)
            mode = QSettings().value("sheetmetal/k_mode", "din6935") or "din6935"
            idx = self.kmode.findData(mode)
            self.kmode.setCurrentIndex(idx if idx >= 0 else 0)
            self.ktable = QLineEdit(QSettings().value("sheetmetal/k_table", "")
                                    or rules.table_text(rules.DEFAULT_TABLE))
            self.ktable.setToolTip(T("Pairs r/t : K separated by ;  (read in a straight line between "
                                     "the rows). Your own bending tests."))
            self.kinfo = QLabel(); self.kinfo.setStyleSheet("color:#666")
            f.addRow(T("Material"), self.mat); f.addRow(T("Thickness"), self.t)
            f.addRow(T("Inner radius"), self.r)
            f.addRow(T("K-factor"), self.kmode)
            f.addRow(T("Value"), self.k)
            f.addRow(T("Table"), self.ktable)
            f.addRow(self.kinfo)
            self.kmode.currentIndexChanged.connect(self._k_changed)
            self.k.valueChanged.connect(lambda _v: self._k_changed())
            self.ktable.editingFinished.connect(self._k_changed)
            self.r.valueChanged.connect(lambda _v: self._k_changed())
            self.btn_apply = QPushButton(icon("material"), T("Apply to the selected part"))
            f.addRow(self.btn_apply)
            self.mat.currentIndexChanged.connect(self._material_defaults)
            self.t.valueChanged.connect(lambda _v: self._material_defaults())

            # loft
            g, f = self._section(T("Sheet loft"), "loft", QFormLayout, False); lay.addWidget(g)
            self.bshape = QComboBox(); self.tshape = QComboBox()
            for k in SHAPES:
                self.bshape.addItem(T(SHAPE_NAMES[k]), k); self.tshape.addItem(T(SHAPE_NAMES[k]), k)
            self.tshape.setCurrentIndex(1)
            self.b1 = L(0.4, 0.001); self.b2 = L(0.4, 0.001); self.bn = QSpinBox(); self.bn.setRange(3, 24); self.bn.setValue(6)
            self.t1 = L(0.26, 0.001); self.t2 = L(0.26, 0.001); self.tn = QSpinBox(); self.tn.setRange(3, 24); self.tn.setValue(6)
            self.ox = L(0.0, -10, 10); self.oy = L(0.0, -10, 10); self.hh = L(0.32, 0.001)
            self.tx = QDoubleSpinBox(); self.ty = QDoubleSpinBox()
            for b_ in (self.tx, self.ty):
                b_.setRange(-80.0, 80.0); b_.setDecimals(1); b_.setSuffix("°")
            self.seg = QSpinBox(); self.seg.setRange(8, 256); self.seg.setValue(48)
            self.seam = QSpinBox(); self.seam.setRange(0, 23)
            f.addRow(T("Bottom"), self.bshape)
            f.addRow(T("Size"), self._pair(self.b1, self.b2))
            f.addRow(T("Sides"), self.bn)
            f.addRow(T("Top"), self.tshape)
            f.addRow(T("Size") + " ", self._pair(self.t1, self.t2))
            f.addRow(T("Sides") + " ", self.tn)
            f.addRow(T("Offset X / Y"), self._pair(self.ox, self.oy))
            f.addRow(T("Height"), self.hh)
            f.addRow(T("Top tilt X / Y"), self._pair(self.tx, self.ty))
            f.addRow(T("Segments of a curve"), self.seg)
            f.addRow(T("Seam (bottom edge)"), self.seam)
            for b_ in (self.b1, self.b2, self.t1, self.t2):
                b_.setToolTip(T("Rectangle and ellipse: width / depth. Circle and polygon: Ø (first box)."))
            self.btn_loft_upd = QPushButton(T("Update the selected loft"))
            f.addRow(self.btn_loft_upd)

            # selected part
            g, gl = self._section(T("Selected part"), "part", QVBoxLayout, True); lay.insertWidget(0, g)
            self.info = QLabel(T("Select a sheet part to see its flat pattern and handles."))
            self.info.setWordWrap(True); self.info.setTextFormat(Qt.RichText); gl.addWidget(self.info)
            row = QHBoxLayout(); gl.addLayout(row)
            self.btn_flat = QPushButton(icon("unfold"), T("Unfold"))
            self.btn_fold = QPushButton(icon("refold"), T("Refold"))
            row.addWidget(self.btn_flat); row.addWidget(self.btn_fold)
            self.btn_dxf = QPushButton(icon("unfold"), T("Export the flat pattern (DXF)…"))
            gl.addWidget(self.btn_dxf)
            self.btn_dxf.clicked.connect(lambda *_a: self.export_dxf())
            from PySide6.QtCore import QSettings as _QS
            self.dxf_each = QCheckBox(T("One DXF file per part"))
            self.dxf_each.setToolTip(T("With several parts selected: a file for each, in the folder "
                                       "you choose, named after the part."))
            self.dxf_each.setChecked(str(_QS().value("sheetmetal/dxf_each", "false")).lower() in ("true", "1"))
            self.dxf_each.toggled.connect(lambda on: _QS().setValue("sheetmetal/dxf_each", bool(on)))
            gl.addWidget(self.dxf_each)
            row = QHBoxLayout(); gl.addLayout(row)
            row.addWidget(QLabel(T("Loft: press-brake lines every")))
            self.brake = QDoubleSpinBox(); self.brake.setRange(0.0, 90.0); self.brake.setDecimals(1)
            self.brake.setSuffix("°")
            self.brake.setToolTip(T("0: every ruling gets its angle and direction. Otherwise the rulings "
                                    "are gathered into press-brake lines (BRAKE layer) of about this angle."))
            try:
                self.brake.setValue(float(_QS().value("sheetmetal/brake_step", 0.0) or 0.0))
            except (TypeError, ValueError):
                pass
            self.brake.valueChanged.connect(lambda v: _QS().setValue("sheetmetal/brake_step", float(v)))
            row.addWidget(self.brake)
            row = QHBoxLayout(); gl.addLayout(row)
            row.addWidget(QLabel(T("Bend angles in the DXF")))
            self.bstyle = QComboBox()
            self.bstyle.addItem(T("Signed angle (minus = down)"), "signed")
            self.bstyle.addItem(T("Angle + UP / DOWN"), "updown")
            self.bstyle.setToolTip(T("Minus: the bend goes down, away from whoever looks at the drawing."))
            self.bmeasure = QComboBox()
            self.bmeasure.addItem(T("Bend angle"), "bend")
            self.bmeasure.addItem(T("Included angle"), "included")
            self.bmeasure.setToolTip(T("Bend angle: how far the sheet turns (90° for a square bend). "
                                       "Included angle: what is left between the two faces (180° − bend)."))
            for box, k, dflt in ((self.bstyle, "sheetmetal/bend_style", "signed"),
                                 (self.bmeasure, "sheetmetal/bend_measure", "bend")):
                i_ = box.findData(_QS().value(k, dflt) or dflt)
                box.setCurrentIndex(i_ if i_ >= 0 else 0)
                box.currentIndexChanged.connect(
                    lambda _i, b=box, k=k: _QS().setValue(k, b.currentData()))
            row.addWidget(self.bstyle); row.addWidget(self.bmeasure)
            self.hole_poly = QCheckBox(T("Holes as polylines"))
            self.hole_poly.setToolTip(T("Off: round holes are written as true circles (CIRCLE), "
                                        "which cutting programs follow best. On: every hole is a "
                                        "closed polyline, for the programs that ask for it."))
            self.hole_poly.setChecked(str(_QS().value("sheetmetal/hole_polylines", "false")).lower() in ("true", "1"))
            self.hole_poly.toggled.connect(lambda v: _QS().setValue("sheetmetal/hole_polylines", bool(v)))
            gl.addWidget(self.hole_poly)
            self.handles_on = QCheckBox(T("Show the handles")); self.handles_on.setChecked(True)
            gl.addWidget(self.handles_on)
            self.handles_on.toggled.connect(self._toggle_handles)

            # holes
            g, f = self._section(T("Holes and slots"), "holes", QFormLayout, False); lay.addWidget(g)
            self.hshape = QComboBox()
            self.hshape.addItem(T("Round hole"), "round"); self.hshape.addItem(T("Rectangular slot"), "slot")
            self.hd = L(0.01, 0.0005, 1.0); self.hw = L(0.004, 0.0005, 1.0)
            self.hn = QSpinBox(); self.hn.setRange(1, 200); self.hn.setValue(1)
            self.hp = L(0.05, 0.0, 10.0)
            f.addRow(T("Shape"), self.hshape)
            f.addRow(T("Ø or slot length"), self.hd)
            f.addRow(T("Slot width"), self.hw)
            f.addRow(T("Count in a row"), self.hn)
            f.addRow(T("Pitch"), self.hp)
            self.btn_hole = QPushButton(icon("hole"), T("Place: click on a flat face of the part"))
            self.btn_hole.setToolTip(T("The row runs along the face's bend (or its longest edge; on a loft: round it), "
                                       "centred where you click. Folded parts, lofts, parts made from faces."))
            self.btn_hole_clear = QPushButton(T("Remove the holes of the selected part"))
            f.addRow(self.btn_hole); f.addRow(self.btn_hole_clear)

            # reinforcement
            g, f = self._section(T("Reinforcement"), "reinf", QFormLayout, False); lay.addWidget(g)
            self.gleg = L(0.0, 0.0, 10.0)
            self.gleg.setToolTip(T("0: seven tenths of the flange's length."))
            self.gn = QSpinBox(); self.gn.setRange(1, 50); self.gn.setValue(2)
            self.gt = L(0.0, 0.0, 0.1)
            self.gt.setToolTip(T("0: the part's own thickness."))
            f.addRow(T("Gusset leg"), self.gleg)
            f.addRow(T("Gussets on the bend"), self.gn)
            f.addRow(T("Gusset thickness"), self.gt)
            self.btn_gusset = QPushButton(icon("gusset"), T("Welded gussets: click a flange"))
            self.btn_gusset.setToolTip(T("Triangular plates welded in the bend's corner, corner cut "
                                         "to clear the radius. Each is a part of its own, with its flat "
                                         "pattern."))
            f.addRow(self.btn_gusset)
            self.rn = QSpinBox(); self.rn.setRange(0, 50); self.rn.setValue(2)
            self.rn.setToolTip(T("0 takes the ribs off the flange you click."))
            self.rw = L(0.0, 0.0, 1.0); self.rh = L(0.0, 0.0, 1.0)
            self.rw.setToolTip(T("0: six times the thickness (at least 8 mm)."))
            self.rh.setToolTip(T("0: the inner radius plus three thicknesses."))
            f.addRow(T("Ribs on the bend"), self.rn)
            f.addRow(T("Rib width"), self.rw)
            f.addRow(T("Rib depth"), self.rh)
            self.btn_rib = QPushButton(icon("rib"), T("Pressed ribs: click a flange"))
            self.btn_rib.setToolTip(T("Stiffening ribs pressed across the bend. The flat pattern keeps "
                                      "the plain bend and marks each rib (RIB layer): the rib stretches "
                                      "the metal a little, so it is not exactly developable."))
            f.addRow(self.btn_rib)

            # edges: hem, jog
            g, f = self._section(T("Edges"), "edges", QFormLayout, False); lay.addWidget(g)
            self.hem_kind = QComboBox()
            for k_, lab in (("flat", T("Flat hem")), ("open", T("Open hem")), ("teardrop", T("Teardrop hem"))):
                self.hem_kind.addItem(lab, k_)
            self.hem_len = L(0.01, 0.001, 1.0)
            self.hem_gap = L(0.002, 0.0, 0.05)
            self.hem_gap.setToolTip(T("Open hem: the gap inside. Teardrop: the inside Ø of the round."))
            f.addRow(T("Hem"), self.hem_kind)
            f.addRow(T("Hem length"), self.hem_len)
            f.addRow(T("Gap / round Ø"), self.hem_gap)
            self.btn_hem = QPushButton(icon("hem"), T("Hem: click near a free edge"))
            f.addRow(self.btn_hem)
            self.jog_off = L(0.01, 0.0005, 1.0); self.jog_len = L(0.03, 0.001, 10.0)
            self.jog_ang = QDoubleSpinBox(); self.jog_ang.setRange(10.0, 90.0); self.jog_ang.setValue(90.0)
            self.jog_ang.setSuffix("°"); self.jog_ang.setDecimals(1)
            f.addRow(T("Jog offset"), self.jog_off)
            f.addRow(T("Length after the jog"), self.jog_len)
            f.addRow(T("Jog angle"), self.jog_ang)
            self.btn_jog = QPushButton(icon("jog"), T("Jog: click near a free edge"))
            self.btn_jog.setToolTip(T("Two bends close together: the edge steps aside by the offset "
                                      "(between mid-surfaces), then goes on parallel."))
            f.addRow(self.btn_jog)
            self.edge_flip = QCheckBox(T("To the other side"))
            f.addRow(self.edge_flip)
            self.lip_corner = QComboBox()
            self.lip_corner.addItem(T("Mitred (bisector, 45° in a square corner)"), "miter")
            self.lip_corner.addItem(T("Butt joint"), "butt")
            self.lip_corner.setToolTip(T("Lips on two walls, folded inward, meeting over a corner: how they "
                                         "are cut (done by itself after every change)."))
            i_ = self.lip_corner.findData(_QS().value("sheetmetal/lip_corner", "miter") or "miter")
            self.lip_corner.setCurrentIndex(i_ if i_ >= 0 else 0)
            self.lip_corner.currentIndexChanged.connect(lambda _i: self._corner_changed())
            f.addRow(T("Inward lips in a corner"), self.lip_corner)
            tip = QLabel(T("A flange on the edge of a bend: the blue arrows near the far end of a "
                           "flange's side; it starts past the bend."))
            tip.setWordWrap(True); tip.setStyleSheet("color:#555"); f.addRow(tip)

            # cuts: corners, edge notches, lanced tabs
            g, f = self._section(T("Cuts"), "cuts", QFormLayout, False); lay.addWidget(g)
            self.cn_kind = QComboBox()
            self.cn_kind.addItem(T("Chamfer"), "chamfer"); self.cn_kind.addItem(T("Round"), "round")
            self.cn_a = L(0.01, 0.0005, 10.0); self.cn_b = L(0.01, 0.0005, 10.0); self.cn_r = L(0.01, 0.0005, 10.0)
            self.cn_a.setToolTip(T("Along the edge before the corner (going round the face)."))
            self.cn_b.setToolTip(T("Along the edge after the corner."))
            f.addRow(T("Corner"), self.cn_kind)
            f.addRow(T("Chamfer A"), self.cn_a)
            f.addRow(T("Chamfer B"), self.cn_b)
            f.addRow(T("Corner radius"), self.cn_r)
            self.btn_corner = QPushButton(icon("corner"), T("Corner: click near a corner"))
            self.btn_corner.setToolTip(T("Breaks a corner of a face (the base's, or a flange's free end). "
                                         "Click the same corner again to change it; 0 removes it."))
            f.addRow(self.btn_corner)
            self.nt_shape = QComboBox()
            self.nt_shape.addItem(T("Square notch"), "rect"); self.nt_shape.addItem(T("U notch"), "u")
            self.nt_w = L(0.004, 0.0005, 1.0); self.nt_d = L(0.01, 0.0005, 1.0)
            f.addRow(T("Notch"), self.nt_shape)
            f.addRow(T("Notch width"), self.nt_w)
            f.addRow(T("Notch depth"), self.nt_d)
            self.btn_notch = QPushButton(icon("notch"), T("Notch: click near a free edge"))
            f.addRow(self.btn_notch)
            self.ln_w = L(0.04, 0.002, 5.0); self.ln_l = L(0.05, 0.002, 5.0); self.ln_rt = L(0.02, 0.0, 5.0)
            self.ln_g = L(0.0, 0.0, 0.1); self.ln_hole = L(0.0, 0.0, 5.0)
            self.ln_ang = QDoubleSpinBox(); self.ln_ang.setRange(1.0, 180.0); self.ln_ang.setValue(90.0)
            self.ln_ang.setSuffix("°"); self.ln_ang.setDecimals(1)
            self.ln_dir = QComboBox()
            for k_, lab in (("up", T("Away from the bend")), ("down", T("Toward the bend")),
                            ("right", T("Sideways, one way")), ("left", T("Sideways, the other way"))):
                self.ln_dir.addItem(lab, k_)
            self.ln_dir.setToolTip(T("On the base: along its second side (up), against it, or along its first side."))
            self.ln_flip = QCheckBox(T("Folded to the other side"))
            self.ln_g.setToolTip(T("Width of the cut round the tongue. 0: the thickness."))
            self.ln_rt.setToolTip(T("Radius of the tongue's end corners; half its width: a round end."))
            self.ln_hole.setToolTip(T("A round hole in the tongue's end. 0: none."))
            f.addRow(T("Tongue width"), self.ln_w)
            f.addRow(T("Tongue length"), self.ln_l)
            f.addRow(T("End radius"), self.ln_rt)
            f.addRow(T("Cut width"), self.ln_g)
            f.addRow(T("Hole Ø in the tongue"), self.ln_hole)
            f.addRow(T("Bend angle"), self.ln_ang)
            f.addRow(T("Tongue points"), self.ln_dir)
            f.addRow(self.ln_flip)
            self.btn_lance = QPushButton(icon("lance"), T("Lanced tab: click on a flat face"))
            self.btn_lance.setToolTip(T("A U cut in the face, the tongue folded out along its bend line. "
                                        "The dimensions go to the middle of the bend line."))
            f.addRow(self.btn_lance)

            # symmetry, cut, weld (sheets from faces)
            g, f = self._section(T("Symmetry, cut, weld"), "symmetry", QFormLayout, False); lay.addWidget(g)
            self.sy_axis = QComboBox()
            self.sy_axis.addItem(T("Across the red axis (X)"), 0)
            self.sy_axis.addItem(T("Across the green axis (Y)"), 1)
            self.sy_axis.addItem(T("Across the blue axis (Z)"), 2)
            self.sy_axis.addItem(T("By a face (click it first)"), "face")
            self.sy_axis.addItem(T("By 3 points (click them first)"), "3pt")
            self._plane_ref = None; self._plane_pts = []
            self.sy_axis.currentIndexChanged.connect(lambda *_a: (self._reset_plane(), self.app.viewport.update()))
            self.sy_axis.setToolTip(T("The plane stands across this axis; it goes through the point "
                                      "under the pointer, snaps to the part's middle, or where the "
                                      "typed dimension says.") + "\n" +
                                    T("By a face or by 3 points: click them on the model first (a face "
                                      "corner holds the point), then the sheet."))
            f.addRow(T("Plane"), self.sy_axis)
            self.sy_other = QCheckBox(T("Keep the smaller side"))
            self.sy_other.setToolTip(T("Live symmetry keeps the larger side of the plane and mirrors it; "
                                       "tick to keep the other one."))
            f.addRow(self.sy_other)
            self.sy_show = QCheckBox(T("Show the planes in the view"))
            self.sy_show.setChecked(True)
            self.sy_show.setToolTip(T("Untick to hide the dashed plane of the selection and the planes "
                                      "of the live symmetries; they come back while the symmetry or "
                                      "cut tool is armed."))
            self.sy_show.toggled.connect(lambda *_a: self.app.viewport.update())
            f.addRow(self.sy_show)
            self.btn_mirror = QPushButton(icon("mirror"), T("Symmetry"))
            self.btn_mirror.setToolTip(T("Sheet selected: the plane goes at once through its middle, across "
                                         "the chosen axis (or the picked face / 3 points); one half is "
                                         "kept, the other follows as its mirror image. Nothing selected: "
                                         "click the sheet where the plane goes. On a sheet already "
                                         "symmetric: ends the symmetry, both halves kept for good."))
            f.addRow(self.btn_mirror)
            row = QHBoxLayout()
            self.btn_bake = QPushButton(T("End: keep both halves"))
            self.btn_bake.setToolTip(T("One sheet, both halves for good: the plane is gone."))
            self.btn_unmirror = QPushButton(T("End: keep one half"))
            self.btn_unmirror.setToolTip(T("Keeps only the half that was modelled."))
            row.addWidget(self.btn_bake); row.addWidget(self.btn_unmirror); f.addRow(row)
            self.btn_refold = QPushButton(T("Back to the folded sheet"))
            self.btn_refold.setToolTip(T("A folded sheet turned into faces by these tools goes back to the "
                                         "folded sheet it was (what was done since is lost)."))
            self.btn_refold.clicked.connect(lambda *_a: self.back_to_folded())
            f.addRow(self.btn_refold)
            self.btn_cut = QPushButton(icon("cut"), T("Cut by a plane"))
            self.btn_cut.setToolTip(T("Splits the sheet in two parts along the plane: through the middle "
                                      "of the selection at once, or where you click when nothing is selected."))
            f.addRow(self.btn_cut)
            self.btn_weld = QPushButton(icon("weld"), T("Weld the selected sheets"))
            self.btn_weld.setToolTip(T("Sheets made from faces whose borders meet become one sheet "
                                       "(one flat pattern, if it lies flat without overlapping)."))
            f.addRow(self.btn_weld)
            self.btn_mirror.clicked.connect(lambda *_a: self.symmetry_button())
            self.btn_cut.clicked.connect(lambda *_a: self.cut_button())
            self.btn_bake.clicked.connect(lambda *_a: self.bake_mirror())
            self.btn_unmirror.clicked.connect(lambda *_a: self.remove_mirror())
            self.btn_seam = QPushButton(icon("seam"), T("Open or close an edge in the flat pattern"))
            self.btn_seam.setToolTip(T("A sheet that closes round on itself (a hopper, a tube) needs a seam "
                                       "to lie flat: click the edge where it opens (the weld). "
                                       "Click it again to close it."))
            f.addRow(self.btn_seam)
            self.btn_seam.clicked.connect(lambda *_a: self.arm("seam"))
            self.btn_weld.clicked.connect(lambda *_a: self.weld_selected())

            # forming: louvres, embosses
            g, f = self._section(T("Forming"), "forming", QFormLayout, False); lay.addWidget(g)
            self.fm_kind = QComboBox()
            for k_, lab in (("louvre", T("Louvre")), ("emboss_round", T("Round emboss")),
                            ("emboss_rect", T("Rectangular emboss"))):
                self.fm_kind.addItem(lab, k_)
            self.fm_w = L(0.04, 0.002, 2.0); self.fm_l = L(0.01, 0.002, 2.0); self.fm_h = L(0.004, 0.0005, 0.1)
            self.fm_n = QSpinBox(); self.fm_n.setRange(1, 200); self.fm_n.setValue(3)
            self.fm_p = L(0.02, 0.0, 10.0)
            f.addRow(T("Tool"), self.fm_kind)
            f.addRow(T("Length or Ø"), self.fm_w)
            f.addRow(T("Width"), self.fm_l)
            f.addRow(T("Height"), self.fm_h)
            f.addRow(T("Count in a row"), self.fm_n)
            f.addRow(T("Pitch"), self.fm_p)
            self.btn_form = QPushButton(icon("louvre"), T("Place: click on a flat face of the part"))
            self.btn_form.setToolTip(T("Shown raised on the model; in the flat pattern each tool's footprint "
                                       "and size on the FORM layer (a press tool, not a cut)."))
            self.btn_form_clear = QPushButton(T("Remove the louvres and embosses of the selected part"))
            f.addRow(self.btn_form); f.addRow(self.btn_form_clear)

            # assembly
            g, f = self._section(T("Assembly"), "assembly", QFormLayout, False); lay.addWidget(g)
            self.tw = L(0.0, 0.0, 1.0)
            self.tw.setToolTip(T("0: chosen from the edge's length."))
            self.tn_ = QSpinBox(); self.tn_.setRange(1, 20); self.tn_.setValue(2)
            self.tgap = L(0.0002, 0.0, 0.01)
            f.addRow(T("Tab width"), self.tw)
            f.addRow(T("Tabs per edge"), self.tn_)
            f.addRow(T("Slot clearance"), self.tgap)
            self.btn_tabs = QPushButton(icon("tabs"), T("Tabs and slots: preview, then click to apply"))
            self.btn_tabs.setToolTip(T("The edges of one part that rest on a face of the other get "
                                       "tabs, the face gets the slots. A gusset and its folded part, "
                                       "two plates of a welded box..."))
            self.btn_bom = QPushButton(icon("bom"), T("Bill of sheets (CSV)…"))
            self.btn_bom.setToolTip(T("Every sheet part selected (or every one in the model): "
                                      "material, thickness, flat size, area, mass. Same parts counted "
                                      "together."))
            f.addRow(self.btn_tabs)
            self.hpin = L(0.003, 0.0005, 0.05); self.hk = L(0.01, 0.002, 1.0)
            self.hgap = L(0.0005, 0.0, 0.01); self.hclear = L(0.0002, 0.0, 0.01)
            self.hleaf = L(0.05, 0.005, 2.0)
            self.hleaf.setToolTip(T("One part selected: the hinge goes on the edge you click and a new "
                                    "leaf this wide is made beyond it."))
            self.hflip = QCheckBox(T("Roll on the other side"))
            f.addRow(T("Pin Ø"), self.hpin)
            f.addRow(T("Knuckle length"), self.hk)
            f.addRow(T("Gap between knuckles"), self.hgap)
            f.addRow(T("Clearance round the knuckles"), self.hclear)
            f.addRow(T("New leaf width"), self.hleaf)
            f.addRow(self.hflip)
            self.btn_hinge = QPushButton(icon("hinge"), T("Hinge: 2 plates selected, or click an edge"))
            self.btn_hinge.setToolTip(T("Two plates edge to edge in one plane: their edges get knuckles, "
                                        "rolled round the pin, one plate after the other; each plate is "
                                        "cut back where the other's knuckles turn. The flat pattern has "
                                        "the knuckles unrolled. Preview first, click to apply."))
            f.addRow(self.btn_hinge)
            f.addRow(self.btn_bom)
            for w_ in (self.tw, self.tgap, self.hpin, self.hk, self.hgap, self.hclear):
                w_.valueChanged.connect(lambda *_a: self._rearm())
            self.tn_.valueChanged.connect(lambda *_a: self._rearm())
            self.hflip.toggled.connect(lambda *_a: self._rearm())

            # rules
            g, f = self._section(T("Rules"), "rules", QFormLayout, False); lay.addWidget(g)
            self.fmin = QDoubleSpinBox(); self.fmin.setRange(0.5, 50); self.fmin.setDecimals(1)
            self.fmin.setValue(rules.FLANGE_MIN_FACTOR); self.fmin.setSuffix(" × t")
            f.addRow(T("Shortest flange"), self.fmin)
            self.gap = L(rules.CORNER_GAP, 0.0, 0.05)
            f.addRow(T("Corner gap"), self.gap)
            self.relief = QCheckBox(T("Bend reliefs where a flange stops short"))
            self.relief.setChecked(True)
            f.addRow(self.relief)
            note = QLabel(T("Starting values: set them to your press brake and tools."))
            note.setWordWrap(True); note.setStyleSheet("color:#666"); f.addRow(note)

            help_ = QLabel(T("Yellow arrow: pull or push an edge (on a flange's side: narrower or "
                             "longer). Blue arrows: fold a flange. Ctrl + click on arrows: pick several "
                             "edges, then drag one of them: they all follow (Esc: drop the picks). Shift: "
                             "every edge at once. Lips meeting inside a corner are cut by themselves "
                             "(Edges section: mitre or butt). Orange arc: bend angle. Green "
                             "square: scale. Purple square at a corner: click to close it (one way, "
                             "the other, open). After a drag, type a value. Delete over an arc: "
                             "remove that flange."))
            help_.setWordWrap(True); help_.setStyleSheet("color:#555")
            g, hl = self._section(T("Help"), "help", QVBoxLayout, False); lay.addWidget(g)
            hl.addWidget(help_)
            lay.addStretch(1)

            self.btn_plate.clicked.connect(lambda *_a: self.create_plate())
            self.btn_loft.clicked.connect(lambda *_a: self.create_loft())
            self.btn_convert.clicked.connect(lambda *_a: self.convert_faces())
            self.btn_loft_upd.clicked.connect(lambda *_a: self.update_loft())
            self.btn_apply.clicked.connect(lambda *_a: self.apply_material())
            self.btn_hole.clicked.connect(lambda *_a: self.arm("hole"))
            self.btn_hole_clear.clicked.connect(lambda *_a: self.clear_holes())
            self.btn_gusset.clicked.connect(lambda *_a: self.arm("gusset"))
            self.btn_rib.clicked.connect(lambda *_a: self.arm("rib"))
            self.btn_tabs.clicked.connect(lambda *_a: self.arm("tabs"))
            self.btn_hinge.clicked.connect(lambda *_a: self.arm("hinge"))
            self.btn_hem.clicked.connect(lambda *_a: self.arm("hem"))
            self.btn_jog.clicked.connect(lambda *_a: self.arm("jog"))
            self.btn_form.clicked.connect(lambda *_a: self.arm("form"))
            self.btn_corner.clicked.connect(lambda *_a: self.arm("corner"))
            self.btn_notch.clicked.connect(lambda *_a: self.arm("notch"))
            self.btn_lance.clicked.connect(lambda *_a: self.arm("lance"))
            self.btn_form_clear.clicked.connect(lambda *_a: self.clear_forms())
            self.btn_bom.clicked.connect(lambda *_a: self.export_bom())
            self.btn_flat.clicked.connect(lambda: self.set_flat(True))
            self.btn_fold.clicked.connect(lambda: self.set_flat(False))
            self._material_defaults()
            self.refresh()

        def _section(self, title, key, layout_cls, open_default):
            """A section that folds away: a header with an arrow, its content under it.
            Whether it is open is remembered between sessions."""
            from PySide6.QtCore import QSettings

            box = QWidget()
            v = QVBoxLayout(box); v.setContentsMargins(0, 2, 0, 2); v.setSpacing(2)
            head = QToolButton(box)
            head.setText(title); head.setCheckable(True)
            head.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            from PySide6.QtWidgets import QSizePolicy
            head.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            head.setStyleSheet("QToolButton { border: none; font-weight: 600; padding: 3px 2px;"
                               " text-align: left; }")
            body = QWidget(box)
            body.setObjectName("sheetmetal_section_body")
            body.setStyleSheet("#sheetmetal_section_body { border: 1px solid palette(mid);"
                               " border-radius: 4px; }")
            inner = layout_cls(body)
            v.addWidget(head); v.addWidget(body)
            st = QSettings()
            name = f"sheetmetal/section/{key}"
            val = st.value(name, None)
            shown = open_default if val is None else str(val).lower() in ("true", "1")

            def apply(on, save=True):
                head.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
                body.setVisible(on)
                if save:
                    QSettings().setValue(name, bool(on))

            head.setChecked(shown)
            head.toggled.connect(apply)
            apply(shown, save=False)
            self.sections[key] = head
            head._sm_box = box
            return box, inner

        def _pair(self, a, b):
            w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(a); h.addWidget(b); return w

        def _toggle_handles(self, on):
            self.tool.enabled = bool(on); self.app.viewport.update()

        def _material_defaults(self, *_a):
            key = self.mat.currentData() or "steel"
            m = rules.material(key)
            self.r.set_metres(m["rmin"] * self.t.metres())
            if (self.kmode.currentData() or "din6935") == "fixed":
                self.k.blockSignals(True); self.k.setValue(m["k"]); self.k.blockSignals(False)
            self._k_changed()

        def k_settings(self):
            """``(mode, fixed value, table)`` of the panel's K-factor choice."""
            mode = self.kmode.currentData() or "din6935"
            table = rules.parse_table(self.ktable.text())
            return mode, float(self.k.value()), table

        def _k_changed(self, *_a):
            from PySide6.QtCore import QSettings
            mode, kval, table = self.k_settings()
            self.k.setEnabled(mode == "fixed")
            self.ktable.setEnabled(mode == "table")
            bad = mode == "table" and table is None
            self.ktable.setStyleSheet("color:#b00000" if bad else "")
            QSettings().setValue("sheetmetal/k_mode", mode)
            if table is not None:
                QSettings().setValue("sheetmetal/k_table", rules.table_text(table))
            probe = {"t": self.t.metres(), "r": self.r.metres(), "k": kval, "k_mode": mode,
                     "k_table": table or rules.DEFAULT_TABLE}
            k = rules.k_factor(probe)
            r_t = probe["r"] / probe["t"] if probe["t"] > 0 else 0.0
            self.kinfo.setText(T("K used: {k} (r/t = {q})", k=f"{k:.3f}", q=f"{r_t:.2f}")
                               + ("  " + T("table unreadable: default table used") if bad else ""))

        def showEvent(self, ev):                             # noqa: N802
            self.refresh_units()
            super().showEvent(ev)

        def refresh_units(self):
            for b in self.boxes:
                b.refresh()

        def settings(self):
            self.refresh_units()
            mode, kval, table = self.k_settings()
            return {"t": self.t.metres(), "material": self.mat.currentData() or "steel",
                    "r": self.r.metres(), "k": kval, "k_mode": mode,
                    "k_table": [list(x) for x in (table or rules.DEFAULT_TABLE)],
                    "flange_min": float(self.fmin.value()), "corner_gap": self.gap.metres(),
                    "relief": bool(self.relief.isChecked())}

        # ---- actions
        def _k_into(self, part):
            s = self.settings()
            part["k_mode"] = s["k_mode"]; part["k_table"] = s["k_table"]; part["k"] = s["k"]
            return part

        def _add_group(self, part, name):
            from core.history import SnapshotImport
            vp = self.app.viewport
            self._k_into(part)
            g = new_group(part, name)

            def mutate(scene):
                scene.groups.append(g)

            vp.history.execute(SnapshotImport(mutate))
            try:
                vp.scene.selection.clear(); vp.scene.selection.add(g)
            except Exception:                                # noqa: BLE001
                pass
            vp.notify_scene_changed(); vp.update()
            self.refresh()
            return g

        def _selected_face(self):
            """A flat face selected in the model: ``(origin, u, v, poly 2D)`` or None."""
            try:
                sel = list(self.app.viewport.scene.selection)
            except Exception:                                # noqa: BLE001
                return None
            for it in sel:
                if hasattr(it, "vertices") and not hasattr(it, "mesh"):
                    try:
                        P = np.array([[v.x(), v.y(), v.z()] for v in it.vertices], float)
                    except Exception:                        # noqa: BLE001
                        try:
                            P = np.array([[v.pos.x(), v.pos.y(), v.pos.z()] for v in it.vertices], float)
                        except Exception:                    # noqa: BLE001
                            continue
                    if len(P) < 3:
                        continue
                    n = np.zeros(3)
                    for i in range(len(P)):
                        n += np.cross(P[i], P[(i + 1) % len(P)])
                    if np.linalg.norm(n) < 1e-12:
                        continue
                    n /= np.linalg.norm(n)
                    u = P[1] - P[0]; u /= np.linalg.norm(u); v = np.cross(n, u)
                    poly = [[float(np.dot(q - P[0], u)), float(np.dot(q - P[0], v))] for q in P]
                    return P[0], u, v, poly
            return None

        def _faces_to_convert(self):
            """``(polygons in world metres, loose faces, groups)`` from the selection; with
            nothing selected, every loose face of the model."""
            scene = self.app.viewport.scene
            sel = list(getattr(scene, "selection", []) or [])
            polys, loose, groups = [], [], []

            def loop(vs, xf=None):
                out = []
                for v in vs:
                    q = v if hasattr(v, "x") else getattr(v, "pos", v)
                    q = getattr(q, "position", q)
                    if xf is not None:
                        q = xf.map(q)
                    out.append([float(q.x()), float(q.y()), float(q.z())])
                return out

            def pts(f, xf=None):
                """A face: its outline, with its holes (perforations kept)."""
                holes = [loop(h, xf) for h in (getattr(f, "holes", None) or [])]
                return (loop(f.vertices, xf), holes) if holes else loop(f.vertices, xf)

            for it in sel:
                if hasattr(it, "mesh") and part_of(it) is None:
                    groups.append(it)
                    for f in it.mesh.faces:
                        polys.append(pts(f, getattr(it, "xform", None)))
                elif hasattr(it, "vertices") and not hasattr(it, "mesh"):
                    loose.append(it); polys.append(pts(it))
            if not sel:
                for f in list(scene.mesh.faces):
                    loose.append(f); polys.append(pts(f))
            return polys, loose, groups

        def convert_faces(self):
            from core.history import SnapshotImport
            polys, loose, groups = self._faces_to_convert()
            if not polys:
                self.info.setText(T("Select the faces of the sheet first."))
                return None
            s = self.settings()
            part = self._k_into(MF.new_surface(polys, t=s["t"], material=s["material"], k=s["k"]))
            part["r"] = s["r"] if s["r"] > 0 else part["r"]
            part["side"] = self.sf_side.currentData() or "mid"
            if not MF.orientable(part["tris"]):
                self.info.setText(T("These faces cannot all be turned one way (like a Möbius strip): "
                                    "there is no inside or outside to put the thickness on."))
                return None
            g = new_group(part, T("Sheet {t}", t=fmt_fine(s["t"])))
            vp = self.app.viewport

            def mutate(scene):
                m = scene.mesh
                border = []
                for f in loose:
                    try:
                        for lp in (f.loop, *f.hole_loops):
                            for i in range(len(lp)):
                                e = m.find_edge(lp[i], lp[(i + 1) % len(lp)])
                                if e is not None:
                                    border.append(e)
                    except Exception:                        # noqa: BLE001
                        pass
                for f in loose:
                    try:
                        m.remove_face(f)
                    except Exception:                        # noqa: BLE001
                        pass
                for e in border:                              # the outline goes with its faces
                    try:
                        if not e.faces and e in m.edges:
                            m.remove_edge(e)
                    except Exception:                        # noqa: BLE001
                        pass
                for old in groups:
                    if old in scene.groups:
                        scene.groups.remove(old)
                scene.groups.append(g)

            vp.history.execute(SnapshotImport(mutate))
            try:
                vp.scene.selection.clear(); vp.scene.selection.add(g)
            except Exception:                                # noqa: BLE001
                pass
            vp.notify_scene_changed(); vp.update()
            self.refresh()
            return g

        def create_plate(self):
            s = self.settings()
            face = self._selected_face()
            if face is not None:
                o, u, v, poly = face
                part = M.new_plate(o, u, v, poly, t=s["t"], material=s["material"], r=s["r"], k=s["k"])
                # the plate sits on the face: its mid-surface half a thickness above
                n = np.cross(u, v)
                part["base"]["origin"] = (np.asarray(o) + n * s["t"] / 2).tolist()
            else:
                part = M.rectangle(self.w.metres(), self.d.metres(), origin=(0, 0, s["t"] / 2),
                                   t=s["t"], material=s["material"], r=s["r"], k=s["k"])
            part.update(flange_min=s["flange_min"], corner_gap=s["corner_gap"], relief=s["relief"])
            return self._add_group(part, T("Sheet {t}", t=fmt_fine(s["t"])))

        def _loft_part(self):
            s = self.settings()

            def sec(shape, a, b, n):
                if shape == "rect":
                    return {"shape": "rect", "w": a.metres(), "d": b.metres()}
                if shape == "ellipse":
                    return {"shape": "ellipse", "w": a.metres(), "d": b.metres()}
                if shape == "polygon":
                    return {"shape": "polygon", "n": int(n.value()), "dia": a.metres()}
                return {"shape": "circle", "dia": a.metres()}

            part = LO.new_loft(sec(self.bshape.currentData(), self.b1, self.b2, self.bn),
                               sec(self.tshape.currentData(), self.t1, self.t2, self.tn),
                               self.hh.metres(), offset=(self.ox.metres(), self.oy.metres()),
                               t=s["t"], material=s["material"], k=s["k"],
                               segments=int(self.seg.value()), seam=int(self.seam.value()))
            part["flange_min"] = s["flange_min"]
            part["tilt"] = [float(self.tx.value()), float(self.ty.value())]
            return part

        def _drawn_outlines(self):
            """Closed outlines drawn in the model and selected: faces, or closed chains of
            selected lines (a circle drawn without its face). ``[(points, faces, edges)]``."""
            scene = self.app.viewport.scene
            sel = list(getattr(scene, "selection", []) or [])

            def xyz(q):
                q = q if hasattr(q, "x") else getattr(q, "position", getattr(q, "pos", q))
                return (round(float(q.x()), 9), round(float(q.y()), 9), round(float(q.z()), 9))

            out = []
            faces = [it for it in sel if hasattr(it, "vertices") and not hasattr(it, "mesh")]
            for f in faces:
                out.append(([list(xyz(v)) for v in f.vertices], [f], [], True))
            segs = []
            for it in sel:
                if hasattr(it, "a") and hasattr(it, "b") and not hasattr(it, "vertices"):
                    segs.append((xyz(it.a), xyz(it.b), it))
                elif hasattr(it, "v0") and hasattr(it, "v1") and not hasattr(it, "vertices"):
                    segs.append((xyz(it.v0), xyz(it.v1), it))
            on_faces = set()
            for f in faces:
                vs = [xyz(v) for v in f.vertices]
                for i in range(len(vs)):
                    on_faces.add(frozenset((vs[i], vs[(i + 1) % len(vs)])))
            segs = [sg for sg in segs if frozenset((sg[0], sg[1])) not in on_faces]
            nxt = {}
            for a, b, e in segs:
                nxt.setdefault(a, []).append((b, e)); nxt.setdefault(b, []).append((a, e))
            used = set()

            def walk(start):
                pts = [start]; edges = []; cur = start
                while True:
                    cands = [(b, e) for b, e in nxt.get(cur, []) if id(e) not in used]
                    if not cands:
                        return pts, edges, False
                    b, e = cands[0]; used.add(id(e)); edges.append(e)
                    if b == start:
                        return pts, edges, True
                    pts.append(b); cur = b

            # open chains first, from one of their two ends
            for start in [q for q, lst in nxt.items() if len(lst) == 1]:
                if all(id(e) in used for _b, e in nxt[start]):
                    continue
                pts, edges, _closed = walk(start)
                if len(pts) >= 2:
                    out.append(([list(p) for p in pts], [], edges, False))
            for start in list(nxt):
                if all(id(e) in used for _b, e in nxt[start]):
                    continue
                pts, edges, closed = walk(start)
                if closed:
                    out.append(([list(p) for p in pts], [], edges, True))
            return out

        def create_loft(self):
            outlines = self._drawn_outlines()
            if len(outlines) == 2:
                if outlines[0][3] != outlines[1][3]:
                    self.info.setText("<span style='color:#c0392b'>" + T(
                        "One outline is closed and the other open: select two closed outlines "
                        "or two open curves.") + "</span>")
                    return None
                return self.loft_between(outlines)
            if len(outlines) == 1 or len(outlines) > 2:
                self.info.setText("<span style='color:#c0392b'>" + T(
                    "Select exactly two closed outlines (for example a rectangle and a circle), "
                    "or nothing to use the values of the Sheet loft section.") + "</span>")
                return None
            try:
                part = self._loft_part()
                LO.rulings(part)
            except ValueError as exc:
                msg = (T("Both sections must be convex.") if "convex" in str(exc)
                       else T("No developable sheet between these sections (top tilted too far?)."))
                self.info.setText("<span style='color:#c0392b'>" + msg + "</span>")
                return
            return self._add_group(part, T("Sheet loft {t}", t=fmt_fine(part["t"])))

        def loft_between(self, outlines):
            """A sheet loft between the two outlines drawn and selected in the model; the
            outlines are used up (one undo step brings them back)."""
            from core.history import SnapshotImport
            s = self.settings()
            (pa, fa, ea, closed), (pb, fb, eb, _c2) = sorted(outlines, key=lambda o: np.mean(np.asarray(o[0])[:, 2]))
            try:
                if closed:
                    part = LO.new_loft_between(pa, pb, t=s["t"], material=s["material"], k=s["k"],
                                               seam=int(self.seam.value()))
                else:
                    part = LO.new_loft_open(pa, pb, t=s["t"], material=s["material"], k=s["k"])
                LO.rulings(part)
            except ValueError as exc:
                msg = (T("Both sections must be convex.") if "convex" in str(exc)
                       else T("No developable sheet between these sections (top tilted too far?)."))
                self.info.setText("<span style='color:#c0392b'>" + msg + "</span>")
                return None
            part["flange_min"] = s["flange_min"]
            self._k_into(part)
            g = new_group(part, T("Sheet loft {t}", t=fmt_fine(part["t"])))
            vp = self.app.viewport
            faces = fa + fb; edges = ea + eb

            def mutate(scene):
                m = scene.mesh
                border = list(edges)
                for f in faces:
                    try:
                        for lp in (f.loop, *f.hole_loops):
                            for i in range(len(lp)):
                                e = m.find_edge(lp[i], lp[(i + 1) % len(lp)])
                                if e is not None:
                                    border.append(e)
                    except Exception:                        # noqa: BLE001
                        pass
                for f in faces:
                    try:
                        m.remove_face(f)
                    except Exception:                        # noqa: BLE001
                        pass
                for e in border:
                    try:
                        if not e.faces and e in m.edges:
                            m.remove_edge(e)
                    except Exception:                        # noqa: BLE001
                        pass
                scene.groups.append(g)

            vp.history.execute(SnapshotImport(mutate))
            try:
                vp.scene.selection.clear(); vp.scene.selection.add(g)
            except Exception:                                # noqa: BLE001
                pass
            vp.notify_scene_changed(); vp.update()
            self.refresh()
            return g

        def update_loft(self):
            g = self.tool.group()
            part = part_of(g) if g is not None else None
            if part is None or part.get("kind") != "loft" or "bottom3" in part:
                return
            new = self._loft_part()
            new["origin"] = part["origin"]; new["flat"] = part.get("flat", False)
            if part.get("holes"):
                new["holes"] = copy.deepcopy(part["holes"])      # anchored in 3D: they follow
            try:
                LO.rulings(new)
            except ValueError:
                self.info.setText("<span style='color:#c0392b'>"
                                  + T("No developable sheet between these sections (top tilted too far?).")
                                  + "</span>")
                return
            self.tool.commit(g, new)
            self.refresh()

        def apply_material(self):
            g = self.tool.group()
            part = part_of(g) if g is not None else None
            if part is None:
                return
            s = self.settings()
            p = copy.deepcopy(part)
            p.update({"t": s["t"], "material": s["material"], "k": s["k"], "k_mode": s["k_mode"],
                      "k_table": s["k_table"], "flange_min": s["flange_min"],
                      "corner_gap": s["corner_gap"], "relief": s["relief"]})
            if p.get("kind") == "folded":
                p["r"] = s["r"]
            self.tool.commit(g, p)
            self.refresh()

        def export_dxf(self, path=None):
            """One DXF with the flat pattern of every sheet part selected (side by side, each
            named under it when there are several)."""
            from . import dxf
            groups = self.tool.groups()
            if not groups:
                self.info.setText("<span style='color:#c0392b'>"
                                  + T("Select one or more sheet parts first.") + "</span>")
                return None
            import os
            import re
            if len(groups) > 1 and self.dxf_each.isChecked():
                return self._export_each(groups, path)
            if not isinstance(path, str) or not path:
                from PySide6.QtCore import QSettings
                from PySide6.QtWidgets import QFileDialog
                folder = QSettings().value("sheetmetal/dxf_dir", "") or ""
                cur = getattr(self.app.window, "_current_path", None) if hasattr(self.app, "window") else None
                if not folder and cur:
                    folder = str(os.path.dirname(str(cur)))
                if not folder:
                    folder = os.path.expanduser("~")
                name = groups[0].name if len(groups) == 1 else T("flat patterns")
                stem = re.sub(r"[^\w .-]+", "_", name or "sheet").strip() or "sheet"
                path, _flt = QFileDialog.getSaveFileName(self, T("Export the flat pattern (DXF)…"),
                                                         os.path.join(folder, stem + ".dxf"), "DXF (*.dxf)")
                if not path:
                    return None
                if not path.lower().endswith(".dxf"):
                    path += ".dxf"
                QSettings().setValue("sheetmetal/dxf_dir", os.path.dirname(path))
            u = _units()
            try:
                unit = u.model_unit()
            except Exception:                                # noqa: BLE001
                unit = "mm"
            labels = self.dxf_labels()
            if len(groups) == 1:
                text = dxf.dxf_text(part_of(groups[0]), unit, labels)
            else:
                names = []
                for i, g in enumerate(groups, 1):
                    nm = g.name or T("Sheet")
                    names.append(f"{i}. {nm}" if [x.name for x in groups].count(g.name) > 1 else nm)
                text = dxf.dxf_text_many([(part_of(g), n) for g, n in zip(groups, names)], unit, labels)
            dxf.save(path, text)
            self.info.setText(self.info.text() + "<br>" + T("Saved: {p} ({n} flat patterns)", p=path, n=len(groups)))
            return path

        def _start_folder(self):
            import os
            from PySide6.QtCore import QSettings
            folder = QSettings().value("sheetmetal/dxf_dir", "") or ""
            cur = getattr(self.app.window, "_current_path", None) if hasattr(self.app, "window") else None
            if not folder and cur:
                folder = str(os.path.dirname(str(cur)))
            return folder or os.path.expanduser("~")

        def _export_each(self, groups, folder=None):
            """A DXF per part in ``folder`` (asked for when not given), each named after its
            part; a name already used gets a number. Returns the paths written."""
            import os
            import re
            from PySide6.QtCore import QSettings
            from . import dxf
            if not isinstance(folder, str) or not folder:
                from PySide6.QtWidgets import QFileDialog
                folder = QFileDialog.getExistingDirectory(self, T("Folder for the DXF files"),
                                                          self._start_folder())
                if not folder:
                    return None
            QSettings().setValue("sheetmetal/dxf_dir", folder)
            u = _units()
            try:
                unit = u.model_unit()
            except Exception:                                # noqa: BLE001
                unit = "mm"
            labels = self.dxf_labels()
            paths, taken = [], set()
            for g in groups:
                stem = re.sub(r"[^\w .-]+", "_", g.name or T("Sheet")).strip() or "sheet"
                name, n = stem, 2
                while name.lower() in taken or os.path.exists(os.path.join(folder, name + ".dxf")):
                    name = f"{stem} {n}"; n += 1
                taken.add(name.lower())
                path = os.path.join(folder, name + ".dxf")
                dxf.save(path, dxf.dxf_text(part_of(g), unit, labels))
                paths.append(path)
            self.info.setText(self.info.text() + "<br>" + T("Saved {n} DXF files in {f}", n=len(paths), f=folder))
            return paths

        def dxf_labels(self):
            return {"up": T("UP"), "down": T("DOWN"), "rib": T("RIB"),
                    "brake_step": float(self.brake.value()),
                    "style": self.bstyle.currentData(), "measure": self.bmeasure.currentData(),
                    "hole_polylines": bool(self.hole_poly.isChecked())}

        # ---- clicks on the part: holes, gussets, ribs
        def arm(self, mode):
            """The next click on a sheet part in the model places holes, gussets or ribs; for
            tabs and hinges (between the two selected parts) the preview shows at once and a
            click in the model applies it."""
            self.tool.end_dims()
            self._reset_plane()
            if mode == "hinge" and len([g for g in self.tool.groups()
                                        if part_of(g).get("kind") == "folded"]) != 2:
                mode = "hinge1"                              # one part: hinge on an edge + a new leaf
            if mode in ("tabs", "hinge"):
                plan = self._pair_plan(mode)
                if plan is None or plan.get("error"):
                    self._say(plan["error"] if plan else
                              T("Select exactly two folded sheet parts (a gusset and its part, two plates...)."))
                    self.tool.mode = None; self.tool.ghost = None; self.app.viewport.update()
                    return
                self.tool.mode = mode
                self.tool.ghost = plan["ghost"]; self.tool.ghost_at = None
                self.info.setText("<b>" + T("Preview: click in the model to apply, Esc to cancel.") + "</b>")
                self.app.viewport.update()
                return
            self.tool.mode = mode
            self.tool.ghost = None
            self.tool._armed_tool = getattr(self.app.viewport, "active_tool", None)
            self.tool.take_keys()
            msg = {"hinge1": T("Click near a free edge: it gets the hinge and a new leaf (Esc: cancel). "
                               "Two plates selected: the hinge joins them."),
                   "hem": T("Click near a free edge: it gets the hem (Esc: cancel)."),
                   "corner": T("Click near a corner of a face (Esc: cancel)."),
                   "mirror": T("Click a sheet made from faces where the symmetry plane goes (Esc: cancel)."),
                   "seam": T("Click near the edge to open or close (Esc: cancel)."),
                   "cut": T("Click a sheet made from faces where it is to be cut (Esc: cancel)."),
                   "notch": T("Click near a free edge: it gets the notch (Esc: cancel)."),
                   "lance": T("Click on a flat face: the lanced tab goes there (Esc: cancel)."),
                   "jog": T("Click near a free edge: it gets the jog (Esc: cancel)."),
                   "form": T("Click on a flat face of a folded part to place the tools (Esc: cancel)."),
                   "hole": T("Click on a flat face of a sheet part to place the holes (Esc: cancel)."),
                   "gusset": T("Click on a flange: its bend gets the gussets (Esc: cancel)."),
                   "rib": T("Click on a flange: its bend gets the ribs (Esc: cancel).")}[mode]
            self.info.setText("<b>" + msg + "</b>")
            self.app.viewport.update()

        def _sheet_groups(self):
            try:
                return [g for g in self.app.viewport.scene.groups if is_sheet(g)]
            except Exception:                                # noqa: BLE001
                return []

        def _hit(self, O, D, kinds=("folded", "surface")):
            """The nearest sheet part under a ray: ``(group, part, hit)``."""
            best = None
            for g in self._sheet_groups():
                part = part_of(g)
                if part.get("flat") or part.get("kind") not in kinds:
                    continue
                if part["kind"] == "folded":
                    h = FT.ray_panel(part, O, D)
                elif part["kind"] == "loft":
                    h = FT.ray_tris([T3 for T3, _T2 in LO.facets(part)], O, D)
                else:
                    h = FT.ray_surface(part, O, D)
                    if part.get("mirror"):                   # the mirror image answers for the half
                        n_ = np.asarray(part["mirror"]["n"], float)
                        D_ = np.asarray(D, float); D2 = D_ - 2 * float(D_ @ n_) * n_
                        h2 = FT.ray_surface(part, SY.reflect(np.asarray(O, float), part["mirror"]), D2)
                        if h2 is not None and (h is None or h2[0] < h[0]):
                            h = h2
                if h is not None and (best is None or h[0] < best[2][0]):
                    best = (g, part, h)
            return best

        def _say(self, text, bad=True):
            col = "#c0392b" if bad else "#1a7f4b"
            self.info.setText(f"<span style='color:{col}'>" + text + "</span>")

        TOOL_SECTIONS = ("new", "material", "loft", "holes", "reinf", "edges", "cuts", "symmetry", "forming",
                         "assembly", "rules")

        def focus_section(self, key):
            """Open the settings a toolbar button needs and fold the other tool sections away,
            so the panel shows just that (the selected part's section stays as it is)."""
            for k in self.TOOL_SECTIONS:
                head = self.sections.get(k)
                if head is not None and head.isChecked() != (k == key):
                    head.setChecked(k == key)
            head = self.sections.get(key)
            if head is not None:
                try:
                    self._scroll.ensureWidgetVisible(head._sm_box, 0, 0)
                except Exception:                            # noqa: BLE001
                    pass
            dock = getattr(self, "_dock", None)
            if dock is not None:
                try:
                    self.app.show_panel(dock)
                except Exception:                            # noqa: BLE001
                    pass

        def _corner_changed(self):
            from PySide6.QtCore import QSettings
            QSettings().setValue("sheetmetal/lip_corner", self.lip_corner.currentData())
            items = [(g, part_of(g)) for g in self.tool.groups() if part_of(g).get("kind") == "folded"]
            items = [(g, p) for g, p in items if M.auto_corners(p, self.lip_corner.currentData()) != p]
            if items:
                self.tool.commit_many(items)
                self.refresh()

        def _rearm(self):
            if self.tool.mode in ("tabs", "hinge"):
                self.arm(self.tool.mode)

        def _pair_plan(self, mode):
            """The tab joint or hinge the two selected parts would get, with its preview."""
            gs = [g for g in self.tool.groups() if part_of(g).get("kind") == "folded"]
            if len(gs) != 2:
                return None
            ga, gb = gs
            err = None
            for a, b in ((ga, gb), (gb, ga)):
                pa, pb = part_of(a), part_of(b)
                try:
                    if mode == "tabs":
                        na, nb, info = FT.tab_joint(pa, pb, self.tn_.value(), self.tw.metres() or None,
                                                    self.tgap.metres())
                    else:
                        na, nb, info = FT.hinge_plan(pa, pb, self.hpin.metres(), self.hk.metres(),
                                                     self.hgap.metres(), self.hclear.metres(),
                                                     -1.0 if self.hflip.isChecked() else 1.0)
                except ValueError as ex:
                    err = err or str(ex)
                    continue
                return {"a": a, "b": b, "na": na, "nb": nb, "info": info,
                        "ghost": self._pair_ghost(mode, na, nb, info, a, b)}
            msgs = {"slot_edge": T("A slot would cut the edge of a bent face: move the parts so the "
                                   "tabs land on a flat face, or on the base plate's edge."),
                    "hinge_short": T("The common edge is too short for three knuckles."),
                    "hinge_none": T("No two edges lie side by side in one plane: put the plates edge to "
                                    "edge (a small gap is fine)."),
                    "no_contact": T("No edge of one part rests on a face of the other: move them together first.")}
            return {"error": msgs.get(err, msgs["no_contact"] if mode == "tabs" else msgs["hinge_none"])}

        def _pair_ghost(self, mode, na, nb, info, a, b):
            lines = []
            if mode == "tabs":
                pa, _ = M.panels(na); pb, _ = M.panels(nb)
                base = pa[0]
                for tb in na["tabs"]:
                    a2, b2 = base.edge(tb["edge"])
                    for q in [FT.tab_points(dict(na, tabs=[tb]), base, tb["edge"], a2, b2)]:
                        if q:
                            lines.append([base.world(x) for x in q])
                for h in nb.get("holes", []):
                    if h.get("joint") == na.get("uid"):
                        pan = pb[int(h["panel"])]
                        lines.append([pan.world(x) for x in FT.hole_outline(h, 4)])
                txt = T("{n} tabs on {e} edges of {a}, slots in {b}", n=info["count"], e=info["edges"],
                        a=a.name, b=b.name)
                return {"lines": lines, "ok": True, "text": txt, "fill": True}
            for part in (na, nb):
                for c0, c1, R, e, n, o in FT.hinge_tubes(part):
                    ring = lambda c: [c + R * (math.cos(t_) * n + math.sin(t_) * o)          # noqa: E731
                                      for t_ in np.linspace(0, 2 * math.pi, 20, endpoint=False)]
                    lines.append(ring(c0)); lines.append(ring(c1))
                    lines.append([c0 + n * R, c1 + n * R, c1 - n * R, c0 - n * R])
            txt = T("{n} knuckles · pin Ø {d} · length {k}", n=info["count"], d=fmt_len(self.hpin.metres()),
                    k=fmt_len(self.hk.metres()))
            return {"lines": lines, "ok": True, "text": txt, "fill": False}

        def pick(self, O, D):
            """What a click does while a mode is armed (``O``, ``D``: the click's ray)."""
            mode = self.tool.mode
            self.tool.mode = None
            if mode == "hinge" and len([g for g in self.tool.groups()
                                        if part_of(g).get("kind") == "folded"]) != 2:
                mode = "hinge1"                              # one part: hinge on an edge + a new leaf
            if mode in ("tabs", "hinge"):
                plan = self._pair_plan(mode)
                if plan is None or plan.get("error"):
                    return None
                self.tool.commit_many([(plan["a"], plan["na"]), (plan["b"], plan["nb"])])
                self.refresh()
                return (plan["a"], plan["b"])
            if mode == "hole":
                return self.place_holes(O, D)
            if mode == "hinge1":
                plan = self._plan_hinge1(O, D)
                if plan is None or plan.get("why"):
                    self._say(plan["why"] if plan else T("Click near a free edge of a folded part."))
                    return None
                return self._apply_hinge1(plan)
            if mode in ("hem", "jog"):
                plan = self._plan_edge(O, D, mode)
                if plan is None or plan.get("why"):
                    self._say(plan["why"] if plan else T("Click near a free edge of a folded part."))
                    return None
                self.tool.commit(plan["group"], plan["new"]); self.refresh()
                return plan["group"]
            if mode in ("corner", "notch", "lance"):
                plan = self._plan_cut(O, D, mode)
                if plan is None or plan.get("why"):
                    self._say(plan["why"] if plan else T("No flat face of a folded sheet part there."))
                    return None
                self.tool.commit(plan["group"], plan["new"]); self.refresh()
                return plan["group"]
            if mode == "seam":
                plan = self._plan_seam(O, D)
                if plan is None or plan.get("why"):
                    self._say(plan["why"] if plan else T("No sheet made from faces there."))
                    return None
                self.tool.commit(plan["group"], plan["new"]); self.refresh()
                return plan["group"]
            if mode in ("mirror", "cut"):
                plan = self._plan_plane(O, D, mode)
                if plan is not None and plan.get("stage"):
                    self._pick_plane_ref(plan)
                    self.tool.mode = mode                    # still armed: next, the rest of the plane or the sheet
                    return None
                if plan is None or plan.get("why"):
                    self._say(plan["why"] if plan else T("No sheet made from faces there."))
                    return None
                if mode == "mirror":
                    self.tool.commit(plan["group"], plan["new"])
                    self._sync_mirrors(plan["group"])
                else:
                    self._add_part_with(plan["group"], plan["new"], plan["other"],
                                        T("{name} (cut)", name=plan["group"].name or T("Sheet")))
                self.refresh()
                return plan["group"]
            if mode == "form":
                plan = self._plan_forms(O, D)
                if plan is None:
                    self._say(T("Click on a flat face of a folded part."))
                    return None
                if plan["why"]:
                    self._say(Tool.reason_text((plan["why"], None)))
                    return None
                new = copy.deepcopy(plan["part"])
                new["forms"] = list(new.get("forms", [])) + plan["forms"]
                self.tool.commit(plan["group"], new); self.refresh()
                return plan["group"]
            if mode in ("gusset", "rib"):
                hit = self._hit(O, D, ("folded",))
                if hit is None or hit[2][1] == 0:
                    self._say(T("Click on a flange (not on the base plate)."))
                    return None
                g, part, h = hit
                at = self._bend_places(part, h, mode)[0]
                return self.add_gussets(g, part, h[1], at) if mode == "gusset" else self.add_ribs(g, part, h[1], at)
            return None

        def _hole_list(self):
            if self.hshape.currentData() == "slot":
                return lambda c, ax: [{"c": q["c"], "w": self.hd.metres(), "h": self.hw.metres(),
                                       "a": math.atan2(ax[1], ax[0])}
                                      for q in FT.row_of_holes(c, ax, 1.0, self.hn.value(), self.hp.metres())]
            return lambda c, ax: FT.row_of_holes(c, ax, self.hd.metres(), self.hn.value(), self.hp.metres())

        SNAP = 0.005          # hole rows snap to the face's middle, and to round distances

        def _snap_row(self, pan, c, ax, n=1, pitch=0.0):
            """Snap a row's centre in a panel (or any 2D outline): a typed dimension wins;
            else to the panel's middle when near, else its distance to the nearest side to a
            round value. The distances go to the centre of the row's end feature nearest each
            side. Returns (row centre, distances ← → ↓ ↑)."""
            P = np.asarray(pan.poly if hasattr(pan, "poly") else pan, float)
            half = (max(int(n), 1) - 1) * float(pitch) / 2 * np.abs(np.asarray(ax, float))
            lo, hi = P.min(0) + half, P.max(0) - half
            c = np.array(c, float)
            locks = self.tool.dims["locks"]
            for k in (0, 1):
                if k in locks:
                    side, v = locks[k]
                    c[k] = lo[k] + v if side == "lo" else hi[k] - v
                    continue
                mid = (lo[k] + hi[k]) / 2
                if abs(c[k] - mid) < 0.04 * (hi[k] - lo[k]):
                    c[k] = mid
                else:
                    near_lo = c[k] - lo[k] < hi[k] - c[k]
                    d = (c[k] - lo[k]) if near_lo else (hi[k] - c[k])
                    d = round(d / self.SNAP) * self.SNAP
                    c[k] = lo[k] + d if near_lo else hi[k] - d
            return c, (c[0] - lo[0], hi[0] - c[0], c[1] - lo[1], hi[1] - c[1])

        def _plan_holes(self, O, D):
            """What a click at this ray would cut: a dict with ``group``, ``part``, ``kind``,
            the holes and their outlines in 3D (``lines``), ``why`` (None when they fit)."""
            hit = self._hit(O, D, ("folded", "surface", "loft"))
            if hit is None:
                return None
            g, part, h = hit
            make = self._hole_list()
            out = {"group": g, "part": part, "kind": part["kind"], "why": None, "text": ""}
            spec = (T("Ø {d}", d=fmt_len(self.hd.metres())) if self.hshape.currentData() == "round"
                    else f"{fmt_len(self.hd.metres())} × {fmt_len(self.hw.metres())}")
            if self.hn.value() > 1:
                spec += " ×" + str(self.hn.value()) + " · " + T("pitch {p}", p=fmt_len(self.hp.metres()))
            if part["kind"] == "folded":
                pid = h[1]
                pans, _b = M.panels(part)
                pan = pans[pid]
                ax = (1.0, 0.0) if pid != 0 else tuple(FT.longest_edge_dir(pan.poly))
                c, dist = self._snap_row(pan, h[2], ax, self.hn.value(), self.hp.metres())
                holes = make(tuple(c), ax)
                out.update(pid=pid, holes=holes, why=FT.holes_fit(part, pid, holes))
                side = 1.0 if float(np.asarray(D) @ pan.N) < 0 else -1.0
                lift = pan.N * side * (float(part["t"]) / 2 + 1e-4)
                out["lines"] = [[pan.world(q) + lift for q in FT.hole_outline(x)] for x in holes]
                out["text"] = spec; out["dims"] = dist
                return out
            pt = np.asarray(h[2], float)
            if part["kind"] == "loft":
                fr = LO._ruling_frame(part)
                tau, mu = LO.sheet_coords(part, pt, fr)
                half = (max(self.hn.value(), 1) - 1) * self.hp.metres() / 2
                tau, mu, dist = LO.place_on_sheet(part, tau, mu, self.tool.dims["locks"], half, self.SNAP, fr)
                pt, fi = LO.sheet_point(part, tau, mu, fr)
                out["dims"] = dist
                T3 = LO.facets(part)[fi][0]
                n = np.cross(T3[1] - T3[0], T3[2] - T3[0]); n = n / max(np.linalg.norm(n), 1e-18)
                ax = np.cross(n, T3[1] - T3[0]); ax = ax / max(np.linalg.norm(ax), 1e-18)
                holes = []
                for q in make((0.0, 0.0), (1.0, 0.0)):
                    x = {k: v for k, v in q.items() if k not in ("c", "a")}
                    x.update({"p3": pt.tolist(), "ax3": ax.tolist(), "off": float(q["c"][0])})
                    holes.append(x)
                out.update(holes=holes, why=LO.holes_fit(part, holes))
                Y = np.cross(n, ax)
                side = 1.0 if float(np.asarray(D) @ n) < 0 else -1.0
                lines = []
                for q in make((0.0, 0.0), (1.0, 0.0)):
                    lines.append([pt + ax * e[0] + Y * e[1] + n * side * (float(part["t"]) / 2 + 1e-4)
                                  for e in FT.hole_outline(q)])
                out["lines"] = lines; out["text"] = spec
                return out
            # a part made from faces: the flat face under the click
            P3 = np.asarray(part["points"], float)
            tris = [tuple(t_) for t_ in part["tris"]]
            region, n0 = FT._plane_region(P3, tris, h[1])
            a0 = P3[tris[region[0]][0]]
            X = P3[tris[region[0]][1]] - a0; X = X / np.linalg.norm(X); Y = np.cross(n0, X)
            cnt = {}
            for r_ in region:
                t_ = tris[r_]
                for k in range(3):
                    e = (min(t_[k], t_[(k + 1) % 3]), max(t_[k], t_[(k + 1) % 3]))
                    cnt[e] = cnt.get(e, 0) + 1
            best = max((e for e, n_ in cnt.items() if n_ == 1),
                       key=lambda e: float(np.linalg.norm(P3[e[0]] - P3[e[1]])))
            d3 = P3[best[1]] - P3[best[0]]
            ax2 = np.array([float(d3 @ X), float(d3 @ Y)]); ax2 = ax2 / max(np.linalg.norm(ax2), 1e-18)
            reg2 = [(float((P3[v] - a0) @ X), float((P3[v] - a0) @ Y))
                    for v in sorted({v for r_ in region for v in tris[r_]})]
            c2, dist = self._snap_row(reg2, (float((pt - a0) @ X), float((pt - a0) @ Y)), ax2,
                                      self.hn.value(), self.hp.metres())
            pt = a0 + c2[0] * X + c2[1] * Y
            holes = make(tuple(c2), ax2)
            out["dims"] = dist
            side = 1.0 if float(np.asarray(D) @ n0) < 0 else -1.0
            lift = n0 * side * (float(part["t"]) / 2 + 1e-4)
            out["lines"] = [[a0 + q[0] * X + q[1] * Y + lift for q in FT.hole_outline(x)] for x in holes]
            if part.get("mirror"):
                out["lines"] += [[SY.reflect(q, part["mirror"]) for q in ln] for ln in out["lines"]]
            out.update(holes=holes, ti=h[1], point=pt, text=spec)
            return out

        def place_holes(self, O, D):
            plan = self._plan_holes(O, D)
            if plan is None:
                self._say(T("No flat face of a sheet part there."))
                return None
            g, part = plan["group"], plan["part"]
            if plan["why"]:
                self._say(Tool.reason_text((plan["why"], None)))
                return None
            if plan["kind"] == "folded":
                self.tool.commit(g, FT.add_holes(part, plan["pid"], plan["holes"]))
            elif plan["kind"] == "loft":
                new = copy.deepcopy(part); new["holes"] = list(part.get("holes", [])) + plan["holes"]
                self.tool.commit(g, new)
            else:
                pt = plan["point"]; make = self._hole_list()          # snapped / typed centre

                def outlines(a, X, Y, border):
                    c = (float((pt - a) @ X), float((pt - a) @ Y))
                    return [FT.hole_outline(x) for x in make(c, FT.longest_edge_dir(border))]
                try:
                    new = FT.cut_surface_holes(part, plan["ti"], outlines)
                except ValueError:
                    self._say(T("The holes must stay inside one flat face."))
                    return None
                self.tool.commit(g, new)
            self.refresh()
            return g

        def _plan_edge(self, O, D, mode):
            """A hem or jog on the free edge nearest the click: the new part and its preview."""
            hit = self._hit(O, D, ("folded",))
            if hit is None:
                return None
            g, part, h = hit
            pid, uv = h[1], h[2]
            edge = FT.nearest_free_edge(part, pid, uv)
            if edge is None:
                return {"group": g, "why": T("That face has no free edge left."), "lines": [], "text": ""}
            side = -1.0 if self.edge_flip.isChecked() else 1.0
            out = {"group": g, "why": None}
            try:
                if mode == "hem":
                    new, fid = FT.add_hem(part, pid, edge, self.hem_kind.currentData(), self.hem_len.metres(),
                                          self.hem_gap.metres(), side)
                    names = {"flat": T("Flat hem"), "open": T("Open hem"), "teardrop": T("Teardrop hem")}
                    out["text"] = names[self.hem_kind.currentData()] + " · " + fmt_len(self.hem_len.metres())
                    new_ids = [fid]
                else:
                    ang = math.radians(self.jog_ang.value())
                    new, fid = FT.add_jog(part, pid, edge, self.jog_off.metres(), self.jog_len.metres(), ang, side)
                    out["text"] = T("Jog {o} · then {l}", o=fmt_len(self.jog_off.metres()),
                                    l=fmt_len(self.jog_len.metres()))
                    new_ids = [f["id"] for f in new["flanges"] if f["id"] not in {x["id"] for x in part["flanges"]}]
            except ValueError as ex:
                why = {"hem_short": T("The hem is too short for its round."),
                       "jog_small": T("The jog's offset must be at least {v}", v=fmt_len(
                           FT.min_jog(part, math.radians(self.jog_ang.value()))))}.get(str(ex), str(ex))
                pans, _b = M.panels(part)
                a2, b2 = pans[pid].edge(edge)
                out.update(why=why, text=T("Jog") if mode == "jog" else T("Hem"),
                           lines=[[pans[pid].world(a2), pans[pid].world(b2)]])
                return out
            pans, _b = M.panels(new)
            out["lines"] = [[pans[i].world(q) for q in pans[i].poly] for i in new_ids]
            out["new"] = new
            return out

        def _new_problem(self, part, new):
            """The first problem ``new`` has that ``part`` had not, as text (None: none)."""
            seen = {(c, repr(v)) for c, _f, v in M.checks(part)}
            for c, _f, v in M.checks(new):
                if (c, repr(v)) not in seen and c not in ("collision",):
                    return Tool.reason_text((c, v))
            return None

        def _plan_cut(self, O, D, mode):
            """A corner broken, a notch in an edge or a lanced tab where the pointer is:
            ``{"group", "new", "why", "lines", "text", "dims", "dim_labels"}``."""
            hit = self._hit(O, D, ("folded",))
            if hit is None:
                return None
            g, part, h = hit
            pid, uv = h[1], np.asarray(h[2], float)
            pans, bends = M.panels(part)
            pan = pans[pid]
            vals = self.tool.dims.get("vals", {})
            out = {"group": g, "why": None, "lines": [], "text": ""}
            if mode == "corner":
                n = len(pan.poly)
                if pan.flange is not None and pan.flange.get("line") is not None:
                    out["why"] = T("A lanced tab's corners: set its end radius instead."); return out
                cand = [v for v in range(n) if pan.flange is None or v not in (0, 1)]
                taken = {f["edge"] for f in M.children(part, pid)}
                cand = [v for v in cand if v not in taken and (v - 1) % n not in taken]
                if not cand:
                    out["why"] = T("No free corner on that face (a flange or a bend on its edges)."); return out
                v = min(cand, key=lambda k: float(np.linalg.norm(np.asarray(pan.poly[k], float) - uv)))
                kind = self.cn_kind.currentData()
                if kind == "chamfer":
                    c = {"panel": pid, "v": v, "kind": "chamfer", "a": vals.get(0, self.cn_a.metres()),
                         "b": vals.get(1, self.cn_b.metres())}
                    out["dims"] = (c["a"], c["b"]); out["dim_labels"] = ("A", "B")
                    out["text"] = T("Chamfer")
                else:
                    c = {"panel": pid, "v": v, "kind": "round", "r": vals.get(0, self.cn_r.metres())}
                    out["dims"] = (c["r"],); out["dim_labels"] = ("R",)
                    out["text"] = T("Round corner")
                new = copy.deepcopy(part)
                new["corners"] = [x for x in new.get("corners", []) if (int(x["panel"]), int(x["v"])) != (pid, v)]
                zero = (kind == "chamfer" and min(c["a"], c["b"]) <= 1e-9) or (kind == "round" and c["r"] <= 1e-9)
                if not zero:
                    new["corners"].append(c)
                P = np.asarray(pan.poly[v], float)
                A = np.asarray(pan.poly[(v - 1) % n], float); B = np.asarray(pan.poly[(v + 1) % n], float)
                cut = None if zero else CU.corner_cut(pan.poly, v, c)
                if not zero and cut is None:
                    out["why"] = T("That corner is too small for this cut (or not convex).")
                if cut is not None:
                    pts = cut[0]
                    out["lines"] = [[pan.world(q) for q in pts], [pan.world(pts[0]), pan.world(P), pan.world(pts[-1])]]
                else:
                    out["lines"] = [[pan.world(A), pan.world(P), pan.world(B)]]
                if zero:
                    out["text"] = T("Corner put back square")
                out["why"] = out["why"] or self._new_problem(part, new)
                out["new"] = new
                return out
            if mode == "notch":
                i = FT.nearest_free_edge(part, pid, uv)
                if i is None:
                    out["why"] = T("That face has no free edge left."); return out
                a, b = pan.edge(i)
                Lg = float(np.linalg.norm(b - a)); e = (b - a) / Lg
                s0 = float((uv - a) @ e)
                c2, dist = self._snap_row([(0.0, 0.0), (Lg, 0.0), (Lg, 1.0), (0.0, 1.0)], (s0, 0.5), (1.0, 0.0))
                nt = {"panel": pid, "edge": i, "s": float(c2[0]), "w": self.nt_w.metres(),
                      "d": self.nt_d.metres(), "shape": self.nt_shape.currentData()}
                new = copy.deepcopy(part)
                new.setdefault("notches", []).append(nt)
                why = CU.notches_fit(new, pan, i, CU.notches_of(new, pid, i))
                out["why"] = Tool.reason_text((why, None)) if why else self._new_problem(part, new)
                out["lines"] = [[pan.world(q) for q in CU.notch_points(nt, a, b)]]
                out["dims"] = (dist[0], dist[1])
                out["text"] = T("Notch {w} × {d}", w=fmt_len(nt["w"]), d=fmt_len(nt["d"]))
                out["new"] = new
                return out
            # lanced tab
            if pan.flange is not None and pan.flange.get("line") is not None:
                out["why"] = T("Not in a lanced tab's tongue."); return out
            d2 = {"up": (0.0, 1.0), "down": (0.0, -1.0), "right": (1.0, 0.0), "left": (-1.0, 0.0)}[
                self.ln_dir.currentData() or "up"]
            c2, dist = self._snap_row(pan, uv, (d2[1] != 0 and 1.0 or 0.0, d2[0] != 0 and 1.0 or 0.0))
            t = float(part["t"])
            w, Lt, rt = self.ln_w.metres(), self.ln_l.metres(), self.ln_rt.metres()
            gap = self.ln_g.metres() or t
            ang = math.radians(self.ln_ang.value()) * (-1.0 if self.ln_flip.isChecked() else 1.0)
            new, fid = CU.add_lance(part, pid, c2, d2, w, Lt, rt, gap, ang)
            dh = self.ln_hole.metres()
            if dh > 1e-9:
                ry = Lt - max(rt, dh / 2 + t) if rt >= dh / 2 + t else Lt - dh / 2 - 2 * t
                new = FT.add_holes(new, fid, [{"c": [w / 2, ry], "d": dh}])
            npans, _nb = M.panels(new)
            fl = new["flanges"][-1]
            H = CU.lance_outline(new, fl)
            out["lines"] = [[pan.world(q) for q in H],
                            [npans[fid].world(q) for q in npans[fid].poly],
                            [pan.world(np.asarray(q, float)) for q in fl["line"]]]
            out["dims"] = dist
            out["text"] = T("Lanced tab {w} × {l}", w=fmt_len(w), l=fmt_len(Lt))
            out["why"] = self._new_problem(part, new)
            out["new"] = new
            return out

        def _as_faces(self, g):
            """The group's sheet as faces: itself, or the folded sheet turned into faces
            (kept while the part does not change). None if it cannot be."""
            part = part_of(g)
            if part is None or part.get("flat"):
                return None
            if part.get("kind") == "surface":
                return part
            if part.get("kind") != "folded":
                return None
            if part.get("mirror"):
                try:
                    v = dict(CV.mirror_view(part)); v["from_folded"] = dict(part); v["from_folded"].pop("mirror", None)
                    return v
                except ValueError:
                    return None
            key = (id(g), id(g.ext.get(KEY)), getattr(self.app.viewport.scene, "version", 0))
            cache = getattr(self, "_faces_cache", {})
            if key not in cache:
                cache = {key: CV.to_surface(part)}
                self._faces_cache = cache
            return cache[key]

        def _lost_note(self, g):
            part = part_of(g)
            if part is None or part.get("kind") != "folded":
                return ""
            lost = CV.lost_features(part)
            txt = T("The folded sheet becomes a sheet from faces (its bends stay exact; "
                    "Back to the folded sheet undoes it).")
            if lost:
                names = {"ribs": T("ribs"), "forms": T("louvres and embosses"), "hinges": T("hinge knuckles")}
                txt += " " + T("Dropped: {what}.", what=", ".join(names[x] for x in lost))
            return txt

        def back_to_folded(self):
            done = 0
            for g in self.tool.groups():
                part = part_of(g)
                if part.get("kind") == "surface" and part.get("from_folded"):
                    self.tool.commit(g, copy.deepcopy(part["from_folded"])); done += 1
            if not done:
                self._say(T("Select a sheet that came from a folded sheet."))
            self.refresh()
            return done

        def _sync_mirrors(self, parent):
            """The gussets welded on a sheet take its live plane (or lose it with it)."""
            uid = getattr(parent, "uid", None)
            if uid is None:
                return 0
            pp = part_of(parent)
            pl = pp.get("mirror") if pp is not None and pp.get("kind") == "folded" else None
            done = 0
            for x in list(self.app.viewport.scene.groups):
                if x is parent or not is_sheet(x):
                    continue
                q = part_of(x)
                if q.get("of_group") != uid or q.get("kind") != "folded":
                    continue
                if (q.get("mirror") or None) == (pl or None):
                    continue
                q = copy.deepcopy(q)
                if pl:
                    q["mirror"] = copy.deepcopy(pl)
                else:
                    q.pop("mirror", None)
                try:
                    if pl:
                        CV.mirror_view(q)
                    self.tool.commit(x, q); done += 1
                except ValueError:
                    pass
            return done

        def _folded_half(self, g):
            """The folded sheet of a group without its live plane (None if not folded)."""
            part = part_of(g)
            if part is None or part.get("kind") != "folded":
                return None
            half = copy.deepcopy(part); half.pop("mirror", None)
            return half

        def _mirror_folded(self, half, pl, keep):
            """The folded half with a live symmetry: still a folded sheet, edited with its
            handles; raises ValueError when the halves would not join."""
            n = np.asarray(pl["n"], float) * keep
            q = copy.deepcopy(half); q["mirror"] = SY.plane(pl["o"], n)
            v = CV.mirror_view(q)
            if not SY.touches(v):
                raise ValueError("mirror_apart")
            return q

        def _plan_plane(self, O, D, mode):
            """The symmetry plane or the cut where the pointer is, on a sheet made from faces:
            ``{"group", "new", ("other"), "why", "lines", "text", "dims"}``. With a plane by a
            face or by 3 points not picked yet: ``{"stage": ...}``, what the click picks."""
            if self.sy_axis.currentData() in ("face", "3pt") and self._plane_ref is None:
                return self._plan_plane_ref(O, D)
            best = None
            for g in self._sheet_groups():
                part = self._as_faces(g)
                if part is None:
                    continue
                full = MF.full(part)
                P = np.asarray(full["points"], float)
                h = FT.ray_tris([(P[i], P[j], P[k]) for i, j, k in full["tris"]], O, D)
                if h is not None and (best is None or h[0] < best[3][0]):
                    best = (g, part, P, h)
            if best is None:
                return None
            g, part, P, h = best
            half = self._folded_half(g)
            note = self._lost_note(g) if (mode == "cut" or half is None) else \
                T("The folded sheet stays a folded sheet: its handles edit the half, the other half follows.")
            if half is not None and mode == "mirror":
                part = CV.to_surface(half)
                P = np.asarray(part["points"], float)
            how = self.sy_axis.currentData()
            out = {"group": g, "why": None, "text": ""}
            if how in ("face", "3pt"):                       # a plane picked before: fixed, the typed offset moves it
                ref = self._plane_ref
                n = np.asarray(ref["n"], float); o = np.asarray(ref["o"], float)
                proj = P @ n
                lo, hi = float(proj.min()), float(proj.max())
                x = float(o @ n)
                lk = self.tool.dims["locks"].get(0)
                if lk is not None:
                    x = lo + lk[1] if lk[0] == "lo" else hi - lk[1]
                dist = (x - lo, hi - x)
            else:
                k = int(how or 0)
                n = np.zeros(3); n[k] = 1.0
                x = float(np.asarray(h[2], float)[k])
                proj = P[:, k]
                lo, hi = float(proj.min()), float(proj.max())
                c2, dist = self._snap_row([(lo, 0.0), (hi, 0.0), (hi, 1.0), (lo, 1.0)], (x, 0.5), (1.0, 0.0))
                x = float(c2[0])
            pl = SY.plane(n * x, n)
            out["dims"] = (dist[0], dist[1])
            # the plane, as a frame round the part
            ea = np.cross(n, [1.0, 0.0, 0.0] if abs(n[0]) < 0.9 else [0.0, 1.0, 0.0]); ea /= np.linalg.norm(ea)
            eb = np.cross(n, ea)
            m = 0.06 * max(float(np.ptp(P, axis=0).max()), 1e-6)
            A0, A1 = float((P @ ea).min()) - m, float((P @ ea).max()) + m
            B0, B1 = float((P @ eb).min()) - m, float((P @ eb).max()) + m

            def pt(u, v):
                return n * x + ea * u + eb * v
            out["lines"] = [[pt(A0, B0), pt(A1, B0), pt(A1, B1), pt(A0, B1), pt(A0, B0)]]
            full = MF.full(part)
            Pa, ta = SY.clip(P, full["tris"], pl, 1.0)
            Pb, tb = SY.clip(P, full["tris"], pl, -1.0)
            Aa = SY.area(Pa, ta) if ta else 0.0; Ab = SY.area(Pb, tb) if tb else 0.0
            tot = max(Aa + Ab, 1e-30)
            if ta:
                out["lines"] += [[q0, q1] for q0, q1 in SY.mirror_lines({"points": Pa.tolist(), "tris": ta, "mirror": pl})]
            if note:
                out["note"] = note
            if mode == "cut":
                if not ta or not tb:
                    out["why"] = T("The plane does not cross the sheet.")
                    out["text"] = T("Cut")
                    return out
                pa, pb = SY.cut(part, pl)
                out["new"], out["other"] = pa, pb
                out["text"] = T("Cut in two: {a} % | {b} %", a=f"{100 * Aa / tot:.0f}", b=f"{100 * Ab / tot:.0f}")
                return out
            keep = 1.0 if (Aa >= Ab) != bool(self.sy_other.isChecked()) else -1.0
            if (keep > 0 and not ta) or (keep < 0 and not tb):
                keep = -keep                                 # all on one side: that side is the half
            try:
                if half is not None:
                    out["new"] = self._mirror_folded(half, pl, keep)
                else:
                    out["new"] = SY.set_mirror(part, pl, keep)
                    out["new"] = SY.open_if_closed(out["new"], SY.mirror_lines(out["new"]))
            except ValueError as e:
                out["why"] = T("The kept half does not reach the plane: the two halves would not join.") \
                    if str(e) == "mirror_apart" else T("Nothing left on that side of the plane.")
                return out
            kept = Aa if keep > 0 else Ab
            if not ta or not tb:
                out["text"] = T("Live symmetry: the sheet as modelled and its mirror image")
            else:
                out["text"] = T("Live symmetry: the half kept is {p} % of the sheet", p=f"{100 * kept / tot:.0f}")
            shown_ = CV.shown(out["new"])
            if shown_.get("seams"):
                out["text"] += "\n" + T("Closed round: the flat pattern opens along the plane on one side.")
            return out

        def _plan_seam(self, O, D):
            """The edge under the pointer opened in the flat pattern (or closed again)."""
            best = None
            for g in self._sheet_groups():
                part = part_of(g)
                if part.get("flat") or part.get("kind") != "surface":
                    continue
                full = MF.full(part)
                P = np.asarray(full["points"], float)
                h = FT.ray_tris([(P[i], P[j], P[k]) for i, j, k in full["tris"]], O, D)
                if h is not None and (best is None or h[0] < best[4][0]):
                    best = (g, part, full, P, h)
            if best is None:
                return None
            g, part, full, P, h = best
            tri = full["tris"][h[1]]; x = np.asarray(h[2], float)
            by = MF._edges([tuple(t) for t in full["tris"]])

            def dist(i, j):
                a, b = P[i], P[j]; d = b - a
                u = min(1.0, max(0.0, float((x - a) @ d) / max(float(d @ d), 1e-30)))
                return float(np.linalg.norm(x - (a + u * d)))
            edges = [(tri[k], tri[(k + 1) % 3]) for k in range(3)]
            i, j = min(edges, key=lambda e: dist(*e))
            out = {"group": g, "why": None, "lines": [[P[i], P[j]]], "text": ""}
            if len(by.get((min(i, j), max(i, j)), [])) != 2:
                out["why"] = T("That edge is already a border of the sheet."); return out
            was = (min(i, j), max(i, j)) in MF.seam_keys(full)
            q = SY.toggle_seam(part, P[i], P[j])
            rp = MF.report(q)
            state = (T("lies flat in one piece") if rp["mismatch"] < 1e-6 and not rp["overlaps"] and rp["pieces"] == 1
                     else T("does not lie flat yet (gap {g})", g=fmt_fine(rp["mismatch"])) if rp["mismatch"] >= 1e-6
                     else T("overlaps itself") if rp["overlaps"] else T("{n} pieces", n=rp["pieces"]))
            out["text"] = (T("Close this edge again") if was else T("Open the flat pattern here")) + \
                " · " + T("the flat pattern {s}", s=state)
            out["new"] = q
            return out

        def _scene_faces(self):
            """Every face of the model (loose and in groups, sheets included), in world
            metres: ``[(points (n, 3), normal, centre, radius)]``, kept until the model changes."""
            vp = self.app.viewport
            key = (id(vp.scene), getattr(vp.scene, "version", 0))
            if getattr(self, "_faces_key", None) == key:
                return self._faces
            out = []

            def add(f, xf=None):
                try:
                    pts = []
                    for v in f.vertices:
                        q = v if hasattr(v, "x") else getattr(v, "pos", v)
                        q = getattr(q, "position", q)
                        if xf is not None:
                            q = xf.map(q)
                        pts.append([float(q.x()), float(q.y()), float(q.z())])
                    Q = np.asarray(pts, float)
                    if len(Q) < 3:
                        return
                    nrm = MF._newell(Q) if hasattr(MF, "_newell") else np.cross(Q[1] - Q[0], Q[2] - Q[0])
                    ln = float(np.linalg.norm(nrm))
                    if ln < 1e-15:
                        return
                    c = Q.mean(0)
                    out.append((Q, nrm / ln, c, float(np.linalg.norm(Q - c, axis=1).max())))
                except Exception:                            # noqa: BLE001
                    pass
            for f in list(getattr(vp.scene.mesh, "faces", []) or []):
                add(f)
            for g in list(vp.scene.groups):
                if getattr(g, "visible", True) is False:
                    continue
                xf = getattr(g, "xform", None)
                for f in list(getattr(getattr(g, "mesh", None), "faces", []) or []):
                    add(f, xf)
            self._faces_key = key; self._faces = out
            return out

        def _scene_edges(self):
            """Every vertex and every edge of the model in world metres (loose edges with no
            face included): ``(points (n, 3), segments (m, 2, 3))``, kept until it changes."""
            vp = self.app.viewport
            key = (id(vp.scene), getattr(vp.scene, "version", 0))
            if getattr(self, "_edges_key", None) == key:
                return self._edges_cache
            pts, segs = [], []

            def P(v, xf):
                q = v.position
                if xf is not None:
                    q = xf.map(q)
                return [float(q.x()), float(q.y()), float(q.z())]

            def add(mesh, xf=None):
                try:
                    for e in list(mesh.edges):
                        segs.append([P(e.v0, xf), P(e.v1, xf)])
                    for v in list(mesh.vertices):
                        pts.append(P(v, xf))
                except Exception:                            # noqa: BLE001
                    pass
            add(vp.scene.mesh)
            for g in list(vp.scene.groups):
                if getattr(g, "visible", True) is not False and getattr(g, "mesh", None) is not None:
                    add(g.mesh, getattr(g, "xform", None))
            out = (np.asarray(pts, float).reshape(-1, 3), np.asarray(segs, float).reshape(-1, 2, 3))
            self._edges_key = key; self._edges_cache = out
            return out

        def _snap_model_point(self, O, D, px=12.0):
            """A point of the model near the pointer, on screen: a vertex (end of an edge,
            corner of a face, loose or not) within ``px`` pixels, else a point on an edge.
            ``(point, kind)`` or None."""
            pts, segs = self._scene_edges()
            O = np.asarray(O, float); D = np.asarray(D, float); D = D / np.linalg.norm(D)
            far = O + D                                       # the pointer, one metre ahead
            c, okc = self.tool.px([far])
            if not okc[0]:
                return None
            c = np.asarray(c[0], float)
            if len(pts):
                xy, ok = self.tool.px(list(pts))
                xy = np.asarray(xy, float)
                d = np.where(np.asarray(ok, bool), np.linalg.norm(xy - c, axis=1), np.inf)
                k = int(np.argmin(d))
                if d[k] < px:
                    return pts[k], "vertex"
            if len(segs):
                A = segs[:, 0]; B = segs[:, 1]
                xa, oka = self.tool.px(list(A)); xb, okb = self.tool.px(list(B))
                xa = np.asarray(xa, float); xb = np.asarray(xb, float)
                ab = xb - xa; L2 = np.maximum((ab * ab).sum(1), 1e-12)
                u = np.clip(((c - xa) * ab).sum(1) / L2, 0.0, 1.0)
                d = np.linalg.norm(xa + ab * u[:, None] - c, axis=1)
                d = np.where(np.asarray(oka, bool) & np.asarray(okb, bool), d, np.inf)
                k = int(np.argmin(d))
                if d[k] < px * 0.7:
                    # the edge's point nearest the pointer's ray, in 3D
                    a, b = A[k], B[k]; e = b - a
                    w0 = a - O; ee, ed, dd = float(e @ e), float(e @ D), 1.0
                    den = ee * dd - ed * ed
                    t = 0.5 if abs(den) < 1e-18 else float(np.clip((ed * float(w0 @ D) - dd * float(w0 @ e)) / den, 0, 1))
                    return a + t * e, "edge"
            return None

        def _ray_faces(self, O, D):
            """The nearest face of the model the ray meets: ``(distance, index, point)``."""
            O = np.asarray(O, float); D = np.asarray(D, float); D = D / np.linalg.norm(D)
            best = None
            for i, (Q, n, c, r) in enumerate(self._scene_faces()):
                w = c - O; tc = float(w @ D)
                if float(w @ w) - tc * tc > r * r * 1.0001 or tc < -r:
                    continue
                den = float(D @ n)
                if abs(den) < 1e-12:
                    continue
                t = float((c - O) @ n) / den
                if t <= 0 or (best is not None and t >= best[0]):
                    continue
                X = O + t * D
                ea = Q[1] - Q[0]; ea = ea - (ea @ n) * n; ea /= max(np.linalg.norm(ea), 1e-30)
                eb = np.cross(n, ea)
                poly = [((q - c) @ ea, (q - c) @ eb) for q in Q]
                if FT.inside(((X - c) @ ea, (X - c) @ eb), poly):
                    best = (t, i, X)
            return best

        def _plan_plane_ref(self, O, D):
            """Picking the plane: a face (one click) or 3 points (three clicks, held on the
            faces' corners when near one)."""
            how = self.sy_axis.currentData()
            h = self._ray_faces(O, D)
            if how == "3pt":
                snap = self._snap_model_point(O, D)
                Du = np.asarray(D, float) / np.linalg.norm(D)
                if snap is not None and (h is None or                # not hidden behind the face hit
                                         float((np.asarray(snap[0]) - np.asarray(O, float)) @ Du) <= h[0] * 1.02 + 1e-6):
                    return self._three_points_plan(np.asarray(snap[0], float), None, snap[1])
            if h is None:
                return {"stage": how, "lines": [], "why": None,
                        "text": T("Click a flat face for the plane.") if how == "face"
                        else T("Point {k} of 3 for the plane: click on the model.", k=len(self._plane_pts) + 1)}
            Q, n, c, _r = self._scene_faces()[h[1]]
            if how == "face":
                return {"stage": how, "lines": [list(Q) + [Q[0]]], "why": None, "point": h[2], "normal": n,
                        "text": T("The plane of this face (click)")}
            return self._three_points_plan(np.asarray(h[2], float), Q, "face")

        def _three_points_plan(self, X, Q, kind):
            """The 3-point plane's preview with ``X`` as the next point (``Q``: the face it
            lies on, for the scale of the marks)."""
            how = "3pt"
            pts = list(self._plane_pts) + [X]
            if Q is None:
                Q = np.asarray(pts, float) if len(pts) > 1 else np.array([X, X + 0.1])
            lines = [list(pts)] if len(pts) > 1 else []
            s_ = 0.01 * max(float(np.ptp(Q, axis=0).max()), 1e-3)
            for q in pts:
                lines += [[q - [s_, 0, 0], q + [s_, 0, 0]], [q - [0, s_, 0], q + [0, s_, 0]], [q - [0, 0, s_], q + [0, 0, s_]]]
            why = None
            if len(pts) == 3:
                nn = np.cross(pts[1] - pts[0], pts[2] - pts[0])
                if np.linalg.norm(nn) < 1e-10 * max(1.0, float(np.ptp(np.asarray(pts), axis=0).max()) ** 2):
                    why = T("The three points are in a line: they make no plane.")
                lines.append([pts[0], pts[1], pts[2], pts[0]])
            where = {"vertex": T("on a vertex"), "edge": T("on an edge"), "face": T("on a face")}[kind]
            return {"stage": how, "lines": lines, "why": why, "point": X,
                    "text": T("Point {k} of 3 for the plane (click)", k=len(pts)) + " · " + where}

        def _pick_plane_ref(self, plan):
            """A click while the plane is being picked: True when it was used."""
            if plan.get("why"):
                self._say(plan["why"]); return True
            if plan.get("point") is None:
                return True
            if plan["stage"] == "face":
                self._plane_ref = SY.plane(plan["point"], plan["normal"])
            else:
                self._plane_pts.append(np.asarray(plan["point"], float))
                if len(self._plane_pts) == 3:
                    a, b, c = self._plane_pts
                    self._plane_ref = SY.plane(a, np.cross(b - a, c - a))
            if self._plane_ref is not None:
                self._say(T("Plane set. Now click the sheet (a typed dimension moves the plane, parallel)."))
            return True

        def _add_part_with(self, g, part, other, name):
            """The group gets ``part`` and a new group holds ``other``: one step to undo."""
            other_g = new_group(other, name)
            try:
                other_g.material = dict(getattr(g, "material", None) or other_g.material)
            except Exception:                                # noqa: BLE001
                pass
            edit = make_edit_command(g, part)
            Command = _command_base()

            class AddPart(Command):
                def do(self, scene):
                    scene.groups.append(other_g); edit.do(scene)

                def undo(self, scene):
                    edit.undo(scene)
                    if other_g in scene.groups:
                        scene.groups.remove(other_g)
                    try:
                        scene.selection.discard(other_g)
                    except Exception:                        # noqa: BLE001
                        pass
            vp = self.app.viewport
            vp.history.execute(AddPart())
            try:
                vp.notify_scene_changed()
            except Exception:                                # noqa: BLE001
                pass
            vp.update()
            return other_g

        def _selected_surfaces(self):
            """The selected sheets the face tools take: from faces, and folded ones (turned
            into faces when the tool is used)."""
            return [g for g in self.tool.groups()
                    if part_of(g).get("kind") in ("surface", "folded") and not part_of(g).get("flat")]

        def auto_plane(self):
            """The plane the section's choice gives on the selection: across the chosen axis
            through the middle of the selected sheets (all of them together), or the face /
            3-point plane once picked. ``(plane, points)`` or None."""
            gs = self._selected_surfaces() or [g for g in self.tool.groups() if not part_of(g).get("flat")]
            if not gs:
                return None
            P = np.vstack([np.asarray(MF.full(self._as_faces(g))["points"], float) if self._as_faces(g) is not None
                           else np.asarray(solid_of(part_of(g))[0], float) for g in gs])
            how = self.sy_axis.currentData()
            if how in ("face", "3pt"):
                return (self._plane_ref, P) if self._plane_ref is not None else None
            k = int(how or 0)
            n = np.zeros(3); n[k] = 1.0
            mid = (float(P[:, k].min()) + float(P[:, k].max())) / 2
            return SY.plane(n * mid, n), P

        def mirror_selection(self):
            """Live symmetry on each selected sheet, the plane through the selection's middle."""
            got = self.auto_plane()
            if got is None:
                self._say(T("Select a sheet made from faces first.") if not self._selected_surfaces()
                          else T("Pick the plane first (a face or 3 points)."))
                return 0
            pl, _P = got
            done = 0
            for g in self._selected_surfaces():
                half = self._folded_half(g)
                part = CV.to_surface(half) if half is not None else self._as_faces(g)
                full = MF.full(part); Pp = np.asarray(full["points"], float)
                _a, ta = SY.clip(Pp, full["tris"], pl, 1.0); _b, tb = SY.clip(Pp, full["tris"], pl, -1.0)
                Aa = SY.area(_a, ta) if ta else 0.0; Ab = SY.area(_b, tb) if tb else 0.0
                keep = 1.0 if (Aa >= Ab) != bool(self.sy_other.isChecked()) else -1.0
                if (keep > 0 and not ta) or (keep < 0 and not tb):
                    keep = -keep
                try:
                    if half is not None:
                        q = self._mirror_folded(half, pl, keep)
                    else:
                        q = SY.set_mirror(part, pl, keep)
                        q = SY.open_if_closed(q, SY.mirror_lines(q))
                except ValueError:
                    self._say(T("The kept half does not reach the plane: the two halves would not join."))
                    continue
                self.tool.commit(g, q); done += 1
                self._sync_mirrors(g)
            self.refresh()
            return done

        def symmetry_button(self):
            """One button: ends the symmetry of a symmetric selection (both halves kept, still
            editable), puts the plane through the middle of the selection, or, nothing
            selected, arms the click."""
            sel = self._selected_surfaces()
            if self.tool.mode in ("mirror", "cut"):
                self.tool.mode = None; self.tool.ghost = None
            if sel and any(part_of(g).get("mirror") for g in sel):
                return self.bake_mirror()
            if sel:
                return self.mirror_selection()
            self.arm("mirror")
            return 0

        def cut_button(self):
            if self.tool.mode in ("mirror", "cut"):
                self.tool.mode = None; self.tool.ghost = None
            if self._selected_surfaces():
                return self.cut_selection()
            self.arm("cut")
            return 0

        def _sync_symmetry_buttons(self):
            """Only the buttons that do something on the selection are shown."""
            try:
                sel = self._selected_surfaces()
            except Exception:                                # noqa: BLE001
                return
            mirrored = any(part_of(g).get("mirror") for g in sel)
            self.btn_mirror.setText(T("End the symmetry") if mirrored else T("Symmetry"))
            self.btn_bake.setVisible(mirrored); self.btn_unmirror.setVisible(mirrored)
            self.btn_refold.setVisible(any(part_of(g).get("from_folded") for g in sel))
            self.btn_weld.setVisible(len(sel) >= 2)
            self.btn_seam.setVisible(not sel or any(part_of(g).get("kind") == "surface" for g in sel))

        def cut_selection(self):
            """Each selected sheet cut in two by the plane through the selection's middle."""
            got = self.auto_plane()
            if got is None:
                self._say(T("Select a sheet made from faces first.") if not self._selected_surfaces()
                          else T("Pick the plane first (a face or 3 points)."))
                return 0
            pl, _P = got
            done = 0
            for g in self._selected_surfaces():
                try:
                    a, b = SY.cut(self._as_faces(g), pl)
                except ValueError:
                    continue
                self._add_part_with(g, a, b, T("{name} (cut)", name=g.name or T("Sheet"))); done += 1
            if not done:
                self._say(T("The plane does not cross the sheet."))
            self.refresh()
            return done

        def _reset_plane(self):
            self._plane_ref = None; self._plane_pts = []

        def bake_mirror(self):
            done = 0
            for g in self.tool.groups():
                part = part_of(g)
                if part.get("kind") == "surface" and part.get("mirror"):
                    self.tool.commit(g, SY.bake(part)); done += 1
                elif part.get("kind") == "folded" and part.get("mirror"):
                    uid = getattr(g, "uid", None)
                    gussets = [x for x in list(self.app.viewport.scene.groups)
                               if x is not g and is_sheet(x) and part_of(x).get("of_group") == uid
                               and part_of(x).get("mirror")]
                    try:
                        b = FMI.bake(part)                    # still a folded sheet, both halves real
                        self.tool.commit(g, self.tool.finish(b)); done += 1
                        for x in gussets:
                            q = part_of(x); pl = q["mirror"]
                            q2 = copy.deepcopy(q); q2.pop("mirror", None)
                            try:
                                other = FMI.mirror_gusset(q, pl)
                                self._add_part_with(x, q2, other, (x.name or T("Gusset")) + " ′")
                            except ValueError:
                                self.tool.commit(x, q2)
                        self._say(T("Symmetry made final: one folded sheet, both halves real, "
                                    "still edited with its handles."))
                    except ValueError as ex:
                        why = {"plane_not_square": T("the plane does not stand square to the base plate"),
                               "plate_cut_twice": T("the plane cuts the base plate in several places"),
                               "flange_slant": T("the plane crosses a flange slantwise"),
                               "flange_on_cut_edge": T("a flange stands on an edge the plane cuts slantwise"),
                               "hinges": T("it has a hinge")}.get(str(ex), str(ex))
                        b = SY.bake(CV.mirror_view(part)); b["from_folded"] = self._folded_half(g)
                        self.tool.commit(g, b); done += 1
                        for x in gussets:
                            self.tool.commit(x, SY.bake(CV.mirror_view(part_of(x)))); done += 1
                        self._say(T("Made final as a sheet from faces, because {why}.", why=why))
            if not done:
                self._say(T("Select a sheet with a live symmetry first."))
            self.refresh()
            return done

        def remove_mirror(self):
            done = 0
            for g in self.tool.groups():
                part = part_of(g)
                if part.get("kind") in ("surface", "folded") and part.get("mirror"):
                    q = dict(part); q.pop("mirror", None)
                    self.tool.commit(g, q); done += 1
                    self._sync_mirrors(g)
            if not done:
                self._say(T("Select a sheet with a live symmetry first."))
            self.refresh()
            return done

        def weld_selected(self):
            """The selected sheets made from faces welded into the first one: one step."""
            gs = self._selected_surfaces()
            if len(gs) < 2:
                self._say(T("Select two sheets made from faces (or more) whose borders meet."))
                return None
            part = self._as_faces(gs[0])
            joined = []
            for o in gs[1:]:
                other = self._as_faces(o)
                joined += SY.weld_edges(part, other)
                part, seam = SY.weld(part, other)
                part["rolls"] = list(part.get("rolls") or []) + list(MF.full(other).get("rolls") or [])
                if seam == 0:
                    self._say(T("{name} does not touch the others: nothing welded.", name=o.name or T("Sheet")))
                    return None
            part = SY.open_if_closed(part, joined)
            first, rest = gs[0], gs[1:]
            edit = make_edit_command(first, part)
            Command = _command_base()

            class Weld(Command):
                def do(self, scene):
                    edit.do(scene)
                    for x in rest:
                        if x in scene.groups:
                            scene.groups.remove(x)
                        try:
                            scene.selection.discard(x)
                        except Exception:                    # noqa: BLE001
                            pass

                def undo(self, scene):
                    for x in rest:
                        if x not in scene.groups:
                            scene.groups.append(x)
                    edit.undo(scene)
            vp = self.app.viewport
            vp.history.execute(Weld())
            try:
                vp.notify_scene_changed()
            except Exception:                                # noqa: BLE001
                pass
            vp.update(); self.refresh()
            rp = MF.report(part)
            if rp["overlaps"] or rp["pieces"] > 1:
                self._say(T("Welded. The flat pattern does not lie in one piece: cut it again where it "
                            "may open (a seam)."))
            return first

        def _plan_hinge1(self, O, D):
            """A hinge on the free edge nearest the click, with a new leaf beyond it."""
            hit = self._hit(O, D, ("folded",))
            if hit is None:
                return None
            g, part, h = hit
            pid, uv = h[1], h[2]
            edge = FT.nearest_free_edge(part, pid, uv)
            if edge is None:
                return {"group": g, "why": T("That face has no free edge left."), "lines": [], "text": ""}
            leaf = FT.hinge_leaf(part, pid, edge, self.hleaf.metres())
            try:
                na, nb, info = FT.hinge_plan(part, leaf, self.hpin.metres(), self.hk.metres(),
                                             self.hgap.metres(), self.hclear.metres(),
                                             -1.0 if self.hflip.isChecked() else 1.0, pid_a=pid, edge_a=edge)
            except ValueError as ex:
                why = T("The common edge is too short for three knuckles.") if str(ex) == "hinge_short" \
                    else T("No hinge on that edge.")
                return {"group": g, "why": why, "lines": [], "text": T("Hinge")}
            ghost = self._pair_ghost("hinge", na, nb, info, g, g)
            b = nb["base"]; o = np.asarray(b["origin"]); u = np.asarray(b["u"]); v = np.asarray(b["v"])
            ghost["lines"].append([o + q[0] * u + q[1] * v for q in b["poly"]])
            return {"group": g, "na": na, "nb": nb, "why": None, "lines": ghost["lines"],
                    "text": ghost["text"] + " · " + T("new leaf {w}", w=fmt_len(self.hleaf.metres()))}

        def _apply_hinge1(self, plan):
            """The new leaf and the hinge on the part: one step to undo."""
            g = plan["group"]
            na = self.tool.finish(plan["na"]); nb = plan["nb"]
            leaf = new_group(nb, T("Hinge leaf of {name}", name=g.name or T("Sheet")))
            edit = make_edit_command(g, na)
            Command = _command_base()

            class AddLeaf(Command):
                def do(self, scene):
                    scene.groups.append(leaf); edit.do(scene)

                def undo(self, scene):
                    edit.undo(scene)
                    if leaf in scene.groups:
                        scene.groups.remove(leaf)
                    try:
                        scene.selection.discard(leaf)
                    except Exception:                        # noqa: BLE001
                        pass
            vp = self.app.viewport
            vp.history.execute(AddLeaf())
            try:
                vp.notify_scene_changed()
            except Exception:                                # noqa: BLE001
                pass
            vp.update(); self.refresh()
            return (g, leaf)

        def _plan_forms(self, O, D):
            hit = self._hit(O, D, ("folded",))
            if hit is None:
                return None
            g, part, h = hit
            pid = h[1]
            pans, _b = M.panels(part); pan = pans[pid]
            ax = (1.0, 0.0) if pid != 0 else tuple(FT.longest_edge_dir(pan.poly))
            c, dist = self._snap_row(pan, h[2], ax, self.fm_n.value(), self.fm_p.metres())
            kind = self.fm_kind.currentData()
            side = 1.0 if float(np.asarray(D) @ pan.N) < 0 else -1.0
            forms = []
            # a row of louvres (or rectangular embosses) stands side by side: each one's length
            # across the row, the pitch from one to the next
            across = math.atan2(ax[1], ax[0]) + (math.pi / 2 if kind != "emboss_round" else 0.0)
            for q in FT.row_of_holes(tuple(c), ax, 1.0, self.fm_n.value(), self.fm_p.metres()):
                w_ = self.fm_w.metres()
                forms.append({"panel": pid, "c": q["c"], "kind": kind, "w": w_,
                              "l": w_ if kind == "emboss_round" else self.fm_l.metres(),
                              "h": self.fm_h.metres(), "a": across, "side": side})
            why = FT.forms_fit(part, pid, forms)
            lift = pan.N * side * (float(part["t"]) / 2 + 1e-4)
            lines = [[pan.world(q) + lift for q in FT.form_outline(fm)] for fm in forms]
            names = {"louvre": T("Louvre"), "emboss_round": T("Round emboss"), "emboss_rect": T("Rectangular emboss")}
            text = names[kind] + f" ×{len(forms)}"
            return {"group": g, "part": part, "forms": forms, "why": why, "lines": lines, "text": text,
                    "dims": dist}

        def clear_forms(self):
            items = []
            for g in self.tool.groups():
                part = part_of(g)
                if part.get("forms"):
                    p = copy.deepcopy(part); p["forms"] = []
                    items.append((g, p))
            if items:
                self.tool.commit_many(items)
            self.refresh()

        MIRRORED_PREVIEWS = ("hole", "gusset", "rib", "form", "corner", "notch", "lance", "hem", "jog", "hinge1")

        def ghost(self, O, D):
            """The preview under the cursor while a placing mode is armed; on a folded sheet
            with a live plane, the mirror image of what would be placed is shown too."""
            g = self._ghost(O, D)
            if not g or self.tool.mode not in self.MIRRORED_PREVIEWS or not g.get("lines"):
                return g
            hit = self._hit(O, D, ("folded",))
            pl = part_of(hit[0]).get("mirror") if hit is not None else None
            if pl:
                g = dict(g)
                g["lines"] = list(g["lines"]) + [[SY.reflect(np.asarray(q, float), pl) for q in ln] for ln in g["lines"]]
            return g

        def _ghost(self, O, D):
            mode = self.tool.mode
            if mode in ("tabs", "hinge"):
                return self.tool.ghost                       # it does not follow the cursor
            if mode == "hole":
                plan = self._plan_holes(O, D)
                if plan is None:
                    return None
                text = plan["text"]
                if plan["why"]:
                    text += "\n" + Tool.reason_text((plan["why"], None))
                return {"lines": plan["lines"], "ok": plan["why"] is None, "text": text,
                        "dims": plan.get("dims")}
            if mode == "hinge1":
                plan = self._plan_hinge1(O, D)
                if plan is None:
                    return None
                return {"lines": plan["lines"], "ok": not plan.get("why"), "fill": False,
                        "text": plan["text"] + ("\n" + plan["why"] if plan.get("why") else "")}
            if mode in ("hem", "jog"):
                plan = self._plan_edge(O, D, mode)
                if plan is None:
                    return None
                return {"lines": plan["lines"], "ok": not plan.get("why"),
                        "text": plan["text"] + ("\n" + plan["why"] if plan.get("why") else ""), "fill": True}
            if mode == "seam":
                plan = self._plan_seam(O, D)
                if plan is None:
                    return None
                return {"lines": plan["lines"], "ok": not plan.get("why"), "fill": False,
                        "text": plan["text"] + ("\n" + plan["why"] if plan.get("why") else "")}
            if mode in ("mirror", "cut"):
                plan = self._plan_plane(O, D, mode)
                if plan is None:
                    return None
                return {"lines": plan["lines"], "ok": not plan.get("why"), "fill": False,
                        "text": plan["text"] + ("\n" + plan["note"] if plan.get("note") else "")
                        + ("\n" + plan["why"] if plan.get("why") else ""),
                        "dims": None if plan.get("stage") else plan.get("dims")}
            if mode in ("corner", "notch", "lance"):
                plan = self._plan_cut(O, D, mode)
                if plan is None:
                    return None
                return {"lines": plan["lines"], "ok": not plan.get("why"), "fill": mode == "lance",
                        "text": plan["text"] + ("\n" + plan["why"] if plan.get("why") else ""),
                        "dims": plan.get("dims"), "dim_labels": plan.get("dim_labels")}
            if mode == "form":
                plan = self._plan_forms(O, D)
                if plan is None:
                    return None
                txt = plan["text"] + ("\n" + Tool.reason_text((plan["why"], None)) if plan["why"] else "")
                return {"lines": plan["lines"], "ok": plan["why"] is None, "text": txt,
                        "dims": plan.get("dims")}
            hit = self._hit(O, D, ("folded",))
            if hit is None:
                return None
            g, part, h = hit
            if h[1] == 0:
                return {"lines": [], "ok": False, "text": T("Click on a flange (not on the base plate).")}
            fid = h[1]
            at, bdims = self._bend_places(part, h, mode)
            if mode == "gusset":
                legs = (self.gleg.metres(), self.gleg.metres()) if self.gleg.metres() > 0 else None
                try:
                    plates = FT.gussets(part, fid, self.gn.value(), legs, self.gt.metres() or None, at=at)
                except ValueError:
                    return {"lines": [], "ok": False, "text": T("Gussets need a bend between 20° and 160°.")}
                lines = []
                for pl in plates:
                    b = pl["base"]; o = np.asarray(b["origin"]); u = np.asarray(b["u"]); v = np.asarray(b["v"])
                    lines.append([o + q[0] * u + q[1] * v for q in b["poly"]])
                L = M.flange_by_id(part, fid)["length"]
                leg = legs[0] if legs else 0.7 * L
                return {"lines": lines, "ok": True, "dims": bdims,
                        "text": T("{n} gussets · leg {l}", n=len(plates), l=fmt_len(leg))}
            if mode == "rib":
                n = self.rn.value()
                if n == 0:
                    return {"lines": [], "ok": True, "text": T("0 takes the ribs off the flange you click.")}
                q = FT.add_ribs(part, fid, n, self.rw.metres() or None, self.rh.metres() or None, at=at)
                V, F = FT.rib_solids(q)
                return {"lines": [[V[i] for i in f] for f in F], "ok": True, "dims": bdims,
                        "text": T("{n} pressed ribs", n=n)}
            return None

        def clear_holes(self):
            items = []
            for g in self.tool.groups():
                part = part_of(g)
                if part.get("kind") in ("folded", "loft") and part.get("holes"):
                    p = copy.deepcopy(part); p["holes"] = []
                    items.append((g, p))
            if items:
                self.tool.commit_many(items)
            elif any(part_of(g).get("kind") == "surface" for g in self.tool.groups()):
                self._say(T("A part made from faces has its holes cut in: use Undo."))
            self.refresh()

        def _bend_places(self, part, h, mode):
            """Where gussets or ribs go along the bend of the flange under the cursor: the
            distances from the bend's start, and the dimensions (← from the start to the first,
            → from the last to the end). The row follows the cursor along the bend, snaps to
            the middle or to round distances, or goes where the typed dimension says."""
            fid = h[1]
            A, B = FT.bend_span(part, fid)
            span = float(np.linalg.norm(B - A)); e = (B - A) / max(span, 1e-18)
            pans, _b = M.panels(part)
            z = float((pans[fid].world(np.asarray(h[2], float)) - A) @ e)
            n = max(1, self.gn.value() if mode == "gusset" else self.rn.value())
            margin = min(span / 2, float(part["t"])) if mode == "gusset" else 0.0
            pitch = (span - 2 * margin) / n if n > 1 else 0.0
            c, dist = self._snap_row([(0.0, 0.0), (span, 0.0), (span, 1.0), (0.0, 1.0)],
                                     (z, 0.5), (1.0, 0.0), n, pitch)
            c0 = min(max(float(c[0]), 0.0), span)
            at = [c0 + (i - (n - 1) / 2) * pitch for i in range(n)]
            return at, (dist[0], dist[1])

        def add_gussets(self, g, part, fid, at=None):
            legs = None
            if self.gleg.metres() > 0:
                legs = (self.gleg.metres(), self.gleg.metres())
            t = self.gt.metres() or None
            try:
                plates = FT.gussets(part, fid, self.gn.value(), legs, t, at=at)
            except ValueError:
                self._say(T("Gussets need a bend between 20° and 160°."))
                return None
            from core.history import SnapshotImport
            vp = self.app.viewport
            groups = []
            for i, pl in enumerate(plates, 1):
                self._k_into(pl)
                pl["k_mode"] = part.get("k_mode", pl.get("k_mode")); pl["k"] = part.get("k", pl.get("k"))
                pl["of_group"] = getattr(g, "uid", None)          # follows the sheet's live symmetry
                if part.get("mirror"):
                    pl["mirror"] = copy.deepcopy(part["mirror"])
                groups.append(new_group(pl, T("Gusset {n} of {name}", n=i, name=g.name or T("Sheet"))))

            def mutate(scene):
                scene.groups.extend(groups)

            vp.history.execute(SnapshotImport(mutate))
            try:
                vp.scene.selection.clear()
                for x in groups:
                    vp.scene.selection.add(x)
            except Exception:                                # noqa: BLE001
                pass
            vp.notify_scene_changed(); vp.update()
            self.refresh()
            return groups

        def add_ribs(self, g, part, fid, at=None):
            n = self.rn.value()
            if n == 0:
                p = copy.deepcopy(part); M.flange_by_id(p, fid).pop("ribs", None)
            else:
                p = FT.add_ribs(part, fid, n, self.rw.metres() or None, self.rh.metres() or None, at=at)
            self.tool.commit(g, p)
            self.refresh()
            return g

        # ---- assembly
        def make_tabs(self):
            gs = [g for g in self.tool.groups() if part_of(g).get("kind") == "folded"]
            if len(gs) != 2:
                self._say(T("Select exactly two folded sheet parts (a gusset and its part, two plates...)."))
                return None
            (ga, gb) = gs
            w = self.tw.metres() or None
            for a, b in ((ga, gb), (gb, ga)):
                try:
                    na, nb, info = FT.tab_joint(part_of(a), part_of(b), self.tn_.value(), w, self.tgap.metres())
                except ValueError:
                    continue
                self.tool.commit_many([(a, na), (b, nb)])
                self.refresh()
                self.info.setText(self.info.text() + "<br>" + T("{n} tabs on {e} edges of {a}, slots in {b}",
                                                                n=info["count"], e=info["edges"],
                                                                a=a.name, b=b.name))
                return (a, b)
            self._say(T("No edge of one part rests on a face of the other: move them together first."))
            return None

        def joint_problems(self, part):
            out = []
            if not part.get("joints"):
                return out
            by_uid = {}
            for g in self._sheet_groups():
                u = g.ext[KEY].get("uid")
                if u:
                    by_uid[u] = g
            for uid in {j["with"] for j in part["joints"]}:
                other = by_uid.get(uid)
                if other is None or not FT.joint_ok(part, part_of(other)):
                    out.append(T("Tabs no longer sit in their slots: run Tabs and slots again."))
                    break
            return out

        def _surface_side(self):
            from PySide6.QtCore import QSettings
            side = self.sf_side.currentData() or "mid"
            QSettings().setValue("sheetmetal/surface_side", side)
            if getattr(self, "_sf_sync", False):
                return
            done = 0
            for g in self.tool.groups():
                part = part_of(g)
                if part.get("kind") == "surface" and MF.side_of(part) != side:
                    q = dict(part); q["side"] = side
                    self.tool.commit(g, q); done += 1
            if done:
                self.refresh()

        def _surface_flip(self):
            done = 0
            for g in self.tool.groups():
                part = part_of(g)
                if part.get("kind") == "surface":
                    self.tool.commit(g, MF.flip(part)); done += 1
            if not done:
                self._say(T("Select a sheet made from faces first."))
            self.refresh()

        def report_of(self, part):
            if part.get("kind") == "folded" and part.get("mirror"):
                try:
                    rp = dict(MF.report(CV.mirror_view(part))); rp["bends"] = len(rp["bends"]) + \
                        len(MF.roll_zones(MF.full(CV.mirror_view(part))))
                    return rp
                except ValueError:
                    pass
            if part.get("kind") == "loft":
                rp = LO.report(part); rp.setdefault("bends", len(LO.rulings(part)[3]))
                return rp
            if part.get("kind") == "surface":
                rp = MF.report(part); rp = dict(rp); rp["bends"] = len(rp["bends"])
                return rp
            return M.flat_report(part)

        def export_bom(self, path=None):
            """The bill of sheets as CSV (; separated, for a spreadsheet)."""
            import csv
            import os
            groups = self.tool.groups() or self._sheet_groups()
            if not groups:
                self._say(T("There is no sheet part in the model."))
                return None
            if not isinstance(path, str) or not path:
                from PySide6.QtCore import QSettings
                from PySide6.QtWidgets import QFileDialog
                path, _flt = QFileDialog.getSaveFileName(self, T("Bill of sheets (CSV)…"),
                                                         os.path.join(self._start_folder(), T("bill of sheets") + ".csv"),
                                                         "CSV (*.csv)")
                if not path:
                    return None
                if not path.lower().endswith(".csv"):
                    path += ".csv"
                QSettings().setValue("sheetmetal/dxf_dir", os.path.dirname(path))
            unit = doc_unit()
            rows = FT.bom_rows([(g.name or T("Sheet"), part_of(g)) for g in groups], self.report_of)
            kinds = {"folded": T("Folded sheet"), "loft": T("Sheet loft"), "surface": T("Sheet from faces")}
            with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh, delimiter=";")
                su = suffix(unit).strip()
                w.writerow([T("Part"), T("Qty"), T("Type"), T("Material"), T("Thickness") + f" ({su})",
                            T("Flat length") + f" ({su})", T("Flat width") + f" ({su})", T("Area") + " (m²)",
                            T("Mass each") + " (kg)", T("Bends"), T("Holes")])
                tot = 0.0
                for r in rows:
                    kind = T("Gusset") if r["role"] == "gusset" else kinds.get(r["kind"], r["kind"])
                    w.writerow([", ".join(r["names"]), r["qty"], kind, T(MATERIAL_NAMES.get(r["material"], r["material"])),
                                f"{to_number(r['t'], unit):.4g}", f"{to_number(r['size'][0], unit):.5g}",
                                f"{to_number(r['size'][1], unit):.5g}", f"{r['area']:.4f}", f"{r['mass']:.3f}",
                                r["bends"], r["holes"]])
                    tot += r["mass"] * r["qty"]
                w.writerow([]); w.writerow([T("Total mass") + " (kg)", f"{tot:.3f}"])
            self.info.setText(self.info.text() + "<br>" + T("Saved: {p} ({n} rows)", p=path, n=len(rows)))
            return path

        def set_flat(self, flat):
            items = []
            for g in self.tool.groups():
                part = part_of(g)
                if part is not None and bool(part.get("flat")) != flat:
                    p = copy.deepcopy(part); p["flat"] = flat
                    items.append((g, p))
            if not items:
                return
            self.tool.last = None
            self.tool.commit_many(items)
            self.refresh()

        def refresh(self, *_a):
            if hasattr(self, "btn_mirror"):
                self._sync_symmetry_buttons()
            many = self.tool.groups()
            if len(many) > 1:
                lines = [T("{n} sheet parts selected: Unfold, Refold and the DXF act on all of them.",
                           n=len(many))]
                for g_ in many:
                    p_ = part_of(g_)
                    try:
                        rp = (LO.report(p_) if p_.get("kind") == "loft" else
                              MF.report(p_) if p_.get("kind") == "surface" else self.report_of(p_))
                        lines.append("· " + T("{name}: {a} × {b}", name=g_.name,
                                              a=fmt_len(rp["size"][0]), b=fmt_len(rp["size"][1])))
                    except Exception:                        # noqa: BLE001
                        lines.append("· " + str(g_.name))
                self.info.setText("<br>".join(lines))
                return
            g = self.tool.group()
            part = part_of(g) if g is not None else None
            if part is None:
                self.info.setText(T("Select a sheet part to see its flat pattern and handles."))
                return
            if part.get("kind") == "surface":
                i_ = self.sf_side.findData(MF.side_of(part))
                self._sf_sync = True
                try:
                    self.sf_side.setCurrentIndex(i_ if i_ >= 0 else 0)
                finally:
                    self._sf_sync = False
            try:
                if part.get("kind") == "surface":
                    rp = MF.report(part)
                    lines = [T("Sheet from faces · {n} bend lines", n=len(rp["bends"])),
                             T("Flat pattern {a} × {b}", a=fmt_len(rp["size"][0]), b=fmt_len(rp["size"][1])),
                             T("Area {a} · mass {m} kg", a=fmt_area(rp["area"]), m=f"{rp['mass']:.2f}"),
                             T("Largest gap when unfolded {g}", g=fmt_fine(rp["mismatch"]))]
                    for i, j, ang in rp["bends"]:
                        lines.append(T("Bend {a} {d}", a=valuetag.format_angle(abs(ang)),
                                       d=T("UP") if ang > 0 else T("DOWN")))
                    rz = MF.roll_zones(MF.full(part))
                    if rz:
                        lines.append(T("{n} rounded bends kept from the folded sheet", n=len(rz)))
                    probs = []
                    if rp["overlaps"]:
                        html_extra = T("The flat pattern overlaps itself ({n} places): cut it in two.", n=rp["overlaps"])
                        lines.append("<span style='color:#e8590c'>" + html_extra + "</span>")
                    if rp["mismatch"] > 1e-4:
                        lines.append("<span style='color:#e8590c'>"
                                     + T("Not developable: the surface must stretch to lie flat.") + "</span>")
                elif part.get("kind") == "loft":
                    rp = LO.report(part)
                    lines = [T("Sheet loft"),
                             T("Flat pattern {a} × {b}", a=fmt_len(rp["size"][0]), b=fmt_len(rp["size"][1])),
                             T("Area {a} · mass {m} kg", a=fmt_area(rp["area"]), m=f"{rp['mass']:.2f}"),
                             T("Largest stretch {s} %", s=f"{rp['stretch'] * 100:.2f}"),
                             T("Seam length {l}", l=fmt_len(rp["seam"]))]
                    probs = [(c, None, v) for c, v in LO.hole_checks(part)]
                    if part.get("holes"):
                        lines.append(T("{n} holes or slots", n=len(part["holes"])))
                else:
                    rp = self.report_of(part)
                    kname = {"din6935": "DIN 6935", "handbook": "Machinery's Handbook",
                             "table": T("my table"), "fixed": T("fixed")}.get(part.get("k_mode", "fixed"), "")
                    lines = [T("Folded sheet · {n} bends", n=rp["bends"]),
                             T("Flat pattern {a} × {b}", a=fmt_len(rp["size"][0]), b=fmt_len(rp["size"][1])),
                             T("Area {a} · mass {m} kg", a=fmt_area(rp["area"]), m=f"{rp['mass']:.2f}"),
                             T("Thickness {t} · inner radius {r} · K {k}", t=fmt_fine(part["t"]),
                               r=fmt_fine(part["r"]), k=f"{rules.k_factor(part):.3f} ({kname})")]
                    probs = M.checks(part)
                    if part.get("role") == "gusset":
                        lines[0] = T("Welded gusset")
                    if part.get("holes"):
                        lines.append(T("{n} holes or slots", n=len(part["holes"])))
                    ribs = sum(len(f.get("ribs", [])) for f in part["flanges"])
                    if ribs:
                        lines.append(T("{n} pressed ribs", n=ribs))
                    if part.get("tabs"):
                        lines.append(T("{n} tabs", n=len(part["tabs"])))
                    if part.get("forms"):
                        lines.append(T("{n} louvres or embosses", n=len(part["forms"])))
                    hems = sum(1 for f in part["flanges"] if f.get("kind") == "hem")
                    if hems:
                        lines.append(T("{n} hems", n=hems))
                    if part.get("hinges"):
                        lines.append(T("{n} knuckles", n=sum(len(h["own"]) for h in part["hinges"])))
                    for txt in self.joint_problems(part):
                        probs.append(("text", None, txt))
                html = "<br>".join(lines)
                if probs:
                    html += "<br><span style='color:#e8590c'>" + "<br>".join(
                        Tool.reason_text((c, v)) for c, _f, v in probs) + "</span>"
                else:
                    html += "<br><span style='color:#1a7f4b'>" + T("Within the sheet-metal rules") + "</span>"
                if part.get("flat"):
                    html += "<br><i>" + T("Shown flat") + "</i>"
                self.info.setText(html)
            except Exception as exc:                         # noqa: BLE001
                self.info.setText(str(exc))

    return Panel()


TOOLBAR = (
    # (icon, text, what it does, section shown, mode it arms)
    ("plate", "Base plate", "create_plate", "new", None),
    ("loft", "Sheet loft", "create_loft", "loft", None),
    ("stretch", "Make the selected faces a sheet", "convert_faces", "new", None),
    None,
    ("unfold", "Unfold", "unfold", None, None),
    ("refold", "Refold", "refold", None, None),
    ("dxf", "Export the flat pattern (DXF)…", "export_dxf", None, None),
    None,
    ("hole", "Holes and slots", "hole", "holes", "hole"),
    ("louvre", "Louvres and embosses", "form", "forming", "form"),
    None,
    ("hem", "Hem", "hem", "edges", "hem"),
    ("jog", "Jog", "jog", "edges", "jog"),
    ("corner", "Corner: chamfer or round", "corner", "cuts", "corner"),
    ("notch", "Notch in an edge", "notch", "cuts", "notch"),
    ("lance", "Lanced tab", "lance", "cuts", "lance"),
    ("mirror", "Symmetry", "symmetry_button", "symmetry", "mirror"),
    ("cut", "Cut by a plane", "cut_button", "symmetry", "cut"),
    ("weld", "Weld the selected sheets", "weld_selected", "symmetry", None),
    ("seam", "Open or close an edge in the flat pattern", "seam", "symmetry", "seam"),
    ("gusset", "Welded gussets", "gusset", "reinf", "gusset"),
    ("rib", "Pressed ribs", "rib", "reinf", "rib"),
    None,
    ("tabs", "Tabs and slots", "tabs", "assembly", "tabs"),
    ("hinge", "Hinge", "hinge", "assembly", "hinge"),
    ("bom", "Bill of sheets (CSV)…", "export_bom", None, None),
    None,
    ("material", "Material", None, "material", None),
)


def make_toolbar(app, panel):
    """The Sheet Metal toolbar: every function one click away. A tool that places something
    arms it (the button stays down while it waits for the click in the model) and opens just
    its settings in the panel."""
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtWidgets import QToolBar
    win = app.window
    bar = QToolBar(T("Sheet Metal"), win)
    bar.setObjectName("sheetmetal_toolbar")
    bar.setIconSize(QSize(24, 24))
    acts = {}
    for item in TOOLBAR:
        if item is None:
            bar.addSeparator(); continue
        ic, text, what, section, mode = item
        act = bar.addAction(icon(ic), T(text))
        act.setToolTip(T(text))
        if mode is not None:
            act.setCheckable(True)

        def run(_checked=False, what=what, section=section, mode=mode, act=act):
            if section:
                panel.focus_section(section)
            if mode in ("mirror", "cut") and panel.tool.mode != mode:
                getattr(panel, what)()                       # selection: at once; else armed
            elif mode is not None:
                if panel.tool.mode == mode or (mode == "hinge" and panel.tool.mode == "hinge1"):
                    panel.tool.mode = None; panel.tool.ghost = None
                    panel.refresh(); app.viewport.update()
                else:
                    panel.arm(mode)
            elif what == "unfold":
                panel.set_flat(True)
            elif what == "refold":
                panel.set_flat(False)
            elif what:
                getattr(panel, what)()
            sync()
        act.triggered.connect(run)
        acts[(ic, mode)] = (act, mode)

    def sync():
        m = panel.tool.mode
        m = "hinge" if m == "hinge1" else m
        for act, mode in acts.values():
            if mode is not None and act.isChecked() != (m == mode):
                act.setChecked(m == mode)
    bar._sm_sync = sync
    try:
        win.addToolBar(Qt.TopToolBarArea, bar)
        win.insertToolBarBreak(bar)
    except Exception:                                        # noqa: BLE001
        pass
    return bar


def setup_ui(app):
    from PySide6.QtCore import QTimer
    panel = make_panel(app)
    try:
        dock = app.add_panel(T("Sheet Metal"), panel, icon=icon("flange"))
    except TypeError:                                        # older IngeTrazo: no tab icon
        dock = app.add_panel(T("Sheet Metal"), panel)
    panel._dock = dock
    bar = None
    try:
        bar = make_toolbar(app, panel)
        panel._toolbar = bar
        app.restore_toolbar_layout()
        cb = panel.cb_bar
        cb.setVisible(True)
        cb.setChecked(not bar.isHidden())
        cb.toggled.connect(lambda on: bar.setVisible(bool(on)))

        def seen(on, cb=cb):
            if cb.isChecked() != bool(on):
                cb.blockSignals(True); cb.setChecked(bool(on)); cb.blockSignals(False)
        bar.visibilityChanged.connect(seen)
        # the host re-applies its saved layout as extensions arrive: follow it
        for ms in (300, 1500):
            QTimer.singleShot(ms, lambda: seen(not bar.isHidden()))
    except Exception:                                        # noqa: BLE001 — the panel still works
        bar = None
    tool = panel.tool
    app.add_overlay(tool.paint)
    flt = DragFilter(tool)
    flt.hook(app)
    panel._filter = flt
    try:
        app.on_document_changed(lambda *a: (flt.hook(app), panel.refresh_units(), panel.refresh()))
    except Exception:                                        # noqa: BLE001
        pass
    # follow the selection (the host has no selection signal: a light timer)
    state = {"sel": None}

    def tick():
        try:
            flt.hook(app)
        except Exception:                                    # noqa: BLE001
            pass
        try:
            if tool.mode is not None and not tool.host_free() and getattr(tool, "_armed_tool", None) is not \
                    getattr(tool.vp, "active_tool", None):
                tool.mode = None; tool.ghost = None; tool.end_dims(); tool.vp.update()   # the host's tool now
        except Exception:                                    # noqa: BLE001
            pass
        try:
            g = tool.group()
        except Exception:                                    # noqa: BLE001
            g = None
        try:
            key = (g, tuple(id(x) for x in tool.groups()))
        except Exception:                                    # noqa: BLE001
            key = (g, ())
        if bar is not None:
            try:
                bar._sm_sync()
            except Exception:                                # noqa: BLE001
                pass
        if key != state["sel"]:
            state["sel"] = key
            if tool.last is not None and tool.last["group"] is not g:
                tool.last = None
            panel.refresh()

    timer = QTimer(panel); timer.timeout.connect(tick); timer.start(300)
    panel._timer = timer
    try:
        app.add_menu_action(T("Sheet Metal: base plate"), panel.create_plate)
        app.add_menu_action(T("Sheet Metal: sheet loft"), panel.create_loft)
        if bar is not None:
            app.add_menu_action(T("Sheet Metal: show the toolbar"), lambda *_a: (bar.show(), bar.raise_()))
    except Exception:                                        # noqa: BLE001
        pass
    return panel, dock
