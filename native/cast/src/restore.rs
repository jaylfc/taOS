// SPDX-License-Identifier: AGPL-3.0-or-later
//! Idempotent restore: stop what we started, put the monitors back, remove the state.

use crate::state::{self, Proc, State};
use crate::sway;
use serde_json::Value;
use std::fs;
use std::path::Path;
use std::process::Command;
use std::time::{Duration, Instant};

const STALE_AFTER: Duration = Duration::from_secs(600);

pub fn signal(p: &Proc, sig: &str) {
    if state::alive(p) {
        let _ = Command::new("kill")
            .arg(format!("-{sig}"))
            .arg(p.pid.to_string())
            .status();
    }
}

/// Stop one process we started: TERM, then KILL after two seconds.
pub fn stop_proc(p: &Proc) {
    if p.pid == std::process::id() || !state::alive(p) {
        return;
    }
    signal(p, "TERM");
    let t0 = Instant::now();
    while state::alive(p) && t0.elapsed() < Duration::from_secs(2) {
        std::thread::sleep(Duration::from_millis(50));
    }
    signal(p, "KILL");
}

pub fn run_hook(cmd: &str) {
    let _ = Command::new("sh").arg("-c").arg(cmd).status();
}

/// Returns Ok(true) when something was restored, Ok(false) when there was nothing to do.
/// On failure the state is kept (as state.restoring) so a later call can finish the job.
pub fn restore(dir: &Path) -> Result<bool, String> {
    let live = state::state_path(dir);
    let held = state::restoring_path(dir);
    // Only one restorer wins the rename; a leftover from a failed run is taken over.
    let _ = fs::rename(&live, &held);
    // A leftover from a restorer that died long ago and keeps failing must not
    // refuse every later start: after ten minutes it is dropped with a warning.
    let stale = fs::metadata(&held)
        .and_then(|m| m.modified())
        .ok()
        .and_then(|t| t.elapsed().ok())
        .is_some_and(|age| age > STALE_AFTER);
    let st: State = match state::read(&held) {
        Ok(Some(s)) => s,
        Ok(None) => return Ok(false),
        Err(e) if stale => {
            eprintln!(
                "taos-cast: dropping an unreadable restore record older than ten minutes: {e}"
            );
            let _ = fs::remove_file(&held);
            return Ok(false);
        }
        Err(e) => return Err(e),
    };

    for p in &st.procs {
        stop_proc(p);
    }
    crate::codeview::remove(dir);
    let mut errors = vec![];
    // A monitor that was unplugged during the cast no longer exists: there is
    // nothing to put back, so it counts as restored (and is reported).
    let mut missing: Vec<String> = vec![];
    match sway::outputs() {
        Ok(list) => {
            for name in &st.prior_outputs {
                if !list.iter().any(|o| &o.name == name) {
                    missing.push(name.clone());
                }
            }
        }
        Err(e) => errors.push(e),
    }
    for name in st.prior_outputs.iter().filter(|n| !missing.contains(n)) {
        if let Err(e) = sway::enable(name) {
            errors.push(e);
        }
    }
    for name in &missing {
        eprintln!("taos-cast: output {name} is no longer present; nothing to restore for it");
    }
    // Put the blanked outputs (and the windows on them) back exactly where they
    // were: output positions and the output each window was on. taos-cast never
    // records a layout, so this is a no-op for it.
    if let Some(layout) = &st.layout {
        if let Err(e) = apply_layout(layout, st.virtual_output.as_deref()) {
            errors.push(format!("restore layout: {e}"));
        }
    }
    if let Some(v) = &st.virtual_output {
        // Already gone is fine; it is only an error if it is still listed.
        let _ = sway::unplug(v);
    }
    match sway::outputs() {
        Ok(list) => {
            for name in st.prior_outputs.iter().filter(|n| !missing.contains(n)) {
                if !list.iter().any(|o| &o.name == name && o.active) {
                    errors.push(format!("output {name} is not active again"));
                }
            }
            if let Some(v) = &st.virtual_output {
                if list.iter().any(|o| &o.name == v) {
                    errors.push(format!("virtual output {v} is still present"));
                }
            }
        }
        Err(e) => errors.push(e),
    }
    if let Some(u) = &st.unlock_cmd {
        run_hook(u);
    }
    if errors.is_empty() {
        let _ = fs::remove_file(&held);
        Ok(true)
    } else if stale {
        let _ = fs::remove_file(&held);
        Err(format!(
            "{} (record older than ten minutes dropped)",
            errors.join("; ")
        ))
    } else {
        Err(errors.join("; "))
    }
}

