#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Form factor gate: shell QML must read the FormFactor singleton, not decide
layout from its own size.

Every output gets its own FormFactor (sizeClass, inputType, orientation,
safeAreas, surface). A QML file that decides layout from its own width/height
comparisons, from Screen.width/Screen.height, or from strings such as "phone"
or "mobile" is deciding layout itself instead of reading FormFactor. This
scans the QML under native/apps and native/shell (not tests) for those
violations.

formfactor-baseline.json records the count per file, and marks the in-flight
paths that are being migrated to FormFactor with a "migrate" note; those are
reported but never failed. The gate fails only when a file has MORE than its
baseline (a new file has a baseline of 0, so any hit in a new file fails).

  native/ci/check_formfactor.py            check
  native/ci/check_formfactor.py --update   rewrite the baseline from the tree
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NATIVE = os.path.dirname(HERE)
BASELINE = os.path.join(HERE, "formfactor-baseline.json")
ROOTS = ("apps", "shell")
# In-flight paths being migrated to read FormFactor: reported with a "migrate"
# note, never failed even if they exceed their baseline count.
MIGRATE = {
    "shell/launcher/qml/Launcher.qml",          # shared app menu + pluggable styles
    "shell/dock/qml/Dock.qml",                   # dock window controls
    "shell/overview/qml/OverviewView.qml",       # phone app switcher (PR #4551)
    "shell/overview/qml/HelpView.qml",           # keyboard-shortcuts overlay
}
SKIP_DIRS = {"tests", "build", "node_modules"}

STR = r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\''
# Deciding layout from the output's own size, from the screen size, or from a
# hard-coded form-factor name instead of from FormFactor.
PATTERNS = [
    re.compile(r'\bScreen\.(?:width|height)\b'),
    re.compile(r'\b(width|height)\s*[<>]=?\s*[0-9.]+'),
    re.compile(r'\b(width|height)\s*[<>]=?\s*\b(width|height)\b'),
    re.compile(r'["\'](?:phone|mobile|tablet|desktop)["\']'),
]


def code_of(line):
    """The line without its // comment (a // inside a string is kept)."""
    out, i, q = [], 0, None
    while i < len(line):
        c = line[i]
        if q:
            out.append(c)
            if c == "\\" and i + 1 < len(line):
                out.append(line[i + 1]); i += 1
            elif c == q:
                q = None
        elif c in "\"'":
            q = c; out.append(c)
        elif c == "/" and line[i:i + 2] == "//":
            break
        else:
            out.append(c)
        i += 1
    return "".join(out)


def scan():
    found = {}
    for root in ROOTS:
        for d, dirs, files in os.walk(os.path.join(NATIVE, root)):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
            for f in files:
                if not f.endswith(".qml"):
                    continue
                p = os.path.join(d, f)
                rel = os.path.relpath(p, NATIVE)
                hits = []
                in_block = False
                with open(p, encoding="utf-8") as fh:
                    for n, raw in enumerate(fh, 1):
                        line = raw
                        if in_block:
                            if "*/" not in line:
                                continue
                            line = line.split("*/", 1)[1]; in_block = False
                        if "/*" in line and "*/" not in line.split("/*", 1)[1]:
                            line = line.split("/*", 1)[0]; in_block = True
                        code = code_of(line)
                        # Already reading FormFactor: that is the sanctioned way, not a violation.
                        if "FormFactor" in code:
                            continue
                        if any(r.search(code) for r in PATTERNS):
                            hits.append((n, raw.strip()))
                if hits:
                    found[rel] = hits
    return found


def main():
    found = scan()
    counts = {k: len(v) for k, v in sorted(found.items())}
    if "--update" in sys.argv:
        out = {}
        for rel, n in counts.items():
            out[rel] = {"hits": n, "note": "migrate" if rel in MIGRATE else ""}
        for rel in MIGRATE:
            out.setdefault(rel, {"hits": 0, "note": "migrate"})
        with open(BASELINE, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1, sort_keys=True); fh.write("\n")
        print("baseline written: %d violation(s) in %d file(s)" % (sum(counts.values()), len(counts)))
        return 0
    with open(BASELINE, encoding="utf-8") as fh:
        base = json.load(fh)
    bad, warned = [], []
    for rel, hits in sorted(found.items()):
        entry = base.get(rel, {})
        note = entry.get("note", "") if isinstance(entry, dict) else ""
        if note == "migrate":
            warned.append((rel, hits))
        elif len(hits) > int(entry.get("hits", 0)) if isinstance(entry, dict) else len(hits) > 0:
            bad.append((rel, hits))
    total = sum(counts.values())
    print("form factor: %d own-size layout decision(s) in %d file(s) (baseline %d)" % (total, len(counts), sum(int(v.get("hits", 0)) if isinstance(v, dict) else v for v in base.values())))
    for rel, hits in warned:
        print("  warn: %s (%d) -- migrate: read FormFactor instead of deciding layout from size or a hard-coded name" % (rel, len(hits)))
        for n, txt in hits:
            print("    %s:%d: %s" % (rel, n, txt[:140]))
    if bad:
        print("\nFAIL: new own-size layout decisions. Read FormFactor (sizeClass/inputType/orientation/surface/safeAreas).")
        for rel, hits in bad:
            base_hits = base.get(rel, {})
            bh = base_hits.get("hits", 0) if isinstance(base_hits, dict) else base_hits
            print("  %s: %d now, baseline %d" % (rel, len(hits), bh))
            for n, txt in hits:
                print("    %s:%d: %s" % (rel, n, txt[:140]))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
