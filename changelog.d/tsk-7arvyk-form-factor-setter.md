### Added

- FormFactor setter: an authenticated, per-output override (size class, orientation, iOS safe areas, touch input type) that the stream engine applies while a remote device is attached, scoped to one output, reverting on detach or engine exit, with live re-layout through the FormFactor changed signal; an unauthenticated or wrong-caller caller is refused.
