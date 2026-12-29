// SPDX-License-Identifier: AGPL-3.0-or-later
//! The calendar: calendars and events, including repeating ones.
//!
//! Sources: `tinyagentos/routes/calendar.py`, `routes/calendar_events.py`,
//! `calendar_models.py`, `calendar_schema.py`. Only the signed-in person's own
//! rows are ever answered; an agent is refused with 403.
//!
//! A repeating event is one record (the series). A range answer gives one row
//! per occurrence: the series' id with its own `start`, `end` and
//! `recurrence_id`. An occurrence that was changed is a row of its own with the
//! series in `parent_id`. Writes take the `version` last read and answer 409
//! when it is not the stored one.

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::client::{Client, Req};
use crate::error::Result;
use crate::util::{encode_segment, lenient_vec};

/// A calendar (`GET /api/calendar/calendars`).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Calendar {
    /// Id.
    pub id: String,
    /// Name.
    #[serde(default)]
    pub name: String,
    /// `#rrggbb` or `#rgb`, as its owner chose it.
    #[serde(default)]
    pub color: String,
    /// Free text.
    #[serde(default)]
    pub description: String,
    /// New events go here unless another is picked.
    #[serde(default)]
    pub is_default: bool,
    /// Raised by every change.
    #[serde(default)]
    pub version: u64,
    /// Raised by every change to it or its events.
    #[serde(default)]
    pub change_seq: u64,
}

/// A person on an event.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Attendee {
    /// Display name.
    #[serde(default)]
    pub name: String,
    /// Address.
    #[serde(default)]
    pub email: String,
    /// `pending`, `accepted`, `declined` or `tentative`.
    #[serde(default)]
    pub status: String,
}

/// An event, or one occurrence of a repeating one.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Event {
    /// Id. Unchanged occurrences of a series share the series' id.
    pub id: String,
    /// Its calendar.
    #[serde(default)]
    pub calendar_id: String,
    /// Title.
    #[serde(default)]
    pub title: String,
    /// ISO 8601 in the event's zone, or a date when `all_day`.
    #[serde(default)]
    pub start: String,
    /// As `start`; the end date of an all-day event is the day after it.
    #[serde(default)]
    pub end: String,
    /// Dates, not instants.
    #[serde(default)]
    pub all_day: bool,
    /// The IANA zone it was made in ('' when `all_day`).
    #[serde(default)]
    pub tzid: String,
    /// Place.
    #[serde(default)]
    pub location: String,
    /// Notes.
    #[serde(default)]
    pub notes: String,
    /// People.
    #[serde(default, deserialize_with = "lenient_vec")]
    pub attendees: Vec<Attendee>,
    /// Repeat rule of a series, '' otherwise.
    #[serde(default)]
    pub rrule: String,
    /// Names an occurrence.
    #[serde(default)]
    pub recurrence_id: String,
    /// The series of a changed occurrence.
    #[serde(default)]
    pub parent_id: String,
    /// Raised by every change.
    #[serde(default)]
    pub version: u64,
    /// Soft deleted.
    #[serde(default)]
    pub deleted: bool,
}

/// Calendar calls. Obtain with [`Client::calendar`].
#[derive(Debug, Clone)]
pub struct CalendarApi {
    client: Client,
}

impl Client {
    /// Calendar calls.
    pub fn calendar(&self) -> CalendarApi {
        CalendarApi {
            client: self.clone(),
        }
    }
}

/// `{"status": ..., "event": {...}}` of a delete or restore.
#[derive(Deserialize)]
struct Wrapped {
    event: Event,
}

fn event_path(id: &str, action: &str) -> String {
    format!("/api/calendar/events/{}{action}", encode_segment(id))
}

impl CalendarApi {
    /// `GET /api/calendar/calendars`.
    pub async fn calendars(&self) -> Result<Vec<Calendar>> {
        self.client.json(Req::get("/api/calendar/calendars")).await
    }

    /// `POST /api/calendar/calendars`.
    pub async fn create_calendar(&self, body: &Value) -> Result<Calendar> {
        self.client
            .json(Req::post("/api/calendar/calendars").json_body(body)?)
            .await
    }

    /// `GET /api/calendar/events?start=&end=`: a half-open range, both ISO with
    /// an offset. Repeating events come as their occurrences.
    pub async fn events(&self, start: &str, end: &str) -> Result<Vec<Event>> {
        self.client
            .json(
                Req::get("/api/calendar/events")
                    .query("start", start)
                    .query("end", end),
            )
            .await
    }

    /// `GET /api/calendar/events/{id}`: the record (a series, not an occurrence).
    pub async fn event(&self, id: &str) -> Result<Event> {
        self.client.json(Req::get(event_path(id, ""))).await
    }

    /// `POST /api/calendar/events`.
    pub async fn create_event(&self, body: &Value) -> Result<Event> {
        self.client
            .json(Req::post("/api/calendar/events").json_body(body)?)
            .await
    }

    /// `PATCH /api/calendar/events/{id}`.
    pub async fn update_event(&self, id: &str, body: &Value) -> Result<Event> {
        self.client
            .json(Req::patch(event_path(id, "")).json_body(body)?)
            .await
    }

    /// `POST /api/calendar/events/{id}/move`: `start` and `end`, or `shift_days`.
    pub async fn move_event(&self, id: &str, body: &Value) -> Result<Event> {
        self.client
            .json(Req::post(event_path(id, "/move")).json_body(body)?)
            .await
    }

    /// `DELETE /api/calendar/events/{id}`; answers the event (the series when
    /// one occurrence was left out).
    pub async fn delete_event(
        &self,
        id: &str,
        occurrence: Option<&str>,
        version: Option<u64>,
    ) -> Result<Event> {
        let req = Req::delete(event_path(id, ""))
            .opt_query("occurrence", occurrence)
            .opt_query("version", version);
        Ok(self.client.json::<Wrapped>(req).await?.event)
    }

    /// `POST /api/calendar/events/{id}/restore`: undo a delete.
    pub async fn restore_event(&self, id: &str, occurrence: Option<&str>) -> Result<Event> {
        let req = Req::post(event_path(id, "/restore")).opt_query("occurrence", occurrence);
        Ok(self.client.json::<Wrapped>(req).await?.event)
    }
}
