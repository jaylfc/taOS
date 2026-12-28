"""Grok Build as the system taOS Agent's harness (operator override only).

Mirrors tests/test_kilo_runtime.py: the decision (never chosen by ``auto``,
falls back to opencode without the binary or the xai_api_key secret), the
key-presence probe, the harness home, and one ``grok`` run per turn signed
in with the key passed only as XAI_API_KEY in the child's environment.
"""
from __future__ import annotations

import logging
import stat

import pytest
from grok_fake_cli import ERROR_NOT_SIGNED_IN, dumped_argv, dumped_env, ok_json, write_stub

from tinyagentos.grok_build_runtime import (
    XAI_API_KEY_SECRET,
    GrokBinaryNotFoundError,
    GrokBuildHarness,
    GrokKeyMissingError,
    ensure_taos_grok_build_harness,
    grok_key_present,
    home_for,
    model_flag_for,
)
from tinyagentos.taos_agent_runtime import (
    FRAMEWORK_CHOICES,
    FRAMEWORK_GROK_BUILD,
    REASON_NO_GROK_BINARY,
    REASON_NO_GROK_KEY,
    decide_framework,
)

SECRET = "xai-SECRETSECRETSECRET0001"


def _decide(**over):
    kw = {
        "framework_setting": "grok-build",
        "device_class_setting": "auto",
        "detected_device_class": "desktop",
        "gateway_enabled": True,
        "picoclaw_available": False,
        "grok_build_available": True,
        "grok_build_key_present": True,
    }
    kw.update(over)
    return decide_framework(**kw)


# ---------------------------------------------------------------- decision
def test_choices_include_grok_build():
    assert FRAMEWORK_GROK_BUILD == "grok-build"
    assert "grok-build" in FRAMEWORK_CHOICES


def test_grok_build_chosen_when_binary_and_key_present():
    d = _decide()
    assert d.framework == "grok-build" and d.preference == "grok-build"


def test_grok_build_without_key_falls_back_to_opencode():
    d = _decide(grok_build_key_present=False)
    assert d.framework == "opencode"
    assert d.reason == REASON_NO_GROK_KEY
    assert d.reason == "grok-build preferred, no xai_api_key secret, using opencode"


def test_grok_build_without_binary_falls_back_to_opencode():
    d = _decide(grok_build_available=False)
    assert d.framework == "opencode"
    assert d.reason == REASON_NO_GROK_BINARY
    assert d.reason == "grok-build preferred, grok binary not found, using opencode"


@pytest.mark.parametrize("device", ["desktop", "mobile"])
def test_auto_never_picks_grok_build(device):
    d = _decide(framework_setting="auto", detected_device_class=device)
    assert d.framework != "grok-build"


def test_kilo_decision_untouched():
    d = decide_framework(framework_setting="kilo", device_class_setting="auto",
                         detected_device_class="desktop", gateway_enabled=True,
                         picoclaw_available=False, kilo_available=True, kilo_key_present=True)
    assert d.framework == "kilo"


# ---------------------------------------------------------------- key probe
class _Secrets:
    def __init__(self, has_key):
        self.has_key = has_key

    async def get(self, name, **_kwargs):
        if name == XAI_API_KEY_SECRET and self.has_key:
            return {"value": SECRET}
        return None


class _State:
    def __init__(self, has_key=False):
        self.secrets = _Secrets(has_key)


def test_secret_name():
    assert XAI_API_KEY_SECRET == "xai_api_key"


@pytest.mark.asyncio
async def test_grok_key_present():
    assert await grok_key_present(_State(True)) is True
    assert await grok_key_present(_State(False)) is False
    s = _State(True)
    s.secrets = None
    assert await grok_key_present(s) is False


# ---------------------------------------------------------------- harness
def test_home_for_is_under_data_dir(tmp_path):
    assert home_for(tmp_path) == tmp_path / "taos-agent-grok-build"


def test_write_home_is_0700_with_git_workspace(tmp_path):
    h = GrokBuildHarness(home=tmp_path / "home", key=SECRET)
    h.write_home()
    assert stat.S_IMODE(h.home.stat().st_mode) == 0o700
    assert (h.workspace / ".git").is_dir(), "a git root pins grok's project discovery"


def test_repr_hides_the_key(tmp_path):
    assert SECRET not in repr(GrokBuildHarness(home=tmp_path, key=SECRET))


