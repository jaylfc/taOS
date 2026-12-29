"""Which files of an app package the static security analyzer reads."""
from __future__ import annotations

from pathlib import Path

# Extensions the static security analyzer treats as readable app source. Binary
# assets (images, fonts, wasm) are skipped -- they aren't executable script/
# markup and decoding them as text would either error or waste a scan.
ANALYZABLE_EXTENSIONS = {".html", ".htm", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".css"}


def collect_source_files(app_dir: Path) -> dict[str, str]:
    """Read every analyzable text file under app_dir into a {relpath: content} dict.

    Used to feed the just-extracted package into analyze_app_source(). Paths
    are POSIX-style relative to app_dir so findings read the same way
    regardless of host OS.
    """
    files: dict[str, str] = {}
    for path in sorted(app_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in ANALYZABLE_EXTENSIONS:
            continue
        try:
            # errors="replace" (not "ignore"): dropping invalid bytes could
            # splice two otherwise-separate substrings into a token a
            # detector regex matches on (e.g. the literal name of the JS
            # function that executes a string as code), silently hiding it
            # from the scan below. This file only ever reads app-supplied
            # text into a string for regex scanning -- it never executes it.
            # Replacing invalid bytes with U+FFFD instead breaks such a token
            # apart visibly without ever deleting characters a detector looks
            # for.
            files[path.relative_to(app_dir).as_posix()] = path.read_text(
                encoding="utf-8", errors="replace"
            )
        except OSError:
            continue
    return files
