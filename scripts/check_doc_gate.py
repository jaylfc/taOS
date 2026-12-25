#!/usr/bin/env python3
"""Documentation-drift gate.

Blocks commits/PRs that change feature code without a matching doc update,
unless the change carries an explicit "Docs-Reviewed: <why>" trailer.

The trailer is scoped to the commit that carries it (tsk-2in3dj). In a
`--base` range every non-merge commit is attributed the paths it touched
(renames contribute both names; a merge commit's own diff is skipped, its
parents are gated as ordinary commits), and a rule tripped by a path is
waived only when EVERY commit in the range that touched that path carries a
trailer covering the rule. A trailer on an unrelated or empty commit waives
nothing; a path pushed after the trailer commit is still gated. Satisfaction
by a doc edit stays PR-wide: a fragment or doc in any commit of the range
satisfies the rule. An unscoped trailer covers every rule its commit trips;
`Docs-Reviewed: [rule, rule] <why>` narrows it to the named rules, which is
the only way a squash-shaped single commit can waive one rule and still be
held to the others (a name that matches no rule waives nothing). Multiple
scoped trailers in one commit union their rule names.

Three layers:
  pre-flight  -- (Layer A0) every filesystem location the CONFIG names must
                 resolve in this repo: the token-regex prefix list, the scan
                 targets, and every rule target. A name that does not resolve is
                 dormant config, not a satisfied rule -- it matches nothing,
                 fails nothing, and the gate reports clean for ever (tsk-s73zth).
  invariants  -- deterministic sanity checks (Layer A). Currently: every
                 scripts/, tinyagentos/, docs/, desktop/ path mentioned in the
                 configured doc set actually exists on disk.
  diff-gate   -- path -> doc rule engine (Layer B). A configured rule fires
                 when a *structural* change matches one of its `when_changed`
                 globs. By default added, deleted, renamed, and copied files
                 (status A/D/R/C) are structural; set `on_modify = true` on a
                 rule to also count plain modifications (status M) for that
                 rule. Only ADDED or MODIFIED files (status A/M) can *satisfy*
                 a rule by matching a require_doc glob; a renamed, copied, or
                 deleted require_doc does NOT count.

  A workflow-file modification whose diff changes only `uses: <action>@<ref>`
  pins -- a pure version bump, as a dependency bot produces -- is treated as
  non-structural, so it does not trip the contributor-skill rule on its own.
  Any other changed line in the same file keeps the change substantive,
  regardless of author (the exemption is content-based, not identity-based).

Config lives in docs/doc-gate.toml. Rules are data, not code: add more by
editing the TOML, no changes to this file required.

Usage:
    python scripts/check_doc_gate.py invariants
    python scripts/check_doc_gate.py diff-gate --staged
    python scripts/check_doc_gate.py diff-gate --base origin/dev
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _gitutil import diff_name_status_z, parse_name_status as _parse_name_status, run_git  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = REPO_ROOT / "docs" / "doc-gate.toml"
DEFAULT_TRAILER = "Docs-Reviewed:"

# Exit codes: 0 clean, 1 a doc-gate violation, 2 a CLI/usage error (reserved
# for argparse, never our own code), 3 a config error (broken, missing, or
# unparseable config, or one naming a location this repo does not have).  3 is
# kept off 2 so a typo'd flag is never mistaken for a bad config: a
# misconfigured gate must be distinguishable from both a real
# documentation-drift violation and a usage mistake.  4 is a git infrastructure
# failure (missing ref, network error, shallow clone, etc.) so it is never
# confused with a rule violation.
EXIT_OK = 0
EXIT_VIOLATION = 1
EXIT_CONFIG_ERROR = 3
EXIT_GIT_ERROR = 4

# The repo trees a doc path token can start with, and the one place the list
# lives: the regex below is built from it and Layer A0 resolves every entry, so
# a tree that is renamed away cannot leave the gate matching nothing (the
# failure @taOSmobile-dev's port of this gate hit: the list copied unchanged
# into a repo with neither tinyagentos/ nor desktop/ matched ZERO tokens in
# every doc and printed clean for ever -- tsk-s73zth).
PATH_PREFIXES = ("scripts", "tinyagentos", "docs", "desktop")

# A path-like token: one of the known repo prefixes followed by a run of
# non-whitespace / non-quoting characters. The negative lookbehind stops us
# matching a prefix that is actually embedded inside a larger path (e.g. the
# "tinyagentos/" inside "/home/<user>/tinyagentos/data/" in a deploy-layout
# table), which would otherwise falsely flag deploy-time paths that never
# exist in the repo itself. `-` is in the lookbehind for the same reason:
# home-dir slugs like "-*-tinyagentos/memory/MEMORY.md" embed a repo prefix
# after a hyphen, and the glob `*` sits BEFORE the match so the glob filter
# never sees it. `)` and `]` are excluded from the token body so a markdown
# link's closing bracket ends the token instead of gluing the URL on.
_TOKEN_RE = re.compile(
    r"(?<![\w/-])(?:"
    + "|".join(re.escape(prefix) for prefix in PATH_PREFIXES)
    + r")/[^\s`\"'|)\]]+"
)

# Chars that mark a token as a glob pattern or a <placeholder> rather than a
# concrete repo path -- these are never asserted to exist.
_GLOB_OR_PLACEHOLDER_CHARS = set("*?[]{}<>$~")

# Trailing punctuation that is prose/markdown decoration, not part of the path.
_TRAILING_PUNCT = ".,;:!?)]}'\"`"

# A line-citation suffix: `:123`, `:12-20`, `:1,5-9`, and repeated groups so
# file:line:col (ripgrep, compiler output) collapses in one pass. Applied
# AFTER the trailing-punct strip — the anchor is defeated by a trailing full
# stop or comma otherwise, and citations ending a sentence are the common case.
_LINE_SUFFIX_RE = re.compile(r"(?::[0-9]+(?:-[0-9]+)?(?:,[0-9]+(?:-[0-9]+)?)*)+$")


def _clean_token(raw: str) -> str | None:
    """Normalize a raw regex match into a bare repo-relative path, or None
    if it should be ignored (glob, placeholder, anchor/query fragment)."""
    token = raw
    # "::" is a symbol reference (file.py::function), not part of the path.
    for sep in ("#", "?", "::"):
        if sep in token:
            token = token.split(sep, 1)[0]
    while token and token[-1] in _TRAILING_PUNCT:
        token = token[:-1]
    token = _LINE_SUFFIX_RE.sub("", token)
    if not token:
        return None
    if any(c in _GLOB_OR_PLACEHOLDER_CHARS for c in token):
        return None
    return token


def extract_path_tokens(text: str) -> list[str]:
    """Pull candidate repo-relative path tokens out of doc prose."""
    tokens = []
    for m in _TOKEN_RE.finditer(text):
        cleaned = _clean_token(m.group(0))
        if cleaned:
            tokens.append(cleaned)
    return tokens


def load_config(path: Path) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def _validate_config(config: dict) -> None:
    """Validate the structural shape of a parsed doc-gate config.

    A config that parses as valid TOML but has the wrong shape (e.g.
    ``rules = "not a list"``) is a config error, not a runtime crash: surface
    it as EXIT_CONFIG_ERROR rather than letting it die in the rule loop with
    an AttributeError. Also validates that rule members have correct types
    (name, when_changed, require_doc, hint are strings, when_changed and
    require_doc lists contain only strings, on_modify is boolean). Validates
    that invariants.referenced_paths_scan and ignore_tokens contain only
    strings.
    """
    if not isinstance(config, dict):
        raise ValueError("config root must be a table")
    rules = config.get("rules", [])
    if not isinstance(rules, list):
        raise ValueError("'rules' must be a list of tables")
    for i, rule in enumerate(rules):
        if not isinstance(rule, dict):
            raise ValueError(f"rules[{i}] must be a table")
        # Validate rule members
        if "name" in rule and not isinstance(rule["name"], str):
            raise ValueError(f"rules[{i}].name must be a string")
        if "when_changed" in rule and not isinstance(rule["when_changed"], list):
            raise ValueError(f"rules[{i}].when_changed must be a list")
        elif "when_changed" in rule:
            for j, item in enumerate(rule["when_changed"]):
                if not isinstance(item, str):
                    raise ValueError(f"rules[{i}].when_changed[{j}] must be a string")
        if "require_doc" in rule and not isinstance(rule["require_doc"], list):
            raise ValueError(f"rules[{i}].require_doc must be a list")
        elif "require_doc" in rule:
            for j, item in enumerate(rule["require_doc"]):
                if not isinstance(item, str):
                    raise ValueError(f"rules[{i}].require_doc[{j}] must be a string")
        if "hint" in rule and not isinstance(rule["hint"], str):
            raise ValueError(f"rules[{i}].hint must be a string")
        if "on_modify" in rule and not isinstance(rule["on_modify"], bool):
            raise ValueError(f"rules[{i}].on_modify must be a boolean")
        if "optional_tree" in rule and not isinstance(rule["optional_tree"], str):
            raise ValueError(f"rules[{i}].optional_tree must be a string")
        if "optional_tree" in rule and not rule["optional_tree"]:
            raise ValueError(f"rules[{i}].optional_tree must not be empty")
    gate = config.get("gate", {})
    if not isinstance(gate, dict):
        raise ValueError("'gate' must be a table")
    if "trailer" in gate and not isinstance(gate["trailer"], str):
        raise ValueError("'gate.trailer' must be a string")
    invariants = config.get("invariants", {})
    if not isinstance(invariants, dict):
        raise ValueError("'invariants' must be a table")
    scan = invariants.get("referenced_paths_scan", [])
    if not isinstance(scan, list):
        raise ValueError("'invariants.referenced_paths_scan' must be a list")
    # Validate scan list entries are strings
    for j, item in enumerate(scan):
        if not isinstance(item, str):
            raise ValueError(f"invariants.referenced_paths_scan[{j}] must be a string")
    ignore = invariants.get("ignore_tokens", [])
    if not isinstance(ignore, list):
        raise ValueError("'invariants.ignore_tokens' must be a list")
    # Validate ignore list entries are strings
    for j, item in enumerate(ignore):
        if not isinstance(item, str):
            raise ValueError(f"invariants.ignore_tokens[{j}] must be a string")
    required_sections = invariants.get("required_sections", [])
    if not isinstance(required_sections, list):
        raise ValueError("'invariants.required_sections' must be a list")
    for i, entry in enumerate(required_sections):
        if not isinstance(entry, dict):
            raise ValueError(f"invariants.required_sections[{i}] must be a table")
        if "doc" in entry and not isinstance(entry["doc"], str):
            raise ValueError(f"invariants.required_sections[{i}].doc must be a string")
        if "headings" in entry and not isinstance(entry["headings"], list):
            raise ValueError(f"invariants.required_sections[{i}].headings must be a list")
        elif "headings" in entry:
            for j, item in enumerate(entry["headings"]):
                if not isinstance(item, str):
                    raise ValueError(f"invariants.required_sections[{i}].headings[{j}] must be a string")


# Glob metacharacters, as used by both the pattern resolver and the scan
# expander: an entry carrying one is a pattern, not a concrete path.
_GLOB_CHARS = set("*?[]")

# Directories that hold 10^5 generated files and can never be a doc-gate
# target, skipped when walking the tree to resolve a pattern. VCS and
# dependency metadata, build caches: none is ever named by this config.
_PRUNED_DIRS = frozenset({
    ".git", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    "__pycache__", "node_modules", ".venv",
})


def _literal_prefix(pattern: str) -> str:
    """The leading run of path components of `pattern` that carries no glob
    character: the tree a pattern hangs off. `docs/agent-manual/*.md` ->
    `docs/agent-manual`; `no_such_tree/**` -> `no_such_tree`; `*.md` -> ``."""
    parts: list[str] = []
    for part in pattern.split("/"):
        if any(c in part for c in _GLOB_CHARS):
            break
        parts.append(part)
    return "/".join(parts)


def _matching_files(repo_root: Path, pattern: str) -> list[str]:
    """Every file under the pattern's literal prefix tree whose repo-relative
    path the rule engine's own matcher accepts, so "can this pattern ever
    match" is answered by the same `_glob_match` that decides whether it does.
    """
    root = repo_root / _literal_prefix(pattern)
    if not root.is_dir():
        return []
    matches: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _PRUNED_DIRS]
        for name in filenames:
            rel = (Path(dirpath) / name).relative_to(repo_root).as_posix()
            if _glob_match(rel, pattern):
                matches.append(rel)
    return matches


def _rule_target_resolves(repo_root: Path, pattern: str) -> bool:
    """True when a rule's require_doc names a location that exists. A concrete
    doc must be there (a missing one can never satisfy the rule, which makes
    the rule unsatisfiable rather than dormant); a glob's literal prefix tree
    must be a directory, because a pattern whose whole tree is gone can never
    match, while a pattern that merely matches nothing today
    (`changelog.d/*.md` between releases) is not dormant."""
    if any(c in pattern for c in _GLOB_CHARS):
        return (repo_root / _literal_prefix(pattern)).is_dir()
    return (repo_root / pattern).exists()


def _rule_trigger_resolves(repo_root: Path, pattern: str) -> bool:
    """True when a rule's when_changed names a tree that exists.

    Deliberately the PARENT directory for a concrete path, not the file: a rule
    that names a file the current change set is DELETING must still fire to
    demand its doc update, and by the time the pre-flight runs the file is
    already gone from the working tree. The tree it sits in is the part that
    must not vanish."""
    if any(c in pattern for c in _GLOB_CHARS):
        return (repo_root / _literal_prefix(pattern)).is_dir()
    return (repo_root / pattern).parent.is_dir()


def _optional_tree_missing(repo_root: Path, config: dict, pattern: str) -> bool:
    """True when a rule pattern hangs off a tree the rule declares optional
    (``optional_tree``) and that tree is absent from this checkout.

    The native rules in docs/doc-gate.toml trigger on ``native/**``, a tree
    that exists on the ``native`` branch and not on ``dev``. Layer A0 must
    still fail loudly on a genuinely missing name (tsk-s73zth), so the
    exemption is explicit and per rule: only a pattern whose every glob
    segment starts under the declared tree, with that tree absent, is let
    through. A rule that declares no ``optional_tree`` is never exempt, and
    a pattern that merely happens to contain the tree name is not exempt
    either -- the leading segment has to BE the tree.
    """
    tree = config.get("optional_tree")
    if not isinstance(tree, str) or not tree:
        return False
    if (repo_root / tree).exists():
        return False
    first = pattern.split("/", 1)[0]
    return first == tree


def check_config_targets_resolve(repo_root: Path, config: dict) -> list[str]:
    """Layer A0: every filesystem location the CONFIG names must resolve here.

    A config that names a tree, a scan target or a rule target this repo does
    not have is not a satisfied rule, it is a DORMANT one: it matches nothing,
    it fails nothing, and the gate reports clean for ever. That is not
    hypothetical -- it is how @taOSmobile-dev's port of this gate (A2A 3407,
    their commit 599fdea) went green while measuring nothing, because the
    token-regex prefix list came across unchanged into a repo with neither
    tinyagentos/ nor desktop/. So each kind of name is resolved against the
    working tree and reported BY NAME:

      * every entry of PATH_PREFIXES (the token regex's hardcoded alternation)
        must be a directory, or the referenced-paths scan is blind to that
        tree entirely;
      * every ``invariants.referenced_paths_scan`` entry must resolve to a
        file, and a glob must match at least one, or the scan reads nothing;
      * every ``invariants.required_sections`` doc must be a file;
      * every rule's ``when_changed`` trigger and ``require_doc`` target must
        resolve, or the rule can never fire and never fails.

    Returns one message per offender, all of them, never just the first.
    """
    failures: list[str] = []
    invariants = config.get("invariants", {})

    for prefix in PATH_PREFIXES:
        if not (repo_root / prefix).is_dir():
            failures.append(
                f"token-regex prefix '{prefix}' is not a directory in the repo: "
                "no path token in any scanned doc can start with it"
            )

    for i, entry in enumerate(invariants.get("referenced_paths_scan", [])):
        if any(c in entry for c in _GLOB_CHARS):
            if not _matching_files(repo_root, entry):
                failures.append(
                    f"invariants.referenced_paths_scan[{i}] '{entry}' matches no "
                    "file in the repo, so the scan reads nothing"
                )
        elif not (repo_root / entry).is_file():
            failures.append(
                f"invariants.referenced_paths_scan[{i}] '{entry}' is not a file "
                "in the repo, so the scan reads nothing"
            )

    for i, section in enumerate(invariants.get("required_sections", [])):
        doc = section.get("doc", "")
        if doc and not (repo_root / doc).is_file():
            failures.append(
                f"invariants.required_sections[{i}].doc '{doc}' is not a file in "
                "the repo, so its required headings are never checked"
            )

    for i, rule in enumerate(config.get("rules", [])):
        name = rule.get("name", "?")
        resolvers = (("when_changed", _rule_trigger_resolves),
                     ("require_doc", _rule_target_resolves))
        for field, resolves in resolvers:
            for j, pattern in enumerate(rule.get(field, [])):
                if resolves(repo_root, pattern):
                    continue
                if _optional_tree_missing(repo_root, rule, pattern):
                    continue
                failures.append(
                    f"rules[{i}] ({name}).{field}[{j}] '{pattern}' does not "
                    "resolve in the repo, so the rule can never match anything"
                )
    return failures


def check_referenced_paths(repo_root: Path, files_to_scan: list[str], config: dict) -> list[str]:
    """Layer A: every scripts/tinyagentos/docs/desktop path token mentioned in
    the configured doc set must exist on disk. A scan-target file that itself
    does not exist (e.g. a local-only, gitignored doc) is skipped here rather
    than treated as a failure; Layer A0 is what now stops a CONFIG from naming
    one, before this loop runs.

    Scan entries may be globs (``docs/agent-manual/*.md``) -- expanded against
    the working tree, so a newly added manual page or skill is scanned without
    a config edit. ``invariants.ignore_tokens`` lists tokens that are
    deliberate tombstones (docs that EXPLAIN a file was removed must be able
    to name it without failing the gate forever).
    """
    ignore = set(config.get("invariants", {}).get("ignore_tokens", []))
    expanded: list[str] = []
    for rel in files_to_scan:
        if any(c in rel for c in _GLOB_CHARS):
            expanded.extend(
                sorted(str(p.relative_to(repo_root)) for p in repo_root.glob(rel) if p.is_file())
            )
        else:
            expanded.append(rel)
    failures: list[str] = []
    for rel in expanded:
        doc_path = repo_root / rel
        if not doc_path.is_file():
            continue
        text = doc_path.read_text(encoding="utf-8", errors="ignore")
        for token in extract_path_tokens(text):
            if token in ignore:
                continue
            if not (repo_root / token).exists():
                failures.append(f"{rel} references '{token}' which does not exist in the repo")
    return failures


_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")


def check_required_sections(repo_root: Path, config: dict) -> list[str]:
    """Layer A: every doc listed in ``invariants.required_sections`` must
    contain each of its required headings in the working tree.

    A scan-target file that itself does not exist (e.g. a local-only,
    gitignored doc) is silently skipped rather than treated as a failure.
    """
    failures: list[str] = []
    for entry in config.get("invariants", {}).get("required_sections", []):
        doc_rel = entry.get("doc", "")
        required_headings = entry.get("headings", [])
        doc_path = repo_root / doc_rel
        if not doc_path.is_file():
            continue
        text = doc_path.read_text(encoding="utf-8", errors="ignore")
        found_headings: set[str] = set()
        for line in text.splitlines():
            m = _HEADING_RE.match(line)
            if m:
                found_headings.add(m.group(2).strip())
        for heading in required_headings:
            if heading not in found_headings:
                failures.append(
                    f"{doc_rel} is missing required section: '{heading}'"
                )
    return failures


def check_changelog_fragment_shape(repo_root: Path, config: dict) -> list[str]:
    """Layer A: every ``changelog.d/*.md`` fragment must contain only markdown
    bullets (``- ``), section headings (``### ``), or indented continuation
    lines. Fragments that carry YAML frontmatter (``---`` delimiters or
    ``title:`` keys) are rejected so they cannot leak into ``CHANGELOG.md``
    the way beta.52 did.
    """
    failures: list[str] = []
    fragment_dir = repo_root / "changelog.d"
    if not fragment_dir.is_dir():
        return failures
    for path in sorted(fragment_dir.glob("*.md")):
        rel = str(path.relative_to(repo_root))
        text = path.read_text(encoding="utf-8")
        for raw_line in text.splitlines():
            line = raw_line.rstrip()
            if not line.strip():
                continue
            if line == "---" or line.startswith("title:"):
                failures.append(
                    f"{rel}: fragment contains YAML frontmatter ({line})"
                )
                break
            if not (line.startswith("### ") or line.startswith("- ") or line.startswith(" ")):
                failures.append(
                    f"{rel}: non-blank line is not a bullet or section heading: {line[:60]}"
                )
                break
    return failures


def _glob_match(path: str, pattern: str) -> bool:
    """Path-segment-aware glob match, unlike fnmatch (where `*` crosses `/`).

    `**` matches zero or more path segments (so a trailing `/**` also matches
    the bare parent, e.g. `a/**` matches `a`), a single `*` matches within one
    path segment only (`[^/]*`), `?` matches one non-separator character
    (`[^/]`), and every other character is matched literally.
    """
    regex_parts = []
    i = 0
    length = len(pattern)
    while i < length:
        char = pattern[i]
        if char == "*":
            if i + 1 < length and pattern[i + 1] == "*":
                if i + 2 < length and pattern[i + 2] == "/":
                    regex_parts.append("(?:.*/)?")
                    i += 3
                elif regex_parts and regex_parts[-1] == "/" and i + 2 == length:
                    regex_parts[-1] = "(?:/.*)?"
                    i += 2
                else:
                    regex_parts.append(".*")
                    i += 2
            else:
                regex_parts.append("[^/]*")
                i += 1
        elif char == "?":
            regex_parts.append("[^/]")
            i += 1
        else:
            regex_parts.append(re.escape(char))
            i += 1
    return re.fullmatch("".join(regex_parts), path) is not None


