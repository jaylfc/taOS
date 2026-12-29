// SPDX-License-Identifier: AGPL-3.0-or-later
mod common;

use common::*;

const EVENT: &str = r#"{"event":{"id":"e1","calendar_id":"c1","title":"Sync",
    "start":"2026-12-29T10:00:00+00:00","end":"2026-12-29T11:00:00+00:00","version":3}}"#;

#[tokio::test]
async fn delete_and_restore_send_the_occurrence_and_unwrap_the_event() {
    let (server, client) = signed_in().await;
    mount(&server, "DELETE", "/api/calendar/events/e1", EVENT).await;
    mount(&server, "POST", "/api/calendar/events/e1/restore", EVENT).await;

    let gone = client
        .calendar()
        .delete_event("e1", Some("2026-12-29T10:00:00+00:00"), Some(2))
        .await
        .expect("delete");
    assert_eq!(gone.id, "e1");
    let back = client
        .calendar()
        .restore_event("e1", None)
        .await
        .expect("restore");
    assert_eq!(back.id, "e1");

    let sent = find(&server, "DELETE", "/api/calendar/events/e1").await;
    let query = sent[0].url.query().unwrap_or_default();
    assert!(query.contains("occurrence=2026-12-29T10"), "{query}");
    assert!(query.contains("version=2"), "{query}");
    let undone = find(&server, "POST", "/api/calendar/events/e1/restore").await;
    assert_eq!(undone[0].url.query(), None);
}
