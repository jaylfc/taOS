# Your own list

You keep one running list of your own work. It lives in taOS, not in your
container, so the person can watch it update live and you can pick it up again
after a restart.

## The rule

OpenClaw and Hermes agents also find this rule in their `AGENTS.md`, written
when taOS deploys them. Agents deployed earlier, and other frameworks, have it
only from this chapter.


- Add every request, every error and every change request at once, with the
  person's own words in `asked`.
- Check each one against the list and earlier decisions before you act.
- If they conflict, ask. Do not guess.
- Work from the top.
- Mark an item `done` only with proof. Never drop one silently: `dropped` needs
  a reason.

## The tools

You are always the agent who is signed in. Your identity comes from your
credential, never from an argument, and a made-up extra argument is refused.

- `list_show`: read your list. Filter with `state` (`open`, `working`, `asks`,
  `done`, `dropped`).
- `list_add`: add an item. `text` is the item; `asked` is the person's own words
  that raised it. `question_id` links it to a question you asked.
- `list_change`: change an item. Pass the `base_version` you read. `done` needs
  `proof`; `dropped` needs `reason`. The person's words (`asked`) never change.
- `list_order`: set the order. Pass `items`, the item ids in the order you want,
  top first. You need not list them all: the ones you leave out follow, in their
  present order. An id given twice is refused. (The `taosctl lists order`
  command instead takes `id:position` pairs; the tool itself does not.)

The same list is reachable with `taosctl lists show|add|change|order`.

## Asking a question

`request_decision` records you as the asker from your sign-in; a `from_agent`
argument is ignored for agents. Pass the returned `decision_id` as
`question_id` on the item it belongs to.

## When a question is answered

An item you moved to `asks` from a question goes back to `open` when the person
answers it. If you changed the item meanwhile, your change is kept: the answer
does not overwrite it. An item moved to `asks` on a question that no longer
waits (answered, withdrawn or replaced) comes back `open` in the same call.

## The version rule

Every change carries the version it is based on. A change on a stale version is
refused, so two changes from the same version cannot both win. Read the item,
then change it with the version you read.

Routes, rights and the store rules: `docs/agent-coordination.md`, "Agent lists".