def _match_any(path: str, patterns: list[str]) -> bool:
    return any(_glob_match(path, pat) for pat in patterns)


def _is_test_path(path: str) -> bool:
    """A test file is never a structural feature change (a new app, route,
    etc.), so adding or removing one must not trip a doc-gate structural rule.
    Covers frontend co-located tests and Python test modules (#171)."""
    base = path.rsplit("/", 1)[-1]
    if "/__tests__/" in path or "/tests/" in path:
        return True
    if base.startswith("test_") and base.endswith(".py"):
        return True
    if base.startswith("tst_") and base.endswith(".cpp"):
        return True
    return base.endswith(
        (".test.tsx", ".test.ts", ".test.jsx", ".test.js", ".spec.tsx", ".spec.ts", ".spec.jsx", ".spec.js")
    )


# A `uses:` pin line as it appears in a workflow file, after the diff's leading
# +/- marker has been stripped: optional indent, an optional YAML list marker
# (- or *), then `uses: <owner>/<repo>@<ref>`. The ref excludes whitespace and
# `#` so a trailing comment (e.g. `@<sha>  # v2.6.1`) does not poison the match.
# A `uses:` without an `@<ref>` (a non-pinned or local action) is NOT a pin
# line and keeps the change substantive.
_USES_PIN_LINE = re.compile(r"^\s*[-*]?\s*uses:\s+(?P<target>[^@\s]+)@[^@\s#]+")


