import { spawn } from "node:child_process";
import { once } from "node:events";
import { setTimeout as delay } from "node:timers/promises";

const PORT = 19877;
const BASE = `http://127.0.0.1:${PORT}`;

async function waitForServer(proc, ms) {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline) {
    if (proc.exitCode !== null) throw new Error(`server exited early: ${proc.exitCode}`);
    try {
      const r = await fetch(`${BASE}/scene`);
      if (r.ok) return await r.json();
    } catch {}
    await delay(100);
  }
  throw new Error("server did not start");
}

function wsConnect(url) {
  return new Promise((resolve, reject) => {
    import("node:http").then(({ default: http }) => {
      // minimal ws client using built-in WebSocket? Node 22 has global WebSocket.
      reject(new Error("use global"));
    });
  });
}

async function main() {
  const server = spawn(process.execPath, ["bridge.mjs"], {
    cwd: new URL(".", import.meta.url),
    env: { ...process.env, PORT: String(PORT) },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let out = "";
  server.stdout.on("data", (d) => { out += d.toString(); });
  server.stderr.on("data", (d) => { out += d.toString(); });

  try {
    const initial = await waitForServer(server, 5000);
    const t0 = performance.now();
    const ws = new WebSocket(`ws://127.0.0.1:${PORT}`);
    await new Promise((resolve, reject) => {
      ws.onopen = resolve;
      ws.onerror = (e) => reject(new Error("ws error"));
      setTimeout(() => reject(new Error("ws timeout")), 2000);
    });
    const connectMs = performance.now() - t0;

    const messages = [];
    ws.onmessage = (ev) => messages.push(JSON.parse(ev.data));
    ws.send(JSON.stringify({ op: "list" }));
    await delay(150);

    const t1 = performance.now();
    ws.send(JSON.stringify({ op: "set", id: "box-1", prop: "position.x", value: 1.25 }));
    await delay(150);
    const setMs = performance.now() - t1;

    const sceneMsg = messages.filter((m) => m.op === "scene").at(-1);
    const box = sceneMsg?.shapes?.find((s) => s.id === "box-1");
    const result = {
      runtime: "web-canvas-node-bridge",
      connect_ms: Number(connectMs.toFixed(2)),
      set_roundtrip_ms: Number(setMs.toFixed(2)),
      initial_shape_count: initial.shapes?.length ?? null,
      final_box_x: box?.position?.x ?? null,
      protocol_messages_seen: messages.length,
      pass: box?.position?.x === 1.25 && (initial.shapes?.length ?? 0) === 3,
    };
    console.log(JSON.stringify(result, null, 2));
    ws.close();
  } finally {
    server.kill("SIGTERM");
    await Promise.race([once(server, "exit"), delay(1000)]);
  }
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
