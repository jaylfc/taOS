# Activity reviews

<!-- Not numbered on purpose: the compiled docs/routes.md is at its size limit. Route module `tinyagentos/routes/activity_reviews.py` -->

`POST /api/activity/reviews` (a registered agent's own registry token) reports
the steps of a code review the agent asked for. The agent of the token is the
one that asks; the body has no field for another agent. A device token, a
service token or no token is refused.

Body, no extra fields:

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
- `review` is optional and allowed on all four steps: an id the reporter chooses
  for one review, 1 to 64 characters: letters, digits and `._-`. Send the same id
  with every step of a review. A step whose id is not the one of the agent's
  newest `asked` step belongs to an older review: it changes neither "Last", nor
  the result, nor the model that is shown. Steps without an id always count for
  the newest review. An `asked` step that is sent again with an id that was used
  before does not start a new review. The id is never sent to a device.

An answer of a model that taOS measured itself and that is reported here as well
counts once: for each agent the larger of the two numbers is taken.

The route answers `204` and records the step for the Activity picture. It uses
the same request limit as the other agent routes.
