### Added
- Cluster deploy route accepts `uninstall-ollama`, `uninstall-llama-cpp`, `uninstall-vllm` and `uninstall-rknpu` (#65), so a backend installed on a worker can be removed through `POST /api/cluster/workers/{name}/deploy`.
  The controller and worker now share one allowlist, and each uninstall is idempotent: an absent backend is a no-op success. Downloaded models are kept.
