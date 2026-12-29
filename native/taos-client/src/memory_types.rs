// SPDX-License-Identifier: AGPL-3.0-or-later
//! What the memory routes answer. Re-exported by [`crate::memory`].
//!
//! `None` means the controller did not say: a store it does not have is sent as
//! `{}`, which must never read as zero.

use serde::{Deserialize, Deserializer, Serialize};
use serde_json::Value;

use crate::util::{lenient_vec, opt_int, opt_num, opt_text};

/// An object with something in it, or `None` for `{}`, `null` and the absent.
fn section<'de, D, T>(d: D) -> Result<Option<T>, D::Error>
where
    D: Deserializer<'de>,
    T: serde::de::DeserializeOwned,
{
    match Value::deserialize(d)? {
        Value::Object(m) if !m.is_empty() => serde_json::from_value(Value::Object(m))
            .map(Some)
            .map_err(serde::de::Error::custom),
        _ => Ok(None),
    }
}

/// `GET /api/memory/backend/capabilities`.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Capabilities {
    /// Backend name.
    #[serde(default)]
    pub name: String,
    /// Backend version.
    #[serde(default)]
    pub version: String,
    /// For example `catalog` and `pipeline`.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub capabilities: Vec<String>,
}

/// The knowledge graph.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct KgStats {
    /// Things known.
    #[serde(default, deserialize_with = "opt_int")]
    pub entities: Option<i64>,
    /// Facts about them.
    #[serde(default, deserialize_with = "opt_int")]
    pub triples: Option<i64>,
    /// Facts that still hold.
    #[serde(default, deserialize_with = "opt_int")]
    pub active_triples: Option<i64>,
}

/// The archive of kept events.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct ArchiveStats {
    /// Events kept.
    #[serde(default, deserialize_with = "opt_int")]
    pub total_events: Option<i64>,
    /// Epoch seconds of the first.
    #[serde(default, deserialize_with = "opt_num")]
    pub oldest_event: Option<f64>,
    /// Epoch seconds of the last.
    #[serde(default, deserialize_with = "opt_num")]
    pub newest_event: Option<f64>,
    /// Size on disk.
    #[serde(default, deserialize_with = "opt_num")]
    pub disk_usage_mb: Option<f64>,
}

/// `GET /api/memory/stats`.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct MemoryStats {
    /// Knowledge graph.
    #[serde(default, deserialize_with = "section")]
    pub kg: Option<KgStats>,
    /// Archive.
    #[serde(default, deserialize_with = "section")]
    pub archive: Option<ArchiveStats>,
    /// Search index, as sent.
    #[serde(default, deserialize_with = "section")]
    pub vector: Option<Value>,
    /// Session summaries, as sent.
    #[serde(default, deserialize_with = "section")]
    pub crystals: Option<Value>,
}

/// `GET /api/memory/catalog/stats`.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct CatalogStats {
    /// Sessions sorted so far.
    #[serde(default, deserialize_with = "opt_int")]
    pub total_sessions: Option<i64>,
    /// Days they are from.
    #[serde(default, deserialize_with = "opt_int")]
    pub days_cataloged: Option<i64>,
    /// The last day that was sorted.
    #[serde(default, deserialize_with = "opt_text")]
    pub last_split_date: Option<String>,
}

/// One sorted session. The host paths the controller sends are not modelled.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Session {
    /// Number in the catalog; a rebuild gives new ones.
    #[serde(default)]
    pub id: i64,
    /// `YYYY-MM-DD`.
    #[serde(default)]
    pub date: String,
    /// Title.
    #[serde(default)]
    pub topic: String,
    /// One or two sentences.
    #[serde(default)]
    pub description: String,
    /// Kind of work.
    #[serde(default)]
    pub category: String,
    /// `HH:MM`, UTC.
    #[serde(default)]
    pub start_str: String,
    /// `HH:MM`, UTC.
    #[serde(default)]
    pub end_str: String,
    /// Length in words the controller chose, for example `40min`.
    #[serde(default)]
    pub duration_str: String,
    /// Events in it.
    #[serde(default, deserialize_with = "opt_int")]
    pub turn_count: Option<i64>,
}

/// One session with its archive lines.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct SessionLines {
    /// The session.
    #[serde(flatten)]
    pub session: Session,
    /// Archive events, one JSON object in text each; at most 100.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub archive_lines: Vec<String>,
}

/// Cutting one day into sessions.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct SplitResult {
    /// Sessions the day has now.
    #[serde(default, deserialize_with = "opt_int")]
    pub sessions_created: Option<i64>,
    /// It was sorted before and was left alone.
    #[serde(default)]
    pub skipped: bool,
    /// For example `no archive file`.
    #[serde(default, deserialize_with = "opt_text")]
    pub error: Option<String>,
}

/// Titling or summarising one day.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct StageResult {
    /// Which tier did it (titling).
    #[serde(default, deserialize_with = "opt_int")]
    pub tier: Option<i64>,
    /// Which model.
    #[serde(default, deserialize_with = "opt_text")]
    pub model: Option<String>,
    /// Sessions summarised.
    #[serde(default, deserialize_with = "opt_int")]
    pub crystallized: Option<i64>,
    /// The stage did not run.
    #[serde(default)]
    pub skipped: bool,
    /// Why it did not.
    #[serde(default, deserialize_with = "opt_text")]
    pub reason: Option<String>,
    /// One entry for each session that failed.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub errors: Vec<Value>,
}

/// What sorting one day did.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct DayResult {
    /// `YYYY-MM-DD`.
    #[serde(default)]
    pub date: String,
    /// Cutting into sessions.
    #[serde(default)]
    pub split: SplitResult,
    /// Titles and descriptions.
    #[serde(default)]
    pub enrich: StageResult,
    /// Summaries.
    #[serde(default)]
    pub crystallize: StageResult,
}

/// `GET /api/memory/model`.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct MemoryModel {
    /// The chosen model; `None` is the built-in default.
    #[serde(default, deserialize_with = "opt_text")]
    pub model: Option<String>,
    /// The installed memory service can choose one.
    #[serde(default)]
    pub supported: bool,
}

/// `scheme://user:password@host` without the user and password.
fn no_userinfo<'de, D: Deserializer<'de>>(d: D) -> Result<String, D::Error> {
    let s = String::deserialize(d)?;
    Ok(match url::Url::parse(&s) {
        Ok(mut u) if !u.username().is_empty() || u.password().is_some() => {
            if u.set_username("").is_err() || u.set_password(None).is_err() {
                return Ok(String::new());
            }
            u.to_string().trim_end_matches('/').to_string()
        }
        _ => s,
    })
}

/// `GET /api/settings/memory-url`: where the memory service is.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Endpoint {
    /// Its address, without any user name or password.
    #[serde(default, deserialize_with = "no_userinfo")]
    pub url: String,
    /// It runs on the controller.
    #[serde(default)]
    pub is_local: bool,
    /// It answered just now.
    #[serde(default)]
    pub reachable: bool,
    /// The tier it reports.
    #[serde(default, deserialize_with = "opt_text")]
    pub tier: Option<String>,
}
