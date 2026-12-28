### Fixed

- **The `taos` and `taos-gui` commands use the port and data folder you set**: with `TAOS_PORT` or `TAOS_DATA_DIR` set, `taos` read the settings from the program folder and ignored the port, and `taos-gui` always opened port 6969. Both now use the configured data folder, and `TAOS_PORT` wins over the port in `config.yaml`, as in the running server.
