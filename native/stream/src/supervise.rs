// SPDX-License-Identifier: AGPL-3.0-or-later
//! The supervisor owns the engine, and taos-cast's restore machinery owns the
//! undo: the restore record is written before the first change, a watchdog in
//! its own session holds the read end of a pipe and restores if the supervisor
//! dies in any way (kill -9 included), and `restore` is idempotent.

use crate::cli::StartArgs;
use crate::encoder::{self, Config, Head, Rules};
use crate::engine::{Engine, Settings};
use crate::{ctl, media, paths};
use serde_json::{json, Value};
use std::net::{IpAddr, SocketAddr, TcpListener};
use std::path::Path;
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;
use taos_cast::state::{self, State};
use taos_cast::{restore, sway};
use taos_input::auth::Auth;
use taos_input::netpolicy::{detect_lan_addr, Net, Policy};
use taos_input::secure::Identity;

fn update(dir: &Path, f: impl FnOnce(&mut State)) -> Result<(), String> {
    crate::engine::update_state(dir, f)
}

pub fn end(dir: &Path, status: &str, reason: &str) {
    let _ = std::fs::write(
        dir.join("last.json"),
        json!({"status": status, "reason": reason}).to_string(),
    );
}

/// The physical outputs with their place in the layout (read only).
pub fn heads() -> Result<Vec<Head>, String> {
    let bin = std::env::var("SWAYMSG").unwrap_or_else(|_| "swaymsg".into());
    let o = Command::new(bin)
        .args(["-t", "get_outputs", "-r"])
        .output()
        .map_err(|e| format!("swaymsg: {e}"))?;
    let v: Value = serde_json::from_slice(&o.stdout).map_err(|e| format!("get_outputs: {e}"))?;
    Ok(v.as_array()
        .ok_or("get_outputs: not a list")?
        .iter()
        .filter_map(|o| {
            Some(Head {
                name: o.get("name")?.as_str()?.to_string(),
                active: o.get("active").and_then(Value::as_bool).unwrap_or(false),
                x: o.pointer("/rect/x").and_then(Value::as_i64).unwrap_or(0),
                y: o.pointer("/rect/y").and_then(Value::as_i64).unwrap_or(0),
            })
        })
        .collect())
}

/// Another engine's live virtual output (taos-cast's, read from taos-cast's own
/// restore record, never from ours): --blank must never switch it off.
///
/// taos-cast keeps its record in its own state directory, a sibling of ours
/// under the runtime root (`<runtime>/taos-cast`, or `$TAOS_CAST_DIR`), which
/// is exactly what [`state::dir`] resolves to. The stream's own record lives in
/// `<runtime>/taos-stream` and is never consulted here.
fn foreign_virtual_outputs(live: &[sway::Output]) -> Vec<String> {
    foreign_virtual_outputs_in(state::dir().ok().as_deref(), live)
}

fn foreign_virtual_outputs_in(dir: Option<&Path>, live: &[sway::Output]) -> Vec<String> {
    let mut names = vec![];
    if let Some(dir) = dir {
        if let Ok(Some(s)) = state::read(&state::state_path(dir)) {
            if let Some(v) = s.virtual_output {
                if live.iter().any(|o| o.name == v && o.active) {
                    names.push(v);
                }
            }
        }
    }
    names
}

/// Choose the encoder for this machine and session.
pub fn choose(a: &StartArgs) -> Result<encoder::Choice, String> {
    let cfg_path = a
        .config
        .as_ref()
        .map(std::path::PathBuf::from)
        .or_else(paths::default_config);
    // An unreadable config is an error, never an empty reserved list.
    // An explicit --config must exist; the default location may be absent.
    let cfg = match (&a.config, &cfg_path) {
        (Some(_), Some(p)) => Config::load_required(p)?,
        (None, Some(p)) => Config::load(p)?,
        _ => Config::default(),
    };
    let rules = Rules {
        reserved: cfg.reserved_gpus,
        allow_reserved: a.allow_reserved_gpus,
        force_software: a.software,
        software_available: media::software_available(),
    };
    media::configure(a.allow_reserved_gpus);
    let sysfs = encoder::default_sysfs();
    let mut adapters = encoder::list_adapters(&sysfs);
    let all_nodes: Vec<String> = adapters.iter().map(|a| a.render_node.clone()).collect();
    encoder::probe_eligible(&mut adapters, &rules, |a| {
        media::probe_adapter(a, &all_nodes)
    });
    let primary = heads()
        .ok()
        .and_then(|h| encoder::primary_output(&h))
        .and_then(|c| encoder::render_node_of_connector(&sysfs, &c));
    encoder::select(&adapters, primary.as_deref(), &rules)
}

