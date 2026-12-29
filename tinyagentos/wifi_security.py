"""802.11 key-management classification for an access point (tsk-57eepc).

NetworkManager reports an AP's security as the ``WpaFlags`` / ``RsnFlags`` bit
masks (NM80211ApSecurityFlags). ``get_wifi`` in ``routes/hardware_wifi.py``
already turns "either mask is nonzero" into ``secured``, but that is true for
802.1X enterprise networks too, and ``wifi_connect`` always offers WPA-PSK --
so the panel prompted for a password on a network that can never join that way.

``key_mgmt`` names the join method the AP actually wants so the UI can refuse
the ones it cannot offer. The bits, highest precedence first:

* ``0x200`` KEY_MGMT_802_1X  -> ``enterprise`` (wins over the others)
* ``0x400`` KEY_MGMT_SAE     -> ``sae`` (when ``0x100`` is not also set)
* ``0x100`` KEY_MGMT_PSK     -> ``psk``
* no flags                   -> ``open``
* any other nonzero value    -> ``psk`` (legacy WPA/WEP, unchanged behaviour)
"""

from __future__ import annotations

KEY_MGMT_802_1X = 0x200
KEY_MGMT_SAE = 0x400
KEY_MGMT_PSK = 0x100


def key_mgmt_from_flags(wpa_flags: int, rsn_flags: int) -> str:
    """Classify an access point's key management from the NM security bits."""
    flags = (wpa_flags or 0) | (rsn_flags or 0)
    if flags & KEY_MGMT_802_1X:
        return "enterprise"
    if flags & KEY_MGMT_SAE and not (flags & KEY_MGMT_PSK):
        return "sae"
    if flags & KEY_MGMT_PSK:
        return "psk"
    if flags == 0:
        return "open"
    return "psk"
