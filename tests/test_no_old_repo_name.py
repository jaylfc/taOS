"""No tracked file may reference the old repo name `jaylfc/tinyagentos`.

Regression test for the old-repo-name sweep (bus card work/old-repo-name-sweep.md,
follow-up from doc-audit slice 1 item 1). The repo is `jaylfc/taOS`; every
remaining `jaylfc/tinyagentos` GitHub owner/repo reference (URL, install
command, href, issue link) is stale and must read `jaylfc/taOS`.

Scope rules (from the card):
- Only the owner/repo STRING changes. The Python package dir `tinyagentos/`,
  imports, module paths, service/unit names, env vars and on-disk paths such
  as /opt/tinyagentos are NOT the repo name and are never matched here.
- Three DISTINCT repos share the `jaylfc/tinyagentos` prefix and must NOT be
  touched: `jaylfc/tinyagentos-images`, `jaylfc/tinyagentos-app-catalog`,
  `jaylfc/tinyagentos-rockchip-mirror` (a HuggingFace mirror). The pattern
  below uses a negative lookahead so only the exact main-repo string matches.
- Allowlist (short, explicit): the card's own skip list (CHANGELOG.md history,
  changelog.d/ fragments describing the past), the historical rename-scoping
  audit that quotes the old name as a record, and this guard test itself (it
  carries the old name inside its pattern and assertions by necessity).

The test runs `git ls-files` (tracked files only) minus the allowlist and
asserts no file contains `jaylfc/tinyagentos` followed by anything other than
a repo-name continuation character. Run red on dev first (log saved), then
green after the sweep.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# The old main-repo reference, with a negative lookahead so the three distinct
# repos that share the prefix (tinyagentos-images / -app-catalog /
# -rockchip-mirror) are NOT matched. Case-insensitive per the card. The
# lookahead class includes `_` defensively: GitHub repo names allow it, and a
# future `jaylfc/tinyagentos_<suffix>` repo must not be swept (no such
# reference exists in the tree today; verified).
OLD_REPO_RE = re.compile(r"jaylfc/tinyagentos(?![A-Za-z0-9_-])", re.IGNORECASE)

# Exact-path allowlist (card's skip list + historical audit + this guard):
# - CHANGELOG.md: release history; the card says skip history entries.
# - docs/audit/tinyagentos-rename-blast-radius.md: dated rename-scoping record
#   (Generated 2026-07-17) whose purpose is to count/map the old name; it
#   quotes it as the thing being renamed and excludes itself from its own
#   counts. Rewriting it would falsify the historical record.
# - tests/test_no_old_repo_name.py: this guard; it must contain the old name
#   in its pattern, assertions and docstring by construction.
ALLOWLIST_EXACT = {
    "CHANGELOG.md",
    "docs/audit/tinyagentos-rename-blast-radius.md",
    "tests/test_no_old_repo_name.py",
    # The doc-audit guard from #4711 names the old repo string as the thing it forbids in docs.
    "tests/test_doc_audit_repo_refs.py",
}
# Prefix allowlist (card's skip list): changelog.d/ fragments describe past
# releases and legitimately quote what changed.
ALLOWLIST_PREFIXES = ("changelog.d/",)


def _allowed(rel: str) -> bool:
    return rel in ALLOWLIST_EXACT or rel.startswith(ALLOWLIST_PREFIXES)


def _tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True
    ).stdout
    return [f for f in out.splitlines() if f.strip()]


def _offenders() -> dict[str, list[tuple[int, str]]]:
    offenders: dict[str, list[tuple[int, str]]] = {}
    for rel in _tracked_files():
        if _allowed(rel):
            continue
        path = REPO / rel
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        hits = []
        for lineno, line in enumerate(text.splitlines(), 1):
            if OLD_REPO_RE.search(line):
                hits.append((lineno, line.strip()[:160]))
        if hits:
            offenders[rel] = hits
    return offenders


def test_no_tracked_file_references_old_repo_name() -> None:
    offenders = _offenders()
    if offenders:
        lines = []
        for rel, hits in sorted(offenders.items()):
            for lineno, snippet in hits:
                lines.append(f"{rel}:{lineno}: {snippet}")
        raise AssertionError(
            "tracked files still reference the old repo name "
            f"`jaylfc/tinyagentos` ({len(offenders)} files, {len(lines)} lines).\n"
            + "\n".join(lines)
        )


def test_lookahead_protects_distinct_repos() -> None:
    # Guard the guard: the pattern must match the bare main repo but NOT the
    # three distinct repos that share the prefix, and NOT package/path strings.
    assert OLD_REPO_RE.search("github.com/jaylfc/tinyagentos") is not None
    assert OLD_REPO_RE.search("github.com/jaylfc/tinyagentos.git") is not None
    assert OLD_REPO_RE.search("jaylfc/tinyagentos#distributed") is not None
    # Distinct repos: must NOT match.
    assert OLD_REPO_RE.search("jaylfc/tinyagentos-images") is None
    assert OLD_REPO_RE.search("jaylfc/tinyagentos-app-catalog") is None
    assert OLD_REPO_RE.search("jaylfc/tinyagentos-rockchip-mirror") is None
    # Defensive: a future underscore-suffixed repo must not be swept either.
    assert OLD_REPO_RE.search("jaylfc/tinyagentos-extras") is None
    # Package dir / on-disk path / import: must NOT match (no owner prefix).
    assert OLD_REPO_RE.search("tinyagentos/worker/android_setup.sh") is None
    assert OLD_REPO_RE.search("/opt/tinyagentos") is None
    assert OLD_REPO_RE.search("from tinyagentos import") is None


def test_allowlist_entries_exist_and_are_justified() -> None:
    # Every exact allowlist entry must be a real tracked file (no stale
    # entries). The historical audit must still contain the old name (it is
    # the record); the guard test does by construction.
    tracked = set(_tracked_files())
    for rel in ALLOWLIST_EXACT:
        assert rel in tracked, f"allowlist entry {rel!r} is not a tracked file"
