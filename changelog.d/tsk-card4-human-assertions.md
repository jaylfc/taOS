### Security

- A2A human assertions are now minted only for a human session: `POST /api/a2a/bus/human-assertion` refuses (403) per-agent and host local tokens, device bearers and registry JWTs. Assertions carry `sub` `human:<user_id>`, integer `iat`/`exp` (600 s, 900 s cap) and `aud` set to the configured bus id (`a2a.bus_id` or `TAOS_A2A_BUS_ID`); with no bus id the endpoint returns 503 and mints nothing. Human bus sends use `from` = `human:<user_id>` and forward the assertion. Legacy never-expiring assertions are refused.
- `GET /api/agents/auth-requests/{id}` now hands an accepted request's token over once: the first successful poll returns it, later polls return only status and canonical_id.
