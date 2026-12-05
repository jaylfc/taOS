// SPDX-License-Identifier: AGPL-3.0-or-later
mod common;

use common::*;
use wiremock::matchers::{method, path};
use wiremock::{Mock, ResponseTemplate};

async fn mount_shortcuts(server: &wiremock::MockServer, agent: &str) {
    get_fixture(server, &format!("/api/agents/{agent}/shortcuts"), "shortcuts_list.json").await;
}

#[tokio::test]
async fn shortcuts_list_decodes_its_fixture() {
    let (server, client) = signed_in().await;
    mount_shortcuts(&server, "scribe").await;
    let list = client.shortcuts().list("scribe").await.expect("list");
    assert_eq!(list.len(), 3);
    assert_eq!(list[0].idx, 0);
    assert_eq!(list[0].kind, "container-terminal");
    assert_eq!(list[0].label, "Container shell");
    assert_eq!(list[0].icon, "terminal");
    assert_eq!(list[1].kind, "tui");
    assert_eq!(list[1].label, "Hermes TUI");
    assert_eq!(list[2].kind, "dashboard");
    // requires_capability is consumed by the server, never exposed.
    let dump = serde_json::to_string(&list).unwrap();
    assert!(!dump.contains("requires_capability"));
}

#[tokio::test]
async fn shortcuts_launch_decodes_its_fixture() {
    let (server, client) = signed_in().await;
    let body = fixture("shortcuts_launch.json");
    Mock::given(method("POST"))
        .and(path("/api/agents/scribe/shortcuts/0/launch"))
        .respond_with(
            ResponseTemplate::new(200).set_body_raw(body, "application/json"),
        )
        .mount(&server)
        .await;
    let launch = client.shortcuts().launch("scribe", 0).await.expect("launch");
    assert_eq!(
        launch.redirect_url,
        "http://127.0.0.1:6969/redeem?t=abcdef123456"
    );
    assert_eq!(launch.expires_in, 30);
}

#[tokio::test]
async fn shortcuts_list_unknown_agent_is_404() {
    let (server, client) = signed_in().await;
    Mock::given(method("GET"))
        .and(path("/api/agents/ghost/shortcuts"))
        .respond_with(
            ResponseTemplate::new(404).set_body_raw(r#"{"error":"Agent not found"}"#, "application/json"),
        )
        .mount(&server)
        .await;
    assert!(matches!(
        client.shortcuts().list("ghost").await,
        Err(taos_client::Error::NotFound { .. })
    ));
}
