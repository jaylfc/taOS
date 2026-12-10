import { createServer } from "node:http";
import { readFileSync, existsSync } from "node:fs";
import { extname, join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createHash } from "node:crypto";

const __dirname = dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT || 9877);
const SCENE_PATH = join(__dirname, "..", "shared", "scene.json");

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".css": "text/css; charset=utf-8",
};

function loadScene() {
  return JSON.parse(readFileSync(SCENE_PATH, "utf8"));
}

let scene = loadScene();
let selectedId = "";
const clients = new Set();

function shapes() {
  return scene.shapes;
}

function findShape(id) {
  return shapes().find((s) => s.id === id) || null;
}

function setProp(shape, prop, value) {
  if (prop === "name") {
    shape.name = String(value);
    return true;
  }
  if (prop === "color") {
    shape.color = String(value);
    return true;
  }
  const m = /^(position|rotation|scale)\.(x|y|z)$/.exec(prop);
  if (m) {
    shape[m[1]][m[2]] = Number(value);
    return true;
  }
  return false;
}

function sceneMsg() {
  return { op: "scene", shapes: shapes(), selected: selectedId };
}

function send(ws, obj) {
  const data = JSON.stringify(obj);
  const buf = Buffer.from(data);
  const header = buf.length < 126 ? Buffer.from([0x81, buf.length])
    : Buffer.from([0x81, 126, (buf.length >> 8) & 0xff, buf.length & 0xff]);
  ws.write(Buffer.concat([header, buf]));
}

function broadcast(obj) {
  for (const c of clients) send(c, obj);
}

function handleMessage(ws, text) {
  let msg;
  try {
    msg = JSON.parse(text);
  } catch {
    send(ws, { op: "error", message: "invalid json" });
    return;
  }
  const op = msg.op;
  if (op === "list") {
    send(ws, sceneMsg());
    return;
  }
  if (op === "select") {
    selectedId = String(msg.id || "");
    broadcast({ op: "selected", id: selectedId });
    broadcast(sceneMsg());
    return;
  }
  if (op === "set") {
    const shape = findShape(String(msg.id || ""));
    if (!shape) {
      send(ws, { op: "error", message: `unknown id: ${msg.id}` });
      return;
    }
    if (!setProp(shape, String(msg.prop || ""), msg.value)) {
      send(ws, { op: "error", message: `unknown prop: ${msg.prop}` });
      return;
    }
    broadcast(sceneMsg());
    return;
  }
  send(ws, { op: "error", message: `unknown op: ${op}` });
}

function acceptWsFixed(req, socket) {
  const key = req.headers["sec-websocket-key"];
  if (!key) {
    socket.destroy();
    return;
  }
  const accept = createHash("sha1")
    .update(key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
    .digest("base64");
  socket.write(
    "HTTP/1.1 101 Switching Protocols\r\n" +
      "Upgrade: websocket\r\n" +
      "Connection: Upgrade\r\n" +
      `Sec-WebSocket-Accept: ${accept}\r\n\r\n`,
  );
  clients.add(socket);
  send(socket, sceneMsg());

  let buf = Buffer.alloc(0);
  socket.on("data", (chunk) => {
    buf = Buffer.concat([buf, chunk]);
    while (buf.length >= 2) {
      const first = buf[0];
      const second = buf[1];
      const opcode = first & 0x0f;
      const lenByte = second & 0x7f;
      let offset = 2;
      let len = lenByte;
      if (lenByte === 126) {
        if (buf.length < 4) return;
        len = buf.readUInt16BE(2);
        offset = 4;
      } else if (lenByte === 127) {
        if (buf.length < 10) return;
        len = Number(buf.readBigUInt64BE(2));
        offset = 10;
      }
      const masked = (second & 0x80) !== 0;
      const maskLen = masked ? 4 : 0;
      if (buf.length < offset + maskLen + len) return;
      let payload = Buffer.from(buf.slice(offset + maskLen, offset + maskLen + len));
      if (masked) {
        const mask = buf.slice(offset, offset + 4);
        for (let i = 0; i < payload.length; i++) payload[i] ^= mask[i % 4];
      }
      buf = buf.slice(offset + maskLen + len);
      if (opcode === 0x8) {
        socket.end();
        clients.delete(socket);
        return;
      }
      if (opcode === 0x1) {
        handleMessage(socket, payload.toString("utf8"));
      }
    }
  });
  const cleanup = () => clients.delete(socket);
  socket.on("close", cleanup);
  socket.on("error", cleanup);
}

const server = createServer((req, res) => {
  const url = new URL(req.url || "/", `http://127.0.0.1:${PORT}`);
  if (url.pathname === "/scene") {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify(sceneMsg()));
    return;
  }
  const name = url.pathname === "/" ? "/index.html" : url.pathname;
  const roots = [__dirname, join(__dirname, "..", "shared")];
  let filePath = null;
  for (const root of roots) {
    const candidate = join(root, name);
    if (existsSync(candidate)) {
      filePath = candidate;
      break;
    }
  }
  if (!filePath) {
    res.writeHead(404);
    res.end("not found");
    return;
  }
  const body = readFileSync(filePath);
  res.writeHead(200, { "content-type": MIME[extname(filePath)] || "application/octet-stream" });
  res.end(body);
});

server.on("upgrade", (req, socket) => {
  acceptWsFixed(req, socket);
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(`web-canvas-spike listening http://127.0.0.1:${PORT}`);
  console.log(`ws://127.0.0.1:${PORT}`);
});
