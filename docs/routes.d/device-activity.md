# Activity for devices

<!-- Not numbered on purpose: the compiled docs/routes.md is at its size limit. Route module `tinyagentos/routes/device_activity.py` -->

`GET /api/device/v1/activity` (scope `agents:read`, asked again with every
answer) is for pictures that show taOS alive. It says who turned to whom, when
and in which thread, never what was written:

```json
{"boot": "5f0c9a1e", "seq": 42, "time": 1798050000.1,
 "nodes": [{"id": "a2a", "kind": "a2a", "name": "A2A",
            "facts": [{"label": "Last", "value": "ann to ben"}], "last": 1798049999.5}],
 "shown": ["agent:ann", "agent:ben"],
 "pulses": [{"seq": 42, "at": 1798049999.5, "kind": "message",
             "from": "agent:ann", "via": "a2a", "to": "agent:ben", "about": "build"}]}
```

- The first request has no parameters: an empty `after=` is refused with 422.
  Later requests send back `boot` and `seq`, as `after`. Without them, or when
  `boot` is another one (taOS was started again), there are no pulses: what happened before is no news. One
  answer has the 10 newest.
- `seq` is the highest number among the pulses this device may see, not a count
  of everything that happens. It is never lower than the `after` sent with the
  same `boot`, so nothing comes twice, and 0 while there was nothing to see.
- Every device gets the same pulses. `at` and `time` let them show a pulse at
  the same moment: a fixed time after `at`.
- `nodes` are the services, each with its name. `nodes[].kind` is `a2a`,
  `memory`, `reviewer` or `model`; `pulses[].kind` is `message`, `request`,
  `answer`, `save` or `exchange`.
- `reviewer` appears after Memory when this device sees at least one Reviewer
  line from the last hour, or while the owner has any stored review use for an
  agent it shows (then with no facts until a review happens again). Facts: `Last` (the agent that asked), then `Result`
  (`Passed`, `Changes needed` or `No result`) when the newest seen review is
  done, then `Model` (short name) when the device may see models. They are of the
  newest review only, never the result of the one before. A review line
  between Reviewer and a model is shown as Reviewer to/from the model; the agent
  is not named in that line. The agent-visibility rule is the same as for other
  pulses: an agent that is off or belongs to somebody else leaves no Reviewer
  node, no line and no model light.
- Models (`model:<name>`) only with the right `activity:read`, off by default:
  each one asked in the last hour, or the newest model of its agent and route
  for an agent the owner shows, at most twelve, with the number of answers and
  for the gateway the provider. The stay rule counts the `session` and `''`
  routes only when the device holds `sessions:read`, the permission an answer in
  a coding session needs; a device without it sees neither such a model's node
  nor its last time. The gateway and review routes are not gated. A model whose
  last answer is older than the hour stays while its agent is shown, with
  `No answers in the last hour`; it leaves when the owner hides it or its agent
  is switched off or stopped. A
  request through the LLM gateway is a
  `request` and an `answer`; one that failed or broke off has no `answer`. An
  answer in a coding session is one `exchange` from `session:<id>` through the
  model and back; it needs `sessions:read` too. A model's name is short ("Opus",
  "qwen3"), and keeps its tag or its whole id where two would look the same.
  Embeddings are not shown yet. A model of a coding session that has no agent
  linked to it is listed with no agents, so its owner can still switch it off.
- An agent is named only when its owner switched it on (below). A message is
  shown when at least two such agents are in its thread; `about` is the
  name of that thread, at most 48 characters. It stays closed when another
  person or somebody else's agent is in the thread or is named, and when the
  bus cannot describe the thread. An agent alone with its
  owner is a private talk. The owner's agents that are not switched on, or
  stopped, are left out, with all they write, and hide nobody else; a name the
  registry does not know closes the thread when it wrote there in the last 30
  days, or when that cannot be found out. Who is in the thread now counts for its
  earlier messages too.
- A thread can list an agent by its handle or by an older id. It counts when
  exactly one active agent of the owner has that handle.
- It is for the author of the message it answers and for the agents named in its
  first line. With neither it goes to `a2a` only.
- Memory is noted only when the agent itself asks or saves with its own token. A
  person or the host token that looks into it, or writes for it, is no activity.
- The bus is read only while a device asks, and nothing of it is stored.
- The bus stores every message in the memory, so each message that is told is
  followed by one `save` from `a2a` to `memory`, whoever reads it.
- `shown` lists the agents that are switched on. It is missing while the owner
  never used the switch: a device then goes on as before. When it is there, a
  device draws no agent that is not in it. Sessions that belong only to agents that are off are left out too,
  and a message to such an agent alone is not told at all.

`GET /api/activity/agents` lists the signed-in person's active agents as
`{"agents": [{"canonical_id", "name", "shown"}]}`; `PUT
/api/activity/agents/{canonical_id}` `{"shown": true}` switches one. Session
cookie and CSRF token only, no admin bypass: agents, devices and the host token
are refused, somebody else's agent is `404`. All agents are off until then. Each
change is written to the governance trace. The switch stays on this controller:
it is not in a registry export.

`GET /api/activity/model-switches` lists, for the signed-in person, every model that one
of their own active agents used in the last 30 days or that has a stored switch:
`{"models": [{"model", "name", "shown", "agents": [names of the owner's agents that used it]}]}`, sorted by name.
`PUT /api/activity/model-switches/{model}` with `{"shown": true|false}` flips one switch.
Same dependency as the agents route: session cookie and CSRF token only, no admin
bypass: agents, devices and the host token are refused, a model that is not in
the list is `404`. A model without a row counts as shown, so nothing changes for
anybody who touches no switch. Each change is written to the governance trace and
stays on this controller.
