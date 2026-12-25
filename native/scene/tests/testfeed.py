# SPDX-License-Identifier: AGPL-3.0-or-later
"""testfeed.py OUT: an invented hour of activity. Only for tests and for pictures marked "test data"."""
import json
import random
import sys

r = random.Random(5)
moods = ["working", "working", "working", "idle", "working", "needs_you",
         "idle", "working", "paused", "working", "offline", "idle"]
nodes = [{"id": "agent:t%02d" % i, "kind": "agent", "name": "Test %d" % i, "mood": mood, "activity_shown": True}
         for i, mood in enumerate(moods)]
nodes += [{"id": s, "kind": s, "name": s} for s in ("a2a", "memory", "tasks")]
nodes.append({"id": "model:test", "kind": "model", "name": "test"})
hubs = ["a2a", "memory", "tasks", "model:test"]
busy = [i for i, mood in enumerate(moods) if mood == "working"]
pulses, at, seq = [], -6.0, 0
while at < 3600:
    seq += 1
    a, b = "agent:t%02d" % r.choice(busy), "agent:t%02d" % r.choice(busy)
    pulse = {"seq": seq, "at": round(at, 2), "from": a, "to": r.choice(hubs)}
    if r.random() < 0.5:
        pulse.update(via=pulse["to"], to=b)
    pulses.append(pulse)
    at += r.uniform(0.5, 1.6)
with open(sys.argv[1], "w") as f:
    json.dump({"boot": "test-data", "seq": seq, "time": 0, "view": "names", "nodes": nodes, "pulses": pulses}, f,
              separators=(",", ":"))
