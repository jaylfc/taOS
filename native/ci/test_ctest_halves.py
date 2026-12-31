# SPDX-License-Identifier: AGPL-3.0-or-later
"""ctest-halves.sh with a stand-in ctest: over all shares every test runs exactly once, and nothing is hidden."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("ctest-halves.sh")
WORKFLOW = Path(__file__).parents[2] / ".github/workflows/native.yml"

# Knows only what the script uses: -N lists the tests of a folder, -I 0,0,0,<numbers> runs exactly those.
CTEST = r'''#!/bin/bash
set -u
dir= only= list= left=
while [ $# -gt 0 ]; do case $1 in
  --test-dir) dir=$2; shift ;; -I) only=${2#0,0,0,}; shift ;; -N) list=1 ;; -LE) left=1; shift ;; esac; shift; done
mapfile -t tests < "$dir/tests"
if [ -n "$list" ]; then
  for i in "${!tests[@]}"; do
    [ -n "$left" ] && [[ ${tests[i]} == foundation* ]] && continue
    echo "  Test  #$((i + 1)): ${tests[i]}"
  done
  exit 0
fi
rc=0 n=0
for i in ${only//,/ }; do
  n=$((n + 1)); name=${tests[i-1]}
  echo "$dir $name" >> "$RAN"
  [[ $name == skipped* ]] && continue
  if [[ $name == bad* ]]; then echo "$n/9 Test #$i: $name ...***Failed  0.1 sec"; rc=8
  else echo "$n/9 Test #$i: $name ...   Passed  0.1 sec"; fi
done
exit $rc
'''


class CtestHalves(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / "bin").mkdir()
        fake = self.dir / "bin/ctest"
        fake.write_text(CTEST)
        fake.chmod(0o755)
        self.ran = self.dir / "ran"

    def build(self, name, tests):
        (self.dir / name).mkdir()
        (self.dir / name / "tests").write_text("".join(t + "\n" for t in tests))
        return str(self.dir / name)

    def run_part(self, part, *builds):
        env = {**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "RAN": str(self.ran)}
        env.pop("PART", None)
        if part is not None:
            env["PART"] = part
        return subprocess.run(["bash", str(SCRIPT), *builds], env=env, capture_output=True, text=True, timeout=60)

    def seen(self):
        return sorted(self.ran.read_text().splitlines()) if self.ran.exists() else []

    def test_all_shares_together_run_every_test_once(self):
        for shares in (1, 2, 3, 4):
            with self.subTest(shares=shares):
                self.ran.unlink(missing_ok=True)
                big = self.build(f"big{shares}", [f"t{i}" for i in range(80)])
                small = self.build(f"small{shares}", ["foundation-a", "one", "foundation-b", "two"])
                for k in range(1, shares + 1):
                    done = self.run_part(f"{k}/{shares}", big, small + ":foundation")
                    self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                want = [f"{big} t{i}" for i in range(80)] + [f"{small} one", f"{small} two"]
                self.assertEqual(self.seen(), sorted(want))

    def test_the_shares_are_of_equal_size(self):
        big = self.build("big", [f"t{i}" for i in range(80)])
        sizes = []
        for k in (1, 2, 3):
            self.ran.unlink(missing_ok=True)
            self.run_part(f"{k}/3", big)
            sizes.append(len(self.seen()))
        self.assertEqual(sorted(sizes), [26, 27, 27])

    def test_without_a_share_everything_runs(self):
        big = self.build("big", [f"t{i}" for i in range(7)])
        done = self.run_part(None, big)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(len(self.seen()), 7)
        self.assertIn("tests: 7 of 7 ran", done.stdout)

    def test_a_failure_is_red_only_in_its_share(self):
        big = self.build("big", ["a", "b", "bad", "d"])
        codes = [self.run_part(f"{k}/3", big).returncode for k in (1, 2, 3)]
        self.assertEqual(codes, [0, 0, 1])

    def test_a_test_that_did_not_run_is_red(self):
        done = self.run_part("1/2", self.build("big", ["skipped", "b", "c"]))
        self.assertEqual(done.returncode, 1)
        self.assertIn("not every test ran", done.stderr)

    def test_a_folder_without_tests_is_red_in_every_share(self):
        good, empty = self.build("good", ["a", "b", "c"]), self.build("empty", [])
        for k in (1, 2, 3):
            self.assertEqual(self.run_part(f"{k}/3", good, empty).returncode, 1)

    def test_a_wrong_share_is_refused_and_runs_nothing(self):
        big = self.build("big", ["a", "b"])
        for part in ("0/3", "4/3", "2", "pictures", "1/0", "a/b"):
            with self.subTest(part=part):
                self.assertEqual(self.run_part(part, big).returncode, 2)
        self.assertEqual(self.seen(), [])

    def test_the_workflow_asks_for_every_share(self):
        text = WORKFLOW.read_text()
        parts = [p.strip() for p in re.search(r"^        part: \[(.*)\]$", text, re.M).group(1).split(",")]
        shares = [p for p in parts if p != "pictures"]
        self.assertEqual(shares, [f"{k}/{len(shares)}" for k in range(1, len(shares) + 1)])
        self.assertIn("pictures", parts)
        gate = re.search(r"^  apps:\n(.*?)(?=^  \S)", text, re.M | re.S).group(1)
        for line in ("needs: apps-part", "if: always()", "needs.apps-part.result", '[ "$RESULT" = success ]'):
            self.assertIn(line, gate)


if __name__ == "__main__":
    unittest.main()
