"""The extension in the real IngeTrazo window: create, fold by handles, type values, unfold.

Needs an IngeTrazo source tree: INGETRAZO=/path/to/ingetrazo (skipped otherwise)."""
import math
import numpy as np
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


def _click(app, tool, vp, h):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    a, b, _f = tool._screen(h)
    pos = b if b is not None else a
    for t, btns in ((QEvent.MouseMove, Qt.NoButton), (QEvent.MouseButtonPress, Qt.LeftButton),
                    (QEvent.MouseButtonRelease, Qt.NoButton)):
        e = QMouseEvent(t, QPointF(*pos), vp.mapToGlobal(QPointF(*pos)), Qt.LeftButton, btns, Qt.NoModifier)
        QApplication.sendEvent(vp, e); _pump(app, 0.02)


def test_box_sides_corners_scale_and_dxf(win, tmp_path):
    app, w = win
    import core.units as U
    sm = _ext(); ui = sm.ui
    panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    U.apply_units(vp.scene, {"length": "mm", "precision": 1}); panel.refresh_units()
    vp.scene.selection.clear()
    panel.create_plate(); _pump(app, 0.2)
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    g = tool.group()
    for e in range(4):
        h = _h(tool, "fold", 0, e, 1.0); _drag(app, tool, vp, h, h["o"] + h["dir"] * 0.04)
        _type(app, tool, vp, "40")
    part = ui.part_of(g)
    assert len(part["flanges"]) == 4 and not ui.M.collisions(part)
    # close one corner by clicking its square (open -> a over b)
    h = _h(tool, "corner")
    _click(app, tool, vp, h)
    assert ui.M.joint_of(ui.part_of(g), 0, h["vertex"]) == "a_over_b"
    # narrow a flange from its side, then type the exact offset
    fid = ui.part_of(g)["flanges"][0]["id"]
    h = _h(tool, "side", pid=fid, edge=1); _drag(app, tool, vp, h, h["o"] - h["dir"] * 0.02)
    _type(app, tool, vp, "-25")
    assert ui.M.side_offset(ui.part_of(g), fid, "a") == pytest.approx(-0.025)
    # scale by typing a factor
    h = _h(tool, "scale"); _drag(app, tool, vp, h, h["o"] + h["dir"] * 0.05)
    _type(app, tool, vp, "1.5")
    assert ui.M.edge_length(ui.part_of(g), 0, 0) == pytest.approx(0.45)
    assert ui.part_of(g)["t"] == pytest.approx(0.002)
    path = panel.export_dxf(str(tmp_path / "flat.dxf"))
    text = open(path, encoding="utf-8").read()
    assert "$INSUNITS\n70\n4" in text and "OUTLINE" in text and "BEND" in text


def test_tilted_loft_in_window(win):
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.selection.clear()
    panel.tx.setValue(20.0); panel.ty.setValue(-10.0)
    panel.create_loft(); _pump(app, 0.2)
    part = ui.part_of(tool.group())
    assert part["tilt"] == [20.0, -10.0] and ui.LO.stretch(part) < 1e-9
    panel.tx.setValue(85.0)
    panel.update_loft()
    assert ui.part_of(tool.group())["tilt"] == [20.0, -10.0]         # refused, unchanged
    panel.tx.setValue(0.0); panel.ty.setValue(0.0)


def test_sections_fold_and_remember(win):
    app, w = win
    sm = _ext(); panel = sm._STATE["panel"]
    head = panel.sections["loft"]
    body = head.parent().findChild(type(panel), "sheetmetal_section_body") or None
    was = head.isChecked()
    head.setChecked(not was); _pump(app, 0.05)
    from PySide6.QtCore import QSettings
    assert str(QSettings().value("sheetmetal/section/loft")).lower() in (("true", "1") if not was else ("false", "0"))
    assert panel.tx.isVisibleTo(panel) == (not was)
    head.setChecked(was)


def test_dxf_button_opens_the_save_box(win, tmp_path, monkeypatch):
    app, w = win
    sm = _ext(); panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.selection.clear()
    panel.create_plate(); _pump(app, 0.1)
    from PySide6.QtWidgets import QFileDialog
    seen = {}

    def fake(parent, title, start, flt):
        seen["start"] = start
        return str(tmp_path / "from_button"), flt

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(fake))
    panel.btn_dxf.click(); _pump(app, 0.05)
    assert seen["start"].endswith(".dxf")
    assert (tmp_path / "from_button.dxf").read_text(encoding="utf-8").startswith("0\nSECTION")


def test_loft_between_drawn_rectangle_and_circle(win):
    app, w = win
    import math as _m
    from PySide6.QtGui import QVector3D as V
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    m = vp.scene.mesh
    rect = m.add_face([V(0.5, 0.0, 0.3), V(0.9, 0.0, 0.3), V(0.9, 0.3, 0.3), V(0.5, 0.3, 0.3)])
    circ = m.add_face([V(0.7 + 0.1 * _m.cos(2 * _m.pi * k / 48), 0.15 + 0.1 * _m.sin(2 * _m.pi * k / 48), 0.0)
                       for k in range(48)])
    vp.scene.selection.clear()
    vp.scene.selection.add(rect); vp.scene.selection.add(circ)
    for e in list(m.edges):
        vp.scene.selection.add(e)                         # a box selection takes the lines too
    n0 = len(m.faces)
    g = panel.create_loft(); _pump(app, 0.2)
    assert g is not None
    part = ui.part_of(g)
    assert "bottom3" in part and ui.LO.stretch(part) < 1e-9
    A, nA, B, nB = ui.LO.sections(part)
    assert abs(A[:, 2].max()) < 1e-6 and abs(B[:, 2].min() - 0.3) < 1e-6     # circle below, rectangle above (float32)
    assert len(m.faces) == n0 - 2                         # the outlines are used up
    vp.history.undo(); _pump(app, 0.1)
    assert len(m.faces) == n0


def test_k_choice_in_panel(win):
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    panel.kmode.setCurrentIndex(panel.kmode.findData("din6935")); _pump(app, 0.02)
    assert "0.325" in panel.kinfo.text()
    assert not panel.k.isEnabled() and not panel.ktable.isEnabled()
    vp.scene.selection.clear(); panel.create_plate(); _pump(app, 0.1)
    part = ui.part_of(tool.group())
    assert part["k_mode"] == "din6935" and ui.rules.k_factor(part) == pytest.approx(0.325)
    panel.kmode.setCurrentIndex(panel.kmode.findData("table")); panel.ktable.setText("1:0.31")
    panel._k_changed(); panel.apply_material(); _pump(app, 0.05)
    assert ui.rules.k_factor(ui.part_of(tool.group())) == pytest.approx(0.31)
    panel.kmode.setCurrentIndex(panel.kmode.findData("din6935"))


def test_several_parts_unfold_and_export_together(win, tmp_path):
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    made = []
    for _i in range(3):
        vp.scene.selection.clear(); made.append(panel.create_loft()); _pump(app, 0.05)
    vp.scene.selection.clear()
    for g in made:
        vp.scene.selection.add(g)
    panel.refresh()
    assert "3" in panel.info.text()
    n0 = len(vp.history.undo_stack)
    panel.set_flat(True); _pump(app, 0.05)
    assert all(ui.part_of(g)["flat"] for g in made)
    assert len(vp.history.undo_stack) == n0 + 1               # one undo step for all
    path = panel.export_dxf(str(tmp_path / "three.dxf"))
    import io
    ezdxf = pytest.importorskip("ezdxf")
    doc = ezdxf.readfile(path)
    polys = [e for e in doc.modelspace() if e.dxftype() == "POLYLINE"]
    assert len(polys) == 3
    xs = sorted(min(v.dxf.location.x for v in p.vertices) for p in polys)
    ends = sorted(max(v.dxf.location.x for v in p.vertices) for p in polys)
    assert xs[1] > ends[0] and xs[2] > ends[1]                # side by side, no overlap
    names = [e.dxf.text for e in doc.modelspace() if e.dxftype() == "TEXT"]
    assert any("1." in n for n in names) and any("3." in n for n in names)
    vp.history.undo(); _pump(app, 0.05)
    assert not any(ui.part_of(g)["flat"] for g in made)


def test_one_dxf_per_part(win, tmp_path):
    app, w = win
    sm = _ext(); panel = sm._STATE["panel"]; vp = w.viewport
    made = []
    for _i in range(3):
        vp.scene.selection.clear(); made.append(panel.create_loft()); _pump(app, 0.05)
    vp.scene.selection.clear()
    for g in made:
        vp.scene.selection.add(g)
    panel.dxf_each.setChecked(True)
    try:
        paths = panel.export_dxf(str(tmp_path))
    finally:
        panel.dxf_each.setChecked(False)
    assert len(paths) == 3 and len(set(paths)) == 3
    for pth in paths:
        txt = open(pth, encoding="cp1252").read()
        assert txt.count("POLYLINE") == 1