pub fn supervise(a: StartArgs) -> Result<(), String> {
    let dir = paths::run_dir()?;
    let term = Arc::new(AtomicBool::new(false));
    for sig in [
        signal_hook::consts::SIGTERM,
        signal_hook::consts::SIGINT,
        signal_hook::consts::SIGHUP,
    ] {
        signal_hook::flag::register(sig, term.clone()).map_err(|e| e.to_string())?;
    }
    update(&dir, |s| s.supervisor = Some(state::me("supervisor")))?;
    // The watchdog starts before the first change, in its own session.
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let mut wd = Command::new("setsid")
        .arg(exe)
        .arg("_watchdog")
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| format!("start watchdog: {e}"))?;
    let wd_in = wd.stdin.take();

    let result = run(&dir, &a, &term);
    let (status, reason) = match &result {
        Ok(r) => ("ended", r.clone()),
        Err(e) => ("failed", e.clone()),
    };
    end(&dir, status, &reason);
    let restored = restore::restore(&dir);
    if let Err(e) = &restored {
        eprintln!("restore failed, the watchdog will retry: {e}");
        end(&dir, "failed", &format!("{reason}; restore failed: {e}"));
    }
    drop(wd_in); // EOF tells the watchdog we are finished
    let _ = wd.wait();
    result.map(|_| ()).and(restored.map(|_| ()))
}

