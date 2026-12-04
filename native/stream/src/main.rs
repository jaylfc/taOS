// SPDX-License-Identifier: AGPL-3.0-or-later
//! taos-stream: stream a phone-sized virtual output of the desktop and always
//! put the desktop back.

use serde_json::{json, Value};
use std::fs;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};
use taos_cast::{restore, state, supervise as cast_supervise};
use taos_stream::cli::{self, Cmd, StartArgs};
use taos_stream::{ctl, paths, supervise};

fn emit(json_mode: bool, v: Value, human: &str) {
    if json_mode {
        println!("{v}");
    } else {
        println!("{human}");
    }
}

fn fail(json_mode: bool, msg: &str) -> ! {
    if json_mode {
        println!("{}", json!({"ok": false, "error": msg}));
    } else {
        eprintln!("taos-stream: {msg}");
    }
    std::process::exit(1)
}

fn describe(s: &state::State, up: bool) -> (Value, String) {
    let x = s.extra.clone().unwrap_or(Value::Null);
    let v = json!({
        "ok": true, "status": s.status, "alive": up, "output": s.virtual_output,
        "size": s.size, "fps": s.fps, "url": s.url,
        "encoder": x["encoder"], "audio": x["audio"], "blanked": s.blanked,
        "locked": false, "reason": s.reason,
    });
    let mut h = format!(
        "{}: streaming {} at {}",
        s.status,
        s.virtual_output.clone().unwrap_or_default(),
        s.size
    );
    if let Some(u) = &s.url {
        h += &format!("\nurl: {u}");
    }
    if let Some(e) = x["encoder"]["reason"].as_str() {
        h += &format!("\nencoder: {e}");
    }
    if !up {
        h += "\nthe supervisor is not running: run `taos-stream restore`";
    }
    (v, h)
}

fn last_path(d: &std::path::Path) -> std::path::PathBuf {
    d.join("last.json")
}

fn supervise_args(a: &StartArgs) -> Vec<String> {
    let mut v: Vec<String> = vec![
        "--size".into(),
        a.size.clone(),
        "--fps".into(),
        a.fps.to_string(),
        "--bind".into(),
        a.bind.clone(),
        "--port".into(),
        a.port.to_string(),
    ];
    for n in &a.allow_net {
        v.extend(["--allow-net".into(), n.clone()]);
    }
    if a.allow_reserved_gpus {
        v.push("--allow-reserved-gpus".into());
    }
    if a.software {
        v.push("--software".into());
    }
    if a.no_audio {
        v.push("--no-audio".into());
    }
    if let Some(c) = &a.config {
        v.extend(["--config".into(), c.clone()]);
    }
    if let Some(c) = &a.capture_bin {
        v.extend(["--capture-bin".into(), c.clone()]);
    }
    if a.blank {
        v.push("--blank".into());
    }
    v
}

