// SPDX-License-Identifier: AGPL-3.0-or-later
//! AI providers and the secrets that hold their keys.
//!
//! Sources: `tinyagentos/routes/providers.py` and `routes/secrets.py` as of
//! `v1.0.0-beta.59`. Everything but the two reads is admin only; a member gets
//! [`Error::Forbidden`](crate::Error::Forbidden).
//!
//! Keys only ever travel towards the controller. There is no call that reads a
//! secret back, the inline `api_key` the controller sends to admins is not
//! modelled, and an error from a request that carried a key keeps its kind and
//! status but none of the server's text.

use std::time::Duration;

use serde::{Deserialize, Serialize};

use crate::client::{Client, Req};
use crate::error::{Error, Result};
use crate::models::ModelRef;
use crate::util::{
    encode_segment, lenient_vec, non_empty_text, opt_flag, opt_int, opt_num, opt_text,
};

/// A configured provider (`GET /api/providers`). The `api_key` field the
/// server returns to admins is deliberately not modelled.
///
/// `None` means the controller did not say: worker rows carry no lifecycle
/// fields, and older controllers send no `models_seeded`.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Provider {
    /// Provider name. Worker rows are `<worker>/<backend>`.
    #[serde(default)]
    pub name: String,
    /// Provider type, for example `openai` or `anthropic`.
    #[serde(default, rename = "type")]
    pub kind: String,
    /// Default model.
    #[serde(default)]
    pub model: Option<String>,
    /// Models, from a live probe or the configured seed.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub models: Vec<ModelRef>,
    /// `local` or `worker:<name>`.
    #[serde(default)]
    pub source: Option<String>,
    /// `local`, `network` or `cloud`.
    #[serde(default)]
    pub category: Option<String>,
    /// Probe status, for example `ok`.
    #[serde(default)]
    pub status: Option<String>,
    /// Backend URL.
    #[serde(default)]
    pub url: Option<String>,
    /// Enabled flag (default true).
    #[serde(default = "yes")]
    pub enabled: bool,
    /// Routing priority, lower first.
    #[serde(default, deserialize_with = "opt_int")]
    pub priority: Option<i64>,
    /// How long the last probe took.
    #[serde(default, deserialize_with = "opt_num")]
    pub response_ms: Option<f64>,
    /// NAME of the secret that holds the key, never the key.
    #[serde(default, deserialize_with = "opt_text")]
    pub api_key_secret: Option<String>,
    /// The key sits in the controller's settings file (an inline `api_key`).
    /// Only that fact is kept; the value is dropped while the row is read.
    /// Always false for a member, who is not sent the field.
    #[serde(
        default,
        rename(deserialize = "api_key"),
        deserialize_with = "non_empty_text"
    )]
    pub has_inline_key: bool,
    /// `running`, `stopped`, ...; only for programs taOS starts and stops.
    #[serde(default, deserialize_with = "opt_text")]
    pub lifecycle_state: Option<String>,
    /// taOS starts it when needed and stops it when idle.
    #[serde(default, deserialize_with = "opt_flag")]
    pub auto_manage: Option<bool>,
    /// Idle minutes before taOS stops it.
    #[serde(default, deserialize_with = "opt_int")]
    pub keep_alive_minutes: Option<i64>,
    /// The machine a worker row comes from.
    #[serde(default, deserialize_with = "opt_text")]
    pub worker_name: Option<String>,
    /// That machine's platform.
    #[serde(default, deserialize_with = "opt_text")]
    pub worker_platform: Option<String>,
    /// The model list is the built-in one, not one the service reported.
    #[serde(default, deserialize_with = "opt_flag")]
    pub models_seeded: Option<bool>,
}

fn yes() -> bool {
    true
}

/// How long to wait for a call that may start or stop a program: the
/// controller waits up to a minute for a start and for a stop to drain.
const LIFECYCLE_WAIT: Duration = Duration::from_secs(180);

/// `/api/providers/<name>` or `/api/secrets/<name>` with the name encoded.
/// `.` and `..` are refused: a URL folds them away and reaches another route.
fn named(base: &str, name: &str) -> Result<String> {
    if matches!(name, "" | "." | "..") {
        return Err(Error::InvalidInput("that name cannot be used".into()));
    }
    Ok(format!("{base}/{}", encode_segment(name)))
}

fn not_empty(value: &str) -> Result<()> {
    if value.is_empty() {
        return Err(Error::InvalidInput("the key is empty".into()));
    }
    Ok(())
}

/// `GET /api/providers/types`.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct ProviderTypes {
    /// Every type the controller accepts.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub all: Vec<String>,
    /// Online services.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub cloud: Vec<String>,
    /// Programs that run on the controller or another machine.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub local: Vec<String>,
}

/// `POST /api/providers/test`. The probe carries no key, so `reachable` says
/// that something answered, not that a key works.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct TestResult {
    /// The service answered.
    #[serde(default)]
    pub reachable: bool,
    /// How long it took.
    #[serde(default)]
    pub response_ms: Option<f64>,
    /// Models it listed.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub models: Vec<ModelRef>,
    /// Why not, in the controller's words.
    #[serde(default)]
    pub error: Option<String>,
}