fn run(dir: &Path, a: &StartArgs, term: &AtomicBool) -> Result<String, String> {
    // Everything that can be refused is decided before the desktop is touched.
    let choice = choose(a)?;
    let mut nets = vec![];
    for n in &a.allow_net {
        nets.push(Net::parse(n)?);
    }
    let policy = if nets.is_empty() {
        Policy::lan()
    } else {
        let mut all = taos_input::netpolicy::default_lan();
        all.extend(nets);
        Policy::new(all)
    };
    let ip: IpAddr = if a.bind == "auto" {
        detect_lan_addr(&policy)
            .ok_or("could not find this machine's home network address; give one with --bind")?
    } else {
        a.bind
            .parse()
            .map_err(|_| format!("--bind needs an IP address, got {}", a.bind))?
    };
    policy.check_bind(ip)?;
    let listener = TcpListener::bind(SocketAddr::new(ip, a.port))
        .map_err(|e| format!("cannot listen on {ip}:{}: {e}", a.port))?;
    let local = listener.local_addr().map_err(|e| e.to_string())?;
    let (host, url) = match local.ip() {
        IpAddr::V4(v) => (
            format!("{v}:{}", local.port()),
            format!("http://{v}:{}/", local.port()),
        ),
        IpAddr::V6(v) => (
            format!("[{v}]:{}", local.port()),
            format!("http://[{v}]:{}/", local.port()),
        ),
    };
    let data = paths::data_dir()?;
    std::fs::create_dir_all(&data).map_err(|e| format!("{}: {e}", data.display()))?;
    std::fs::set_permissions(&data, std::os::unix::fs::PermissionsExt::from_mode(0o700))
        .map_err(|e| e.to_string())?;
    let auth = Auth::open(&data.join("devices.json"))?;
    let identity = Identity::load_or_create(&data.join("identity.key"))?;
    let cpath = paths::control_path()?;
    let ctl_sock = taos_input::control::bind(&cpath)?;

    // The virtual output: made through taos-cast's own sway code.
    let out = sway::create_output()?;
    update(dir, |s| s.virtual_output = Some(out.clone()))?;
    sway::set_mode(&out, &a.size, a.fps)?;
    sway::set_wallpaper(
        &out,
        taos_cast::supervise::wallpaper_path(&a.size).as_deref(),
    );
    let (w, h) = a.size.split_once('x').unwrap_or(("0", "0"));
    let ok = (0..50).any(|_| {
        std::thread::sleep(Duration::from_millis(100));
        sway::outputs().is_ok_and(|l| {
            l.iter().any(|o| {
                o.name == out && o.active && o.width.to_string() == w && o.height.to_string() == h
            })
        })
    });
    if !ok {
        return Err(format!(
            "virtual output {out} did not become active at {}",
            a.size
        ));
    }

    // Blank the physical monitors now that the virtual output is confirmed
    // active. The restore record (prior_outputs) was written in do_start,
    // before any change to the desktop; we only disable after the virtual
    // output works, so the stream always has a way back.
    if a.blank {
        let layout = sway::get_tree()?;
        let live = sway::outputs()?;
        let foreign = foreign_virtual_outputs(&live);
        let to_blank: Vec<String> = state::read(&state::state_path(dir))?
            .map(|s| s.prior_outputs)
            .unwrap_or_default()
            .into_iter()
            // Never our own virtual output, never another engine's live
            // virtual output, and never an output that is already inactive.
            .filter(|n| n != &out && !foreign.contains(n))
            .filter(|n| live.iter().any(|o| &o.name == n && o.active))
            .collect();
        // Write the full restore record (window placement included) BEFORE the
        // first disable: a kill -9 mid-loop must still put every output and
        // every window back exactly.
        update(dir, |s| {
            s.blanked = to_blank.clone();
            s.layout = Some(layout);
        })?;
        for name in &to_blank {
            match sway::disable(name) {
                Ok(()) => {}
                Err(e) => {
                    let _ = restore::restore(dir);
                    return Err(format!("blank {name}: {e}"));
                }
            }
        }
    }

    let audio = !a.no_audio && media::audio_available();
    let set = Settings {
        width: w.parse().unwrap_or(0),
        height: h.parse().unwrap_or(0),
        fps: a.fps,
        output: out.clone(),
        choice: choice.clone(),
        audio,
        capture_bin: a
            .capture_bin
            .clone()
            .unwrap_or_else(|| "wf-recorder".into()),
        lan_ip: ip,
    };
    let engine = Engine::new(
        auth,
        identity,
        vec![host],
        policy,
        url.clone(),
        set,
        dir.to_path_buf(),
    );
    {
        let e = engine.clone();
        std::thread::spawn(move || taos_input::server::serve(e, listener));
        let e = engine.clone();
        std::thread::spawn(move || ctl::serve(e, ctl_sock));
    }
    update(dir, |s| {
        s.status = "running".into();
        s.url = Some(url.clone());
        s.extra = Some(json!({
            "output": out, "audio": audio, "bind": ip.to_string(),
            "encoder": {"element": choice.kind.element(), "adapter": choice.adapter, "reason": choice.reason},
        }));
    })?;
    let reason = loop {
        if term.load(Ordering::Relaxed) {
            break "stopped".to_string();
        }
        if engine.stopping() {
            break "stopped from the control socket".to_string();
        }
        std::thread::sleep(Duration::from_millis(100));
    };
    engine.request_stop();
    std::thread::sleep(Duration::from_millis(300)); // let a session stop its pipeline
    let _ = std::fs::remove_file(&cpath);
    Ok(reason)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// --blank must read the OTHER engine's record (taos-cast's own state
    /// directory), never the stream's, and must protect only a virtual output
    /// that is actually live.
    #[test]
    fn foreign_virtual_outputs_reads_the_cast_record_not_ours() {
        let root = std::env::temp_dir().join(format!("tstream-fvo-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        let cast = root.join("taos-cast");
        let ours = root.join("taos-stream");
        // taos-cast's record names its live virtual output.
        let cast_state = State {
            virtual_output: Some("HEADLESS-3".into()),
            status: "running".into(),
            ..Default::default()
        };
        state::write(&cast, &cast_state).unwrap();
        // The stream's own record has no virtual output; it must not be read.
        state::write(&ours, &State::default()).unwrap();

        let live = vec![
            sway::Output {
                name: "HEADLESS-1".into(),
                active: true,
                width: 1920,
                height: 1080,
            },
            sway::Output {
                name: "HEADLESS-3".into(),
                active: true,
                width: 1920,
                height: 1080,
            },
        ];
        assert_eq!(
            foreign_virtual_outputs_in(Some(&cast), &live),
            vec!["HEADLESS-3".to_string()],
            "the cast record's live virtual output is protected"
        );
        // Reading our own record would protect nothing.
        assert!(foreign_virtual_outputs_in(Some(&ours), &live).is_empty());
        // A virtual output that is not active is not protected.
        let live_off = vec![sway::Output {
            name: "HEADLESS-3".into(),
            active: false,
            width: 1920,
            height: 1080,
        }];
        assert!(foreign_virtual_outputs_in(Some(&cast), &live_off).is_empty());
        // No readable record protects nothing.
        assert!(foreign_virtual_outputs_in(None, &live).is_empty());
        assert!(foreign_virtual_outputs_in(Some(&root.join("absent")), &live).is_empty());

        let _ = std::fs::remove_dir_all(&root);
    }
}
