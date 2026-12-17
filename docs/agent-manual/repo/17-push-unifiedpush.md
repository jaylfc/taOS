# Push: UnifiedPush distributor configuration

<!-- How taOS wires the UnifiedPush sender for Android push, and the one env
var that turns it on. NOT compiled into the agent manual (it is at its size
limit); read it in the repo, the way mobile/15-mobile.md is. -->

taOS sends Android push through the UnifiedPush protocol: each device carries a
distributor endpoint URL as its push token, and the controller POSTs the
notification payload to it.

## Sender selection

At startup the controller picks the sender from the environment:

- `TAOS_UP_DISTRIBUTOR_URL` unset -> the null sender. Android pushes are
  logged and dropped; iOS/APNs and web push are unaffected.
- `TAOS_UP_DISTRIBUTOR_URL` set to a valid `http(s)` URL -> the HTTP sender,
  which POSTs each payload to the device's distributor endpoint.
- `TAOS_UP_DISTRIBUTOR_URL` set to anything malformed or non-http(s) -> the
  null sender, with a warning logged. A bad config never crashes startup.

The selection lives in `unifiedpush_sender_from_env()` in
`tinyagentos/push/unifiedpush.py` and is wired in `create_app()`. It mirrors
the APNs sender's env-driven selection (`apns_sender_from_env`, `TAOS_APNS_*`).

## Notes

- The sender validates each distributor URL at send time (SSRF guard: private
  LAN addresses are allowed, loopback is not), so the configured URL is a
  capability switch, not a per-device allowlist.
- The HTTP sender owns its `httpx` client and closes it on app shutdown.
- This is the S2 remainder of jaylfc/taOS#2128; before it, the null sender was
  wired unconditionally and Android push never left the controller.