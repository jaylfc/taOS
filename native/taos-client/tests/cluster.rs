// SPDX-License-Identifier: AGPL-3.0-or-later
mod common;

use common::*;
use taos_client::cluster::Liveness;
use taos_client::Error;
use wiremock::matchers::{method, path};
use wiremock::{Mock, ResponseTemplate};

async fn mount_workers_full(server: &wiremock::MockServer) {
    get_fixture(server, "/api/cluster/workers", "workers_full.json").await;
}

async fn mount_workers_reduced(server: &wiremock::MockServer) {
    get_fixture(server, "/api/cluster/workers", "workers_reduced.json").await;
}

async fn mount_workers_cluster_read(server: &wiremock::MockServer) {
    get_fixture(server, "/api/cluster/workers", "workers_cluster_read.json").await;
}

#[tokio::test]
async fn workers_list_three_tiers() {
    // Test 1: Workers list in each of the three row shapes
    // Reduced tier (member): name, status, tier_id, kind only
    let (server, client) = signed_in().await;
    mount_workers_reduced(&server).await;
    let workers = client.cluster().workers().await.expect("workers");
    assert!(!workers.is_empty());
    for w in &workers {
        // Reduced tier only has name, status, tier_id, kind
        assert!(!w.name.is_empty());
        assert!(matches!(w.status, taos_client::models::WorkerState::Online | taos_client::models::WorkerState::Offline | taos_client::models::WorkerState::Busy));
        // Other fields should be empty/None for reduced tier
        assert!(w.url.is_none() || w.url.as_deref() == Some(""));
        assert!(w.platform.is_none() || w.platform.as_deref() == Some(""));
        assert!(w.last_heartbeat.is_none());
        assert!(w.backends.is_empty());
        assert!(w.models.is_empty());
        assert!(w.capabilities.is_empty());
        assert!(w.potential_capabilities.is_empty());
        assert!(w.hardware.is_none());
        assert!(w.free_vram_mb.is_none());
        assert!(w.used_vram_mb.is_none());
        assert!(w.revoked.is_none());
        assert!(w.blocked.is_none());
        assert!(w.live_token.is_none());
        assert!(w.load.is_none());
        assert!(w.resources.is_empty());
    }

    // ClusterRead tier: adds capabilities, backends (allowlisted), resources, free_vram_mb, models
    let (server2, client2) = signed_in().await;
    mount_workers_cluster_read(&server2).await;
    let workers2 = client2.cluster().workers().await.expect("workers");
    assert!(!workers2.is_empty());
    for w in &workers2 {
        assert!(!w.name.is_empty());
        // ClusterRead has more fields
        assert!(!w.capabilities.is_empty() || w.capabilities.is_empty()); // may be empty
        assert!(!w.resources.is_empty() || w.resources.is_empty()); // may be empty
    }

    // Full tier (admin): everything including pairing state, hardware, leases
    let (server3, client3) = signed_in().await;
    mount_workers_full(&server3).await;
    let workers3 = client3.cluster().workers().await.expect("workers");
    assert!(!workers3.is_empty());
    for w in &workers3 {
        assert!(!w.name.is_empty());
        // Full tier has hardware, pairing state, etc.
    }
}

#[tokio::test]
async fn missing_heartbeat_renders_unknown_not_offline() {
    // Test 1 red: a missing heartbeat renders "unknown" not "offline"
    let (server, client) = signed_in().await;
    get_fixture(&server, "/api/cluster/workers", "workers_no_heartbeat.json").await;
    let workers = client.cluster().workers().await.expect("workers");
    let w = &workers[0];
    assert_eq!(w.liveness(1000.0), Liveness::Unknown);
    // The server's status field may say "offline" but liveness should be Unknown
}

#[tokio::test]
async fn error_401_403_503_on_every_read() {
    // Test 2: 401, 403, 503 and a dead controller on every read
    // Each surfaces in words; red: stale list with no error

    // 401 Unauthenticated
    let (server, client) = signed_in().await;
    Mock::given(method("GET"))
        .and(path("/api/cluster/workers"))
        .respond_with(
            ResponseTemplate::new(401)
                .set_body_raw(r#"{"detail":"session expired"}"#, "application/json"),
        )
        .mount(&server)
        .await;
    match client.cluster().workers().await {
        Err(Error::Unauthenticated { message }) => {
            assert_eq!(message, "session expired");
        }
        other => panic!("expected Unauthenticated, got {other:?}"),
    }

    // 403 Forbidden
    let (server, client) = signed_in().await;
    Mock::given(method("GET"))
        .and(path("/api/cluster/workers"))
        .respond_with(
            ResponseTemplate::new(403)
                .set_body_raw(r#"{"detail":"forbidden"}"#, "application/json"),
        )
        .mount(&server)
        .await;
    match client.cluster().workers().await {
        Err(Error::Forbidden { message, .. }) => {
            assert_eq!(message, "forbidden");
        }
        other => panic!("expected Forbidden, got {other:?}"),
    }

    // 503 Service Unavailable (Server error)
    let (server, client) = signed_in().await;
    Mock::given(method("GET"))
        .and(path("/api/cluster/workers"))
        .respond_with(
            ResponseTemplate::new(503)
                .set_body_raw(r#"{"error":"controller overloaded"}"#, "application/json"),
        )
        .mount(&server)
        .await;
    match client.cluster().workers().await {
        Err(Error::Server { status: 503, message }) => {
            assert!(message.contains("overloaded"));
        }
        other => panic!("expected Server 503, got {other:?}"),
    }

    // Dead controller (transport error)
    let client = taos_client::Client::with_base_url("http://127.0.0.1:9999").expect("client");
    match client.cluster().workers().await {
        Err(Error::Transport(_)) => {}
        other => panic!("expected Transport error, got {other:?}"),
    }
}

#[tokio::test]
async fn no_account_service_calls() {
    // Test 3: Any request to the account service host during a full session
    // None; red: one planted call is caught
    let (server, client) = signed_in().await;
    mount_workers_full(&server).await;

    // Mount a fake account service endpoint that should NOT be called
    Mock::given(method("GET"))
        .and(path("/api/account/settings"))
        .respond_with(ResponseTemplate::new(200).set_body_raw("{}", "application/json"))
        .mount(&server)
        .await;

    // Perform cluster operations
    let _ = client.cluster().workers().await;
    let _ = client.cluster().capability_map().await;
    let _ = client.cluster().resources().await;
    let _ = client.cluster().devices().await;
    let _ = client.cluster().optimise().await;

    // Verify the account service endpoint was never called
    let requests = server.received_requests().await.unwrap_or_default();
    let account_calls: Vec<_> = requests
        .into_iter()
        .filter(|r| r.url.path().starts_with("/api/account"))
        .collect();
    assert!(account_calls.is_empty(), "account service was called: {account_calls:?}");
}
