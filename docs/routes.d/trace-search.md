# Trace search

<!-- Not numbered on purpose: the compiled docs/routes.md is at its size limit. Route module `tinyagentos/routes/trace.py`, engine `tinyagentos/trace_search.py` -->

`GET /api/trace/search?q=` finds what agents did, newest first, over every agent the caller may read.
CLI: `taosctl observatory search "text"` with the same filters, and `--json`.

| Parameter | What |
| --- | --- |
| `q` | Plain text, at most 500 characters. Every word must occur; quotes, `*` and `OR` have no meaning |
| `agent`, `kind` | Only this agent, only this kind of event |
| `errors_only` | Only failures: an `error` event, a `tool_result` with `success: false`, an `llm_call` with `status: failure` |
| `since`, `until` | Unix seconds, both included. The CLI also takes an age: `30m`, `12h`, `7d` |
| `limit` | Hits per page, 1 to 200, default 50 |
| `cursor` | `next_cursor` of the page before, with the same filters |

```json
{"hits": [{"id": "5f0c", "agent": "ann", "created_at": 1798050000.1, "kind": "tool_result",
           "tool": "grep", "model": null, "trace_id": "t1", "text": "grep: no such file", "failed": true}],
 "complete": false, "stopped": "files", "next_cursor": "WyIyMDI2...",
 "unreadable": [{"agent": "ann", "bucket": "2026-12-23T10", "source": "db", "error": "file is not a database"}]}
```

- **Access** is that of `GET /api/agents/{name}/trace`, asked for each agent. Agents the caller may not
  read are left out without a word; naming one in `agent` is a `403`. Audit rows (`external_write`,
  `local_fix`) reach only the person whose `user_id` they carry.
- **A hit is short**: `text` is at most 240 characters around the match. The whole event is behind the
  per-agent route.
- **`complete: false`** means there may be more: go on with `next_cursor` until it is `null`. `stopped` says
  why: `page` (the page is full), `files` (200 files opened) or `time` (2 seconds). A page that stopped for
  `files` or `time` can be empty.
- Hits are in one order over all agents. Only when a single hour has too many files for one request is that
  hour read agent by agent; each page is then still sorted.
- **`unreadable`** lists files that could not be read, for the stretch this page covers. `source` is `db`,
  `jsonl`, `late.jsonl` or `folder`.
- **What is searched**: the kind, the `error` column, and from the payload `text`, `content`, `tool`, `args`
  and `result`, for `error` events also `stage` and `message`. The JSONL files (events written while the
  database failed, or late) and buckets from before the text index are searched too. The messages and the
  response of an `llm_call` are not.
