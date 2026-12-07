### Added

- **Kilo is now deployable.** `POST /api/agents/deploy` with `framework=kilo` no longer returns 400 "Unknown framework 'kilo'": the app catalog gains `app-catalog/agents/kilo/manifest.yaml`, and the deployer installs the Kilo CLI via the in-repo `tinyagentos/scripts/install_kilo.sh` (npm `@kilocode/cli`, pinned; `kilo serve` on loopback; taOS SSE bridge wired).

### Changed

- **One framework list: the app catalog is the single source of truth.** `tinyagentos/frameworks.py` FRAMEWORKS (UI metadata) and the catalog (`app-catalog/agents/*/manifest.yaml`, which `POST /api/agents/deploy` validates against) are now pinned together by `tests/test_framework_catalog_parity.py`: every FRAMEWORKS key has a catalog manifest or is a documented non-deployable default (`generic`, `claude_code`, `opencrabs`), and deploy validation accepts every catalog-declared framework.
- **`agent_zero` unified to `agent-zero`.** FRAMEWORKS, the adapter registry (`/api/frameworks`, the deploy-wizard picker source), `docs/upstreams.yml`, and the desktop framework-emoji map now use the catalog id `agent-zero` (was `agent_zero` in those four places; the catalog and skill-compatibility tables already used the hyphen). The adapter module keeps its `agent_zero_adapter.py` filename (Python cannot import hyphenated module names).
