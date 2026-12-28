// SPDX-License-Identifier: AGPL-3.0-or-later
//! Providers and keys. Failure messages here are fixed sentences on purpose: a
//! dump in a failing run would print the test key.
mod common;

use std::time::Duration;

use common::*;
use taos_client::providers::{NewProvider, ProviderPatch};
use taos_client::{Client, Error};
use wiremock::matchers::{method, path};
use wiremock::{Mock, MockServer, ResponseTemplate};

const KEY: &str = "sk-test-NOT-A-KEY-7f3a9c";

/// Every mutating or reading call after the login, as `VERB /raw/path`.
async fn calls(server: &MockServer) -> Vec<String> {
    received(server)
        .await
        .iter()
        .filter(|r| r.url.path() != "/auth/login")
        .map(|r| format!("{} {}", r.method, r.url.path()))
        .collect()
}

async fn answer_everything(server: &MockServer, status: u16, body: String) {
    for verb in ["GET", "POST", "PUT", "PATCH", "DELETE"] {
        Mock::given(method(verb))
            .respond_with(
                ResponseTemplate::new(status).set_body_raw(body.clone(), "application/json"),
            )
            .with_priority(5)
            .mount(server)
            .await;
    }
}

#[tokio::test]
async fn beta59_answers_parse() {
    let (server, client) = signed_in().await;
    get_fixture(&server, "/api/providers", "providers_beta59.json").await;
    mount(
        &server,
        "GET",
        "/api/providers/types",
        r#"{"all":["a","b"],"cloud":["a"],"local":["b"]}"#,
    )
    .await;
    mount(
        &server,
        "POST",
        "/api/providers",
        r#"{"status":"added","name":"n"}"#,
    )
    .await;
    mount(
        &server,
        "POST",
        "/api/providers/test",
        r#"{"reachable":false,"response_ms":3,"models":[],"error":"Connection refused"}"#,
    )
    .await;

    let p = client.providers();
    let list = p.list().await.expect("list");
    let cloud = &list[0];
    assert_eq!(cloud.priority, Some(1));
    assert_eq!(cloud.response_ms, Some(210.0));
    assert_eq!(
        cloud.api_key_secret.as_deref(),
        Some("provider-cloud-main-key")
    );
    assert_eq!(cloud.lifecycle_state, None);
    assert_eq!(cloud.auto_manage, None);
    assert_eq!(cloud.models_seeded, None, "this controller does not say");
    let local = &list[1];
    assert_eq!(local.lifecycle_state.as_deref(), Some("stopped"));
    assert_eq!(local.auto_manage, Some(true));
    assert_eq!(local.keep_alive_minutes, Some(15));
    assert!(!local.enabled);
    let worker = &list[2];
    assert_eq!(worker.worker_name.as_deref(), Some("pc"));
    assert_eq!(worker.worker_platform.as_deref(), Some("linux"));
    let odd = &list[3];
    assert_eq!(
        (
            odd.priority,
            odd.response_ms,
            odd.keep_alive_minutes,
            odd.auto_manage
        ),
        (None, None, None, None),
        "wrong types read as unknown"
    );
    assert_eq!(odd.api_key_secret, None);
    assert_eq!(
        client.models().providers().await.expect("old call").len(),
        4
    );

    assert_eq!(p.types().await.expect("types").cloud, ["a"]);
    let new = NewProvider {
        name: "n".into(),
        kind: "openai".into(),
        ..Default::default()
    };
    assert_eq!(p.add(&new).await.expect("add").models_source, None);
    let t = p
        .test("ollama", "http://localhost:11434")
        .await
        .expect("test");
    assert!(!t.reachable);
    assert_eq!(t.error.as_deref(), Some("Connection refused"));
    let posted = find(&server, "POST", "/api/providers").await;
    assert_eq!(body_text(&posted[0]), r#"{"name":"n","type":"openai"}"#);
}

#[tokio::test]
async fn api_key_from_server_is_dropped() {
    let (server, client) = signed_in().await;
    get_fixture(&server, "/api/providers", "providers_beta59.json").await;
    let list = client.providers().list().await.expect("list");
    let shown = format!("{list:?}") + &serde_json::to_string(&list).expect("json");
    assert!(
        !shown.contains("INLINE") && !shown.contains("\"api_key\""),
        "the inline key survived"
    );
}

/// A provider whose key sits in the settings file does have a key: the row says so and nothing else.
/// Fixed messages only: a dump in a failing run would print the key.
#[tokio::test]
async fn inline_key_is_a_flag_and_never_a_value() {
    let (server, client) = signed_in().await;
    let rows = serde_json::json!([
        {"name": "inline", "type": "openai", "api_key": "sk-test-FLAG-NOT-A-KEY"},
        {"name": "empty", "type": "openai", "api_key": ""},
        {"name": "null", "type": "openai", "api_key": null},
        {"name": "odd", "type": "openai", "api_key": 7},
        {"name": "none", "type": "openai"},
    ]);
    Mock::given(method("GET"))
        .and(path("/api/providers"))
        .respond_with(ResponseTemplate::new(200).set_body_json(rows))
        .mount(&server)
        .await;
    let list = client.providers().list().await.unwrap();
    let flags: Vec<bool> = list.iter().map(|p| p.has_inline_key).collect();
    assert_eq!(flags, [true, false, false, false, false]);
    for text in [format!("{list:?}"), serde_json::to_string(&list).unwrap()] {
        assert!(!text.contains("sk-test-FLAG"), "the key is in the row");
    }
    assert_eq!(
        serde_json::to_value(&list[0]).unwrap()["has_inline_key"],
        true
    );
}

#[tokio::test]
async fn patch_never_deletes() {
    let (server, client) = signed_in().await;
    answer_everything(&server, 200, r#"{"status":"updated","name":"p"}"#.into()).await;
    let patch = ProviderPatch {
        url: Some("http://localhost:7833".into()),
        ..Default::default()
    };
    client.providers().patch("p", &patch).await.expect("patch");
    assert_eq!(calls(&server).await, ["PATCH /api/providers/p"]);
    let sent = &find(&server, "PATCH", "/api/providers/p").await[0];
    assert_eq!(body_text(sent), r#"{"url":"http://localhost:7833"}"#);
    assert_eq!(header(sent, "x-csrf-token").as_deref(), Some(CSRF));
}

#[tokio::test]
async fn names_are_encoded() {
    let (server, client) = signed_in().await;
    answer_everything(&server, 200, "{}".into()).await;
    let name = "my /?#% caf\u{e9}";
    let enc = "my%20%2F%3F%23%25%20caf%C3%A9";
    let p = client.providers();
    p.patch(name, &ProviderPatch::default())
        .await
        .expect("patch");
    p.remove(name).await.expect("remove");
    p.start(name).await.expect("start");
    p.stop(name, true).await.expect("stop");
    p.replace_key(name, KEY).await.expect("replace");
    p.delete_key(name).await.expect("delete key");
    assert_eq!(
        calls(&server).await,
        [
            format!("PATCH /api/providers/{enc}"),
            format!("DELETE /api/providers/{enc}"),
            format!("POST /api/providers/{enc}/start"),
            format!("POST /api/providers/{enc}/stop"),
            format!("PUT /api/secrets/{enc}"),
            format!("DELETE /api/secrets/{enc}"),
        ]
    );
    let stop = &find(&server, "POST", &format!("/api/providers/{enc}/stop")).await[0];
    assert_eq!(body_text(stop), r#"{"force":true}"#);
    // A dot segment would be folded away and reach another route.
    for bad in ["", ".", ".."] {
        assert!(matches!(p.remove(bad).await, Err(Error::InvalidInput(_))));
        assert!(matches!(
            p.delete_key(bad).await,
            Err(Error::InvalidInput(_))
        ));
    }
    assert_eq!(
        calls(&server).await.len(),
        6,
        "nothing sent for a dot segment"
    );
}

#[tokio::test]
async fn key_never_in_error_or_debug() {
    // Every shape a controller could echo a request back in.
    let shapes = [
        (500, format!("boom while saving {KEY}")),
        (400, format!(r#"{{"error":"bad value {KEY}"}}"#)),
        (400, format!(r#"{{"error":{{"message":"{KEY}"}}}}"#)),
        (401, format!(r#"{{"detail":"{KEY}"}}"#)),
        (403, format!(r#"{{"message":"{KEY}"}}"#)),
        (404, format!(r#"{{"detail":{{"input":"{KEY}"}}}}"#)),
        (409, format!(r#"{{"error":"exists","value":"{KEY}"}}"#)),
        (
            422,
            format!(r#"{{"detail":[{{"loc":["body","{KEY}"],"msg":"{KEY}"}}]}}"#),
        ),
        (429, format!(r#"{{"error":"{KEY}"}}"#)),
        (418, format!(r#"{{"input":"{KEY}"}}"#)),
    ];
    for (status, body) in shapes {
        let (server, client) = signed_in().await;
        answer_everything(&server, status, body).await;
        let p = client.providers();
        for result in [
            p.create_key("k", KEY, "d").await,
            p.replace_key("k", KEY).await,
        ] {
            let err = result.expect_err("refused");
            assert_eq!(err.status(), Some(status), "the status is kept");
            let shown = format!("{err} {err:?} {err:#?}");
            assert!(
                !shown.contains(KEY),
                "key echoed into an error, status {status}"
            );
        }
        assert!(
            !format!("{client:?} {p:?}").contains(KEY),
            "key in a debug print"
        );
        assert_eq!(
            calls(&server).await.len(),
            2,
            "both requests reached the controller"
        );
    }
    // No answer at all.
    let dead = Client::with_base_url("http://127.0.0.1:9").expect("client");
    let err = dead
        .providers()
        .create_key("k", KEY, "d")
        .await
        .expect_err("no server");
    assert!(matches!(err, Error::Transport(_)));
    assert!(
        !format!("{err} {err:?}").contains(KEY),
        "key in a transport error"
    );
    // An empty key is refused without quoting anything.
    assert!(matches!(
        dead.providers().replace_key("k", "").await,
        Err(Error::InvalidInput(_))
    ));
}

#[tokio::test]
async fn start_and_stop_outlast_the_ordinary_timeout() {
    let server = MockServer::start().await;
    Mock::given(method("POST"))
        .respond_with(
            ResponseTemplate::new(200)
                .set_body_raw("{}", "application/json")
                .set_delay(Duration::from_millis(600)),
        )
        .mount(&server)
        .await;
    let client = Client::builder()
        .base_url(server.uri())
        .request_timeout(Duration::from_millis(150))
        .build()
        .expect("client");
    let p = client.providers();
    p.start("x").await.expect("start waits");
    p.stop("x", false).await.expect("stop waits");
    p.test("ollama", "u")
        .await
        .expect("a test may start the program first");
}

#[tokio::test]
async fn agents_carry_their_permitted_models() {
    let (server, client) = signed_in().await;
    mount(
        &server,
        "GET",
        "/api/agents",
        r#"[{"name":"a","model":"m1","permitted_models":["m1","m2"]},{"name":"b","permitted_models":null}]"#,
    )
    .await;
    let agents = client.agents().list(false).await.expect("agents");
    assert_eq!(agents[0].permitted_models, ["m1", "m2"]);
    assert!(agents[1].permitted_models.is_empty());
}
