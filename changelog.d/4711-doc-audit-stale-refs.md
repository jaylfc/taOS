### Fixed

- Public docs no longer point at the old repo name: install commands and links in the worker README (source install, Android setup), controller-rescue, container-shell-access, fedora-lxc-setup, UPDATE_BREAKAGE_LOG, and catalog-platform-status now use jaylfc/taOS (2026-12-06 audit W3/RB1/RB2/D1/UB1/CS1).
- Setup blocks enter the repo root: getting-started and the worker README say `cd taOS` (the clone dir; pyproject.toml lives at the root), fixing the first-run path (audit G1/W1).
- Runbooks describe the in-process LLM gateway instead of the removed LiteLLM proxy (#3313): framework-swap troubleshooting rows and the agent-archive-restore key steps (audit RB3/RB4).
- The worker README states the current rkllama probe port (7833; 8080 legacy), matching worker/agent.py (audit W2).
