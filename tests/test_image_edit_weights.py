"""Image-edit service: pinned weights, hash check and resumable download."""

from __future__ import annotations

import hashlib
import urllib.error
from pathlib import Path

import pytest

# Importing the helpers puts services/image-edit on sys.path, so it comes first.
from image_edit_helper import make_settings

from image_edit import weights as weights_mod
from image_edit.config import Settings


def test_verify_file_compares_sha256(tmp_path):
    blob = tmp_path / "weights.onnx"
    blob.write_bytes(b"fake weights")
    digest = hashlib.sha256(b"fake weights").hexdigest()
    assert weights_mod.verify_file(blob, digest) is True
    assert weights_mod.verify_file(blob, "0" * 64) is False
    assert weights_mod.verify_file(tmp_path / "absent.onnx", digest) is False


class _FakeResponse:
    """Minimal stand-in for the object urllib.request.urlopen returns."""

    def __init__(self, data: bytes, status: int = 200):
        self._data = data
        self.status = status
        self.headers = {}

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            chunk, self._data = self._data, b""
            return chunk
        chunk, self._data = self._data[:size], self._data[size:]
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _tiny_weights(tmp_path: Path, monkeypatch, content: bytes) -> Settings:
    digest = hashlib.sha256(content).hexdigest()
    monkeypatch.setattr(
        weights_mod,
        "LAMA",
        weights_mod.WeightsFile(
            filename="tiny.onnx",
            url="https://example.invalid/tiny.onnx",
            sha256=digest,
            size=len(content),
            license="Apache-2.0",
            license_class="permissive",
        ),
    )
    return make_settings(tmp_path)


def test_ensure_weights_downloads_and_verifies(tmp_path, monkeypatch):
    content = b"tiny fake onnx weights" * 16
    settings = _tiny_weights(tmp_path, monkeypatch, content)
    monkeypatch.setattr(
        weights_mod.urllib.request, "urlopen", lambda req, timeout=None: _FakeResponse(content)
    )
    path = weights_mod.ensure_weights(settings)
    assert path.read_bytes() == content


def test_ensure_weights_resumes_partial_download(tmp_path, monkeypatch):
    content = bytes(range(256)) * 8
    settings = _tiny_weights(tmp_path, monkeypatch, content)
    seen_ranges = []

    def fake_urlopen(req, timeout=None):
        range_header = req.headers.get("Range")
        seen_ranges.append(range_header)
        start = int(range_header.split("=")[1].split("-")[0]) if range_header else 0
        return _FakeResponse(content[start:], status=206 if start else 200)

    monkeypatch.setattr(weights_mod.urllib.request, "urlopen", fake_urlopen)
    partial = settings.model_dir / "tiny.onnx.part"
    partial.parent.mkdir(parents=True, exist_ok=True)
    partial.write_bytes(content[:100])
    path = weights_mod.ensure_weights(settings)
    assert seen_ranges == ["bytes=100-"]
    assert path.read_bytes() == content


def test_ensure_weights_rejects_hash_mismatch(tmp_path, monkeypatch):
    settings = _tiny_weights(tmp_path, monkeypatch, b"the real weights")
    monkeypatch.setattr(
        weights_mod.urllib.request, "urlopen", lambda req, timeout=None: _FakeResponse(b"corrupted bytes")
    )
    with pytest.raises(weights_mod.WeightsError):
        weights_mod.ensure_weights(settings)
    # A corrupt download must never be left where a load would find it.
    assert not (settings.model_dir / "tiny.onnx").exists()


def test_ensure_weights_uses_verified_file_without_downloading(tmp_path, monkeypatch):
    content = b"already here"
    settings = _tiny_weights(tmp_path, monkeypatch, content)
    target = settings.model_dir / "tiny.onnx"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)

    def forbidden_urlopen(req, timeout=None):
        raise AssertionError("download attempted despite a verified local file")

    monkeypatch.setattr(weights_mod.urllib.request, "urlopen", forbidden_urlopen)
    assert weights_mod.ensure_weights(settings) == target


def test_weights_url_is_pinned_to_a_commit_id():
    assert "/resolve/main/" not in weights_mod.LAMA.url
    assert "c3c0c9e468934d62e79c329e35d82dd09ff8c444" in weights_mod.LAMA.url


def test_ensure_weights_recovers_a_completed_part_file(tmp_path, monkeypatch):
    content = b"completed before the crash" * 8
    settings = _tiny_weights(tmp_path, monkeypatch, content)
    part = settings.model_dir / "tiny.onnx.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(content)

    def forbidden_urlopen(req, timeout=None):
        raise AssertionError("download attempted despite a complete .part file")

    monkeypatch.setattr(weights_mod.urllib.request, "urlopen", forbidden_urlopen)
    path = weights_mod.ensure_weights(settings)
    assert path.read_bytes() == content
    assert not part.exists()


def test_ensure_weights_restarts_after_a_416_for_a_stale_part(tmp_path, monkeypatch):
    content = b"the real weights"
    settings = _tiny_weights(tmp_path, monkeypatch, content)
    part = settings.model_dir / "tiny.onnx.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(b"stale")
    calls = []

    def fake_urlopen(req, timeout=None):
        calls.append(req.headers.get("Range"))
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                url="https://example.invalid/tiny.onnx",
                code=416,
                msg="range not satisfiable",
                hdrs=None,
                fp=None,
            )
        return _FakeResponse(content)

    monkeypatch.setattr(weights_mod.urllib.request, "urlopen", fake_urlopen)
    path = weights_mod.ensure_weights(settings)
    assert path.read_bytes() == content
    assert calls == ["bytes=5-", None]


def test_ensure_weights_for_one_model_does_not_block_another(tmp_path, monkeypatch):
    """The startup background fetch of one model's weights must not
    block another model whose weights are already cached: the weights
    lock is per file, not per directory (CodeRabbit review on PR
    #5267)."""
    import threading

    lama_content = b"cached lama weights"
    settings = _tiny_weights(tmp_path, monkeypatch, lama_content)
    settings.model_dir.mkdir(parents=True, exist_ok=True)
    (settings.model_dir / "tiny.onnx").write_bytes(lama_content)

    other_content = b"other model weights"
    other = weights_mod.WeightsFile(
        filename="other.onnx",
        url="https://example.invalid/other.onnx",
        sha256=hashlib.sha256(other_content).hexdigest(),
        size=len(other_content),
        license="Apache-2.0",
        license_class="permissive",
    )
    entered = threading.Event()
    release = threading.Event()

    def blocking_download(weights, part_path):
        if weights.filename == "other.onnx":
            entered.set()
            release.wait(timeout=30)
            part_path.write_bytes(other_content)

    monkeypatch.setattr(weights_mod, "_download", blocking_download)
    fetch = threading.Thread(
        target=weights_mod.ensure_weights, args=(settings, other), daemon=True
    )
    fetch.start()
    assert entered.wait(timeout=10), "the other model's download never started"
    try:
        done = threading.Event()
        result = {}

        def check_cached():
            result["path"] = weights_mod.ensure_weights(settings)
            done.set()

        checker = threading.Thread(target=check_cached, daemon=True)
        checker.start()
        assert done.wait(timeout=5), (
            "checking the cached weights blocked behind another model's download"
        )
        assert result["path"].read_bytes() == lama_content
    finally:
        release.set()
        fetch.join(timeout=10)
