// SPDX-License-Identifier: AGPL-3.0-or-later
//! The `calendar.*` operations of `taos_call` (see `taos_client.h`).

use serde_json::Value;
use taos_client::{Client, Error, Result};

use crate::ops::{arg_str, opt_str, to_value};

fn body(args: &Value) -> Result<&Value> {
    args.get("body")
        .filter(|v| v.is_object())
        .ok_or_else(|| Error::InvalidInput("missing object argument `body`".into()))
}

pub(crate) async fn run(c: &Client, op: &str, args: Value) -> Result<Value> {
    let cal = c.calendar();
    match op {
        "calendar.calendars" => to_value(&cal.calendars().await?),
        "calendar.create_calendar" => to_value(&cal.create_calendar(body(&args)?).await?),
        "calendar.events" => to_value(
            &cal.events(arg_str(&args, "start")?, arg_str(&args, "end")?)
                .await?,
        ),
        "calendar.event" => to_value(&cal.event(arg_str(&args, "id")?).await?),
        "calendar.create_event" => to_value(&cal.create_event(body(&args)?).await?),
        "calendar.update_event" => to_value(
            &cal.update_event(arg_str(&args, "id")?, body(&args)?)
                .await?,
        ),
        "calendar.move_event" => {
            to_value(&cal.move_event(arg_str(&args, "id")?, body(&args)?).await?)
        }
        "calendar.delete_event" => to_value(
            &cal.delete_event(
                arg_str(&args, "id")?,
                opt_str(&args, "occurrence").as_deref(),
                args.get("version").and_then(Value::as_u64),
            )
            .await?,
        ),
        "calendar.restore_event" => to_value(
            &cal.restore_event(
                arg_str(&args, "id")?,
                opt_str(&args, "occurrence").as_deref(),
            )
            .await?,
        ),
        other => Err(Error::InvalidInput(format!("unknown operation `{other}`"))),
    }
}