/// Re-apply a layout snapshot taken before blanking: put each output back at
/// its recorded position and move each window back to the output it was on.
/// A failed move does not stop the others; every failure is reported.
fn apply_layout(tree: &Value, virtual_output: Option<&str>) -> Result<(), String> {
    let mut ops: Vec<(String, i64, i64)> = vec![];
    let mut wins: Vec<(String, String)> = vec![];
    collect_layout(tree, None, virtual_output, &mut ops, &mut wins);
    let mut errors = vec![];
    for (name, x, y) in &ops {
        if let Err(e) = sway::command(&format!("output {name} position {x} {y}")) {
            errors.push(format!("position {name}: {e}"));
        }
    }
    for (con_id, output) in &wins {
        if let Err(e) = sway::command(&format!("[con_id=\"{con_id}\"] move output {output}")) {
            errors.push(format!("move con {con_id} -> {output}: {e}"));
        }
    }
    if errors.is_empty() {
        Ok(())
    } else {
        Err(errors.join("; "))
    }
}

fn collect_layout(
    node: &Value,
    output: Option<&str>,
    virtual_output: Option<&str>,
    ops: &mut Vec<(String, i64, i64)>,
    wins: &mut Vec<(String, String)>,
) {
    let rtype = node.get("type").and_then(Value::as_str);
    let output = if rtype == Some("output") {
        let name = node.get("name").and_then(Value::as_str).unwrap_or("");
        if virtual_output == Some(name) || name.starts_with("__") {
            // The virtual output is about to be unplugged; __i3 is managed by
            // sway. Leave both alone.
            return;
        }
        let rect = node.get("rect");
        let x = rect.and_then(|r| r.pointer("/x")).and_then(Value::as_i64).unwrap_or(0);
        let y = rect.and_then(|r| r.pointer("/y")).and_then(Value::as_i64).unwrap_or(0);
        ops.push((name.to_string(), x, y));
        Some(name)
    } else {
        output
    };
    if rtype == Some("con") {
        if let (Some(id), Some(_app), Some(out)) = (
            node.get("id").and_then(Value::as_i64),
            node.get("app_id").and_then(Value::as_str),
            output,
        ) {
            // Windows are matched by con_id, never app_id: two windows of the
            // same app must not collapse onto one output.
            wins.push((id.to_string(), out.to_string()));
        }
    }
    if let Some(nodes) = node.get("nodes").and_then(Value::as_array) {
        for c in nodes {
            collect_layout(c, output, virtual_output, ops, wins);
        }
    }
    if let Some(floating) = node.get("floating_nodes").and_then(Value::as_array) {
        for c in floating {
            collect_layout(c, output, virtual_output, ops, wins);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Two windows of the same app on two outputs must be recorded by con_id,
    /// never by app_id (which would collapse them onto one output).
    #[test]
    fn layout_records_windows_by_con_id_not_app_id() {
        let tree = serde_json::json!({
            "type": "root",
            "nodes": [{
                "type": "output",
                "name": "HEADLESS-1",
                "rect": {"x": 0, "y": 0},
                "nodes": [
                    {"type": "con", "id": 111, "app_id": "dup", "rect": {"x": 0, "y": 0}},
                    {"type": "con", "id": 222, "app_id": "dup", "rect": {"x": 0, "y": 0}}
                ]
            }]
        });
        let mut ops = vec![];
        let mut wins = vec![];
        collect_layout(&tree, None, None, &mut ops, &mut wins);
        let mut got = wins;
        got.sort();
        assert_eq!(
            got,
            vec![
                ("111".to_string(), "HEADLESS-1".to_string()),
                ("222".to_string(), "HEADLESS-1".to_string()),
            ],
            "windows are matched by con_id, not app_id"
        );
    }
}
