// SPDX-License-Identifier: AGPL-3.0-or-later
//! Shared engine state: who is paired, who is attached, what is being encoded.

use crate::encoder::Choice;
use std::net::IpAddr;
use std::path::PathBuf;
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
    attached: AtomicBool,
    stop: AtomicBool,
    state_lock: Mutex<()>,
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
            attached: AtomicBool::new(false),
            stop: AtomicBool::new(false),
            state_lock: Mutex::new(()),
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

    pub fn set_attached(&self, v: bool) {
        self.attached.store(v, Ordering::SeqCst);
    }

    pub fn attached(&self) -> bool {
        self.attached.load(Ordering::SeqCst)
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
        let _g = self.state_lock.lock().unwrap();
        let mut s = state::read(&state::state_path(&self.dir))?.ok_or("state file is gone")?;
        s.procs.push(Proc {
            role: role.into(),
            pid,
            start: state::proc_start(pid).unwrap_or(0),
        });
        state::write(&self.dir, &s)
    }

    pub fn untrack(&self, pid: u32) {
        let _g = self.state_lock.lock().unwrap();
        if let Ok(Some(mut s)) = state::read(&state::state_path(&self.dir)) {
            s.procs.retain(|p| p.pid != pid);
            let _ = state::write(&self.dir, &s);
        }
    }
}