def test_model_flag_only_for_grok_models():
    assert model_flag_for("grok-build") == "grok-build"
    assert model_flag_for("grok-4.6") == "grok-4.6"
    assert model_flag_for("kilo/kilo-auto/free") is None
    assert model_flag_for("") is None


@pytest.mark.asyncio
async def test_run_turn_first_and_resumed(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_SECRET_PROBE", "leak")
    stub = write_stub(tmp_path / "bin", ok_json("pong", "ses-1"))
    h = GrokBuildHarness(home=tmp_path / "home", key=SECRET, binary=stub)
    h.write_home()
    res = await h.run_turn("hello there", None)
    assert (res.returncode, res.reply, res.session_id, res.timed_out) == (0, "pong", "ses-1", False)
    argv = dumped_argv(tmp_path / "bin")
    assert argv[argv.index("--cwd") + 1] == str(h.workspace)
    assert "--resume" not in argv
    env = dumped_env(tmp_path / "bin")
    assert env["XAI_API_KEY"] == SECRET
    assert env["HOME"] == str(h.home)
    assert "TAOS_SECRET_PROBE" not in env
    await h.run_turn("again", "ses-1")
    argv2 = dumped_argv(tmp_path / "bin")
    assert argv2[argv2.index("--resume") + 1] == "ses-1"


@pytest.mark.asyncio
async def test_run_turn_error_surfaces_message(tmp_path):
    stub = write_stub(tmp_path / "bin", ERROR_NOT_SIGNED_IN, rc=1)
    h = GrokBuildHarness(home=tmp_path / "home", key=SECRET, binary=stub)
    h.write_home()
    res = await h.run_turn("x", None)
    assert res.returncode == 1 and res.reply == ""
    assert res.detail.startswith("Not signed in.")


@pytest.mark.asyncio
async def test_timeout_and_missing_binary(tmp_path):
    stub = write_stub(tmp_path / "bin", ok_json(), sleep=30)
    h = GrokBuildHarness(home=tmp_path / "home", key=SECRET, binary=stub, turn_timeout=0.3)
    h.write_home()
    res = await h.run_turn("x", None)
    assert res.timed_out and res.returncode == -1
    h2 = GrokBuildHarness(home=tmp_path / "home", key=SECRET, binary=str(tmp_path / "nope"))
    with pytest.raises(GrokBinaryNotFoundError):
        await h2.run_turn("x", None)


@pytest.mark.asyncio
async def test_key_never_in_logs(tmp_path, caplog):
    stub = write_stub(tmp_path / "bin", ok_json())
    h = GrokBuildHarness(home=tmp_path / "home", key=SECRET, binary=stub)
    h.write_home()
    with caplog.at_level(logging.DEBUG):
        await h.run_turn("x", None)
    assert SECRET not in caplog.text


# ---------------------------------------------------------------- ensure
def _ensure_state(tmp_path, monkeypatch, has_key=True, binary="/usr/bin/grok"):
    import tinyagentos.grok_build_runtime as gr

    monkeypatch.setattr(gr, "resolve_grok_binary", lambda: binary)
    monkeypatch.setattr(gr, "resolve_bwrap", lambda: "/usr/bin/bwrap")
    state = _State(has_key)
    state.data_dir = tmp_path
    state.taos_grok_build_harness = None
    return state


@pytest.mark.asyncio
async def test_ensure_builds_and_caches(tmp_path, monkeypatch):
    state = _ensure_state(tmp_path, monkeypatch)
    h1 = await ensure_taos_grok_build_harness(state, "grok-build", None)
    h2 = await ensure_taos_grok_build_harness(state, "grok-build", None)
    assert h1 is h2 and h1.model == "grok-build" and h1.key == SECRET
    h3 = await ensure_taos_grok_build_harness(state, "grok-4.6", None)
    assert h3 is not h1


@pytest.mark.asyncio
async def test_ensure_raises_without_binary_or_key(tmp_path, monkeypatch):
    with pytest.raises(GrokBinaryNotFoundError):
        await ensure_taos_grok_build_harness(_ensure_state(tmp_path, monkeypatch, binary=None), "", None)
    with pytest.raises(GrokKeyMissingError):
        await ensure_taos_grok_build_harness(_ensure_state(tmp_path, monkeypatch, has_key=False), "", None)
