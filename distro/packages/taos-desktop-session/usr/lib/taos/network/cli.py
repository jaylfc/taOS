"""The Python side of /usr/sbin/taos-network. Run through that command, which holds the lock."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import adopt      # noqa: E402
import files      # noqa: E402
import live       # noqa: E402
import ports      # noqa: E402
import proof      # noqa: E402
import takecable  # noqa: E402


def _conf() -> int:
    """NetworkManager's config is written by the shell command, the one place that renders it."""
    return files.run("sh", os.environ.get("TAOS_NETWORK_SELF") or "/usr/sbin/taos-network", "conf",
                     timeout=30)[0]


def main(argv) -> int:
    command, args = argv[0], argv[1:]
    if command == "adopt":
        if args in (["--live"], ["--finish-install"]):
            return live.handover(_conf, args == ["--finish-install"])
        return adopt.adopt(_conf)
    if command in ("port-off", "port-on", "ports-apply"):
        return ports.main(command, args)
    if command == "adopt-verify":
        return proof.verify()
    if command == "adopt-release":
        return adopt.release()
    if command == "undo":
        return proof.undo(args[0] if args else "")
    if command == "parse-cable":
        return takecable.parse_cable(*args)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