def _uses_pin_target(line: str) -> str | None:
    """Return the action TARGET (the text before `@`) of a `uses:` pin line,
    or None when the line is not a pin line at all."""
    m = _USES_PIN_LINE.match(line)
    return m.group("target") if m else None


def _path_diff_is_uses_pin_only(diff_output: str) -> bool:
    """True iff `git diff --unified=0` output is a pure `uses:` pin bump --
    every content line is a `uses: <action>@<ref>` pin AND, within each hunk,
    the removed and added lines name the SAME set of action targets.

    A dependency-bot version bump changes nothing but the `@ref` on existing
    `uses:` lines -- e.g. `uses: actions/checkout@v4` -> `@v5`. Such a change
    does not alter CI behaviour, packaging, or contribution rules, so it must
    not trip the contributor-skill rule even though the file lives under
    `.github/workflows/`.

    Any other changed line -- a new step, an altered `with:` input, a `name:`
    tweak, an environment change -- makes this False, so a substantive workflow
    rewrite still fails the gate without a trailer. Author is irrelevant: a
    human who also changes only pins is exempt, and a bot that rewrites steps
    is not -- the decision is content-based, not identity-based.

    THE TARGETS MUST BE PAIRED, NOT MERELY CLASSIFIED (#2568 review). Both
    sides of

        -        uses: actions/checkout@v4
        +        uses: attacker/checkout@v1

    are syntactically pin lines, so a per-line classifier calls that a version
    bump and hands an attacker-owned action a gate exemption. Comparing the
    removed against the added targets is what makes a swapped action, a newly
    introduced action, or a removed one substantive again. Pairing is per hunk
    so a genuine bump in one hunk cannot vouch for a swap in another.
    """
    hunks: list[tuple[list[str], list[str]]] = [([], [])]
    for line in diff_output.splitlines():
        if line.startswith("@@"):
            hunks.append(([], []))
            continue
        if not line or line[0] not in "+-":
            continue
        # Skip the +++ / --- extended file headers; they are not content.
        if line.startswith(("+++", "---")):
            continue
        target = _uses_pin_target(line[1:])
        if target is None:
            return False
        hunks[-1][0 if line[0] == "-" else 1].append(target)

    for removed, added in hunks:
        if sorted(removed) != sorted(added):
            return False
    return True


