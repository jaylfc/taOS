// SPDX-License-Identifier: AGPL-3.0-or-later
//! Agent shortcuts: list and launch.
//!
//! Source: `tinyagentos/routes/shortcuts.py` (`list_shortcuts`, `launch_shortcut`).
//! The launch call returns a redirect URL with a short-lived HMAC ticket; the
//! native flow redeems it via `GET /redeem?t=<ticket>` which sets a session
//! cookie, then opens a WebSocket to `/shortcut/terminal/{agent}/{idx}` or
//! `/shortcut/dashboard/{agent}/{idx}/...`.
//!
//! A shortcut entry as returned by `list_shortcuts`:
//! ```json
//! {"idx": 0, "kind": "container-terminal", "label": "Shell", "icon": "terminal"}
//! ```
//!
//! The `launch_shortcut` response:
//! ```json
//! {"redirect_url": "http://controller/redeem?t=...", "expires_in": 30}
//! ```

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::client::{Client, Req};
use crate::error::Result;
use crate::util::encode_segment;

/// A shortcut as listed by `GET /api/agents/{name}/shortcuts`.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Shortcut {
    /// Index in the framework's shortcut list.
    #[serde(default)]
    pub idx: usize,
    /// Kind: `container-terminal`, `tui`, or `dashboard`.
    #[serde(default)]
    pub kind: String,
    /// Human-readable label.
    #[serde(default)]
    pub label: String,
    /// Icon name (frontend token).
    #[serde(default)]
    pub icon: String,
}

/// The response from `POST /api/agents/{name}/shortcuts/{idx}/launch`.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct LaunchResult {
    /// URL to `GET /redeem?t=<ticket>`; the native client follows this to
    /// establish the session cookie, then opens the WebSocket.
    #[serde(default)]
    pub redirect_url: String,
    /// Seconds until the ticket expires (30).
    #[serde(default)]
    pub expires_in: u32,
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
    /// `GET /api/agents/{name}/shortcuts`: list capability-filtered shortcuts.
    ///
    /// Returns only the shortcuts the caller is permitted to use (capability
    /// check is done server-side). 403 if the caller lacks the capability for
    /// any shortcut; 404 if the agent does not exist.
    pub async fn list(&self, agent_name: &str) -> Result<Vec<Shortcut>> {
        let req = Req::get(format!(
            "/api/agents/{}/shortcuts",
            encode_segment(agent_name)
        ));
        self.client.json(req).await
    }

    /// `POST /api/agents/{name}/shortcuts/{idx}/launch`: mint a launch ticket.
    ///
    /// Owner or admin with the required capability. 403 if the caller lacks the
    /// capability; 404 if the agent or shortcut index does not exist.
    pub async fn launch(&self, agent_name: &str, idx: usize) -> Result<LaunchResult> {
        let req = Req::post(format!(
            "/api/agents/{}/shortcuts/{}/launch",
            encode_segment(agent_name),
            idx
        ));
        self.client.json(req).await
    }

    /// Convenience: launch and return the ticket string extracted from the
    /// redirect URL. The caller must redeem it via `GET /redeem?t=<ticket>`
    /// (handled by the terminal bridge or dashboard proxy).
    pub async fn launch_ticket(&self, agent_name: &str, idx: usize) -> Result<String> {
        let result = self.launch(agent_name, idx).await?;
        // redirect_url is like "http://host/redeem?t=<ticket>"
        let url = result.redirect_url;
        let ticket = url.split("t=").nth(1).unwrap_or("").to_string();
        Ok(ticket)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::tests::common::*;

    #[tokio::test]
    async fn list_decodes_fixture() {
        let (server, client) = signed_in().await;
        get_fixture(&server, "/api/agents/test-agent/shortcuts", "shortcuts_list.json").await;
        let shortcuts = client.shortcuts().list("test-agent").await.expect("list");
        assert_eq!(shortcuts.len(), 3);
        assert_eq!(shortcuts[0].kind, "container-terminal");
        assert_eq!(shortcuts[0].label, "Shell");
        assert_eq!(shortcuts[1].kind, "tui");
        assert_eq!(shortcuts[1].label, "Hermes TUI");
        assert_eq!(shortcuts[2].kind, "dashboard");
        assert_eq!(shortcuts[2].label, "Gateway Dashboard");
    }

    #[tokio::test]
    async fn launch_returns_redirect_with_ticket() {
        let (server, client) = signed_in().await;
        get_fixture(&server, "/api/agents/test-agent/shortcuts/0/launch", "shortcuts_launch.json").await;
        let result = client.shortcuts().launch("test-agent", 0).await.expect("launch");
        assert!(result.redirect_url.contains("/redeem?t="));
        assert_eq!(result.expires_in, 30);
    }

    #[tokio::test]
    async fn launch_ticket_extracts_ticket() {
        let (server, client) = signed_in().await;
        get_fixture(&server, "/api/agents/test-agent/shortcuts/1/launch", "shortcuts_launch_tui.json").await;
        let ticket = client.shortcuts().launch_ticket("test-agent", 1).await.expect("ticket");
        assert!(!ticket.is_empty());
        assert!(!ticket.contains("/"));
    }

    #[tokio::test]
    async fn list_403_is_forbidden() {
        let (server, client) = signed_in().await;
        Mock::given(method("GET"))
            .and(path("/api/agents/theirs/shortcuts"))
            .respond_with(
                ResponseTemplate::new(403)
                    .set_body_raw(r#"{"detail":"forbidden"}"#, "application/json"),
            )
            .mount(&server)
            .await;
        match client.shortcuts().list("theirs").await {
            Err(crate::Error::Forbidden { message, .. }) => {
                assert_eq!(message, "forbidden");
            }
            other => panic!("{other:?}"),
        }
    }

    #[tokio::test]
    async fn launch_404_for_bad_idx() {
        let (server, client) = signed_in().await;
        Mock::given(method("POST"))
            .and(path("/api/agents/test/shortcuts/99/launch"))
            .respond_with(
                ResponseTemplate::new(404)
                    .set_body_raw(r#"{"detail":"Shortcut idx 99 not found"}"#, "application/json"),
            )
            .mount(&server)
            .await;
        match client.shortcuts().launch("test", 99).await {
            Err(crate::Error::NotFound { message }) => {
                assert!(message.contains("99"));
            }
            other => panic!("{other:?}"),
        }
    }
}