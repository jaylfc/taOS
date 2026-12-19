### Fixed

- **CLI: taos and taos-gui honor TAOS_PORT and TAOS_DATA_DIR**: main() now resolves the config path via resolve_data_dir() / "config.yaml" and the port via int(os.environ.get("TAOS_PORT", config.server.get("port", 6969))), matching create_app(); gui() resolves the port from TAOS_PORT or the resolved config instead of hardcoding 6969. gui() reads the SPA index path from the monkeypatchable SPA_INDEX constant so tests can stub it under tmp_path instead of writing into the working tree.