def _trailer_scope(line: str, trailer: str) -> tuple[set[str] | None, str] | None:
    """Parse one commit-message line as a trailer.

    Returns None when the line is not a usable trailer (wrong prefix, or no
    non-empty reason after the prefix / after the scope). Otherwise returns
    `(rule_names, why)` where `rule_names` is the set named in a leading
    `[a, b]` scope, or None for an unscoped trailer that covers every rule
    its commit trips. An empty scope `[]` and a scope with no reason after
    it are both rejected, so a trailer cannot be narrowed into vouching for
    nothing while still reading as an override in the log.
    """
    stripped = line.strip()
    if not stripped.startswith(trailer):
        return None
    rest = stripped[len(trailer):].strip()
    if not rest:
        return None
    if rest.startswith("["):
        close = rest.find("]")
        if close < 0:
            return None, rest
        names = {n.strip() for n in rest[1:close].split(",") if n.strip()}
        why = rest[close + 1:].strip()
        if not names or not why:
            return None
        return names, why
    return None, rest


def _commit_waivers(
    commit_messages: list[str], trailer: str
) -> list[set[str] | None | bool]:
    """For each commit message: False when it carries no usable trailer,
    None for an unscoped trailer, or the set of rule names it is scoped to.

    Unscoped trailers (no [scope]) cover every rule. Multiple scoped trailers
    union their rule names: any [a] followed by [b] waives both a and b.
    """
    waivers: list[set[str] | None | bool] = []
    for message in commit_messages:
        collected: set[str] | None = None
        found_unscoped = False
        for line in message.splitlines():
            parsed = _trailer_scope(line, trailer)
            if parsed is None:
                # Not a trailer line at all; skip
                continue
            names, why = parsed
            if names is None:
                # Unscoped trailer: covers all rules
                found_unscoped = True
            else:
                # Scoped trailer: collect rule names
                if collected is None:
                    collected = set(names)
                else:
                    collected |= set(names)
        if found_unscoped:
            waivers.append(None)
        elif collected is None:
            waivers.append(False)
        else:
            waivers.append(collected)
    return waivers


