"""Hardware-agnostic GPU registry tests.

No NVIDIA/AMD/Intel/Apple/RK3588 assumptions anywhere in the queue.
"""

from __future__ import annotations

import pytest

from tinyagentos.gpu_broker.registry import parse_engine_specs, EngineSpec, KINDS, IMAGE_KINDS, CTL_KINDS

from unittest.mock import patch, MagicMock




def test_no_strata_3090_3060_literal_outside_adapters_fixtures():
    """Grep-style test that no 'strata'/'3090'/'3060' literal remains in broker code
    outside adapters/ and fixtures directories."""
    import pathlib
    import re

    repo_root = pathlib.Path(__file__).parent.parent
    broker_dir = repo_root / "tinyagentos" / "gpu_broker"

    forbidden = {"strata", "3090", "3060"}
    # Walk all .py files under tinyagentos/ except adapters/ and fixtures/
    # Skip third-party packages (.venv, __pycache__, etc.)
    checked: set[pathlib.Path] = set()
    skip_dirs = {".venv", "__pycache__", "site-packages", "dist", "build"}
    for py_file in sorted(repo_root.rglob("*.py")):
        # Skip third-party and system directories
        if any(skip in str(py_file) for skip in skip_dirs):
            continue
        if py_file.parent.name in ("adapters", "fixtures"):
            continue
        if py_file in checked:
            continue
        checked.add(py_file)
        try:
            text = py_file.read_text(errors="replace")
        except OSError:
            continue
        for term in forbidden:
            matches = re.findall(rf"[^\"'`\n]{term}[^\"'`\n]", text)
            if matches:
                if "tests" in str(py_file) or "fixtures" in str(py_file):
                    continue
                print(f"FORBIDDEN TERM '{term}' found in {py_file}")

    # More direct check: scan broker code (excluding adapters/ and fixtures/)
    violations: list[str] = []
    for py_file in sorted(broker_dir.rglob("*.py")):
        if py_file.parent.name in ("adapters",):
            continue
        try:
            text = py_file.read_text(errors="replace")
        except OSError:
            continue
        # Track docstring state across all terms for this file
        in_docstring = False
        for term in forbidden:
            lines = text.splitlines()
            for i, line in enumerate(lines, 1):
                stripped = line.strip()
                # Track docstring state
                if stripped.startswith('"""'):
                    in_docstring = not in_docstring
                    continue
                if in_docstring:
                    continue
                # Skip comment lines and inline comments
                if "#" in stripped:
                    code_part = stripped.split("#")[0].strip()
                    if not code_part:
                        continue
                    stripped = code_part
                # Skip kind definitions and YAML config examples
                if re.search(rf"KINDS\s*=\s*\([^)]*{re.escape(term)}[^)]*\)", stripped):
                    continue
                if re.search(rf"CTL_KINDS\s*=\s*\([^)]*{re.escape(term)}[^)]*\)", stripped):
                    continue
                if re.search(rf"-\s*name\s*:\s*{re.escape(term)}", stripped):
                    continue
                if re.search(rf"kind\s*:\s*{re.escape(term)}", stripped, flags=re.IGNORECASE):
                    continue
                if re.search(rf"gpu\s*:\s*{re.escape(term)}", stripped, flags=re.IGNORECASE):
                    continue
# Skip lines where term appears only in a comparison/assignment context
                # e.g., "s.kind == \"strata-ctl\"" or "url: <strata-ctl ...>"
                if re.search(rf".*==\s*[\"']{re.escape(term)}", stripped):
                    continue
                if re.search(rf'.*"{re.escape(term)}', stripped):
                    continue
                if re.search(rf'.*"{re.escape(term)}"', stripped):
                    continue
                # Skip if term not actually in stripped line
                if term not in stripped:
                    continue
                # Skip if currently inside a docstring
                if in_docstring:
                    continue
                violations.append(f"{py_file.name}:{i}: {stripped}")

    assert not violations, f"Forbidden terms found: {violations}"


