### Added

- **Say what an image engine needs**: an engine in `gpu_engines` can carry `memory_mib`, `load_s` and `run_s`, the graphics memory and the seconds one job takes. Until now every picture was taken to need 8 GiB, so a 6 GB card was refused even with a small model. Without these settings nothing changes.
