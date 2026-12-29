// SPDX-License-Identifier: AGPL-3.0-or-later
//! Memory: what the memory service holds, the sorted sessions, sorting them,
//! and its settings.
//!
//! Sources: `tinyagentos/routes/memory_management.py`, `routes/catalog.py`,
//! `routes/librarian.py`, `routes/settings.py` and `taosmd` 0.4.0. The
//! management and settings routes are admin only, reads included; the catalog
//! routes are open to any signed-in person. No route here deletes a record.

use std::time::Duration;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::client::{Client, Req};
use crate::error::{Error, Result};
pub use crate::memory_types::*;
use crate::util::encode_segment;

/// Sorting reads and titles whole days; a rebuild does every day there is.
const SORT_WAIT: Duration = Duration::from_secs(900);

/// What to sort: one day, or every day of a range.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct IndexRequest {
    /// One day, `YYYY-MM-DD`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub date: Option<String>,
    /// First day of a range.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub start_date: Option<String>,
    /// Last day of a range.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub end_date: Option<String>,
}

impl IndexRequest {
    /// Sort one day.
    pub fn day(date: &str) -> Self {
        Self {
            date: Some(date.into()),
            ..Self::default()
        }
    }

    /// Sort every day from `start` to `end`.
    pub fn range(start: &str, end: &str) -> Self {
        Self {
            start_date: Some(start.into()),
            end_date: Some(end.into()),
            ..Self::default()
        }
    }

    /// The controller sorts yesterday for anything it does not understand, so
    /// only a whole day or a whole range is sent.
    fn check(&self) -> Result<()> {
        match (&self.date, &self.start_date, &self.end_date) {
            (Some(d), None, None) => a_date(d),
            (None, Some(a), Some(b)) => {
                a_date(a)?;
                a_date(b)?;
                if a > b {
                    return Err(Error::InvalidInput(
                        "the range ends before it starts".into(),
                    ));
                }
                Ok(())
            }
            _ => Err(Error::InvalidInput(
                "give one `date`, or both `start_date` and `end_date`".into(),
            )),
        }
    }
}

fn a_date(s: &str) -> Result<()> {
    let b = s.as_bytes();
    let shape = b.len() == 10
        && b.iter().enumerate().all(|(i, c)| match i {
            4 | 7 => *c == b'-',
            _ => c.is_ascii_digit(),
        });
    if !shape {
        return Err(Error::InvalidInput("dates are YYYY-MM-DD".into()));
    }
    Ok(())
}

fn agent_path(name: &str) -> Result<String> {
    if matches!(name, "" | "." | "..") {
        return Err(Error::InvalidInput("that name cannot be used".into()));
    }
    Ok(format!(
        "/api/agents/{}/memory-config",
        encode_segment(name)
    ))
}

/// Memory calls. Obtain with [`Client::memory`].
#[derive(Debug, Clone)]
pub struct Memory {
    client: Client,
}

impl Client {
    /// Memory calls.
    pub fn memory(&self) -> Memory {
        Memory {
            client: self.clone(),
        }
    }
}

impl Memory {
    async fn read<T: serde::de::DeserializeOwned>(&self, path: impl Into<String>) -> Result<T> {
        self.client.json(Req::get(path).sensitive()).await
    }

    /// `GET /api/memory/backend/capabilities`. Admin only.
    pub async fn capabilities(&self) -> Result<Capabilities> {
        self.read("/api/memory/backend/capabilities").await
    }

    /// `GET /api/memory/stats`. Admin only.
    pub async fn stats(&self) -> Result<MemoryStats> {
        self.read("/api/memory/stats").await
    }

    /// `GET /api/memory/catalog/stats`.
    pub async fn catalog_stats(&self) -> Result<CatalogStats> {
        self.read("/api/memory/catalog/stats").await
    }

    /// `GET /api/memory/catalog/date/{date}`.
    pub async fn sessions_on(&self, date: &str) -> Result<Vec<Session>> {
        a_date(date)?;
        self.read(format!("/api/memory/catalog/date/{date}")).await
    }

