// SPDX-License-Identifier: AGPL-3.0-or-later
//! Shared engine state: who is paired, who is attached, what is being encoded.

use crate::encoder::Choice;
use std::net::IpAddr;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Instant;
use taos_cast::state::{self, Proc};
use taos_input::auth::Auth;
use taos_input::netpolicy::Policy;
use taos_input::secure::Identity;

#[derive(Clone, Debug)]
pub struct Settings {
    pub width: u32,
    pub height: u32,
    pub fps: u32,
    /// The virtual output being captured (and only that one).
    pub output: String,
    pub choice: Choice,
    pub audio: bool,
    pub capture_bin: String,
    pub lan_ip: IpAddr,
}

pub struct Engine {
    pub auth: Auth,
    pub identity: Identity,
    pub hosts: Vec<String>,
    pub policy: Policy,
    pub url: String,
    pub set: Settings,
    /// The runtime directory holding the restore record.
    pub dir: PathBuf,
    pub started: Instant,
    active: Mutex<Option<(String, Arc<AtomicBool>)>>,
    /// The claim of the session that is attached, if any.
    attached: Mutex<Option<Arc<AtomicBool>>>,
    stop: AtomicBool,
}

impl Engine {
    pub fn new(
        auth: Auth,
        identity: Identity,
        hosts: Vec<String>,
        policy: Policy,
        url: String,
        set: Settings,
        dir: PathBuf,
    ) -> Arc<Engine> {
        Arc::new(Engine {
            auth,
            identity,
            hosts,
            policy,
            url,
            set,
            dir,
            started: Instant::now(),
            active: Mutex::new(None),
            attached: Mutex::new(None),
            stop: AtomicBool::new(false),
        })
    }

    /// One viewer at a time: a new one displaces the old.
    pub fn claim(&self, device: &str) -> Arc<AtomicBool> {
        let mut g = self.active.lock().unwrap();
        if let Some((_, old)) = g.take() {
            old.store(true, Ordering::SeqCst);
        }
        let kick = Arc::new(AtomicBool::new(false));
        *g = Some((device.to_string(), kick.clone()));
        kick
    }

    pub fn release(&self, kick: &Arc<AtomicBool>) {
        let mut g = self.active.lock().unwrap();
        if matches!(&*g, Some((_, k)) if Arc::ptr_eq(k, kick)) {
            *g = None;
        }
    }

    pub fn connected_device(&self) -> Option<String> {
        self.active.lock().unwrap().as_ref().map(|(d, _)| d.clone())
    }

    pub fn kick_device(&self, device: &str) {
        if let Some((d, k)) = &*self.active.lock().unwrap() {
            if d == device {
                k.store(true, Ordering::SeqCst);
            }
        }
    }

    /// Mark this viewer (identified by its claim) attached or not. A session
    /// that was displaced and winds down late can only clear its own mark,
    /// never the new viewer's.
    pub fn set_attached(&self, owner: &Arc<AtomicBool>, v: bool) {
        let mut g = self.attached.lock().unwrap();
        if v {
            *g = Some(owner.clone());
        } else if matches!(&*g, Some(o) if Arc::ptr_eq(o, owner)) {
            *g = None;
        }
    }

    pub fn attached(&self) -> bool {
        self.attached.lock().unwrap().is_some()
    }

    pub fn request_stop(&self) {
        self.stop.store(true, Ordering::SeqCst);
    }

    pub fn stopping(&self) -> bool {
        self.stop.load(Ordering::SeqCst)
    }

    /// Record a child process in the restore record the moment it exists, so
    /// a crash of this process never leaves it running.
    pub fn track(&self, role: &str, pid: u32) -> Result<(), String> {
        update_state(&self.dir, |s| {
            s.procs.push(Proc {
                role: role.into(),
                pid,
                start: state::proc_start(pid).unwrap_or(0),
            })
        })
    }

    pub fn untrack(&self, pid: u32) {
        let _ = update_state(&self.dir, |s| s.procs.retain(|p| p.pid != pid));
    }
}

/// Read, change and write the restore record. Every writer in this process
/// (the supervisor and any session) goes through here, under one lock.
pub fn update_state(dir: &Path, f: impl FnOnce(&mut state::State)) -> Result<(), String> {
    static LOCK: Mutex<()> = Mutex::new(());
    let _g = LOCK.lock().unwrap_or_else(|e| e.into_inner());
    let mut s = state::read(&state::state_path(dir))?.ok_or("state file is gone")?;
    f(&mut s);
    state::write(dir, &s)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn engine(tag: &str) -> (Arc<Engine>, PathBuf) {
        let d = std::env::temp_dir().join(format!("tstream-eng-{tag}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        let auth = Auth::open(&d.join("devices.json")).unwrap();
        let identity = Identity::load_or_create(&d.join("identity.key")).unwrap();
        let set = Settings {
            width: 390,
            height: 844,
            fps: 30,
            output: "HEADLESS-9".into(),
            choice: Choice {
                kind: crate::encoder::Kind::Software,
                adapter: None,
                reason: "t".into(),
            },
            audio: false,
            capture_bin: "x".into(),
            lan_ip: "127.0.0.1".parse().unwrap(),
        };
        let e = Engine::new(
            auth,
            identity,
            vec![],
            Policy::lan(),
            "u".into(),
            set,
            d.clone(),
        );
        (e, d)
    }

    #[test]
    fn a_displaced_session_cannot_clear_the_new_sessions_attached_state() {
        let (e, d) = engine("stale");
        let a = e.claim("dev-a");
        e.set_attached(&a, true);
        assert!(e.attached());
        let b = e.claim("dev-b"); // displaces a
        e.set_attached(&b, true);
        // the old session winds down late and clears "its" state
        e.set_attached(&a, false);
        assert!(
            e.attached(),
            "a stale session cleared the live session's state"
        );
        e.set_attached(&b, false);
        assert!(!e.attached());
        let _ = std::fs::remove_dir_all(d);
    }

    #[test]
    fn concurrent_record_updates_are_not_lost() {
        let (_e, d) = engine("upd");
        state::write(&d, &state::State::default()).unwrap();
        let hs: Vec<_> = (0..8u32)
            .map(|t| {
                let d = d.clone();
                std::thread::spawn(move || {
                    for i in 0..40u32 {
                        update_state(&d, |s| {
                            s.procs.push(Proc {
                                role: format!("t{t}"),
                                pid: t * 1000 + i,
                                start: 0,
                            })
                        })
                        .unwrap();
                    }
                })
            })
            .collect();
        for h in hs {
            h.join().unwrap();
        }
        let s = state::read(&state::state_path(&d)).unwrap().unwrap();
        assert_eq!(s.procs.len(), 320, "updates were lost");
        let _ = std::fs::remove_dir_all(d);
    }
}
