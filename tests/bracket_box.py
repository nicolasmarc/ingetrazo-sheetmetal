"""A test part with every cut: corners, notches, lanced tabs (built in code)."""
import math
import numpy as np
from sheetmetal import model as M, cuts as CU, features as FT, dxf

def bracket(sign=1.0):
    """The test box: base 360 × 200, two walls 300 with a corner cut 180 × 150, an end wall
    70, two ears 80 × 200 with 2 × Ø30 and R20 corners, a lanced tab in each wall."""
    p = M.rectangle(0.36, 0.2, t=0.002, r=0.01)
    p, w1 = M.add_flange(p, 0, 0, -math.pi / 2, 0.3)
    p, w2 = M.add_flange(p, 0, 2, -math.pi / 2, 0.3)
    p, e = M.add_flange(p, 0, 1, -math.pi / 2, 0.07)
    p["corners"] = [{"panel": w1, "v": 3, "kind": "chamfer", "a": 0.18, "b": 0.15},
                    {"panel": w2, "v": 2, "kind": "chamfer", "a": 0.15, "b": 0.18}]
    ears = []
    for w, edge in ((w1, 1), (w2, 3)):
        p, ear = M.add_flange_auto(p, w, edge, sign * math.pi / 2, 0.08)
        f = M.flange_by_id(p, ear)
        if edge == 1:
            f["ia"] = 0.1
        else:
            f["ib"] = 0.1
        ears.append(ear)
        p["corners"] += [{"panel": ear, "v": 2, "kind": "round", "r": 0.02},
                         {"panel": ear, "v": 3, "kind": "round", "r": 0.02}]
        p = FT.add_holes(p, ear, [{"c": [0.05, 0.045], "d": 0.03}, {"c": [0.15, 0.045], "d": 0.03}])
        p, ln = CU.add_lance(p, w, (0.18, 0.15), (0.0, 1.0), 0.04, 0.05, 0.02, 0.002, sign * math.pi / 2)
        p = FT.add_holes(p, ln, [{"c": [0.02, 0.03], "d": 0.02}])
    p = FT.add_holes(p, 0, [{"c": [0.12, 0.06], "w": 0.06, "h": 0.004, "a": math.pi / 2},
                            {"c": [0.12, 0.14], "w": 0.06, "h": 0.004, "a": math.pi / 2}])
    p["notches"] = [{"panel": e, "edge": 2, "s": 0.06, "w": 0.004, "d": 0.015, "shape": "u"},
                    {"panel": e, "edge": 2, "s": 0.14, "w": 0.004, "d": 0.015, "shape": "u"}]
    return p

