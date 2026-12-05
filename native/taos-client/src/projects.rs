// SPDX-License-Identifier: AGPL-3.0-or-later
//! Projects and tasks API operations.
//!
//! Typed wrappers over [`Client`] for the projects domain:
//! `projects.list`, `projects.get`, and all task operations:
//! `tasks.list`, `tasks.counts`, `tasks.get`, `tasks.context`,
//! `tasks.create`, `tasks.update`, `tasks.claim`, `tasks.release`,
//! `tasks.close`, `tasks.reopen`, `tasks.aggregate`,
//! `comments.list`, `comments.add`,
//! `relationships.list`, `relationships.add`,
//! `activity.list`, and the events stream.

use reqwest::Method;
use crate::client::{Client, Req};
use crate::error::Error;
use serde::Deserialize;

// Build a Req with a custom HTTP method.
fn make_req(method: Method, path: &str) -> Req {
    // Req::new is private; use the public constructor pattern instead.
    // We create via the internal mechanism by constructing Req parts manually.
    Req {
        method,
        path: path.into(),
        query: Vec::new(),
        json: None,
        accept: "application/json",
        redirect_ok: false,
        stream: false,
        sensitive: false,
    }
}

// Bind a serializable body into a Req.
fn bind_body<B: serde::Serialize>(req: Req, body: &B) -> Result<Req> {
    let mut r = req;
    r.json = Some(serde_json::to_value(body).map_err(|e| Error::InvalidInput(format!("request body: {e}")))?);
    Ok(r)
}

/// Result type alias for this module.
pub type Result<T> = std::result::Result<T, Error>;

/// Response from `GET /api/projects`.
pub type ProjectsListResponse = Vec<Project>;

/// Response from `GET /api/projects/{id}`.
pub type ProjectResponse = Project;

/// A project returned by the controller.
#[derive(Debug, Clone, Deserialize)]
pub struct Project {
    pub id: String,
    pub name: String,
    pub slug: String,
    pub description: String,
    pub status: String,
    pub lead_member_id: Option<String>,
    pub created_by: String,
    pub created_at: u64,
}

/// Response from `GET /api/projects/{pid}/tasks`.
pub type TasksListResponse = Vec<Task>;

/// Response from `GET /api/projects/{pid}/tasks/counts`.
pub type TasksCountsResponse = TasksCounts;

/// Response from `GET /api/projects/tasks/{tid}/context`.
pub type TaskContextResponse = TaskContext;

/// A task returned by the controller.
#[derive(Debug, Clone, Deserialize)]
pub struct Task {
    pub id: String,
    pub project_id: String,
    pub parent_task_id: Option<String>,
    pub title: String,
    pub body: String,
    pub status: String,
    pub priority: i32,
    pub labels: Vec<String>,
    pub assignee_id: Option<String>,
    pub claimed_by: Option<String>,
    pub claimed_at: Option<u64>,
    pub closed_at: Option<u64>,
    pub closed_by: Option<String>,
    pub close_reason: Option<String>,
    pub element_id: Option<String>,
    pub created_by: String,
    pub created_at: u64,
    pub updated_at: u64,
    pub strike_count: Option<i32>,
    pub latest_strike: Option<Strike>,
}

/// A strike event on a task.
#[derive(Debug, Clone, Deserialize)]
pub struct Strike {
    pub id: String,
    pub task_id: String,
    pub step: String,
    pub log_tail: String,
    pub actor: String,
    pub created_at: u64,
}

/// Summary counts for tasks in a project.
#[derive(Debug, Clone, Deserialize)]
pub struct TasksCounts {
    pub open: u64,
    pub claimed: u64,
    pub closed: u64,
    pub quarantined: u64,
    pub parked: u64,
}

/// Context (ancestry + blockers) for a task.
#[derive(Debug, Clone, Deserialize)]
pub struct TaskContext {
    pub project: TaskContextProject,
    pub ancestry: Vec<TaskContextAncestor>,
    pub blockers: Vec<TaskContextBlocker>,
    pub is_blocked: bool,
}

#[derive(Debug, Clone, Deserialize)]
pub struct TaskContextProject {
    pub id: String,
    pub name: Option<String>,
    pub description: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct TaskContextAncestor {
    pub id: String,
    pub title: String,
    pub status: String,
}

#[derive(Debug, Clone, Deserialize)]
pub struct TaskContextBlocker {
    pub id: String,
    pub title: String,
    pub status: String,
}

/// A comment on a task.
#[derive(Debug, Clone, Deserialize)]
pub struct Comment {
    pub id: String,
    pub task_id: String,
    pub author_id: String,
    pub body: String,
    pub replies_to_comment_id: Option<String>,
    pub created_at: u64,
}

/// A relationship between tasks.
#[derive(Debug, Clone, Deserialize)]
pub struct Relationship {
    pub id: String,
    pub project_id: String,
    pub from_task_id: String,
    pub to_task_id: String,
    pub kind: String,
    pub created_by: String,
    pub created_at: u64,
}

/// Event kind from the SSE stream.
#[derive(Debug, Clone, Deserialize, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum EventKind {
    TaskCreated,
    TaskUpdated,
    TaskClaimed,
    TaskClosed,
    TaskReopened,
    CommentAdded,
    RelationshipAdded,
    ChecklistItemCreated,
    ChecklistItemArchived,
    Heartbeat,
    Unknown,
}

