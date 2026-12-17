"""Card tsk-enexv5: the "kilo" framework entry covers both uses.

The single id "kilo" serves two deployments: the Kilo CLI agent (its own
per-agent container, its own Kilo account) and the taOS Agent harness
(signed in with a kilo_api_key secret). These tests pin that the registry
entry describes both, carries the container shell shortcut (so Jay can run
``kilo auth login`` in the agent container), and that the system harness
path still resolves framework "kilo" exactly as before.
"""
from __future__ import annotations

from tinyagentos.frameworks import FRAMEWORKS, validate_framework_manifest
from tinyagentos.shortcuts.validation import validate_shortcuts
from tinyagentos.taos_agent_runtime import (
    FRAMEWORK_KILO,
    REASON_NO_KILO_BINARY,
    REASON_NO_KILO_KEY,
    decide_framework,
)


def _kilo_entry() -> dict:
    assert "kilo" in FRAMEWORKS, "framework id 'kilo' missing from FRAMEWORKS"
    return FRAMEWORKS["kilo"]


# ---------------------------------------------------------------------------
# The registry entry
# ---------------------------------------------------------------------------

def test_kilo_framework_has_container_shell_shortcut():
    """The kilo entry carries a container-terminal shortcut.

    Jay needs a shell inside a deployed Kilo agent container to run
    ``kilo auth login``; the shortcut mirrors deer-flow's.
    """
    entry = _kilo_entry()
    shortcuts = entry.get("shortcuts") or []
    assert shortcuts, "kilo entry has no shortcuts"
    kinds = [s.get("kind") for s in shortcuts]
    assert "container-terminal" in kinds, f"no container-terminal shortcut: {shortcuts}"
    shell = next(s for s in shortcuts if s.get("kind") == "container-terminal")
    assert shell.get("label") == "Container shell"
    assert shell.get("icon") == "terminal"
    assert shell.get("requires_capability") == "agent.shell"
    # The whole entry (shortcuts included) must pass the repo's own validators.
    validate_shortcuts(shortcuts)
    validate_framework_manifest("kilo", entry)


def test_kilo_framework_description_mentions_per_agent():
    """The description covers both uses: per-agent container AND the harness."""
    desc = _kilo_entry().get("description", "")
    assert "per-agent" in desc.lower(), (
        f"description does not mention the per-agent container use: {desc!r}"
    )
    assert "harness" in desc.lower(), (
        f"description does not mention the taOS Agent harness use: {desc!r}"
    )
    # slash_commands stay (card: keep them).
    assert _kilo_entry().get("slash_commands"), "kilo slash_commands were removed"


def test_kilo_entry_still_experimental():
    """The dual-use entry has not earned a verification bump; keep it honest."""
    assert _kilo_entry().get("verification_status") == "experimental"


# ---------------------------------------------------------------------------
# The system harness path is unchanged
# ---------------------------------------------------------------------------

def _decide(**over):
    kw = {
        "framework_setting": "kilo",
        "device_class_setting": "auto",
        "detected_device_class": "desktop",
        "gateway_enabled": True,
        "picoclaw_available": False,
        "kilo_available": True,
        "kilo_key_present": True,
    }
    kw.update(over)
    return decide_framework(**kw)


def test_taos_agent_kilo_override_unchanged():
    """The system harness still resolves framework kilo as before.

    The registry edit must not leak into the harness decision: kilo chosen
    when binary + key present, and the two documented fallbacks unchanged.
    """
    assert FRAMEWORK_KILO == "kilo"
    d = _decide()
    assert d.framework == "kilo"
    assert d.preference == "kilo"

    d_no_key = _decide(kilo_key_present=False)
    # The reason constants name the documented fallback target; the exact
    # fallback string is pinned by the pre-existing tests/test_kilo_runtime.py.
    assert d_no_key.preference == "kilo"
    assert d_no_key.reason == REASON_NO_KILO_KEY
    assert d_no_key.framework != FRAMEWORK_KILO

    d_no_bin = _decide(kilo_available=False)
    assert d_no_bin.preference == "kilo"
    assert d_no_bin.reason == REASON_NO_KILO_BINARY
    assert d_no_bin.framework != FRAMEWORK_KILO
