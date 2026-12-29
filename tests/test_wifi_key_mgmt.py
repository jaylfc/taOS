"""tsk-57eepc: key_mgmt classification per access point in GET /api/hardware/wifi.

Each access point now carries a ``key_mgmt`` field derived from the
NetworkManager WpaFlags/RsnFlags bits. These tests drive the real ``get_wifi``
route through a stubbed busctl and assert the classification: an 802.1X
enterprise AP reports ``enterprise`` (the panel must withhold the WPA-PSK Join),
PSK reports ``psk``, no flags report ``open``, SAE reports ``sae``, and any other
nonzero flag value falls back to ``psk`` (legacy WPA/WEP, unchanged behaviour).

Kept in its own file so the baselined ``tests/test_hardware_wifi.py`` does not
grow; the three existing exact-dict assertions there are updated for the new
field in place.
"""

from __future__ import annotations

import pytest

from tinyagentos.routes import hardware_wifi as hw_routes
from tinyagentos.wifi_security import key_mgmt_from_flags


def _ap_get_all(**props) -> tuple[int, dict]:
    """Build a real busctl --json=short GetAll(AccessPoint) response for one AP."""
    encoded = {}
    for key, val in props.items():
        if isinstance(val, list):
            encoded[key] = {"type": "ay", "data": val}
        elif isinstance(val, bool):
            encoded[key] = {"type": "b", "data": val}
        elif isinstance(val, int):
            encoded[key] = {"type": "u", "data": val}
        else:
            encoded[key] = {"type": "s", "data": val}
    return 0, {"type": "a{sv}", "data": [encoded]}


def _wifi_single_ap_stub(monkeypatch, ssid, wpa_flags, rsn_flags, iface="wlan0"):
    """Stub busctl so get_wifi returns exactly one access point with the given flags."""

    async def fake(*args):
        if args[0] == "get-property" and args[-1] == "WirelessEnabled":
            return 0, True
        if args[0] == "call" and args[-1] == "GetDevices":
            return 0, ["/org/freedesktop/NetworkManager/Devices/2"]
        if args[0] == "get-property" and args[2] == "/org/freedesktop/NetworkManager/Devices/2":
            if args[4] == "DeviceType":
                return 0, 2
            if args[4] == "Interface":
                return 0, iface
            if args[4] == "State":
                return 0, 100
        if (
            args[0] == "get-property"
            and args[2] == "/org/freedesktop/NetworkManager/Devices/2"
            and args[3] == "org.freedesktop.NetworkManager.Device.Wireless"
            and args[4] == "ActiveAccessPoint"
        ):
            return 0, None
        if (
            args[0] == "call"
            and args[2] == "/org/freedesktop/NetworkManager/Devices/2"
            and args[4] == "GetAllAccessPoints"
        ):
            return 0, ["/org/freedesktop/NetworkManager/AccessPoint/10"]
        if (
            args[0] == "call"
            and args[2] == "/org/freedesktop/NetworkManager/AccessPoint/10"
            and args[3] == "org.freedesktop.DBus.Properties"
            and args[4] == "GetAll"
        ):
            return _ap_get_all(
                Ssid=[ord(c) for c in ssid],
                Strength=40,
                Frequency=5180,
                WpaFlags=wpa_flags,
                RsnFlags=rsn_flags,
            )
        raise AssertionError(f"unexpected busctl call: {args}")

    monkeypatch.setattr(hw_routes, "busctl", fake)


@pytest.mark.asyncio
async def test_key_mgmt_enterprise_ap(monkeypatch):
    """RsnFlags 0x200 (KEY_MGMT_802_1X) reports key_mgmt 'enterprise'."""
    _wifi_single_ap_stub(monkeypatch, "corp", 0, 0x200)
    resp = await hw_routes.get_wifi()
    ap = resp["access_points"][0]
    assert ap["key_mgmt"] == "enterprise"
    assert ap["secured"] is True  # unchanged


@pytest.mark.asyncio
async def test_key_mgmt_psk_ap(monkeypatch):
    """RsnFlags 0x100 (KEY_MGMT_PSK) reports key_mgmt 'psk'."""
    _wifi_single_ap_stub(monkeypatch, "home", 0, 0x100)
    resp = await hw_routes.get_wifi()
    assert resp["access_points"][0]["key_mgmt"] == "psk"


@pytest.mark.asyncio
async def test_key_mgmt_open_ap(monkeypatch):
    """No security flags report key_mgmt 'open'."""
    _wifi_single_ap_stub(monkeypatch, "cafe", 0, 0)
    resp = await hw_routes.get_wifi()
    ap = resp["access_points"][0]
    assert ap["key_mgmt"] == "open"
    assert ap["secured"] is False


@pytest.mark.asyncio
async def test_key_mgmt_sae_ap(monkeypatch):
    """RsnFlags 0x400 (KEY_MGMT_SAE) without 0x100 reports key_mgmt 'sae'."""
    _wifi_single_ap_stub(monkeypatch, "wpa3", 0, 0x400)
    resp = await hw_routes.get_wifi()
    assert resp["access_points"][0]["key_mgmt"] == "sae"


@pytest.mark.asyncio
async def test_key_mgmt_legacy_wpa_falls_back_to_psk(monkeypatch):
    """Any other nonzero flag value reports 'psk' (legacy WPA/WEP, unchanged)."""
    _wifi_single_ap_stub(monkeypatch, "old", 0x0040, 0)  # legacy WPA group cipher bit
    resp = await hw_routes.get_wifi()
    assert resp["access_points"][0]["key_mgmt"] == "psk"


@pytest.mark.parametrize("wpa, rsn, wanted", [
    (0, 0x300, "psk"),         # a password works, beside the enterprise sign-in
    (0x100, 0x200, "psk"),
    (0, 0x600, "sae"),
    (0, 0x500, "psk"),         # WPA2 and WPA3 together
    (0, 0x2000, "enterprise"),  # WPA3 Enterprise, 192 bit
    (0, 0x2200 | 0x88, "enterprise"),
    (None, "odd", "open"),     # nothing readable counts as no flags, as before
])
def test_a_network_that_takes_a_password_can_be_joined(wpa, rsn, wanted):
    assert key_mgmt_from_flags(wpa, rsn) == wanted
