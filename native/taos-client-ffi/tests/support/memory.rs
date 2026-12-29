// SPDX-License-Identifier: AGPL-3.0-or-later
//! The memory ops through the C ABI.
use super::*;

#[test]
fn memory_ops_round_trip() {
    let fake = Fake::start().expect("python3 fake controller");
    let sink = Arc::new(Sink::default());
    let c = new_client(&fake.url(), &sink, None);
    sign_in(c, &sink, 1);
    let ok = |id: u64, op: &str, args: &str| {
        assert_eq!(call(c, id, op, args), TAOS_OK);
        let (kind, v) = terminal(&sink, id);
        assert_eq!(kind, TAOS_EV_RESULT, "{op} failed: {v}");
        v
    };

    assert_eq!(ok(2, "memory.capabilities", "{}")["name"], "taosmd");
    let s = ok(3, "memory.stats", "{}");
    assert_eq!(s["kg"]["entities"], 184);
    assert!(s["vector"].is_null());
    assert_eq!(ok(4, "memory.catalog_stats", "{}")["days_cataloged"], 92);
    let found = ok(5, "memory.search", r#"{"query":"backup"}"#);
    assert_eq!(found[0]["id"], 41);
    assert!(
        !found.to_string().contains("fake-private"),
        "a host path crossed"
    );
    let day = found[0]["date"].as_str().unwrap().to_string();
    let on = ok(6, "memory.sessions_on", &format!(r#"{{"date":"{day}"}}"#));
    assert_eq!(on.as_array().unwrap().len(), 3);
    assert_eq!(
        ok(7, "memory.session", r#"{"id":41}"#)["archive_lines"]
            .as_array()
            .unwrap()
            .len(),
        3
    );
    assert_eq!(
        ok(8, "memory.index", &format!(r#"{{"date":"{day}"}}"#))[0]["split"]["skipped"],
        true
    );
    assert_eq!(ok(9, "memory.rebuild", "{}").as_array().unwrap().len(), 3);
    assert_eq!(ok(10, "memory.settings", "{}")["archive_compress_days"], 7);
    assert!(ok(11, "memory.settings_schema", "{}")["properties"].is_object());
    let changed = ok(
        12,
        "memory.set_settings",
        r#"{"changes":{"archive_compress_days":9}}"#,
    );
    assert_eq!(changed["archive_compress_days"], 9);
    ok(13, "memory.set_model", r#"{"model":"qwen3:4b"}"#);
    assert_eq!(ok(14, "memory.model", "{}")["model"], "qwen3:4b");
    ok(15, "memory.set_model", r#"{"clear":true}"#);
    let e = ok(
        16,
        "memory.set_endpoint",
        r#"{"url":"http://nowhere-box:7900"}"#,
    );
    assert_eq!(e["reachable"], false);
    assert_eq!(ok(17, "memory.endpoint", "{}")["is_local"], false);
    ok(
        18,
        "memory.set_agent_config",
        r#"{"name":"mira","config":{"strategy":"minimal","layers":[]}}"#,
    );
    assert_eq!(
        ok(19, "memory.agent_config", r#"{"name":"mira"}"#)["strategy"],
        "minimal"
    );
    // SAFETY: c came from new_client and is freed once.
    unsafe { taos_client_free(c) };
}
