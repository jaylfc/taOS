// SPDX-License-Identifier: AGPL-3.0-or-later
//! The `memory.*` operations.

use serde_json::{json, Map, Value};
use taos_client::memory::IndexRequest;
use taos_client::{Client, Error, Result};

use crate::ops::{arg_str, opt_str, to_value};

fn arg_map<'a>(args: &'a Value, key: &str) -> Result<&'a Map<String, Value>> {
    args.get(key)
        .and_then(Value::as_object)
        .ok_or_else(|| Error::InvalidInput(format!("missing object argument `{key}`")))
}

/// Run one `memory.*` operation.
pub async fn run(c: &Client, op: &str, args: Value) -> Result<Value> {
    let m = c.memory();
    match op {
        "memory.capabilities" => to_value(&m.capabilities().await?),
        "memory.stats" => to_value(&m.stats().await?),
        "memory.catalog_stats" => to_value(&m.catalog_stats().await?),
        "memory.sessions_on" => to_value(&m.sessions_on(arg_str(&args, "date")?).await?),
        "memory.search" => to_value(&m.search(arg_str(&args, "query")?).await?),
        "memory.session" => {
            let id = args
                .get("id")
                .and_then(Value::as_i64)
                .ok_or_else(|| Error::InvalidInput("missing integer argument `id`".into()))?;
            to_value(&m.session(id).await?)
        }
        "memory.index" => {
            let what = IndexRequest {
                date: opt_str(&args, "date"),
                start_date: opt_str(&args, "start_date"),
                end_date: opt_str(&args, "end_date"),
            };
            to_value(&m.index(&what).await?)
        }
        "memory.rebuild" => to_value(&m.rebuild().await?),
        "memory.settings" => to_value(&m.settings().await?),
        "memory.settings_schema" => to_value(&m.settings_schema().await?),
        "memory.set_settings" => to_value(&m.set_settings(arg_map(&args, "changes")?).await?),
        "memory.model" => to_value(&m.model().await?),
        "memory.set_model" => {
            let clear = args.get("clear") == Some(&json!(true));
            let model = if clear {
                None
            } else {
                Some(arg_str(&args, "model")?)
            };
            m.set_model(model).await.map(|()| Value::Null)
        }
        "memory.endpoint" => to_value(&m.endpoint().await?),
        "memory.set_endpoint" => to_value(&m.set_endpoint(arg_str(&args, "url")?).await?),
        "memory.agent_config" => to_value(&m.agent_config(arg_str(&args, "name")?).await?),
        "memory.set_agent_config" => to_value(
            &m.set_agent_config(arg_str(&args, "name")?, arg_map(&args, "config")?)
                .await?,
        ),
        _ => Err(Error::InvalidInput(format!("unknown operation `{op}`"))),
    }
}