def test_loft_between_two_open_curves(win):
    app, w = win
    import math as _m
    from PySide6.QtGui import QVector3D as V
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    m = vp.scene.mesh
    U = [V(2.0, 0.3, 0.0), V(2.0, 0.0, 0.0), V(2.4, 0.0, 0.0), V(2.4, 0.3, 0.0)]
    arc = [V(2.2 + 0.12 * _m.cos(_m.pi + k * _m.pi / 16), 0.45 + 0.12 * _m.sin(_m.pi + k * _m.pi / 16), 0.35)
           for k in range(17)]
    edges = [m.add_edge(U[i], U[i + 1]) for i in range(3)] + [m.add_edge(arc[i], arc[i + 1]) for i in range(16)]
    vp.scene.selection.clear()
    for e in edges:
        vp.scene.selection.add(e)
    n0 = len(m.edges)
    g = panel.create_loft(); _pump(app, 0.2)
    assert g is not None
    part = ui.part_of(g)
    assert part.get("open") and ui.LO.stretch(part) < 1e-9
    assert len(m.edges) == n0 - 19                         # the two curves are used up
    vp.history.undo(); _pump(app, 0.1)
    assert len(m.edges) == n0


def test_parts_follow_the_hosts_move_and_rotate(win):
    app, w = win
    from PySide6.QtGui import QVector3D as V
    from core.history import MoveGroupCommand, RotateGroupCommand
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.selection.clear()
    loft = panel.create_loft(); _pump(app, 0.05)
    vp.scene.selection.clear()
    plate = panel.create_plate(); _pump(app, 0.05)
    rep0 = ui.LO.report(ui.part_of(loft))
    vp.history.execute(MoveGroupCommand(loft, V(1.5, 0.0, 0.0)))
    vp.history.execute(RotateGroupCommand(loft, V(1.5, 0, 0), V(0, 0, 1), 30.0))
    vp.history.execute(MoveGroupCommand(plate, V(0.0, -1.0, 0.0)))
    _pump(app, 0.05)
    c_before = np.mean([[v.position.x(), v.position.y()] for v in loft.mesh.vertices], axis=0)
    vp.scene.selection.clear(); vp.scene.selection.add(loft); vp.scene.selection.add(plate)
    panel.set_flat(True); panel.set_flat(False); _pump(app, 0.05)
    c_after = np.mean([[v.position.x(), v.position.y()] for v in loft.mesh.vertices], axis=0)
    assert np.allclose(c_before, c_after, atol=1e-4)                # it did not jump back
    assert ui.LO.report(ui.part_of(loft))["size"] == pytest.approx(rep0["size"], rel=1e-6)
    ys = [v.position.y() for v in plate.mesh.vertices]
    assert max(ys) < -0.7                                           # the plate stayed moved


def _click_at(app, vp, pos):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    for t, b in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
        QApplication.sendEvent(vp, QMouseEvent(t, QPointF(*pos), vp.mapToGlobal(QPointF(*pos)),
                                               Qt.LeftButton, b, Qt.NoModifier))
        _pump(app, 0.02)


def test_holes_gussets_ribs_tabs_and_bill(win, tmp_path):
    app, w = win
    import csv
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_plate(); _pump(app, 0.05)
    part = ui.part_of(g)
    p2, fid = ui.M.add_flange(part, 0, 1, math.pi / 2, 0.06)
    tool.commit(g, p2); _pump(app, 0.05)
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    # a row of 3 holes, by a real click in the middle of the base plate
    panel.hd.set_metres(0.012); panel.hn.setValue(3); panel.hp.set_metres(0.05)
    panel.arm("hole")
    b = ui.part_of(g)["base"]
    centre = np.asarray(b["origin"]) + 0.15 * np.asarray(b["u"]) + 0.1 * np.asarray(b["v"])
    pos = tool.px([centre])[0][0]
    _click_at(app, vp, pos)
    holes = ui.part_of(g).get("holes", [])
    assert len(holes) == 3 and tool.mode is None
    # gussets: click on the flange
    pans, _b = ui.M.panels(ui.part_of(g))
    fl = pans[fid]
    on_flange = fl.world(np.array([0.1, 0.04]))
    panel.gn.setValue(2)
    panel.arm("gusset")
    gs = panel.pick(on_flange + fl.N * 1.0, -fl.N)
    assert len(gs) == 2 and all(ui.part_of(x)["role"] == "gusset" for x in gs)
    # ribs on the same bend
    panel.rn.setValue(3)
    panel.arm("rib")
    panel.pick(on_flange + fl.N * 1.0, -fl.N)
    assert len(ui.M.flange_by_id(ui.part_of(g), fid)["ribs"]) == 3
    # tabs and slots between one gusset and the part
    vp.scene.selection.clear(); vp.scene.selection.add(gs[0]); vp.scene.selection.add(g)
    assert panel.make_tabs() is not None
    ga = ui.part_of(gs[0]); gb = ui.part_of(g)
    assert len(ga["tabs"]) == 4 and len(gb["holes"]) == 3 + 4
    assert not panel.joint_problems(ga)
    # the bill of sheets counts the two gussets? one has tabs, so it differs: 3 rows
    vp.scene.selection.clear()
    path = panel.export_bom(str(tmp_path / "bom.csv"))
    rows = list(csv.reader(open(path, encoding="utf-8-sig"), delimiter=";"))
    assert rows[0][0] == "Pièce" and len([r for r in rows[1:] if r and r[0] and not r[0].startswith("Masse")]) == 3
    # DXF of the part: holes and slots on their layer, ribs marked
    vp.scene.selection.add(g)
    out = panel.export_dxf(str(tmp_path / "bac.dxf"))
    txt = open(out, encoding="cp1252").read()
    assert txt.count("\nHOLE\n") > 7 and "NERVURE" in txt
    # undo takes the tabs and slots off in one step
    vp.history.undo(); _pump(app, 0.05)
    assert len(ui.part_of(g)["holes"]) == 3 and not ui.part_of(gs[0]).get("tabs")
    # moving the gusset away breaks the joint: it says so
    vp.history.redo(); _pump(app, 0.05)
    from PySide6.QtGui import QVector3D as V
    from core.history import MoveGroupCommand
    vp.history.execute(MoveGroupCommand(gs[0], V(0.0, 0.0, 0.05))); _pump(app, 0.05)
    assert panel.joint_problems(ui.part_of(gs[0]))


def test_holes_on_a_loft_by_click_and_signed_angles(win, tmp_path):
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_loft(); _pump(app, 0.05)
    part = ui.part_of(g)
    fac = ui.LO.facets(part)
    k = max(range(len(fac)), key=lambda k: np.linalg.norm(np.cross(fac[k][0][1] - fac[k][0][0],
                                                                   fac[k][0][2] - fac[k][0][0])))
    T3 = fac[k][0]; c = T3.mean(0); n = np.cross(T3[1] - T3[0], T3[2] - T3[0]); n /= np.linalg.norm(n)
    panel.hshape.setCurrentIndex(0); panel.hd.set_metres(0.015); panel.hn.setValue(2); panel.hp.set_metres(0.04)
    panel.arm("hole")
    assert panel.pick(c + n * 2.0, -n) is g
    assert len(ui.part_of(g)["holes"]) == 2
    V, F = ui.solid_of(ui.part_of(g))
    assert len(F) > 0
    panel.set_flat(True); panel.set_flat(False)
    panel.bstyle.setCurrentIndex(0); panel.bmeasure.setCurrentIndex(0)
    vp.scene.selection.clear(); vp.scene.selection.add(g)
    txt = open(panel.export_dxf(str(tmp_path / "l.dxf")), encoding="cp1252").read()
    assert txt.count("\nHOLE\n") >= 2 and "%%d" in txt and "HAUT" not in txt
    panel.bstyle.setCurrentIndex(1)
    txt = open(panel.export_dxf(str(tmp_path / "l2.dxf")), encoding="cp1252").read()
    assert "HAUT" in txt or "BAS" in txt


