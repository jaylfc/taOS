// SPDX-License-Identifier: AGPL-3.0-or-later
//! Projects and their kanban cards.
//!
//! Source: `tinyagentos/routes/projects.py`, `tinyagentos/projects/task_store.py`
//! and the web client `desktop/src/lib/projects.ts`. Every method names its
//! route. Cards are typed; the smaller records (comments, checklist items,
//! relationships, activity rows) travel as JSON values because the app shows
//! them as they come and the controller declares no models for them.
//!
//! Actor ids: a session caller must name the actor in claim, release, close
//! and comment bodies (`claimer_id`, `releaser_id`, `closed_by`, `author_id`);
//! the controller binds them to the token for an agent.

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::client::{Client, Req};
use crate::error::{Error, Result};
use crate::util::{encode_segment, lenient_vec, null_default, string_enum, Timestamp};

string_enum! {
    /// Where a card is in its life. Unknown values are kept.
    pub enum TaskStatus {
        /// Waiting to be picked up.
        Open => "open",
        /// Held by someone.
        Claimed => "claimed",
        /// Done.
        Closed => "closed",
        /// Dropped.
        Cancelled => "cancelled",
        /// Pulled off the board after repeated failures.
        Quarantined => "quarantined",
        /// Set aside.
        Parked => "parked",
    }
}

/// The latest failed attempt on a card.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Strike {
    /// Strike id.
    #[serde(default)]
    pub id: String,
    /// What failed (`dispatch_failed`, ...).
    #[serde(default)]
    pub step: String,
    /// The tail of the log.
    #[serde(default)]
    pub log_tail: String,
    /// Who was holding it.
    #[serde(default)]
    pub actor: String,
    /// When, epoch seconds.
    #[serde(default)]
    pub created_at: Option<f64>,
}

/// A card. Unknown fields and unknown statuses are tolerated.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Task {
    /// `tsk-` plus six characters.
    #[serde(default)]
    pub id: String,
    /// Owning project.
    #[serde(default)]
    pub project_id: String,
    /// Parent card.
    #[serde(default)]
    pub parent_task_id: Option<String>,
    /// Title.
    #[serde(default)]
    pub title: String,
    /// Markdown body.
    #[serde(default, deserialize_with = "null_default")]
    pub body: String,
    /// Status.
    #[serde(default)]
    pub status: TaskStatus,
    /// Priority (higher is more urgent).
    #[serde(default, deserialize_with = "null_default")]
    pub priority: i64,
    /// Labels.
    #[serde(default, deserialize_with = "null_default")]
    pub labels: Vec<String>,
    /// Assigned to.
    #[serde(default)]
    pub assignee_id: Option<String>,
    /// Held by.
    #[serde(default)]
    pub claimed_by: Option<String>,
    /// When claimed.
    #[serde(default)]
    pub claimed_at: Option<Timestamp>,
    /// When closed.
    #[serde(default)]
    pub closed_at: Option<Timestamp>,
    /// Closed by.
    #[serde(default)]
    pub closed_by: Option<String>,
    /// Canvas element the card is tagged to.
    #[serde(default)]
    pub element_id: Option<String>,
    /// Author.
    #[serde(default, deserialize_with = "null_default")]
    pub created_by: String,
    /// Creation time.
    #[serde(default)]
    pub created_at: Option<Timestamp>,
    /// Last change.
    #[serde(default)]
    pub updated_at: Option<Timestamp>,
    /// Failed attempts so far.
    #[serde(default, deserialize_with = "null_default")]
    pub strike_count: i64,
    /// The most recent one.
    #[serde(default)]
    pub latest_strike: Option<Strike>,
}

/// A project row, as the controller sends it (counts and lead included).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Project {
    /// `prj-...`.
    #[serde(default)]
    pub id: String,
    /// Name.
    #[serde(default)]
    pub name: String,
    /// Slug.
    #[serde(default)]
    pub slug: String,
    /// Description.
    #[serde(default, deserialize_with = "null_default")]
    pub description: String,
    /// `active`, `archived`, `deleted`.
    #[serde(default)]
    pub status: String,
    /// Lead member id.
    #[serde(default)]
    pub lead_member_id: Option<String>,
}

#[derive(Deserialize)]
#[serde(bound(deserialize = "T: Deserialize<'de>"))]
struct Items<T> {
    #[serde(default, deserialize_with = "lenient_vec")]
    items: Vec<T>,
}

