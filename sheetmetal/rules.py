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


def bend_allowance(angle: float, r: float, t: float, k: float) -> float:
    """Developed length of a bend: |angle| × (r + K·t)."""
    return abs(angle) * (r + k * t)
