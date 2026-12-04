// SPDX-License-Identifier: AGPL-3.0-or-later
//! End to end in a PRIVATE headless sway (pixman, own runtime directory), like
//! taos-cast's. The real `taos-stream` binary is started with its CLI. The
//! capture child is a stub script that writes raw frames, so these tests need
//! only sway (and GStreamer for the media tests); the browser check with the
//! real `wf-recorder` is `tests/browser/`.
//!
//! Nothing here touches a real session. TAOS_E2E=1 turns a missing sway into
//! a failure instead of a skip.

use serde_json::{json, Value};
use socket2::{Domain, Socket, Type};
use std::collections::BTreeMap;
use std::fs;
use std::net::{IpAddr, SocketAddr, TcpStream};
use std::os::unix::fs::PermissionsExt;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};
use taos_input::client::{self, Conn, Creds};

const BIN: &str = env!("CARGO_BIN_EXE_taos-stream");
const SIZE: &str = "390x844";

fn have(tool: &str) -> bool {
    Command::new(tool).arg("--version").output().is_ok()
}

fn wait_until(secs: u64, mut f: impl FnMut() -> bool) -> bool {
    let t0 = Instant::now();
    while t0.elapsed() < Duration::from_secs(secs) {
        if f() {
            return true;
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    false
}

type Snapshot = Vec<(String, bool, u64, u64, i64, i64)>;

struct Rig {
    root: PathBuf,
    rt: PathBuf,
    sway: Child,
    sock: PathBuf,
}

impl Drop for Rig {
    fn drop(&mut self) {
        if std::thread::panicking() {
            // A failed test: show what the supervisor said.
            if let Ok(l) = fs::read_to_string(self.rt.join("taos-stream/supervisor.log")) {
                eprintln!(
                    "---- supervisor.log ----\n{}",
                    l.chars()
                        .rev()
                        .take(6000)
                        .collect::<Vec<_>>()
                        .into_iter()
                        .rev()
                        .collect::<String>()
                );
            }
        }
        // The engine first (it restores), then the compositor.
        let _ = self.cmd(BIN).args(["stop"]).output();
        let _ = self.sway.kill();
        let _ = self.sway.wait();
        let _ = fs::remove_dir_all(&self.root);
    }
}

impl Rig {
    /// `heads` headless outputs stand in for the physical monitors.
    fn new(name: &str, heads: u32) -> Option<Rig> {
        if !have("sway") {
            assert!(
                std::env::var("TAOS_E2E").is_err(),
                "TAOS_E2E=1 but sway is missing"
            );
            eprintln!("skipping {name}: sway is not installed");
            return None;
        }
        let root = std::env::temp_dir().join(format!("tstream-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        let rt = root.join("run");
        for d in ["home", "state", "cfg", "bin", "tmp"] {
            fs::create_dir_all(root.join(d)).unwrap();
        }
        fs::create_dir_all(&rt).unwrap();
        fs::set_permissions(&rt, fs::Permissions::from_mode(0o700)).unwrap();
        fs::write(root.join("sway.conf"), "xwayland disable\n").unwrap();
        let sway = Command::new("sway")
            .arg("-c")
            .arg(root.join("sway.conf"))
            .env_clear()
            .env("PATH", std::env::var_os("PATH").unwrap_or_default())
            .env("XDG_RUNTIME_DIR", &rt)
            .env("TMPDIR", &root)
            .env("WLR_BACKENDS", "headless")
            .env("WLR_RENDERER", "pixman")
            .env("WLR_LIBINPUT_NO_DEVICES", "1")
            .env("WLR_HEADLESS_OUTPUTS", heads.to_string())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .expect("start private sway");
        let mut r = Rig {
            root,
            rt,
            sway,
            sock: PathBuf::new(),
        };
        let ok = wait_until(15, || {
            let found = fs::read_dir(&r.rt).ok().and_then(|d| {
                d.flatten().map(|e| e.path()).find(|p| {
                    p.file_name()
                        .unwrap()
                        .to_string_lossy()
                        .starts_with("sway-ipc")
                })
            });
            if let Some(s) = found {
                r.sock = s;
                return r.outputs().len() == heads as usize;
            }
            false
        });
        assert!(ok, "private sway did not come up with {heads} outputs");
        // The compositor's own socket name (wlr-screencopy for the real capture).
        Some(r)
    }

    fn display(&self) -> String {
        fs::read_dir(&self.rt)
            .unwrap()
            .flatten()
            .map(|e| e.file_name().to_string_lossy().to_string())
            .find(|n| n.starts_with("wayland-") && !n.ends_with(".lock"))
            .unwrap_or_else(|| "wayland-1".into())
    }

    fn cmd(&self, prog: impl AsRef<std::ffi::OsStr>) -> Command {
        let mut c = Command::new(prog);
        c.env_clear()
            .env(
                "PATH",
                format!(
                    "{}:{}",
                    self.root.join("bin").display(),
                    std::env::var("PATH").unwrap_or_default()
                ),
            )
            .env("HOME", self.root.join("home"))
            .env("XDG_RUNTIME_DIR", &self.rt)
            .env("XDG_STATE_HOME", self.root.join("state"))
            .env("XDG_CONFIG_HOME", self.root.join("cfg"))
            .env("TMPDIR", self.root.join("tmp"))
            .env("SWAYSOCK", &self.sock)
            .env("WAYLAND_DISPLAY", self.display())
            .env("TAOS_STREAM_SYSFS_DRM", self.root.join("no-drm"));
        if let Ok(g) = std::env::var("GST_DEBUG") {
            c.env("GST_DEBUG", g).env("GST_DEBUG_NO_COLOR", "1");
        }
        c
    }

    fn swaymsg(&self, args: &[&str]) -> String {
        let o = self.cmd("swaymsg").args(args).output().unwrap();
        String::from_utf8_lossy(&o.stdout).to_string()
    }

    fn outputs(&self) -> Snapshot {
        let v: Value = serde_json::from_str(&self.swaymsg(&["-t", "get_outputs", "-r"]))
            .unwrap_or(Value::Null);
        let mut s: Snapshot = v
            .as_array()
            .map(|a| {
                a.iter()
                    .map(|o| {
                        (
                            o["name"].as_str().unwrap().to_string(),
                            o["active"].as_bool().unwrap_or(false),
                            o["current_mode"]["width"].as_u64().unwrap_or(0),
                            o["current_mode"]["height"].as_u64().unwrap_or(0),
                            o["rect"]["x"].as_i64().unwrap_or(0),
                            o["rect"]["y"].as_i64().unwrap_or(0),
                        )
                    })
                    .collect()
            })
            .unwrap_or_default();
        s.sort();
        s
    }

    /// A stand-in for `wf-recorder`: raw I420 frames at a steady rate, and a
    /// pid file so a test can see whether it was left behind.
    fn stub_capture(&self) -> PathBuf {
        let p = self.root.join("bin/stub-capture");
        let frame = 390 * 844 * 3 / 2;
        fs::write(
            &p,
            format!(
                "#!/bin/bash\necho $$ > {}/capture.pid\nprintf 'selected region 0,0 0x0\\n'\nwhile true; do head -c {frame} /dev/zero; sleep 0.04; done\n",
                self.root.display()
            ),
        )
        .unwrap();
        fs::set_permissions(&p, fs::Permissions::from_mode(0o755)).unwrap();
        p
    }

    fn capture_pid(&self) -> Option<u32> {
        fs::read_to_string(self.root.join("capture.pid"))
            .ok()?
            .trim()
            .parse()
            .ok()
    }

    /// Build the `taos-stream start` command (without running it), so a test
    /// can add extra environment (for example a SWAYMSG override).
    fn start_cmd(&self, extra: &[&str]) -> Command {
        let mut c = self.cmd(BIN);
        c.args([
            "--json",
            "start",
            "--size",
            SIZE,
            "--bind",
            "127.0.0.1",
            "--port",
            "0",
        ]);
        c.args(["--allow-net", "127.0.0.1/32", "--software", "--no-audio"]);
        c.args(["--capture-bin"]).arg(self.stub_capture());
        c.args(extra);
        c
    }

    /// Start the engine through its CLI on loopback; returns its `start` reply.
    fn start(&self, extra: &[&str]) -> Result<Value, String> {
        let o = self.start_cmd(extra).output().unwrap();
        let out = String::from_utf8_lossy(&o.stdout).to_string();
        let v: Value = serde_json::from_str(out.lines().last().unwrap_or("{}"))
            .map_err(|e| format!("{e}: {out}"))?;
        if v["ok"].as_bool() == Some(true) {
            Ok(v)
        } else {
            Err(v["error"].as_str().unwrap_or("failed").to_string())
        }
    }

    fn cli(&self, args: &[&str]) -> Value {
        let o = self.cmd(BIN).arg("--json").args(args).output().unwrap();
        serde_json::from_str(
            String::from_utf8_lossy(&o.stdout)
                .lines()
                .last()
                .unwrap_or("{}"),
        )
        .unwrap_or(Value::Null)
    }

    fn supervisor_pid(&self) -> u32 {
        let d = self.rt.join("taos-stream/state.json");
        let v: Value = serde_json::from_slice(&fs::read(d).unwrap()).unwrap();
        v["supervisor"]["pid"].as_u64().unwrap() as u32
    }

    fn state_exists(&self) -> bool {
        self.rt.join("taos-stream/state.json").exists()
            || self.rt.join("taos-stream/state.restoring").exists()
    }
}

fn port_of(url: &str) -> u16 {
    url.trim_end_matches('/')
        .rsplit(':')
        .next()
        .unwrap()
        .parse()
        .unwrap()
}

fn connect_from(port: u16, src: Option<IpAddr>) -> std::io::Result<TcpStream> {
    let sock = Socket::new(Domain::IPV4, Type::STREAM, None)?;
    if let Some(ip) = src {
        sock.bind(&SocketAddr::new(ip, 0).into())?;
    }
    sock.connect(&SocketAddr::new("127.0.0.1".parse().unwrap(), port).into())?;
    Ok(sock.into())
}

fn pair_code(port: u16, code: &str, name: &str) -> Result<Creds, String> {
    client::pair(
        || connect_from(port, None),
        &format!("127.0.0.1:{port}"),
        code,
        name,
    )
}

/// Mint a code on the control path (the CLI) and pair as a phone.
fn pair(rig: &Rig, port: u16, name: &str) -> Creds {
    let code = rig.cli(&["pair"])["code"]
        .as_str()
        .expect("a code")
        .to_string();
    pair_code(port, &code, name).expect("pairing")
}

fn ws_try(port: u16, creds: &Creds) -> Result<Conn, String> {
    let stream = connect_from(port, None).map_err(|e| e.to_string())?;
    client::connect(stream, &format!("127.0.0.1:{port}"), None, creds).map_err(|e| format!("{e:?}"))
}

/// Did the engine accept this credential? (It sends "hello" only then.)
fn accepted(port: u16, creds: &Creds) -> bool {
    match ws_try(port, creds) {
        Ok(mut c) => c.recv(2000).map(|m| m["t"] == "hello").unwrap_or(false),
        Err(_) => false,
    }
}

#[cfg(feature = "media")]
fn pid_alive(pid: u32) -> bool {
    std::path::Path::new(&format!("/proc/{pid}")).exists()
        && fs::read_to_string(format!("/proc/{pid}/stat"))
            .map(|s| !s.contains(") Z"))
            .unwrap_or(false)
}

fn virtual_names(rig: &Rig, before: &Snapshot) -> Vec<String> {
    rig.outputs()
        .into_iter()
        .map(|o| o.0)
        .filter(|n| !before.iter().any(|b| &b.0 == n))
        .collect()
}

// ---------------------------------------------------------------- restore

/// The virtual output exists at the phone size while streaming, and stop puts
/// every output back exactly. Run from several starting states.
fn restore_after(name: &str, heads: u32, prepare: &dyn Fn(&Rig), how: &str) {
    let Some(rig) = Rig::new(name, heads) else {
        return;
    };
    prepare(&rig);
    let before = rig.outputs();
    let up = rig.start(&[]).unwrap_or_else(|e| panic!("start: {e}"));
    let virt = up["output"].as_str().unwrap().to_string();
    assert!(
        rig.outputs()
            .iter()
            .any(|o| o.0 == virt && o.1 && o.2 == 390 && o.3 == 844),
        "the virtual output is {SIZE} and active"
    );
    // Only the virtual output is added; the physical heads are not touched.
    let during = rig.outputs();
    for b in &before {
        assert!(during.contains(b), "{} was changed while streaming", b.0);
    }
    assert_eq!(rig.cli(&["status"])["status"], "running");
    let sup = rig.supervisor_pid();
    match how {
        "stop" => assert_eq!(rig.cli(&["stop"])["status"], "stopped"),
        "term" => {
            Command::new("kill")
                .args(["-TERM", &sup.to_string()])
                .status()
                .unwrap();
        }
        "kill9" => {
            Command::new("kill")
                .args(["-KILL", &sup.to_string()])
                .status()
                .unwrap();
        }
        _ => unreachable!(),
    }
    assert!(
        wait_until(30, || rig.outputs() == before && !rig.state_exists()),
        "{how}: outputs not restored. before {before:?} now {:?}",
        rig.outputs()
    );
    assert!(virtual_names(&rig, &before).is_empty());
    assert_eq!(rig.cli(&["status"])["status"], "idle");
}

#[test]
fn stop_restores_one_head() {
    restore_after("stop1", 1, &|_| {}, "stop");
}

#[test]
fn stop_restores_two_heads() {
    restore_after("stop2", 2, &|_| {}, "stop");
}

#[test]
fn sigterm_restores_when_one_head_was_disabled_before() {
    // A starting state with a disabled head and a moved one: restore must not
    // "fix" what was not ours.
    restore_after(
        "term3",
        3,
        &|r| {
            r.swaymsg(&["output HEADLESS-3 disable"]);
            r.swaymsg(&["output HEADLESS-2 position 1920 0"]);
        },
        "term",
    );
}

#[test]
fn kill9_of_the_supervisor_restores_through_the_watchdog() {
    restore_after("kill9a", 2, &|_| {}, "kill9");
}

#[test]
fn kill9_restores_from_a_non_default_layout() {
    restore_after(
        "kill9b",
        1,
        &|r| {
            r.swaymsg(&["output HEADLESS-1 position 640 480"]);
        },
        "kill9",
    );
}

// ---------------------------------------------------------------- blank

type ORect = (i64, i64, u64, u64);

fn have_foot() -> bool {
    if Command::new("foot").arg("--version").output().is_ok() {
        return true;
    }
    if std::env::var("TAOS_E2E").is_err() {
        eprintln!("skipping blank tests: foot is not installed");
        return false;
    }
    panic!("TAOS_E2E=1 but foot is missing");
}

/// The real swaymsg binary, for a stub wrapper to delegate to.
fn find_real_swaymsg() -> String {
    std::env::var("PATH")
        .unwrap()
        .split(':')
        .find_map(|d| {
            let p = PathBuf::from(d).join("swaymsg");
            p.is_file().then(|| p.to_string_lossy().to_string())
        })
        .expect("swaymsg is on PATH")
}

/// (output name -> rect, window app_id -> (output, rect))
fn tree_aspects(rig: &Rig) -> (BTreeMap<String, ORect>, BTreeMap<String, (String, ORect)>) {
    let v: Value = serde_json::from_str(&rig.swaymsg(&["-t", "get_tree"]))
        .unwrap_or(Value::Null);
    let mut outs = BTreeMap::new();
    let mut wins = BTreeMap::new();
    collect_tree(&v, None, &mut outs, &mut wins);
    (outs, wins)
}

fn collect_tree(
    node: &Value,
    output: Option<String>,
    outs: &mut BTreeMap<String, ORect>,
    wins: &mut BTreeMap<String, (String, ORect)>,
) {
    let rtype = node.get("type").and_then(Value::as_str);
    let output = if rtype == Some("output") {
        let name = node.get("name").and_then(Value::as_str).unwrap_or("").to_string();
        if name.starts_with("__") {
            return; // __i3 is managed by sway
        }
        let rect = node.get("rect");
        let x = rect.and_then(|r| r.pointer("/x")).and_then(Value::as_i64).unwrap_or(0);
        let y = rect.and_then(|r| r.pointer("/y")).and_then(Value::as_i64).unwrap_or(0);
        let w = rect.and_then(|r| r.pointer("/width")).and_then(Value::as_u64).unwrap_or(0);
        let h = rect.and_then(|r| r.pointer("/height")).and_then(Value::as_u64).unwrap_or(0);
        outs.insert(name.clone(), (x, y, w, h));
        Some(name)
    } else {
        output
    };
    if rtype == Some("con") {
        if let (Some(app), Some(out)) = (
            node.get("app_id").and_then(Value::as_str),
            output.as_deref(),
        ) {
            let rect = node.get("rect");
            let x = rect.and_then(|r| r.pointer("/x")).and_then(Value::as_i64).unwrap_or(0);
            let y = rect.and_then(|r| r.pointer("/y")).and_then(Value::as_i64).unwrap_or(0);
            let w = rect.and_then(|r| r.pointer("/width")).and_then(Value::as_u64).unwrap_or(0);
            let h = rect.and_then(|r| r.pointer("/height")).and_then(Value::as_u64).unwrap_or(0);
            wins.insert(app.to_string(), (out.to_string(), (x, y, w, h)));
        }
    }
    if let Some(nodes) = node.get("nodes").and_then(Value::as_array) {
        for c in nodes {
            collect_tree(c, output.clone(), outs, wins);
        }
    }
    if let Some(floating) = node.get("floating_nodes").and_then(Value::as_array) {
        for c in floating {
            collect_tree(c, output.clone(), outs, wins);
        }
    }
}

/// Launch `foot` as `app_id` and move it to `output`.
fn place_window(rig: &Rig, app_id: &str, output: &str) {
    let _ = rig
        .cmd("foot")
        .args(["--app-id", app_id, "-t", app_id])
        .spawn();
    assert!(
        wait_until(10, || {
            let v: Value = serde_json::from_str(&rig.swaymsg(&["-t", "get_tree"]))
                .unwrap_or(Value::Null);
            find_app(&v, app_id).is_some()
        }),
        "window {app_id} never appeared"
    );
    let _ = rig.swaymsg(&[
        &format!("[app_id=\"{app_id}\"]"),
        "move",
        "output",
        output,
    ]);
}

fn find_app<'a>(tree: &'a Value, app_id: &str) -> Option<&'a Value> {
    let mut stack = vec![tree];
    while let Some(n) = stack.pop() {
        if n.get("type").and_then(Value::as_str) == Some("con")
            && n.get("app_id").and_then(Value::as_str) == Some(app_id)
        {
            return Some(n);
        }
        if let Some(nodes) = n.get("nodes").and_then(Value::as_array) {
            stack.extend(nodes);
        }
        if let Some(floating) = n.get("floating_nodes").and_then(Value::as_array) {
            stack.extend(floating);
        }
    }
    None
}

/// One window, identified by its sway con_id so two windows of the same app
/// are told apart.
#[derive(Debug, Clone, PartialEq)]
struct Win {
    id: String,
    app: String,
    output: String,
    rect: ORect,
}

/// Every window keyed by con_id.
fn windows_by_id(rig: &Rig) -> BTreeMap<String, Win> {
    let v: Value = serde_json::from_str(&rig.swaymsg(&["-t", "get_tree"])).unwrap_or(Value::Null);
    let mut wins = BTreeMap::new();
    collect_windows(&v, None, &mut wins);
    wins
}

fn collect_windows(node: &Value, output: Option<String>, wins: &mut BTreeMap<String, Win>) {
    let rtype = node.get("type").and_then(Value::as_str);
    let output = if rtype == Some("output") {
        let name = node.get("name").and_then(Value::as_str).unwrap_or("").to_string();
        if name.starts_with("__") {
            return; // __i3 is managed by sway
        }
        Some(name)
    } else {
        output
    };
    if rtype == Some("con") {
        if let (Some(id), Some(app), Some(out)) = (
            node.get("id").and_then(Value::as_i64),
            node.get("app_id").and_then(Value::as_str),
            output.as_deref(),
        ) {
            let rect = node.get("rect");
            let x = rect.and_then(|r| r.pointer("/x")).and_then(Value::as_i64).unwrap_or(0);
            let y = rect.and_then(|r| r.pointer("/y")).and_then(Value::as_i64).unwrap_or(0);
            let w = rect.and_then(|r| r.pointer("/width")).and_then(Value::as_u64).unwrap_or(0);
            let h = rect.and_then(|r| r.pointer("/height")).and_then(Value::as_u64).unwrap_or(0);
            wins.insert(
                id.to_string(),
                Win {
                    id: id.to_string(),
                    app: app.to_string(),
                    output: out.to_string(),
                    rect: (x, y, w, h),
                },
            );
        }
    }
    if let Some(nodes) = node.get("nodes").and_then(Value::as_array) {
        for c in nodes {
            collect_windows(c, output.clone(), wins);
        }
    }
    if let Some(floating) = node.get("floating_nodes").and_then(Value::as_array) {
        for c in floating {
            collect_windows(c, output.clone(), wins);
        }
    }
}

/// Launch two `foot` windows with the same app_id and move each, by con_id, to
/// its own output.
fn place_two_same_app(rig: &Rig, app: &str, first: &str, second: &str) {
    for _ in 0..2 {
        let _ = rig
            .cmd("foot")
            .args(["--app-id", app, "-t", app])
            .spawn();
    }
    assert!(
        wait_until(
            15,
            || windows_by_id(rig).values().filter(|w| w.app == app).count() >= 2
        ),
        "two {app} windows never appeared"
    );
    let mut ids: Vec<String> = windows_by_id(rig)
        .into_values()
        .filter(|w| w.app == app)
        .map(|w| w.id)
        .collect();
    ids.sort();
    assert_eq!(ids.len(), 2, "expected two {app} windows");
    for (id, out) in [(&ids[0], first), (&ids[1], second)] {
        let _ = rig.swaymsg(&[&format!("[con_id=\"{id}\"]"), "move", "output", out]);
    }
    assert!(
        wait_until(10, || {
            let m = windows_by_id(rig);
            m.get(&ids[0]).is_some_and(|w| w.output == first)
                && m.get(&ids[1]).is_some_and(|w| w.output == second)
        }),
        "could not place the two {app} windows on separate outputs"
    );
}

/// Start with --blank, verify both heads go blank, then restore via `how` and
/// verify everything comes back exactly (outputs and windows).
fn blank_after(name: &str, heads: u32, prepare: &dyn Fn(&Rig), how: &str) {
    if !have_foot() {
        return;
    }
    let Some(rig) = Rig::new(name, heads) else {
        return;
    };
    prepare(&rig);
    let before_outs = rig.outputs();
    for (app, out) in [("win-a", "HEADLESS-1"), ("win-b", "HEADLESS-2")] {
        place_window(&rig, app, out);
    }
    let before_tree = tree_aspects(&rig);

    let up = rig.start(&["--blank"]).unwrap_or_else(|e| panic!("start --blank: {e}"));
    let virt = up["output"].as_str().unwrap().to_string();
    assert!(
        rig.outputs().iter().any(|o| o.0 == virt && o.1),
        "the virtual output is active"
    );
    // Both physical heads are blanked; nothing else changed.
    let during = rig.outputs();
    for b in &before_outs {
        assert!(
            during.iter().any(|o| o.0 == b.0 && !o.1),
            "{} was not blanked: {during:?}",
            b.0
        );
    }
    let off: Vec<_> = before_outs
        .iter()
        .filter(|b| !during.iter().any(|o| o.0 == b.0 && o.1))
        .collect();
    assert_eq!(off.len(), before_outs.len(), "every physical head is blanked: {off:?}");
    assert_eq!(rig.cli(&["status"])["status"], "running");
    assert_eq!(
        rig.cli(&["status"])["blanked"].as_array().unwrap().len(),
        before_outs.len(),
        "status reports every blanked output"
    );
    assert_eq!(rig.cli(&["status"])["locked"], false);

    let sup = rig.supervisor_pid();
    match how {
        "stop" => assert_eq!(rig.cli(&["stop"])["status"], "stopped"),
        "term" => {
            Command::new("kill")
                .args(["-TERM", &sup.to_string()])
                .status()
                .unwrap();
        }
        "kill9" => {
            Command::new("kill")
                .args(["-KILL", &sup.to_string()])
                .status()
                .unwrap();
        }
        _ => unreachable!(),
    }
    assert!(
        wait_until(30, || {
            rig.outputs() == before_outs
                && !rig.state_exists()
                && tree_aspects(&rig) == before_tree
        }),
        "{how}: outputs/tree not restored. outputs={:?} tree={:?}",
        rig.outputs(),
        tree_aspects(&rig)
    );
    assert!(virtual_names(&rig, &before_outs).is_empty());
    assert_eq!(rig.cli(&["status"])["status"], "idle");
}

#[test]
fn blank_disables_both_and_records_before_first_disable() {
    let Some(rig) = Rig::new("blankab", 2) else {
        return;
    };
    let real = find_real_swaymsg();
    let wrapper = rig.root.join("bin/swaymsg");
    let log = rig.root.join("blank.log");
    fs::write(
        &wrapper,
        format!(
            "#!/bin/bash\nSTATE=\"$XDG_RUNTIME_DIR/taos-stream/state.json\"\ncase \"$*\" in\n  *disable*)\n    printf 'disable %s %s\\n' \"$*\" \"$([ -e \"$STATE\" ] && echo EXISTS || echo MISSING)\" >> \"{}\"\n    ;;\nesac\nexec \"{}\" \"$@\"\n",
            log.display(),
            real
        ),
    )
    .unwrap();
    fs::set_permissions(&wrapper, fs::Permissions::from_mode(0o755)).unwrap();
    let before = rig.outputs();
    let up = rig
        .start_cmd(&["--blank"])
        .env("SWAYMSG", &wrapper)
        .env("BLANK_LOG", &log)
        .output()
        .unwrap();
    let out = String::from_utf8_lossy(&up.stdout).to_string();
    let v: Value = serde_json::from_str(out.lines().last().unwrap_or("{}")).unwrap();
    assert!(v["ok"].as_bool() == Some(true), "start --blank: {out}");
    let during = rig.outputs();
    for b in &before {
        assert!(
            during.iter().any(|o| o.0 == b.0 && !o.1),
            "{} is not blanked: {during:?}",
            b.0
        );
    }
    let log = fs::read_to_string(&log).unwrap();
    let mut lines = log.lines();
    let first = lines.next().unwrap_or("");
    assert!(
        first.contains("EXISTS"),
        "the restore record must exist before the first disable: {log}"
    );
    assert!(
        lines.all(|l| l.contains("EXISTS")),
        "the record exists at every disable: {log}"
    );
}

#[test]
fn blank_stop_restores_both_heads() {
    blank_after("blankstop", 2, &|_| {}, "stop");
}

#[test]
fn blank_sigterm_restores_both_heads() {
    blank_after("blankterm", 2, &|_| {}, "term");
}

#[test]
fn blank_kill9_restores_both_heads_through_watchdog() {
    blank_after("blankkill9", 2, &|_| {}, "kill9");
}

#[test]
fn blank_head_disabled_before_stays_disabled_after_restore() {
    let Some(rig) = Rig::new("blankstay", 3) else {
        return;
    };
    rig.swaymsg(&["output HEADLESS-3 disable"]);
    let up = rig.start(&["--blank"]).unwrap_or_else(|e| panic!("start --blank: {e}"));
    let _ = up;
    let sup = rig.supervisor_pid();
    Command::new("kill")
        .args(["-TERM", &sup.to_string()])
        .status()
        .unwrap();
    assert!(
        wait_until(30, || {
            let o = rig.outputs();
            o.iter().any(|x| x.0 == "HEADLESS-1" && x.1)
                && o.iter().any(|x| x.0 == "HEADLESS-2" && x.1)
                && !o.iter().any(|x| x.0 == "HEADLESS-3" && x.1)
                && !rig.state_exists()
        }),
        "HEADLESS-3 stays disabled, HEADLESS-1/2 come back"
    );
    assert_eq!(rig.cli(&["status"])["status"], "idle");
    // HEADLESS-3 was never ours: a later start still leaves it alone.
    rig.start(&[]).unwrap();
    assert!(
        rig.outputs().iter().any(|x| x.0 == "HEADLESS-3" && !x.1),
        "HEADLESS-3 still disabled after a fresh start"
    );
    assert_eq!(rig.cli(&["stop"])["status"], "stopped");
}

#[test]
fn blank_monitor_removed_during_stream_does_not_stop_restore_of_the_other() {
    let Some(rig) = Rig::new("blankunplug", 2) else {
        return;
    };
    let up = rig.start(&["--blank"]).unwrap_or_else(|e| panic!("start --blank: {e}"));
    let virt = up["output"].as_str().unwrap().to_string();
    let monitors: Vec<String> = rig
        .outputs()
        .into_iter()
        .map(|o| o.0)
        .filter(|n| *n != virt)
        .collect();
    assert_eq!(monitors.len(), 2);
    rig.swaymsg(&["output", &monitors[0], "unplug"]);
    assert!(wait_until(5, || !rig.outputs().iter().any(|o| o.0 == monitors[0])));
    let v = rig.cli(&["stop"]);
    assert!(
        v["ok"].as_bool() == Some(true),
        "stop must finish with a monitor missing: {v}"
    );
    assert!(
        wait_until(10, || {
            let o = rig.outputs();
            o.len() == 1
                && o[0].1
                && o[0].0 == monitors[1]
                && !rig.state_exists()
        }),
        "the remaining monitor is restored"
    );
}

#[test]
fn blank_disable_refused_mid_way_restores_the_first_one() {
    let Some(rig) = Rig::new("blankrefuse", 2) else {
        return;
    };
    let real = find_real_swaymsg();
    let wrapper = rig.root.join("bin/swaymsg");
    fs::write(
        &wrapper,
        format!(
            "#!/bin/bash\ncase \"$*\" in\n  *HEADLESS-2*disable*)\n    exit 1\n    ;;\nesac\nexec \"{}\" \"$@\"\n",
            real
        ),
    )
    .unwrap();
    fs::set_permissions(&wrapper, fs::Permissions::from_mode(0o755)).unwrap();
    let before = rig.outputs();
    let o = rig
        .start_cmd(&["--blank"])
        .env("SWAYMSG", &wrapper)
        .output()
        .unwrap();
    let out = String::from_utf8_lossy(&o.stdout);
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(!o.status.success(), "start --blank should have failed: {out}{err}");
    assert!(
        out.contains("HEADLESS-2") || err.contains("HEADLESS-2"),
        "start should report the refused disable: {out}{err}"
    );
    // The first disabled output is brought back by restore; the second was never
    // disabled; the record is gone.
    assert!(
        wait_until(10, || {
            let o = rig.outputs();
            o.iter().any(|x| x.0 == before[0].0 && x.1)
                && o.iter().any(|x| x.0 == before[1].0 && x.1)
                && !rig.state_exists()
        }),
        "both heads active again after a refused disable: {:?}",
        rig.outputs()
    );
    assert_eq!(rig.cli(&["status"])["status"], "idle");
}

#[test]
fn blank_off_changes_nothing() {
    let Some(rig) = Rig::new("blankoff", 2) else {
        return;
    };
    let before = rig.outputs();
    let up = rig.start(&[]).unwrap_or_else(|e| panic!("start: {e}"));
    let virt = up["output"].as_str().unwrap().to_string();
    let during = rig.outputs();
    for b in &before {
        assert!(
            during.iter().any(|o| o.0 == b.0 && o.1),
            "{} changed without --blank: {during:?}",
            b.0
        );
    }
    assert!(during.iter().any(|o| o.0 == virt && o.1), "virtual output added");
    assert_eq!(rig.cli(&["status"])["blanked"].as_array().unwrap().len(), 0);
    assert_eq!(rig.cli(&["status"])["locked"], false);
    assert_eq!(rig.cli(&["stop"])["status"], "stopped");
    assert_eq!(rig.outputs(), before);
}

/// A kill -9 at every step of the disable loop must still put every output and
/// every window (output and rect) back exactly.
#[test]
fn blank_kill9_at_each_disable_restores_outputs_and_windows() {
    if !have_foot() {
        return;
    }
    for step in 1..=2u32 {
        let name = format!("blankk9step{step}");
        let Some(rig) = Rig::new(&name, 2) else {
            return;
        };
        for (app, out) in [("win-a", "HEADLESS-1"), ("win-b", "HEADLESS-2")] {
            place_window(&rig, app, out);
        }
        let before_outs = rig.outputs();
        let before_tree = tree_aspects(&rig);
        // The stub wrapper kills the supervisor (its parent) on the `step`-th
        // disable, so the loop dies part way through.
        let real = find_real_swaymsg();
        let wrapper = rig.root.join("bin/swaymsg");
        let count = rig.root.join("disable.count");
        fs::write(
            &wrapper,
            format!(
                "#!/bin/bash\ncase \"$*\" in\n  *disable*)\n    n=$(cat \"{count}\" 2>/dev/null || echo 0)\n    n=$((n+1))\n    echo \"$n\" > \"{count}\"\n    if [ \"$n\" = \"{step}\" ]; then kill -9 \"$PPID\"; fi\n    ;;\nesac\nexec \"{real}\" \"$@\"\n",
                count = count.display(),
                step = step,
                real = real,
            ),
        )
        .unwrap();
        fs::set_permissions(&wrapper, fs::Permissions::from_mode(0o755)).unwrap();
        let mut start = rig.start_cmd(&["--blank"]);
        let mut child = start
            .env("SWAYMSG", &wrapper)
            .env("DISABLE_COUNT", &count)
            .spawn()
            .unwrap();
        assert!(
            wait_until(30, || {
                rig.outputs() == before_outs
                    && !rig.state_exists()
                    && tree_aspects(&rig) == before_tree
            }),
            "step {step}: outputs/tree not restored. outputs={:?} tree={:?}",
            rig.outputs(),
            tree_aspects(&rig)
        );
        let _ = child.kill();
        let _ = child.wait();
        assert_eq!(rig.cli(&["status"])["status"], "idle");
        assert!(virtual_names(&rig, &before_outs).is_empty());
    }
}

/// --blank must never switch off another engine's live virtual output.
#[test]
fn blank_leaves_another_engine_virtual_output_alone() {
    if !have_foot() {
        return;
    }
    let Some(rig) = Rig::new("blankcast", 3) else {
        return;
    };
    // A third headless output stands in for taos-cast's live virtual output.
    let cast_out = "HEADLESS-3";
    rig.swaymsg(&["output", cast_out, "enable"]);
    let cast_dir = rig.rt.join("taos-cast");
    let st = taos_cast::state::State {
        receiver: "cast".into(),
        size: "1920x1080".into(),
        fps: 30,
        prior_outputs: vec![],
        virtual_output: Some(cast_out.into()),
        status: "running".into(),
        ..Default::default()
    };
    taos_cast::state::write(&cast_dir, &st).unwrap();
    let before = rig.outputs();
    let up = rig
        .start(&["--blank"])
        .unwrap_or_else(|e| panic!("start --blank: {e}"));
    let _ = up;
    assert!(
        rig.outputs().iter().any(|o| o.0 == cast_out && o.1),
        "{cast_out} was switched off by --blank: {:?}",
        rig.outputs()
    );
    for b in before.iter().filter(|b| b.0 != cast_out) {
        assert!(
            rig.outputs().iter().any(|o| o.0 == b.0 && !o.1),
            "{} was not blanked: {:?}",
            b.0,
            rig.outputs()
        );
    }
    assert_eq!(rig.cli(&["stop"])["status"], "stopped");
    assert!(
        wait_until(20, || {
            rig.outputs().iter().any(|o| o.0 == cast_out && o.1) && !rig.state_exists()
        }),
        "{cast_out} did not survive the restore: {:?}",
        rig.outputs()
    );
    for b in before.iter().filter(|b| b.0 != cast_out) {
        assert!(
            rig.outputs().iter().any(|o| o.0 == b.0 && o.1),
            "{} did not come back: {:?}",
            b.0,
            rig.outputs()
        );
    }
    // taos-cast's own record is untouched.
    assert!(
        taos_cast::state::read(&taos_cast::state::state_path(&cast_dir))
            .unwrap()
            .is_some()
    );
}

/// Two windows of the same app on two outputs must each return to their own
/// output, not collapse onto one.
#[test]
fn blank_restores_two_windows_of_the_same_app_to_their_own_outputs() {
    if !have_foot() {
        return;
    }
    let Some(rig) = Rig::new("blanksame", 2) else {
        return;
    };
    place_two_same_app(&rig, "dup", "HEADLESS-1", "HEADLESS-2");
    let before = windows_by_id(&rig);
    assert_eq!(before.len(), 2, "two same-app windows");
    let mut outs: Vec<&str> = before.values().map(|w| w.output.as_str()).collect();
    outs.sort();
    assert_eq!(outs, vec!["HEADLESS-1", "HEADLESS-2"]);
    let up = rig
        .start(&["--blank"])
        .unwrap_or_else(|e| panic!("start --blank: {e}"));
    let _ = up;
    assert_eq!(rig.cli(&["stop"])["status"], "stopped");
    assert!(
        wait_until(30, || windows_by_id(&rig) == before && !rig.state_exists()),
        "same-app windows did not return to their own outputs: {:?}",
        windows_by_id(&rig)
    );
}

#[cfg(feature = "media")]
#[test]
fn kill9_while_attached_also_stops_the_capture_child() {
    let Some(rig) = Rig::new("kill9cap", 2) else {
        return;
    };
    let before = rig.outputs();
    let up = rig.start(&[]).unwrap();
    let port = port_of(up["url"].as_str().unwrap());
    let creds = pair(&rig, port, "Phone");
    let mut c = ws_try(port, &creds).unwrap();
    assert_eq!(c.recv(3000).unwrap()["t"], "hello");
    c.send(&json!({"t": "attach"})).unwrap();
    assert!(
        wait_until(10, || rig.capture_pid().is_some_and(pid_alive)),
        "the capture child runs while attached"
    );
    let cap = rig.capture_pid().unwrap();
    let sup = rig.supervisor_pid();
    Command::new("kill")
        .args(["-KILL", &sup.to_string()])
        .status()
        .unwrap();
    let done = |r: &Rig| r.outputs() == before && !pid_alive(cap) && !r.state_exists();
    assert!(
        wait_until(30, || done(&rig)),
        "kill -9 left something behind: outputs restored {}, capture child {cap} gone {}, restore record gone {}",
        rig.outputs() == before,
        !pid_alive(cap),
        !rig.state_exists()
    );
}

#[cfg(feature = "media")]
#[test]
fn stop_while_attached_stops_the_capture_child() {
    let Some(rig) = Rig::new("stopcap", 1) else {
        return;
    };
    let before = rig.outputs();
    let up = rig.start(&[]).unwrap();
    let port = port_of(up["url"].as_str().unwrap());
    let creds = pair(&rig, port, "Phone");
    let mut c = ws_try(port, &creds).unwrap();
    assert_eq!(c.recv(3000).unwrap()["t"], "hello");
    c.send(&json!({"t": "attach"})).unwrap();
    assert!(wait_until(10, || rig.capture_pid().is_some_and(pid_alive)));
    let cap = rig.capture_pid().unwrap();
    assert_eq!(rig.cli(&["stop"])["status"], "stopped");
    assert!(!pid_alive(cap), "the capture child outlived stop");
    assert_eq!(rig.outputs(), before);
}

// --------------------------------------------------------------- refusals

#[test]
fn a_refused_start_leaves_the_desktop_untouched() {
    let Some(rig) = Rig::new("refuse", 2) else {
        return;
    };
    let before = rig.outputs();
    // A public address is refused by taos-input's network policy.
    let o = rig
        .cmd(BIN)
        .args([
            "--json",
            "start",
            "--size",
            SIZE,
            "--bind",
            "8.8.8.8",
            "--software",
        ])
        .output()
        .unwrap();
    assert!(!o.status.success());
    // An unreadable reserved-GPU config fails closed (never an empty list).
    let bad = rig.root.join("cfg/bad.json");
    fs::write(&bad, "{not json").unwrap();
    let o = rig
        .cmd(BIN)
        .args([
            "--json",
            "start",
            "--size",
            SIZE,
            "--bind",
            "127.0.0.1",
            "--allow-net",
            "127.0.0.1/32",
        ])
        .args(["--config"])
        .arg(&bad)
        .output()
        .unwrap();
    assert!(
        !o.status.success(),
        "{}",
        String::from_utf8_lossy(&o.stdout)
    );
    assert_eq!(rig.outputs(), before, "outputs changed by a refused start");
    assert!(
        wait_until(10, || !rig.state_exists()),
        "a refused start left a restore record"
    );
}

#[test]
fn a_second_start_is_refused_while_streaming() {
    let Some(rig) = Rig::new("twice", 1) else {
        return;
    };
    rig.start(&[]).unwrap();
    assert!(rig.start(&[]).is_err());
}

// ------------------------------------------------------------ authenticity

#[test]
fn nothing_is_accepted_without_valid_pairing() {
    let Some(rig) = Rig::new("auth", 1) else {
        return;
    };
    let up = rig.start(&[]).unwrap();
    let port = port_of(up["url"].as_str().unwrap());
    let host = format!("127.0.0.1:{port}");

    // No code minted: pairing is refused before it starts.
    assert!(pair_code(port, "123456", "x").is_err());

    // Pair for real, then try credentials that are well formed but wrong.
    let good = pair(&rig, port, "Phone");
    assert!(accepted(port, &good), "the paired device is accepted");
    let impostor = Creds {
        id: good.id,
        secret: taos_input::secure::new_secret(),
        engine_pub: good.engine_pub,
    };
    assert!(
        !accepted(port, &impostor),
        "a known id with a wrong device key"
    );
    let stranger = Creds {
        id: [9; 6],
        secret: taos_input::secure::new_secret(),
        engine_pub: good.engine_pub,
    };
    assert!(!accepted(port, &stranger), "an unknown device id");

    // A raw client that skips the handshake and just asks to attach gets nothing.
    let stream = connect_from(port, None).unwrap();
    let mut req =
        tungstenite::client::IntoClientRequest::into_client_request(format!("ws://{host}/ws"))
            .unwrap();
    req.headers_mut()
        .insert("Sec-WebSocket-Protocol", "taos-input.v2".parse().unwrap());
    let (mut raw, _) = tungstenite::client(req, stream).unwrap();
    let _ = raw.send(tungstenite::Message::text(r#"{"t":"attach"}"#));
    raw.get_mut()
        .set_read_timeout(Some(Duration::from_secs(3)))
        .ok();
    assert!(
        !matches!(raw.read(), Ok(tungstenite::Message::Binary(_))),
        "an unauthenticated client got a reply"
    );
    // And an attach never started a capture.
    assert!(
        rig.capture_pid().is_none(),
        "an unpaired client started the capture"
    );
}

#[test]
fn a_wrong_code_does_not_pair_and_the_owner_still_can() {
    let Some(rig) = Rig::new("code", 1) else {
        return;
    };
    let up = rig.start(&[]).unwrap();
    let port = port_of(up["url"].as_str().unwrap());
    let code = rig.cli(&["pair"])["code"].as_str().unwrap().to_string();
    let wrong = if code == "000000" { "000001" } else { "000000" };
    assert!(pair_code(port, wrong, "x").is_err());
    let owner = pair_code(port, &code, "Owner").expect("the right code pairs");
    assert!(accepted(port, &owner));
    assert!(
        pair_code(port, &code, "again").is_err(),
        "a code works once"
    );
}

#[test]
fn a_revoked_device_is_refused_and_a_connected_one_is_dropped() {
    let Some(rig) = Rig::new("revoke", 1) else {
        return;
    };
    let up = rig.start(&[]).unwrap();
    let port = port_of(up["url"].as_str().unwrap());
    let a = pair(&rig, port, "A");
    let b = pair(&rig, port, "B");
    let mut live = ws_try(port, &a).unwrap();
    assert_eq!(live.recv(3000).unwrap()["t"], "hello");
    let id = taos_input::auth::hex(&a.id);
    assert_eq!(rig.cli(&["revoke", &id])["ok"], true);
    assert!(!accepted(port, &a), "a revoked device is refused");
    assert!(accepted(port, &b), "the other device is unaffected");
    // The revoked session ends.
    assert!(wait_until(5, || live.recv(300).is_none() && ws_closed(&mut live)));
}

fn ws_closed(c: &mut Conn) -> bool {
    c.send(&json!({"t": "ping", "n": 1})).is_err() || c.recv(500).is_none()
}

// ------------------------------------------------------------------ media

#[cfg(feature = "media")]
#[test]
fn a_paired_client_gets_an_offer_and_an_unpaired_one_does_not() {
    let Some(rig) = Rig::new("offer", 1) else {
        return;
    };
    let up = rig.start(&[]).unwrap();
    let port = port_of(up["url"].as_str().unwrap());
    let creds = pair(&rig, port, "Phone");

    // Must succeed: the paired control.
    let mut c = ws_try(port, &creds).unwrap();
    let hello = c.recv(3000).unwrap();
    assert_eq!(hello["t"], "hello");
    assert_eq!(hello["media"], true);
    c.send(&json!({"t": "attach"})).unwrap();
    let mut offer = None;
    let t0 = Instant::now();
    while t0.elapsed() < Duration::from_secs(15) && offer.is_none() {
        if let Some(m) = c.recv(500) {
            assert_ne!(m["t"], "error", "{m}");
            if m["t"] == "offer" {
                offer = m["sdp"].as_str().map(String::from);
            }
        }
    }
    let sdp = offer.expect("a paired client gets an offer");
    // The settings come from the SDP the browser will actually see.
    let (profile, mode) = taos_stream::signal::h264_params(&sdp).expect("an H264 payload");
    assert_eq!(mode, "1", "packetization-mode=1 for Safari: {sdp}");
    assert!(
        ["42e0", "42c0", "4200"]
            .iter()
            .any(|p| profile.starts_with(p)),
        "constrained baseline (or baseline) profile-level-id, got {profile}"
    );
    assert!(
        !sdp.contains("a=candidate:") || !sdp.contains("srflx"),
        "no server reflexive candidates"
    );

    // Must fail: an unpaired client gets no offer, whatever it sends.
    let impostor = Creds {
        id: creds.id,
        secret: taos_input::secure::new_secret(),
        engine_pub: creds.engine_pub,
    };
    let mut gave_offer = false;
    if let Ok(mut c2) = ws_try(port, &impostor) {
        let _ = c2.send(&json!({"t": "attach"}));
        for _ in 0..6 {
            if c2
                .recv(500)
                .is_some_and(|m| m["t"] == "offer" || m["t"] == "hello")
            {
                gave_offer = true;
            }
        }
    }
    assert!(!gave_offer, "an unpaired client got a reply");
    let unknown = Creds {
        id: [7; 6],
        secret: taos_input::secure::new_secret(),
        engine_pub: creds.engine_pub,
    };
    assert!(!accepted(port, &unknown));
}

#[cfg(feature = "media")]
#[test]
fn the_candidates_offered_are_only_the_lan_address() {
    let Some(rig) = Rig::new("cands", 1) else {
        return;
    };
    let up = rig.start(&[]).unwrap();
    let port = port_of(up["url"].as_str().unwrap());
    let creds = pair(&rig, port, "Phone");
    let mut c = ws_try(port, &creds).unwrap();
    assert_eq!(c.recv(3000).unwrap()["t"], "hello");
    c.send(&json!({"t": "attach"})).unwrap();
    let t0 = Instant::now();
    while t0.elapsed() < Duration::from_secs(8) {
        if let Some(m) = c.recv(300) {
            if m["t"] == "ice" {
                let cand = m["cand"].as_str().unwrap();
                assert!(
                    cand.contains(" 127.0.0.1 "),
                    "advertised a candidate off the bind address: {cand}"
                );
            }
        }
    }
}

// ------------------------------------------------------- bound addresses

/// Every TCP and UDP socket the engine process holds while a client is
/// attached is bound to the one LAN address it serves on: nothing on
/// loopback, other interfaces, or the wildcard, and no UPnP (UDP 1900).
/// Needs a private LAN address on this machine (TAOS_E2E=1 fails without).
#[cfg(feature = "media")]
fn engine_sockets(pid: u32) -> Vec<(String, String)> {
    let o = Command::new("ss")
        .args(["-tunapH"])
        .output()
        .expect("ss (iproute2) is needed for this test");
    let tag = format!("pid={pid},");
    String::from_utf8_lossy(&o.stdout)
        .lines()
        .filter(|l| l.contains(&tag))
        .map(|l| {
            let f: Vec<&str> = l.split_whitespace().collect();
            (f[0].to_string(), f[4].to_string())
        })
        .collect()
}

#[cfg(feature = "media")]
#[test]
fn while_attached_every_socket_is_bound_to_the_lan_address_only() {
    let Some(rig) = Rig::new("sockets", 1) else {
        return;
    };
    let Some(lan) = taos_input::netpolicy::detect_lan_addr(&taos_input::netpolicy::Policy::lan())
    else {
        assert!(
            std::env::var("TAOS_E2E").is_err(),
            "TAOS_E2E=1 but this machine has no private LAN address"
        );
        eprintln!("skipping: no private LAN address");
        return;
    };
    let ip = lan.to_string();
    let up = rig.start(&["--bind", &ip]).unwrap();
    let port = port_of(up["url"].as_str().unwrap());
    let host = format!("{ip}:{port}");
    let code = rig.cli(&["pair"])["code"].as_str().unwrap().to_string();
    let creds = client::pair(
        || TcpStream::connect((ip.as_str(), port)),
        &host,
        &code,
        "Phone",
    )
    .expect("pairing");
    let stream = TcpStream::connect((ip.as_str(), port)).unwrap();
    let mut c = client::connect(stream, &host, None, &creds).expect("handshake");
    assert_eq!(c.recv(3000).unwrap()["t"], "hello");
    c.send(&json!({"t": "attach"})).unwrap();
    // Wait for the offer and the gathered candidates, so ICE has opened its sockets.
    let (mut offer, mut cands) = (false, 0);
    let t0 = Instant::now();
    while t0.elapsed() < Duration::from_secs(8) && !(offer && cands > 0) {
        if let Some(m) = c.recv(300) {
            offer |= m["t"] == "offer";
            cands += (m["t"] == "ice") as u32;
        }
    }
    assert!(
        offer && cands > 0,
        "attached (offer {offer}, candidates {cands})"
    );
    let socks = engine_sockets(rig.supervisor_pid());
    eprintln!("engine sockets while attached (lan {ip}): {socks:?}");
    assert!(
        socks.iter().any(|s| s.0 == "udp"),
        "ICE holds a UDP socket: {socks:?}"
    );
    assert!(
        socks.iter().any(|s| s.0 == "tcp"),
        "the listener is there: {socks:?}"
    );
    for (proto, local) in &socks {
        let (h, p) = local.rsplit_once(':').unwrap();
        assert_eq!(h, ip, "{proto} socket {local} is not on the LAN address");
        assert_ne!(p, "1900", "UPnP discovery socket {local}");
    }
}

// ------------------------------------------------- review follow-ups

#[test]
fn two_starts_at_once_cannot_both_pass() {
    let Some(rig) = Rig::new("race", 1) else {
        return;
    };
    let before = rig.outputs();
    let results: Vec<Result<Value, String>> = std::thread::scope(|s| {
        let hs: Vec<_> = (0..4).map(|_| s.spawn(|| rig.start(&[]))).collect();
        hs.into_iter().map(|h| h.join().unwrap()).collect()
    });
    let ok = results.iter().filter(|r| r.is_ok()).count();
    assert_eq!(ok, 1, "exactly one start may win: {results:?}");
    assert!(
        results
            .iter()
            .filter_map(|r| r.as_ref().err())
            .all(|e| e.contains("already") || e.contains("starting")),
        "the others say why: {results:?}"
    );
    assert_eq!(virtual_names(&rig, &before).len(), 1, "one virtual output");
    assert_eq!(rig.cli(&["stop"])["status"], "stopped");
    assert_eq!(rig.outputs(), before);
}

#[test]
fn a_flood_of_messages_ends_the_session_but_not_the_engine() {
    let Some(rig) = Rig::new("flood", 1) else {
        return;
    };
    let up = rig.start(&[]).unwrap();
    let port = port_of(up["url"].as_str().unwrap());
    let creds = pair(&rig, port, "Phone");
    let mut c = ws_try(port, &creds).unwrap();
    assert_eq!(c.recv(3000).unwrap()["t"], "hello");
    // a normal rate is fine
    for n in 0..20 {
        c.send(&json!({"t": "ping", "n": n})).unwrap();
    }
    let mut pongs = 0;
    while c.recv(300).is_some() {
        pongs += 1;
    }
    assert!(pongs >= 20, "a normal rate gets its answers ({pongs})");
    // a flood is cut off
    let mut sent_ok = true;
    for n in 0..3000 {
        if c.send(&json!({"t": "ping", "n": n})).is_err() {
            sent_ok = false;
            break;
        }
    }
    let _ = sent_ok;
    let mut answers = 0;
    while c.recv(500).is_some() {
        answers += 1;
    }
    assert!(
        answers < 1000,
        "the engine answered {answers} of 3000 flooded messages"
    );
    assert!(ws_closed(&mut c), "the flooding session is ended");
    // the engine is fine, and the same device can come back
    assert!(accepted(port, &creds));
}

#[cfg(feature = "media")]
#[test]
fn an_answer_with_a_public_address_is_refused_and_candidates_in_it_are_dropped() {
    let Some(rig) = Rig::new("answer", 1) else {
        return;
    };
    let up = rig.start(&[]).unwrap();
    let port = port_of(up["url"].as_str().unwrap());
    let creds = pair(&rig, port, "Phone");
    let mut c = ws_try(port, &creds).unwrap();
    assert_eq!(c.recv(3000).unwrap()["t"], "hello");
    c.send(&json!({"t": "attach"})).unwrap();
    let mut offer = None;
    let t0 = Instant::now();
    while t0.elapsed() < Duration::from_secs(10) && offer.is_none() {
        if let Some(m) = c.recv(300) {
            if m["t"] == "offer" {
                offer = m["sdp"].as_str().map(String::from);
            }
        }
    }
    let offer = offer.expect("an offer");
    // An answer whose connection address is public is refused outright.
    let bad = offer.replace("c=IN IP4 0.0.0.0", "c=IN IP4 8.8.8.8");
    assert_ne!(bad, offer, "the offer has a c= line to rewrite: {offer}");
    c.send(&json!({"t": "answer", "sdp": bad})).unwrap();
    let mut refused = false;
    let t0 = Instant::now();
    while t0.elapsed() < Duration::from_secs(5) && !refused {
        refused = c.recv(300).is_some_and(|m| m["t"] == "error");
    }
    assert!(refused, "an answer with a public c= line is refused");
    // A candidate smuggled inside an otherwise fine answer is removed and logged.
    let smuggled = format!(
        "{}\r\na=candidate:9 1 UDP 2122 8.8.8.8 9000 typ host\r\n",
        offer.trim_end()
    );
    c.send(&json!({"t": "answer", "sdp": smuggled})).unwrap();
    let log = rig.rt.join("taos-stream/supervisor.log");
    assert!(
        wait_until(5, || fs::read_to_string(&log).is_ok_and(|l| l
            .contains("dropped candidate")
            && l.contains("8.8.8.8"))),
        "the dropped candidate is logged"
    );
    // no socket of the engine has the public address as a peer
    let o = Command::new("ss").args(["-tunapH"]).output().unwrap();
    let pid = rig.supervisor_pid();
    assert!(
        !String::from_utf8_lossy(&o.stdout)
            .lines()
            .any(|l| l.contains(&format!("pid={pid},")) && l.contains("8.8.8.8")),
        "traffic to the public address"
    );
}

#[test]
fn a_start_is_refused_while_another_start_holds_the_lock() {
    let Some(rig) = Rig::new("lock", 1) else {
        return;
    };
    let before = rig.outputs();
    let dir = rig.rt.join("taos-stream");
    fs::create_dir_all(&dir).unwrap();
    // a live process holds the start lock (this test stands in for it)
    let me = std::process::id();
    let start = taos_cast::state::proc_start(me).unwrap();
    fs::write(dir.join("start.lock"), format!("{me} {start}")).unwrap();
    let e = rig.start(&[]).unwrap_err();
    assert!(e.contains("already in progress"), "{e}");
    assert_eq!(
        rig.outputs(),
        before,
        "the refused start touched the desktop"
    );
    assert!(!rig.state_exists());
    // once its holder is gone, a start goes through
    fs::write(dir.join("start.lock"), "999999 1").unwrap();
    rig.start(&[]).expect("a dead holder's lock is taken over");
    assert!(
        !dir.join("start.lock").exists(),
        "the lock is released after start"
    );
}
