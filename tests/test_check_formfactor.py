import importlib.util
import json
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SCRIPT = os.path.join(REPO, "native", "ci", "check_formfactor.py")


def load_module():
    spec = importlib.util.spec_from_file_location("check_formfactor", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_tree(root, files):
    """files: {relpath: content} under root/apps or root/shell."""
    for rel, content in files.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(content)


def run_check(mod, root, baseline):
    mod.NATIVE = root
    mod.BASELINE = os.path.join(root, "baseline.json")
    with open(mod.BASELINE, "w", encoding="utf-8") as fh:
        json.dump(baseline, fh, indent=1, sort_keys=True)
        fh.write("\n")
    return mod.main()


NEW_QML = """
import QtQuick
Item {
    width: 600
    readonly property bool phone: width < 640
    readonly property bool compact: Screen.width < 640
}
"""

FORMFACTOR_QML = """
import QtQuick
import Taos.Shell
Item {
    readonly property bool phone: FormFactor.surface === "phone"
    readonly property bool compact: FormFactor.sizeClass === "compact"
}
"""


def test_scan_catches_screen_width_and_own_size(tmp_path):
    mod = load_module()
    root = os.path.join(tmp_path, "native")
    write_tree(root, {
        "apps/foo/qml/New.qml": NEW_QML,
    })
    mod.NATIVE = root
    mod.BASELINE = os.path.join(root, "baseline.json")
    found = mod.scan()
    rel = os.path.relpath(os.path.join(root, "apps/foo/qml/New.qml"), root)
    assert rel in found
    assert any("Screen.width" in t for _, t in found[rel])


def test_new_file_fails(tmp_path, capsys):
    mod = load_module()
    root = os.path.join(tmp_path, "native")
    write_tree(root, {
        "apps/foo/qml/New.qml": NEW_QML,
    })
    # new file: not in baseline -> any hit fails
    rc = run_check(mod, root, {})
    assert rc == 1
    out = capsys.readouterr().out
    assert "FAIL" in out


def test_formfactor_reader_passes(tmp_path):
    mod = load_module()
    root = os.path.join(tmp_path, "native")
    write_tree(root, {
        "apps/foo/qml/Clean.qml": FORMFACTOR_QML,
    })
    rc = run_check(mod, root, {})
    assert rc == 0


def test_baselined_migrate_path_warns_only(tmp_path, capsys):
    mod = load_module()
    root = os.path.join(tmp_path, "native")
    write_tree(root, {
        "shell/launcher/qml/Launcher.qml": NEW_QML,
    })
    baseline = {
        "shell/launcher/qml/Launcher.qml": {"hits": 0, "note": "migrate"},
    }
    rc = run_check(mod, root, baseline)
    assert rc == 0
    out = capsys.readouterr().out
    assert "warn:" in out
    assert "migrate" in out


def test_existing_file_at_baseline_passes(tmp_path):
    mod = load_module()
    root = os.path.join(tmp_path, "native")
    write_tree(root, {
        "apps/store/qml/Main.qml": NEW_QML,
    })
    baseline = {
        "apps/store/qml/Main.qml": {"hits": 3, "note": ""},
    }
    rc = run_check(mod, root, baseline)
    assert rc == 0


def test_existing_file_over_baseline_fails(tmp_path):
    mod = load_module()
    root = os.path.join(tmp_path, "native")
    write_tree(root, {
        "apps/store/qml/Main.qml": NEW_QML + NEW_QML,
    })
    baseline = {
        "apps/store/qml/Main.qml": {"hits": 3, "note": ""},
    }
    rc = run_check(mod, root, baseline)
    assert rc == 1
