// SPDX-License-Identifier: AGPL-3.0-or-later
//! The `providers.*` and `secrets.*` operations.
//!
//! `secrets.create` and `secrets.replace` carry a key in `value`. It is read
//! with `arg_str`, whose errors name the argument and never its content, and no
//! error here formats what the caller sent.

use serde_json::{json, Value};
use taos_client::providers::{NewProvider, ProviderPatch};
use taos_client::{Client, Error, Result};

use crate::ops::{arg_str, opt_str, to_value};

/// Run one `providers.*` or `secrets.*` operation.
pub async fn run(c: &Client, op: &str, args: Value) -> Result<Value> {
    let p = c.providers();
    let done = |()| Value::Null;
    match op {
        "providers.types" => to_value(&p.types().await?),
        "providers.list" => to_value(&p.list().await?),
        "providers.test" => to_value(
            &p.test(arg_str(&args, "type")?, arg_str(&args, "url")?)
                .await?,
        ),
        "providers.add" => {
            let new = NewProvider {
                name: arg_str(&args, "name")?.to_string(),
                kind: arg_str(&args, "type")?.to_string(),
                url: opt_str(&args, "url"),
                api_key_secret: opt_str(&args, "api_key_secret"),
                priority: args.get("priority").and_then(Value::as_i64),
            };
            to_value(&p.add(&new).await?)
        }
        "providers.patch" => {
            let patch: ProviderPatch = serde_json::from_value(
                args.get("patch").cloned().unwrap_or(json!(null)),
            )
            .map_err(|_| Error::InvalidInput("`patch` has an unknown or wrong field".into()))?;
            p.patch(arg_str(&args, "name")?, &patch).await.map(done)
        }
        "providers.remove" => p.remove(arg_str(&args, "name")?).await.map(done),
        "providers.start" => p.start(arg_str(&args, "name")?).await.map(done),
        "providers.stop" => {
            let force = args.get("force").and_then(Value::as_bool).unwrap_or(false);
            p.stop(arg_str(&args, "name")?, force).await.map(done)
        }
        "secrets.create" => {
            let description = opt_str(&args, "description").unwrap_or_default();
            p.create_key(
                arg_str(&args, "name")?,
                arg_str(&args, "value")?,
                &description,
            )
            .await
            .map(done)
        }
        "secrets.replace" => p
            .replace_key(arg_str(&args, "name")?, arg_str(&args, "value")?)
            .await
            .map(done),
        "secrets.delete" => p.delete_key(arg_str(&args, "name")?).await.map(done),
        _ => Err(Error::InvalidInput(format!("unknown operation `{op}`"))),
    }
}
