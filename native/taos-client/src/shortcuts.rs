// SPDX-License-Identifier: AGPL-3.0-or-later
//! Agent shortcuts: list and launch.
//!
//! Routes (in `tinyagentos/routes/shortcuts.py`):
//! `GET /api/agents/{agent_id}/shortcuts` and
//! `POST /api/agents/{agent_id}/shortcuts/{idx}/launch`.
//!
//! The controller filters the list by the caller's capability and, on launch,
//! mints a 30 s single-use signed ticket bound to the agent and shortcut index.

use serde::{Deserialize, Serialize};

use crate::client::{Client, Req};
use crate::error::Result;
use crate::util::{encode_segment, null_default};

/// One entry of `GET /api/agents/{id}/shortcuts`.
///
/// `requires_capability` is consumed by the controller and never exposed.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Shortcut {
    /// Zero-based index into the framework's shortcuts list.
    #[serde(default)]
    pub idx: usize,
    /// Shortcut kind: `container-terminal`, `tui` or `dashboard`.
    #[serde(default, deserialize_with = "null_default")]
    pub kind: String,
    /// Label to show.
    #[serde(default, deserialize_with = "null_default")]
    pub label: String,
    /// Icon name.
    #[serde(default, deserialize_with = "null_default")]
    pub icon: String,
}

/// The reply of `POST /api/agents/{id}/shortcuts/{idx}/launch`.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct ShortcutLaunch {
    /// URL the client opens to redeem the ticket (`/redeem?t=<token>`).
    #[serde(default, deserialize_with = "null_default")]
    pub redirect_url: String,
    /// Ticket lifetime in seconds (30).
    #[serde(default)]
    pub expires_in: u64,
}

/// Shortcuts calls. Obtain with [`Client::shortcuts`].
#[derive(Debug, Clone)]
pub struct Shortcuts {
    client: Client,
}

impl Client {
    /// Shortcuts calls.
    pub fn shortcuts(&self) -> Shortcuts {
        Shortcuts {
            client: self.clone(),
        }
    }
}

impl Shortcuts {
    /// `GET /api/agents/{agent_id}/shortcuts`: the capability-filtered list.
    pub async fn list(&self, agent_id: &str) -> Result<Vec<Shortcut>> {
        self.client
            .json(Req::get(format!(
                "/api/agents/{}/shortcuts",
                encode_segment(agent_id)
            )))
            .await
    }

    /// `POST /api/agents/{agent_id}/shortcuts/{idx}/launch`: mint a ticket.
    pub async fn launch(&self, agent_id: &str, idx: usize) -> Result<ShortcutLaunch> {
        self.client
            .json(Req::post(format!(
                "/api/agents/{}/shortcuts/{}/launch",
                encode_segment(agent_id),
                idx
            )))
            .await
    }
}
