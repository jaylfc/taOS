"""Wiring of the resolved ``controller_port`` (TAOS_PORT override) into the
startup subscribers: enroll_local_worker, OTelEmitter, MdnsPublisher.

create_app() resolves controller_port from TAOS_PORT (falling back to
config.yaml's port), but enroll_local_worker, OTelEmitter and MdnsPublisher
still re-read config.server.get("port", 6969), so a TAOS_PORT override is not
advertised to workers, traces, or mDNS. This test locks in that the resolved
port reaches all three.
"""

from unittest.mock import patch

from fastapi.testclient import TestClient

from tinyagentos.app import create_app

OVERRIDE_PORT = 17031  # differs from config.yaml's default 6969


def _recording_enroll():
    constructed = {"value": False, "bind_port": None}

    async def _enroll(manager, *, bind_port, hardware=None, backends=None):
        constructed["value"] = True
        constructed["bind_port"] = bind_port

    return _enroll, constructed


def _recording_emitter():
    constructed = {"value": False, "receiver_url": None}

    class _RecordingOTelEmitter:
        def __init__(self, *, receiver_url):
            constructed["value"] = True
            constructed["receiver_url"] = receiver_url

    return _RecordingOTelEmitter, constructed


def _recording_publisher():
    constructed = {"value": False, "port": None}

    class _RecordingMdnsPublisher:
        def __init__(self, *, data_dir, port, **kwargs):
            constructed["value"] = True
            constructed["port"] = port
            self._hostname = "taos.local"

        @property
        def hostname(self):
            return self._hostname

        async def start(self):
            return None

        async def stop(self):
            return None

    return _RecordingMdnsPublisher, constructed


def test_controller_port_wiring_uses_taos_port(monkeypatch, tmp_path):
    """When TAOS_PORT overrides config.yaml, all three startup subscribers
    receive the override port, not config.server.port."""
    monkeypatch.setenv("TAOS_PORT", str(OVERRIDE_PORT))
    monkeypatch.setenv("TAOS_DATA_DIR", str(tmp_path / "data"))

    enroll, enroll_recorded = _recording_enroll()
    emitter, emitter_recorded = _recording_emitter()
    publisher, publisher_recorded = _recording_publisher()

    with (
        patch("tinyagentos.cluster.local_worker.enroll_local_worker", enroll),
        patch("tinyagentos.otel.emitter.OTelEmitter", emitter),
        patch("tinyagentos.services.mdns_publisher.MdnsPublisher", publisher),
    ):
        app = create_app(data_dir=tmp_path / "data", catalog_dir=tmp_path / "catalog")
        with TestClient(app):
            pass

    assert enroll_recorded["value"], "enroll_local_worker was not called in lifespan"
    assert enroll_recorded["bind_port"] == OVERRIDE_PORT, (
        f"enroll_local_worker got bind_port={enroll_recorded['bind_port']!r}, expected {OVERRIDE_PORT}"
    )
    assert emitter_recorded["value"], "OTelEmitter was not constructed in lifespan"
    assert emitter_recorded["receiver_url"] == f"http://localhost:{OVERRIDE_PORT}", (
        f"OTelEmitter got {emitter_recorded['receiver_url']!r}"
    )
    assert publisher_recorded["value"], "MdnsPublisher was not constructed in lifespan"
    assert publisher_recorded["port"] == OVERRIDE_PORT, (
        f"MdnsPublisher got port={publisher_recorded['port']!r}, expected {OVERRIDE_PORT}"
    )
