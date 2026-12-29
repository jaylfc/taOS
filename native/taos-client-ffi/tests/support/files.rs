// SPDX-License-Identifier: AGPL-3.0-or-later
//! The file ops (upload, download, http.download) and the quiet folder watch.
use super::*;

use std::path::{Path, PathBuf};

/// A scratch folder that goes away with the test.
struct Dir(PathBuf);

impl Dir {
    fn new(tag: &str) -> Dir {
        let p = std::env::temp_dir().join(format!("taos-ffi-{tag}-{}", std::process::id()));
        std::fs::create_dir_all(&p).unwrap();
        Dir(p)
    }
    fn path(&self, name: &str) -> String {
        self.0.join(name).to_str().unwrap().to_string()
    }
    fn names(&self) -> Vec<String> {
        let mut v: Vec<String> = std::fs::read_dir(&self.0)
            .unwrap()
            .map(|e| e.unwrap().file_name().to_string_lossy().into_owned())
            .collect();
        v.sort();
        v
    }
}

impl Drop for Dir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

struct Rig {
    fake: Fake,
    sink: Arc<Sink>,
    c: *mut TaosClient,
    dir: Dir,
    next: std::cell::Cell<u64>,
}

impl Rig {
    fn new(tag: &str) -> Rig {
        let fake = Fake::start().expect("python3 fake controller must start");
        let sink = Arc::new(Sink::default());
        let c = new_client(&fake.url(), &sink, None);
        sign_in(c, &sink, 1);
        Rig {
            fake,
            sink,
            c,
            dir: Dir::new(tag),
            next: std::cell::Cell::new(2),
        }
    }
    fn run(&self, op: &str, args: serde_json::Value) -> (c_int, serde_json::Value) {
        let id = self.next.get();
        self.next.set(id + 1);
        assert_eq!(call(self.c, id, op, &args.to_string()), TAOS_OK);
        terminal(&self.sink, id)
    }
    fn get(&self, path: &str, dest: &str, overwrite: bool) -> (c_int, serde_json::Value) {
        self.run(
            "files.download",
            serde_json::json!({"location": "project:demo", "path": path, "dest": dest, "overwrite": overwrite}),
        )
    }
}

impl Drop for Rig {
    fn drop(&mut self) {
        unsafe { taos_client_free(self.c) };
    }
}

#[test]
fn upload_sends_the_bytes_and_the_folder() {
    let r = Rig::new("up");
    let src = r.dir.path("notes.bin");
    let bytes: Vec<u8> = (0..200_000u32).map(|i| (i % 251) as u8).collect();
    std::fs::write(&src, &bytes).unwrap();
    let (k, v) = r.run(
        "files.upload",
        serde_json::json!({"location": "project:demo", "dir": "reports/2026", "path": src}),
    );
    assert_eq!(k, TAOS_EV_RESULT, "{v}");
    assert_eq!(v["path"], "reports/2026/notes.bin");
    assert_eq!(v["size"], 200_000);
    let back = r.dir.path("back.bin");
    let (k, v) = r.get("reports/2026/notes.bin", &back, false);
    assert_eq!(k, TAOS_EV_RESULT, "{v}");
    assert_eq!(std::fs::read(&back).unwrap(), bytes);
}

#[test]
fn a_missing_local_file_is_its_own_error_and_nothing_is_sent() {
    let r = Rig::new("nofile");
    let (k, v) = r.run(
        "files.upload",
        serde_json::json!({"location": "project:demo", "dir": "", "path": r.dir.path("absent")}),
    );
    assert_eq!((k, v["kind"].as_str()), (TAOS_EV_FAILED, Some("io")), "{v}");
    let (_, v) = r.run(
        "files.upload",
        serde_json::json!({"location": "project:demo", "dir": "", "path": "relative.txt"}),
    );
    assert_eq!(v["kind"], "invalid_input");
}

