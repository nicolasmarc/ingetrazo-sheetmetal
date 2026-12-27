# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""Sheet-metal rules: materials and the tolerances every gesture is checked against.

Pure Python (no Qt). The numbers are starting values to adjust to the
shop's own press brake and tooling, not a standard: the panel lets the user
change them, and they are saved with each part.
"""
from __future__ import annotations

import math

#: key -> minimum inner radius (× thickness), default K-factor, density kg/m³
MATERIALS = {
    "steel": {"rmin": 1.0, "k": 0.44, "density": 7850.0},
    "stainless": {"rmin": 1.5, "k": 0.45, "density": 7930.0},
    "aluminium": {"rmin": 1.5, "k": 0.43, "density": 2660.0},
    "galvanised": {"rmin": 1.0, "k": 0.44, "density": 7850.0},
    "copper": {"rmin": 1.0, "k": 0.42, "density": 8940.0},
}

#: shortest straight flange after a bend, as a multiple of the thickness
FLANGE_MIN_FACTOR = 4.0
#: bend angle limits (degrees, absolute value): beyond 179° it is a hem
ANGLE_MIN_DEG = 1.0
ANGLE_MAX_DEG = 179.0
#: smallest gap left between two flanges meeting at a corner
CORNER_GAP = 0.0005


def material(key: str) -> dict:
    return MATERIALS.get(key, MATERIALS["steel"])


def min_radius(part: dict) -> float:
    """Smallest inner bend radius allowed for the part's material and thickness (m)."""
    return material(part.get("material", "steel"))["rmin"] * float(part["t"])


def min_flange(part: dict) -> float:
    return float(part.get("flange_min", FLANGE_MIN_FACTOR)) * float(part["t"])


def clamp_length(part: dict, value: float):
    """``(value kept, reason or None)`` for a straight flange length (m)."""
    lo = min_flange(part)
    if value < lo:
        return lo, ("flange_min", lo)
    return value, None


def clamp_angle(value: float):
    """``(angle kept, reason or None)`` for a signed bend angle (rad)."""
    s = 1.0 if value >= 0 else -1.0
    a = abs(value)
    lo, hi = math.radians(ANGLE_MIN_DEG), math.radians(ANGLE_MAX_DEG)
    if a < lo:
        return s * lo, ("angle_min", lo)
    if a > hi:
        return s * hi, ("angle_max", hi)
    return value, None


def clamp_radius(part: dict, value: float):
    lo = min_radius(part)
    if value < lo - 1e-12:
        return lo, ("radius_min", lo)
    return value, None


#: how the K-factor is found: a standard's formula, a fixed value or the shop's own table
K_MODES = ("din6935", "handbook", "fixed", "table")
#: Machinery's Handbook bend allowance BA = (0.017453 R + 0.0078 T) × angle in degrees:
#: the neutral layer at 0.0078 / 0.017453 of the thickness
HANDBOOK_K = 0.0078 / 0.017453


def k_din6935(r: float, t: float) -> float:
    """K-factor from DIN 6935: correction k = 0.65 + 0.5 lg(r / s) for r / s < 5, else 1;
    the neutral layer sits k·s/2 from the inside, so K = k / 2 (kept within 0 … 0.5)."""
    if t <= 0:
        return 0.5
    ratio = r / t
    if ratio >= 5.0:
        return 0.5
    if ratio <= 0:
        return 0.0
    return max(0.0, min(0.5, (0.65 + 0.5 * math.log10(ratio)) / 2.0))


def parse_table(text: str):
    """``"0.5:0.30; 1:0.33; 2:0.40"`` → sorted ``[(r/t, K), ...]``; None when unreadable."""
    out = []
    for item in (text or "").replace(",", ".").replace("\n", ";").split(";"):
        item = item.strip()
        if not item:
            continue
        if ":" not in item:
            return None
        a, b = item.split(":", 1)
        try:
            x, k = float(a), float(b)
        except ValueError:
            return None
        if x < 0 or not (0.0 <= k <= 1.0):
            return None
        out.append((x, k))
    return sorted(out) or None


def table_text(table) -> str:
    return "; ".join(f"{x:g}:{k:g}" for x, k in table)


def k_from_table(table, r: float, t: float) -> float:
    """Straight-line reading between the table's rows (the first / last row beyond them)."""
    ratio = r / t if t > 0 else 0.0
    tab = sorted((float(x), float(k)) for x, k in table)
    if ratio <= tab[0][0]:
        return tab[0][1]
    for (x0, k0), (x1, k1) in zip(tab, tab[1:]):
        if ratio <= x1:
            return k0 + (k1 - k0) * (ratio - x0) / (x1 - x0) if x1 > x0 else k1
    return tab[-1][1]


DEFAULT_TABLE = [(0.5, 0.25), (1.0, 0.33), (2.0, 0.40), (3.0, 0.43), (5.0, 0.50)]


def k_factor(part: dict) -> float:
    """The K-factor the part's bends use, from its ``k_mode`` (a part without one keeps its
    own ``k``)."""
    mode = part.get("k_mode", "fixed")
    r, t = float(part.get("r", 0.0)), float(part["t"])
    if mode == "din6935":
        return k_din6935(r, t)
    if mode == "handbook":
        return HANDBOOK_K
    if mode == "table" and part.get("k_table"):
        return k_from_table(part["k_table"], r, t)
    return float(part.get("k", 0.44))


def bend_allowance(angle: float, r: float, t: float, k: float) -> float:
    """Developed length of a bend: |angle| × (r + K·t)."""
    return abs(angle) * (r + k * t)
