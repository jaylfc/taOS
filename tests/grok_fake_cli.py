"""A stand-in ``grok`` binary for the Grok Build tests.

The stub records what the real CLI would see (argv, environment, working
directory, the prompt file's text and stdin) next to itself and prints the
reply the test asks for. The shapes come from grok 1.0.112:

* ``ERROR_NOT_SIGNED_IN`` is the exact stdout line the real binary printed
  for ``grok -p hello --output-format json`` with no login and no key
  (exit 1, plus an ``Error: ...`` line on stderr).
* ``ok_json`` follows the ``--output-format json`` object documented in the
  CLI's own headless docs (``text``, ``sessionId``, ``result``,
  ``session_id``, ``is_error``). It is pretty-printed on purpose: the docs
  show the object across several lines.
"""
from __future__ import annotations

import json
from pathlib import Path

ERROR_NOT_SIGNED_IN = (
    '{"type":"error","message":"Not signed in. To authenticate without a browser, run:\\n'
    '  grok login --device-code\\n\\nAlternatively, set the XAI_API_KEY environment variable '
    'or run `grok login` on a machine with a browser."}'
)


def ok_json(text: str = "pong", session_id: str = "ses-grok-1") -> str:
    return json.dumps({
        "type": "result", "subtype": "success", "is_error": False,
        "text": text, "result": text, "stopReason": "end_turn",
        "sessionId": session_id, "session_id": session_id,
        "requestId": "req-1", "request_id": "req-1",
    }, indent=2)


def write_stub(directory: Path, stdout: str, *, rc: int = 0, stderr: str = "",
               sleep: float = 0) -> str:
    """Write an executable fake grok into *directory*; return its path."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "reply.out").write_text(stdout)
    (directory / "reply.err").write_text(stderr)
    body = f"""#!/bin/bash
d="$(dirname "$0")"
printf '%s\\n' "$@" > "$d/dump.argv"
env > "$d/dump.env"
pwd > "$d/dump.cwd"
[ -t 0 ] && echo tty > "$d/dump.stdin" || cat > "$d/dump.stdin"
prev=""
for a in "$@"; do
  if [ "$prev" = "--prompt-file" ]; then cat "$a" > "$d/dump.prompt"; stat -c %a "$a" > "$d/dump.prompt_mode"; fi
  prev="$a"
done
sleep {sleep}
cat "$d/reply.out"
cat "$d/reply.err" >&2
exit {rc}
"""
    path = directory / "grok"
    path.write_text(body)
    path.chmod(0o755)
    return str(path)


def dumped_argv(directory: Path) -> list[str]:
    return (directory / "dump.argv").read_text().split("\n")[:-1]


def dumped_env(directory: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in (directory / "dump.env").read_text().splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out
