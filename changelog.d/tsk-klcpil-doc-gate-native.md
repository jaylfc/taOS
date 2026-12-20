### Added

- The doc gate now covers the native tree and component READMEs: a change under native/<component>/ (source, QML, CMake, Cargo) requires editing that component README or native/README.md, a change to native/Cargo.toml or a crate manifest requires native/README.md, a pyproject.toml dependency or requires-python change requires CONTRIBUTING.md, and a tinyagentos/llm_gateway/ change requires README.md or docs/agent-manual/*. The gate workflow now also runs on PRs to the native branch. (tsk-klcpil).
