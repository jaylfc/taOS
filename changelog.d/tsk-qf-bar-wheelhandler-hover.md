### Fixed
- The bar renders again: the volume icon's WheelHandler no longer sets a hoverEnabled property that WheelHandler does not have in any Qt release, which made Bar.qml fail to load and blocked every bar screenshot. Hover feedback for the icon still comes from its own BarItem MouseArea.
