// SPDX-License-Identifier: AGPL-3.0-or-later
mod common;

use common::*;
use wiremock::matchers::{method, path};
use wiremock::{Mock, ResponseTemplate};

async fn mount_terminals(server: &wiremock::MockServer, agent: &str) {
    get_fixture(server, &format!("/api/agents/{agent}/terminals"), "terminals_list.json").await;
}

#[tokio::test]
async fn terminals_list_decodes_its_fixture() {
    let (server, client) = signed_in().await;
    mount_terminals(&server, "scribe").await;
    let list = client.terminals().list("scribe").await.expect("list");
    assert_eq!(list.len(), 2);
    assert_eq!(list[0].id, "sess-1");
    assert_eq!(list[0].shortcut_idx, 0);
    assert_eq!(list[0].kind, "container-terminal");
    assert_eq!(list[1].id, "sess-2");
    assert_eq!(list[1].kind, "tui");
}

#[tokio::test]
async fn terminals_kill_posts_to_the_right_route() {
    let (server, client) = signed_in().await;
    mount(&server, "DELETE", "/api/agents/scribe/terminals/sess-1", r#"{"ok":true}"#).await;
    client
        .terminals()
        .kill("scribe", "sess-1")
        .await
        .expect("kill");
    let calls = find(&server, "DELETE", "/api/agents/scribe/terminals/sess-1").await;
    assert_eq!(calls.len(), 1);
}

#[tokio::test]
async fn terminals_restart_posts_to_the_right_route() {
    let (server, client) = signed_in().await;
    mount(&server, "POST", "/api/agents/scribe/terminals/sess-1/restart", r#"{"ok":true}"#).await;
    client
        .terminals()
        .restart("scribe", "sess-1")
        .await
        .expect("restart");
    let calls = find(&server, "POST", "/api/agents/scribe/terminals/sess-1/restart").await;
    assert_eq!(calls.len(), 1);
}