def _waiver_covers(scope: set[str] | None | bool, rule_name: str) -> bool:
    if scope is False:
        return False
    if scope is None:
        return True
    return rule_name in scope


def evaluate_rules(
    changed_status: list[tuple[str, str]],
    commit_messages: list[str],
    config: dict,
    pin_only_paths: set[str] | None = None,
    commit_paths: list[set[str]] | None = None,
    existing_toplevel_dirs: set[str] | None = None,
) -> list[str]:
    """Layer B: run every configured rule against a changeset.

    changed_status: list of (status, path) pairs as from `git diff
    --name-status`, e.g. [("A", "desktop/src/apps/Foo/Foo.tsx"), ("M", "x")].
    By default only status "A" (added) or "D" (deleted) files count as
    structural change for triggering a rule. When a rule sets `on_modify =
    true`, status "M" (plain modification) also counts for that rule.
    Any added or modified file can satisfy a rule if it matches a
    require_doc glob; a deleted require_doc does NOT count. Trigger scope (A/D,
    plus M when on_modify is set) is separate from satisfaction scope (A/M only).
    Test paths are never structural and are always excluded.
    commit_messages: full text of each commit message in range (empty list
    when there is no finalized commit yet, i.e. --staged mode).
    pin_only_paths: paths whose modification changes only `uses:` action pins
    (a dependency-bot version bump); these are not structural and so never
    trigger a rule. Computed by _collect_pin_only_paths from the live diff.
    commit_paths: parallel to commit_messages, the set of paths each commit
    touched (both names of a rename; empty for a merge or an empty commit).
    With it, a trailer waives a rule for a path only when every commit that
    touched the path carries a trailer covering that rule; a path touched by
    no attributed commit is never covered (fail closed). None means the
    caller has no per-commit attribution (a single staged change, or a
    legacy caller): every trailer then covers every path, which is the
    single-commit meaning the commit-msg hook relies on.
    existing_toplevel_dirs: top-level directory names that already existed
    before this change set. When provided, the `apps` rule filters out added
    files inside those directories so that new files in existing apps do not
    trip the rule.
    """
    trailer = get_trailer(config)
    rules = config.get("rules", [])

    if pin_only_paths is None:
        pin_only_paths = set()
    if commit_paths is not None and len(commit_paths) != len(commit_messages):
        raise ValueError(
            f"commit_paths has {len(commit_paths)} entries for "
            f"{len(commit_messages)} commit messages"
        )

    all_paths = [path for status, path in changed_status if status in ("A", "M")]
    waivers = _commit_waivers(commit_messages, trailer)

    def covered(path: str, rule_name: str) -> bool:
        if commit_paths is None:
            return any(_waiver_covers(w, rule_name) for w in waivers)
        touching = [w for w, paths in zip(waivers, commit_paths) if path in paths]
        if not touching:
            return False
        return all(_waiver_covers(w, rule_name) for w in touching)

    failures: list[str] = []
    for rule in rules:
        name = rule.get("name", "?")
        when_changed = rule.get("when_changed", [])
        require_doc = rule.get("require_doc", [])
        hint = rule.get("hint", "")
        on_modify = rule.get("on_modify", False)

        rule_structural_paths = [
            path for status, path in changed_status
            if (status in ("A", "D", "R", "C") or (on_modify and status == "M"))
            and not _is_test_path(path)
            and path not in pin_only_paths
        ]

        triggering = [p for p in rule_structural_paths if _match_any(p, when_changed)]

        if name == "apps" and existing_toplevel_dirs is not None:
            added_paths = {path for status, path in changed_status if status == "A"}
            triggering = [
                p
                for p in triggering
                if p not in added_paths
                or not _is_path_in_existing_app(p, existing_toplevel_dirs)
            ]

        if not triggering:
            continue

        doc_edited = any(_match_any(p, require_doc) for p in all_paths)
        if doc_edited:
            continue

        uncovered = sorted({p for p in triggering if not covered(p, name)})
        if not uncovered:
            continue

        failures.append(
            f"{name} -- {hint} (triggered by: {', '.join(uncovered)}; "
            f"edit one of: {', '.join(require_doc)}, "
            f"or add a 'Docs-Reviewed: <why>' trailer to the commit that changes them)"
        )
    return failures