/// The body of `POST /api/providers`.
#[derive(Debug, Clone, PartialEq, Serialize, Default)]
pub struct NewProvider {
    /// Unique name.
    pub name: String,
    /// Provider type.
    #[serde(rename = "type")]
    pub kind: String,
    /// Address; the controller fills it in for well known services.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub url: Option<String>,
    /// Name of the secret that holds the key.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub api_key_secret: Option<String>,
    /// Routing priority, lower goes first.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub priority: Option<i64>,
}

/// Reply of [`Providers::add`].
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Added {
    /// `added`.
    #[serde(default)]
    pub status: String,
    /// The new provider.
    #[serde(default)]
    pub name: String,
    /// `discovered`, `defaults`, `supplied` or `none`; absent on older
    /// controllers. Only `discovered` says anything about the address or key.
    #[serde(default)]
    pub models_source: Option<String>,
}

/// The body of `PATCH /api/providers/{name}`: only what is set changes. It has
/// no `api_key`; keys go to the secret store.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
#[serde(deny_unknown_fields)]
pub struct ProviderPatch {
    /// Use this provider.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub enabled: Option<bool>,
    /// Start and stop it by itself.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub auto_manage: Option<bool>,
    /// Idle minutes before it stops.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub keep_alive_minutes: Option<i64>,
    /// New address.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub url: Option<String>,
    /// Name of the secret that holds the key.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub api_key_secret: Option<String>,
    /// Routing priority, lower goes first.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub priority: Option<i64>,
}

/// Provider calls. Obtain with [`Client::providers`].
#[derive(Debug, Clone)]
pub struct Providers {
    client: Client,
}

impl Client {
    /// Provider and key calls.
    pub fn providers(&self) -> Providers {
        Providers {
            client: self.clone(),
        }
    }
}

impl Providers {
    /// `GET /api/providers/types`.
    pub async fn types(&self) -> Result<ProviderTypes> {
        self.client.json(Req::get("/api/providers/types")).await
    }

    /// `GET /api/providers`. The controller probes each one, so this can take
    /// well over ten seconds.
    pub async fn list(&self) -> Result<Vec<Provider>> {
        self.client
            .json(Req::get("/api/providers").sensitive())
            .await
    }

    /// `POST /api/providers/test`. May start a stopped program first.
    pub async fn test(&self, kind: &str, url: &str) -> Result<TestResult> {
        let body = serde_json::json!({ "type": kind, "url": url });
        let req = Req::post("/api/providers/test").json_body(&body)?;
        self.client.json(req.wait(LIFECYCLE_WAIT)).await
    }

    /// `POST /api/providers`.
    pub async fn add(&self, provider: &NewProvider) -> Result<Added> {
        self.client
            .json(Req::post("/api/providers").json_body(provider)?)
            .await
    }

    /// `PATCH /api/providers/{name}`: changes it in place.
    pub async fn patch(&self, name: &str, patch: &ProviderPatch) -> Result<()> {
        let req = Req::patch(named("/api/providers", name)?).json_body(patch)?;
        self.client.send(&req).await.map(drop)
    }

    /// `DELETE /api/providers/{name}`. The saved key stays.
    pub async fn remove(&self, name: &str) -> Result<()> {
        let req = Req::delete(named("/api/providers", name)?);
        self.client.send(&req).await.map(drop)
    }

    /// `POST /api/providers/{name}/start`. A timeout does not mean it failed.
    pub async fn start(&self, name: &str) -> Result<()> {
        let path = format!("{}/start", named("/api/providers", name)?);
        let req = Req::post(path).wait(LIFECYCLE_WAIT);
        self.client.send(&req).await.map(drop)
    }

    /// `POST /api/providers/{name}/stop`. A timeout does not mean it failed.
    pub async fn stop(&self, name: &str, force: bool) -> Result<()> {
        let path = format!("{}/stop", named("/api/providers", name)?);
        let req = Req::post(path).json_body(&serde_json::json!({ "force": force }))?;
        self.client.send(&req.wait(LIFECYCLE_WAIT)).await.map(drop)
    }

    /// `POST /api/secrets`: save a new key. A name already in use is
    /// [`Error::Conflict`](crate::Error::Conflict) and nothing changes.
    pub async fn create_key(&self, name: &str, value: &str, description: &str) -> Result<()> {
        not_empty(value)?;
        let body = serde_json::json!({
            "name": name,
            "value": value,
            "category": "api-key",
            "description": description,
        });
        let req = Req::post("/api/secrets").json_body(&body)?;
        self.client.send(&req.sensitive()).await.map(drop)
    }

    /// `PUT /api/secrets/{name}` with the new value only, so what else the
    /// secret holds (category, the agents it is granted to) stays.
    pub async fn replace_key(&self, name: &str, value: &str) -> Result<()> {
        not_empty(value)?;
        let req = Req::put(named("/api/secrets", name)?)
            .json_body(&serde_json::json!({ "value": value }))?;
        self.client.send(&req.sensitive()).await.map(drop)
    }

    /// `DELETE /api/secrets/{name}`.
    pub async fn delete_key(&self, name: &str) -> Result<()> {
        let req = Req::delete(named("/api/secrets", name)?);
        self.client.send(&req).await.map(drop)
    }
}
