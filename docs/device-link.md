# Device link: mirroring between your own controllers

A person's controllers (for example the Orange Pi, the desktop and the phone) can be linked so that notifications raised on one also appear on the others, and so that dismissing one clears it everywhere. Nothing goes through taos.my; each controller talks directly to the others over the existing network.

## Linking two controllers

1. On the first controller, a signed-in owner creates a link bundle (`POST /api/settings/device-link/bundles` with the controller's own address as `base_url`). The bundle is signed by that controller's key and holds a single-use bootstrap token that expires after 10 minutes.
2. The person moves the bundle to the second controller and redeems it there (`POST /api/settings/device-link/peers` with `bundle` and `my_base_url`). Both controllers generate their own bearer tokens; nobody types a secret.
3. A new link starts with every toggle off. The owner turns on `send_enabled` and `receive_enabled` on each end (`PATCH /api/settings/device-link/peers/{peer_did}`).

Rules the controller enforces:

- A device id is derived from its signing key (`dl-` plus a hash of the public key) and is checked against the key at link time.
- A link is never silently replaced. To re-link, remove the old link first.
- A controller cannot link to itself, and a bundle works once.
- A peer address is only `scheme://host[:port]`. It must not point at the same machine. Plain http is accepted only for tailnet addresses (`*.ts.net`, 100.64.0.0/10, fd7a:115c:a1e0::/48); anything else needs https.
- Every signed request names the controller it is for; a request signed for another controller is refused.
- Inbound notification fields are length-limited and timestamps are clamped to the last 7 days up to one minute ahead.
- Unauthenticated floods from one address are answered with 429 after 30 refusals a minute.

## Who may manage links

Only a signed-in owner session reaches `/api/settings/device-link/*`. Per-agent local tokens, the host local token, registry tokens and device bearers get 403 on every one of these routes. Agents therefore have no path to create, enable, repoint or remove a link; a person does it in Settings.

## CLI

`python -m tinyagentos.device_link_cli` works against the same routes and needs a signed-in session: set `TAOS_SESSION_FILE` to a file holding the session cookie value and the CSRF token on two lines. Tokens and bundles are read from files or stdin, never from arguments.

## Wire routes

`POST /api/device-link/v1/notifications` and `POST /api/device-link/v1/notifications/state` take a signed envelope (`ver`, `alg`, `domain`, `sender_did`, `recipient_did`, `ts`, `nonce`, `payload`, `sig`) plus the paired bearer token. Every wire route is declared in `tinyagentos/device_link_wire.py`, which authenticates it before the handler runs; a route that is not declared there is refused.

## Answering decisions from another device

A pending decision on the origin controller is mirrored as a card to the owner's linked devices. The person can answer it from any of them (`POST /api/settings/device-link/decisions/answer` on the answering device, which signs the answer and sends it to `POST /api/device-link/v1/decisions/answer` on the origin).

- Answering is a separate toggle per link, `answer_enabled`, off by default and set by the owner on the origin controller. Turning it off stops answers at once without removing the link. Only a signed-in owner session on the answering device can send an answer, and only for a link that belongs to that owner.
- Lock state belongs to the answering controller. It signs its own `lock_session_id` and `unlocked_at_ts` from the handset's console lock state and refuses to sign while the screen is locked or the last unlock is older than 60 seconds. The request body never carries lock state. The origin refuses an unlock time in the future or older than 60 seconds, and a `lock_session_id` below the last one it accepted from that device.
- Cards that must be answered at a signed-in screen (`memory_store_convert`) are refused over a device link. A decision that belongs to someone else answers exactly like a missing one.
- Answer shapes are checked first: the answer must be a string, number, boolean or a list of those; `other_value` and `note` must be strings of at most 2000 characters. A bad shape is a 400 with an audit row.
- Responses to the answering device carry a fixed error code only, never the origin's text or a network error message.
- Every answer attempt is one row in the append-only audit (`GET /api/settings/device-link/audit`; a person sees the rows for their own devices). Refusals that happen before a paired device is identified are recorded as `unauthenticated`, rate limited per client and capped at 5000 rows. The answer text is never stored.
- A peer that is revoked (`POST /api/settings/device-link/peers/{peer_did}/revoke`) stops answering immediately. A failed signature never revokes.
- Decisions with no owner are never mirrored.
