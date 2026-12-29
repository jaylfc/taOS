// SPDX-License-Identifier: AGPL-3.0-or-later
//! The `channels.*` operations.
//!
//! `channels.secret_create` carries a token in `value`. It is read with
//! `arg_str`, whose errors name the argument and never its content, and no
//! error here formats what the caller sent.

use serde_json::{json, Map, Value};
use taos_client::{Client, Error, Result};

use crate::ops::{arg_str, to_value};

fn id(args: &Value) -> Result<i64> {
    args.get("id")
        .and_then(Value::as_i64)
        .ok_or_else(|| Error::InvalidInput("missing integer argument `id`".into()))
}

/// Run one `channels.*` operation.
pub async fn run(c: &Client, op: &str, args: Value) -> Result<Value> {
    let ch = c.channels();
    let done = |()| Value::Null;
    match op {
        "channels.list" => to_value(&ch.list().await?),
        "channels.kinds" => to_value(&ch.kinds().await?),
        "channels.live" => to_value(&ch.live().await?),
        "channels.secret_names" => to_value(&ch.secret_names().await?),
        "channels.secret_create" => ch
            .create_secret(
                arg_str(&args, "name")?,
                arg_str(&args, "value")?,
                arg_str(&args, "agent")?,
            )
            .await
            .map(done),
        "channels.secret_delete" => ch.delete_secret(arg_str(&args, "name")?).await.map(done),
        "channels.add" => {
            let config: Map<String, Value> = args
                .get("config")
                .and_then(Value::as_object)
                .cloned()
                .ok_or_else(|| Error::InvalidInput("missing object argument `config`".into()))?;
            let row = ch
                .add(arg_str(&args, "agent")?, arg_str(&args, "type")?, &config)
                .await?;
            Ok(json!({ "id": row }))
        }
        "channels.set_enabled" => {
            let enabled = args
                .get("enabled")
                .and_then(Value::as_bool)
                .ok_or_else(|| Error::InvalidInput("missing boolean argument `enabled`".into()))?;
            ch.set_enabled(id(&args)?, enabled).await.map(done)
        }
        "channels.remove" => ch
            .remove(arg_str(&args, "agent")?, arg_str(&args, "type")?)
            .await
            .map(done),
        _ => Err(Error::InvalidInput(format!("unknown operation `{op}`"))),
    }
}