def test_preview_follows_the_cursor_before_the_click(win):
    app, w = win
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_plate(); _pump(app, 0.05)
    p2, fid = ui.M.add_flange(ui.part_of(g), 0, 1, math.pi / 2, 0.06)
    tool.commit(g, p2)
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    b = ui.part_of(g)["base"]
    near_mid = np.asarray(b["origin"]) + 0.152 * np.asarray(b["u"]) + 0.1 * np.asarray(b["v"])
    pos = tool.px([near_mid])[0][0]

    def hover(pt):
        QApplication.sendEvent(vp, QMouseEvent(QEvent.MouseMove, QPointF(*pt), vp.mapToGlobal(QPointF(*pt)),
                                               Qt.NoButton, Qt.NoButton, Qt.NoModifier))
        _pump(app, 0.02)
    panel.hd.set_metres(0.01); panel.hn.setValue(3); panel.hp.set_metres(0.04)
    panel.arm("hole"); hover(pos)
    gh = tool.ghost
    assert gh and gh["ok"] and len(gh["lines"]) == 3 and len(gh["dims"]) == 4
    vp.repaint(); _pump(app, 0.05)                                   # the preview paints
    # it snaps to the middle of the plate
    plan = panel._plan_holes(*[np.asarray(x, float) for x in tool._ray(QPointF(*pos))])
    assert plan["holes"][1]["c"][0] == pytest.approx(0.15) and plan["holes"][1]["c"][1] == pytest.approx(0.1)
    # gussets and ribs preview on a flange
    pans, _b = ui.M.panels(ui.part_of(g)); fl = pans[fid]
    panel.arm("gusset")
    gh = panel.ghost(fl.world(np.array([0.1, 0.03])) + fl.N, -fl.N)
    assert gh["ok"] and len(gh["lines"]) == panel.gn.value()
    panel.arm("rib")
    gh = panel.ghost(fl.world(np.array([0.1, 0.03])) + fl.N, -fl.N)
    assert gh["ok"] and len(gh["lines"]) == 5 * panel.rn.value()
    # Esc: no mode, no preview
    from PySide6.QtGui import QKeyEvent
    QApplication.sendEvent(vp, QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)); _pump(app, 0.05)
    assert tool.mode is None and tool.ghost is None
    assert len(ui.part_of(g).get("holes", [])) == 0                 # nothing placed


def test_faces_with_holes_become_a_sheet_with_its_holes(win):
    app, w = win
    from PySide6.QtGui import QVector3D as V
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    m = vp.scene.mesh
    for f in list(m.faces):
        m.remove_face(f)
    hole = [V(0.1 + 0.02 * math.cos(a), 0.05 + 0.02 * math.sin(a), 0.0) for a in np.linspace(0, 2 * math.pi, 16, endpoint=False)]
    m.add_face([V(0, 0, 0), V(0.3, 0, 0), V(0.3, 0.2, 0), V(0.2, 0.2, 0), V(0.2, 0.1, 0), V(0, 0.1, 0)][::1], [hole[::-1]])
    m.add_face([V(0.3, 0, 0), V(0.3, 0, 0.05), V(0.3, 0.2, 0.05), V(0.3, 0.2, 0)])
    vp.scene.version += 1
    panel.sf_side.setCurrentIndex(panel.sf_side.findData("neutral"))    # the faces as the neutral fibre
    g = panel.convert_faces(); _pump(app, 0.05)
    part = ui.part_of(g)
    r = ui.MF.report(part)
    hole_area = abs(ui.FT.area2([(p.x(), p.y()) for p in hole]))
    assert r["area"] == pytest.approx(0.3 * 0.1 + 0.1 * 0.1 + 0.2 * 0.05 - hole_area, rel=1e-5)   # L-shaped face kept
    from sheetmetal import dxf
    assert len(dxf.flat_drawing(part)["hole"]) == 1


def test_tab_and_hinge_previews_then_click_and_shift_folds_all(win):
    app, w = win
    from PySide6.QtCore import QPointF
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    # tabs: preview first, nothing changes until the click
    pass
    vp.scene.groups.clear()
    ga = ui.new_group(ui.M.rectangle(0.3, 0.2, t=0.002, origin=(0.0063, 0, -0.0013)), "A")
    gb = ui.new_group(ui.M.new_plate((0.3073, 0, -0.0023), (0, 0, 1), (0, 1, 0),
                                     [(0, 0), (0.3, 0), (0.3, 0.2), (0, 0.2)], t=0.002), "B")
    vp.scene.groups += [ga, gb]; vp.scene.version += 1
    vp.scene.selection.add(ga); vp.scene.selection.add(gb)
    panel.arm("tabs")
    assert tool.mode == "tabs" and tool.ghost and len(tool.ghost["lines"]) == 4
    assert not ui.part_of(ga).get("tabs")
    vp.repaint(); _pump(app, 0.05)
    panel.tn_.setValue(3); _pump(app, 0.05)                          # the preview follows the fields
    assert len(tool.ghost["lines"]) == 6
    w._on_zoom_extents(); _pump(app, 0.1)
    _click_at(app, vp, (vp.width() / 2, vp.height() / 2))
    assert tool.mode is None and len(ui.part_of(ga)["tabs"]) == 3
    assert all(h.get("notch") for h in ui.part_of(gb)["holes"])
    # hinge between two plates edge to edge
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g1 = ui.new_group(ui.M.rectangle(0.2, 0.1, t=0.002), "P1")
    g2 = ui.new_group(ui.M.rectangle(0.2, 0.1, t=0.002, origin=(0, 0.101, 0)), "P2")
    vp.scene.groups += [g1, g2]; vp.scene.version += 1
    vp.scene.selection.add(g1); vp.scene.selection.add(g2)
    panel.arm("hinge")
    assert tool.mode == "hinge" and tool.ghost["lines"]
    vp.repaint(); _pump(app, 0.05)
    assert panel.pick(np.zeros(3), np.array([0, 0, -1.0])) is not None
    assert ui.part_of(g1).get("hinges") and ui.part_of(g2).get("hinges")
    # one undo takes the hinge off both
    vp.history.undo(); _pump(app, 0.05)
    assert not ui.part_of(g1).get("hinges") and not ui.part_of(g2).get("hinges")
    # Shift on a fold arrow: every free edge at once
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_plate(); _pump(app, 0.05)
    part = ui.part_of(g)
    h = [x for x in tool.handles(g) if x["kind"] == "fold" and x["pid"] == 0][0]
    p, L, _why = tool.apply(part, dict(h, all=True), 0.04)
    assert len(p["flanges"]) == 4 and all(f["length"] == pytest.approx(0.04) for f in p["flanges"])
    p1, _L, _w = tool.apply(part, h, 0.04)
    assert len(p1["flanges"]) == 1


def test_hem_jog_and_louvres_with_previews(win):
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_plate(); _pump(app, 0.05)
    b = ui.part_of(g)["base"]
    O = np.asarray(b["origin"]); u = np.asarray(b["u"]); v = np.asarray(b["v"])
    near_edge0 = O + 0.15 * u + 0.01 * v                    # by the edge v = 0
    down = np.array([0.0, 0.0, -1.0])
    panel.arm("hem")
    gh = panel.ghost(near_edge0 + [0, 0, 1], down)
    assert gh["ok"] and len(gh["lines"]) == 1 and len(ui.part_of(g)["flanges"]) == 0
    panel.pick(near_edge0 + [0, 0, 1], down)
    assert ui.M.flange_by_id(ui.part_of(g), ui.part_of(g)["flanges"][0]["id"]).get("kind") == "hem"
    near_edge2 = O + 0.15 * u + 0.19 * v
    panel.jog_off.set_metres(0.002)                          # too small: red, with the reason
    panel.arm("jog")
    gh = panel.ghost(near_edge2 + [0, 0, 1], down)
    assert not gh["ok"]
    panel.jog_off.set_metres(0.015)
    gh = panel.ghost(near_edge2 + [0, 0, 1], down)
    assert gh["ok"] and len(gh["lines"]) == 2
    panel.pick(near_edge2 + [0, 0, 1], down)
    assert len(ui.part_of(g)["flanges"]) == 3
    panel.fm_kind.setCurrentIndex(0); panel.fm_n.setValue(3); panel.fm_p.set_metres(0.06)
    panel.arm("form")
    gh = panel.ghost(O + 0.15 * u + 0.1 * v + [0, 0, 1], down)
    assert gh["ok"] and len(gh["lines"]) == 3
    panel.pick(O + 0.15 * u + 0.1 * v + [0, 0, 1], down)
    assert len(ui.part_of(g)["forms"]) == 3
    vp.scene.selection.clear(); vp.scene.selection.add(g)
    panel.refresh()
    assert "ouïes" in panel.info.text() or "louvres" in panel.info.text()


