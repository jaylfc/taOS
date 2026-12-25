# Activity reviews

<!-- Not numbered on purpose: the compiled docs/routes.md is at its size limit. Route module `tinyagentos/routes/activity_reviews.py` -->

`POST /api/activity/reviews` (a registered agent's own registry token) reports
the steps of a code review the agent asked for. The agent of the token is the
one that asks; the body has no field for another agent. A device token, a
service token or no token is refused.

Body, no extra fields:

```json
{"step": "asked"}
{"step": "model_asked", "model": "claude-sonnet-4-6"}
{"step": "model_answered", "model": "claude-sonnet-4-6"}
{"step": "done", "result": "pass"}
```

- `step` is one of `asked`, `model_asked`, `model_answered`, `done`.
- `model` is required for the two model steps and refused for the others. At
  most 120 characters: letters, digits and `._:/-`.
- `result` is required for `done` (`pass`, `block` or `none`) and refused for
  the others.

The route answers `204` and records the step for the Activity picture. It uses
the same request limit as the other agent routes.
