// SPDX-License-Identifier: AGPL-3.0-or-later
//! Memory: stats, the session catalog, sorting, settings and agent settings.
//! Answers are shaped like `routes/memory_management.py`, `routes/catalog.py`,
//! `routes/librarian.py` and `taosmd` 0.4.0.
mod common;

use common::*;
use serde_json::json;
use taos_client::memory::IndexRequest;
use taos_client::Error;
use wiremock::matchers::{method, path, query_param};
use wiremock::{Mock, ResponseTemplate};

const STATS: &str = r#"{"kg":{"entities":41,"triples":90,"active_triples":72},"vector":{},
  "archive":{"total_events":1204,"oldest_event":1790000000.5,"newest_event":1798000000.0,
  "active_files":3,"compressed_files":9,"disk_usage_mb":12.4,"user_tracking_enabled":true},
  "catalog":{},"crystals":{}}"#;

/// One row as `SessionCatalog._format` returns it, host paths included.
const ROW: &str = r#"{"id":7,"date":"2026-12-27","start_time":1798362000.0,"end_time":1798364400.0,
  "topic":"Backup plan","description":"Where the copies go","category":"planning",
  "archive_file":"/srv/private/archive/2026/12/27.jsonl","split_file":"/srv/private/s/7.jsonl",
  "line_start":1,"line_end":9,"turn_count":9,"tier":2,"partial":0,"created_at":1798400000.0,
  "start_str":"09:00","end_str":"09:40","date_str":"Sunday December 27, 2026","duration_str":"40min"}"#;

#[tokio::test]
async fn an_empty_section_is_unknown_not_zero() {
    let (server, client) = signed_in().await;
    mount(&server, "GET", "/api/memory/stats", STATS).await;
    let s = client.memory().stats().await.expect("stats");
    assert_eq!(s.kg.expect("kg").entities, Some(41));
    assert_eq!(s.archive.expect("archive").total_events, Some(1204));
    assert!(s.vector.is_none() && s.crystals.is_none());
}

#[tokio::test]
async fn a_session_row_keeps_no_host_path() {
    let (server, client) = signed_in().await;
    mount(
        &server,
        "GET",
        "/api/memory/catalog/date/2026-12-27",
        &format!("[{ROW}]"),
    )
    .await;
    let rows = client
        .memory()
        .sessions_on("2026-12-27")
        .await
        .expect("rows");
    assert_eq!(rows[0].topic, "Backup plan");
    assert_eq!(rows[0].start_str, "09:00");
    let out = serde_json::to_string(&rows).expect("json");
    assert!(!out.contains("/srv/private"), "a host path left the client");
}

#[tokio::test]
async fn a_bad_date_never_reaches_the_controller() {
    let (server, client) = signed_in().await;
    for bad in ["..", "../x", "2026-1-2", "", "2026-12-27/../.."] {
        let e = client.memory().sessions_on(bad).await.expect_err("refused");
        assert!(matches!(e, Error::InvalidInput(_)));
    }
    assert_eq!(received(&server).await.len(), 1, "only the sign in");
}

#[tokio::test]
async fn search_is_a_query_and_a_session_is_read_with_its_lines() {
    let (server, client) = signed_in().await;
    Mock::given(method("GET"))
        .and(path("/api/memory/catalog/search"))
        .and(query_param("q", "back & up"))
        .respond_with(json_body(&format!("[{ROW}]")))
        .mount(&server)
        .await;
    assert_eq!(
        client
            .memory()
            .search("back & up")
            .await
            .expect("found")
            .len(),
        1
    );
    let mut ctx: serde_json::Value = serde_json::from_str(ROW).expect("row");
    ctx["archive_lines"] = json!(["{\"summary\":\"hello\"}"]);
    ctx["lines_returned"] = json!(1);
    mount(
        &server,
        "GET",
        "/api/memory/catalog/session/7/context",
        &ctx.to_string(),
    )
    .await;
    let got = client.memory().session(7).await.expect("session");
    assert_eq!(got.session.id, 7);
    assert_eq!(got.archive_lines.len(), 1);
}