fn do_start(a: StartArgs, j: bool) -> Result<(), String> {
    let d = paths::run_dir()?;
    // Held until this start has succeeded or failed: two cannot both pass.
    let _lock = paths::StartLock::acquire(&d)?;
    if let Some(s) = state::read(&state::state_path(&d))? {
        if s.supervisor.as_ref().is_some_and(state::alive) {
            return Err("already streaming; run `taos-stream stop` first".into());
        }
        restore::restore(&d).map_err(|e| format!("a stale stream could not be restored: {e}"))?;
    }
    if state::restoring_path(&d).exists() {
        restore::restore(&d).map_err(|e| format!("an earlier restore is unfinished: {e}"))?;
    }
    let active: Vec<String> = taos_cast::sway::outputs()?
        .into_iter()
        .filter(|o| o.active)
        .map(|o| o.name)
        .collect();
    if active.is_empty() {
        return Err("sway reports no active output".into());
    }
    let _ = fs::remove_file(last_path(&d));
    let st = state::State {
        receiver: "browser".into(),
        size: a.size.clone(),
        fps: a.fps,
        prior_outputs: active,
        status: "starting".into(),
        ..Default::default()
    };
    state::write(&d, &st)?; // before any change to the desktop
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let log = fs::File::create(d.join("supervisor.log")).map_err(|e| e.to_string())?;
    Command::new("setsid")
        .arg(exe)
        .arg("_supervise")
        .args(supervise_args(&a))
        .stdin(Stdio::null())
        .stdout(log.try_clone().map_err(|e| e.to_string())?)
        .stderr(log)
        .spawn()
        .map_err(|e| format!("start supervisor: {e}"))?;
    let t0 = Instant::now();
    while t0.elapsed() < Duration::from_secs(40) {
        if let Ok(Some(l)) =
            fs::read(last_path(&d)).map(|b| serde_json::from_slice::<Value>(&b).ok())
        {
            return Err(l["reason"]
                .as_str()
                .unwrap_or("the stream ended during start")
                .to_string());
        }
        if let Some(s) = state::read(&state::state_path(&d))? {
            if s.status == "running" {
                let (v, h) = describe(&s, true);
                let h = if a.blank {
                    format!("{h}\nMonitors are off. The desktop is NOT locked.")
                } else {
                    h
                };
                emit(j, v, &h);
                return Ok(());
            }
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    Err("the stream did not start in 40 s; run `taos-stream restore` to put everything back".into())
}

fn do_stop(j: bool) -> Result<(), String> {
    let d = paths::run_dir()?;
    let Some(s) = state::read(&state::state_path(&d))? else {
        if state::restoring_path(&d).exists() {
            restore::restore(&d)?;
            emit(j, json!({"ok": true, "status": "restored"}), "restored");
        } else {
            emit(j, json!({"ok": true, "status": "idle"}), "not streaming");
        }
        return Ok(());
    };
    if let Some(p) = s.supervisor.as_ref().filter(|p| state::alive(p)) {
        restore::signal(p, "TERM");
        let t0 = Instant::now();
        while state::alive(p) && t0.elapsed() < Duration::from_secs(20) {
            std::thread::sleep(Duration::from_millis(100));
        }
        if state::alive(p) {
            return Err("the supervisor did not stop in 20 s".into());
        }
    }
    // The supervisor restores itself; finish anything it left (also the crash case).
    restore::restore(&d)?;
    emit(
        j,
        json!({"ok": true, "status": "stopped"}),
        "stopped, outputs restored",
    );
    Ok(())
}

fn do_status(j: bool) -> Result<(), String> {
    let d = paths::run_dir()?;
    if let Some(s) = state::read(&state::state_path(&d))? {
        let up = s.supervisor.as_ref().is_some_and(state::alive);
        let (mut v, h) = describe(&s, up);
        if up {
            if let Ok(live) =
                paths::control_path().and_then(|p| ctl::request(&p, &json!({"op": "status"})))
            {
                v["attached"] = live["attached"].clone();
                v["devices"] = live["devices"].clone();
            }
        }
        emit(j, v, &h);
    } else if let Ok(b) = fs::read(last_path(&d)) {
        let v: Value = serde_json::from_slice(&b).map_err(|e| e.to_string())?;
        let h = format!("idle; last stream {}: {}", v["status"], v["reason"]);
        emit(j, json!({"ok": true, "status": "idle", "last": v}), &h);
    } else {
        emit(j, json!({"ok": true, "status": "idle"}), "idle");
    }
    Ok(())
}

fn control(req: Value) -> Result<Value, String> {
    let v = ctl::request(&paths::control_path()?, &req)?;
    if v["ok"].as_bool() == Some(true) {
        Ok(v)
    } else {
        Err(v["error"].as_str().unwrap_or("refused").to_string())
    }
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let cli = match cli::parse(&args) {
        Ok(c) => c,
        Err(e) => fail(
            args.iter().any(|a| a == "--json"),
            &format!("{e}\n{}", cli::USAGE),
        ),
    };
    let j = cli.json;
    let r = match cli.cmd {
        Cmd::Help => {
            println!("{}", cli::USAGE);
            Ok(())
        }
        Cmd::Start(a) => do_start(a, j),
        Cmd::Stop => do_stop(j),
        Cmd::Status => do_status(j),
        Cmd::Pair => control(json!({"op": "pair"})).map(|v| {
            let h = format!(
                "Open {} on the phone and enter the code {}. It works once, for {} minutes.",
                v["url"].as_str().unwrap_or("?"),
                v["code"].as_str().unwrap_or("?"),
                v["expires_in"].as_u64().unwrap_or(0) / 60
            );
            emit(j, v, &h);
        }),
        Cmd::Devices => {
            control(json!({"op": "devices"})).map(|v| emit(j, v.clone(), &v.to_string()))
        }
        Cmd::Revoke(id) => control(match id {
            Some(i) => json!({"op": "revoke", "id": i}),
            None => json!({"op": "revoke", "all": true}),
        })
        .map(|v| emit(j, v.clone(), &v.to_string())),
        Cmd::Restore => paths::run_dir()
            .and_then(|d| restore::restore(&d))
            .map(|done| {
                emit(
                    j,
                    json!({"ok": true, "restored": done}),
                    if done {
                        "restored"
                    } else {
                        "nothing to restore"
                    },
                )
            }),
        Cmd::Supervise(a) => supervise::supervise(a),
        Cmd::Watchdog => paths::run_dir().and_then(|d| cast_supervise::watchdog_in(&d)),
    };
    if let Err(e) = r {
        fail(j, &e);
    }
}
