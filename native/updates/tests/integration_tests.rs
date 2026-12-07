use std::time::Duration;
use tempfile::TempDir;
use tokio::time::timeout;

use taos_updates::{
    cache::Cache,
    journal::Journal,
    model::{
        Effect, Group, Icon, InUseBy, Item, ItemId, ItemKind, MachineId, OwnerAccount, Place,
        Policy, Rollback, Sizes, Source, State, Verification, VersionState,
    },
    provider::{FakeProvider, Provider},
    socket::SocketApi,
};

fn test_item(id: &str) -> Item {
    Item {
        id: ItemId(id.to_string()),
        kind: ItemKind::App,
        name: "Test App".to_string(),
        icon: Icon::default(),
        place: Place::User,
        group: Group::Apps,
        machine: MachineId("test-machine".to_string()),
        owner_account: OwnerAccount("test-user".to_string()),
        installed: Some("1.0.1".to_string()),
        available: Some("1.0.1".to_string()),
        version_state: VersionState::Known("1.0.1".to_string()),
        security: false,
        sizes: Sizes {
            download: 1024,
            installed: 2048,
        },
        notes: "Test notes".to_string(),
        published: chrono::Utc::now(),
        source: Source::Registry("test-registry".to_string()),
        verification: Verification::Signed,
        effect: Effect::Restart,
        in_use_by: vec![InUseBy::User],
        rollback: Rollback::Supported,
        policy: Policy::Auto,
        state: State::Pending,
    }
}

fn unknown_version_item(id: &str, reason: &str) -> Item {
    let mut item = test_item(id);
    item.installed = None;
    item.version_state = VersionState::Unknown {
        reason: reason.to_string(),
        last_good: None,
    };
    item
}

#[tokio::test]
async fn test_unknown_version_reports_unknown_with_reason() {
    let temp_dir = TempDir::new().unwrap();
    let cache = Cache::new(temp_dir.path().join("cache")).await.unwrap();
    
    let item = unknown_version_item("item-1", "version file unreadable");
    cache.upsert(&item).await.unwrap();
    
    let retrieved = cache.get("item-1").await.unwrap().unwrap();
    match &retrieved.version_state {
        VersionState::Unknown { reason, .. } => {
            assert_eq!(reason, "version file unreadable");
        }
        _ => panic!("Expected VersionState::Unknown"),
    }
}

#[tokio::test]
async fn test_status_does_not_count_unknown_as_up_to_date() {
    let temp_dir = TempDir::new().unwrap();
    let cache = Cache::new(temp_dir.path().join("cache")).await.unwrap();
    
    let items = vec![
        test_item("item-1"),
        unknown_version_item("item-2", "source unreachable"),
    ];
    
    for item in &items {
        cache.upsert(item).await.unwrap();
    }
    
    let status = cache.status().await.unwrap();
    
    assert_eq!(status.total, 2);
    assert_eq!(status.up_to_date, 1);
    assert_eq!(status.needs_update, 0);
    assert_eq!(status.unknown, 1);
    assert_eq!(status.up_to_date + status.needs_update + status.unknown, status.total);
}

#[tokio::test]
async fn test_cache_survives_restart() {
    let temp_dir = TempDir::new().unwrap();
    let cache_path = temp_dir.path().join("cache");
    
    {
        let cache = Cache::new(cache_path.clone()).await.unwrap();
        let item = test_item("item-1");
        cache.upsert(&item).await.unwrap();
    }
    
    {
        let cache = Cache::new(cache_path).await.unwrap();
        let retrieved = cache.get("item-1").await.unwrap().unwrap();
        assert_eq!(retrieved.id.0, "item-1");
        assert_eq!(retrieved.name, "Test App");
    }
}

#[tokio::test]
async fn test_history_survives_restart() {
    let temp_dir = TempDir::new().unwrap();
    let journal_path = temp_dir.path().join("journal");
    
    {
        let journal = Journal::new(journal_path.clone()).await.unwrap();
        let item = test_item("item-1");
        journal.record_check(&item, &VersionState::Known("1.0.1".to_string())).await.unwrap();
        journal.record_apply(&item, "1.0.1").await.unwrap();
    }
    
    {
        let journal = Journal::new(journal_path).await.unwrap();
        let history = journal.get_history(Some("item-1"), None).await.unwrap();
        assert_eq!(history.len(), 2);
    }
}

#[tokio::test]
async fn test_fake_provider_scan() {
    let provider = FakeProvider::new();
    let items = provider.scan().await.unwrap();
    assert!(!items.is_empty());
}

#[tokio::test]
async fn test_fake_provider_check_unknown_version() {
    let provider = FakeProvider::new();
    provider.set_unreadable_version("item-1", "permission denied").await;
    
    let result = provider.check("item-1").await.unwrap();
    match result {
        VersionState::Unknown { reason, .. } => {
            assert_eq!(reason, "permission denied");
        }
        _ => panic!("Expected Unknown version state"),
    }
}

