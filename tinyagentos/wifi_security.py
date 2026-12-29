"""How an access point wants to be joined, from NetworkManager's ``WpaFlags`` / ``RsnFlags``
(NM80211ApSecurityFlags). ``wifi_connect`` can offer a password and nothing else, so a network
that also takes a password counts as one of those, whatever else it offers.
"""

from __future__ import annotations

KEY_MGMT_PSK = 0x100
KEY_MGMT_802_1X = 0x200
KEY_MGMT_SAE = 0x400
KEY_MGMT_EAP_SUITE_B_192 = 0x2000  # WPA3 Enterprise, 192 bit


def _bits(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def key_mgmt_from_flags(wpa_flags, rsn_flags) -> str:
    """``open``, ``psk``, ``sae`` or ``enterprise``; anything unknown is ``psk``, as before."""
    flags = _bits(wpa_flags) | _bits(rsn_flags)
    if flags == 0:
        return "open"
    if flags & KEY_MGMT_PSK:
        return "psk"
    if flags & KEY_MGMT_SAE:
        return "sae"
    if flags & (KEY_MGMT_802_1X | KEY_MGMT_EAP_SUITE_B_192):
        return "enterprise"
    return "psk"
