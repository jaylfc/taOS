### Fixed

- Settings, Wi-Fi: a company or university network that wants a user name and a certificate (WPA Enterprise, 802.1X) asked for a password that could never work. It now says "Enterprise network, not supported yet" and has no Join. A network that also takes a plain password still has Join.
  - For agents: every access point in `GET /api/hardware/wifi` has `key_mgmt`: `open`, `psk`, `sae` (WPA3) or `enterprise`.
