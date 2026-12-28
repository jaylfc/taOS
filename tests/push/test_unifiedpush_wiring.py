"""App-wiring tests for the UnifiedPush sender factory (tsk-fl4vcs).

Split out of test_unifiedpush.py to keep that file under the size ratchet;
these three tests cover only how create_app() wires the sender from the
TAOS_UNIFIEDPUSH_DISTRIBUTOR environment variable.
"""

import pytest  # noqa: F401  (kept for parity with the sibling module)


def test_app_wires_http_sender_when_distributor_configured(tmp_path, monkeypatch):
    from tinyagentos.app import create_app
    from tinyagentos.push.unifiedpush import HttpUnifiedPushSender, NullUnifiedPushSender

    monkeypatch.setenv("TAOS_UNIFIEDPUSH_DISTRIBUTOR", "https://push.example.com/distributor")
    configured = create_app(data_dir=tmp_path / "configured")
    sender = configured.state.unifiedpush_sender
    assert isinstance(sender, HttpUnifiedPushSender), type(sender)
    assert not isinstance(sender, NullUnifiedPushSender)
    assert sender.endpoint == "https://push.example.com/distributor"


def test_app_wires_null_sender_when_distributor_unset(tmp_path, monkeypatch):
    from tinyagentos.app import create_app
    from tinyagentos.push.unifiedpush import HttpUnifiedPushSender, NullUnifiedPushSender

    monkeypatch.delenv("TAOS_UNIFIEDPUSH_DISTRIBUTOR", raising=False)
    unconfigured = create_app(data_dir=tmp_path / "unconfigured")
    sender = unconfigured.state.unifiedpush_sender
    assert isinstance(sender, NullUnifiedPushSender), type(sender)
    assert not isinstance(sender, HttpUnifiedPushSender)


def test_app_wires_null_sender_when_distributor_blank(tmp_path, monkeypatch):
    from tinyagentos.app import create_app
    from tinyagentos.push.unifiedpush import NullUnifiedPushSender

    monkeypatch.setenv("TAOS_UNIFIEDPUSH_DISTRIBUTOR", "   ")
    unconfigured = create_app(data_dir=tmp_path / "blank")
    sender = unconfigured.state.unifiedpush_sender
    assert isinstance(sender, NullUnifiedPushSender), type(sender)
