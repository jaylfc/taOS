"""The coding tools a device may start, and the exact flags for each mode.

A mode is offered only when the installed version is one we tried and the flag
with its value is still in the tool's own ``--help``. Every mode is an explicit
flag: without one a tool takes the user's own setting, which may be "no checks".

A tool without modes here is known but not tried yet, so it is never offered.
Before one is added, test what it runs from a folder before the first input.

``python -m tinyagentos.coding_start.catalogue claude-code /path/to/claude``
says whether an installed version still fits.
"""
from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Mode:
    id: str
    name: str
    detail: str
    args: tuple[str, ...]
    needs_pin: bool = False
    # The tool's own one-time question before this mode. The PIN is the yes, and it
    # counts for this one session: nothing is stored in the person's own settings.
    yes: tuple[str, ...] = ()

    @property
    def command(self) -> tuple[str, ...]:
        return self.args + self.yes


@dataclass(frozen=True)
class Harness:
    id: str  # the id in tuiui's store
    name: str
    tested: tuple[str, ...] = ()  # exact versions
    program: str = ""  # the file of one version, below home
    modes: tuple[Mode, ...] = ()
    runs_as: str = ""  # the name it gets when it runs: tuiui knows the tools by it


_ALL = (
    Harness("claude-code", "Claude Code", ("2.1.356", "2.1.357"), ".local/share/claude/versions/{version}", (
        Mode("plan", "Plan", "Looks and plans, changes nothing", ("--permission-mode", "plan")),
        Mode("ask", "Ask", "Asks before each risky step", ("--permission-mode", "manual")),
        Mode("edits", "Accept edits", "Changes files, asks for the rest", ("--permission-mode", "acceptEdits")),
        Mode("auto", "Auto with checks", "Works alone, checks risky steps", ("--permission-mode", "auto")),
        Mode("no-checks", "No checks", "Does everything without asking", ("--dangerously-skip-permissions",), True,
             ("--settings", '{"skipDangerousModePermissionPrompt":true}')),
    ), "claude"),
    Harness("codex", "Codex"),
    Harness("opencode", "OpenCode"),
    Harness("hermes", "Hermes"),
    Harness("kilo-code", "Kilo Code"),
    Harness("antigravity", "Antigravity"),
    Harness("amp-code", "Amp"),
    Harness("grok-build", "Grok Build"),
    Harness("cursor-cli", "Cursor"),
    Harness("pi", "Pi"),
    Harness("command-code", "Command Code"),
    Harness("devin", "Devin"),
    Harness("muse-code", "Muse Code"),
    Harness("github-copilot", "Copilot"),
)
HARNESSES = {h.id: h for h in _ALL}


def mode_of(harness_id: str, mode_id: str) -> Mode | None:
    harness = HARNESSES.get(harness_id)
    return next((m for m in harness.modes if m.id == mode_id), None) if harness else None


_VERSION = re.compile(r"\s*([0-9]+\.[0-9]+\.[0-9]+)(?:\s|$)")
_OPTION = re.compile(r"^ {1,10}-", re.M)


def _version(text: str) -> str:
    found = _VERSION.match(text)
    return found.group(1) if found else ""


def _has_word(text: str, word: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text) is not None


def _in_help(args: tuple[str, ...], help_text: str) -> bool:
    """The flag as an option of its own, and its value in that option's text."""
    starts = [m.start() for m in _OPTION.finditer(help_text)] + [len(help_text)]
    flag, values = args[0], args[1:]
    for start, end in zip(starts, starts[1:]):
        option = help_text[start:end]
        names = re.split(r"\s{2,}", option.strip(), maxsplit=1)[0]
        if _has_word(names, flag):
            return all(_has_word(option, v) for v in values)
    return False


def _missing(mode: Mode, help_text: str) -> str:
    for args in (mode.args, mode.yes[:1]):
        if args and not _in_help(args, help_text):
            return " ".join(args)
    return ""


def offer(harness_id: str, version_text: str, help_text: str) -> tuple[Mode, ...]:
    harness = HARNESSES.get(harness_id)
    if harness is None or _version(version_text) not in harness.tested:
        return ()
    return tuple(m for m in harness.modes if not _missing(m, help_text))


def report(harness_id: str, version_text: str, help_text: str) -> list[str]:
    """What no longer fits. Empty: nothing to do."""
    harness = HARNESSES[harness_id]
    version = _version(version_text)
    found = []
    if version not in harness.tested:
        tested = ", ".join(harness.tested) or "none"
        found.append(f"version {version or 'unknown'} is not tested (tested: {tested})")
    found += [f"mode {m.id}: {what} is not in --help" for m in harness.modes if (what := _missing(m, help_text))]
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in HARNESSES or not argv[1].startswith("/"):
        print("usage: catalogue <id> </absolute/path/to/program>", file=sys.stderr)
        return 2

    def ask(flag: str) -> str:
        return subprocess.run([argv[1], flag], capture_output=True, text=True, timeout=30, check=True).stdout

    found = report(argv[0], ask("--version"), ask("--help"))
    print("\n".join(found) or "fits")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
