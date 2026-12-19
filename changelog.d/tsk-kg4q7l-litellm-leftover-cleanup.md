### Removed

- LiteLLM leftovers are now cleaned through the update/install path on every device: the litellm and litellm-proxy-extras packages are uninstalled from the taOS venv, data/litellm/ is removed (renamed aside when it holds anything that is not a known generated file), and the litellm_port key is dropped from config.yaml. Each step is idempotent, logs what it removed, and is a no-op on a clean device.
