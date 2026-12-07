use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use tokio::fs;
use tokio::sync::RwLock;

use crate::{Error, Result};
use crate::model::{Item, ItemId};

pub struct Cache {
    path: PathBuf,
    items: Arc<RwLock<HashMap<String, Item>>>,
}

impl Cache {
    pub async fn new<P: AsRef<Path>>(path: P) -> Result<Self> {
        let path = path.as_ref().to_path_buf();
        fs::create_dir_all(&path).await?;
        
        let items = Arc::new(RwLock::new(HashMap::new()));
        let cache = Self { path, items };
        cache.load().await?;
        Ok(cache)
    }

    async fn load(&self) -> Result<()> {
        let mut entries = fs::read_dir(&self.path).await?;
        let mut items = self.items.write().await;
        
        while let Some(entry) = entries.next_entry().await? {
            let path = entry.path();
            if path.extension().and_then(|s| s.to_str()) == Some("json") {
                let content = fs::read_to_string(&path).await?;
                let item: Item = serde_json::from_str(&content)?;
                items.insert(item.id.0.clone(), item);
            }
        }
        Ok(())
    }

    async fn persist(&self, item: &Item) -> Result<()> {
        let file_path = self.path.join(format!("{}.json", item.id.0));
        let content = serde_json::to_string_pretty(item)?;
        fs::write(&file_path, content).await?;
        Ok(())
    }

    async fn remove_file(&self, id: &str) -> Result<()> {
        let file_path = self.path.join(format!("{}.json", id));
        if file_path.exists() {
            fs::remove_file(&file_path).await?;
        }
        Ok(())
    }

    pub async fn upsert(&self, item: &Item) -> Result<()> {
        self.persist(item).await?;
        self.items.write().await.insert(item.id.0.clone(), item.clone());
        Ok(())
    }

    pub async fn get(&self, id: &str) -> Result<Option<Item>> {
        Ok(self.items.read().await.get(id).cloned())
    }

    pub async fn remove(&self, id: &str) -> Result<()> {
        self.remove_file(id).await?;
        self.items.write().await.remove(id);
        Ok(())
    }

    pub async fn all(&self) -> Result<Vec<Item>> {
        Ok(self.items.read().await.values().cloned().collect())
    }

    pub async fn list(&self, group: Option<crate::model::Group>, machine: Option<crate::model::MachineId>, all_machines: bool, needs_me: bool) -> Result<Vec<Item>> {
        let items = self.all().await?;
        let mut filtered = items;
        
        if let Some(group) = group {
            filtered.retain(|i| i.group == group);
        }
        
        if !all_machines {
            if let Some(machine) = machine {
                filtered.retain(|i| i.machine == machine);
            }
        }
        
        if needs_me {
            filtered.retain(|i| i.needs_update());
        }
        
        Ok(filtered)
    }

    pub async fn status(&self) -> Result<crate::model::Status> {
        let items = self.all().await?;
        Ok(crate::model::Status::from_items(&items))
    }
}