class GitCommandError(Exception):
    """Raised when a git command fails, so infrastructure failures are
    distinguishable from genuine doc-gate violations."""


def _run_git(args: list[str], ref: str | None = None) -> str:
    try:
        return run_git(args, cwd=REPO_ROOT)
    except subprocess.CalledProcessError:
        msg = f"git {' '.join(args)} failed"
        if ref:
            msg += f" (ref: {ref})"
        raise GitCommandError(msg) from None


def _git_changed_staged() -> list[tuple[str, str]]:
    try:
        return diff_name_status_z(REPO_ROOT, cached=True)
    except subprocess.CalledProcessError:
        raise GitCommandError("git diff --cached --name-status failed") from None


def _git_changed_base(base_ref: str) -> list[tuple[str, str]]:
    try:
        return diff_name_status_z(REPO_ROOT, base_ref=base_ref)
    except subprocess.CalledProcessError:
        raise GitCommandError(
            f"git diff --name-status {base_ref}...HEAD failed (ref: {base_ref})"
        ) from None


def _existing_toplevel_app_dirs(repo_root: Path, base_ref: str | None) -> set[str]:
    """Return top-level app directory names under desktop/src/apps/ that existed
    before the current change set.

    For --base mode, inspects the base commit. For --staged mode, inspects HEAD.
    """
    ref = "HEAD" if base_ref is None else base_ref
    try:
        out = _run_git(["ls-tree", "-r", "--name-only", ref], ref=ref)
    except GitCommandError:
        return set()

    apps_prefix = "desktop/src/apps/"
    existing: set[str] = set()
    for line in out.splitlines():
        path = line.strip()
        if path.startswith(apps_prefix):
            rest = path[len(apps_prefix):]
            parts = rest.split("/")
            if parts:
                existing.add(parts[0])
    return existing