def test_shift_on_the_yellow_arrows(win):
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_plate(); _pump(app, 0.05)
    part = ui.part_of(g)
    pull = [x for x in tool.handles(g) if x["kind"] == "pull" and x["pid"] == 0][0]
    p, _v, _w = tool.apply(part, dict(pull, all=True), -0.01)          # push every side in
    poly = np.asarray(p["base"]["poly"]); size = poly.max(0) - poly.min(0)
    assert size == pytest.approx([0.28, 0.18])
    box = ui.M.fold_all(part, 0, 0, math.pi / 2, 0.06)
    tool.commit(g, box); _pump(app, 0.05)
    wall = [x for x in tool.handles(g) if x["kind"] == "pull" and x["pid"] != 0][0]
    p, L, _w = tool.apply(ui.part_of(g), dict(wall, all=True), 0.04)    # every wall 40 high
    assert all(f["length"] == pytest.approx(0.04) for f in p["flanges"])
    fold = [x for x in tool.handles(g) if x["kind"] == "fold" and x["pid"] != 0 and x["edge"] == 2][0]
    p, _L, _w = tool.apply(ui.part_of(g), dict(fold, all=True), 0.015)
    assert len(p["flanges"]) == 8 and ui.M.collisions(p) == []


def _mouse(app, vp, kind, pos, mods=None, button=None):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    t = {"press": QEvent.MouseButtonPress, "move": QEvent.MouseMove, "release": QEvent.MouseButtonRelease}[kind]
    b = Qt.LeftButton if kind != "move" else Qt.NoButton
    bs = Qt.LeftButton if kind in ("press", "move") else Qt.NoButton
    QApplication.sendEvent(vp, QMouseEvent(t, QPointF(*pos), vp.mapToGlobal(QPointF(*pos)), b, bs,
                                           mods if mods is not None else Qt.NoModifier))
    _pump(app, 0.02)


def test_ctrl_click_picks_edges_and_lips_cut_themselves(win):
    app, w = win
    from PySide6.QtCore import Qt
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_plate(); _pump(app, 0.05)
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    folds = [h for h in tool.handles(g) if h["kind"] == "fold" and h["sign"] > 0]
    assert len(folds) == 4
    # Ctrl + click three of the four blue arrows, then drag one of them
    for h in folds[:3]:
        a, b, _f = tool._screen(h)
        _mouse(app, vp, "press", b, Qt.ControlModifier); _mouse(app, vp, "release", b, Qt.ControlModifier)
    assert len(tool.picked) == 3
    vp.repaint(); _pump(app, 0.05)
    a, b, _f = tool._screen(folds[0])
    _mouse(app, vp, "press", b)
    d = b - a
    for k in range(1, 6):
        _mouse(app, vp, "move", b + d * (0.8 * k))
    _mouse(app, vp, "release", b + d * 4)
    part = ui.part_of(g)
    assert len(part["flanges"]) == 3
    assert len({round(f["length"], 9) for f in part["flanges"]}) == 1
    # every wall, then lips added one at a time, inward: no crossing at any step
    vp.history.undo(); _pump(app, 0.05)
    panel.lip_corner.setCurrentIndex(0)
    box = ui.M.fold_all(ui.part_of(g), 0, 0, math.pi / 2, 0.06)
    tool.commit(g, box)
    pans, _b = ui.M.panels(ui.part_of(g))
    cen = np.mean([pans[0].world(q) for q in pans[0].poly], axis=0)
    for f in list(ui.part_of(g)["flanges"])[:4]:
        cur = ui.part_of(g); pans, _b = ui.M.panels(cur)
        s = 1.0 if float(pans[f["id"]].N @ (cen - pans[f["id"]].O)) > 0 else -1.0
        p2, _fid = ui.M.add_flange_auto(cur, f["id"], 2, s * math.pi / 2, 0.025)
        tool.commit(g, p2)
        assert ui.M.collisions(ui.part_of(g)) == []
    assert all(f.get("taper") and max(f["taper"]) > 0 for f in ui.part_of(g)["flanges"][4:])
    vp.scene.selection.clear(); vp.scene.selection.add(g)
    panel.lip_corner.setCurrentIndex(1)                     # butt: applied at once
    assert all(max(f.get("taper", [0, 0])) == 0 for f in ui.part_of(g)["flanges"][4:])
    assert ui.M.collisions(ui.part_of(g)) == []
    panel.lip_corner.setCurrentIndex(0)


def test_toolbar_has_every_tool_and_opens_its_settings(win):
    app, w = win
    from PySide6.QtWidgets import QToolBar
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    bar = w.findChild(QToolBar, "sheetmetal_toolbar")
    assert bar is not None and bar.isVisible()
    acts = {a.text(): a for a in bar.actions() if a.text()}
    assert len(acts) == len([x for x in ui.TOOLBAR if x])
    vp.scene.groups.clear(); vp.scene.selection.clear()
    acts[ui.T("Base plate")].trigger(); _pump(app, 0.05)
    g = tool.group() or vp.scene.groups[-1]
    assert ui.is_sheet(g)
    hole = acts[ui.T("Holes and slots")]
    hole.trigger(); _pump(app, 0.05)
    assert tool.mode == "hole" and hole.isChecked()
    assert panel.sections["holes"].isChecked() and not panel.sections["edges"].isChecked()
    hole.trigger(); _pump(app, 0.05)                       # pressed again: stands down
    assert tool.mode is None and not hole.isChecked()
    acts[ui.T("Hem")].trigger(); _pump(app, 0.05)
    assert tool.mode == "hem" and panel.sections["edges"].isChecked() and not panel.sections["holes"].isChecked()
    assert not hole.isChecked() and acts[ui.T("Hem")].isChecked()
    tool.mode = None



def test_panel_check_box_shows_and_hides_the_toolbar(win):
    app, w = win
    from PySide6.QtWidgets import QToolBar
    sm = _ext(); panel = sm._STATE["panel"]
    bar = w.findChild(QToolBar, "sheetmetal_toolbar")
    cb = panel.cb_bar
    assert cb.isVisibleTo(panel) and cb.isChecked() == bar.isVisible()
    cb.setChecked(False); _pump(app, 0.05)
    assert not bar.isVisible()
    cb.setChecked(True); _pump(app, 0.05)
    assert bar.isVisible()
    bar.hide(); _pump(app, 0.05)                           # closed from the window: the box follows
    assert not cb.isChecked()
    bar.show(); _pump(app, 0.05)
    assert cb.isChecked()


def test_hinge_on_one_part_makes_its_leaf(win):
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_plate(); _pump(app, 0.05)
    p2, fid = ui.M.add_flange(ui.part_of(g), 0, 0, math.pi / 2, 0.06)
    tool.commit(g, p2)
    vp.scene.selection.clear(); vp.scene.selection.add(g)
    panel.arm("hinge")
    assert tool.mode == "hinge1"
    pans, _b = ui.M.panels(ui.part_of(g)); fl = pans[fid]
    near_top = fl.world(np.array([0.15, 0.055]))          # near the flange's far edge
    gh = panel.ghost(near_top + fl.N, -fl.N)
    assert gh and gh["ok"] and gh["lines"]
    n0 = len(vp.scene.groups)
    panel.pick(near_top + fl.N, -fl.N)
    assert len(vp.scene.groups) == n0 + 1
    leaf = vp.scene.groups[-1]
    assert ui.part_of(leaf).get("hinges") and ui.part_of(g)["hinges"][0]["panel"] == fid
    vp.history.undo(); _pump(app, 0.05)                    # one undo: leaf and hinge gone
    assert len(vp.scene.groups) == n0 and not ui.part_of(g).get("hinges")


def _key(app, vp, key, text=""):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication
    for t in (QEvent.ShortcutOverride, QEvent.KeyPress):
        QApplication.sendEvent(vp, QKeyEvent(t, key, Qt.NoModifier, text))
    _pump(app, 0.02)


