/**
 * E0-2 measurement harness.
 * Runs the arena slice under the G0-3 network conditions (delay 50/100/150ms, 2% loss)
 * with 8 scripted clients and reports numbers.
 *
 * Method: single Node process hosts the Colyseus room (authoritative tick 30 Hz)
 * and Rapier physics. 8 bots connect over loopback WebSocket, send inputs at 30 Hz,
 * with configurable per-send delay and drop probability. We sample process CPU
 * (user+system microseconds delta) and RSS every second during each 20 s run.
 * CPU% = (cpu_delta_us / 1e6) / wall_delta_s * 100 (single-core percentage).
 */
import { startServer, stopServer } from "./server.mjs";
import { runBots } from "./bots.mjs";

const DURATION_MS = 20000;
const WARMUP_MS = 2000;
const N_BOTS = 8;
const TICK_HZ = 30;

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

async function sampleProcess(pid, durationMs, intervalMs) {
  const samples = [];
  let lastCpu = process.cpuUsage();
  let lastT = process.hrtime.bigint();
  const end = Date.now() + durationMs;
  while (Date.now() < end) {
    await sleep(intervalMs);
    const nowT = process.hrtime.bigint();
    const cpu = process.cpuUsage();
    const wallUs = Number(nowT - lastT) / 1000;
    const cpuUs = (cpu.user - lastCpu.user) + (cpu.system - lastCpu.system);
    const mem = process.memoryUsage();
    samples.push({
      cpuPct: wallUs > 0 ? (cpuUs / wallUs) * 100 : 0,
      rssMb: mem.rss / 1048576,
      heapMb: mem.heapUsed / 1048576,
    });
    lastCpu = cpu;
    lastT = nowT;
  }
  return samples;
}

function summarizeSamples(samples) {
  if (samples.length === 0) return null;
  const cpu = samples.map((s) => s.cpuPct);
  const rss = samples.map((s) => s.rssMb);
  const heap = samples.map((s) => s.heapMb);
  const avg = (a) => a.reduce((x, y) => x + y, 0) / a.length;
  const max = (a) => Math.max(...a);
  const sorted = (a) => [...a].sort((x, y) => x - y);
  const p95 = (a) => { const s = sorted(a); return s[Math.floor(s.length * 0.95)] || s[s.length - 1]; };
  return {
    samples: samples.length,
    cpuPctAvg: Number(avg(cpu).toFixed(2)),
    cpuPctP95: Number(p95(cpu).toFixed(2)),
    cpuPctMax: Number(max(cpu).toFixed(2)),
    rssMbAvg: Number(avg(rss).toFixed(2)),
    rssMbMax: Number(max(rss).toFixed(2)),
    heapMbAvg: Number(avg(heap).toFixed(2)),
    heapMbMax: Number(max(heap).toFixed(2)),
  };
}

async function runScenario(port, label, opts) {
  const srv = await startServer(port);
  // warmup
  await sleep(300);
  const samplePromise = sampleProcess(process.pid, DURATION_MS + WARMUP_MS, 1000);
  // let sampler start, then run bots
  await sleep(WARMUP_MS);
  const t0 = Date.now();
  const botStats = await runBots(`ws://127.0.0.1:${port}`, N_BOTS, DURATION_MS, opts);
  const elapsedMs = Date.now() - t0;
  const samples = await samplePromise;
  const proc = summarizeSamples(samples);
  await stopServer(srv);
  // small pause to release port
  await sleep(200);

  const agg = {
    sentTotal: botStats.reduce((a, b) => a + (b.sent || 0), 0),
    droppedTotal: botStats.reduce((a, b) => a + (b.dropped || 0), 0),
    meanObservedTickHz: Number((botStats.reduce((a, b) => a + (b.observedTickHz || 0), 0) / botStats.length).toFixed(2)),
    meanSeqLag: Number((botStats.reduce((a, b) => a + (b.seqLag || 0), 0) / botStats.length).toFixed(2)),
    meanStep: Number((botStats.reduce((a, b) => a + (b.meanStep || 0), 0) / botStats.length).toFixed(4)),
  };
  return { label, ...opts, nBots: N_BOTS, durationMs: elapsedMs, process: proc, bots: agg, perBot: botStats };
}

async function main() {
  const scenarios = [
    { label: "baseline", delayMs: 0, loss: 0 },
    { label: "delay 50ms loss 2%", delayMs: 50, loss: 0.02 },
    { label: "delay 100ms loss 2%", delayMs: 100, loss: 0.02 },
    { label: "delay 150ms loss 2%", delayMs: 150, loss: 0.02 },
  ];

  const meta = {
    task: "E0-2",
    when: new Date().toISOString(),
    node: process.version,
    platform: process.platform,
    arch: process.arch,
    cpus: (await import("node:os")).cpus().length,
    cpuModel: (await import("node:os")).cpus()[0]?.model || "unknown",
    tickHz: TICK_HZ,
    nBots: N_BOTS,
    durationMs: DURATION_MS,
    method: "Single Node process (Colyseus 0.18 room + @dimforge/rapier3d-compat 0.21 kinematic bodies, 30 Hz authoritative tick). 8 colyseus.js clients over loopback ws, 30 Hz input send, per-send delay/loss applied client-side before send. CPU% = (cpu user+sys delta / wall delta)*100 over 1s samples (single-core %). RSS/heap from process.memoryUsage(). No Pi hardware in this environment; Pi numbers not measured (see report).",
  };

  const results = [];
  let port = 25671;
  for (const sc of scenarios) {
    console.error(`running: ${sc.label}`);
    const r = await runScenario(port++, sc.label, { delayMs: sc.delayMs, loss: sc.loss });
    results.push(r);
    console.error(`  cpu avg ${r.process.cpuPctAvg}% p95 ${r.process.cpuPctP95}% rss avg ${r.process.rssMbAvg}MB`);
  }

  const out = { meta, results };
  console.log(JSON.stringify(out, null, 2));
}

main().catch((e) => { console.error(e); process.exit(1); });
