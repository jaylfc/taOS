// SPDX-License-Identifier: AGPL-3.0-or-later
//! The provider and secret ops through the C ABI. Failure messages are fixed
//! sentences: a dump in a failing run would print the test key.
use super::*;

const KEY: &str = "sk-test-NOT-A-KEY-ffi-51c2";

fn run(
    c: *mut TaosClient,
    sink: &Sink,
    id: u64,
    op: &str,
    args: serde_json::Value,
) -> (c_int, serde_json::Value) {
    assert_eq!(call(c, id, op, &args.to_string()), TAOS_OK);
    terminal(sink, id)
}

#[test]
fn providers_round_trip_and_the_key_stays_out_of_every_event() {
    let fake = Fake::start().expect("python3 fake controller");
    let sink = Arc::new(Sink::default());
    let c = new_client(&fake.url(), &sink, None);
    sign_in(c, &sink, 1);
    let stats = || -> serde_json::Value {
        serde_json::from_str(&fake.http("GET", "/__fake/stats", "")).unwrap()
    };
    let ok = |id: u64, op: &str, args: serde_json::Value| {
        let (kind, v) = run(c, &sink, id, op, args);
        assert_eq!(kind, TAOS_EV_RESULT, "{op} failed");
        v
    };
    let j = |s: &str| -> serde_json::Value { serde_json::from_str(s).unwrap() };

    assert!(ok(2, "providers.types", j("{}"))["cloud"].is_array());
    let first = ok(3, "providers.list", j("{}"));
    // the fake's "openai" row carries its key inline: the answer says so and drops it
    assert_eq!(first[0]["has_inline_key"], true);
    assert!(
        !first.to_string().contains("sk-must"),
        "an inline key crossed the C ABI"
    );
    let before = first.as_array().unwrap().len();
    ok(
        4,
        "secrets.create",
        serde_json::json!({"name": "my key", "value": KEY}),
    );
    assert_eq!(stats()["secrets"].as_object().unwrap().len(), 1);
    ok(
        5,
        "providers.add",
        j(r#"{"name":"new one","type":"openrouter","api_key_secret":"my key"}"#),
    );
    ok(
        6,
        "providers.patch",
        j(r#"{"name":"new one","patch":{"enabled":false}}"#),
    );
    ok(7, "providers.stop", j(r#"{"name":"new one","force":true}"#));
    ok(8, "providers.start", j(r#"{"name":"new one"}"#));
    let list = ok(9, "providers.list", j("{}"));
    let row = list
        .as_array()
        .unwrap()
        .iter()
        .find(|p| p["name"] == "new one")
        .expect("added");
    assert_eq!(row["enabled"], false);
    assert_eq!(row["api_key_secret"], "my key");
    assert_eq!(row["lifecycle_state"], "running");
    assert_eq!(row["models_seeded"], serde_json::Value::Null);
    ok(
        10,
        "secrets.replace",
        serde_json::json!({"name": "my key", "value": KEY}),
    );
    ok(11, "providers.remove", j(r#"{"name":"new one"}"#));
    ok(12, "secrets.delete", j(r#"{"name":"my key"}"#));
    assert_eq!(stats()["secrets"].as_object().unwrap().len(), 0);
    assert_eq!(
        ok(13, "providers.list", j("{}")).as_array().unwrap().len(),
        before
    );
    let calls = stats()["provider_calls"].to_string();
    assert!(
        calls.contains("PATCH /api/providers/new%20one"),
        "patched in place"
    );
    assert_eq!(calls.matches("DELETE /api/providers/").count(), 1);

    let mut id = 20;
    for shape in [
        "raw_text",
        "error_string",
        "detail_object",
        "detail_list",
        "conflict",
    ] {
        fake.ctl(&format!(r#"{{"echo_secret":"{shape}"}}"#));
        for op in ["secrets.create", "secrets.replace"] {
            id += 1;
            let (kind, v) = run(
                c,
                &sink,
                id,
                op,
                serde_json::json!({"name": "k", "value": KEY}),
            );
            assert_eq!(kind, TAOS_EV_FAILED);
            assert!(!v.to_string().contains(KEY), "key echoed, shape {shape}");
        }
    }
    // Wrong argument types must not quote what was sent.
    for (op, args) in [
        (
            "secrets.create",
            serde_json::json!({"name": 1, "value": KEY}),
        ),
        (
            "secrets.create",
            serde_json::json!({"name": "k", "value": [KEY]}),
        ),
        (
            "providers.patch",
            serde_json::json!({"name": "k", "patch": {"api_key": KEY}}),
        ),
        (
            "providers.patch",
            serde_json::json!({"name": "k", "patch": {"enabled": KEY}}),
        ),
    ] {
        id += 1;
        let (kind, v) = run(c, &sink, id, op, args);
        assert_eq!(kind, TAOS_EV_FAILED);
        assert!(!v.to_string().contains(KEY), "key quoted by {op}");
    }
    let events = sink.events.lock().unwrap();
    assert!(!events.iter().any(|e| e.2.contains(KEY)), "key in an event");
    drop(events);
    unsafe { taos_client_free(c) };
}

#[test]
fn a_member_reads_providers_and_changes_nothing() {
    let fake = Fake::start().expect("python3 fake controller");
    let sink = Arc::new(Sink::default());
    let c = new_client(&fake.url(), &sink, None);
    sign_in(c, &sink, 1);
    fake.ctl(r#"{"member":true}"#);
    assert_eq!(
        run(c, &sink, 2, "providers.list", serde_json::json!({})).0,
        TAOS_EV_RESULT
    );
    let (kind, v) = run(
        c,
        &sink,
        3,
        "providers.remove",
        serde_json::json!({"name": "openai"}),
    );
    assert_eq!(
        (kind, v["kind"].as_str()),
        (TAOS_EV_FAILED, Some("forbidden"))
    );
    unsafe { taos_client_free(c) };
}
