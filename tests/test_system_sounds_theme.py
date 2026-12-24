"""The generated sound theme: regenerates byte for byte and meets the format spec."""
import importlib.util
import math
import wave
from pathlib import Path

import numpy as np
import pytest

SOUNDS = Path(__file__).resolve().parent.parent / "native" / "shell" / "sounds"


@pytest.fixture(scope="module")
def gen():
    spec = importlib.util.spec_from_file_location("gen_sounds", SOUNDS / "gen_sounds.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def rendered(gen):
    return gen.render_all()


def test_ten_alerts_and_eight_events(gen, rendered):
    assert len([n for n in rendered if n.startswith("alerts/")]) == 10
    assert len([n for n in rendered if n.startswith("stereo/")]) == 8


def test_committed_files_are_exactly_what_the_script_makes(gen, rendered):
    for name, pcm in rendered.items():
        p = SOUNDS / "theme" / "taos" / (name + ".wav")
        assert p.read_bytes() == gen.wav_bytes(pcm), name


def test_format_length_peak_loudness(gen):
    for p in sorted((SOUNDS / "theme" / "taos").rglob("*.wav")):
        with wave.open(str(p)) as w:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (48000, 1, 2), p
            ms = w.getnframes() / 48000 * 1000
            x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float) / 32768
        assert 60 <= ms <= 600, (p, ms)
        peak = np.max(np.abs(x))
        assert 20 * math.log10(peak) <= -0.95, p
        lufs = gen.loudness_lufs(x)
        # about -16 LUFS; a very peaky sound may sit lower because the peak ceiling wins
        assert -19.5 <= lufs <= -15.0, (p, lufs)


def test_names_are_original_ids():
    ids = {p.stem for p in (SOUNDS / "theme" / "taos" / "alerts").glob("*.wav")}
    assert ids == {"block", "glint", "thump", "droplet", "lowhorn", "twin", "pluck", "chirp", "tap", "handbell"}
