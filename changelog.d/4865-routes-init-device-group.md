### Fixed

- Router wiring: the CSRF-exempt device routers (pairing, voice, state, avatar) now mount from routes/device_group.py, which brings routes/__init__.py back under its file-size baseline. Routes and their order are unchanged.
