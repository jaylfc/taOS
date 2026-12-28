### Fixed

- **The `taos` and `taos-gui` commands use the port and data folder you set**: with `TAOS_PORT` or `TAOS_DATA_DIR` set, `taos` read the settings from the program folder and ignored the port, and `taos-gui` always opened port 6969. Both now use the configured data folder, and `TAOS_PORT` wins over the port in `config.yaml`, as in the running server.
- **The port in `config.yaml` also counts on a first run and when only `TAOS_HOST` is set**: on a first run the controller listened on 6969 even if the example settings named another port, and with only `TAOS_HOST` set it ignored the configured port while still advertising it. `taos-gui` no longer needs write access to the data folder, and the safety check of `taos reset` looks at the same port.
