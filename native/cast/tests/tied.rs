// SPDX-License-Identifier: AGPL-3.0-or-later
//! A child started through `tied` never outlives the one that started it.
//! The real `taos-cast` binary plays the child's side.

use std::fs;
use std::io::{BufRead, BufReader};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};
use taos_cast::tied;

const BIN: &str = env!("CARGO_BIN_EXE_taos-cast");

fn running(pid: u32) -> bool {
    fs::read_to_string(format!("/proc/{pid}/stat"))
        .is_ok_and(|s| !s.contains(") Z") && !s.contains(") X"))
}

fn gone(pid: u32) -> bool {
    let t0 = Instant::now();
    while running(pid) && t0.elapsed() < Duration::from_secs(5) {
        std::thread::sleep(Duration::from_millis(20));
    }
    !running(pid)
}

fn name(pid: u32) -> String {
    fs::read_to_string(format!("/proc/{pid}/comm")).unwrap_or_default()
}

fn becomes_sleep(pid: u32) -> bool {
    let t0 = Instant::now();
    while name(pid).trim() != "sleep" && t0.elapsed() < Duration::from_secs(5) {
        std::thread::sleep(Duration::from_millis(5));
    }
    name(pid).trim() == "sleep"
}

#[allow(clippy::zombie_processes)] // that nobody waits for it is the case
#[test]
fn it_ends_when_the_thread_that_started_it_ends_without_stopping_it() {
    let pid = std::thread::spawn(|| {
        let mut c = tied::command(BIN, "sleep").unwrap();
        let child = c.arg("300").spawn().unwrap();
        let pid = child.id();
        assert!(becomes_sleep(pid), "it became the real program, same pid");
        std::thread::sleep(Duration::from_millis(200));
        assert!(running(pid), "it runs as long as its owner does");
        pid // the child is dropped here, which stops nothing
    })
    .join()
    .unwrap();
    assert!(gone(pid), "the child outlived its owner");
}

#[test]
fn it_ends_when_its_parent_is_killed_before_anyone_wrote_it_down() {
    let mut parent = Command::new("bash")
        .args(["-c", "\"$0\" _tied $$ sleep 300 & echo $!; wait", BIN])
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut line = String::new();
    BufReader::new(parent.stdout.take().unwrap())
        .read_line(&mut line)
        .unwrap();
    let pid: u32 = line.trim().parse().unwrap();
    assert!(becomes_sleep(pid));
    parent.kill().unwrap(); // SIGKILL: nothing of the parent runs any more
    parent.wait().unwrap();
    assert!(gone(pid), "the child outlived its killed parent");
}

#[test]
fn it_does_not_start_when_its_parent_is_gone_already() {
    let mark = std::env::temp_dir().join(format!("taos-tied-{}", std::process::id()));
    let o = Command::new(BIN)
        .args([tied::ARG, "1", "touch"]) // not the parent of this one
        .arg(&mark)
        .output()
        .unwrap();
    assert!(!o.status.success());
    assert!(String::from_utf8_lossy(&o.stderr).contains("its parent is gone"));
    assert!(!mark.exists(), "the program ran without an owner");
}

#[test]
fn a_missing_program_is_said_before_anything_starts() {
    let e = tied::command(BIN, "taos-no-such-recorder").unwrap_err();
    assert_eq!(e, "start taos-no-such-recorder: not found");
}
