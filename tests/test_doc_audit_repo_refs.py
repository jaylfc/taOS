"""The public docs fixed by the 2026-12-06 audit must not carry stale refs.

Regression test for the doc-audit fixes card (bus msg 8948, report
work/doc-audit-20261206.md). The audit found, in these files:
- the old repo name `jaylfc/tinyagentos` in install commands and links
  (the repo is `jaylfc/taOS`; GitHub redirects, but the refs are stale);
- `cd tinyagentos` in setup blocks (the clone dir is `taOS`, and the
  install must run from the repo root where pyproject.toml lives);
- LiteLLM wording that presents the removed proxy (#3313) as current,
  where the in-process LLM gateway (`tinyagentos/llm_gateway/`) serves
  chat, embeddings, and the per-agent keys;
- the worker's rkllama probe port (8080 is legacy; current is 7833).

Scope is the audit report's public-doc findings that are disjoint from
the two already-delivered patches: CONTRIBUTING.md/README.md (tsk-uhks7t)
and docs/agent-manual + shipped skills (agent-manual-refresh). The wider
`jaylfc/tinyagentos` blast radius in code/os-build files is tracked
separately (docs/audit/tinyagentos-rename-blast-radius.md).
"""
from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

SLICE_FILES = [
    "docs/getting-started.md",
    "tinyagentos/worker/README.md",
    "docs/runbooks/controller-rescue.md",
    "docs/runbooks/container-shell-access.md",
    "docs/runbooks/framework-swap.md",
    "docs/runbooks/agent-archive-restore.md",
    "docs/deploy/fedora-lxc-setup.md",
    "docs/UPDATE_BREAKAGE_LOG.md",
    "docs/catalog-platform-status.md",
]

STALE_REFS = [
    "jaylfc/tinyagentos",
    "cd tinyagentos",
    "host-side LiteLLM",
    "LiteLLM key",
    "LiteLLM config",
    "rkllama (8080)",
]


def _texts() -> dict[str, str]:
    out = {}
    for rel in SLICE_FILES:
        path = REPO / rel
        assert path.is_file(), f"slice file missing: {rel}"
        out[rel] = path.read_text(encoding="utf-8")
    return out


def test_no_stale_references_remain() -> None:
    texts = _texts()
    offenders = []
    for rel, text in texts.items():
        for i, line in enumerate(text.splitlines(), 1):
            for stale in STALE_REFS:
                if stale in line:
                    offenders.append(f"{rel}:{i}: {stale!r}")
    assert not offenders, "stale doc references remain:\n" + "\n".join(offenders)


def test_install_commands_point_at_the_current_repo() -> None:
    texts = _texts()
    # The worker README's Android install and the rescue runbook's server
    # install must fetch from jaylfc/taOS (raw.githubusercontent.com paths).
    assert "raw.githubusercontent.com/jaylfc/taOS/master/tinyagentos/worker/android_setup.sh" in texts["tinyagentos/worker/README.md"]
    assert "raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-server.sh" in texts["docs/runbooks/controller-rescue.md"]
    assert "raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-worker.sh" in texts["docs/deploy/fedora-lxc-setup.md"]


def test_setup_blocks_enter_the_repo_root() -> None:
    texts = _texts()
    # Cloning taOS.git creates a `taOS` directory; the editable install and
    # any `uv sync` must run from the repo root where pyproject.toml lives.
    assert "cd taOS" in texts["docs/getting-started.md"]
    assert "cd taOS" in texts["tinyagentos/worker/README.md"]


def test_runbooks_describe_the_in_process_gateway() -> None:
    texts = _texts()
    # framework-swap: the deploy-failure and embedding-failure rows must
    # point at the in-process gateway, not a dead host-side proxy.
    swap = texts["docs/runbooks/framework-swap.md"]
    assert "in-process LLM gateway" in swap
    # agent-archive-restore: keys are gateway keys (llm_gateway.auth), not
    # LiteLLM keys.
    archive = texts["docs/runbooks/agent-archive-restore.md"]
    assert "gateway key" in archive


def test_worker_probe_port_is_current() -> None:
    text = (REPO / "tinyagentos/worker/README.md").read_text(encoding="utf-8")
    # agent.py probes rkllama at 7833 first; 8080 is the legacy port.
    assert "rkllama (7833" in text