def test_typed_placement_dimensions(win):
    app, w = win
    from PySide6.QtCore import Qt
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_plate(); _pump(app, 0.05)
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    b = ui.part_of(g)["base"]
    O = np.asarray(b["origin"]); u = np.asarray(b["u"]); v = np.asarray(b["v"])
    panel.hd.set_metres(0.01); panel.hn.setValue(1)
    panel.arm("hole")
    pos = tool.px([O + 0.21 * u + 0.13 * v])[0][0]
    _mouse(app, vp, "move", pos)
    assert tool.ghost and tool.ghost.get("dims") is not None
    unit = ui.doc_unit()
    typed = lambda m: f"{ui.to_number(m, unit):g}"                      # noqa: E731

    def type_text(s):
        for ch in s:
            _key(app, vp, Qt.Key_0 + int(ch) if ch.isdigit() else Qt.Key_Period, ch)
    # ← 40 mm, Enter; then ↓ 25 mm (the target moves on to the other axis), Enter
    type_text(typed(0.04)); assert tool.dims["frozen"] is not None
    _key(app, vp, Qt.Key_Return)
    _mouse(app, vp, "move", (pos[0] + 80, pos[1] + 40))                 # the preview stays put
    type_text(typed(0.025)); _key(app, vp, Qt.Key_Return)
    from PySide6.QtGui import QImage, QPainter
    img = QImage(vp.width() or 800, vp.height() or 600, QImage.Format_ARGB32); img.fill(0)
    painter = QPainter(img); tool.paint(vp, painter); painter.end()
    assert len(tool._dim_rects) == 4                                    # the label's dimensions are clickable
    k, x0, y0, x1, y1 = tool._dim_rects[3]
    _mouse(app, vp, "press", ((x0 + x1) / 2, (y0 + y1) / 2)); _mouse(app, vp, "release", ((x0 + x1) / 2, (y0 + y1) / 2))
    assert tool.dims["target"] == 3 and tool.mode == "hole"            # clicked ↑: typing it, nothing placed
    _key(app, vp, Qt.Key_Tab); _key(app, vp, Qt.Key_Tab); _key(app, vp, Qt.Key_Tab)  # back to ↓
    dims = tool.ghost["dims"]
    assert dims[0] == pytest.approx(0.04) and dims[2] == pytest.approx(0.025)
    _key(app, vp, Qt.Key_Return)                                        # Enter again: place
    hs = ui.part_of(g).get("holes", [])
    assert len(hs) == 1 and hs[0]["c"] == pytest.approx([0.04, 0.025])
    assert tool.mode is None
    # Tab picks the dimension from the right side
    panel.arm("hole"); _mouse(app, vp, "move", pos)
    _key(app, vp, Qt.Key_Tab); assert tool.dims["target"] == 1
    type_text(typed(0.05)); _key(app, vp, Qt.Key_Return); _key(app, vp, Qt.Key_Return)
    hs = ui.part_of(g)["holes"]
    assert len(hs) == 2 and hs[1]["c"][0] == pytest.approx(0.3 - 0.05)


def test_typed_dimension_row_ends(win):
    """With a row, a typed distance goes to the nearest hole's centre."""
    app, w = win
    from PySide6.QtCore import Qt
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_plate(); _pump(app, 0.05)
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    b = ui.part_of(g)["base"]; O = np.asarray(b["origin"]); u = np.asarray(b["u"]); v = np.asarray(b["v"])
    panel.hd.set_metres(0.01); panel.hn.setValue(3); panel.hp.set_metres(0.04)
    panel.arm("hole"); _mouse(app, vp, "move", tool.px([O + 0.15 * u + 0.1 * v])[0][0])
    for ch in f"{ui.to_number(0.03, ui.doc_unit()):g}":
        _key(app, vp, Qt.Key_0 + int(ch) if ch.isdigit() else Qt.Key_Period, ch)
    _key(app, vp, Qt.Key_Return); _key(app, vp, Qt.Key_Return)
    xs = sorted(h["c"][0] for h in ui.part_of(g)["holes"])
    assert len(xs) == 3 and xs[0] == pytest.approx(0.03)


def _type_len(app, vp, ui, metres):
    from PySide6.QtCore import Qt
    for ch in f"{ui.to_number(metres, ui.doc_unit()):g}":
        _key(app, vp, Qt.Key_0 + int(ch) if ch.isdigit() else Qt.Key_Period, ch)


def test_typed_dimensions_on_a_loft_and_along_a_bend(win):
    app, w = win
    from PySide6.QtCore import Qt
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_loft(); _pump(app, 0.05)
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    part = ui.part_of(g); fac = ui.LO.facets(part)
    k = max(range(len(fac)), key=lambda k: np.linalg.norm(np.cross(fac[k][0][1] - fac[k][0][0],
                                                                   fac[k][0][2] - fac[k][0][0])))
    T3 = fac[k][0]; c = T3.mean(0); nn = np.cross(T3[1] - T3[0], T3[2] - T3[0]); nn /= np.linalg.norm(nn)
    panel.hshape.setCurrentIndex(0); panel.hd.set_metres(0.01); panel.hn.setValue(1)
    panel.arm("hole")
    tool.last_ray = (c + nn * 2.0, -nn)
    tool.ghost = panel.ghost(*tool.last_ray)
    assert len(tool.ghost["dims"]) == 4
    _key(app, vp, Qt.Key_Tab); _key(app, vp, Qt.Key_Tab)                # ↓ from the bottom
    _type_len(app, vp, ui, 0.06); _key(app, vp, Qt.Key_Return)
    assert tool.ghost["dims"][2] == pytest.approx(0.06, abs=1e-5)
    _key(app, vp, Qt.Key_Return)
    h = ui.part_of(g)["holes"][0]
    tau, mu = ui.LO.sheet_coords(ui.part_of(g), h["p3"])
    assert ui.LO.sheet_dims(ui.part_of(g), tau, mu)[2] == pytest.approx(0.06, abs=1e-3)
    # gussets: ← from the start of the bend
    vp.scene.groups.clear(); vp.scene.selection.clear()
    pg = panel.create_plate(); _pump(app, 0.05)
    p2, fid = ui.M.add_flange(ui.part_of(pg), 0, 0, math.pi / 2, 0.06)
    tool.commit(pg, p2); _pump(app, 0.05)
    pans, _b = ui.M.panels(ui.part_of(pg)); fl = pans[fid]
    pnt = fl.world(np.array([0.1, 0.03]))
    panel.gn.setValue(1); panel.gleg.set_metres(0.0)
    panel.arm("gusset")
    tool.last_ray = (pnt + fl.N * 2.0, -fl.N)
    tool.ghost = panel.ghost(*tool.last_ray)
    assert len(tool.ghost["dims"]) == 2
    _type_len(app, vp, ui, 0.045); _key(app, vp, Qt.Key_Return); _key(app, vp, Qt.Key_Return)
    gs = [x for x in vp.scene.groups if ui.part_of(x).get("role") == "gusset"]
    A, B = ui.FT.bend_span(ui.part_of(pg), fid); e = (B - A) / np.linalg.norm(B - A)
    assert len(gs) == 1 and float((np.asarray(ui.part_of(gs[0])["base"]["origin"]) - A) @ e) == pytest.approx(0.045)


def test_typing_reaches_the_dimensions_from_the_panel_and_in_a_new_tab(win):
    """The keyboard is on the panel's button after arming; typing still goes to the
    dimensions once the pointer is over the view. A project opened later in a tab too."""
    app, w = win
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool

    def real_key(key, text=""):
        target = QApplication.focusWidget() or w
        for t in (QEvent.ShortcutOverride, QEvent.KeyPress):
            QApplication.sendEvent(target, QKeyEvent(t, key, Qt.NoModifier, text))
        _pump(app, 0.02)

    for new_tab in (False, True):
        if new_tab:
            w._new_document(); _pump(app, 0.3)
            panel._filter.hook(panel.app)
        vp = w.viewport
        vp.scene.groups.clear(); vp.scene.selection.clear()
        g = panel.create_plate(); _pump(app, 0.05)
        w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
        b = ui.part_of(g)["base"]; O = np.asarray(b["origin"]); u = np.asarray(b["u"]); v = np.asarray(b["v"])
        panel.hd.set_metres(0.01); panel.hn.setValue(1)
        panel.hd.setFocus(); _pump(app, 0.05)                           # the keyboard on a field of the panel
        panel.arm("hole")
        _mouse(app, vp, "move", tool.px([O + 0.2 * u + 0.1 * v])[0][0])
        assert QApplication.focusWidget() is vp
        for ch in f"{ui.to_number(0.035, ui.doc_unit()):g}":
            real_key(Qt.Key_0 + int(ch) if ch.isdigit() else Qt.Key_Period, ch)
        real_key(Qt.Key_Return); real_key(Qt.Key_Return)
        hs = ui.part_of(g).get("holes", [])
        assert len(hs) == 1 and hs[0]["c"][0] == pytest.approx(0.035), new_tab


def test_typing_reaches_the_dimensions_when_the_keyboard_is_elsewhere(win):
    """A floating toolbar or a panel field keeps the keyboard: with the pointer over the
    view, digits still go to the dimensions; once it leaves, the field gets them again."""
    app, w = win
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_plate(); _pump(app, 0.05)
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    b = ui.part_of(g)["base"]; O = np.asarray(b["origin"]); u = np.asarray(b["u"]); v = np.asarray(b["v"])
    panel.hd.set_metres(0.01); panel.hn.setValue(1)
    panel.arm("hole")
    _mouse(app, vp, "move", tool.px([O + 0.2 * u + 0.1 * v])[0][0])
    field = panel.hp
    field.setFocus(); _pump(app, 0.05)                                  # keyboard kept elsewhere

    def key(target, k, text=""):
        for t in (QEvent.ShortcutOverride, QEvent.KeyPress):
            QApplication.sendEvent(target, QKeyEvent(t, k, Qt.NoModifier, text))
        _pump(app, 0.02)
    before = field.text()
    for ch in f"{ui.to_number(0.03, ui.doc_unit()):g}":
        key(field, Qt.Key_0 + int(ch) if ch.isdigit() else Qt.Key_Period, ch)
    assert field.text() == before and tool.dims["buf"]
    key(field, Qt.Key_Return); key(field, Qt.Key_Return)
    hs = ui.part_of(g).get("holes", [])
    assert len(hs) == 1 and hs[0]["c"][0] == pytest.approx(0.03)
    # pointer gone from the view: the field takes its digits
    QApplication.sendEvent(vp, QEvent(QEvent.Leave))
    assert tool.in_view is False


