### Added

- GPU queue: a GUI app render (ComfyUI Desktop) becomes a queue job that swaps the resident chat engine off the card instead of OOMing; the app takes a lease on its stored-placement card while it holds VRAM during the render, with no biggest-card default.
