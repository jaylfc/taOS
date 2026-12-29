### Security
- Updated dependencies with open advisories. Python (`uv.lock` and the macOS app
  bundle lock `tinyagentos/requirements.lock`): `transformers` 5.25.0
  (CVE-2026-145808; taOS does not run `transformers serve`), `multidict` 6.9.1 and
  `lxml-html-clean` 0.4.7. Packages that must move with `transformers` change too:
  `huggingface-hub` 2.8.0 (a major version), `tokenizers` 0.23.3, `click` 8.5.1.
  Desktop build: `dompurify` 3.5.1, `es-toolkit` 1.54.0, `katex` 0.19.4 and
  `parse5` 8.1.1.
- `pyproject.toml` now requires `transformers` 5.25.0 or newer, so installs that
  update with plain `pip` (no `uv`) and worker updates replace an older copy
  instead of keeping it.
