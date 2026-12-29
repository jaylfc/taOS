# Trace failures

<!-- Not numbered on purpose: the compiled docs/routes.md is at its size limit. Route module `tinyagentos/routes/trace.py`, engine `tinyagentos/trace_failures.py` -->

`GET /api/trace/failures` groups the failures of every agent the caller may read, so the same
failure is one line with a count. CLI: `taosctl observatory failures` with the same filters, and `--json`.

| Parameter | What |
| --- | --- |
| `agent`, `kind` | Only this agent, only this kind of event |
| `since`, `until` | Unix seconds, both included. The CLI also takes an age: `30m`, `12h`, `7d` |
| `cursor` | `next_cursor` of the answer before, with the same filters |

```json
{"groups": [{"kind": "error", "tool": null, "text": "connect to <addr> timed out after <n> ms",
             "count": 10, "agents": ["ann", "bob"], "first_seen": 1798040000.0,
             "last_seen": 1798050900.0, "examples": ["5f0c", "61aa", "77b1"]}],
 "complete": false, "stopped": "files", "next_cursor": "WyIyMDI2...",
 "unreadable": [{"agent": "ann", "bucket": "2026-12-23T10", "source": "db", "error": "file is not a database"}]}
```

- **A failure** is what the search calls one: an `error` event, a `tool_result` with
  `success: false`, an `llm_call` with `status: failure` -- one function decides
  (`tinyagentos/trace_rules.py`).
- **Grouping** is by kind, tool and a cleaned text: numbers, ids, paths, times and addresses in
  the failure's words are replaced by `<n>`, `<id>`, `<path>`, `<time>` and `<addr>`, so copies
  that differ only in those parts are one group. Per group: `count`, `agents`, `first_seen`,
  `last_seen` and up to 3 example ids; the full events stay behind the per-agent route.
- **`key`** is the sha256 of the group's full cleaned text: a short, stable identity of the cleaned text, not of the group -- the same text under another kind or tool has the same `key`. Callers merging pages merge on `kind`, `tool` and `key` together, as `taosctl` already does, however long the failure itself was.
- **Access** is that of `GET /api/agents/{name}/trace`, asked for each agent. Agents the caller
  may not read are left out without a word; naming one in `agent` is a `403`.
- **`complete: false`** means the scan stopped early -- `stopped` says why: `files` (200 files
  opened) or `time` (2 seconds). The groups of such an answer count only the stretch it read;
  go on with `next_cursor` and add the counts up. The CLI does this and prints the whole window.
  A bucket is read whole or not at all, so no failure is counted twice and none is lost.
- **`unreadable`** lists files that could not be read, as in the search. Events kept only in the
  JSONL files are counted too, once.
- **Still being written**: counts for a window that is still being written can change on the next read.
