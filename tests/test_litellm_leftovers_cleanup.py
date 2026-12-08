"""LiteLLM leftover cleanup migration (tsk-kg4q7l).

Jay ruled 2026-10-02: clean LiteLLM leftovers through the update/install path
so it applies to every device, not by hand.  LiteLLM was removed in stage
2b-2a (#3313), but installs that upgraded keep three leftovers:

* the ``litellm`` / ``litellm-proxy-extras`` packages in the taOS venv
  (pip never prunes what an earlier install put there);
* ``data/litellm/`` (litellm_config.yaml, taos_auth.py, taos_callback.py,
  litellm.stderr.log);
* the ``litellm_port`` key in ``data/config.yaml``.

``tinyagentos.litellm_cleanup.remove_litellm_leftovers`` removes all three,
idempotently, wired into the controller startup migration hook (the lifespan
``ensure_*``/backfill pattern: runs on EVERY start, never fatal).  An update
restarts the controller, so this is the post-update path; the card forbids a
parallel mechanism.

These tests build a temp data dir plus a fake venv (a real venv with fake
distributions carrying a RECORD file, so ``pip uninstall`` actually removes
them) and pin: all three leftovers go and a second run is a no-op, unknown
content under data/litellm/ is preserved by rename, a clean device is a no-op,
and the dropped config key is not re-added by load_config (the #795 re-pin is
retired so step 3 sticks).  Plus the card's import smoke test: no module
imports the litellm package at load time.  The handset seat's ``import
litellm`` claim was stale on origin/dev (every named module imports cleanly
with litellm absent), so that smoke test is a guard that passes in both the
RED and GREEN states.
"""
from __future__ import annotations

import base64
import hashlib
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]

# The known generated files LiteLLM used to drop under data/litellm/ (measured
# on the taOSmobile handset, checkout 915ef572).
KNOWN_GENERATED = {
    "litellm_config.yaml",
    "taos_auth.py",
    "taos_callback.py",
    "litellm.stderr.log",
}


