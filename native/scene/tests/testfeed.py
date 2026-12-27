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
# A card every few seconds all hour, with the awkward kinds among them: a question, a very long one, right to left
# text, emoji and control characters.
words = ["Finished: all checks pass", "Asks: may the rebuild guide go live?",
         "Writing the notes for the wide picture, and keeping every line of the card inside its own edges tonight " * 3,
         "\u05d1\u05d3\u05d9\u05e7\u05d4 \u05e9\u05dc \u05d8\u05e7\u05e1\u05d8 \u05de\u05d9\u05de\u05d9\u05df \u05dc\u05e9\u05de\u05d0\u05dc",
         "Saved 42 new memories \U0001f389\U0001f680\U0001f9e0", "line\nbreak\tand \u202eturned\u0007 <b>not bold</b>"]
cards, at, n = [], -6.0, 0
while at < 3600:
    seq += 1
    n += 1
    cards.append({"seq": seq, "at": round(at, 2), "node": "agent:t%02d" % r.choice(busy), "text": words[n % len(words)],
                  "kind": "asks" if n % len(words) == 1 else "did", "tool": "Test tool", "machine": "test-machine"})
    at += r.uniform(4, 14)
with open(sys.argv[1], "w") as f:
    json.dump({"boot": "test-data", "seq": seq, "time": 0, "view": "names", "nodes": nodes, "pulses": pulses,
               "cards": cards}, f, separators=(",", ":"))
