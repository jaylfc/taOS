"""taOS #3231: the speech capability labels are the long names from
scheduler/types.py -- "speech-to-text" and "text-to-speech" -- everywhere in
the worker vocabulary.

Acceptance, through the real cluster manager and task router (not just the
catalog dict):

- a registered whisper worker is picked by route_request("speech-to-text");
- route_request("text-to-speech") is still refused by the router guard
  (kokoro answers binary audio; callers must call the worker directly);
- workers that still report the legacy short names ("asr" / "tts") keep
  working during an upgrade: the controller canonicalises legacy labels
  when a worker registers or heartbeats, so routing by the long name
  finds them.
"""
from __future__ import annotations

import httpx
import pytest
from fastapi import HTTPException

from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.router import TaskRouter
from tinyagentos.cluster.worker_protocol import WorkerInfo
from tinyagentos.scheduler.backend_catalog import BACKEND_CAPABILITIES


def _worker(name: str, capabilities, url: str) -> WorkerInfo:
    return WorkerInfo(
        name=name,
        url=url,
        capabilities=list(capabilities),
        load=0.0,
        status="online",
        platform="linux",
    )


def _router(mgr: ClusterManager) -> TaskRouter:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return TaskRouter(cluster=mgr, http_client=client)


@pytest.mark.asyncio
class TestSpeechToTextRouting:
    async def test_route_request_speech_to_text_selects_whisper_worker(self):
        """A whisper worker reporting the catalog's capability set is
        selected by route_request("speech-to-text", ...)."""
        mgr = ClusterManager()
        await mgr.register_worker(
            _worker("whisper-box", sorted(BACKEND_CAPABILITIES["whisper"]),
                    "http://whisper:9000")
        )
        router = _router(mgr)
        data, name = await router.route_request(
            "speech-to-text", "POST", "/v1/audio/transcriptions",
            {"model": "whisper-1"},
        )
        assert name == "whisper-box"
        assert data == {"ok": True}

    async def test_legacy_asr_registration_still_selected(self):
        """A not-yet-upgraded worker that registers with the short name
        "asr" is canonicalised at registration and still selected."""
        mgr = ClusterManager()
        await mgr.register_worker(
            _worker("old-whisper", ["asr"], "http://whisper:9000")
        )
        assert mgr.get_worker("old-whisper").capabilities == ["speech-to-text"]
        router = _router(mgr)
        data, name = await router.route_request(
            "speech-to-text", "POST", "/v1/audio/transcriptions",
            {"model": "whisper-1"},
        )
        assert name == "old-whisper"
        assert data == {"ok": True}

    async def test_legacy_asr_heartbeat_still_selected(self):
        """A not-yet-upgraded worker that heartbeats the short name "asr"
        is canonicalised at heartbeat and still selected."""
        mgr = ClusterManager()
        await mgr.register_worker(
            _worker("old-whisper", ["chat"], "http://whisper:9000")
        )
        assert mgr.heartbeat("old-whisper", capabilities=["asr"]) is True
        assert mgr.get_worker("old-whisper").capabilities == ["speech-to-text"]
        router = _router(mgr)
        data, name = await router.route_request(
            "speech-to-text", "POST", "/v1/audio/transcriptions",
            {"model": "whisper-1"},
        )
        assert name == "old-whisper"
        assert data == {"ok": True}

    async def test_legacy_tts_registration_canonicalised(self):
        """A worker registering with the short name "tts" is stored under
        the long name, so cluster views use one vocabulary."""
        mgr = ClusterManager()
        await mgr.register_worker(
            _worker("old-kokoro", ["tts"], "http://kokoro:8880")
        )
        assert mgr.get_worker("old-kokoro").capabilities == ["text-to-speech"]


@pytest.mark.asyncio
class TestTextToSpeechRefusal:
    async def test_text_to_speech_refused_by_router_guard(self):
        """route_request("text-to-speech") raises 503 with the binary-audio
        reason; the rename must not let TTS slip through under the long
        name."""
        mgr = ClusterManager()
        await mgr.register_worker(
            _worker("kokoro-box", sorted(BACKEND_CAPABILITIES["kokoro"]),
                    "http://kokoro:8880")
        )
        router = _router(mgr)
        with pytest.raises(HTTPException) as exc:
            await router.route_request(
                "text-to-speech", "POST", "/v1/audio/speech", {"text": "hi"},
            )
        assert exc.value.status_code == 503
        assert exc.value.detail == (
            "text-to-speech returns binary audio; call the worker directly"
        )