#[tokio::test]
async fn one_day_answers_an_object_and_a_range_a_list() {
    let (server, client) = signed_in().await;
    Mock::given(method("POST"))
        .and(path("/api/memory/catalog/index"))
        .respond_with(json_body(
            r#"{"date":"2026-12-27","split":{"date":"2026-12-27","sessions_created":0,"error":"no archive file"},
                "enrich":{"enriched":0,"tier":0,"model":null,"errors":[]},
                "crystallize":{"crystallized":0,"skipped":true,"reason":"tier < 2"},"total_time":0.1}"#,
        ))
        .up_to_n_times(1)
        .mount(&server)
        .await;
    mount(&server, "POST", "/api/memory/catalog/rebuild",
          r#"[{"date":"2026-12-26","split":{"sessions_created":2},"enrich":{"errors":[{"session_id":1,"error":"x"}]},"crystallize":{}}]"#).await;
    let one = client
        .memory()
        .index(&IndexRequest::day("2026-12-27"))
        .await
        .expect("day");
    assert_eq!(one.len(), 1);
    assert_eq!(one[0].split.error.as_deref(), Some("no archive file"));
    assert_eq!(one[0].crystallize.reason.as_deref(), Some("tier < 2"));
    let all = client.memory().rebuild().await.expect("rebuild");
    assert_eq!(all[0].enrich.errors.len(), 1);
    let sent = find(&server, "POST", "/api/memory/catalog/index").await;
    assert_eq!(body_text(&sent[0]), r#"{"date":"2026-12-27"}"#);
}

#[tokio::test]
async fn a_range_needs_both_ends() {
    let (server, client) = signed_in().await;
    let e = client
        .memory()
        .index(&IndexRequest::range("2026-12-01", ""))
        .await;
    assert!(matches!(e, Err(Error::InvalidInput(_))));
    assert!(find(&server, "POST", "/api/memory/catalog/index")
        .await
        .is_empty());
}

#[tokio::test]
async fn a_service_address_loses_its_user_and_password() {
    let (server, client) = signed_in().await;
    mount(
        &server,
        "GET",
        "/api/settings/memory-url",
        r#"{"url":"http://me:s3cret-pw@memory-box:7900","is_local":false,"reachable":false}"#,
    )
    .await;
    let e = client.memory().endpoint().await.expect("endpoint");
    assert_eq!(e.url, "http://memory-box:7900");
    assert!(!e.reachable && e.tier.is_none());
}

#[tokio::test]
async fn agent_settings_are_sent_whole_and_members_are_refused() {
    let (server, client) = signed_in().await;
    Mock::given(method("PUT"))
        .and(path("/api/agents/scout%201/memory-config"))
        .respond_with(
            ResponseTemplate::new(403)
                .set_body_raw(r#"{"detail":"Admin access required"}"#, "application/json"),
        )
        .mount(&server)
        .await;
    let cfg = json!({"strategy":"fast","layers":["kg"],"other":1});
    let cfg = cfg.as_object().expect("object");
    let e = client
        .memory()
        .set_agent_config("scout 1", cfg)
        .await
        .expect_err("member");
    assert!(matches!(e, Error::Forbidden { .. }), "{e:?}");
    for bad in ["", ".."] {
        assert!(client.memory().agent_config(bad).await.is_err());
    }
}

#[tokio::test]
async fn the_model_is_set_or_cleared() {
    let (server, client) = signed_in().await;
    mount(
        &server,
        "GET",
        "/api/memory/model",
        r#"{"model":null,"supported":true}"#,
    )
    .await;
    mount(&server, "PUT", "/api/memory/model", r#"{"model":null}"#).await;
    let m = client.memory().model().await.expect("model");
    assert!(m.supported && m.model.is_none());
    client
        .memory()
        .set_model(Some("qwen3:4b"))
        .await
        .expect("set");
    client.memory().set_model(None).await.expect("clear");
    let sent = find(&server, "PUT", "/api/memory/model").await;
    assert_eq!(body_text(&sent[0]), r#"{"model":"qwen3:4b"}"#);
    assert_eq!(body_text(&sent[1]), r#"{"clear":true}"#);
}
