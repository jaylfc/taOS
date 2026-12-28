// SPDX-License-Identifier: AGPL-3.0-or-later
//! The `routines.*` operations. No error here formats what the caller sent.

use serde_json::{json, Value};
use taos_client::routines::{NewRoutine, RoutinePatch};
use taos_client::{Client, Error, Result};

use crate::ops::{arg_str, to_value};

fn id(args: &Value) -> Result<i64> {
    args.get("id")
        .and_then(Value::as_i64)
        .ok_or_else(|| Error::InvalidInput("missing integer argument `id`".into()))
}

/// Run one `routines.*` operation.
pub async fn run(c: &Client, op: &str, args: Value) -> Result<Value> {
    let r = c.routines();
    let done = |()| Value::Null;
    match op {
        "routines.list" => to_value(&r.list().await?),
        "routines.presets" => to_value(&r.presets().await?),
        "routines.create" => {
            let new: NewRoutine = serde_json::from_value(args).map_err(|_| {
                Error::InvalidInput("`name`, `schedule` and `command` are text".into())
            })?;
            Ok(json!({ "id": r.create(&new).await? }))
        }
        "routines.update" => {
            let patch: RoutinePatch =
                serde_json::from_value(args.get("patch").cloned().unwrap_or(Value::Null))
                    .map_err(|_| {
                        Error::InvalidInput("`patch` has an unknown or wrong field".into())
                    })?;
            r.update(id(&args)?, &patch).await.map(done)
        }
        "routines.delete" => r.remove(id(&args)?).await.map(done),
        "routines.apply_preset" => {
            let n = r
                .apply_preset(id(&args)?, arg_str(&args, "agent_name")?)
                .await?;
            Ok(json!({ "tasks_created": n }))
        }
        _ => Err(Error::InvalidInput(format!("unknown operation `{op}`"))),
    }
}