def test_cut_tools_corner_notch_lance_with_typed_values(win):
    app, w = win
    from PySide6.QtCore import Qt
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_plate(); _pump(app, 0.05)
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    part = ui.part_of(g); pans, _b = ui.M.panels(part); base = pans[0]
    P = [np.asarray(q, float) for q in base.poly]
    ray = lambda uv: (base.world(np.asarray(uv, float)) + base.N * 2.0, -base.N)      # noqa: E731

    def aim(uv):
        tool.last_ray = ray(uv); tool.ghost = panel.ghost(*tool.last_ray)

    # corner: chamfer, A typed 25, B from the field (10)
    panel.cn_kind.setCurrentIndex(0); panel.cn_b.set_metres(0.01)
    panel.arm("corner"); aim(P[2] * 0.97 + P[0] * 0.03)
    assert tool.ghost["dim_labels"] == ("A", "B")
    _type_len(app, vp, ui, 0.025); _key(app, vp, Qt.Key_Return)
    assert tool.ghost["dims"][0] == pytest.approx(0.025)
    _key(app, vp, Qt.Key_Return)
    cs = ui.part_of(g)["corners"]
    assert len(cs) == 1 and cs[0]["v"] == 2 and cs[0]["a"] == pytest.approx(0.025) and cs[0]["b"] == pytest.approx(0.01)
    # notch on the first edge, 60 from its start
    panel.arm("notch"); aim((P[0] + P[1]) / 2 + np.array([0.0, 0.005]))
    assert len(tool.ghost["dims"]) == 2
    _type_len(app, vp, ui, 0.06); _key(app, vp, Qt.Key_Return); _key(app, vp, Qt.Key_Return)
    nts = ui.part_of(g)["notches"]
    assert len(nts) == 1 and nts[0]["edge"] == 0 and nts[0]["s"] == pytest.approx(0.06)
    # lanced tab: ← typed 80 to its bend line's middle
    panel.ln_w.set_metres(0.03); panel.ln_l.set_metres(0.04); panel.ln_rt.set_metres(0.015)
    panel.ln_hole.set_metres(0.01)
    c0 = sum(P) / len(P)
    panel.arm("lance"); aim(c0 - np.array([0.0, 0.04]))
    assert tool.ghost["ok"], tool.ghost["text"]
    _type_len(app, vp, ui, 0.08); _key(app, vp, Qt.Key_Return); _key(app, vp, Qt.Key_Return)
    p2 = ui.part_of(g)
    ln = [f for f in p2["flanges"] if f.get("line")]
    assert len(ln) == 1
    mid = (np.asarray(ln[0]["line"][0]) + np.asarray(ln[0]["line"][1])) / 2
    assert mid[0] - min(q[0] for q in P) == pytest.approx(0.08)
    assert any(int(h["panel"]) == ln[0]["id"] for h in p2.get("holes", []))
    assert ui.M.checks(p2) == []


def test_symmetry_cut_weld_and_thickness_side_in_the_window(win):
    app, w = win
    from PySide6.QtCore import Qt
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    a, b, W = 0.1, 0.06, 0.2
    polys = [[(-W / 2, 0, 0), (W / 2, 0, 0), (W / 2, a, 0), (-W / 2, a, 0)][::-1],
             [(-W / 2, 0, 0), (-W / 2, 0, b), (W / 2, 0, b), (W / 2, 0, 0)][::-1],
             [(-W / 2, a, 0), (W / 2, a, 0), (W / 2, a, b), (-W / 2, a, b)][::-1]]
    part = ui.MF.new_surface(polys, t=0.002); part["side"] = "mid"
    g = ui.new_group(part, "U"); vp.scene.groups.append(g); vp.scene.version += 1
    vp.scene.selection.add(g); panel.refresh(); _pump(app, 0.05)
    # thickness side from the panel, then the arrow flipped
    panel.sf_side.setCurrentIndex(panel.sf_side.findData("pos")); _pump(app, 0.05)
    assert ui.part_of(g)["side"] == "pos"
    t0 = ui.part_of(g)["tris"][0]
    panel._surface_flip(); assert ui.part_of(g)["tris"][0] == t0[::-1]
    side, arrows = tool._side_arrows(ui.part_of(g))
    assert side == "pos" and len(arrows) == 3
    # live symmetry across X, typed 100 from the left end: the plane at x = 0
    panel.sy_axis.setCurrentIndex(0); panel.sy_other.setChecked(False)
    panel.arm("mirror")
    pnt = np.array([0.06, 0.05, 0.0])
    tool.last_ray = (pnt + np.array([0, 0, 2.0]), np.array([0, 0, -1.0]))
    tool.ghost = panel.ghost(*tool.last_ray)
    assert tool.ghost["ok"] and len(tool.ghost["dims"]) == 2, tool.ghost["text"]
    _type_len(app, vp, ui, 0.1); _key(app, vp, Qt.Key_Return); _key(app, vp, Qt.Key_Return)
    pm = ui.part_of(g)
    assert pm.get("mirror") and pm["mirror"]["o"][0] == pytest.approx(0.0)
    assert ui.MF.report(pm)["pieces"] == 1
    panel.bake_mirror(); assert "mirror" not in ui.part_of(g)
    # cut at 50 from the left end: two groups, then welded back into one
    vp.scene.selection.clear(); vp.scene.selection.add(g)
    panel.arm("cut")
    tool.last_ray = (pnt + np.array([0, 0, 2.0]), np.array([0, 0, -1.0]))
    tool.ghost = panel.ghost(*tool.last_ray)
    _type_len(app, vp, ui, 0.05); _key(app, vp, Qt.Key_Return); _key(app, vp, Qt.Key_Return)
    sheets = [x for x in vp.scene.groups if ui.is_sheet(x)]
    assert len(sheets) == 2
    xs = sorted(max(q[0] for q in ui.part_of(x)["points"]) for x in sheets)
    assert xs[0] == pytest.approx(-0.05)
    vp.scene.selection.clear()
    for x in sheets:
        vp.scene.selection.add(x)
    panel.weld_selected(); _pump(app, 0.05)
    sheets = [x for x in vp.scene.groups if ui.is_sheet(x)]
    assert len(sheets) == 1 and ui.MF.report(ui.part_of(sheets[0]))["pieces"] == 1
    vp.history.undo(); _pump(app, 0.05)
    assert len([x for x in vp.scene.groups if ui.is_sheet(x)]) == 2
    panel.sf_side.setCurrentIndex(panel.sf_side.findData("mid"))


