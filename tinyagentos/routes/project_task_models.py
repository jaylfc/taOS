"""Request bodies of the project task routes (``routes/projects.py``)."""
from __future__ import annotations

import logging

from pydantic import BaseModel, ConfigDict, Field, model_validator

from tinyagentos.projects.task_store import TaskStatus

logger = logging.getLogger(__name__)


class _TaskRequestModelMixin:
    """Shared base for task request models (tsk-kqzpjt).

    Observation phase: unknown request-body keys are silently accepted
    (extra="allow") but logged as a single warning so bad clients can be
    detected before a future flip to extra="forbid". No behaviour change for
    any caller; every currently-working request keeps working.
    """

    model_config = ConfigDict(extra="allow")

    @model_validator(mode="after")
    def _log_unknown_keys(self):
        extra = self.model_extra
        if extra:
            # Bound the logged key list: this validator runs before the
            # handler's auth, so key names are attacker-chosen input. Cap
            # count and per-key length to keep a junk body from amplifying
            # into the logs.
            keys = sorted(extra.keys())
            shown = [k[:50] for k in keys[:10]]
            if len(keys) > 10:
                shown.append(f"...and {len(keys) - 10} more")
            logger.warning(
                "%s received unknown keys %s; valid fields are %s",
                type(self).__name__,
                shown,
                sorted(type(self).model_fields.keys()),
            )
        return self


class CreateTaskIn(_TaskRequestModelMixin, BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    body: str = ""
    priority: int = 0
    labels: list[str] = Field(default_factory=list)
    assignee_id: str | None = None
    parent_task_id: str | None = None
    element_id: str | None = None

    @model_validator(mode="after")
    def _assert_body_for_claimable(self) -> CreateTaskIn:
        labels = self.labels
        has_claimable = any(label.strip().lower() == "claimable" for label in labels)
        if has_claimable and not self.body.strip():
            raise ValueError(
                "Claimable cards must have a non-empty body"
            )
        return self


# Task columns the PATCH route can write as NULL, i.e. the fields for which an
# explicit ``null`` is a real edit ("unassign me", "orphan this card") rather
# than a typo.  Every other field must carry a value.
_NULLABLE_TASK_FIELDS = frozenset({"assignee_id", "parent_task_id", "element_id"})


class UpdateTaskIn(_TaskRequestModelMixin, BaseModel):
    # extra="forbid", as on CreateTaskIn: a key this route cannot write -- a
    # misspelling, or a read-only column such as id/created_by/claimed_by -- is
    # refused 422 instead of being answered 200 with the task it did not change
    # (tsk-5xq2mw).  A dropped write that reports success passes every caller
    # check short of a re-read.
    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    body: str | None = None
    priority: int | None = None
    labels: list[str] | None = None
    status: TaskStatus | None = None
    # Omitted -> unchanged; null -> cleared (the board's "Unassigned" and
    # "Orphans" lanes send exactly that).
    assignee_id: str | None = None
    parent_task_id: str | None = None
    # Omit to leave the element tag unchanged; send null (or the legacy "none"
    # string) to clear it to project-level; send a real element id to move the
    # task.
    element_id: str | None = None

    @model_validator(mode="after")
    def _reject_null_on_non_nullable_fields(self) -> UpdateTaskIn:
        """A null for a column that cannot hold one is a caller mistake.

        Treating it as "field omitted" would answer 200 with the unchanged
        task -- the same silent drop this route is being fixed for -- so it is
        a 422 naming the offending fields.
        """
        nulled = sorted(
            f
            for f in self.model_fields_set
            if f not in _NULLABLE_TASK_FIELDS and getattr(self, f) is None
        )
        if nulled:
            raise ValueError(
                f"{', '.join(nulled)}: null is not a valid value; "
                "omit the field to leave it unchanged"
            )
        return self


class ClaimIn(_TaskRequestModelMixin, BaseModel):
    claimer_id: str


class ReleaseIn(_TaskRequestModelMixin, BaseModel):
    releaser_id: str
    strike: bool = True


class StatusLineIn(_TaskRequestModelMixin, BaseModel):
    note: str


class SendBackIn(_TaskRequestModelMixin, BaseModel):
    comment: str = ""


class CloseIn(_TaskRequestModelMixin, BaseModel):
    closed_by: str
    reason: str | None = None


class ReopenIn(_TaskRequestModelMixin, BaseModel):
    reopened_by: str | None = None


class AddRelIn(_TaskRequestModelMixin, BaseModel):
    to_task_id: str
    kind: str