def _is_path_in_existing_app(path: str, existing_dirs: set[str]) -> bool:
    """Return True if the path is inside a top-level app directory that is
    already tracked (i.e., not a new app)."""
    parts = path.split("/")
    if (
        len(parts) >= 5
        and parts[0] == "desktop"
        and parts[1] == "src"
        and parts[2] == "apps"
    ):
        return parts[3] in existing_dirs
    return False


def _git_commit_messages(base_ref: str) -> list[str]:
    out = _run_git(["log", f"{base_ref}..HEAD", "--format=%B%x00"], ref=base_ref)
    return [m for m in out.split("\x00") if m.strip()]


def _git_commit_attribution(base_ref: str) -> list[tuple[str, str, str, set[str]]]:
    """Return (hash, author_name, message_body, touched_paths) for each commit
    in `base_ref..HEAD`, from ONE `git log` call.

    Record layout: %x1e opens each record, %x1f separates hash / author / body
    and closes the body; -z then terminates the commit with NUL and lists the
    commit's paths NUL-terminated (`--name-only`). `--no-renames` makes a
    rename contribute BOTH its old and new name, so attribution never depends
    on whether the net diff detected the rename. A merge commit lists no
    paths (git log's default `--diff-merges=off`), so its own diff is skipped
    and only its parents' commits are attributed, which is what an
    update-branch merge needs. The legacy three-field layout (no trailing
    %x1f, no paths) still parses, with an empty path set.
    """
    out = _run_git(
        ["-c", "core.quotePath=false", "log", f"{base_ref}..HEAD",
         "--format=%x1e%H%x1f%an%x1f%B%x1f", "--name-only", "-z", "--no-renames"],
        ref=base_ref,
    )
    commits: list[tuple[str, str, str, set[str]]] = []
    for record in out.split("\x1e"):
        if not record.strip():
            continue
        fields = record.lstrip("\n").split("\x1f")
        if len(fields) < 3:
            continue
        commit_hash, author, body = fields[0], fields[1], fields[2]
        paths: set[str] = set()
        if len(fields) >= 4:
            tail = fields[3].lstrip("\x00\n")
            paths = {p for p in tail.split("\x00") if p}
        commits.append((commit_hash.strip(), author, body, paths))
    return commits


def _git_commits_with_messages(base_ref: str) -> list[tuple[str, str, str]]:
    """Return (hash, author_name, message_body) for each commit in the range."""
    return [(h, a, b) for h, a, b, _paths in _git_commit_attribution(base_ref)]


def _collect_pin_only_paths(
    changed: list[tuple[str, str]], base_ref: str | None = None
) -> set[str]:
    """Return the subset of MODIFIED (status M) workflow files whose diff
    against `base_ref` changes only `uses: <action>@<ref>` pins.

    When `base_ref` is None the diff is read from the staged index (--cached),
    used by the pre-commit / commit-msg hooks; otherwise it is the
    `<base_ref>...HEAD` range used by CI. Only `.github/workflows/` files are
    inspected: those are the only paths the contributor-skill structural rule
    matches, and a pin-only change is meaningless for `pyproject.toml` or
    `CONTRIBUTING.md`, which are always re-evaluated by the rule.

    A git failure diffing a single path is treated as "not known to be
    pin-only" (that path is skipped), never as a gate failure: a workflow
    change that cannot be inspected is re-evaluated by the rule as-is, which
    is the fail-closed side. Author is never consulted.
    """
    pin_only: set[str] = set()
    range_arg = "--cached" if base_ref is None else f"{base_ref}...HEAD"
    for status, path in changed:
        if status != "M" or not path.startswith(".github/workflows/"):
            continue
        try:
            diff = _run_git(["diff", "--unified=0", range_arg, "--", path], ref=base_ref)
        except GitCommandError:
            continue
        if _path_diff_is_uses_pin_only(diff):
            pin_only.add(path)
    return pin_only


