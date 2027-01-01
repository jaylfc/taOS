#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The update manifest: the one small file CI attests and a desktop verifies before it installs anything.

  update_manifest.py manifest --bundle-dir DIR --repo DIR --commit SHA --build N --deb-version V
      writes DIR/update-manifest.json and renames the session .deb to the name it is published under
  update_manifest.py attestable --repo DIR --commit SHA --event NAME --ref REF
      prints attest=true only for a merge commit pushed to the native branch

A later signature scheme (a post-quantum one) is a second file beside the attestation; which signatures a
desktop requires is decided by the desktop's code, never by this file.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

SCHEME, VERSION = "taos-update-manifest", 1
MAX_CHANGES = 30


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def only(folder, pattern):
    found = sorted(folder.glob(pattern))
    if len(found) != 1:
        sys.exit(f"update_manifest: expected exactly one {pattern} in {folder}, found {len(found)}")
    return found[0]


def plain(markdown):
    """(title, text) of one changelog fragment, without headings or list marks."""
    lines = [line.strip().lstrip("-* ").replace("`", "").replace("**", "")
             for line in markdown.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    body = " ".join(line for line in lines if line)
    title, stop, rest = body.partition(". ")
    return (title + stop.strip())[:160], rest[:400]


def changes(repo, commit):
    """Changelog fragments that arrived with merges that touched native/, newest first."""
    log = git(repo, "log", "-n", "300", "--first-parent", "--diff-merges=first-parent", "--name-status",
              "--format=%x00%H", commit)
    out, seen = [], set()
    for entry in log.split("\x00")[1:]:
        head, *rows = [row for row in entry.splitlines() if row]
        files = [row.split("\t") for row in rows]
        if not any(f[-1].startswith("native/") for f in files):
            continue
        for status, *names in files:
            path = names[-1]
            if status != "A" or not (path.startswith("changelog.d/") and path.endswith(".md")) or path in seen:
                continue
            seen.add(path)
            title, text = plain(git(repo, "show", f"{head}:{path}"))
            if title:
                out.append({"id": Path(path).stem, "title": title, "text": text})
        if len(out) >= MAX_CHANGES:
            break
    return out[:MAX_CHANGES]


def manifest(args):
    folder = Path(args.bundle_dir)
    bundle = only(folder, "taos-native-*-amd64.tar.zst")
    # the same short name publish-native-bundle.sh gives the dated release and its files
    short = git(args.repo, "rev-parse", "--short", args.commit).strip()
    deb = only(folder, "taos-desktop-session_*.deb")
    deb = deb.rename(folder / f"taos-desktop-session-{short}.deb")
    qt = next((line.split("\t")[1] for line in (folder / "manifest.tsv").read_text().splitlines()
               if line.startswith("# qt_version\t")), "")
    out = {
        "scheme": SCHEME, "version": VERSION, "commit": args.commit, "build": args.build,
        "release": f"native-{short}", "qt": qt,
        "bundle": {"name": f"{bundle.name.removesuffix('.tar.zst')}-{short}.tar.zst", "sha256": sha256(bundle),
                   "size": bundle.stat().st_size},
        "session_deb": {"name": deb.name, "sha256": sha256(deb), "version": args.deb_version},
        "changes": changes(args.repo, args.commit),
    }
    (folder / "update-manifest.json").write_text(json.dumps(out, indent=1) + "\n")


def attestable(args):
    parents = git(args.repo, "rev-list", "--parents", "-n", "1", args.commit).split()[1:]
    ok = args.event == "push" and args.ref == "refs/heads/native" and len(parents) >= 2
    print(f"attest={'true' if ok else 'false'}")
    if not ok and args.event == "push" and args.ref == "refs/heads/native":
        # stderr: stdout is the step's output file. Without this a squash merge ends as a green, unsigned build.
        print(f"::warning title=This build is not signed::{args.commit[:9]} is not a merge commit, so no desktop "
              "will be offered it. Merge pull requests to native with a merge commit, not squashed or rebased.",
              file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="verb", required=True)
    one = sub.add_parser("manifest")
    for flag in ("--bundle-dir", "--repo", "--commit", "--deb-version"):
        one.add_argument(flag, required=True)
    one.add_argument("--build", type=int, required=True)
    one.set_defaults(run=manifest)
    two = sub.add_parser("attestable")
    for flag in ("--repo", "--commit", "--event", "--ref"):
        two.add_argument(flag, required=True)
    two.set_defaults(run=attestable)
    args = parser.parse_args(argv)
    args.run(args)


if __name__ == "__main__":
    main()