/// Projects calls. Obtain with [`Client::projects`].
#[derive(Debug, Clone)]
pub struct Projects {
    client: Client,
}

impl Client {
    /// Projects and kanban cards.
    pub fn projects(&self) -> Projects {
        Projects {
            client: self.clone(),
        }
    }
}

fn seg(s: &str) -> String {
    encode_segment(s)
}

impl Projects {
    /// `GET /api/projects?status=` (default `active`).
    pub async fn list(&self, status: Option<&str>) -> Result<Vec<Project>> {
        let r: Items<Project> = self
            .client
            .json(Req::get("/api/projects").opt_query("status", status))
            .await?;
        Ok(r.items)
    }

    /// `GET /api/projects/{id}`.
    pub async fn get(&self, id: &str) -> Result<Project> {
        self.client
            .json(Req::get(format!("/api/projects/{}", seg(id))))
            .await
    }

    /// `GET /api/projects/{pid}/tasks?status=`: every row, no paging yet.
    pub async fn tasks(&self, project_id: &str, status: Option<&str>) -> Result<Vec<Task>> {
        let r: Items<Task> = self
            .client
            .json(
                Req::get(format!("/api/projects/{}/tasks", seg(project_id)))
                    .opt_query("status", status),
            )
            .await?;
        Ok(r.items)
    }

    /// `GET /api/projects/{pid}/tasks/{tid}`.
    pub async fn task(&self, project_id: &str, task_id: &str) -> Result<Task> {
        self.client
            .json(Req::get(format!(
                "/api/projects/{}/tasks/{}",
                seg(project_id),
                seg(task_id)
            )))
            .await
    }

