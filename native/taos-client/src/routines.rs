// SPDX-License-Identifier: AGPL-3.0-or-later
//! Routines: the controller's cron table (`/api/tasks`).
//!
//! Sources: `tinyagentos/routes/tasks.py` and `scheduler/task_scheduler.py`.
//! Every route, the reads included, is admin only: a member gets
//! [`Error::Forbidden`](crate::Error::Forbidden). Schedules are cron text read
//! as UTC by the controller. There is no run-now route and no run history.
//!
//! The controller has a `toggle` route; it is not modelled, because it flips
//! whatever is stored and a repeat would undo it. Switch with [`Routines::update`].

use serde::{Deserialize, Serialize};

use crate::client::{Client, Req};
use crate::error::Result;
use crate::util::{lenient_vec, opt_int, opt_text};

/// One routine (`GET /api/tasks`).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Routine {
    /// Row id.
    #[serde(default)]
    pub id: i64,
    /// Its name.
    #[serde(default)]
    pub name: String,
    /// The agent it is for, if any.
    #[serde(default, deserialize_with = "opt_text")]
    pub agent_name: Option<String>,
    /// Cron text, five fields, UTC.
    #[serde(default)]
    pub schedule: String,
    /// What it asks for.
    #[serde(default)]
    pub command: String,
    /// Words about it.
    #[serde(default, deserialize_with = "opt_text")]
    pub description: Option<String>,
    /// Switched on.
    #[serde(default)]
    pub enabled: bool,
    /// When it last came due (Unix seconds). Not proof that anything ran.
    #[serde(default, deserialize_with = "opt_int")]
    pub last_run: Option<i64>,
    /// Written only when it comes due, so often absent or out of date.
    #[serde(default, deserialize_with = "opt_int")]
    pub next_run: Option<i64>,
}

/// One entry of a preset.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct PresetTask {
    /// Name of the routine it makes.
    #[serde(default)]
    pub name: String,
    /// Cron text.
    #[serde(default)]
    pub schedule: String,
    /// What it asks for.
    #[serde(default)]
    pub command: String,
    /// Words about it.
    #[serde(default, deserialize_with = "opt_text")]
    pub description: Option<String>,
}

/// A ready-made set of routines (`GET /api/tasks/presets`).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Preset {
    /// Row id.
    #[serde(default)]
    pub id: i64,
    /// Its name.
    #[serde(default)]
    pub name: String,
    /// Words about it.
    #[serde(default, deserialize_with = "opt_text")]
    pub description: Option<String>,
    /// The routines it makes.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub tasks: Vec<PresetTask>,
}

/// The body of `POST /api/tasks`.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct NewRoutine {
    /// Name.
    pub name: String,
    /// Cron text.
    pub schedule: String,
    /// What it asks for.
    pub command: String,
    /// The agent, or none.
    #[serde(default)]
    pub agent_name: Option<String>,
    /// Words about it.
    #[serde(default)]
    pub description: String,
}

/// The body of `PUT /api/tasks/{id}`: only what is set changes. The route takes
/// no agent, so there is none here.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
#[serde(deny_unknown_fields)]
pub struct RoutinePatch {
    /// New name.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub name: Option<String>,
    /// New cron text.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub schedule: Option<String>,
    /// New command.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub command: Option<String>,
    /// New words; empty clears them.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub description: Option<String>,
    /// Switched on or off.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub enabled: Option<bool>,
}

#[derive(Deserialize)]
struct Created {
    id: i64,
}

#[derive(Deserialize)]
struct Applied {
    tasks_created: i64,
}

/// Routine calls. Obtain with [`Client::routines`].
#[derive(Debug, Clone)]
pub struct Routines {
    client: Client,
}

impl Client {
    /// Routine calls.
    pub fn routines(&self) -> Routines {
        Routines {
            client: self.clone(),
        }
    }
}

impl Routines {
    /// `GET /api/tasks`.
    pub async fn list(&self) -> Result<Vec<Routine>> {
        self.client.json(Req::get("/api/tasks")).await
    }

    /// `GET /api/tasks/presets`.
    pub async fn presets(&self) -> Result<Vec<Preset>> {
        self.client.json(Req::get("/api/tasks/presets")).await
    }

    /// `POST /api/tasks`: the new row's id.
    pub async fn create(&self, routine: &NewRoutine) -> Result<i64> {
        let req = Req::post("/api/tasks").json_body(routine)?;
        Ok(self.client.json::<Created>(req).await?.id)
    }

    /// `PUT /api/tasks/{id}`. The route answers "updated" for an unknown id
    /// too, so read the list again afterwards.
    pub async fn update(&self, id: i64, patch: &RoutinePatch) -> Result<()> {
        let req = Req::put(format!("/api/tasks/{id}")).json_body(patch)?;
        self.client.send(&req).await.map(drop)
    }

    /// `DELETE /api/tasks/{id}`.
    pub async fn remove(&self, id: i64) -> Result<()> {
        let req = Req::delete(format!("/api/tasks/{id}"));
        self.client.send(&req).await.map(drop)
    }

    /// `POST /api/tasks/presets/{id}/apply`: how many routines it made. A second
    /// call makes them again.
    pub async fn apply_preset(&self, preset_id: i64, agent_name: &str) -> Result<i64> {
        let req = Req::post(format!("/api/tasks/presets/{preset_id}/apply"))
            .json_body(&serde_json::json!({ "agent_name": agent_name }))?;
        Ok(self.client.json::<Applied>(req).await?.tasks_created)
    }
}
