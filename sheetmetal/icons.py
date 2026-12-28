# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""The tool icons, drawn in code (IngeTrazo has no icon registry and some builds lack QtSvg).

Each icon is a few strokes on a 24 × 24 grid, written with a tiny subset of
SVG path words (M L H V Q Z) plus ellipses and circles."""
from __future__ import annotations

ICONS = {
    "plate": ["M3 13 L13 8.5 L21 11.5 L11 16 Z", "M3 13 V15 L11 18 V16 M11 18 L21 13.5 V11.5"],
    "loft": ["E12 5.5 4.5 1.8", "M3 17 L12 21 L21 17 L12 13.5 Z", "M7.5 5.5 L3 17 M16.5 5.5 L21 17"],
    "flange": ["M3 19 H13 Q17 19 17 15 V4", "M3 16 H12.5 Q14 16 14 14.5 V4"],
    "unfold": ["M3 18 H8 Q10 18 10 16 V9", "M12 13 H16 M14.5 11.5 L16 13 L14.5 14.5", "M17 18 H22"],
    "refold": ["M2 18 H7", "M9 13 H13 M11.5 11.5 L13 13 L11.5 14.5", "M15 18 H20 Q22 18 22 16 V9"],
    "material": ["M4 8 L12 4 L20 8 L12 12 Z", "M4 12 L12 16 L20 12 M4 16 L12 20 L20 16"],
    "hole": ["M3 13 L13 8.5 L21 11.5 L11 16 Z", "E8.5 12.6 1.7 0.9", "E12 11 1.7 0.9", "E15.5 12.8 1.7 0.9"],
    "gusset": ["M4 3 V20 H21", "M6.5 7 V17.5 H17 Z"],
    "rib": ["M4 3 V20 H21", "M4 11 L13 20", "M7 12 Q7 17 12 17"],
    "tabs": ["M3 17 H21 V19 H3 Z", "M8 4 V13 H10 V17 M14 17 V13 H16 V4"],
    "hinge": ["M3 14 H9", "M15 14 H21", "E7 10 2.4 2.4", "E12 10 2.4 2.4", "E17 10 2.4 2.4", "M3 10 H21"],
    "hem": ["M3 17 H18 Q21 17 21 14.5 Q21 12 18 12 H8"],
    "jog": ["M3 17 H9 L12 9 H21"],
    "louvre": ["M3 16 L13 11 L21 14 L11 19 Z", "M8 15 Q10 12.5 12 13.5", "M11 16.5 Q13 14 15 15"],
    "dxf": ["M5 3 H15 L19 7 V21 H5 Z", "M15 3 V7 H19", "M8 12 H16", "M8 15 H16", "M8 18 H13"],
    "bom": ["M5 3.5 H19 V20.5 H5 Z", "M8 8 H16 M8 12 H16 M8 16 H13"],
    "corner": ["M4 20 V4 H13 L20 11 V20 Z", "M4 20 H20"],
    "notch": ["M3 6 H10 V13 H14 V6 H21 V19 H3 Z"],
    "lance": ["M3 19 H21 V6 H3 Z", "M9 19 V11 Q9 8.5 12 8.5 Q15 8.5 15 11 V19", "M11 19 Q11 22 14 22"],
    "mirror": ["M12 3 V21", "M10 6 L4 18 H10 Z", "M14 6 L20 18 H14 Z"],
    "cut": ["M4 18 L11 11 L4 4", "M20 18 L13 11 L20 4", "M12 2 V22"],
    "weld": ["M3 12 H10", "M14 12 H21", "M10 8 Q12 12 10 16", "M14 8 Q12 12 14 16"],
    "seam": ["M4 20 L12 4 L20 20", "M8 13 H16", "M12 4 V9"],
    "stretch": ["M3 4 L21 4 L19 20 L5 20 Z", "M4 10 Q12 12 20 10 M4.6 15 Q12 17 19.4 15 M9 4 L9.5 20 M15 4 L14.5 20"],
}


def _tokens(d):
    out = []
    num = ""
    for ch in d:
        if ch.isalpha():
            if num:
                out.append(float(num)); num = ""
            out.append(ch)
        elif ch in " ,":
            if num:
                out.append(float(num)); num = ""
        else:
            num += ch
    if num:
        out.append(float(num))
    return out


def path_of(d):
    """A QPainterPath from one icon stroke."""
    from PySide6.QtGui import QPainterPath
    p = QPainterPath()
    tk = _tokens(d)
    i = 0; x = y = 0.0
    while i < len(tk):
        c = tk[i]; i += 1
        if c == "M":
            x, y = tk[i], tk[i + 1]; i += 2; p.moveTo(x, y)
        elif c == "L":
            x, y = tk[i], tk[i + 1]; i += 2; p.lineTo(x, y)
        elif c == "H":
            x = tk[i]; i += 1; p.lineTo(x, y)
        elif c == "V":
            y = tk[i]; i += 1; p.lineTo(x, y)
        elif c == "Q":
            cx, cy, x, y = tk[i:i + 4]; i += 4; p.quadTo(cx, cy, x, y)
        elif c == "Z":
            p.closeSubpath()
        elif c == "E":                                   # ellipse: cx cy rx ry
            cx, cy, rx, ry = tk[i:i + 4]; i += 4
            p.addEllipse(cx - rx, cy - ry, 2 * rx, 2 * ry)
        else:
            while i < len(tk) and not isinstance(tk[i], str):
                i += 1
    return p


def icon(key, color="#2b3138", size=24):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size * 2 / 24.0, size * 2 / 24.0)
    pen = QPen(QColor(color), 1.6)
    pen.setCapStyle(Qt.RoundCap); pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen); p.setBrush(Qt.NoBrush)
    for d in ICONS.get(key, []):
        p.drawPath(path_of(d))
    p.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)