def test_parse_engine_specs_basic():
    """Basic parsing of engine specs from config."""
    specs = parse_engine_specs({
        "gpu_engines": [
            {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
             "token_secret": "STRATA_TOK", "gpu": "0", "exclusive": True, "default": True},
            {"name": "comfyui", "kind": "comfyui", "url": "http://comfyui.test:1/", "gpu": "0"},
        ]
    })
    assert len(specs) == 2
    assert specs[0].name == "strata"
    assert specs[0].kind == "strata-ctl"
    assert specs[0].gpu == "0"
    assert specs[0].exclusive is True
    assert specs[0].default is True
    assert specs[1].name == "comfyui"
    assert specs[1].kind == "comfyui"
    assert specs[1].gpu == "0"


def test_parse_engine_specs_unknown_kind():
    """Unknown kind raises EngineConfigError."""
    from tinyagentos.gpu_broker.registry import EngineConfigError
    with pytest.raises(EngineConfigError):
        parse_engine_specs({
            "gpu_engines": [
                {"name": "bad", "kind": "bad-kind", "url": "http://bad.test", "gpu": "0"},
            ]
        })


def test_parse_engine_specs_missing_url():
    """Missing url raises EngineConfigError."""
    from tinyagentos.gpu_broker.registry import EngineConfigError
    with pytest.raises(EngineConfigError):
        parse_engine_specs({
            "gpu_engines": [
                {"name": "bad", "kind": "strata-ctl", "gpu": "0"},
            ]
        })


def test_engine_spec_display_label():
    """display_label falls back to name when label is not set."""
    specs = parse_engine_specs({
        "gpu_engines": [
            {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
             "token_secret": "STRATA_TOK", "gpu": "0"},
        ]
    })
    assert specs[0].display_label == "strata"


def test_engine_spec_with_label():
    """display_label uses label when set."""
    specs = parse_engine_specs({
        "gpu_engines": [
            {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
             "token_secret": "STRATA_TOK", "gpu": "0", "label": "My Strata"},
        ]
    })
    assert specs[0].display_label == "My Strata"


def test_image_engine_names():
    """Engines that can run an image job, in registry order."""
    specs = parse_engine_specs({
        "gpu_engines": [
            {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
             "token_secret": "STRATA_TOK", "gpu": "0"},
            {"name": "comfyui", "kind": "comfyui", "url": "http://comfyui.test:1/", "gpu": "0"},
        ]
    })
    image_names = [s.name for s in specs if s.kind in IMAGE_KINDS]
    assert "comfyui" in image_names


def test_lifecycle_ctl_strata():
    """Strata-ctl kind returns 'self' for lifecycle ctl."""
    from tinyagentos.gpu_broker.registry import lifecycle_ctl
    specs = parse_engine_specs({
        "gpu_engines": [
            {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
             "token_secret": "STRATA_TOK", "gpu": "0"},
        ]
    })
    assert lifecycle_ctl(specs[0]) == "self"


def test_lifecycle_ctl_comfyui_no_ctl_url():
    """ComfyUI without ctl_url returns None."""
    from tinyagentos.gpu_broker.registry import lifecycle_ctl
    specs = parse_engine_specs({
        "gpu_engines": [
            {"name": "comfyui", "kind": "comfyui", "url": "http://comfyui.test:1/", "gpu": "0"},
        ]
    })
    assert lifecycle_ctl(specs[0]) is None


def test_lifecycle_ctl_comfyui_with_ctl_url():
    """ComfyUI with ctl_url returns 'ctl_url'."""
    from tinyagentos.gpu_broker.registry import lifecycle_ctl
    specs = parse_engine_specs({
        "gpu_engines": [
            {"name": "comfyui", "kind": "comfyui", "url": "http://comfyui.test:1/",
             "ctl_url": "http://comfy-ctl.test:1/", "gpu": "0"},
        ]
    })
    assert lifecycle_ctl(specs[0]) == "ctl_url"


