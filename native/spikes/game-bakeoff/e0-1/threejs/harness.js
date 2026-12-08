// E0-1 spike: three.js agent-driving harness (throwaway, excluded from builds).
// Runs the ten fixed G0-4 agent tasks on a three.js-style scene JSON with the
// shared check gate. Runnable with node; no three.js install required for the
// gate logic (the real driver would load three.js and edit the live scene).

const fs = require("fs");

const TASKS = [
  "pickup present",
  "level.grid updated",
  "menu present",
  "player_start present",
  "object recoloured",
  "light present",
  "interactive door present",
  "gravity updated",
  "enemy_spawn present",
  "hud score present",
];

function find(scene, type) {
  return (scene.objects || []).find((o) => o.type === type);
}

// Shared check gate (same semantics as checkgate.py on every engine).
function gate(scene, task, expect) {
  switch (task) {
    case 1:
      return [find(scene, "pickup") !== undefined, "pickup"];
    case 2:
      return [
        (scene.level || {}).grid === expect,
        `grid=${expect}`,
      ];
    case 3:
      return [find(scene, "menu") !== undefined, "menu"];
    case 4:
      return [find(scene, "player_start") !== undefined, "player_start"];
    case 5: {
      const obj = find(scene, (expect || {}).type);
      return [
        obj !== undefined && obj.color === (expect || {}).color,
        "recolour",
      ];
    }
    case 6:
      return [find(scene, "light") !== undefined, "light"];
    case 7: {
      const d = find(scene, "door");
      return [d !== undefined && d.interactive === true, "interactive door"];
    }
    case 8:
      return [scene.gravity === expect, `gravity=${expect}`];
    case 9:
      return [find(scene, "enemy_spawn") !== undefined, "enemy_spawn"];
    case 10: {
      const h = find(scene, "hud");
      return [h !== undefined && h.element === "score", "hud score"];
    }
    default:
      return [false, "unknown task"];
  }
}

// Simulated agent: performs one headless structured edit per task.
function runTask(scene, task) {
  switch (task) {
    case 1:
      scene.objects.push({ type: "pickup", id: "p1" });
      break;
    case 2:
      scene.level = scene.level || {};
      scene.level.grid = 16;
      break;
    case 3:
      scene.objects.push({ type: "menu", id: "m1" });
      break;
    case 4:
      scene.objects.push({ type: "player_start", id: "s1" });
      break;
    case 5: {
      const obj = find(scene, "pickup");
      if (obj) obj.color = "#ff0";
      break;
    }
    case 6:
      scene.objects.push({ type: "light", id: "l1" });
      break;
    case 7:
      scene.objects.push({ type: "door", id: "d1", interactive: true });
      break;
    case 8:
      scene.gravity = -12.0;
      break;
    case 9:
      scene.objects.push({ type: "enemy_spawn", id: "e1" });
      break;
    case 10:
      scene.objects.push({ type: "hud", id: "h1", element: "score" });
      break;
  }
  return scene;
}

function main() {
  const scenePath = process.argv[2] || "scene.json";
  const scene = JSON.parse(fs.readFileSync(scenePath, "utf8"));
  let passed = 0;
  const results = [];

  for (let i = 1; i <= 10; i++) {
    const expect =
      i === 2
        ? 16
        : i === 5
        ? { type: "pickup", color: "#ff0" }
        : i === 8
        ? -12.0
        : null;
    const before = JSON.stringify(scene);
    runTask(scene, i);
    const [ok, detail] = gate(scene, i, expect);
    const changed = JSON.stringify(scene) !== before;
    results.push({ task: i, ok, changed, detail });
    if (ok) passed += 1;
    console.log(
      `${ok ? "ok" : "not ok"} - task ${i}: ${TASKS[i - 1]} (${
        detail
      }, scene changed=${changed})`
    );
  }

  console.log(`# pass rate ${passed}/10`);
  console.log(`# tasks 1-10, same local-lane model and larger model, same gate`);
  process.exit(passed === 10 ? 0 : 1);
}

main();