#[tokio::test]
async fn test_socket_api_json_schema() {
    let temp_dir = TempDir::new().unwrap();
    let socket_path = temp_dir.path().join("updates.sock");
    
    let cache = Cache::new(temp_dir.path().join("cache")).await.unwrap();
    let journal = Journal::new(temp_dir.path().join("journal")).await.unwrap();
    let provider = Arc::new(FakeProvider::new());
    
    let api = SocketApi::new(cache, journal, provider, socket_path.clone());
    let handle = tokio::spawn(async move { api.serve().await });
    
    tokio::time::sleep(Duration::from_millis(100)).await;
    
    use tokio::net::UnixStream;
    use tokio::io::{AsyncWriteExt, AsyncReadExt};
    
    let mut stream = UnixStream::connect(&socket_path).await.unwrap();
    let request = serde_json::json!({"method": "list", "params": {}});
    stream.write_all(serde_json::to_string(&request).unwrap().as_bytes()).await.unwrap();
    stream.write_all(b"\n").await.unwrap();
    
    let mut buf = vec![0u8; 4096];
    let n = timeout(Duration::from_secs(1), stream.read(&mut buf)).await.unwrap().unwrap();
    let response: serde_json::Value = serde_json::from_slice(&buf[..n]).unwrap();
    
    assert!(response["items"].is_array());
    assert!(response["items"].as_array().unwrap().len() > 0);
    
    handle.abort();
}

use std::sync::Arc;

#[tokio::test]
async fn test_cli_list_json_output() {
    let temp_dir = TempDir::new().unwrap();
    let cache_path = temp_dir.path().join("cache");
    let journal_path = temp_dir.path().join("journal");
    
    let cache = Cache::new(cache_path.clone()).await.unwrap();
    let journal = Journal::new(journal_path.clone()).await.unwrap();
    let item = test_item("item-1");
    cache.upsert(&item).await.unwrap();
    journal.record_check(&item, &VersionState::Known("1.0.1".to_string())).await.unwrap();
    
    let output = tokio::process::Command::new("cargo")
        .args(&["run", "-p", "taos-updates", "--", "list", "--json"])
        .env("TAOS_UPDATES_CACHE", cache_path)
        .env("TAOS_UPDATES_JOURNAL", journal_path)
        .current_dir("/tmp/exec-tsk-xootm2/native")
        .output()
        .await
        .unwrap();
    
    let stdout = String::from_utf8_lossy(&output.stdout);
    let json: serde_json::Value = serde_json::from_str(&stdout).unwrap();
    assert!(json["items"].is_array());
    assert_eq!(json["items"].as_array().unwrap().len(), 1);
}

#[tokio::test]
async fn test_cli_status_json_output() {
    let temp_dir = TempDir::new().unwrap();
    let cache_path = temp_dir.path().join("cache");
    let journal_path = temp_dir.path().join("journal");
    
    let cache = Cache::new(cache_path.clone()).await.unwrap();
    let journal = Journal::new(journal_path.clone()).await.unwrap();
    cache.upsert(&test_item("item-1")).await.unwrap();
    cache.upsert(&unknown_version_item("item-2", "unreachable")).await.unwrap();
    
    let output = tokio::process::Command::new("cargo")
        .args(&["run", "-p", "taos-updates", "--", "status", "--json"])
        .env("TAOS_UPDATES_CACHE", cache_path)
        .env("TAOS_UPDATES_JOURNAL", journal_path)
        .current_dir("/tmp/exec-tsk-xootm2/native")
        .output()
        .await
        .unwrap();
    
    let stdout = String::from_utf8_lossy(&output.stdout);
    let json: serde_json::Value = serde_json::from_str(&stdout).unwrap();
    assert_eq!(json["total"], 2);
    assert_eq!(json["up_to_date"], 1);
    assert_eq!(json["unknown"], 1);
    assert_eq!(json["needs_update"], 0);
}

#[tokio::test]
async fn test_cli_show_json_output() {
    let temp_dir = TempDir::new().unwrap();
    let cache_path = temp_dir.path().join("cache");
    let journal_path = temp_dir.path().join("journal");
    
    let cache = Cache::new(cache_path.clone()).await.unwrap();
    let journal = Journal::new(journal_path.clone()).await.unwrap();
    let item = test_item("item-1");
    cache.upsert(&item).await.unwrap();
    
    let output = tokio::process::Command::new("cargo")
        .args(&["run", "-p", "taos-updates", "--", "show", "item-1", "--json"])
        .env("TAOS_UPDATES_CACHE", cache_path)
        .env("TAOS_UPDATES_JOURNAL", journal_path)
        .current_dir("/tmp/exec-tsk-xootm2/native")
        .output()
        .await
        .unwrap();
    
    let stdout = String::from_utf8_lossy(&output.stdout);
    let json: serde_json::Value = serde_json::from_str(&stdout).unwrap();
    assert_eq!(json["id"], "item-1");
    assert_eq!(json["name"], "Test App");
}

#[tokio::test]
async fn test_cli_history_json_output() {
    let temp_dir = TempDir::new().unwrap();
    let cache_path = temp_dir.path().join("cache");
    let journal_path = temp_dir.path().join("journal");
    
    let cache = Cache::new(cache_path.clone()).await.unwrap();
    let journal = Journal::new(journal_path.clone()).await.unwrap();
    let item = test_item("item-1");
    cache.upsert(&item).await.unwrap();
    journal.record_check(&item, &VersionState::Known("1.0.1".to_string())).await.unwrap();
    journal.record_apply(&item, "1.0.1").await.unwrap();
    
    let output = tokio::process::Command::new("cargo")
        .args(&["run", "-p", "taos-updates", "--", "history", "--item", "item-1", "--json"])
        .env("TAOS_UPDATES_CACHE", cache_path)
        .env("TAOS_UPDATES_JOURNAL", journal_path)
        .current_dir("/tmp/exec-tsk-xootm2/native")
        .output()
        .await
        .unwrap();
    
    let stdout = String::from_utf8_lossy(&output.stdout);
    let json: serde_json::Value = serde_json::from_str(&stdout).unwrap();
    assert!(json["entries"].is_array());
    assert_eq!(json["entries"].as_array().unwrap().len(), 2);
}