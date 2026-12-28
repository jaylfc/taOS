### Fixed

- Offline model: the first start (model download) now runs as a background job the panel polls, with a pending state, progress and a disabled switch; failures show a plain message with the raw helper text under Details; light-theme warning text and the dark-theme Accept button meet WCAG AA (new `on-accent` and `warning-text` tokens); the panel no longer sticks on Loading under StrictMode; the description no longer uses a double dash.
