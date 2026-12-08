### Fixed
- app: pass the resolved controller_port (TAOS_PORT override) to enroll_local_worker, OTelEmitter, and MdnsPublisher in lifespan(), so the port advertised to workers, traces, and mDNS matches TAOS_PORT when it overrides config.yaml (tinyagentos/app.py).
