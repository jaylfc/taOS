// SPDX-License-Identifier: AGPL-3.0-or-later
//! Routines. Answers are copied from `tinyagentos/routes/tasks.py` and
//! `scheduler/task_scheduler.py`.
mod common;

use common::*;
use taos_client::routines::{NewRoutine, RoutinePatch};
use taos_client::Error;
use wiremock::matchers::{method, path};
use wiremock::{Mock, ResponseTemplate};

const LIST: &str = r#"[
 {"id":3,"name":"Nightly backup","agent_name":null,"schedule":"0 2 * * *","command":"create_backup",
  "description":"","enabled":true,"last_run":1798423200,"next_run":1798509600},
 {"id":4,"name":"Morning brief","agent_name":"mira","schedule":"0 9 * * 1-5","command":"summarize",
  "description":"Yesterday in ten lines","enabled":false,"last_run":null,"next_run":null}]"#;

const PRESETS: &str = r#"[{"id":2,"name":"Health Checks","description":"Regular health monitoring tasks",
 "tasks":[{"name":"Backend Ping","schedule":"*/5 * * * *","command":"ping","description":"Every 5 min"}]}]"#;

#[tokio::test]
async fn list_and_presets_parse() {
    let (server, client) = signed_in().await;
    mount(&server, "GET", "/api/tasks", LIST).await;
    mount(&server, "GET", "/api/tasks/presets", PRESETS).await;
    let r = client.routines();
    let list = r.list().await.expect("list");
    assert_eq!(list.len(), 2);
    assert_eq!((list[0].id, list[0].enabled), (3, true));
    assert_eq!(list[0].agent_name, None);
    assert_eq!(list[0].next_run, Some(1798509600));
    assert_eq!(list[1].agent_name.as_deref(), Some("mira"));
    assert_eq!(list[1].last_run, None, "never due is not zero");
    let presets = r.presets().await.expect("presets");
    assert_eq!(presets[0].id, 2);
    assert_eq!(presets[0].tasks[0].schedule, "*/5 * * * *");
}

#[tokio::test]
async fn every_change_uses_its_route_and_body() {
    let (server, client) = signed_in().await;
    mount(&server, "POST", "/api/tasks", r#"{"status":"created","id":9}"#).await;
    mount(&server, "PUT", "/api/tasks/9", r#"{"status":"updated","id":9}"#).await;
    mount(&server, "DELETE", "/api/tasks/9", r#"{"status":"deleted","id":9}"#).await;
    mount(
        &server,
        "POST",
        "/api/tasks/presets/2/apply",
        r#"{"status":"applied","tasks_created":1}"#,
    )
    .await;
    let r = client.routines();
    let new = NewRoutine {
        name: "n".into(),
        schedule: "0 8 * * *".into(),
        command: "c".into(),
        agent_name: None,
        description: String::new(),
    };
    assert_eq!(r.create(&new).await.expect("create"), 9);
    let patch = RoutinePatch {
        enabled: Some(false),
        ..Default::default()
    };
    r.update(9, &patch).await.expect("update");
    r.remove(9).await.expect("remove");
    assert_eq!(r.apply_preset(2, "mira").await.expect("apply"), 1);

    let sent = |verb: &'static str, route: &'static str| {
        let server = &server;
        async move { body_text(&find(server, verb, route).await[0]) }
    };
    let created: serde_json::Value = serde_json::from_str(&sent("POST", "/api/tasks").await).unwrap();
    assert_eq!(
        created,
        serde_json::json!({"name":"n","schedule":"0 8 * * *","command":"c","agent_name":null,"description":""})
    );
    assert_eq!(sent("PUT", "/api/tasks/9").await, r#"{"enabled":false}"#);
    assert_eq!(
        sent("POST", "/api/tasks/presets/2/apply").await,
        r#"{"agent_name":"mira"}"#
    );
    assert!(find(&server, "POST", "/api/tasks/9/toggle").await.is_empty());
}

#[tokio::test]
async fn a_member_is_refused_the_list_too() {
    let (server, client) = signed_in().await;
    Mock::given(method("GET"))
        .and(path("/api/tasks"))
        .respond_with(
            ResponseTemplate::new(403).set_body_raw(r#"{"detail":"admin only"}"#, "application/json"),
        )
        .mount(&server)
        .await;
    assert!(matches!(
        client.routines().list().await,
        Err(Error::Forbidden { .. })
    ));
}

#[test]
fn a_patch_takes_no_other_field() {
    // the route has no agent_name on update; a silent drop would look like a change
    assert!(serde_json::from_str::<RoutinePatch>(r#"{"agent_name":"mira"}"#).is_err());
}
