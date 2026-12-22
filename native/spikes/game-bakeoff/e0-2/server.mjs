/**
 * E0-2 bake-off spike: minimal authoritative arena slice.
 * Headless Node server. Colyseus 0.15 for rooms/transport, Rapier for physics.
 * NOT production code. Throwaway measurement spike.
 */
import colyseus from "colyseus";
import { WebSocketTransport } from "@colyseus/ws-transport";
import { Schema, MapSchema, defineTypes } from "@colyseus/schema";
import http from "node:http";
import RAPIER from "@dimforge/rapier3d-compat";

const { Room, Server, matchMaker } = colyseus;

export const TICK_HZ = 30;
export const DT = 1 / TICK_HZ;
export const ARENA = 20; // half-extent
export const MOVE_SPEED = 6;
export const FIRE_RANGE = 12;
export const FIRE_COOLDOWN_MS = 400;
export const PLAYER_RADIUS = 0.5;
export const HIT_DAMAGE = 10;
export const MAX_HP = 100;

export class PlayerState extends Schema {
  constructor() {
    super();
    this.x = 0;
    this.y = 0.5;
    this.z = 0;
    this.vx = 0;
    this.vz = 0;
    this.yaw = 0;
    this.hp = MAX_HP;
    this.score = 0;
    this.seq = 0;
  }
}
defineTypes(PlayerState, {
  x: "number", y: "number", z: "number",
  vx: "number", vz: "number", yaw: "number",
  hp: "int16", score: "uint16", seq: "uint32",
});

export class ArenaState extends Schema {
  constructor() {
    super();
    this.players = new MapSchema();
    this.tick = 0;
  }
}
defineTypes(ArenaState, { players: { map: PlayerState }, tick: "uint32" });

function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

export class ArenaRoom extends Room {
  async onCreate(options) {
    await RAPIER.init({});
    this.maxClients = options.maxClients || 16;
    this.setState(new ArenaState());
    this.world = new RAPIER.World({ x: 0, y: 0, z: 0 }); // no gravity, flat arena
    this.bodies = new Map(); // sessionId -> {body, collider, lastFire}
    this.inputs = new Map(); // sessionId -> latest input
    this.totalHits = 0;
    this.totalShots = 0;

    this.onMessage("input", (client, msg) => {
      if (!msg || typeof msg !== "object") return;
      const dx = clamp(Number(msg.dx) || 0, -1, 1);
      const dz = clamp(Number(msg.dz) || 0, -1, 1);
      const yaw = Number(msg.yaw) || 0;
      const fire = !!msg.fire;
      const seq = (Number(msg.seq) || 0) | 0;
      this.inputs.set(client.sessionId, { dx, dz, yaw, fire, seq });
    });

    this.setSimulationInterval((dtMs) => this.tick(dtMs), 1000 / TICK_HZ);
  }

  onJoin(client, options) {
    const ps = new PlayerState();
    const slot = this.state.players.size;
    const angle = (slot / Math.max(1, this.maxClients)) * Math.PI * 2;
    ps.x = Math.cos(angle) * (ARENA * 0.4);
    ps.z = Math.sin(angle) * (ARENA * 0.4);
    ps.y = 0.5;
    this.state.players.set(client.sessionId, ps);

    const bodyDesc = RAPIER.RigidBodyDesc.kinematicPositionBased()
      .setTranslation(ps.x, ps.y, ps.z);
    const body = this.world.createRigidBody(bodyDesc);
    const colDesc = RAPIER.ColliderDesc.ball(PLAYER_RADIUS);
    const collider = this.world.createCollider(colDesc, body);
    this.bodies.set(client.sessionId, { body, collider, lastFire: 0 });
    this.inputs.set(client.sessionId, { dx: 0, dz: 0, yaw: 0, fire: false, seq: 0 });
  }

