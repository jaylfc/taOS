### Added

- FormFactor setter: a per-output override (size class, orientation, safe areas, input type) for the stream engine to apply while a remote device is attached, owned by the caller that set it and reverted by that caller, with live re-layout through the FormFactor changed signal. Not yet wired to the engine; the caller must be authenticated by whatever wires it.