/// An event from `GET /api/projects/{pid}/events`.
#[derive(Debug, Clone, Deserialize)]
pub struct Event {
    pub kind: EventKind,
    pub payload: serde_json::Value,
    pub ts: f64,
    pub id: Option<String>,
}

fn patch_req(path: &str) -> Req {
    make_req(Method::PATCH, path)
}

fn get_req(path: &str) -> Req {
    make_req(Method::GET, path)
}

fn post_req(path: &str) -> Req {
    make_req(Method::POST, path)
}

impl Client {
    /// `GET /api/projects` — list projects.
    pub async fn projects_list(&self, status: Option<&str>) -> Result<ProjectsListResponse> {
        let path = status.map_or("/api/projects".into(), |s| format!("/api/projects?status={s}"));
        self.json(get_req(&path)).await
    }

    /// `GET /api/projects/{id}` — get one project.
    pub async fn projects_get(&self, id: &str) -> Result<ProjectResponse> {
        self.json(get_req(&format!("/api/projects/{id}"))).await
    }

    /// `GET /api/projects/{pid}/tasks` — list tasks for a project.
    pub async fn tasks_list(&self, pid: &str, status: Option<&str>) -> Result<TasksListResponse> {
        let path = if let Some(s) = status {
            format!("/api/projects/{pid}/tasks?status={s}")
        } else {
            format!("/api/projects/{pid}/tasks")
        };
        self.json(get_req(&path)).await
    }

    /// `GET /api/projects/{pid}/tasks/counts` — task counts by status.
    pub async fn tasks_counts(&self, pid: &str) -> Result<TasksCountsResponse> {
        self.json(get_req(&format!("/api/projects/{pid}/tasks/counts"))).await
    }

    /// `GET /api/projects/tasks/{tid}/context` — task relational context.
    pub async fn tasks_context(&self, tid: &str) -> Result<TaskContextResponse> {
        self.json(get_req(&format!("/api/projects/tasks/{tid}/context"))).await
    }

    /// `POST /api/projects/{pid}/tasks` — create a task.
    pub async fn tasks_create(
        &self,
        pid: &str,
        input: TaskCreateInput,
    ) -> Result<Task> {
        let req = post_req(&format!("/api/projects/{pid}/tasks"));
        let req = bind_body(req, &input)?;
        self.json(req).await
    }

    /// `PATCH /api/projects/{pid}/tasks/{tid}` — update a task.
    pub async fn tasks_update(
        &self,
        pid: &str,
        tid: &str,
        patch: TaskUpdatePatch,
    ) -> Result<Task> {
        let req = patch_req(&format!("/api/projects/{pid}/tasks/{tid}"));
        let req = bind_body(req, &patch)?;
        self.json(req).await
    }

    /// `POST /api/projects/{pid}/tasks/{tid}/claim` — claim a task.
    pub async fn tasks_claim(
        &self,
        pid: &str,
        tid: &str,
        claimer_id: &str,
    ) -> Result<Task> {
        let req = post_req(&format!("/api/projects/{pid}/tasks/{tid}/claim"));
        let req = bind_body(req, &claimer_id)?;
        self.json(req).await
    }

    /// `POST /api/projects/{pid}/tasks/{tid}/release` — release a claimed task.
    pub async fn tasks_release(
        &self,
        pid: &str,
        tid: &str,
        releaser_id: &str,
    ) -> Result<Task> {
        let req = post_req(&format!("/api/projects/{pid}/tasks/{tid}/release"));
        let req = bind_body(req, &releaser_id)?;
        self.json(req).await
    }

    /// `POST /api/projects/{pid}/tasks/{tid}/close` — close a task.
    pub async fn tasks_close(
        &self,
        pid: &str,
        tid: &str,
        closed_by: &str,
        reason: Option<&str>,
    ) -> Result<Task> {
        let body = serde_json::json!({ "closed_by": closed_by, "reason": reason });
        let req = post_req(&format!("/api/projects/{pid}/tasks/{tid}/close"));
        let req = bind_body(req, &body)?;
        self.json(req).await
    }

