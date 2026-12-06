### Changed

- The dock keeps its gap clear on both sides. A floating dock reserves the strip plus the gap in its exclusive zone, on top of the layer-shell margin the compositor adds, so application windows keep the same gap above the dock (or beside a side one) instead of sitting flush against it. An attached dock still sits flush on its edge and an auto-hiding one still reserves nothing.
