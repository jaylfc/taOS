### Fixed

- The Wi-Fi panel now reports each access point's key management and no longer
  offers the password Join on 802.1X enterprise networks, which cannot be joined
  with a WPA pre-shared key. Enterprise networks show "Enterprise network, not
  supported yet" instead of a Join button. PSK, SAE (WPA3), and open networks are
  unchanged. The backend classifies each access point from the NetworkManager
  WpaFlags/RsnFlags bits into open, psk, sae, or enterprise.
