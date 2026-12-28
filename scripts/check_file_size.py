#!/usr/bin/env python3
"""File size ratchet gate.

Any .py/.ts/.tsx/.cpp/.h/.qml/.rs file over 500 lines may not grow beyond its
baselined line count. New files over 500 lines fail unless the PR carries a
`Size-Reviewed: <why>` trailer. Files under 500 lines are never checked.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASELINE = Path("docs/file-size-baseline.json")
DEFAULT_LIMIT = 500
EXTENSIONS = {".py", ".ts", ".tsx", ".cpp", ".h", ".qml", ".rs"}
TRAILER_RE = re.compile(r"(?im)^\s*Size-Reviewed:\s*(\S.+?)\s*$")
SKIP_PARTS = {".git", "node_modules", "build", "dist", ".venv", "__pycache__"}


def _run_git(args: list[str], repo_root: Path) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def _changed_files(repo_root: Path, base_ref: str) -> list[str]:
    out = _run_git(["diff", "--name-only", f"{base_ref}...HEAD"], repo_root)
    return [line.strip() for line in out.splitlines() if line.strip()]


def _count_lines(path: Path) -> int:
    # Count physical lines; include final line even without trailing newline.
    text = path.read_text(encoding="utf-8", errors="ignore")
    if not text:
        return 0
    return len(text.splitlines())


def _has_size_reviewed(pr_body: str) -> bool:
    return bool(TRAILER_RE.search(pr_body or ""))


def _load_baseline(baseline_path: Path) -> dict[str, int]:
    if not baseline_path.exists():
        return {}
    data = json.loads(baseline_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("baseline must be a JSON object")
    out: dict[str, int] = {}
    for key, value in data.items():
        if not isinstance(key, str) or not isinstance(value, int):
            raise ValueError("baseline entries must be string -> int")
        out[key] = value
    return out


def _is_source_file(rel: str) -> bool:
    path = Path(rel)
    if path.suffix not in EXTENSIONS:
        return False
    return not any(part in SKIP_PARTS for part in path.parts)


def check_file_sizes(
    *,
    repo_root: Path,
    baseline_path: Path,
    base_ref: str,
    pr_body: str,
    limit: int = DEFAULT_LIMIT,
) -> list[str]:
    baseline = _load_baseline(baseline_path)
    failures: list[str] = []
    trailer_ok = _has_size_reviewed(pr_body)

    for rel in sorted(_changed_files(repo_root, base_ref)):
        if not _is_source_file(rel):
            continue
        path = repo_root / rel
        if not path.is_file():
            continue
        line_count = _count_lines(path)
        if line_count <= limit:
            continue
        base_count = baseline.get(rel)
        if base_count is None:
            if trailer_ok:
                continue
            failures.append(
                f"{rel}: new file is {line_count} lines (>{limit}) and has no baseline entry; "
                "split it or add a 'Size-Reviewed: <why>' trailer"
            )
            continue
        if line_count > base_count:
            failures.append(
                f"{rel}: grew from {base_count} to {line_count} lines (limit baseline {base_count}); "
                "shrink the file or land a refactor before adding more"
            )
    return failures


def build_baseline(repo_root: Path, limit: int = DEFAULT_LIMIT) -> dict[str, int]:
    baseline: dict[str, int] = {}
    for path in sorted(repo_root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(repo_root).as_posix()
        if not _is_source_file(rel):
            continue
        line_count = _count_lines(path)
        if line_count > limit:
            baseline[rel] = line_count
    return baseline


def write_baseline(repo_root: Path, baseline_path: Path, limit: int = DEFAULT_LIMIT) -> dict[str, int]:
    baseline = build_baseline(repo_root, limit=limit)
    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_path.write_text(json.dumps(baseline, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return baseline


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="Base ref, e.g. origin/dev")
    parser.add_argument(
        "--baseline",
        default=str(DEFAULT_BASELINE),
        help="Path to baseline JSON file (default: docs/file-size-baseline.json)",
    )
    parser.add_argument(
        "--pr-body",
        default="",
        help="PR body text (used to detect Size-Reviewed trailer)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"Line-count limit (default: {DEFAULT_LIMIT})",
    )
    parser.add_argument(
        "--repo-root",
        default=str(REPO_ROOT),
        help="Repository root (default: script's repo)",
    )
    parser.add_argument(
        "--write-baseline",
        action="store_true",
        help="Regenerate the baseline file from the current working tree",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    repo_root = Path(args.repo_root)
    baseline_path = Path(args.baseline)
    if not baseline_path.is_absolute():
        baseline_path = repo_root / baseline_path

    if args.write_baseline:
        baseline = write_baseline(repo_root, baseline_path, limit=args.limit)
        print(f"file-size-gate: wrote {len(baseline)} baseline entries to {baseline_path}")
        return 0

    if not args.base:
        print("file-size-gate: --base is required unless --write-baseline is used", file=sys.stderr)
        return 2

    failures = check_file_sizes(
        repo_root=repo_root,
        baseline_path=baseline_path,
        base_ref=args.base,
        pr_body=args.pr_body,
        limit=args.limit,
    )
    if failures:
        print(f"file-size-gate: {len(failures)} violation(s)")
        for failure in failures:
            print(f" - {failure}")
        return 1
    print("file-size-gate: clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