#[test]
fn download_writes_the_exact_bytes() {
    let r = Rig::new("down");
    r.fake.ctl(r##"{"blobs":{"a.md":"# Title\nbody\n"}}"##);
    let dest = r.dir.path("a.md");
    let (k, v) = r.get("a.md", &dest, false);
    assert_eq!(k, TAOS_EV_RESULT, "{v}");
    assert_eq!(v["bytes"], 13);
    assert_eq!(v["content_type"], "application/octet-stream");
    assert_eq!(v["dest"], dest.as_str());
    assert_eq!(std::fs::read(&dest).unwrap(), b"# Title\nbody\n");
    assert_eq!(r.dir.names(), ["a.md"], "no temporary file is left");
}

#[test]
fn an_existing_dest_is_refused_until_overwrite() {
    let r = Rig::new("exists");
    r.fake.ctl(r#"{"blobs":{"a.txt":"new"}}"#);
    let dest = r.dir.path("a.txt");
    std::fs::write(&dest, "mine").unwrap();
    let (k, v) = r.get("a.txt", &dest, false);
    assert_eq!(
        (k, v["kind"].as_str()),
        (TAOS_EV_FAILED, Some("conflict")),
        "{v}"
    );
    assert!(v["message"].as_str().unwrap().contains("already exists"));
    assert_eq!(std::fs::read_to_string(&dest).unwrap(), "mine");
    assert_eq!(r.fake.stat("download_requests"), 0);
    assert_eq!(r.get("a.txt", &dest, true).0, TAOS_EV_RESULT);
    assert_eq!(std::fs::read_to_string(&dest).unwrap(), "new");
}

#[test]
fn a_cut_transfer_leaves_no_dest_and_keeps_an_old_one() {
    let r = Rig::new("cut");
    r.fake
        .ctl(r#"{"blobs":{"a.txt":"0123456789abcdef"},"cut":true}"#);
    let dest = r.dir.path("a.txt");
    let (k, v) = r.get("a.txt", &dest, false);
    assert_eq!(
        (k, v["kind"].as_str()),
        (TAOS_EV_FAILED, Some("network")),
        "{v}"
    );
    assert!(r.dir.names().is_empty(), "{:?}", r.dir.names());
    std::fs::write(&dest, "mine").unwrap();
    assert_eq!(r.get("a.txt", &dest, true).0, TAOS_EV_FAILED);
    assert_eq!(std::fs::read_to_string(&dest).unwrap(), "mine");
    assert_eq!(r.dir.names(), ["a.txt"]);
}

#[test]
fn cancelling_stops_the_transfer_and_removes_the_temporary_file() {
    let r = Rig::new("cancel");
    r.fake
        .ctl(r#"{"blobs":{"a.txt":"0123456789abcdef"},"stall":true}"#);
    let dest = r.dir.path("a.txt");
    let args = serde_json::json!({"location": "project:demo", "path": "a.txt", "dest": dest});
    assert_eq!(call(r.c, 50, "files.download", &args.to_string()), TAOS_OK);
    wait_until(|| !r.dir.names().is_empty());
    assert_eq!(unsafe { taos_cancel(r.c, 50) }, TAOS_OK);
    wait_until(|| r.dir.names().is_empty());
}

fn wait_until(what: impl Fn() -> bool) {
    let end = Instant::now() + Duration::from_secs(5);
    while !what() {
        assert!(Instant::now() < end, "timed out");
        std::thread::sleep(Duration::from_millis(20));
    }
}

#[test]
fn a_local_write_failure_is_an_io_error() {
    let r = Rig::new("nodir");
    r.fake.ctl(r#"{"blobs":{"a.txt":"x"}}"#);
    let (k, v) = r.get("a.txt", &r.dir.path("no/such/a.txt"), false);
    assert_eq!((k, v["kind"].as_str()), (TAOS_EV_FAILED, Some("io")), "{v}");
}

#[test]
fn http_download_takes_controller_api_paths_only() {
    let r = Rig::new("http");
    r.fake.ctl(r#"{"blobs":{"snap.png":"PNG"}}"#);
    let dest = r.dir.path("snap.png");
    for bad in [
        "http://127.0.0.1:9/api/x",
        "//evil.example/api/x",
        "/auth/me",
        "/api/../auth/me",
        "/api/%2e%2E/auth/me",
        "/api/x/.\t./y",
        "/api\\..\\auth",
    ] {
        let (k, v) = r.run(
            "http.download",
            serde_json::json!({"path": bad, "dest": dest}),
        );
        assert_eq!(
            (k, v["kind"].as_str()),
            (TAOS_EV_FAILED, Some("invalid_input")),
            "{bad}: {v}"
        );
    }
    assert_eq!(r.fake.stat("download_requests"), 0);
    assert!(!Path::new(&dest).exists());
    let (k, v) = r.run(
        "http.download",
        serde_json::json!({"path": "/api/projects/demo/files/snap.png", "dest": dest}),
    );
    assert_eq!(k, TAOS_EV_RESULT, "{v}");
    assert_eq!(std::fs::read(&dest).unwrap(), b"PNG");
}

fn watch(r: &Rig, id: u64, query: &str) {
    let p = CString::new("/api/projects/demo/files/watch").unwrap();
    let q = CString::new(query).unwrap();
    assert_eq!(
        unsafe { taos_stream_open(r.c, id, p.as_ptr(), q.as_ptr()) },
        TAOS_OK
    );
}

#[test]
fn a_quiet_watch_outlives_the_idle_timeout() {
    let fake = Fake::start().expect("python3 fake controller must start");
    let sink = Arc::new(Sink::default());
    let u = CString::new(fake.url()).unwrap();
    let cfg = TaosConfig {
        base_url: u.as_ptr(),
        session_json: std::ptr::null(),
        bearer_token: std::ptr::null(),
        request_timeout_ms: 5000,
        connect_timeout_ms: 2000,
        sse_backoff_base_ms: 20,
        sse_backoff_cap_ms: 100,
        sse_idle_timeout_ms: 200,
    };
    let mut err = std::ptr::null_mut();
    let c = unsafe { taos_client_new(&cfg, Some(cb), Arc::as_ptr(&sink) as *mut c_void, &mut err) };
    sign_in(c, &sink, 1);
    let p = CString::new("/api/projects/demo/files/watch").unwrap();
    assert_eq!(
        unsafe { taos_stream_open(c, 9, p.as_ptr(), std::ptr::null()) },
        TAOS_OK
    );
    sink.wait_for(|e| e.iter().any(|x| x.0 == 9 && x.1 == TAOS_EV_STREAM_EVENT));
    std::thread::sleep(Duration::from_millis(900));
    let events = sink.events.lock().unwrap().clone();
    assert!(
        !events
            .iter()
            .any(|x| x.0 == 9 && x.1 == TAOS_EV_STREAM_RETRYING),
        "{events:?}"
    );
    assert_eq!(fake.stat("watch_total"), 1);
    unsafe { taos_client_free(c) };
}

#[test]
fn a_vanished_folder_arrives_as_an_error_event() {
    let r = Rig::new("gone");
    watch(&r, 9, r#"{"path":"gone"}"#);
    let ev = r
        .sink
        .wait_for(|e| e.iter().any(|x| x.0 == 9 && x.1 == TAOS_EV_STREAM_EVENT));
    let first = ev.iter().find(|x| x.0 == 9 && x.1 == TAOS_EV_STREAM_EVENT);
    let v: serde_json::Value = serde_json::from_str(&first.unwrap().2).unwrap();
    assert_eq!(v["event"], "error");
    assert_eq!(unsafe { taos_cancel(r.c, 9) }, TAOS_OK);
}
