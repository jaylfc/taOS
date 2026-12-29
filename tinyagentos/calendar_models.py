"""Request bodies of the calendar API. Unknown fields are refused, never dropped.

No body names an account: the account is always the signed-in one.
"""
from __future__ import annotations

from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Color = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")]
Description = Annotated[str, Field(max_length=2000)]
Location = Annotated[str, Field(max_length=500)]
Notes = Annotated[str, Field(max_length=20000)]
When = Annotated[str, Field(max_length=40)]
Zone = Annotated[str, Field(max_length=64)]
CalendarId = Annotated[str, Field(max_length=64)]
Version = Annotated[int, Field(ge=1)]
Rule = Annotated[str, Field(max_length=500)]
Exdates = Annotated[list[When], Field(max_length=1000)]
IcalUid = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
MAX_ATTENDEES = 200


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Attendee(_Body):
    name: Annotated[str, Field(max_length=200)]
    email: Annotated[str, Field(max_length=320)]
    status: Literal["pending", "accepted", "declined", "tentative"] = "pending"


Attendees = Annotated[list[Attendee], Field(max_length=MAX_ATTENDEES)]


class CalendarCreate(_Body):
    name: Name
    color: Color = "#3b82f6"
    description: Description = ""
    is_default: bool = False


class CalendarPatch(_Body):
    name: Optional[Name] = None
    color: Optional[Color] = None
    description: Optional[Description] = None
    is_default: Optional[bool] = None
    version: Optional[Version] = None


class EventCreate(_Body):
    title: Title
    start: When
    end: When
    tzid: Optional[Zone] = None
    all_day: bool = False
    calendar_id: CalendarId
    location: Location = ""
    notes: Notes = ""
    attendees: Attendees = Field(default_factory=list)
    rrule: Rule = ""
    exdates: Exdates = Field(default_factory=list)
    ical_uid: Optional[IcalUid] = None


class EventPatch(_Body):
    title: Optional[Title] = None
    start: Optional[When] = None
    end: Optional[When] = None
    tzid: Optional[Zone] = None
    all_day: Optional[bool] = None
    calendar_id: Optional[CalendarId] = None
    location: Optional[Location] = None
    notes: Optional[Notes] = None
    attendees: Optional[Attendees] = None
    rrule: Optional[Rule] = None
    exdates: Optional[Exdates] = None
    occurrence: Optional[When] = None
    version: Optional[Version] = None


class EventMove(_Body):
    start: Optional[When] = None
    end: Optional[When] = None
    shift_days: Optional[Annotated[int, Field(ge=-36500, le=36500)]] = None
    occurrence: Optional[When] = None
    version: Optional[Version] = None
