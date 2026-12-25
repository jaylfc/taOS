# Activity reviews

<!-- Not numbered on purpose: the compiled docs/routes.md is at its size limit. Route module `tinyagentos/routes/activity_reviews.py` -->

`POST /api/activity/reviews` (a registered agent's own registry token) reports
the steps of a code review the agent asked for. The agent of the token is the
one that asks; the body has no field for another agent. A device token, a
service token or no token is refused.

Body:

```json
{"step": "asked", "review": "r1"}
{"step": "model_asked", "model": "claude-sonnet-4-6", "review": "r1"}
{"step": "model_answered", "model": "claude-sonnet-4-6", "review": "r1"}
{"step": "done", "result": "pass", "review": "r1"}
```

- `step` is one of `asked`, `model_asked`, `model_answered`, `done`.
- `model` is required for the two model steps and refused for the others. At
  most 120 characters: letters, digits and `._:/-`.
- `result` is required for `done` (`pass`, `block` or `none`) and refused for
  the others.
- `review` is optional. When provided, it must be 1-64 characters: letters,
  digits and `._-`. It is allowed on all four steps (`asked`,
  `model_asked`, `model_answered`, `done`). Validated with `fullmatch`
  against `[A-Za-z0-9._-]`; an empty string, one longer than 64 characters,
  or containing a space or newline gives a 422 validation error. If not
  provided, behaviour is unchanged (`about` is empty). The `review` field is
  passed on as `about=body.review or ""` in all four `feed.record(...)` calls.
- A "done" line whose `about` is not empty and is not the `about` of the newest
  `asked` line gives no Result and is not used for "Last" either. A model line
  with another, not empty, `about` gives no Model. A line with an empty `about`
  is treated exactly as today, so a reporter that sends no id keeps working.
- The id is never sent to a device: no new key in `nodes` or `pulses`.

The route answers `204` and records the step for the Activity picture. It uses
the same request limit as the other agent routes.