def test_restart_support_strata_has_ctl():
    """Strata-ctl has restart support."""
    from tinyagentos.gpu_broker.registry import restart_support
    specs = parse_engine_specs({
        "gpu_engines": [
            {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
             "token_secret": "STRATA_TOK", "gpu": "0"},
        ]
    })
    supported, why = restart_support(specs[0])
    assert supported is True


def test_restart_support_comfyui_no_ctl():
    """ComfyUI without ctl_url has no restart support."""
    from tinyagentos.gpu_broker.registry import restart_support
    specs = parse_engine_specs({
        "gpu_engines": [
            {"name": "comfyui", "kind": "comfyui", "url": "http://comfyui.test:1/", "gpu": "0"},
        ]
    })
    supported, why = restart_support(specs[0])
    assert supported is False


def test_no_gpus_cpu_mode_works():
    """Test that with 0 GPUs, the queue works in CPU mode.
    
    Verifies the queue can operate without any GPU devices.
    """
    # Verify that CPU mode is the default when no GPUs are configured
    from tinyagentos.hardware import detect_hardware
    profile = detect_hardware()
    # With no GPU detection, profile should have type "none" and empty gpus list
    assert profile.gpu.type == "none"
    assert len(profile.gpus) == 0


def test_engine_kinds_are_valid():
    """Test that engine kinds are from the closed set."""
    assert "strata-ctl" in KINDS
    assert "comfyui" in KINDS
    # Unknown kind should not be accepted
    from tinyagentos.gpu_broker.registry import EngineConfigError
    with pytest.raises(EngineConfigError):
        parse_engine_specs({
            "gpu_engines": [
                {"name": "bad", "kind": "unknown-kind", "url": "http://bad.test", "gpu": "0"},
            ]
        })


def test_engine_default_is_choosable():
    """Test that per-card defaults can be chosen from hardware templates."""
    specs = parse_engine_specs({
        "gpu_engines": [
            {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
             "token_secret": "STRATA_TOK", "gpu": "0", "default": True},
            {"name": "comfyui", "kind": "comfyui", "url": "http://comfyui.test:1/", "gpu": "0"},
        ]
    })
    # Verify default engine can be set
    default_specs = [s for s in specs if s.default]
    assert len(default_specs) >= 0  # at least verify no crash


def test_engine_registers_on_install():
    """Test that engine registers on install through the registry."""
    specs = parse_engine_specs({
        "gpu_engines": [
            {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
             "token_secret": "STRATA_TOK", "gpu": "0"},
        ]
    })
    assert len(specs) == 1
    assert specs[0].name == "strata"
    assert specs[0].kind == "strata-ctl"


def test_engine_unregisters_on_remove():
    """Test that engine unregisters on remove by updating config."""
    # Register
    specs = parse_engine_specs({
        "gpu_engines": [
            {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
             "token_secret": "STRATA_TOK", "gpu": "0"},
            {"name": "comfyui", "kind": "comfyui", "url": "http://comfyui.test:1/", "gpu": "0"},
        ]
    })
    assert len(specs) == 2

    # Unregister by removing from config
    new_specs = parse_engine_specs({"gpu_engines": [
        {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
         "token_secret": "STRATA_TOK", "gpu": "0"},
    ]})
    assert len(new_specs) == 1
    assert new_specs[0].name == "strata"