def test_plane_by_a_face_and_by_three_points(win):
    app, w = win
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QVector3D as V
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    a, b, W = 0.1, 0.06, 0.2
    polys = [[(-W / 2, 0, 0), (W / 2, 0, 0), (W / 2, a, 0), (-W / 2, a, 0)][::-1],
             [(-W / 2, 0, 0), (-W / 2, 0, b), (W / 2, 0, b), (W / 2, 0, 0)][::-1],
             [(-W / 2, a, 0), (W / 2, a, 0), (W / 2, a, b), (-W / 2, a, b)][::-1]]
    part = ui.MF.new_surface(polys, t=0.002); part["side"] = "mid"
    g = ui.new_group(part, "U"); vp.scene.groups.append(g)
    # a reference face standing aside, tilted: the plane through x = 0.03 + z/10
    ref = [V(0.03, 0.2, 0.0), V(0.03, 0.4, 0.0), V(0.04, 0.4, 0.1), V(0.04, 0.2, 0.1)]
    vp.scene.mesh.add_face(ref)
    vp.scene.version += 1; _pump(app, 0.05)
    nrm = np.array([1.0, 0.0, -0.1]); nrm /= np.linalg.norm(nrm)

    def shoot_at(q, d=(0.0, 0.0, -1.0)):
        q = np.asarray(q, float); d = np.asarray(d, float)
        tool.last_ray = (q - d * 2.0, d)
        tool.ghost = panel.ghost(*tool.last_ray)
        return tool.last_ray
    for how in ("face", "3pt"):
        vp.scene.selection.clear(); vp.scene.selection.add(g)
        panel.sy_axis.setCurrentIndex(panel.sy_axis.findData(how))
        panel.arm("cut")
        if how == "face":
            ray = shoot_at((0.035, 0.3, 0.05), (-1.0, 0.0, 0.0))
            fs = panel._scene_faces()
            assert tool.ghost["text"], (len(fs), panel._ray_faces(*ray), [f[1] for f in fs])
            panel.pick(*ray)
        else:
            for q, inward in (((0.03, 0.2, 0.0), (0.0, 0.001, 0.001)), ((0.03, 0.4, 0.0), (0.0, -0.001, 0.001)),
                              ((0.04, 0.4, 0.1), (0.0, -0.001, -0.001))):
                ray = shoot_at(np.asarray(q) + inward, (-1.0, 0.0, 0.0))
                panel.pick(*ray)                             # held on the face's corner
        assert panel._plane_ref is not None and tool.mode == "cut", (tool.ghost, len(panel._scene_faces()))
        assert abs(float(np.asarray(panel._plane_ref["n"]) @ nrm)) == pytest.approx(1.0, abs=1e-9)
        ray = shoot_at((0.06, 0.05, 0.0))
        assert tool.ghost["ok"], tool.ghost["text"]
        panel.pick(*ray)
        sheets = [x for x in vp.scene.groups if ui.is_sheet(x)]
        assert len(sheets) == 2, how
        # the cut lies on the face's plane
        pa = ui.part_of(sheets[0]); P = np.asarray(pa["points"], float)
        on = np.abs((P - [0.03, 0.2, 0.0]) @ nrm) < 1e-9
        assert on.sum() >= 4
        vp.history.undo(); _pump(app, 0.05)
    panel.sy_axis.setCurrentIndex(0)


def test_three_points_on_loose_edges_without_faces(win):
    """The plane's points held on the ends of loose edges (no face), and on an edge."""
    app, w = win
    from PySide6.QtGui import QVector3D as V
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    a, b, W = 0.1, 0.06, 0.2
    polys = [[(-W / 2, 0, 0), (W / 2, 0, 0), (W / 2, a, 0), (-W / 2, a, 0)][::-1],
             [(-W / 2, 0, 0), (-W / 2, 0, b), (W / 2, 0, b), (W / 2, 0, 0)][::-1],
             [(-W / 2, a, 0), (W / 2, a, 0), (W / 2, a, b), (-W / 2, a, b)][::-1]]
    g = ui.new_group(ui.MF.new_surface(polys, t=0.002), "U"); vp.scene.groups.append(g)
    # two loose edges, no face: a construction line and a post, in the plane x = 0.02 + z/5
    p1, p2, p3 = np.array([0.02, -0.3, 0.0]), np.array([0.02, -0.1, 0.0]), np.array([0.04, -0.1, 0.1])
    vp.scene.mesh.add_edge(V(*p1), V(*p2)); vp.scene.mesh.add_edge(V(*p2), V(*p3))
    vp.scene.version += 1
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    vp.scene.selection.add(g)
    panel.sy_axis.setCurrentIndex(panel.sy_axis.findData("3pt")); panel.arm("cut")

    def ray_at(q, dx=3.0):
        x, y = tool.px([q])[0][0]
        O, D = panel.app.pixel_to_ray(x + dx, y)
        return np.asarray(O, float), np.asarray(D, float)
    plan = panel._plan_plane_ref(*ray_at(p1))
    assert np.allclose(plan["point"], p1) and plan["text"].endswith(ui.T("on a vertex"))
    panel.pick(*ray_at(p1))
    mid = (p1 + p2) / 2                                   # on the edge, away from its ends
    plan = panel._plan_plane_ref(*ray_at(mid, 0.0))
    assert plan["text"].endswith(ui.T("on an edge"))
    assert np.linalg.norm(np.cross(plan["point"] - p1, p2 - p1)) < 1e-6
    panel.pick(*ray_at(p2)); panel.pick(*ray_at(p3))
    assert panel._plane_ref is not None
    n = np.cross(p2 - p1, p3 - p1); n /= np.linalg.norm(n)
    assert abs(float(np.asarray(panel._plane_ref["n"]) @ n)) == pytest.approx(1.0, abs=1e-9)
    panel.sy_axis.setCurrentIndex(0); tool.mode = None


def test_selection_plane_shown_and_applied_and_host_tools_keep_their_clicks(win):
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    a, b, W = 0.1, 0.06, 0.2
    polys = [[(0.05, 0, 0), (0.05 + W, 0, 0), (0.05 + W, a, 0), (0.05, a, 0)][::-1],
             [(0.05, 0, 0), (0.05, 0, b), (0.05 + W, 0, b), (0.05 + W, 0, 0)][::-1],
             [(0.05, a, 0), (0.05 + W, a, 0), (0.05 + W, a, b), (0.05, a, b)][::-1]]
    g = ui.new_group(ui.MF.new_surface(polys, t=0.002), "U"); vp.scene.groups.append(g)
    vp.scene.version += 1; vp.scene.selection.add(g); panel.refresh()
    panel.focus_section("symmetry"); panel.sy_axis.setCurrentIndex(0); _pump(app, 0.05)
    pl, _P = panel.auto_plane()
    assert pl["o"][0] == pytest.approx(0.15)                   # the middle of the selection, across X
    assert panel.mirror_selection() == 1
    m = ui.part_of(g)["mirror"]
    assert m["o"][0] == pytest.approx(0.15) and ui.MF.report(ui.part_of(g))["pieces"] == 1
    from PySide6.QtGui import QImage, QPainter
    img = QImage(800, 600, QImage.Format_ARGB32); img.fill(0)
    painter = QPainter(img); tool._paint_planes(painter); painter.end()   # draws, no error
    # with the host's Move tool, the sheet's handles step aside
    vp.scene.groups.clear(); vp.scene.selection.clear()
    pg = panel.create_plate(); _pump(app, 0.05)
    vp.scene.selection.add(pg)
    assert tool.handles()
    w._activate_tool("move"); _pump(app, 0.05)
    assert not tool.host_free() and tool.handles() == []
    w._activate_tool("select"); _pump(app, 0.05)
    assert tool.host_free() and tool.handles()


def test_flat_skins_are_one_face_each_for_a_clean_step(win):
    """The skins cut by holes come out as one face with its holes, not a fan of triangles:
    no stray edges once exported (STEP), and the solid stays closed."""
    import os, sys
    sys.path.insert(0, os.path.dirname(__file__))
    from bracket_box import bracket
    sm = _ext(); ui = sm.ui
    V, F = ui.M.solid(bracket(1.0))
    m = ui.mesh_of(V, F)
    assert len(m.faces) < len(F) / 2
    assert sum(1 for f in m.faces if f.holes) >= 10
    assert all(len(e.faces) == 2 for e in m.edges)


def test_symmetry_and_cut_on_a_folded_sheet(win):
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    pg = panel.create_plate(); _pump(app, 0.05)
    p2, _fid = ui.M.add_flange(ui.part_of(pg), 0, 0, math.pi / 2, 0.05)
    tool.commit(pg, p2); vp.scene.selection.clear(); vp.scene.selection.add(pg)
    pts, _l, _b = ui.M.flat_pieces(ui.part_of(pg))
    want = sorted([float(np.ptp(pts[:, 0])), float(np.ptp(pts[:, 1]))])
    panel.sy_axis.setCurrentIndex(0)
    assert panel.auto_plane() is not None
    assert panel.cut_selection() == 1
    sheets = [x for x in vp.scene.groups if ui.is_sheet(x)]
    assert len(sheets) == 2 and all(ui.part_of(x)["kind"] == "surface" for x in sheets)
    vp.scene.selection.clear()
    for x in sheets:
        vp.scene.selection.add(x)
    panel.weld_selected()
    sheets = [x for x in vp.scene.groups if ui.is_sheet(x)]
    assert len(sheets) == 1
    assert sorted(ui.MF.report(ui.part_of(sheets[0]))["size"]) == pytest.approx(want, abs=1e-9)
    vp.scene.selection.clear(); vp.scene.selection.add(sheets[0])
    assert panel.back_to_folded() == 1
    assert ui.part_of(sheets[0])["kind"] == "folded"


