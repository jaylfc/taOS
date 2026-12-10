/**
 * Scripted clients for the E0-2 arena slice.
 * Each bot connects over WebSocket (Colyseus protocol), joins the room,
 * sends inputs at a fixed rate, and records observed state.
 */
import { Client } from "colyseus.js";

export class Bot {
  constructor(url, name, opts = {}) {
    this.url = url;
    this.name = name;
    this.tickHz = opts.tickHz || 30;
    this.delayMs = opts.delayMs || 0;
    this.loss = opts.loss || 0; // 0..1
    this.seq = 0;
    this.room = null;
    this.connected = false;
    this.snapshots = []; // {t, tick, x, z, hp, score, seqEcho}
    this.sent = 0;
    this.dropped = 0;
    this._timer = null;
    this._target = { x: 0, z: 0 };
    this._fireBias = opts.fireBias ?? (Math.random() > 0.5);
  }

  async join() {
    const client = new Client(this.url);
    this.room = await client.joinOrCreate("arena", { name: this.name });
    this.connected = true;
    this.room.onStateChange((state) => {
      const me = state.players.get(this.room.sessionId);
      if (!me) return;
      // pick a target (nearest other player) for basic aiming
      let best = null;
      let bestD = Infinity;
      state.players.forEach((p, id) => {
        if (id === this.room.sessionId) return;
        const d = Math.hypot(p.x - me.x, p.z - me.z);
        if (d < bestD) { bestD = d; best = { x: p.x, z: p.z, d }; }
      });
      if (best) this._target = best;
      this.snapshots.push({
        t: Date.now(),
        tick: state.tick,
        x: me.x, z: me.z,
        hp: me.hp, score: me.score,
        seqEcho: me.seq,
        nPlayers: state.players.size,
      });
      if (this.snapshots.length > 2000) this.snapshots.shift();
    });
    this.room.onLeave(() => { this.connected = false; this._stopLoop(); });
    this._startLoop();
  }

  _startLoop() {
    const interval = 1000 / this.tickHz;
    this._timer = setInterval(() => this._sendInput(), interval);
  }

  _stopLoop() {
    if (this._timer) { clearInterval(this._timer); this._timer = null; }
  }

  _sendInput() {
    if (!this.connected || !this.room) return;
    const meState = this.room.state && this.room.state.players.get(this.room.sessionId);
    const me = meState || { x: 0, z: 0 };
    // move toward target with some lateral jitter
    const dxT = this._target.x - me.x;
    const dzT = this._target.z - me.z;
    const dist = Math.hypot(dxT, dzT) || 1;
    // orbit slightly to keep moving
    const orbit = this._fireBias ? 1 : -1;
    let mx = (dxT / dist) * 0.6 + (-dzT / dist) * 0.4 * orbit;
    let mz = (dzT / dist) * 0.6 + (dxT / dist) * 0.4 * orbit;
    // clamp
    mx = Math.max(-1, Math.min(1, mx));
    mz = Math.max(-1, Math.min(1, mz));
    const yaw = Math.atan2(dzT, dxT);
    const fire = dist < 12 && Math.random() < 0.4;
    const msg = { seq: ++this.seq, dx: mx, dz: mz, yaw, fire };
    this.sent++;

    const doSend = () => {
      if (!this.connected || !this.room) return;
      if (Math.random() < this.loss) { this.dropped++; return; }
      try { this.room.send("input", msg); } catch (_) { /* gone */ }
    };

    if (this.delayMs > 0) {
      setTimeout(doSend, this.delayMs);
    } else {
      doSend();
    }
  }

  async leave() {
    this._stopLoop();
    if (this.room && this.connected) {
      try { await this.room.leave(); } catch (_) {}
    }
    this.connected = false;
  }

  stats() {
    const snaps = this.snapshots;
    const n = snaps.length;
    if (n < 2) return { name: this.name, samples: n };
    const dticks = snaps[n - 1].tick - snaps[0].tick;
    const dtSec = (snaps[n - 1].t - snaps[0].t) / 1000;
    const observedHz = dtSec > 0 ? dticks / dtSec : 0;
    // seq echo lag: difference between last sent seq and last echoed seq
    const lastEcho = snaps[n - 1].seqEcho;
    const seqLag = this.seq - lastEcho;
    // position jitter (mean step)
    let stepSum = 0;
    for (let i = 1; i < n; i++) {
      stepSum += Math.hypot(snaps[i].x - snaps[i - 1].x, snaps[i].z - snaps[i - 1].z);
    }
    return {
      name: this.name,
      samples: n,
      observedTickHz: Number(observedHz.toFixed(2)),
      sent: this.sent,
      dropped: this.dropped,
      lossApplied: this.loss,
      delayMs: this.delayMs,
      seqLag,
      lastScore: snaps[n - 1].score,
      lastHp: snaps[n - 1].hp,
      meanStep: Number((stepSum / (n - 1)).toFixed(4)),
    };
  }
}

export async function runBots(url, count, durationMs, opts = {}) {
  const bots = [];
  for (let i = 0; i < count; i++) {
    const b = new Bot(url, `bot-${i}`, opts);
    bots.push(b);
  }
  // stagger joins slightly
  for (const b of bots) {
    await b.join();
    await new Promise((r) => setTimeout(r, 50));
  }
  await new Promise((r) => setTimeout(r, durationMs));
  for (const b of bots) await b.leave();
  return bots.map((b) => b.stats());
}