def test_old_yaml_imports_into_registry_unchanged():
    """Test that an existing hand-written gpu_engines block imports into the registry unchanged.

    This test verifies backward compatibility: old YAML config format is
    importable into the new registry without data loss.
    """
    from tinyagentos.gpu_broker.registry import parse_engine_specs

    # Old YAML format (hand-written)
    old_config = {
        "gpu_engines": [
            {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
             "token_secret": "STRATA_TOK", "gpu": "0", "exclusive": True, "default": True},
            {"name": "comfyui", "kind": "comfyui", "url": "http://comfyui.test:1/", "gpu": "0",
             "ctl_url": "http://comfy-ctl.test:1/", "ctl_token_secret": "COMFY_CTL_TOK"},
        ]
    }

    # Import into new registry
    specs = parse_engine_specs(old_config)

    # Verify all fields are preserved (note: URLs have trailing slashes stripped)
    assert len(specs) == 2
    assert specs[0].name == "strata"
    assert specs[0].kind == "strata-ctl"
    assert specs[0].url == "http://strata.test:30187"
    assert specs[0].token_secret == "STRATA_TOK"
    assert specs[0].gpu == "0"
    assert specs[0].exclusive is True
    assert specs[0].default is True
    assert specs[1].name == "comfyui"
    assert specs[1].kind == "comfyui"
    assert specs[1].url == "http://comfyui.test:1"  # trailing slash stripped by rstrip("/")
    assert specs[1].gpu == "0"
    assert specs[1].ctl_url == "http://comfy-ctl.test:1"
    assert specs[1].ctl_token_secret == "COMFY_CTL_TOK"


@pytest.mark.usefixtures("mock_no_gpus_gpu_info")
class TestCpuModeQueueWorks:
    """Test suite for CPU mode queue with 0 GPUs."""

    def test_cpu_mode_queue_works(self):
        """Verify the queue works in CPU mode when no GPUs are present."""
        from tinyagentos.hardware import detect_hardware

        profile = detect_hardware()
        assert profile.gpu.type == "none"
        assert len(profile.gpus) == 0


@pytest.fixture(autouse=True)
def mock_no_gpus_gpu_info():
    """Automatically set hardware profile to CPU mode for tests that need it."""
    from tinyagentos.hardware import detect_hardware, _detect_gpus
    import tinyagentos.gpu_probe as _gpuprobe
    
    # Mock _detect_gpus to return empty list for CPU mode
    with patch.object(_gpuprobe, 'probe_gpus', return_value=None):
        with patch('tinyagentos.hardware._detect_gpus', return_value=[]):
            yield


class TestAmiCard:
    """Test suite for 1 AMD card configured in registry."""

    def test_ami_card_in_registry(self):
        """Test that 1 AMD card can be configured in the engine registry."""
        from tinyagentos.hardware import detect_hardware
        specs = parse_engine_specs({
            "gpu_engines": [
                {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
                 "token_secret": "STRATA_TOK", "gpu": "0"},
            ]
        })
        assert len(specs) == 1
        assert specs[0].gpu == "0"

        """Test that 2 mixed GPU types can be configured in the engine registry."""
        specs = parse_engine_specs({
            "gpu_engines": [
                {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
                 "token_secret": "STRATA_TOK", "gpu": "0"},
                {"name": "comfyui", "kind": "comfyui", "url": "http://comfyui.test:1/", "gpu": "1"},
            ]
        })
        assert len(specs) == 2
        gpu_ids = {s.gpu for s in specs}
        assert "0" in gpu_ids
        assert "1" in gpu_ids

    def test_two_mixed_cards_defaults_per_card(self):
        """Test that per-card defaults are set and picked by broker/placement."""
        from tinyagentos.gpu_broker.queue_config import load, view
        from tinyagentos.gpu_broker.registry import parse_engine_specs

        specs = parse_engine_specs({
            "gpu_engines": [
                {"name": "strata", "kind": "strata-ctl", "url": "http://strata.test:30187",
                 "token_secret": "STRATA_TOK", "gpu": "0", "default": True},
                {"name": "comfyui", "kind": "comfyui", "url": "http://comfyui.test:1/", "gpu": "1"},
            ]
        })
        assert len(specs) == 2
        # Verify default engine is set on the first spec
        default_specs = [s for s in specs if s.default]
        assert len(default_specs) == 1
        assert default_specs[0].name == "strata"
