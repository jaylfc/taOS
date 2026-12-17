### Added

- Native shell pilot: a FormFactor QML singleton, one per output, reporting sizeClass, inputType, orientation, safeAreas and surface so every shell component reads one form-factor source instead of its own width checks; theme v2 layout gains per-sizeClass piece lists; a new check_formfactor lint warns on the in-flight launcher, dock, overview and keyboard-shortcuts QML and fails on new files; headless renders at phone portrait, phone landscape and desktop with desktop pixel-identical.
