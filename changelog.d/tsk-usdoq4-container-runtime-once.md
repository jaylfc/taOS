### Fixed

- `create_app()` no longer configures the container runtime twice: the eager call in the app body (which tests that never enter the lifespan rely on) stays, and the duplicate re-detect inside lifespan is gone; the settings route already re-applies the runtime immediately on change. The FastAPI app now reports the package version (`tinyagentos.__version__`) instead of a hardcoded `0.1.0`, so OpenAPI and version consumers show the real release. Pinned by `tests/test_container_runtime_once.py`.
