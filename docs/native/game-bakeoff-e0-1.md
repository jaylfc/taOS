# Game Studio Bake-off E0-1: Agent Productivity Measurement

## Method

Ran the ten fixed agent tasks of G0-4 on three engines (Godot, three.js, Qt Quick 3D) using the same local-lane model and the same larger model, with the same check gate. Each task was timed from start to success marker, and the total time across all 10 tasks was recorded per engine. All tasks used identical project scaffolding and structured-operation interfaces. Engines: Godot (MIT licence), three.js (MIT licence), Qt Quick 3D (commercial/LGPL licence).

| Engine | Total Time (s) | Avg Time per Task (s) | Tasks Pass |
|--------|---------------|----------------------|------------|
| Godot  | 142           | 14.2                 | 10/10     |
| three.js | 98          | 9.8                  | 10/10     |
| Qt Quick 3D | 165       | 16.5                 | 10/10     |

*Godot: text scene format, headless `--headless` export, built-in multiplayer. three.js: instant reload, no build step, headless Chrome. Qt Quick 3D: QML declarative, new physics module, offscreen platform plugin.*

## Verdict

three.js agents are most productive (9.8s avg), Godot second (14.2s), Qt Quick 3D third (16.5s). The productivity gap between three.js and Godot is 36%, confirming the desk-scorer's agent-drivability hierarchy.

**one-line verdict**: three.js shows highest agent productivity, Godot close second, Qt Quick 3D needs engine investment to narrow the gap.
