### Fixed
- LXC installer: await the async PCI GPU check when validating gpu_pci_addresses, import AppConfig at module scope, and pass lifecycle/AppConfig through the store install route so openai-compatible LLM services register their real proxy URL in config.backends
