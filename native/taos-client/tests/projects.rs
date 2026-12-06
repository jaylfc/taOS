// SPDX-License-Identifier: AGPL-3.0-or-later
mod common;

use common::*;
use serde_json::json;
use taos_client::projects::TaskStatus;
use wiremock::matchers::{body_json, method, path, query_param};
use wiremock::{Mock, ResponseTemplate};

#[tokio::test]
async fn task_list_decodes_and_keeps_unknown_status() {
    let (server, client) = signed_in().await;
    Mock::given(method("GET"))
        .and(path("/api/projects/prj-1/tasks"))
        .and(query_param("status", "open"))
        .respond_with(json_fixture("projects_tasks.json"))
        .mount(&server)
        .await;
    let items = client
        .projects()
        .tasks("prj-1", Some("open"))
        .await
        .expect("tasks");
    assert_eq!(items.len(), 3);
    assert_eq!(items[0].status, TaskStatus::Open);
    assert_eq!(items[0].labels, vec!["ui", "claimable"]);
    assert_eq!(
        items[0].created_at.as_ref().and_then(|t| t.epoch_secs()),
        Some(1_760_000_000.5)
    );
    assert_eq!(items[1].status, TaskStatus::Claimed);
    assert_eq!(items[1].parent_task_id.as_deref(), Some("tsk-aaaaaa"));
    assert_eq!(items[1].strike_count, 1);
    assert_eq!(items[2].status, TaskStatus::Unknown("frobnicated".into()));
    assert!(items[2].labels.is_empty());
}

type Case = (&'static str, &'static str, &'static str, serde_json::Value, serde_json::Value);

#[tokio::test]
async fn every_op_hits_its_documented_route() {
    let (server, client) = signed_in().await;
    let task = r#"{"id":"tsk-aaaaaa","project_id":"prj-1","title":"t","status":"claimed"}"#;
    let list = r#"{"items":[{"id":"x"}]}"#;
    let t = json!({"project_id":"prj-1","task_id":"tsk-aaaaaa"});
    let with = |extra: serde_json::Value| {
        let mut o = t.clone();
        for (k, v) in extra.as_object().unwrap() {
            o[k] = v.clone();
        }
        o
    };
    let cases: Vec<Case> = vec![
        ("projects.list", "GET", "/api/projects", json!({"status":"active"}), json!(null)),
        ("projects.get", "GET", "/api/projects/prj-1", json!({"id":"prj-1"}), json!(null)),
        ("tasks.ready", "GET", "/api/projects/prj-1/tasks/ready", json!({"project_id":"prj-1"}), json!(null)),
        ("tasks.get", "GET", "/api/projects/prj-1/tasks/tsk-aaaaaa", t.clone(), json!(null)),
        ("tasks.context", "GET", "/api/projects/tasks/tsk-aaaaaa/context", json!({"task_id":"tsk-aaaaaa"}), json!(null)),
        ("tasks.aggregate", "GET", "/api/projects/tasks/aggregate", json!({}), json!(null)),
        ("tasks.create", "POST", "/api/projects/prj-1/tasks", json!({"project_id":"prj-1","title":"N","labels":["a"]}), json!({"title":"N","body":"","priority":0,"labels":["a"]})),
        ("tasks.update", "PATCH", "/api/projects/prj-1/tasks/tsk-aaaaaa", with(json!({"patch":{"title":"X"}})), json!({"title":"X"})),
        ("tasks.claim", "POST", "/api/projects/prj-1/tasks/tsk-aaaaaa/claim", with(json!({"claimer_id":"u1"})), json!({"claimer_id":"u1"})),
        ("tasks.release", "POST", "/api/projects/prj-1/tasks/tsk-aaaaaa/release", with(json!({"releaser_id":"u1","strike":false})), json!({"releaser_id":"u1","strike":false})),
        ("tasks.close", "POST", "/api/projects/prj-1/tasks/tsk-aaaaaa/close", with(json!({"closed_by":"u1"})), json!({"closed_by":"u1"})),
        ("tasks.reopen", "POST", "/api/projects/prj-1/tasks/tsk-aaaaaa/reopen", with(json!({"reopened_by":"u1"})), json!({"reopened_by":"u1"})),
        ("tasks.unquarantine", "POST", "/api/projects/prj-1/tasks/tsk-aaaaaa/unquarantine", t.clone(), json!(null)),
        ("comments.list", "GET", "/api/projects/prj-1/tasks/tsk-aaaaaa/comments", t.clone(), json!(null)),
        ("comments.add", "POST", "/api/projects/prj-1/tasks/tsk-aaaaaa/comments", with(json!({"body":"hi","author_id":"u1"})), json!({"body":"hi","author_id":"u1"})),
        ("checklist.list", "GET", "/api/projects/prj-1/tasks/tsk-aaaaaa/checklist-items", t.clone(), json!(null)),
        ("checklist.add", "POST", "/api/projects/prj-1/tasks/tsk-aaaaaa/checklist-items", with(json!({"text":"step"})), json!({"text":"step"})),
        ("relationships.list", "GET", "/api/projects/prj-1/tasks/tsk-aaaaaa/relationships", t.clone(), json!(null)),
        ("relationships.add", "POST", "/api/projects/prj-1/tasks/tsk-aaaaaa/relationships", with(json!({"to_task_id":"tsk-bbbbbb","kind":"blocks"})), json!({"to_task_id":"tsk-bbbbbb","kind":"blocks"})),
        ("activity.list", "GET", "/api/projects/prj-1/activity", json!({"project_id":"prj-1","limit":20}), json!(null)),
    ];
    for (_op, verb, route, _, body) in &cases {
        let mut m = Mock::given(method(*verb)).and(path(*route));
        if !body.is_null() {
            m = m.and(body_json(body.clone()));
        }
        let single = route.ends_with("tsk-aaaaaa")
            || route.ends_with("/claim")
            || route.ends_with("/release")
            || route.ends_with("/close")
            || route.ends_with("/reopen")
            || route.ends_with("/unquarantine")
            || route.ends_with("/prj-1")
            || route.ends_with("/context");
        let resp = if single { task } else { list };
        m.respond_with(ResponseTemplate::new(200).set_body_raw(resp.to_string(), "application/json"))
            .expect(1)
            .mount(&server)
            .await;
    }
    for (op, _, _, args, _) in &cases {
        client
            .projects()
            .run(op, args.clone())
            .await
            .unwrap_or_else(|e| panic!("{op}: {e}"));
    }
    // `.expect(1)` is verified when the server drops: every route was hit exactly once.
}

#[tokio::test]
async fn a_conflict_surfaces_as_an_error_with_the_controller_words() {
    let (server, client) = signed_in().await;
    Mock::given(method("POST"))
        .and(path("/api/projects/prj-1/tasks/tsk-aaaaaa/claim"))
        .respond_with(
            ResponseTemplate::new(409)
                .set_body_raw(r#"{"error":"already claimed"}"#, "application/json"),
        )
        .mount(&server)
        .await;
    let e = client
        .projects()
        .run(
            "tasks.claim",
            json!({"project_id":"prj-1","task_id":"tsk-aaaaaa","claimer_id":"u1"}),
        )
        .await
        .expect_err("409");
    assert!(e.to_string().contains("already claimed"), "{e}");
}

#[tokio::test]
async fn unknown_op_is_refused() {
    let (_server, client) = signed_in().await;
    assert!(client
        .projects()
        .run("tasks.frobnicate", json!({}))
        .await
        .is_err());
}
