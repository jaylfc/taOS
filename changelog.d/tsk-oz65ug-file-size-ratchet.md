### Added
- Added a file-size ratchet gate (`scripts/check_file_size.py`, `docs/file-size-baseline.json`, `.github/workflows/file-size-gate.yml`) that blocks PRs when source files over 500 lines grow past their baselined size; new oversized files require a `Size-Reviewed:` trailer.