    /// `POST /api/projects/{pid}/tasks/{tid}/reopen` — reopen a closed task.
    pub async fn tasks_reopen(
        &self,
        pid: &str,
        tid: &str,
        reopened_by: &str,
    ) -> Result<Task> {
        let req = post_req(&format!("/api/projects/{pid}/tasks/{tid}/reopen"));
        let req = bind_body(req, &reopened_by)?;
        self.json(req).await
    }

    /// `GET /api/projects/tasks/{tid}/comments` — list comments on a task.
    pub async fn tasks_list_comments(&self, tid: &str) -> Result<Vec<Comment>> {
        let resp: TaskCommentListResponse = self.json(get_req(&format!("/api/projects/tasks/{tid}/comments"))).await?;
        Ok(resp.items)
    }

    /// `POST /api/projects/{pid}/tasks/{tid}/comments` — add a comment.
    pub async fn tasks_add_comment(
        &self,
        pid: &str,
        tid: &str,
        input: TaskCommentInput,
    ) -> Result<Comment> {
        let req = post_req(&format!("/api/projects/{pid}/tasks/{tid}/comments"));
        let req = bind_body(req, &input)?;
        self.json(req).await
    }

    /// `GET /api/projects/{pid}/tasks/{tid}/relationships` — list relationships.
    pub async fn tasks_list_relationships(&self, pid: &str, tid: &str) -> Result<Vec<Relationship>> {
        let resp: TaskRelationshipListResponse = self.json(get_req(&format!("/api/projects/{pid}/tasks/{tid}/relationships"))).await?;
        Ok(resp.items)
    }

    /// `POST /api/projects/{pid}/tasks/{tid}/relationships` — add a relationship.
    pub async fn tasks_add_relationship(
        &self,
        pid: &str,
        tid: &str,
        input: TaskRelationshipInput,
    ) -> Result<Relationship> {
        let req = post_req(&format!("/api/projects/{pid}/tasks/{tid}/relationships"));
        let req = bind_body(req, &input)?;
        self.json(req).await
    }

    /// `GET /api/projects/{pid}/activity` — list activity feed.
    pub async fn activity_list(&self, pid: &str) -> Result<Vec<crate::dashboard::Activity>> {
        let resp: ActivityListResponse = self.json(get_req(&format!("/api/projects/{pid}/activity"))).await?;
        Ok(resp.items)
    }

    /// `GET /api/projects/{pid}/events` — SSE stream of project events.
    ///
    /// Connects to the event stream for the given project. The stream uses
    /// `text/event-stream` media type. Unknown event kinds are surfaced to the
    /// caller; the engine will refetch the card on an unknown kind.
    pub async fn events_stream(&self, pid: &str) -> Result<crate::events::SseStream> {
        let req = get_req(&format!("/api/projects/{pid}/events")).streaming("text/event-stream");
        let stream = self.sse(&format!("/api/projects/{pid}/events"), vec![], crate::events::SseOptions::default());
        Ok(stream)
    }
}

/// Input for `tasks.create`.
#[derive(Debug, Clone, serde::Serialize)]
pub struct TaskCreateInput {
    pub title: String,
    pub body: String,
    pub priority: i32,
    pub labels: Vec<String>,
    pub assignee_id: Option<String>,
    pub parent_task_id: Option<String>,
    pub element_id: Option<String>,
}

/// Patch fields for `tasks.update`.
#[derive(Debug, Clone, serde::Serialize)]
pub struct TaskUpdatePatch {
    pub title: Option<String>,
    pub body: Option<String>,
    pub priority: Option<i32>,
    pub labels: Option<Vec<String>>,
    pub status: Option<String>,
    pub assignee_id: Option<String>,
    pub parent_task_id: Option<String>,
    pub element_id: Option<String>,
}

/// Input for adding a comment.
#[derive(Debug, Clone, serde::Serialize)]
pub struct TaskCommentInput {
    pub body: String,
    pub author_id: String,
    pub replies_to_comment_id: Option<String>,
}

/// Input for adding a relationship.
#[derive(Debug, Clone, serde::Serialize)]
pub struct TaskRelationshipInput {
    pub to_task_id: String,
    pub kind: String,
}

/// Input for reopening a task.
#[derive(Debug, Clone, serde::Serialize)]
pub struct TaskReopenInput {
    pub reopened_by: String,
}

// ---------------------------------------------------------------------------
// Response wrappers (private, used only within this module)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Deserialize)]
struct TaskCommentListResponse {
    pub items: Vec<Comment>,
}

#[derive(Debug, Clone, Deserialize)]
struct TaskRelationshipListResponse {
    pub items: Vec<Relationship>,
}

#[derive(Debug, Clone, Deserialize)]
struct ActivityListResponse {
    pub items: Vec<crate::dashboard::Activity>,
}