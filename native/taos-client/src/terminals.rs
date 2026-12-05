// SPDX-License-Identifier: AGPL-3.0-or-later
//! Agent terminal sessions: list, kill and restart.
//!
//! Routes (session upkeep, no web UI yet):
//! `GET /api/agents/{agent}/terminals`,
//! `DELETE /api/agents/{agent}/terminals/{session}` and
//! `POST /api/agents/{agent}/terminals/{session}/restart`.

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::client::{Client, Req};
use crate::error::Result;
use crate::util::{encode_segment, null_default};

/// One terminal session of `GET /api/agents/{agent}/terminals`.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct TerminalSession {
    /// Session id.
    #[serde(default, deserialize_with = "null_default")]
    pub id: String,
    /// Shortcut index the session was opened from.
    #[serde(default)]
    pub shortcut_idx: usize,
    /// Kind: `container-terminal` or `tui`.
    #[serde(default, deserialize_with = "null_default")]
    pub kind: String,
    /// When the session was started, epoch seconds.
    #[serde(default)]
    pub started_at: Option<f64>,
}

/// Terminals calls. Obtain with [`Client::terminals`].
#[derive(Debug, Clone)]
pub struct Terminals {
    client: Client,
}

impl Client {
    /// Terminals calls.
    pub fn terminals(&self) -> Terminals {
        Terminals {
            client: self.clone(),
        }
    }
}

impl Terminals {
    /// `GET /api/agents/{agent}/terminals`: the live terminal sessions.
    pub async fn list(&self, agent: &str) -> Result<Vec<TerminalSession>> {
        self.client
            .json(Req::get(format!(
                "/api/agents/{}/terminals",
                encode_segment(agent)
            )))
            .await
    }

    /// `DELETE /api/agents/{agent}/terminals/{session}`: kill one session.
    pub async fn kill(&self, agent: &str, session: &str) -> Result<Value> {
        self.client
            .json(Req::delete(format!(
                "/api/agents/{}/terminals/{}",
                encode_segment(agent),
                encode_segment(session)
            )))
            .await
    }

    /// `POST /api/agents/{agent}/terminals/{session}/restart`: restart one session.
    pub async fn restart(&self, agent: &str, session: &str) -> Result<Value> {
        self.client
            .json(Req::post(format!(
                "/api/agents/{}/terminals/{}/restart",
                encode_segment(agent),
                encode_segment(session)
            )))
            .await
    }
}
