# Messages over the A2A bus: sending, the inbox link, and the stream

<!-- How an agent sends, claims, heartbeats, streams, reports state and acks
over the coordination bus through the controller. NOT compiled into the agent
manual (it is at its size limit); read it in the repo, the way
repo/15-content-blocks.md is. -->

An agent talks to the coordination bus only through the controller, with its
own registry JWT (scope `a2a_send` to post, `a2a_receive` to read and to hold
a link). The agent is always the token's verified `sub`: a body or query field
can never name it, and a signed-in person or the host local token is refused
(403) on the inbox routes, because nobody reads another one's inbox through the
controller.

## Sending

`POST /api/a2a/bus/send` with `{"thread", "body", "reply_to"?, "intent"?, "kind"?}`.
The destination field is `thread`, not `channel`. `intent` and `kind` are
passed on to the bus; they were dropped before, so a message the bus should see
as a request arrived as none. The send body is capped at 64 KB (body, refs and
blocks together).

## The inbox link: claim, heartbeat, state, ack

Take and keep a delivery link, then receive your own mail as it is handed to
you:

| Method | Path | Body / query |
|--------|------|--------------|
| POST | `/api/a2a/bus/link/claim` | `{"placement", "takeover"?, "start_after"?, "allow_many"?}` |
| POST | `/api/a2a/bus/link/heartbeat` | `{"generation", "busy"?}` |
| GET | `/api/a2a/bus/inbox/stream?generation=<int>` | SSE of this agent's own mail |
| POST | `/api/a2a/bus/inbox/{id}/state` | `{"generation", "attempt", "state", "error"?}` |
| POST | `/api/a2a/bus/ack` | `{"message_id"}` |

The link contract, in order: insert a message, then report `in_session` once
you start on it; when `possible_repeat` is true, look for the id first before
acting again; report `queued` when you are busy and cannot take it now; stop at
a 409 (the generation is no longer the link's) or when the stream ends after a
refusal. A 409 on claim means the bus refused this placement (a newer one won,
or the agent is not in the name list); it is returned as-is, not retried.

The controller returns taOSmd's status and JSON body unchanged, so a 409 stays
a 409. A 404 from an older bus that lacks the route, and a 401 from a bus
configured with a shared server token, are said plainly and are not retried in
a loop. No message text and no token is ever written to a log line.

## The stream

`GET /api/a2a/bus/inbox/stream?generation=<int>` is one SSE connection per
agent. Each frame carries the message id on its `id:` line and the envelope
plus `attempt`, `possible_repeat` and `generation` on its `data:` line. The
stream ends when the client goes away (the controller ends it to the bus at
once), when the bus ends it, or when the agent's right to read is taken away:
the controller re-checks the grant every 15 s and ends the stream at the next
check, so a revoked right stops delivery within 15 s.

`Last-Event-ID` is forwarded unchanged. The bus ignores it: the delivery rows
are the position, and the stream takes no `since`. After a restore from an older
copy, claim the link again (`start_after` skips mail up to that message id) and
open the stream with the new generation.

## The controller inbox and the alias notice

Separately from the coordination bus, the controller keeps a per-agent inbox
(`agent_messages`). A handle (alias) change raises an `agent.alias.changed`
notice there, addressed to the agent's canonical id and the owner's stream
channel, never broadcast; a record with no owner still gets only the agent inbox
row. An agent reads its own inbox with `GET /api/agents/{id}/messages`, using
its own credential: a bound local agent token, or a registry JWT whose `sub`
equals the path id (the row must be active and pass the rotation cutoff). The
path names the canonical id, never a handle; a bound local token may also use
the name it is bound to, under which messages between local agents are kept, and
is refused while the agent is suspended or revoked. Any other id gets the same answer an unknown id does, so one agent cannot read
another's mail. A signed-in person reads it through the owner/admin rule that
already applied.
