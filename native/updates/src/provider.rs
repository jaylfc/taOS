use std::collections::HashMap;
use std::sync::Arc;
use tokio::sync::RwLock;

use crate::{Error, Result};
use crate::model::{Item, ItemId, VersionState};

#[async_trait::async_trait]
pub trait Provider: Send + Sync {
    async fn scan(&self) -> Result<Vec<Item>>;
    async fn check(&self, item_id: &str) -> Result<VersionState>;
    async fn apply(&self, item_id: &str, version: &str) -> Result<()>;
    async fn rollback(&self, item_id: &str, version: &str) -> Result<()>;
}

pub struct FakeProvider {
    items: Arc<RwLock<HashMap<String, Item>>>,
    unreadable_versions: Arc<RwLock<HashMap<String, String>>>,
    unreachable_sources: Arc<RwLock<HashMap<String, String>>>,
}

impl FakeProvider {
    pub fn new() -> Self {
        let mut items = HashMap::new();
        
        let item1 = Item {
            id: ItemId("item-1".to_string()),
            kind: crate::model::ItemKind::App,
            name: "Test App".to_string(),
            icon: crate::model::Icon::default(),
            place: crate::model::Place::User,
            group: crate::model::Group::Apps,
            machine: crate::model::MachineId("test-machine".to_string()),
            owner_account: crate::model::OwnerAccount("test-user".to_string()),
            installed: Some("1.0.0".to_string()),
            available: Some("1.0.1".to_string()),
            version_state: VersionState::Known("1.0.1".to_string()),
            security: false,
            sizes: crate::model::Sizes { download: 1024, installed: 2048 },
            notes: "Test notes".to_string(),
            published: chrono::Utc::now(),
            source: crate::model::Source::Registry("test-registry".to_string()),
            verification: crate::model::Verification::Signed,
            effect: crate::model::Effect::Restart,
            in_use_by: vec![crate::model::InUseBy::User],
            rollback: crate::model::Rollback::Supported,
            policy: crate::model::Policy::Auto,
            state: crate::model::State::Pending,
        };
        items.insert("item-1".to_string(), item1);

        let item2 = Item {
            id: ItemId("item-2".to_string()),
            kind: crate::model::ItemKind::Runtime,
            name: "Test Runtime".to_string(),
            icon: crate::model::Icon::default(),
            place: crate::model::Place::System,
            group: crate::model::Group::Core,
            machine: crate::model::MachineId("test-machine".to_string()),
            owner_account: crate::model::OwnerAccount("test-user".to_string()),
            installed: Some("2.0.0".to_string()),
            available: Some("2.0.0".to_string()),
            version_state: VersionState::Known("2.0.0".to_string()),
            security: true,
            sizes: crate::model::Sizes { download: 2048, installed: 4096 },
            notes: "Runtime notes".to_string(),
            published: chrono::Utc::now(),
            source: crate::model::Source::Registry("test-registry".to_string()),
            verification: crate::model::Verification::Signed,
            effect: crate::model::Effect::Reboot,
            in_use_by: vec![crate::model::InUseBy::System],
            rollback: crate::model::Rollback::Supported,
            policy: crate::model::Policy::SecurityOnly,
            state: crate::model::State::UpToDate,
        };
        items.insert("item-2".to_string(), item2);

        Self {
            items: Arc::new(RwLock::new(items)),
            unreadable_versions: Arc::new(RwLock::new(HashMap::new())),
            unreachable_sources: Arc::new(RwLock::new(HashMap::new())),
        }
    }

    pub async fn set_unreadable_version(&self, item_id: &str, reason: &str) {
        self.unreadable_versions.write().await.insert(item_id.to_string(), reason.to_string());
    }

    pub async fn set_unreachable_source(&self, item_id: &str, reason: &str) {
        self.unreachable_sources.write().await.insert(item_id.to_string(), reason.to_string());
    }

    async fn get_item(&self, item_id: &str) -> Result<Item> {
        self.items.read().await.get(item_id).cloned().ok_or_else(|| Error::NotFound(item_id.to_string()))
    }
}

#[async_trait::async_trait]
impl Provider for FakeProvider {
    async fn scan(&self) -> Result<Vec<Item>> {
        Ok(self.items.read().await.values().cloned().collect())
    }

    async fn check(&self, item_id: &str) -> Result<VersionState> {
        if let Some(reason) = self.unreadable_versions.read().await.get(item_id) {
            return Ok(VersionState::Unknown {
                reason: reason.clone(),
                last_good: None,
            });
        }

        if let Some(reason) = self.unreachable_sources.read().await.get(item_id) {
            return Ok(VersionState::Unknown {
                reason: reason.clone(),
                last_good: None,
            });
        }

        let item = self.get_item(item_id).await?;
        Ok(item.version_state)
    }

    async fn apply(&self, item_id: &str, version: &str) -> Result<()> {
        let mut items = self.items.write().await;
        if let Some(item) = items.get_mut(item_id) {
            item.installed = Some(version.to_string());
            item.version_state = VersionState::Known(version.to_string());
            item.state = crate::model::State::Applied;
            Ok(())
        } else {
            Err(Error::NotFound(item_id.to_string()))
        }
    }

    async fn rollback(&self, item_id: &str, version: &str) -> Result<()> {
        let mut items = self.items.write().await;
        if let Some(item) = items.get_mut(item_id) {
            item.installed = Some(version.to_string());
            item.version_state = VersionState::Known(version.to_string());
            item.state = crate::model::State::RolledBack;
            Ok(())
        } else {
            Err(Error::NotFound(item_id.to_string()))
        }
    }
}

impl Default for FakeProvider {
    fn default() -> Self {
        Self::new()
    }
}