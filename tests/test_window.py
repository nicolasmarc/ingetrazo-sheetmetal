"""The extension in the real IngeTrazo window: create, fold by handles, type values, unfold.

Needs an IngeTrazo source tree: INGETRAZO=/path/to/ingetrazo (skipped otherwise)."""
import math
import os
import shutil
import sys
import time

import pytest

ROOT = os.environ.get("INGETRAZO")
pytestmark = pytest.mark.skipif(not ROOT or not os.path.isdir(ROOT), reason="no IngeTrazo tree")


@pytest.fixture(scope="module")
def win(tmp_path_factory):
    data = tmp_path_factory.mktemp("xdg")
    plug = data / "ingetrazo" / "plugins"
    plug.mkdir(parents=True)
    shutil.copytree(os.path.join(os.path.dirname(__file__), "..", "sheetmetal"), plug / "sheetmetal")
    os.environ["XDG_DATA_HOME"] = str(data)
    os.environ["XDG_CONFIG_HOME"] = str(tmp_path_factory.mktemp("cfg"))
    sys.path.insert(0, ROOT)
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from core.i18n import set_language
    set_language("fr")
    from views.main_window import MainWindow
    w = MainWindow(); w._is_dirty = lambda: False
    w.resize(1500, 950); w.show()
    _pump(app, 1.0)
    yield app, w
    w.close()


def _pump(app, s=0.0):
    t = time.time()
    while True:
        app.processEvents()
        if time.time() - t >= s:
            break
        time.sleep(0.01)


def _ext():
    return sys.modules[[k for k in sys.modules if k.endswith("sheetmetal") and "plugin" in k][0]]


def _drag(app, tool, vp, h, to_world):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    def ev(kind, pos):
        t = {"press": QEvent.MouseButtonPress, "move": QEvent.MouseMove, "rel": QEvent.MouseButtonRelease}[kind]
        btns = Qt.NoButton if kind == "rel" else Qt.LeftButton
        e = QMouseEvent(t, QPointF(*pos), vp.mapToGlobal(QPointF(*pos)), Qt.LeftButton, btns, Qt.NoModifier)
        QApplication.sendEvent(vp, e); _pump(app, 0.02)

    a, b, _f = tool._screen(h)
    start = b if b is not None else a
    q = tool.px([to_world])[0][0]
    ev("move", start); ev("press", start)
    for k in range(1, 5):
        ev("move", start + (q - start) * k / 4)
    ev("rel", q)


def _type(app, tool, vp, text):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication
    QApplication.sendEvent(vp, QKeyEvent(QEvent.KeyPress, Qt.Key_0, Qt.NoModifier, text[0])); _pump(app, 0.05)
    ed = tool._editor
    assert ed is not None
    ed.setText(text)
    QApplication.sendEvent(ed, QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier)); _pump(app, 0.05)


def _h(tool, kind, pid=None, edge=None, sign=None, fid=None):
    for h in tool.handles():
        if (h["kind"] == kind and (pid is None or h.get("pid") == pid) and (edge is None or h.get("edge") == edge)
                and (sign is None or h.get("sign") == sign) and (fid is None or h.get("fid") == fid)):
            return h
    raise AssertionError((kind, pid, edge))


def test_fold_a_tray_by_handles(win):
    app, w = win
    import core.units as U
    sm = _ext(); ui = sm.ui
    panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    U.apply_units(vp.scene, {"length": "mm", "precision": 1}); panel.refresh_units()
    panel.create_plate(); _pump(app, 0.2)
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    g = tool.group()
    assert g is not None and ui.part_of(g)["kind"] == "folded"
    n0 = len(vp.history.undo_stack)
    h = _h(tool, "fold", 0, 0, 1.0); _drag(app, tool, vp, h, h["o"] + h["dir"] * 0.04)
    assert len(ui.part_of(g)["flanges"]) == 1
    _type(app, tool, vp, "50")
    f = ui.part_of(g)["flanges"][0]
    assert f["length"] == pytest.approx(0.05) and f["angle"] == pytest.approx(math.pi / 2)
    assert len(vp.history.undo_stack) == n0 + 1           # typing replaced the drag
    h = _h(tool, "angle", fid=f["id"]); _drag(app, tool, vp, h, h["o"] + h["d"] * 0.01)
    _type(app, tool, vp, "120")
    assert math.degrees(ui.part_of(g)["flanges"][0]["angle"]) == pytest.approx(120)
    # a flange shorter than the rule is held back
    h = _h(tool, "fold", 0, 2, 1.0); _drag(app, tool, vp, h, h["o"] + h["dir"] * 0.004)
    f2 = ui.part_of(g)["flanges"][-1]
    assert f2["length"] == pytest.approx(4 * 0.002)
    # pull the far edge of the first flange
    h = _h(tool, "pull", pid=f["id"], edge=2); _drag(app, tool, vp, h, h["o"] + h["dir"] * 0.01)
    _type(app, tool, vp, "30")
    assert ui.part_of(g)["flanges"][0]["length"] == pytest.approx(0.03)
    # undo walks back one gesture at a time
    vp.history.undo(); _pump(app, 0.05)
    assert ui.part_of(g)["flanges"][0]["length"] == pytest.approx(0.05)
    vp.history.redo(); _pump(app, 0.05)
    panel.set_flat(True); _pump(app, 0.1)
    assert ui.part_of(g)["flat"] and "Développé" in panel.info.text()
    panel.set_flat(False)


def test_units_follow_the_document(win):
    app, w = win
    import core.units as U
    sm = _ext(); panel = sm._STATE["panel"]; vp = w.viewport
    for unit, suffix in (("ft-in", '"'), ("mm", "mm"), ("ft", "'"), ("cm", "cm")):
        U.apply_units(vp.scene, {"length": unit, "precision": 2})
        panel.refresh_units()
        assert panel.t.suffix().strip().endswith(suffix) or suffix in panel.t.suffix(), (unit, panel.t.suffix())
        assert panel.t.metres() == pytest.approx(0.002)


def test_loft_in_window(win):
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.selection.clear()
    panel.create_loft(); _pump(app, 0.2)
    g = tool.group()
    part = ui.part_of(g)
    assert part["kind"] == "loft" and len(g.mesh.faces) > 50
    assert "0.00 %" in panel.info.text() or "0,00 %" in panel.info.text()
    panel.set_flat(True); _pump(app, 0.1)
    assert ui.part_of(g)["flat"]
