### Fixed

- CONTRIBUTING.md contributor setup: clone into the repo root (`cd taOS`), sync the dev group (`uv sync --group dev`), and state the Python 3.11 floor from pyproject.toml; the old block entered `tinyagentos/` (no pyproject.toml there) and omitted the test tooling. README.md no longer describes the removed LiteLLM proxy as a current component: the LLM sections now describe the in-process OpenAI-compatible LLM gateway (#3313).
