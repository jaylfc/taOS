#!/usr/bin/env python3
"""Build ``taos-session-start.pyz``: the part of taOS that serves session starts
inside a container, as one file that needs only the system's Python.

The same source gives the same bytes: sorted, not compressed, a fixed date. The
installer names the checksum of the file, so it has to be possible to repeat it.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_MAIN = "from tinyagentos.coding_start.__main__ import main\nimport sys\nmain(sys.argv[1:])\n"


def build(root: Path = ROOT) -> bytes:
    files = {"__main__.py": _MAIN.encode(), "tinyagentos/__init__.py": b""}
    for path in (root / "tinyagentos/coding_start").glob("*.py"):
        files[f"tinyagentos/coding_start/{path.name}"] = path.read_bytes()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system, info.external_attr = 3, 0o100644 << 16
            z.writestr(info, files[name])
    return out.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    data = build()
    out.write_bytes(data)
    print(hashlib.sha256(data).hexdigest())
