# SPDX-License-Identifier: AGPL-3.0-or-later
"""The fake lists controller keeps one test's late write out of the next test.

A write held by hold_write_ms can outlive the test that sent it. The next test
reseeds and gets the same ids, so the late write must change nothing.
"""
import sys
import threading
import time
import unittest

import fake_lists

BASE = "/api/projects/prj-taos/lists"
LIST = BASE + "/lst-0001"


class Handler:
    status = None

    def send_json(self, _body, status=200):
        self.status = status


def seeded(hold_ms=0):
    fake_lists.control({"lists": {
        "seed": True, "add_lists": [{"title": "Queue"}],
        "add_entries": [{"list": "Queue", "text": "Kept"}], "hold_write_ms": hold_ms}})


def state():
    return ({k: v["title"] for k, v in fake_lists.L["lists"].items()},
            {k: (v["text"], v["done"]) for k, v in fake_lists.L["entries"].items()})


class HeldWriteAndReseed(unittest.TestCase):
    def test_a_held_write_changes_nothing_after_a_reseed(self):
        writes = [("POST", BASE, {"title": "Late"}),
                  ("PATCH", LIST, {"title": "Late"}),
                  ("DELETE", LIST, {}),
                  ("POST", LIST + "/entries", {"text": "Late"}),
                  ("PATCH", LIST + "/entries/ent-0001", {"done": True})]
        for verb, path, body in writes:
            with self.subTest(verb=verb, path=path):
                seeded(hold_ms=200)
                h = Handler()
                t = threading.Thread(target=fake_lists.handle, args=(h, verb, path, {}, body))
                t.start()
                deadline = time.time() + 5
                while not fake_lists.stats()["list_reqs"] and time.time() < deadline:
                    time.sleep(0.005)
                seeded()
                want = state()
                t.join()
                self.assertEqual(state(), want)
                self.assertEqual(h.status, 410)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    unittest.main()
