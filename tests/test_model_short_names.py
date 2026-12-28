"""Short names for Gemini and Qwen model lights."""
from __future__ import annotations

import pytest

from tinyagentos.activity.models import short_names

pytestmark = pytest.mark.asyncio


async def test_short_name_gemini_family():
    """gemini-<version>-<family>[-<effort>], with or without a maker."""
    assert short_names(["gemini-4-neon-medium"]) == {"gemini-4-neon-medium": "Neon"}
    assert short_names(["gemini-4-neon-high"]) == {"gemini-4-neon-high": "Neon"}
    assert short_names(["gemini-4-helium"]) == {"gemini-4-helium": "Helium"}
    assert short_names(["google/gemini-4-neon"]) == {"google/gemini-4-neon": "Neon"}
    for effort in ("none", "low", "medium", "high", "xhigh", "max"):
        model = f"gemini-4-neon-{effort}"
        assert short_names([model]) == {model: "Neon"}


async def test_short_name_gemini_efforts_together():
    medium, high = "gemini-4-neon-medium", "gemini-4-neon-high"
    made = "google/gemini-4-neon"
    assert short_names([medium, high]) == {medium: "Neon", high: "Neon"}
    assert short_names([made, medium]) == {made: "Neon", medium: "Neon"}


async def test_short_name_neon_beside_two_claude_models():
    assert short_names([
        "gemini-4-neon-medium", "claude-opus-5-6", "claude-opus-5-5-20261001",
    ]) == {
        "gemini-4-neon-medium": "Neon",
        "claude-opus-5-6": "Opus 5.6",
        "claude-opus-5-5-20261001": "Opus 5.5",
    }


async def test_short_name_gemini_pro_stays():
    assert short_names(["gemini-pro"]) == {"gemini-pro": "gemini-pro"}


async def test_short_name_qwen_version():
    long = "qwen4-35b-a3b-ud-iq4_xs-mtp"
    decimal = "qwen3.8-flash-next-iq3_s"
    assert short_names([long]) == {long: "Qwen 4"}
    assert short_names(["qwen4"]) == {"qwen4": "Qwen 4"}
    assert short_names(["qwen/qwen4-32b"]) == {"qwen/qwen4-32b": "Qwen 4"}
    assert short_names([decimal]) == {decimal: "Qwen 3.8"}


async def test_short_name_two_qwen_builds_stay_qwen_4():
    long = "qwen4-35b-a3b-ud-iq4_xs-mtp"
    assert short_names([long, "qwen4"]) == {long: "Qwen 4", "qwen4": "Qwen 4"}
    assert short_names([long, "qwen4", "qwen/qwen4-32b"]) == {
        long: "Qwen 4", "qwen4": "Qwen 4", "qwen/qwen4-32b": "Qwen 4",
    }


async def test_short_name_qwen_max_stays():
    assert short_names(["qwen-max"]) == {"qwen-max": "qwen-max"}


async def test_short_name_gemini_without_a_numbered_version_stays():
    # A plain name is cut at 18 characters, so gemini-flash-latest shows as gemini-flash-lates.
    assert short_names(["gemini-pro-latest"]) == {"gemini-pro-latest": "gemini-pro-latest"}
    assert short_names(["gemini-flash-latest"]) == {"gemini-flash-latest": "gemini-flash-lates"}
    assert short_names(["gemini-pro"]) == {"gemini-pro": "gemini-pro"}


async def test_short_name_gemini_numbered_version_gives_the_family():
    assert short_names(["gemini-3.5-flash"]) == {"gemini-3.5-flash": "Flash"}