def test_live_symmetry_on_a_folded_sheet_keeps_its_handles(win):
    """A folded sheet with a live plane stays folded: its handles still pull and fold the
    half, and the mirror image follows."""
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    pg = panel.create_plate(); _pump(app, 0.05)
    p2, _fid = ui.M.add_flange(ui.part_of(pg), 0, 0, math.pi / 2, 0.05)
    tool.commit(pg, p2); vp.scene.selection.clear(); vp.scene.selection.add(pg)
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    panel.sy_axis.setCurrentIndex(0)
    assert panel.mirror_selection() == 1
    part = ui.part_of(pg)
    assert part["kind"] == "folded" and part.get("mirror")
    hs = tool.handles()
    assert hs, "the handles stay"
    pl = part["mirror"]
    assert all(float(ui.SY.signed(np.asarray(h["o"], float), pl)) > -1e-6 for h in hs)
    r0 = panel.report_of(part)
    # pull the flange's free edge 20 mm longer: the welded flat grows on both halves
    pull = [h for h in hs if h["kind"] == "pull" and h["pid"] != 0]
    assert pull
    h = pull[0]
    _drag(app, tool, vp, h, np.asarray(h["o"], float) + np.asarray(h["dir"], float) * 0.02)
    part2 = ui.part_of(pg)
    assert part2.get("mirror") and part2["kind"] == "folded"
    r1 = panel.report_of(part2)
    dl = part2["flanges"][0]["length"] - part["flanges"][0]["length"]
    assert abs(dl) > 1e-3, (part["flanges"], part2["flanges"])
    assert sorted(r1["size"])[0] - sorted(r0["size"])[0] == pytest.approx(dl, abs=1e-6), (r0["size"], r1["size"], dl)
    V, F = ui.solid_of(part2)
    assert len(F) > 0
    from sheetmetal import dxf
    assert "BEND" in dxf.dxf_text(part2)
    assert panel.remove_mirror() == 1 and not ui.part_of(pg).get("mirror")


def test_live_symmetry_mirrors_gussets_and_formed_features(win):
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    pg = panel.create_plate(); _pump(app, 0.05)
    p2, fid = ui.M.add_flange(ui.part_of(pg), 0, 0, math.pi / 2, 0.05)
    tool.commit(pg, p2); vp.scene.selection.clear(); vp.scene.selection.add(pg)
    panel.sy_axis.setCurrentIndex(0); panel.sy_other.setChecked(False)
    assert panel.mirror_selection() == 1
    pl = ui.part_of(pg)["mirror"]
    # gussets on the kept half: they take the plane, and show their mirror images
    panel.gn.setValue(1); panel.gleg.set_metres(0.0)
    A, B = ui.FT.bend_span(ui.part_of(pg), fid)
    span = float(np.linalg.norm(B - A))
    kept = [z for z in (0.2 * span, 0.8 * span)
            if float(ui.SY.signed(A + (B - A) / span * z, pl)) > 0][0]
    gs = panel.add_gussets(pg, ui.part_of(pg), fid, at=[kept])
    assert gs and all(ui.part_of(x).get("mirror") == pl for x in gs)
    V, F = ui.solid_of(ui.part_of(gs[0]))
    V = np.asarray(V)
    s = ui.SY.signed(V, pl)
    assert s.min() < -1e-3 and s.max() > 1e-3                    # the gusset and its mirror image
    # the plane removed: the gussets lose it with the sheet
    assert panel.remove_mirror() == 1
    assert not ui.part_of(gs[0]).get("mirror")
    # louvres on the half: shown twice and laid out twice in the DXF
    vp.scene.selection.clear(); vp.scene.selection.add(pg)
    panel.mirror_selection()
    part = ui.part_of(pg)
    q = dict(part); q["forms"] = [{"panel": 0, "c": [0.05 if float(ui.SY.signed(ui.M.panels(part)[0][0].world(np.array([0.05, 0.1])), pl)) > 0 else 0.25, 0.1],
                                   "kind": "emboss_round", "w": 0.02, "l": 0.02, "h": 0.003, "a": 0.0, "side": 1.0}]
    from sheetmetal import dxf
    d = dxf.flat_drawing(q)
    assert len(d["form"]) == 2
    RV, RF = ui.CV.feature_solids(q)
    assert len(RF) > 0 and ui.SY.signed(RV, pl).min() < 0 < ui.SY.signed(RV, pl).max()


def test_making_a_folded_symmetry_final_keeps_handles_and_gussets(win):
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    pg = panel.create_plate(); _pump(app, 0.05)
    p2, fid = ui.M.add_flange(ui.part_of(pg), 0, 0, math.pi / 2, 0.05)
    tool.commit(pg, p2); vp.scene.selection.clear(); vp.scene.selection.add(pg)
    panel.sy_axis.setCurrentIndex(0); panel.sy_other.setChecked(False)
    panel.mirror_selection()
    pl = ui.part_of(pg)["mirror"]
    A, B = ui.FT.bend_span(ui.part_of(pg), fid); e = (B - A) / np.linalg.norm(B - A)
    z = [z for z in (0.05, 0.25) if float(ui.SY.signed(A + e * z, pl)) > 0][0]
    panel.gn.setValue(1); panel.gleg.set_metres(0.0)
    panel.add_gussets(pg, ui.part_of(pg), fid, at=[z])
    vp.scene.selection.clear(); vp.scene.selection.add(pg)
    assert panel.bake_mirror() >= 1
    part = ui.part_of(pg)
    assert part["kind"] == "folded" and not part.get("mirror")
    vp.scene.selection.clear(); vp.scene.selection.add(pg)
    assert tool.handles()
    gus = [x for x in vp.scene.groups if ui.is_sheet(x) and ui.part_of(x).get("role") == "gusset"]
    assert len(gus) == 2 and not any(ui.part_of(x).get("mirror") for x in gus)
    o = [np.asarray(ui.part_of(x)["base"]["origin"], float) for x in gus]
    assert float(ui.SY.signed(o[0], pl)) == pytest.approx(-float(ui.SY.signed(o[1], pl)), abs=1e-9)


def test_picked_fold_arrows_keep_their_own_side(win):
    """Ctrl + click the outer arrow of one edge and the inner arrow of another: dragging
    folds each to the side picked; the other arrow of a picked edge switches it."""
    app, w = win
    from PySide6.QtCore import Qt
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    g = panel.create_plate(); _pump(app, 0.05)
    w._on_standard_view("iso"); w._on_zoom_extents(); _pump(app, 0.2)
    hs = [h for h in tool.handles(g) if h["kind"] == "fold"]
    up0 = [h for h in hs if h["edge"] == 0 and h["sign"] > 0][0]
    dn0 = [h for h in hs if h["edge"] == 0 and h["sign"] < 0][0]
    dn2 = [h for h in hs if h["edge"] == 2 and h["sign"] < 0][0]

    def ctrl(h):
        _a, b, _f = tool._screen(h)
        _mouse(app, vp, "press", b, Qt.ControlModifier); _mouse(app, vp, "release", b, Qt.ControlModifier)
    ctrl(dn0); ctrl(dn2); ctrl(up0)                          # edge 0 switched to up
    assert sorted((x["edge"], x["sign"] > 0) for x in tool.picked) == [(0, True), (2, False)]
    vp.repaint(); _pump(app, 0.05)
    a, b, _f = tool._screen(up0)
    _mouse(app, vp, "press", b)
    d = b - a
    for k in range(1, 6):
        _mouse(app, vp, "move", b + d * (0.8 * k))
    _mouse(app, vp, "release", b + d * 4)
    part = ui.part_of(g)
    assert len(part["flanges"]) == 2
    by = {f["edge"]: f["angle"] for f in part["flanges"]}
    assert by[0] > 0 and by[2] < 0


def test_one_symmetry_button_starts_and_ends(win):
    """Selected sheet: one click puts the plane at its middle; the same button again ends
    it with both halves kept, still a folded sheet with handles; only useful buttons show."""
    app, w = win
    sm = _ext(); ui = sm.ui; panel = sm._STATE["panel"]; tool = panel.tool; vp = w.viewport
    vp.scene.groups.clear(); vp.scene.selection.clear()
    pg = panel.create_plate(); _pump(app, 0.05)
    vp.scene.selection.clear(); vp.scene.selection.add(pg)
    panel.sy_axis.setCurrentIndex(0); panel.sy_other.setChecked(False)
    panel.refresh()
    assert panel.btn_bake.isHidden() and panel.btn_weld.isHidden()
    assert panel.symmetry_button() == 1 and tool.mode is None
    assert ui.part_of(pg).get("mirror")
    panel.refresh()
    assert not panel.btn_bake.isHidden() and panel.btn_mirror.text() == ui.T("End the symmetry")
    assert panel.symmetry_button() >= 1
    part = ui.part_of(pg)
    assert part["kind"] == "folded" and not part.get("mirror")
    vp.scene.selection.clear(); vp.scene.selection.add(pg)
    assert tool.handles()
    panel.refresh()
    assert panel.btn_mirror.text() == ui.T("Symmetry")
    vp.scene.selection.clear(); panel.refresh()
    panel.symmetry_button()
    assert tool.mode == "mirror"                             # nothing selected: click the sheet
    panel.symmetry_button()
    tool.mode = None
