#!/usr/bin/env python3
"""Shared check gate for the E0-1 bake-off.

Same gate semantics on every engine: given a scene file and a task number,
assert the criterion for that task. Returns TAP-style lines and a final
pass rate (tasks passed / 10).
"""

import json
import sys

TASKS = {
    1: "pickup present",
    2: "level.grid updated",
    3: "menu present",
    4: "player_start present",
    5: "object recoloured",
    6: "light present",
    7: "interactive door present",
    8: "gravity updated",
    9: "enemy_spawn present",
    10: "hud score present",
}


def find(scene, otype):
    for obj in scene.get("objects", []):
        if obj.get("type") == otype:
            return obj
    return None


def gate(scene, task, expect=None):
    """Return (passed, detail) for one task."""
    if task == 1:
        return (find(scene, "pickup") is not None, "pickup")
    if task == 2:
        return (scene.get("level", {}).get("grid") == expect, f"grid={expect}")
    if task == 3:
        return (find(scene, "menu") is not None, "menu")
    if task == 4:
        return (find(scene, "player_start") is not None, "player_start")
    if task == 5:
        obj = find(scene, expect.get("type")) if expect else None
        return (obj is not None and obj.get("color") == expect.get("color"), "recolour")
    if task == 6:
        return (find(scene, "light") is not None, "light")
    if task == 7:
        d = find(scene, "door")
        return (d is not None and d.get("interactive") is True, "interactive door")
    if task == 8:
        return (scene.get("gravity") == expect, f"gravity={expect}")
    if task == 9:
        return (find(scene, "enemy_spawn") is not None, "enemy_spawn")
    if task == 10:
        h = find(scene, "hud")
        return (h is not None and h.get("element") == "score", "hud score")
    return (False, "unknown task")


def main():
    scene_path = sys.argv[1]
    task = int(sys.argv[2])
    expect = json.loads(sys.argv[3]) if len(sys.argv) > 3 else None
    with open(scene_path) as fh:
        scene = json.load(fh)
    passed, detail = gate(scene, task, expect)
    status = "ok" if passed else "not ok"
    print(f"{status} - task {task}: {TASKS[task]} ({detail})")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
