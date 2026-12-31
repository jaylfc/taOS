// SPDX-License-Identifier: AGPL-3.0-or-later
//! Media path tests that need GStreamer but no compositor.
#![cfg(feature = "media")]

use std::fs;
use std::path::PathBuf;
use std::sync::mpsc;
use std::time::{Duration, Instant};
use taos_stream::encoder::{Choice, Kind};
use taos_stream::media::{CaptureChild, Media, Params};

const OWN: &str = env!("CARGO_BIN_EXE_taos-stream");

fn alive(pid: u32) -> bool {
    fs::read_to_string(format!("/proc/{pid}/stat")).is_ok_and(|s| !s.contains(") Z"))
}

fn wait_gone(pid: u32) -> bool {
    let t0 = Instant::now();
    while t0.elapsed() < Duration::from_secs(5) {
        if !alive(pid) {
            return true;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    false
}

/// A stub capture that records its pid and runs until killed.
fn stub(name: &str) -> (PathBuf, PathBuf) {
    let d = std::env::temp_dir().join(format!("tstream-media-{name}-{}", std::process::id()));
    let _ = fs::remove_dir_all(&d);
    fs::create_dir_all(&d).unwrap();
    let bin = d.join("capture");
    let pidf = d.join("pid");
    fs::write(
        &bin,
        format!("#!/bin/bash\necho $$ > {}\nexec sleep 30\n", pidf.display()),
    )
    .unwrap();
    fs::set_permissions(&bin, std::os::unix::fs::PermissionsExt::from_mode(0o755)).unwrap();
    (bin, pidf)
}

fn pid_of(pidf: &std::path::Path) -> Option<u32> {
    let t0 = Instant::now();
    while t0.elapsed() < Duration::from_secs(3) {
        if let Some(p) = fs::read_to_string(pidf)
            .ok()
            .and_then(|s| s.trim().parse().ok())
        {
            return Some(p);
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    None
}

fn params(bin: &std::path::Path, choice: Choice, audio: bool) -> Params {
    Params {
        width: 390,
        height: 844,
        fps: 30,
        output: "HEADLESS-9".into(),
        capture_bin: bin.display().to_string(),
        own_bin: OWN.into(),
        choice,
        audio,
        lan_ip: "127.0.0.1".parse().unwrap(),
        policy: taos_input::netpolicy::Policy::lan(),
    }
}

fn software() -> Choice {
    Choice {
        kind: Kind::Software,
        adapter: None,
        reason: "t".into(),
    }
}

#[test]
fn the_capture_guard_kills_the_child_when_dropped_even_while_unwinding() {
    let (bin, pidf) = stub("guard");
    let g = CaptureChild::spawn(OWN, &bin.display().to_string(), &[]).unwrap();
    let pid = pid_of(&pidf).expect("the stub ran");
    assert_eq!(g.pid(), pid);
    drop(g);
    assert!(wait_gone(pid), "dropping the guard left the child running");

    let (bin, pidf) = stub("unwind");
    let r = std::panic::catch_unwind(|| {
        let _g = CaptureChild::spawn(OWN, &bin.display().to_string(), &[]).unwrap();
        let _ = pid_of(&pidf);
        panic!("something after the spawn blew up");
    });
    assert!(r.is_err());
    let pid = pid_of(&pidf).unwrap();
    assert!(
        wait_gone(pid),
        "a panic after the spawn left the child running"
    );
}

#[test]
fn a_failed_pipeline_build_never_starts_the_capture() {
    let (bin, pidf) = stub("build");
    // a VA-API choice with no such element: the build fails
    let choice = Choice {
        kind: Kind::VaLowPower,
        adapter: Some("/dev/dri/renderD199".into()),
        reason: "t".into(),
    };
    let (tx, _rx) = mpsc::channel();
    let r = Media::start(&params(&bin, choice, false), tx, &|_| Ok(()));
    assert!(r.is_err());
    std::thread::sleep(Duration::from_millis(500));
    assert!(
        !pidf.exists(),
        "the capture child was started before the build failed"
    );
}

#[test]
fn a_pipeline_that_cannot_play_leaves_no_capture_child() {
    let (bin, pidf) = stub("play");
    // audio wanted but no PipeWire to connect to: the pipeline cannot go to PLAYING
    std::env::set_var("PIPEWIRE_REMOTE", "/nonexistent/pipewire-sock");
    let (tx, _rx) = mpsc::channel();
    let r = Media::start(&params(&bin, software(), true), tx, &|_| Ok(()));
    assert!(r.is_err(), "a pipeline that cannot play must not start");
    if let Some(pid) = fs::read_to_string(&pidf)
        .ok()
        .and_then(|s| s.trim().parse::<u32>().ok())
    {
        assert!(
            wait_gone(pid),
            "a failed start left the capture child {pid} running"
        );
    }
}

#[test]
fn a_tracking_failure_kills_the_child_it_just_spawned() {
    let (bin, _pidf) = stub("track");
    let (tx, _rx) = mpsc::channel();
    let seen = std::sync::Mutex::new(None);
    let r = Media::start(&params(&bin, software(), false), tx, &|pid| {
        *seen.lock().unwrap() = Some(pid);
        Err("cannot record it".into())
    });
    assert!(r.is_err());
    let pid = seen
        .lock()
        .unwrap()
        .expect("it was spawned and offered for tracking");
    assert!(wait_gone(pid), "the untracked child survived");
}

#[test]
fn the_child_is_tracked_the_moment_it_exists() {
    let (bin, pidf) = stub("tracked");
    let (tx, _rx) = mpsc::channel();
    let seen = std::sync::Mutex::new(None);
    let m = Media::start(&params(&bin, software(), false), tx, &|pid| {
        *seen.lock().unwrap() = Some((pid, alive(pid)));
        Ok(())
    })
    .unwrap();
    let (pid, was_alive) = seen.lock().unwrap().unwrap();
    assert!(was_alive);
    assert_eq!(Some(pid), pid_of(&pidf));
    assert_eq!(m.capture_pid(), pid);
    m.stop();
    assert!(wait_gone(pid));
}

#[test]
fn pin_ice_sets_the_address_and_turns_upnp_and_ice_tcp_off() {
    use gstreamer::prelude::*;
    gstreamer::init().unwrap();
    let wb = gstreamer::ElementFactory::make("webrtcbin")
        .build()
        .unwrap();
    let ice = wb.property::<gstreamer::glib::Object>("ice-agent");
    let agent = ice.property::<gstreamer::glib::Object>("agent");
    // defaults are the dangerous ones
    assert!(
        agent.property::<bool>("upnp"),
        "premise: UPnP is on by default"
    );
    assert!(
        ice.property::<bool>("ice-tcp"),
        "premise: ICE-TCP is on by default"
    );
    taos_stream::media::pin_ice(&wb, "127.0.0.1".parse().unwrap()).unwrap();
    assert!(!agent.property::<bool>("upnp"), "UPnP is off");
    assert!(!ice.property::<bool>("ice-tcp"), "ICE-TCP is off");
}

/// The `level_idc` in the offer for a picture of this size, from real frames.
fn offered_level(name: &str, width: u32, height: u32) -> u8 {
    use taos_stream::media::Event;
    let (bin, _) = stub(name);
    // Endless (black) frames instead of the idle stub.
    fs::write(&bin, "#!/bin/bash\nexec cat /dev/zero\n").unwrap();
    let mut p = params(&bin, software(), false);
    (p.width, p.height) = (width, height);
    let (tx, rx) = mpsc::channel();
    let m = Media::start(&p, tx, &|_| Ok(())).unwrap();
    let t0 = Instant::now();
    let mut out = None;
    while out.is_none() && t0.elapsed() < Duration::from_secs(20) {
        match rx.recv_timeout(Duration::from_millis(500)) {
            Ok(Event::Offer(sdp)) => out = Some(sdp),
            Ok(Event::Error(e)) => panic!("{name}: {e}"),
            _ => {}
        }
    }
    m.stop();
    let sdp = out.expect("an offer");
    let (id, _) = taos_stream::signal::h264_params(&sdp).expect("an H264 payload");
    u8::from_str_radix(&id[4..6], 16).unwrap()
}

#[test]
fn the_offer_states_a_level_that_fits_the_picture() {
    // 1170x2532 is 74 x 159 = 11766 macroblocks: level 5 is the first that
    // allows them (22080 a frame, 589824 a second; 5.0 is enough at 30 fps).
    assert!(offered_level("level-big", 1170, 2532) >= 50);
    // 390x844 fits level 3 (25 x 53 = 1325 macroblocks, limit 1620).
    assert_eq!(offered_level("level-small", 390, 844), 30);
}