  onLeave(client) {
    const rec = this.bodies.get(client.sessionId);
    if (rec) {
      this.world.removeCollider(rec.collider, false);
      this.world.removeRigidBody(rec.body);
      this.bodies.delete(client.sessionId);
    }
    this.inputs.delete(client.sessionId);
    this.state.players.delete(client.sessionId);
  }

  tick(_dtMs) {
    const now = Date.now();
    for (const [id, input] of this.inputs) {
      const ps = this.state.players.get(id);
      const rec = this.bodies.get(id);
      if (!ps || !rec) continue;
      let dx = input.dx, dz = input.dz;
      const len = Math.hypot(dx, dz);
      if (len > 1) { dx /= len; dz /= len; }
      ps.vx = dx * MOVE_SPEED;
      ps.vz = dz * MOVE_SPEED;
      ps.yaw = input.yaw;
      ps.seq = input.seq;
      const nx = clamp(ps.x + ps.vx * DT, -ARENA + PLAYER_RADIUS, ARENA - PLAYER_RADIUS);
      const nz = clamp(ps.z + ps.vz * DT, -ARENA + PLAYER_RADIUS, ARENA - PLAYER_RADIUS);
      ps.x = nx;
      ps.z = nz;
      rec.body.setNextKinematicTranslation({ x: nx, y: ps.y, z: nz });

      if (input.fire && now - rec.lastFire >= FIRE_COOLDOWN_MS) {
        rec.lastFire = now;
        this.totalShots++;
        const dirx = Math.cos(input.yaw);
        const dirz = Math.sin(input.yaw);
        let best = null;
        let bestDist = FIRE_RANGE + 1;
        for (const [oid, ops] of this.state.players) {
          if (oid === id || ops.hp <= 0) continue;
          const ox = ops.x - ps.x;
          const oz = ops.z - ps.z;
          const t = ox * dirx + oz * dirz;
          if (t < 0 || t > FIRE_RANGE) continue;
          const closestX = ps.x + dirx * t;
          const closestZ = ps.z + dirz * t;
          const perp = Math.hypot(ops.x - closestX, ops.z - closestZ);
          if (perp <= PLAYER_RADIUS + 0.15 && t < bestDist) {
            best = { oid, ops, t };
            bestDist = t;
          }
        }
        if (best) {
          best.ops.hp = Math.max(0, best.ops.hp - HIT_DAMAGE);
          ps.score += 1;
          this.totalHits++;
          if (best.ops.hp <= 0) {
            best.ops.hp = MAX_HP;
            const a = Math.random() * Math.PI * 2;
            best.ops.x = Math.cos(a) * (ARENA * 0.4);
            best.ops.z = Math.sin(a) * (ARENA * 0.4);
            const orec = this.bodies.get(best.oid);
            if (orec) orec.body.setNextKinematicTranslation({ x: best.ops.x, y: 0.5, z: best.ops.z });
          }
        }
      }
    }

    this.world.step();
    this.state.tick++;
  }

  onDispose() {
    if (this.world) { this.world.free(); this.world = null; }
  }
}

export async function startServer(port) {
  await RAPIER.init({});
  const app = http.createServer((_, res) => {
    res.writeHead(200); res.end("e0-2 arena spike\n");
  });
  const transport = new WebSocketTransport({ server: app });
  const gameServer = new Server({ transport });
  gameServer.define("arena", ArenaRoom);
  await new Promise((resolve) => app.listen(port, "127.0.0.1", resolve));
  return { app, gameServer, port };
}

export async function stopServer(srv) {
  try { await srv.gameServer.gracefullyShutdown(false); } catch (_) {}
  await new Promise((resolve) => srv.app.close(() => resolve()));
}

const isMain = process.argv[1] && import.meta.url.endsWith(process.argv[1].replace(/.*\//, ""));
if (isMain) {
  const port = Number(process.env.PORT || 25670);
  const srv = await startServer(port);
  console.log(`arena server listening on 127.0.0.1:${port}`);
  const shutdown = async () => { await stopServer(srv); process.exit(0); };
  process.on("SIGINT", shutdown);
  process.on("SIGTERM", shutdown);
}
