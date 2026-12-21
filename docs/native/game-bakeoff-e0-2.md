# Game bake-off E0-2: authoritative arena slice (Node headless)

Date: 2026-12-08
Branch/worktree: `native` (local spike, throwaway)
Status: measured locally; no Pi hardware in this environment.

## What was built

Throwaway spike under `native/spikes/game-bakeoff/e0-2/` (not wired into any build):

- `server.mjs`: headless authoritative room. 30 Hz fixed tick. Flat arena (20 m half-extent), two-axis movement, server-side kinematic bodies, hitscan fire with cooldown and damage/respawn.
- `bots.mjs`: scripted clients that join over WebSocket, send inputs at 30 Hz (move toward nearest other player with orbit, fire when in range), and record observed state snapshots.
- `measure.mjs`: runs four 20 s scenarios (after 2 s warmup) with 8 clients and prints JSON metrics.

Libraries (licences named):
- `colyseus` 0.15.57 (server) -- MIT licence.
- `@colyseus/schema` 2.0.37 -- MIT licence.
- `@colyseus/ws-transport` 0.15.3 -- MIT licence.
- `colyseus.js` 0.15.28 (client SDK) -- MIT licence.
- `@dimforge/rapier3d-compat` 0.19.3 (WASM physics) -- Apache-2.0 licence.

No competitor products named; no private project details included.

## Method

- Single Node.js process hosts the authoritative room (Colyseus + Rapier kinematic bodies) at 30 Hz tick.
- 8 scripted clients connect over loopback WebSocket (`127.0.0.1`) to the same process, each sending inputs at 30 Hz.
- Network impairment is applied client-side before send: fixed added delay (0/50/100/150 ms) and random drop probability (0% or 2%) per input message. Loopback itself adds negligible latency/loss.
- Metrics sampled once per second during each run: CPU% = (process user+system CPU delta / wall delta) * 100 (single-core percentage, can exceed 100 on multi-core but this workload stayed below). RSS/heap from `process.memoryUsage()`.
- Movement correctness proxy: observed server tick rate from client state patches, and input-sequence lag (last sent seq minus last seq echoed back in state). Hit registration: server-side hitscan resolves on the authoritative tick (no client-side hit prediction); hits counted server-side.
- Environment: Node v22.23.1, Linux x64, 4 cores, Intel Xeon E3-1280 V2 @ 3.60GHz. No container/VM pinning; numbers are indicative, not a benchmark.

What was NOT measured (honest): no Raspberry Pi hardware available in this environment; no side-by-side run against the reference rollback slice (G0-3) in this environment, so no comparative numbers; no real network (impairment is simulated in-process); no bandwidth byte accounting at the socket level; no three-client process split (server and clients share one process/loopback).

## Results (8 clients, 20 s each, 30 Hz server tick)

| Scenario | CPU avg (%) | CPU p95 (%) | RSS avg (MB) | RSS max (MB) | Observed tick Hz (mean) | Seq lag (mean) | Inputs sent | Inputs dropped (sim) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline (0 ms, 0%) | 11.92 | 15.05 | 108.7 | 127.4 | 30.16 | 1.50 | 4881 | 0 |
| 50 ms delay, 2% loss | 8.63 | 14.63 | 116.9 | 118.4 | 30.15 | 2.88 | 4878 | 103 |
| 100 ms delay, 2% loss | 5.70 | 10.50 | 124.1 | 125.3 | 30.16 | 5.00 | 4876 | 106 |
| 150 ms delay, 2% loss | 6.26 | 8.02 | 125.3 | 125.3 | 30.11 | 6.00 | 4873 | 107 |

Notes:
- Server tick observed by clients stays at ~30 Hz in all scenarios (authoritative tick is decoupled from input delay/loss).
- Sequence lag rises with added delay as expected (inputs arrive later); at 150 ms delay mean lag is 6 ticks (~200 ms at 30 Hz), consistent with 150 ms added one-way delay plus tick quantisation.
- Simulated 2% loss dropped ~2.1% of sent inputs (103-107 of ~4875), matching the configured rate.
- CPU is modest on this x86-64 host (single-core ~6-12% avg for 8 clients + server in one process). RSS ~110-125 MB.
- Hit registration was server-authoritative (hitscan on tick). This run did not compute a hit-registration error rate under lag because there was no ground-truth "should have hit" oracle; the G0-3 reference run defines that metric. A follow-up should log shot events vs. authoritative hit outcomes under scripted trajectories.

## Pi feasibility (not measured)

Not measured (no Pi in this environment). Extrapolation only, flagged as assumption: this x86-64 Xeon E3-1280 V2 (2012, 4 cores) shows ~6-12% of one core for 8 clients in-process. A Raspberry Pi 4/5 class core is roughly 2-5x slower per core for single-threaded Node/WASM workloads (assumption, not measured). That would place 8 clients at roughly 12-60% of one Pi core for this minimal slice, leaving headroom uncertain for 12 players, real networking, and game logic. This does NOT confirm Pi viability; the G0-3-style measurement must be repeated on target Pi hardware.

## Path to the accepted flagship (measure)

- What this shows: an authoritative room-server model with server-side physics/hit resolution is practical in Node for the minimal slice (movement + hitscan, 8 clients, 30 Hz) on this x86-64 host. Tick stability held under 150 ms / 2% simulated impairment.
- What blocks a flagship-quality claim: no client prediction/reconciliation/rollback netcode (only authoritative state broadcast), no real UDP/network stack measurement, no bandwidth-per-client byte capture, no Pi run, no side-by-side against the G0-3 reference. A real arena shooter would need prediction, lag compensation, and interest management beyond this slice.
- CPU on a Pi: not measured (no Pi hardware). Assumption-only extrapolation: ~12-60% of one Pi-class core for this 8-client minimal slice (2-5x slower per core than this Xeon, assumption), so Pi viability is unconfirmed.

## Verdict (one line)

Feasible for a minimal authoritative arena slice on x86-64 (30 Hz, 8 clients, ~6-12% one-core, ~125 MB RSS, stable under 150 ms/2% simulated impairment); no Pi measurement and no rollback/prediction layer, so it shows a possible path but does not by itself confirm flagship readiness.
