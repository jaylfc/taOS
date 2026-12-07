// SPDX-License-Identifier: AGPL-3.0-or-later
//! Agent terminal sessions: list, kill, restart.
//!
//! Source: `tinyagentos/routes/agents.py` terminal sessions routes:
//! - `GET /api/agents/{name}/terminals` — list active sessions
//! - `DELETE /api/agents/{name}/terminals/{session_id}` — kill a session
//! - `POST /api/agents/{name}/terminals/{session_id}/restart` — restart a session
//!
//! These routes exist on the controller but have no web UI. The native client
//! surfaces them for the `taos agents terminals` CLI and the terminal sessions
//! section in the agent detail pane.
//!
//! A terminal session entry:
//! ```json
//! {"session_id": "abc123", "shortcut_idx": 0, "kind": "container-terminal", "started_at": "2026-12-01T12:00:00Z"}
//! ```

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::client::{Client, Req};
use crate::error::Result;
use crate::util::encode_segment;

/// A terminal session as listed by `GET /api/agents/{name}/terminals`.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct TerminalSession {
    /// Opaque session identifier.
    #[serde(default)]
    pub session_id: String,
    /// Index of the shortcut that created this session.
    #[serde(default)]
    pub shortcut_idx: usize,
    /// Shortcut kind: `container-terminal` or `tui`.
    #[serde(default)]
    pub kind: String,
    /// When the session was started (ISO 8601).
    #[serde(default)]
    pub started_at: String,
}

/// Result of a terminal session action (kill, restart).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct TerminalActionResult {
    /// True if the action succeeded.
    #[serde(default)]
    pub ok: bool,
    /// Controller's message when `ok` is false.
    #[serde(default)]
    pub message: String,
}

/// Terminal sessions calls. Obtain with [`Client::terminals`].
#[derive(Debug, Clone)]
pub struct Terminals {
    client: Client,
}

impl Client {
    /// Terminal sessions calls.
    pub fn terminals(&self) -> Terminals {
        Terminals {
            client: self.clone(),
        }
    }
}

impl Terminals {
    /// `GET /api/agents/{name}/terminals`: list active terminal sessions.
    ///
    /// Owner or admin. 403 if the caller is not the owner or admin; 404 if the
    /// agent does not exist.
    pub async fn list(&self, agent_name: &str) -> Result<Vec<TerminalSession>> {
        let req = Req::get(format!(
            "/api/agents/{}/terminals",
            encode_segment(agent_name)
        ));
        self.client.json(req).await
    }

    /// `DELETE /api/agents/{name}/terminals/{session_id}`: kill a terminal session.
    ///
    /// Owner or admin. 403 if the caller is not the owner or admin; 404 if the
    /// agent or session does not exist.
    pub async fn kill(&self, agent_name: &str, session_id: &str) -> Result<TerminalActionResult> {
        let req = Req::delete(format!(
            "/api/agents/{}/terminals/{}",
            encode_segment(agent_name),
            encode_segment(session_id)
        ));
        self.client.json(req).await
    }

    /// `POST /api/agents/{name}/terminals/{session_id}/restart`: restart a terminal session.
    ///
    /// Owner or admin. Re-attaches to the same tmux session when available.
    /// 403 if the caller is not the owner or admin; 404 if the agent or session
    /// does not exist; 500 if the container operation fails.
    pub async fn restart(&self, agent_name: &str, session_id: &str) -> Result<TerminalActionResult> {
        let req = Req::post(format!(
            "/api/agents/{}/terminals/{}/restart",
            encode_segment(agent_name),
            encode_segment(session_id)
        ));
        self.client.json(req).await
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::tests::common::*;

    #[tokio::test]
    async fn list_decodes_fixture() {
        let (server, client) = signed_in().await;
        get_fixture(&server, "/api/agents/test-agent/terminals", "terminals_list.json").await;
        let sessions = client.terminals().list("test-agent").await.expect("list");
        assert_eq!(sessions.len(), 2);
        assert_eq!(sessions[0].session_id, "sess-001");
        assert_eq!(sessions[0].shortcut_idx, 0);
        assert_eq!(sessions[0].kind, "container-terminal");
        assert_eq!(sessions[1].session_id, "sess-002");
        assert_eq!(sessions[1].shortcut_idx, 1);
        assert_eq!(sessions[1].kind, "tui");
    }

    #[tokio::test]
    async fn kill_returns_ok() {
        let (server, client) = signed_in().await;
        get_fixture(&server, "/api/agents/test-agent/terminals/sess-001", "terminals_kill_ok.json").await;
        let result = client.terminals().kill("test-agent", "sess-001").await.expect("kill");
        assert!(result.ok);
        assert!(result.message.is_empty());
    }

    #[tokio::test]
    async fn kill_404_for_missing_session() {
        let (server, client) = signed_in().await;
        Mock::given(method("DELETE"))
            .and(path("/api/agents/test/terminals/missing"))
            .respond_with(
                ResponseTemplate::new(404)
                    .set_body_raw(r#"{"error":"Terminal session not found"}"#, "application/json"),
            )
            .mount(&server)
            .await;
        match client.terminals().kill("test", "missing").await {
            Err(crate::Error::NotFound { message }) => {
                assert!(message.contains("not found"));
            }
            other => panic!("{other:?}"),
        }
    }

    #[tokio::test]
    async fn restart_returns_ok() {
        let (server, client) = signed_in().await;
        get_fixture(&server, "/api/agents/test-agent/terminals/sess-001/restart", "terminals_restart_ok.json").await;
        let result = client.terminals().restart("test-agent", "sess-001").await.expect("restart");
        assert!(result.ok);
    }

    #[tokio::test]
    async fn list_403_is_forbidden() {
        let (server, client) = signed_in().await;
        Mock::given(method("GET"))
            .and(path("/api/agents/theirs/terminals"))
            .respond_with(
                ResponseTemplate::new(403)
                    .set_body_raw(r#"{"detail":"forbidden"}"#, "application/json"),
            )
            .mount(&server)
            .await;
        match client.terminals().list("theirs").await {
            Err(crate::Error::Forbidden { message, .. }) => {
                assert_eq!(message, "forbidden");
            }
            other => panic!("{other:?}"),
        }
    }
}