### Fixed

- Offloaded synchronous LLM key and budget store calls in `llm_proxy` to worker threads to avoid blocking the asyncio event loop.
