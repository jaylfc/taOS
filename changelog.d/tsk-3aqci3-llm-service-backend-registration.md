### Added
- Install-time backend registration for LLM service apps (lifecycle.backend_type: openai-compatible) in config.backends with real allocated proxy URL
- Backend unregistration on uninstall
- Scheduler resource class declaration (gpu-cuda-<n> per GPU card) for cluster GPU accounting
- Configurable proxy device bind address (127.0.0.1, tailnet IP, or 0.0.0.0) via install.proxy_bind_address
- Lifecycle health check (GET /v1/models or custom health_path) with configurable startup_timeout_seconds for cold starts
- Manifest schema fields: lifecycle.backend_type, lifecycle.health_path, lifecycle.startup_timeout_seconds, install.proxy_bind_address
