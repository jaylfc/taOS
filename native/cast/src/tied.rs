// SPDX-License-Identifier: AGPL-3.0-or-later
//! A child process that the kernel ends together with the one that started it.
//!
//! The restore record names every child, but a supervisor that dies between
//! starting a child and writing it down would leave one nobody knows about: a
//! recording of the screen without an owner. So the child is first this
//! program again. It asks the kernel to be killed when its parent dies, checks
//! that the parent is still there, and only then becomes the real program
//! (the request, the pid and the pipes stay).
//!
//! The kernel looks at the THREAD that started the child: start it from the
//! thread that also owns it for as long as it runs.

use rustix::process::{getppid, set_parent_process_death_signal, Signal};
use std::os::unix::process::CommandExt;
use std::path::Path;
use std::process::Command;

/// The hidden first argument, handled by the `main` of each program that uses this.
pub const ARG: &str = "_tied";
/// This very program, also after an update has replaced its file.
pub const OWN: &str = "/proc/self/exe";

fn found(bin: &str) -> bool {
    if bin.contains('/') {
        return Path::new(bin).is_file();
    }
    std::env::var_os("PATH")
        .is_some_and(|p| std::env::split_paths(&p).any(|d| d.join(bin).is_file()))
}

/// The command that runs `bin` tied to this process. `own` is [`OWN`], or in a
/// test the path of a program that handles [`ARG`].
pub fn command(own: &str, bin: &str) -> Result<Command, String> {
    if !found(bin) {
        return Err(format!("start {bin}: not found"));
    }
    let mut c = Command::new(own);
    c.arg(ARG).arg(std::process::id().to_string()).arg(bin);
    Ok(c)
}

/// The child's side: `args` is the parent's pid, the program and its arguments.
/// Returns only when it did not become that program, with the reason.
pub fn run(args: &[String]) -> String {
    let [parent, bin, rest @ ..] = args else {
        return "nothing to run".into();
    };
    if let Err(e) = set_parent_process_death_signal(Some(Signal::KILL)) {
        return format!("cannot tie {bin} to its parent: {e}");
    }
    // The parent may have died before the line above: then no signal comes.
    let now = getppid().map(|p| p.as_raw_nonzero().get().to_string());
    if now.as_deref() != Some(parent.as_str()) {
        return format!("{bin} not started: its parent is gone");
    }
    format!("start {bin}: {}", Command::new(bin).args(rest).exec())
}
