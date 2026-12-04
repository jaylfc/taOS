import importlib.util
import os
import sys
import tempfile

import pytest
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SCRIPT = os.path.join(REPO, "native", "ci", "compare_desktop_goldens.py")


def load_module():
    spec = importlib.util.spec_from_file_location("compare_desktop_goldens", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_png(path, color, size=(20, 20)):
    Image.new("RGB", size, color).save(path)


def test_identical_desktop_goldens_pass(tmp_path):
    mod = load_module()
    gen = os.path.join(tmp_path, "gen"); base = os.path.join(tmp_path, "base")
    os.makedirs(gen); os.makedirs(base)
    make_png(os.path.join(gen, "launcher.png"), (10, 20, 30))
    make_png(os.path.join(base, "launcher.png"), (10, 20, 30))
    assert mod.compare(gen, base)[0] is True


def test_different_desktop_goldens_fail(tmp_path):
    mod = load_module()
    gen = os.path.join(tmp_path, "gen"); base = os.path.join(tmp_path, "base")
    os.makedirs(gen); os.makedirs(base)
    make_png(os.path.join(gen, "launcher.png"), (10, 20, 30))
    make_png(os.path.join(base, "launcher.png"), (40, 50, 60))
    ok, problems = mod.compare(gen, base)
    assert ok is False
    assert any("launcher.png" in p for p in problems)


def test_missing_desktop_golden_fail(tmp_path):
    mod = load_module()
    gen = os.path.join(tmp_path, "gen"); base = os.path.join(tmp_path, "base")
    os.makedirs(gen); os.makedirs(base)
    make_png(os.path.join(gen, "launcher.png"), (10, 20, 30))
    ok, problems = mod.compare(gen, base)
    assert ok is False
    assert any("only in generated" in p for p in problems)


@pytest.mark.skipif(
    not os.path.isdir(os.path.join(REPO, "native", "ci", "goldens", "desktop")),
    reason="no committed desktop goldens baseline to compare against",
)
def test_committed_desktop_goldens_pixel_identical(tmp_path):
    mod = load_module()
    baseline = os.path.join(REPO, "native", "ci", "goldens", "desktop")
    generated = os.path.join(tmp_path, "generated-desktop")
    os.makedirs(generated, exist_ok=True)
    ok, _ = mod.compare(generated, baseline)
    assert ok, "desktop renders changed: regenerate goldens only when intended"