def _log_trailer_usage(commits: list[tuple], trailer: str) -> None:
    """Print a log line for each commit that carries a non-empty trailer.
    Accepts (hash, author, message[, paths]) records; with paths present the
    line also says which files the trailer vouches for, so a trailer on a
    commit that touches nothing is visibly inert in the CI log."""
    for commit in commits:
        commit_hash, author, message = commit[0], commit[1], commit[2]
        paths = commit[3] if len(commit) > 3 else None
        for line in message.splitlines():
            parsed = _trailer_scope(line, trailer)
            if parsed is None:
                continue
            short_hash = commit_hash[:8]
            why = line.strip()[len(trailer):].strip()
            msg = f"doc-gate: trailer override used in {short_hash} by {author}: {why}"
            if paths is not None:
                covers = ", ".join(sorted(paths)) if paths else "no files (inert)"
                msg += f" [covers: {covers}]"
            print(msg)


def get_trailer(config: dict) -> str:
    """Single source of truth for the commit-message trailer prefix, shared
    by the diff-gate check and the hooks (via the print-trailer command)."""
    return config.get("gate", {}).get("trailer", DEFAULT_TRAILER)


def _report(failures: list[str]) -> int:
    if not failures:
        print("doc-gate: clean")
        return EXIT_OK
    for failure in failures:
        print(f"DOC-GATE FAIL: {failure}")
    return EXIT_VIOLATION


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("invariants", help="Run Layer-A deterministic checks")
    sub.add_parser("print-trailer", help="Print the configured commit trailer prefix")

    diff_parser = sub.add_parser("diff-gate", help="Run Layer-B path->doc rule engine")
    group = diff_parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--staged", action="store_true", help="Check the git index (pre-commit)")
    group.add_argument("--base", help="Compare <base>...HEAD (CI / commit-msg)")

    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        _validate_config(config)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError, ValueError) as e:
        print(f"doc-gate: config error: {args.config}: {e}", file=sys.stderr)
        return EXIT_CONFIG_ERROR

    # Layer A0: a config that names a tree, scan target or rule target this
    # repo does not have is dormant config, not a satisfied rule, and it would
    # report clean for ever. Resolve every name it carries BEFORE any check
    # runs, so nothing downstream can be green because it measured nothing.
    # print-trailer is deliberately exempt: it evaluates no rule, and the
    # commit-msg hook reads it with `|| echo 'Docs-Reviewed:'` as a fallback.
    if args.command != "print-trailer":
        unresolvable = check_config_targets_resolve(REPO_ROOT, config)
        if unresolvable:
            for failure in unresolvable:
                print(f"doc-gate: config error: {args.config}: {failure}", file=sys.stderr)
            print(
                f"doc-gate: config error: {args.config}: {len(unresolvable)} "
                "configured name(s) do not resolve in this repo. Fix the config or "
                "restore the path -- a name the repo does not have measures nothing "
                "and would keep reporting clean.",
                file=sys.stderr,
            )
            return EXIT_CONFIG_ERROR

    if args.command == "invariants":
        files_to_scan = config.get("invariants", {}).get("referenced_paths_scan", [])
        failures = check_referenced_paths(REPO_ROOT, files_to_scan, config)
        failures.extend(check_required_sections(REPO_ROOT, config))
        failures.extend(check_changelog_fragment_shape(REPO_ROOT, config))
        return _report(failures)

    if args.command == "print-trailer":
        print(get_trailer(config))
        return 0

    # diff-gate
    try:
        if args.staged:
            changed = _git_changed_staged()
            commit_messages: list[str] = []
            commit_paths: list[set[str]] | None = None
        else:
            changed = _git_changed_base(args.base)
            commits_meta = _git_commit_attribution(args.base)
            commit_messages = [msg for _hash, _author, msg, _paths in commits_meta]
            commit_paths = [paths for _hash, _author, _msg, paths in commits_meta]
            _log_trailer_usage(commits_meta, get_trailer(config))
    except GitCommandError as e:
        print(f"doc-gate: git error: {e}", file=sys.stderr)
        return EXIT_GIT_ERROR

    # A workflow-file change that only bumps `uses:` action pins (a dependabot
    # version bump) is not a contribution-rules change: detect it here, against
    # the live diff, so bot-authored bumps can go green without a trailer that
    # the bot cannot author. Author is NOT consulted -- a substantive edit by
    # any identity is still red.
    pin_only_paths = _collect_pin_only_paths(changed, args.base)

    base_ref = args.base if args.command == "diff-gate" and args.base else None
    existing_toplevel_dirs = _existing_toplevel_app_dirs(REPO_ROOT, base_ref)

    failures = evaluate_rules(
        changed, commit_messages, config,
        pin_only_paths=pin_only_paths, commit_paths=commit_paths,
        existing_toplevel_dirs=existing_toplevel_dirs,
    )
    return _report(failures)


if __name__ == "__main__":
    sys.exit(main())
