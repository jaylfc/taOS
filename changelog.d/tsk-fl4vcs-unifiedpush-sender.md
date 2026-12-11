### Added

- tsk-fl4vcs (jaylfc/taOS#2128): the controller now wires the real
  UnifiedPush sender when `TAOS_UP_DISTRIBUTOR_URL` is configured, instead of
  the null sender unconditionally. The HTTP sender POSTs Android push
  payloads to each device's distributor endpoint; unset or malformed config
  degrades to the null sender with a warning (APNs and web push unaffected).
  Sender selection: `unifiedpush_sender_from_env()` in
  `tinyagentos/push/unifiedpush.py`; docs: `docs/agent-manual/repo/17-push-unifiedpush.md`.