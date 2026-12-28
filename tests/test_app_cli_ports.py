"""TAOS_PORT / TAOS_DATA_DIR honored by the taos and taos-gui entry points.

main() and gui() in tinyagentos/app.py used to ignore TAOS_DATA_DIR and
TAOS_PORT: main() loaded PROJECT_DIR / "data" / "config.yaml" directly and
gui() hardcoded port 6969. These tests drive both entry points with stubbed
servers / browsers and assert the resolved port and config dir win.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tinyagentos import app as app_mod


def _write_config(data_dir: Path, port: int | None = None) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / "config.yaml"
    lines = ["server:", "  host: 127.0.0.1"]
    if port is not None:
        lines.append(f"  port: {port}")
    path.write_text("\n".join(lines) + "\n")
    return path


@pytest.fixture
def spa_stub(tmp_path, monkeypatch):
    """gui() requires the built SPA; stub it under tmp_path.

    static/desktop/ is gitignored (compiled SPA bundle), so the stub must
    never be written into the working tree. Point PROJECT_DIR at tmp_path
    instead, as the missing-bundle test does.
    """
    spa_index = tmp_path / "static" / "desktop" / "index.html"
    spa_index.parent.mkdir(parents=True, exist_ok=True)
    spa_index.write_text("")
    monkeypatch.setattr(app_mod, "PROJECT_DIR", tmp_path)


def test_main_honors_taos_port_over_config(monkeypatch, tmp_path):
    data_dir = tmp_path / "data"
    _write_config(data_dir, port=5555)
    monkeypatch.setenv("TAOS_DATA_DIR", str(data_dir))
    monkeypatch.setenv("TAOS_PORT", "9111")

    captured: dict[str, object] = {}

    def fake_load_config(path):
        captured["path"] = Path(path)
        return SimpleNamespace(server={"port": 5555})

    runs: list[tuple[str, int]] = []

    def fake_run(app, host, port, **kwargs):
        runs.append((host, port))

    with patch("uvicorn.run", side_effect=fake_run), \
         patch.object(app_mod, "load_config", side_effect=fake_load_config), \
         patch.object(app_mod, "create_app", return_value=object()):
        app_mod.main()

    assert runs == [("0.0.0.0", 9111)]  # TAOS_PORT wins over config 5555
    assert captured["path"] == data_dir / "config.yaml"


def test_main_uses_config_port_when_env_unset(monkeypatch, tmp_path):
    data_dir = tmp_path / "data"
    _write_config(data_dir, port=5555)
    monkeypatch.setenv("TAOS_DATA_DIR", str(data_dir))
    monkeypatch.delenv("TAOS_PORT", raising=False)

    captured: dict[str, object] = {}

    def fake_load_config(path):
        captured["path"] = Path(path)
        return SimpleNamespace(server={"host": "127.0.0.1", "port": 5555})

    with patch("uvicorn.run", side_effect=lambda app, host, port, **kw: captured.setdefault("port", port)), \
         patch.object(app_mod, "load_config", side_effect=fake_load_config), \
         patch.object(app_mod, "create_app", return_value=object()):
        app_mod.main()

    assert captured["port"] == 5555
    assert captured["path"] == data_dir / "config.yaml"


def test_main_defaults_port_when_absent(monkeypatch, tmp_path):
    data_dir = tmp_path / "data"
    _write_config(data_dir, port=None)
    monkeypatch.setenv("TAOS_DATA_DIR", str(data_dir))
    monkeypatch.delenv("TAOS_PORT", raising=False)

    port_holder: dict[str, int] = {}

    with patch("uvicorn.run", side_effect=lambda app, host, port, **kw: port_holder.setdefault("port", port)), \
         patch.object(app_mod, "load_config", return_value=SimpleNamespace(server={"host": "127.0.0.1"})), \
         patch.object(app_mod, "create_app", return_value=object()):
        app_mod.main()

    assert port_holder["port"] == 6969


def test_gui_honors_taos_port_over_config(monkeypatch, tmp_path, spa_stub):
    data_dir = tmp_path / "data"
    _write_config(data_dir, port=5555)
    monkeypatch.setenv("TAOS_DATA_DIR", str(data_dir))
    monkeypatch.setenv("TAOS_PORT", "9111")

    captured: dict[str, object] = {}

    def fake_load_config(path):
        captured["path"] = Path(path)
        return SimpleNamespace(server={"port": 5555})

    opened: list[str] = []

    def fake_popen(*args, **kwargs):
        raise FileNotFoundError("no browser installed")

    with patch.object(app_mod, "load_config", side_effect=fake_load_config), \
         patch("subprocess.Popen", side_effect=fake_popen), \
         patch("webbrowser.open", side_effect=lambda url: opened.append(url)):
        app_mod.gui()

    assert opened == ["http://localhost:9111"]  # TAOS_PORT wins over config 5555
    assert captured["path"] == data_dir / "config.yaml"


def test_gui_uses_config_port_when_env_unset(monkeypatch, tmp_path, spa_stub):
    data_dir = tmp_path / "data"
    _write_config(data_dir, port=5555)
    monkeypatch.setenv("TAOS_DATA_DIR", str(data_dir))
    monkeypatch.delenv("TAOS_PORT", raising=False)

    opened: list[str] = []

    with patch.object(app_mod, "load_config", return_value=SimpleNamespace(server={"port": 5555})), \
         patch("subprocess.Popen", side_effect=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("no browser"))), \
         patch("webbrowser.open", side_effect=lambda url: opened.append(url)):
        app_mod.gui()

    assert opened == ["http://localhost:5555"]


def test_gui_defaults_port_when_absent(monkeypatch, tmp_path, spa_stub):
    data_dir = tmp_path / "data"
    _write_config(data_dir, port=None)
    monkeypatch.setenv("TAOS_DATA_DIR", str(data_dir))
    monkeypatch.delenv("TAOS_PORT", raising=False)

    opened: list[str] = []

    with patch.object(app_mod, "load_config", return_value=SimpleNamespace(server={})), \
         patch("subprocess.Popen", side_effect=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("no browser"))), \
         patch("webbrowser.open", side_effect=lambda url: opened.append(url)):
        app_mod.gui()

    assert opened == ["http://localhost:6969"]
