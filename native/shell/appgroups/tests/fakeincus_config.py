# SPDX-License-Identifier: AGPL-3.0-or-later
"""`incus config set|unset` for fakeincus.sh: fakeincus_config.py <list.json> config set|unset <container> <key[=value]>..."""
import json
import os
import sys

path, _, verb, name, *pairs = sys.argv[1:]
with open(path) as f:
    containers = json.load(f)
for c in containers:
    if c["name"] == name:
        for pair in pairs:
            key, _, value = pair.partition("=")
            if verb == "set" and value:
                c["config"][key] = value
            else:
                c["config"].pop(key, None)
with open(path + ".new", "w") as f:
    json.dump(containers, f, separators=(",", ":"))
os.replace(path + ".new", path)
