from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

_SPEC = importlib.util.spec_from_file_location(
    "check_file_size",
    REPO_ROOT / "scripts" / "check_file_size.py",
)
_MOD = importlib.util.module_from_spec(_SPEC)
assert _SPEC.loader is not None
_SPEC.loader.exec_module(_MOD)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@test.com")
    _git(repo, "config", "commit.gpgsign", "false")
    _git(repo, "branch", "-M", "main")


def _write(repo: Path, rel: str, content: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _commit_all(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", message)


def _lines(n: int) -> str:
    return "\n".join(f"line {i}" for i in range(n)) + "\n"


class TestCheckFileSize:
    def test_grown_file_over_budget_fails(self, tmp_path: Path):
        repo = tmp_path / "repo"
        _init_repo(repo)
        _write(repo, "pkg/big.py", _lines(600))
        baseline = {"pkg/big.py": 600}
        (repo / "docs").mkdir(parents=True, exist_ok=True)
        (repo / "docs" / "file-size-baseline.json").write_text(
            json.dumps(baseline, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        _commit_all(repo, "base")
        _git(repo, "checkout", "-b", "feature")
        _write(repo, "pkg/big.py", _lines(650))
        _commit_all(repo, "grow file")

        failures = _MOD.check_file_sizes(
            repo_root=repo,
            baseline_path=repo / "docs" / "file-size-baseline.json",
            base_ref="main",
            pr_body="",
        )
        assert any("pkg/big.py" in f for f in failures)

    def test_shrunk_file_passes(self, tmp_path: Path):
        repo = tmp_path / "repo"
        _init_repo(repo)
        _write(repo, "pkg/big.py", _lines(600))
        baseline = {"pkg/big.py": 600}
        (repo / "docs").mkdir(parents=True, exist_ok=True)
        (repo / "docs" / "file-size-baseline.json").write_text(
            json.dumps(baseline, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        _commit_all(repo, "base")
        _git(repo, "checkout", "-b", "feature")
        _write(repo, "pkg/big.py", _lines(550))
        _commit_all(repo, "shrink file")

        failures = _MOD.check_file_sizes(
            repo_root=repo,
            baseline_path=repo / "docs" / "file-size-baseline.json",
            base_ref="main",
            pr_body="",
        )
        assert failures == []

    def test_new_large_file_fails(self, tmp_path: Path):
        repo = tmp_path / "repo"
        _init_repo(repo)
        (repo / "docs").mkdir(parents=True, exist_ok=True)
        (repo / "docs" / "file-size-baseline.json").write_text("{}\n", encoding="utf-8")
        _commit_all(repo, "base")
        _git(repo, "checkout", "-b", "feature")
        _write(repo, "pkg/newbig.py", _lines(520))
        _commit_all(repo, "add big file")

        failures = _MOD.check_file_sizes(
            repo_root=repo,
            baseline_path=repo / "docs" / "file-size-baseline.json",
            base_ref="main",
            pr_body="",
        )
        assert any("pkg/newbig.py" in f for f in failures)

    def test_new_large_file_with_trailer_passes(self, tmp_path: Path):
        repo = tmp_path / "repo"
        _init_repo(repo)
        (repo / "docs").mkdir(parents=True, exist_ok=True)
        (repo / "docs" / "file-size-baseline.json").write_text("{}\n", encoding="utf-8")
        _commit_all(repo, "base")
        _git(repo, "checkout", "-b", "feature")
        _write(repo, "pkg/newbig.py", _lines(520))
        _commit_all(repo, "add big file")

        failures = _MOD.check_file_sizes(
            repo_root=repo,
            baseline_path=repo / "docs" / "file-size-baseline.json",
            base_ref="main",
            pr_body="Size-Reviewed: generated schema snapshot, split tracked separately",
        )
        assert failures == []

    def test_files_under_500_not_checked(self, tmp_path: Path):
        repo = tmp_path / "repo"
        _init_repo(repo)
        (repo / "docs").mkdir(parents=True, exist_ok=True)
        (repo / "docs" / "file-size-baseline.json").write_text("{}\n", encoding="utf-8")
        _commit_all(repo, "base")
        _git(repo, "checkout", "-b", "feature")
        _write(repo, "pkg/small.py", _lines(499))
        _commit_all(repo, "add small file")

        failures = _MOD.check_file_sizes(
            repo_root=repo,
            baseline_path=repo / "docs" / "file-size-baseline.json",
            base_ref="main",
            pr_body="",
        )
        assert failures == []
