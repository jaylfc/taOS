# taOS skills over MCP

A deployed agent gets its assigned taOS skills as ordinary tools in its own
framework, through an MCP server the controller runs.

- Endpoint: `POST /mcp/agent` on the controller (MCP streamable HTTP, JSON replies, stateless).
  Methods: `initialize`, `ping`, `tools/list`, `tools/call`, and the `notifications/*` clients send.
  `GET` and `DELETE` answer 405 (no server-initiated stream, no session).
- Credential: the agent's own gateway key (the same `sk-` key it uses for the model gateway) as
  `Authorization: Bearer`. Only a key of kind `agent` is accepted. A revoked, expired or unknown
  key, a signed-in session and the host token all get 401.
- Tool list: the skills assigned to the agent the key is bound to, the same list as
  `GET /api/skill-exec/tools`. An agent never sees another agent's skills.
- Calls: `tools/call` runs `routes.skill_exec.run_skill`, the code behind
  `POST /api/skill-exec/{skill}/call`, so the assignment check, the execution policy gate and
  the receipts are the same as on the HTTP route.

## chat_ref is the controller's job

`generate_image` is not shown a `chat_ref`. The controller records which message each agent is
answering from the moment it dispatches the message until the agent's final reply (oldest
unfinished message first; an entry with no final reply expires after 30 minutes), and fills
`chat_ref` from that. If the model passes one anyway it must be a channel the agent is a member
of, otherwise the call is refused and nothing is queued.

With `TAOS_GPU_QUEUE=on`, `generate_image` returns `{success, job_id, status, message}` at once
and the broker posts the finished image into the channel, so the agent's turn can end while the
job runs. With the queue off it is the old blocking tool and nothing is posted for it.

## Which frameworks get the entry

| Framework | MCP over HTTP | taOS writes the entry |
| --- | --- | --- |
| hermes | yes (`mcp_servers.<name>.url` + `headers`) | yes, `install_hermes.sh` at deploy |
| other frameworks | not checked for this change | no |

Only Hermes is wired. Writing a config shape that has not been verified against the framework's
own docs and a running agent could break an agent that works today, so the others are left until
each is checked. Hermes block, written into `/root/.hermes/config.yaml`:

```yaml
mcp_servers:
  taos:
    url: http://127.0.0.1:<controller port>/mcp/agent
    headers:
      Authorization: Bearer <the agent's gateway key>
```

The URL is the controller as the agent already reaches it (`TAOS_BRIDGE_URL`). Other entries
under `mcp_servers` are left alone. Hermes names the tool `mcp_taos_generate_image` for the model.
An agent deployed before this change picks the entry up when its install script runs again.