def _install_fake_distribution(site_packages: Path, name: str, version: str, module_file: str) -> None:
    """Create a distribution that ``pip uninstall`` will actually remove.

    pip only uninstalls a distribution whose RECORD lists real files with
    hashes; a bare dist-info stub stays put (verified empirically: pip reports
    "No files were found to uninstall" and leaves the dist-info).  So this
    writes a module file plus a dist-info with a valid RECORD.
    """
    dist_name = name.replace("-", "_")
    dist_info = site_packages / f"{dist_name}-{version}.dist-info"
    dist_info.mkdir(parents=True, exist_ok=True)
    (dist_info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n")
    (dist_info / "INSTALLER").write_text("pip\n")
    module = site_packages / f"{module_file}.py"
    module.write_text(f"# fake {name} for tests\n")

    def rec(path: Path) -> str:
        data = path.read_bytes()
        h = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        return f"{path.relative_to(site_packages)},sha256={h},{len(data)}"

    lines = [
        rec(module),
        rec(dist_info / "METADATA"),
        rec(dist_info / "INSTALLER"),
        f"{dist_info.name}/RECORD,,",
    ]
    (dist_info / "RECORD").write_text("\n".join(lines) + "\n")


@pytest.fixture
def fake_venv(tmp_path):
    """A real venv with fake litellm + litellm-proxy-extras installed."""
    venv_dir = tmp_path / "venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True, capture_output=True)
    site = next(venv_dir.glob("lib/python*/site-packages"))
    _install_fake_distribution(site, "litellm", "1.94.3", "litellm")
    _install_fake_distribution(site, "litellm-proxy-extras", "0.4.97", "litellm_proxy_extras")
    return venv_dir / "bin" / "python"


def _dist_present(venv_python: Path, name: str) -> bool:
    """Probe a distribution the way pip itself does (importlib.metadata)."""
    code = (
        "import importlib.metadata as m, sys\n"
        f"try:\n    m.distribution({name!r})\nexcept m.PackageNotFoundError:\n    sys.exit(1)\n"
        "sys.exit(0)\n"
    )
    r = subprocess.run([str(venv_python), "-c", code], capture_output=True, text=True)
    return r.returncode == 0


def _make_data_dir(
    tmp_path,
    *,
    with_litellm_dir: bool = True,
    with_config_key: bool = True,
    extra_files: dict | None = None,
) -> Path:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    if with_litellm_dir:
        ll = data_dir / "litellm"
        ll.mkdir()
        for f in KNOWN_GENERATED:
            (ll / f).write_text(f"# {f}\n")
        for name, content in (extra_files or {}).items():
            (ll / name).write_text(content)
    if with_config_key:
        (data_dir / "config.yaml").write_text(
            yaml.dump(
                {
                    "server": {"host": "0.0.0.0", "port": 6969, "litellm_port": 7834},
                    "backends": [],
                }
            )
        )
    return data_dir


class TestRemoveLitellmLeftovers:
    def test_removes_all_three_leftovers(self, tmp_path, fake_venv):
        from tinyagentos.litellm_cleanup import remove_litellm_leftovers

        data_dir = _make_data_dir(tmp_path)
        today = date(2026, 12, 8)

        remove_litellm_leftovers(data_dir, fake_venv, today=today)

        # 1. venv packages gone (probe the way pip does).
        assert not _dist_present(fake_venv, "litellm")
        assert not _dist_present(fake_venv, "litellm-proxy-extras")
        # 2. data/litellm/ gone (everything in it was a known generated file).
        assert not (data_dir / "litellm").exists()
        # 3. config.yaml litellm_port key dropped, other server keys intact.
        cfg = yaml.safe_load((data_dir / "config.yaml").read_text())
        assert "litellm_port" not in cfg["server"]
        assert cfg["server"]["host"] == "0.0.0.0"
        assert cfg["server"]["port"] == 6969

    def test_second_run_is_a_noop(self, tmp_path, fake_venv):
        from tinyagentos.litellm_cleanup import remove_litellm_leftovers

        data_dir = _make_data_dir(tmp_path)
        today = date(2026, 12, 8)

        remove_litellm_leftovers(data_dir, fake_venv, today=today)
        config_bytes = (data_dir / "config.yaml").read_bytes()

        # Second run: nothing left to remove, no error, config untouched.
        remove_litellm_leftovers(data_dir, fake_venv, today=today)

        assert not (data_dir / "litellm").exists()
        assert not _dist_present(fake_venv, "litellm")
        assert (data_dir / "config.yaml").read_bytes() == config_bytes

    def test_unknown_content_preserved_by_rename(self, tmp_path):
        from tinyagentos.litellm_cleanup import remove_litellm_leftovers

        data_dir = _make_data_dir(tmp_path, extra_files={"mystery.db": "x"})
        today = date(2026, 12, 8)

        remove_litellm_leftovers(data_dir, None, today=today)

        # data/litellm/ is gone (renamed away), nothing is lost.
        assert not (data_dir / "litellm").exists()
        renamed = data_dir / "litellm.removed-20261208"
        assert renamed.is_dir()
        # The unknown file is preserved, and so are the known generated files.
        assert (renamed / "mystery.db").exists()
        assert (renamed / "litellm_config.yaml").exists()

    def test_clean_device_is_a_noop(self, tmp_path):
        from tinyagentos.litellm_cleanup import remove_litellm_leftovers

        data_dir = tmp_path / "data"
        data_dir.mkdir()
        config = data_dir / "config.yaml"
        config.write_text(yaml.dump({"server": {"host": "0.0.0.0"}}))
        before = config.read_bytes()

        # No venv, no data/litellm/, no litellm_port key: nothing happens, no error.
        remove_litellm_leftovers(data_dir, None)

        assert not (data_dir / "litellm").exists()
        # A clean device must not rewrite anything, not even the config.
        assert config.read_bytes() == before

    def test_dropped_key_is_not_re_added_by_load_config(self, tmp_path):
        """Step 3 sticks: after the migration drops litellm_port, load_config
        must NOT re-add it (the #795 re-pin is retired by this card)."""
        from tinyagentos.config import load_config
        from tinyagentos.litellm_cleanup import remove_litellm_leftovers

        data_dir = _make_data_dir(tmp_path, with_litellm_dir=False, with_config_key=True)

        remove_litellm_leftovers(data_dir, None)
        cfg = load_config(data_dir / "config.yaml")
        assert "litellm_port" not in cfg.server


class TestWiredIntoStartup:
    def test_lifespan_calls_the_cleanup(self):
        """The migration must run on EVERY controller start (the post-update
        path: an update restarts the controller).  Pin the wiring in app.py's
        lifespan so the migration cannot ship unwired.  Source-structure test:
        ast-parse the lifespan body and require a call to
        remove_litellm_leftovers inside a try block (never fatal)."""
        import ast

        app_py = REPO / "tinyagentos" / "app.py"
        tree = ast.parse(app_py.read_text())

        calls = set()
        in_try = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Try):
                for child in ast.walk(node):
                    if isinstance(child, ast.Call) and isinstance(child.func, ast.Name):
                        in_try.add(child.func.id)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                calls.add(node.func.id)

        assert "remove_litellm_leftovers" in calls, (
            "app.py never calls remove_litellm_leftovers; the migration is "
            "not wired into the startup hook"
        )
        assert "remove_litellm_leftovers" in in_try, (
            "remove_litellm_leftovers is called outside a try block; a "
            "cleanup failure must never be fatal to startup"
        )


class TestImportSmokeWithoutLitellm:
    def test_no_module_imports_litellm_at_load_time(self):
        """The card's smoke test: in a venv WITHOUT litellm, importing the
        modules the handset seat named must not raise, and litellm must not end
        up loaded.  The claim was stale on origin/dev (no module imports the
        package at load time), so this is a guard that passes in both states."""
        # Guard: the test venv must not have litellm, or the smoke is vacuous
        # (a load-time import would be masked by the installed package).
        assert not _dist_present(Path(sys.executable), "litellm"), (
            "litellm is installed in the test venv; the smoke test would be "
            "vacuous. Run in a venv without litellm."
        )
        mods = [
            "tinyagentos.deployer",
            "tinyagentos.llm_gateway.auth",
            "tinyagentos.llm_gateway.cutover",
            "tinyagentos.llm_gateway.embeddings",
            "tinyagentos.llm_gateway.resolve",
            "tinyagentos.llm_usage.pricing",
            "tinyagentos.routes.images",
            "tinyagentos.taos_agent_runtime",
            "tinyagentos.config",
        ]
        code = (
            "import sys\n"
            f"sys.path.insert(0, {str(REPO)!r})\n"
            f"mods = {mods!r}\n"
            "for m in mods:\n    __import__(m)\n"
            "bad = [m for m in sys.modules if m == 'litellm' or m.startswith('litellm.')]\n"
            "assert not bad, f'litellm loaded at import time: {bad}'\n"
            "print('SMOKE_OK')\n"
        )
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(REPO))
        assert r.returncode == 0, f"import smoke failed:\n{r.stderr}"
        assert "SMOKE_OK" in r.stdout