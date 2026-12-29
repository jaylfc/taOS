// SPDX-License-Identifier: AGPL-3.0-or-later
//! Channels: how an agent is reached from outside.
//!
//! Sources: `tinyagentos/routes/channels.py`, `channels.py`,
//! `routes/channel_hub.py` and `routes/secrets.py`. A member sees and changes
//! only the channels of agents they may act on; the secret store is admin only.
//!
//! A channel's config can hold whatever a person typed into it, a token
//! included, so it is never printed.

use std::fmt;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::client::{Client, Req};
use crate::error::{Error, Result};
use crate::util::{encode_segment, lenient_vec};

/// One saved channel (`GET /api/channels`).
#[derive(Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Channel {
    /// Row id. Saving a channel again gives it a new one.
    pub id: i64,
    /// The agent it reaches.
    #[serde(default)]
    pub agent_name: String,
    /// Kind, for example `telegram`.
    #[serde(default, rename = "type")]
    pub kind: String,
    /// What was entered for that kind.
    #[serde(default)]
    pub config: Map<String, Value>,
    /// Switched on.
    #[serde(default)]
    pub enabled: bool,
}

impl fmt::Debug for Channel {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Channel")
            .field("id", &self.id)
            .field("agent_name", &self.agent_name)
            .field("kind", &self.kind)
            .field("config", &self.config.keys().collect::<Vec<_>>())
            .field("enabled", &self.enabled)
            .finish()
    }
}

/// One thing a kind asks for.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Field {
    /// Key in the config.
    #[serde(default)]
    pub name: String,
    /// What it is called.
    #[serde(default)]
    pub label: String,
    /// `text`, `number`, `url` or `secret-select` (the NAME of a secret).
    #[serde(default, rename = "type")]
    pub kind: String,
    /// Has to be filled in.
    #[serde(default)]
    pub required: bool,
    /// What the controller suggests.
    #[serde(default)]
    pub default: Option<Value>,
}

/// One kind of channel (`GET /api/channels/types`).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Kind {
    /// What `add` takes.
    #[serde(default)]
    pub id: String,
    /// Shown name.
    #[serde(default)]
    pub name: String,
    /// `easy` or `advanced`.
    #[serde(default)]
    pub difficulty: String,
    /// One line about it.
    #[serde(default)]
    pub description: String,
    /// What it asks for, in the controller's order.
    #[serde(default, rename = "config_fields", deserialize_with = "lenient_vec")]
    pub fields: Vec<Field>,
}

/// A connector the controller is running now (`GET /api/channel-hub/status`).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Live {
    /// For example `telegram` or `webchat`.
    #[serde(default)]
    pub platform: String,
    /// The agent it serves.
    #[serde(default)]
    pub agent: String,
}

/// Only the connectors: the status answer also maps secret names to agents,
/// and that part is not kept. An answer without the connectors is an error, not
/// "nothing runs": the two mean different things to a person.
#[derive(Deserialize)]
struct HubStatus {
    connectors: std::collections::BTreeMap<String, Live>,
}

#[derive(Deserialize)]
struct SecretRow {
    #[serde(default)]
    name: String,
}

#[derive(Deserialize)]
struct Added {
    id: i64,
}

/// A path part. `.` and `..` are refused: a URL folds them into another route.
fn part(name: &str) -> Result<String> {
    if matches!(name, "" | "." | "..") {
        return Err(Error::InvalidInput("that name cannot be used".into()));
    }
    Ok(encode_segment(name).to_string())
}

/// Channel calls. Obtain with [`Client::channels`].
#[derive(Debug, Clone)]
pub struct Channels {
    client: Client,
}

impl Client {
    /// Channel calls.
    pub fn channels(&self) -> Channels {
        Channels {
            client: self.clone(),
        }
    }
}

impl Channels {
    /// `GET /api/channels`.
    pub async fn list(&self) -> Result<Vec<Channel>> {
        self.client
            .json(Req::get("/api/channels").sensitive())
            .await
    }

    /// `GET /api/channels/types`, sorted by id.
    pub async fn kinds(&self) -> Result<Vec<Kind>> {
        let by_id: std::collections::BTreeMap<String, Kind> =
            self.client.json(Req::get("/api/channels/types")).await?;
        Ok(by_id
            .into_iter()
            .map(|(id, kind)| Kind { id, ..kind })
            .collect())
    }

    /// `GET /api/channel-hub/status`: what is running now.
    pub async fn live(&self) -> Result<Vec<Live>> {
        let status: HubStatus = self
            .client
            .json(Req::get("/api/channel-hub/status").sensitive())
            .await?;
        Ok(status.connectors.into_values().collect())
    }

    /// `GET /api/secrets` (admin), names only.
    pub async fn secret_names(&self) -> Result<Vec<String>> {
        let rows: Vec<SecretRow> = self
            .client
            .json(Req::get("/api/secrets").sensitive())
            .await?;
        Ok(rows.into_iter().map(|r| r.name).collect())
    }

    /// `POST /api/secrets` (admin): save a token. No agent is granted it: a
    /// grant would let the agent's owner read it back, and the connectors read
    /// it by name without one. A name already in use is [`Error::Conflict`](crate::Error::Conflict).
    pub async fn create_secret(&self, name: &str, value: &str) -> Result<()> {
        if value.is_empty() {
            return Err(Error::InvalidInput("the token is empty".into()));
        }
        let body = serde_json::json!({
            "name": name,
            "value": value,
            "category": "tokens",
            "description": "Added with a channel",
        });
        let req = Req::post("/api/secrets").json_body(&body)?;
        self.client.send(&req.sensitive()).await.map(drop)
    }

    /// `DELETE /api/secrets/{name}` (admin).
    pub async fn delete_secret(&self, name: &str) -> Result<()> {
        let req = Req::delete(format!("/api/secrets/{}", part(name)?));
        self.client.send(&req).await.map(drop)
    }

    /// `POST /api/channels`. An agent has one channel of each kind: adding it
    /// again replaces it, switched on. Returns the new row id.
    pub async fn add(&self, agent: &str, kind: &str, config: &Map<String, Value>) -> Result<i64> {
        let body = serde_json::json!({ "agent_name": agent, "type": kind, "config": config });
        let req = Req::post("/api/channels").json_body(&body)?;
        let added: Added = self.client.json(req.sensitive()).await?;
        Ok(added.id)
    }

    /// `POST /api/channels/{id}/toggle` with the wanted state.
    pub async fn set_enabled(&self, id: i64, enabled: bool) -> Result<()> {
        let req = Req::post(format!("/api/channels/{id}/toggle"))
            .json_body(&serde_json::json!({ "enabled": enabled }))?;
        self.client.send(&req).await.map(drop)
    }

    /// `DELETE /api/channels/{agent}/{kind}`. The saved secret stays.
    pub async fn remove(&self, agent: &str, kind: &str) -> Result<()> {
        let req = Req::delete(format!("/api/channels/{}/{}", part(agent)?, part(kind)?));
        self.client.send(&req).await.map(drop)
    }
}