    /// Run a named operation (`tasks.list`, `tasks.claim`, ...). This is what
    /// the C ABI's `taos_call` dispatches to. Arguments and results are JSON.
    pub async fn run(&self, op: &str, args: Value) -> Result<Value> {
        let s = |k: &str| args.get(k).and_then(Value::as_str);
        let need = |k: &str| {
            s(k).ok_or_else(|| Error::InvalidInput(format!("missing string argument `{k}`")))
        };
        let c = &self.client;
        let task_path = |tail: &str| -> Result<String> {
            Ok(format!(
                "/api/projects/{}/tasks/{}{}",
                seg(need("project_id")?),
                seg(need("task_id")?),
                tail
            ))
        };
        let val = |v: &dyn erased::Ser| v.to_value();
        match op {
            // GET /api/projects?status=
            "projects.list" => val(&self.list(s("status")).await?),
            // GET /api/projects/{id}
            "projects.get" => val(&self.get(need("id")?).await?),
            // GET /api/projects/{pid}/tasks?status=
            "tasks.list" => val(&self.tasks(need("project_id")?, s("status")).await?),
            // GET /api/projects/{pid}/tasks/ready?limit=
            "tasks.ready" => {
                let r: Items<Task> = c
                    .json(
                        Req::get(format!("/api/projects/{}/tasks/ready", seg(need("project_id")?)))
                            .opt_query("limit", args.get("limit").and_then(Value::as_u64)),
                    )
                    .await?;
                val(&r.items)
            }
            // GET /api/projects/{pid}/tasks/{tid}
            "tasks.get" => val(&self.task(need("project_id")?, need("task_id")?).await?),
            // GET /api/projects/tasks/{tid}/context
            "tasks.context" => {
                c.json::<Value>(Req::get(format!(
                    "/api/projects/tasks/{}/context",
                    seg(need("task_id")?)
                )))
                .await
            }
            // GET /api/projects/tasks/aggregate?status=: [{project_id, name, slug, tasks}]
            "tasks.aggregate" => {
                let r: Items<Value> = c
                    .json(Req::get("/api/projects/tasks/aggregate").opt_query("status", s("status")))
                    .await?;
                Ok(Value::Array(r.items))
            }
            // POST /api/projects/{pid}/tasks
            "tasks.create" => {
                let mut body = json!({
                    "title": need("title")?,
                    "body": s("body").unwrap_or(""),
                    "priority": args.get("priority").and_then(Value::as_i64).unwrap_or(0),
                    "labels": args.get("labels").cloned().unwrap_or_else(|| json!([])),
                });
                for k in ["assignee_id", "parent_task_id", "element_id"] {
                    if let Some(v) = s(k) {
                        body[k] = json!(v);
                    }
                }
                val(&c
                    .json::<Task>(
                        Req::post(format!("/api/projects/{}/tasks", seg(need("project_id")?)))
                            .json_body(&body)?,
                    )
                    .await?)
            }
            // PATCH /api/projects/{pid}/tasks/{tid}: `patch` is the body (title, body,
            // priority, labels, status, assignee_id, ...)
            "tasks.update" => {
                let patch = args
                    .get("patch")
                    .filter(|p| p.is_object())
                    .ok_or_else(|| Error::InvalidInput("missing object argument `patch`".into()))?;
                let mut req = Req::get(task_path("")?);
                req.method = reqwest::Method::PATCH;
                val(&c.json::<Task>(req.json_body(patch)?).await?)
            }
            // POST .../claim {claimer_id}
            "tasks.claim" => {
                let b = json!({"claimer_id": need("claimer_id")?});
                val(&c.json::<Task>(Req::post(task_path("/claim")?).json_body(&b)?).await?)
            }
            // POST .../release {releaser_id, strike?}
            "tasks.release" => {
                let mut b = json!({"releaser_id": need("releaser_id")?});
                if let Some(x) = args.get("strike").and_then(Value::as_bool) {
                    b["strike"] = json!(x);
                }
                val(&c.json::<Task>(Req::post(task_path("/release")?).json_body(&b)?).await?)
            }
            // POST .../close {closed_by, reason?}
            "tasks.close" => {
                let mut b = json!({"closed_by": need("closed_by")?});
                if let Some(r) = s("reason") {
                    b["reason"] = json!(r);
                }
                val(&c.json::<Task>(Req::post(task_path("/close")?).json_body(&b)?).await?)
            }
            // POST .../reopen {reopened_by?}
            "tasks.reopen" => {
                let mut b = json!({});
                if let Some(r) = s("reopened_by") {
                    b["reopened_by"] = json!(r);
                }
                val(&c.json::<Task>(Req::post(task_path("/reopen")?).json_body(&b)?).await?)
            }
            // POST .../unquarantine (project lead only)
            "tasks.unquarantine" => {
                val(&c.json::<Task>(Req::post(task_path("/unquarantine")?)).await?)
            }
            // GET .../comments
            "comments.list" => items(c, Req::get(task_path("/comments")?)).await,
            // POST .../comments {body, author_id, replies_to_comment_id?}
            "comments.add" => {
                let mut b = json!({"body": need("body")?, "author_id": need("author_id")?});
                if let Some(r) = s("replies_to_comment_id") {
                    b["replies_to_comment_id"] = json!(r);
                }
                c.json::<Value>(Req::post(task_path("/comments")?).json_body(&b)?)
                    .await
            }
            // GET .../checklist-items?include_archived=
            "checklist.list" => {
                let inc = args.get("include_archived").and_then(Value::as_bool);
                items(c, Req::get(task_path("/checklist-items")?).opt_query("include_archived", inc))
                    .await
            }
            // POST .../checklist-items {text}
            "checklist.add" => {
                let b = json!({"text": need("text")?});
                c.json::<Value>(Req::post(task_path("/checklist-items")?).json_body(&b)?)
                    .await
            }
            // GET .../relationships?direction=from|to (session only on the controller)
            "relationships.list" => {
                items(c, Req::get(task_path("/relationships")?).opt_query("direction", s("direction")))
                    .await
            }
            // POST .../relationships {to_task_id, kind} (session only on the controller)
            "relationships.add" => {
                let b = json!({"to_task_id": need("to_task_id")?, "kind": need("kind")?});
                c.json::<Value>(Req::post(task_path("/relationships")?).json_body(&b)?)
                    .await
            }
            // GET /api/projects/{pid}/activity?limit=
            "activity.list" => {
                let limit = args.get("limit").and_then(Value::as_u64);
                items(
                    c,
                    Req::get(format!("/api/projects/{}/activity", seg(need("project_id")?)))
                        .opt_query("limit", limit),
                )
                .await
            }
            other => Err(Error::InvalidInput(format!("unknown operation `{other}`"))),
        }
    }
}

async fn items(c: &Client, req: Req) -> Result<Value> {
    let r: Items<Value> = c.json(req).await?;
    Ok(Value::Array(r.items))
}

mod erased {
    use crate::error::{Error, Result};
    use serde_json::Value;
    pub trait Ser {
        fn to_value(&self) -> Result<Value>;
    }
    impl<T: serde::Serialize> Ser for T {
        fn to_value(&self) -> Result<Value> {
            serde_json::to_value(self).map_err(|e| Error::InvalidInput(e.to_string()))
        }
    }
}
