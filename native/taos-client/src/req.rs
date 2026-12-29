// SPDX-License-Identifier: AGPL-3.0-or-later
//! One request as [`Client`](crate::Client) sends it.

use std::fmt;
use std::time::Duration;

use reqwest::Method;
use serde::Serialize;

use crate::error::{Error, Result};

/// A request description, built fluently and executed by [`Client`].
#[derive(Clone)]
pub(crate) struct Req {
    pub(crate) method: Method,
    /// Already percent-encoded path, starting with `/`.
    pub(crate) path: String,
    pub(crate) query: Vec<(String, String)>,
    pub(crate) json: Option<serde_json::Value>,
    pub(crate) accept: &'static str,
    pub(crate) redirect_ok: bool,
    pub(crate) stream: bool,
    /// Secrets travel here. Decode errors never quote the body; with a JSON
    /// body (a key being saved) a refusal keeps none of the server's text.
    pub(crate) sensitive: bool,
    /// Wait at least this long, for calls the controller is slow to answer.
    pub(crate) wait: Option<Duration>,
}

impl fmt::Debug for Req {
    // The JSON body can hold a password or a PIN, so it is never printed.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Req")
            .field("method", &self.method)
            .field("path", &self.path)
            .field(
                "query",
                &self.query.iter().map(|(k, _)| k).collect::<Vec<_>>(),
            )
            .field("json", &self.json.as_ref().map(|_| "<redacted>"))
            .finish_non_exhaustive()
    }
}

impl Req {
    fn new(method: Method, path: impl Into<String>) -> Self {
        Self {
            method,
            path: path.into(),
            query: Vec::new(),
            json: None,
            accept: "application/json",
            redirect_ok: false,
            stream: false,
            sensitive: false,
            wait: None,
        }
    }
    pub(crate) fn get(path: impl Into<String>) -> Self {
        Self::new(Method::GET, path)
    }
    pub(crate) fn post(path: impl Into<String>) -> Self {
        Self::new(Method::POST, path)
    }
    pub(crate) fn put(path: impl Into<String>) -> Self {
        Self::new(Method::PUT, path)
    }
    pub(crate) fn patch(path: impl Into<String>) -> Self {
        Self::new(Method::PATCH, path)
    }
    pub(crate) fn delete(path: impl Into<String>) -> Self {
        Self::new(Method::DELETE, path)
    }
    pub(crate) fn query(mut self, k: &str, v: impl ToString) -> Self {
        self.query.push((k.to_string(), v.to_string()));
        self
    }
    pub(crate) fn opt_query(self, k: &str, v: Option<impl ToString>) -> Self {
        match v {
            Some(v) => self.query(k, v),
            None => self,
        }
    }
    pub(crate) fn json_body<B: Serialize>(mut self, body: &B) -> Result<Self> {
        self.json = Some(
            serde_json::to_value(body)
                .map_err(|e| Error::InvalidInput(format!("request body: {e}")))?,
        );
        Ok(self)
    }
    pub(crate) fn redirect_ok(mut self) -> Self {
        self.redirect_ok = true;
        self
    }
    pub(crate) fn streaming(mut self, accept: &'static str) -> Self {
        self.stream = true;
        self.accept = accept;
        self
    }
    pub(crate) fn wait(mut self, d: Duration) -> Self {
        self.wait = Some(d);
        self
    }
    pub(crate) fn sensitive(mut self) -> Self {
        self.sensitive = true;
        self
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn req_debug_never_prints_the_body() {
        let req = Req::post("/auth/login")
            .json_body(&serde_json::json!({"password": "hunter2-pw", "pin": "4321"}))
            .expect("body");
        let dump = format!("{req:?} {req:#?}");
        assert!(
            !dump.contains("hunter2") && !dump.contains("4321"),
            "{dump}"
        );
    }
}
