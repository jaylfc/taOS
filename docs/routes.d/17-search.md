# Platform search

Results are limited to the signed-in person (`tinyagentos/routes/search.py`):

| Caller | Agents | Agent messages | Shared folders |
|---|---|---|---|
| admin session, host token, single-password owner | all | all | all |
| member session | own, plus agents shared with them | sent or received by an agent they own | folders one of their agents has access to |
| per-agent local token | itself | its own | folders it has access to |

Ownership is the registry's (`can_access_agent`). An agent shared with a member
is listed by name only; its messages and folders are not. A folder with no agent
assigned is found by admins only. Catalog apps are the same for everybody.
