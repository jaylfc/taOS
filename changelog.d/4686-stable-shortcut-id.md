### Fixed

- Shortcut registry entries keep a stable id for the lifetime of the component that registered them instead of being rebuilt from `Math.random()` on every render.
