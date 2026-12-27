import glob
import re
import string

from sheetmetal import lang


def _keys():
    import ast
    out = set()
    for f in glob.glob("sheetmetal/*.py"):
        tree = ast.parse(open(f, encoding="utf-8").read())
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "T" and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                out.add(node.args[0].value)
    from sheetmetal import ui
    out.update(ui.MATERIAL_NAMES.values()); out.update(ui.SHAPE_NAMES.values())
    out.update(item[1] for item in ui.TOOLBAR if item)
    return out


def _fields(text):
    return sorted(f for _, f, _, _ in string.Formatter().parse(text) if f)


def test_every_text_in_three_languages():
    for key in _keys():
        for table in (lang.FR, lang.ES):
            assert key in table, key
            assert _fields(table[key]) == _fields(key), key


def test_tables_have_no_stale_keys():
    keys = _keys()
    assert set(lang.FR) == set(lang.ES)
    assert set(lang.FR) <= keys | set()


def test_language_switch():
    lang.set_language("es")
    assert lang.T("Unfold") == "Desplegar"
    lang.set_language("fr")
    assert lang.T("Shortest flange: {v}", v="8 mm") == "Bord mini : 8 mm"
    lang.set_language(None)
