# SPDX-License-Identifier: AGPL-3.0-or-later
"""Qt Shader Tools for the native build: qsb compiles a shader, and a cached Qt without it is topped up.

    python3 -m pytest native/ci/test_shader_tools.py -q

The compile check needs QT_ROOT pointing at a Qt install that has bin/qsb (the
directory passed to install-qt.sh, or the gcc_64 prefix itself). Without
QT_ROOT it is skipped. The install check stands in for python3 and aqt, so it
needs no Qt.
"""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent / "install-qt.sh"
QT_VERSION = "6.12.1"
FRAG = """#version 440
layout(location = 0) out vec4 fragColor;
void main() {
    fragColor = vec4(0.0, 0.0, 0.0, 1.0);
}
"""


def _qsb_from_qt_root():
    root = os.environ.get("QT_ROOT")
    if not root:
        pytest.skip("set QT_ROOT to a Qt install that provides bin/qsb")
    version = os.environ.get("QT_VERSION", QT_VERSION)
    candidates = [
        Path(root) / "bin" / "qsb",
        Path(root) / version / "gcc_64" / "bin" / "qsb",
    ]
    for path in candidates:
        if os.access(path, os.X_OK):
            return path
    pytest.fail(f"QT_ROOT={root} has no executable bin/qsb")


def test_qsb_compiles_a_fragment_shader_for_glsl_300_es_and_330(tmp_path):
    qsb = _qsb_from_qt_root()
    src = tmp_path / "in.frag"
    out = tmp_path / "out.qsb"
    src.write_text(FRAG)
    compiled = subprocess.run(
        [str(qsb), "--glsl", "300 es,330", "-o", str(out), str(src)],
        capture_output=True, text=True, timeout=60,
    )
    assert compiled.returncode == 0, f"qsb failed:\n{compiled.stdout}\n{compiled.stderr}"
    assert out.is_file() and out.stat().st_size > 0
    dumped = subprocess.run(
        [str(qsb), "--dump", str(out)],
        capture_output=True, text=True, timeout=60,
    )
    assert dumped.returncode == 0, f"qsb --dump failed:\n{dumped.stdout}\n{dumped.stderr}"
    assert "GLSL 300 es" in dumped.stdout
    assert "GLSL 330 [" in dumped.stdout


def test_a_cached_qt_without_qsb_installs_the_shader_tools_module(tmp_path):
    """A Qt folder that already has qmllint but not qsb must ask aqt for the module.

    The old install-qt.sh treats qmllint as the whole install and exits, so this
    fails until the script also looks for bin/qsb and installs qtshadertools
    with --noarchives (the base packages are already there).
    """
    root = tmp_path / "qt"
    bindir = root / QT_VERSION / "gcc_64" / "bin"
    bindir.mkdir(parents=True)
    qmllint = bindir / "qmllint"
    qmllint.write_text("#!/bin/sh\nexit 0\n")
    qmllint.chmod(0o755)
    assert not (bindir / "qsb").exists()

    stubs = tmp_path / "stubs"
    stubs.mkdir()
    log = tmp_path / "aqt.log"
    aqt = stubs / "aqt"
    aqt.write_text('#!/bin/sh\necho "$@" >> "$AQT_LOG"\nexit 0\n')
    aqt.chmod(0o755)
    python3 = stubs / "python3"
    python3.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "-m" ] && [ "$2" = "venv" ]; then\n'
        '  dest=$3\n'
        '  mkdir -p "$dest/bin"\n'
        "  printf '%s\\n' '#!/bin/sh' 'exit 0' > \"$dest/bin/pip\"\n"
        '  chmod 755 "$dest/bin/pip"\n'
        '  cp "$STUB_AQT" "$dest/bin/aqt"\n'
        '  chmod 755 "$dest/bin/aqt"\n'
        "  exit 0\n"
        "fi\n"
        'echo "unexpected python3 $*" >&2\n'
        "exit 1\n"
    )
    python3.chmod(0o755)

    env = os.environ.copy()
    env["PATH"] = f"{stubs}{os.pathsep}/usr/bin{os.pathsep}/bin"
    env["AQT_LOG"] = str(log)
    env["STUB_AQT"] = str(aqt)
    env["QT_VERSION"] = QT_VERSION
    done = subprocess.run(
        [str(SCRIPT), str(root)],
        capture_output=True, text=True, env=env, timeout=30,
    )
    text = log.read_text() if log.exists() else ""
    assert done.returncode == 0, f"install-qt.sh failed:\n{done.stdout}\n{done.stderr}\nlog:\n{text}"
    assert "qtshadertools" in text, (
        "module install was not called\n"
        f"stdout:\n{done.stdout}\nstderr:\n{done.stderr}\nlog:\n{text}"
    )
    assert "--noarchives" in text, f"base packages would be downloaded again:\n{text}"
    assert "install-qt" in text
    for line in text.splitlines():
        if "install-qt" in line:
            assert "--noarchives" in line, f"base install was requested beside the module:\n{line}"
