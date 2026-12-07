// SPDX-License-Identifier: AGPL-3.0-or-later
//! The local control socket (agent path): one JSON line in, one out, in the
//! person's own runtime directory (0600 in a 0700 directory, made by
//! taos-input's `control::bind`). Pairing codes can only be minted here.
//!
//!   {"op":"status"}  {"op":"pair"}  {"op":"devices"}
//!   {"op":"revoke","id":"..."|"all":true}  {"op":"stop"}

use crate::engine::Engine;
use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::os::unix::net::{UnixListener, UnixStream};
use std::sync::Arc;
use std::time::Duration;

pub fn serve(engine: Arc<Engine>, listener: UnixListener) {
    for conn in listener.incoming() {
        if engine.stopping() {
            break;
        }
        let Ok(s) = conn else { continue };
        let e = engine.clone();
        std::thread::spawn(move || client(&e, s));
    }
}

fn client(engine: &Arc<Engine>, s: UnixStream) {
    let _ = s.set_read_timeout(Some(Duration::from_secs(30)));
    let Ok(mut w) = s.try_clone() else { return };
    for line in BufReader::new(s).lines() {
        let Ok(line) = line else { break };
        if line.len() > 65536 {
            break;
        }
        let reply = match serde_json::from_str::<Value>(&line) {
            Ok(v) => handle(engine, &v),
            Err(e) => err(format!("not JSON: {e}")),
        };
        if writeln!(w, "{reply}").is_err() || engine.stopping() {
            break;
        }
    }
}

fn err(msg: impl std::fmt::Display) -> Value {
    json!({"ok": false, "error": msg.to_string()})
}

fn devices(engine: &Engine) -> Vec<Value> {
    let connected = engine.connected_device();
    engine
        .auth
        .devices()
        .iter()
        .map(|d| {
            json!({"id": d.id, "name": d.name, "created": d.created, "last_seen": d.last_seen,
                   "connected": connected.as_deref() == Some(d.id.as_str())})
        })
        .collect()
}

pub fn handle(engine: &Arc<Engine>, req: &Value) -> Value {
    match req.get("op").and_then(Value::as_str).unwrap_or("") {
        "status" => json!({
            "ok": true, "engine": "taos-stream", "version": env!("CARGO_PKG_VERSION"),
            "url": engine.url, "output": engine.set.output,
            "size": format!("{}x{}", engine.set.width, engine.set.height), "fps": engine.set.fps,
            "encoder": {"element": engine.set.choice.kind.element(), "adapter": engine.set.choice.adapter,
                        "reason": engine.set.choice.reason},
            "audio": engine.set.audio, "attached": engine.attached(), "devices": devices(engine),
        }),
        "pair" => match engine.auth.new_code() {
            Ok((code, ttl)) => {
                json!({"ok": true, "code": code, "expires_in": ttl.as_secs(), "url": engine.url})
            }
            Err(e) => err(e),
        },
        "devices" => json!({"ok": true, "devices": devices(engine)}),
        "revoke" => {
            let all = req.get("all").and_then(Value::as_bool).unwrap_or(false);
            let id = req.get("id").and_then(Value::as_str);
            if !all && id.is_none() {
                return err("revoke needs an id or all:true");
            }
            if all {
                for d in engine.auth.devices() {
                    engine.kick_device(&d.id);
                }
            } else if let Some(i) = id {
                engine.kick_device(i);
            }
            match engine.auth.revoke(if all { None } else { id }) {
                Ok(n) => json!({"ok": true, "removed": n}),
                Err(e) => err(e),
            }
        }
        "stop" => {
            engine.request_stop();
            json!({"ok": true})
        }
        other => err(format!("unknown op: {other}")),
    }
}

/// Client side, for the CLI.
pub fn request(path: &std::path::Path, req: &Value) -> Result<Value, String> {
    taos_input::control::request(path, req)
}
