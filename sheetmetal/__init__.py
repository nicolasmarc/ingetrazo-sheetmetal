# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""Sheet Metal for IngeTrazo: folded parts and developable sheet lofts, with their flat patterns.

The geometry (``model``, ``loft``, ``rules``) is pure Python + numpy; the panel
and the handles (``ui``) are imported only inside IngeTrazo."""
__version__ = "0.3.11"

_STATE = {}


def setup(app):
    from . import ui
    _STATE["panel"], _STATE["dock"] = ui.setup_ui(app)