    /// `GET /api/memory/catalog/search?q=`; at most 20 rows.
    pub async fn search(&self, query: &str) -> Result<Vec<Session>> {
        let req = Req::get("/api/memory/catalog/search").query("q", query);
        self.client.json(req.sensitive()).await
    }

    /// `GET /api/memory/catalog/session/{id}/context`: one session with its
    /// first 100 archive lines.
    pub async fn session(&self, id: i64) -> Result<SessionLines> {
        self.read(format!("/api/memory/catalog/session/{id}/context"))
            .await
    }

    /// `POST /api/memory/catalog/index`. A timeout does not mean it failed.
    pub async fn index(&self, what: &IndexRequest) -> Result<Vec<DayResult>> {
        what.check()?;
        let req = Req::post("/api/memory/catalog/index").json_body(what)?;
        self.days(req).await
    }

    /// `POST /api/memory/catalog/rebuild`: sorts every kept day again. The
    /// session list is made anew; the archive is only read.
    pub async fn rebuild(&self) -> Result<Vec<DayResult>> {
        self.days(Req::post("/api/memory/catalog/rebuild")).await
    }

    /// One day is answered as an object, several as a list.
    async fn days(&self, req: Req) -> Result<Vec<DayResult>> {
        let v: Value = self.client.json(req.wait(SORT_WAIT).sensitive()).await?;
        let list = match v {
            Value::Array(a) => a,
            one => vec![one],
        };
        list.into_iter()
            .map(|d| {
                serde_json::from_value(d).map_err(|_| {
                    Error::InvalidInput("the answer to sorting could not be read".into())
                })
            })
            .collect()
    }

    /// `GET /api/memory/settings`. Admin only.
    pub async fn settings(&self) -> Result<Map<String, Value>> {
        self.read("/api/memory/settings").await
    }

    /// `GET /api/memory/backend/settings-schema`. Admin only.
    pub async fn settings_schema(&self) -> Result<Value> {
        self.read("/api/memory/backend/settings-schema").await
    }

    /// `PUT /api/memory/settings` with only the keys to change.
    pub async fn set_settings(&self, changes: &Map<String, Value>) -> Result<Map<String, Value>> {
        let req = Req::put("/api/memory/settings").json_body(changes)?;
        self.client.json(req.sensitive()).await
    }

    /// `GET /api/memory/model`.
    pub async fn model(&self) -> Result<MemoryModel> {
        self.read("/api/memory/model").await
    }

    /// `PUT /api/memory/model`: a model, or `None` for the built-in default.
    pub async fn set_model(&self, model: Option<&str>) -> Result<()> {
        let body = match model {
            Some(m) if !m.trim().is_empty() => serde_json::json!({ "model": m }),
            Some(_) => return Err(Error::InvalidInput("no model was chosen".into())),
            None => serde_json::json!({ "clear": true }),
        };
        let req = Req::put("/api/memory/model").json_body(&body)?;
        self.client.send(&req).await.map(drop)
    }

    /// `GET /api/settings/memory-url`. Admin only.
    pub async fn endpoint(&self) -> Result<Endpoint> {
        self.read("/api/settings/memory-url").await
    }

    /// `PUT /api/settings/memory-url`. The controller saves the address even
    /// when nothing answers there; read `reachable` on the reply.
    pub async fn set_endpoint(&self, url: &str) -> Result<Endpoint> {
        let req =
            Req::put("/api/settings/memory-url").json_body(&serde_json::json!({ "url": url }))?;
        self.client.json(req.sensitive()).await
    }

    /// `GET /api/agents/{name}/memory-config`. Admin only.
    pub async fn agent_config(&self, name: &str) -> Result<Map<String, Value>> {
        self.read(agent_path(name)?).await
    }

    /// `PUT /api/agents/{name}/memory-config`. The controller replaces the
    /// whole object, so pass everything that was read, with the change.
    pub async fn set_agent_config(
        &self,
        name: &str,
        config: &Map<String, Value>,
    ) -> Result<Map<String, Value>> {
        let req = Req::put(agent_path(name)?).json_body(config)?;
        self.client.json(req.sensitive()).await
    }
}
