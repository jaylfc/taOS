# taOS cryptosuite v2: key lists, the signing frame and the hybrid seal

Module: `tinyagentos/cryptosuite/` (import as `tinyagentos.cryptosuite`).
Vectors: `tests/vectors/cryptosuite/` (`vectors.json`, pinned by `SHA256SUMS`).

This is the one format for every key list, signature and sealed box that
device roster, relay, face-link, hub and role-ledger code builds on. Those
consumers adopt these shapes byte for byte. A consumer that needs a change
proposes it here, with vectors; no consumer forks a shape.

The module is pure functions: no routes, no storage, no network. Nothing in
taOS calls it yet.

## 1. Rules that do not bend

- **Agility with no downgrade lever.** Every key carries an algorithm id and every
  signed object carries `v`. The minimum version (`MIN_FORMAT_V = 2`), the
  algorithm registry, the kind registry and the per-device-kind table are
  compiled constants in `registry.py`. Nothing is read from configuration, the
  environment or a server. Changing a row is a code change.
- **Unknown means refuse.** An unknown algorithm, suite, kind, field or version
  is refused with a clear error. It is never skipped.
- **All keys sign; all signatures must verify.** A signature list is accepted
  only when it holds exactly one valid signature from every signing key of the
  signer's set, in `kid` order. A missing, extra, unknown or reordered signature
  is refused. Nothing is optional: a key is either in the set or not.
- **Every signature binds a kind.** There is no raw sign call. Every signature
  covers `"taos/sig/v2" 00 kind 00 payload`.
- **Hybrid sealing only.** There is one sealing suite. It is hybrid, and the
  classical and post-quantum halves are never used alone.
- **Fail at start.** Importing the package does a real seal and open with the
  hybrid KEM. It raises `CryptosuiteUnavailable` if the installed `cryptography`
  library cannot do this.
- **Library primitives only.** Every primitive comes from `cryptography`.
  The module itself adds only byte and integer input checks.

## 2. Algorithm registry

| `alg` | `use` | Public key | Signature / ciphertext | Rules |
|---|---|---|---|---|
| `ed25519` | `sig` | 32 | 64 | RFC 8032 pure. Refuses S >= L, non-canonical point encodings (y >= p, or x = 0 with the sign bit set) for A and R, and the eight small-order public keys. |
| `ecdsa-p256-sha256` | `sig` | 65, SEC1 uncompressed (`04` X Y), on the curve | 64, raw `r` then `s`, big-endian | 1 <= r, s < n. High-S is ACCEPTED, because secure chips and WebCrypto do not normalise. So a signature is never used as an identifier. |
| `ml-dsa-65` | `sig` | 1952 | 3309 | FIPS 204 pure, EMPTY context. Hedged or deterministic signatures are both accepted. |
| `xwing-d06` | `kem` | 1216 (ML-KEM-768 1184, then X25519 32) | 1120 | Used only through the sealing suite. The ML-KEM key is checked for validity when it is accepted. |

Ids are never redefined. A later X-Wing draft or the final RFC gets a NEW id.

## 3. Key entry, key set, ids

    key entry : {"alg":"ed25519","custody":"os","kid":"k1_...","pub":"<b64url>","use":"sig"}
    key set   : {"keys":[ ...entries... ],"v":2}
    signature : {"alg":"ed25519","kid":"k1_...","sig":"<b64url>"}

- `custody` is one of:
  - `hw`: a non-exportable hardware key;
  - `os`: an OS keystore or a 0600 file;
  - `page`: a WebCrypto key held by a served page.

  `custody` is a declaration, not an attestation. It sits inside `ksid`, so it
  cannot be changed after endorsement.
- Entries are sorted by (`use`, `alg`), one per `alg`. A set has exactly one
  classical signing key (`ed25519` or `ecdsa-p256-sha256`), at most four keys
  and at most 8 KB.
- `kid` = `"k1_"` + lower-case unpadded base32 of
  SHA-256(`"taos/kid/v1"` 00 alg 00 raw public key). The algorithm is inside
  the hash.
- `ksid` = `"ks1_"` + the same encoding of
  SHA-256(`"taos/ksid/v1"` 00 TCJ2 bytes of the set). It names the whole set,
  so dropping, relabelling or re-declaring any member changes it.
- Base64url is unpadded and canonical: the unused bits must be zero.

## 4. Canonical bytes (TCJ2)

TCJ2 is UTF-8 JSON with no whitespace, keys sorted bytewise and no duplicate
keys.

- **Types:** object, array, string, integer. No float, bool or null.
- **Integers:** within +/- (2^53 - 1), with no leading zeros and no `-0`.
- **Keys:** match `[a-z0-9_]{1,32}`.
- **String values:** printable ASCII 0x20..0x7E without `"` or `\`, so no
  encoder ever needs an escape.
- **Human text:** never enters signed bytes raw. If it must be signed, it goes
  in as base64url of its NFC UTF-8.

Decoding is strict: parse, re-encode, and require byte equality with the
input.

**The exact signed bytes travel and are stored**:

    {"signed":"<b64url of TCJ2 bytes>","sigs":[ ...sorted by kid... ]}

A verifier works in this order:

1. size limits;
2. strict-parse the received bytes;
3. re-encode and require equality;
4. find the signer's key set (from the pinned log, or the embedded set for
   `device.possess`);
5. verify every signature over the frame of the RECEIVED bytes;
6. field and policy checks.

## 5. Signing frame and kinds

    to_sign = "taos/sig/v2" 00 kind 00 payload

Every signed TCJ2 object carries `v`, `kind`, `by_ksid` and `sig_kids`.
`kind` must equal the frame's. `by_ksid` names the signer's set
(`cosigned_by_ksid` in `device.removed`). `sig_kids` lists every signing key of
that set.

| Kind | Payload | Who may sign |
|---|---|---|
| `device.possess`, `device.endorse`, `device.remove_request`, `device.removed`, `device.rotate` | TCJ2 | roster keys (`os`/`hw`) |
| `token.request`, `token.issuer`, `payload.sign`, `face.exchange`, `face.keys.update` | TCJ2 | roster keys |
| `channel.auth.v3` | binary transcript | roster keys and engine-list `page` keys |
| `ledger.entry` | TCJ2 | roster keys of `desktop` and `server` devices only |

The server markers `account.first_device`, `account.recovery` and
`account.remove` are unsigned. They are never signed and are never counted as
endorsements.

## 6. Compiled device-kind table

| Device kind | Classical key | `ml-dsa-65` | KEM | Where |
|---|---|---|---|---|
| desktop, laptop, server, kiosk | `ed25519`, `os` | required | required | account roster |
| phone | `ecdsa-p256-sha256`, `hw` | allowed (added later by rotation) | required | account roster |
| phone on a Linux base | `ed25519`, `os` | required | required | account roster (same row as a desktop) |
| watch | `ecdsa-p256-sha256`, `hw` | absent | required | account roster |
| web | `ecdsa-p256-sha256`, `page` | absent | allowed | a streaming engine's own device list ONLY |

Page-held keys are never account roster members, and they may sign only
`channel.auth.v3`.

A rotation may replace a key within an algorithm and may add ML-DSA. It may
never drop a signature class (classical, post-quantum), change the classical
algorithm, or drop the KEM (`check_rotation`).

## 7. Roster statements (shapes only)

Every signed statement carries `v`, `kind`, `account_id`, `ts`, `by_did`,
`by_ksid` and `sig_kids`. Chained log entries (`device.endorse`,
`device.removed`, `device.rotate` and the three markers) also carry:

- `gen`: an integer that rises by one;
- `prev`: the lower-case hex SHA-256 of the previous entry's bytes. Entry 1 has
  64 zeros.

`check_chain` refuses rollback, a fork at the pinned gen, a gap and a stale
`prev`.

| Statement | Extra fields |
|---|---|
| `device.possess` (not chained, self-contained) | `device_id`, `install_id`, `device_kind`, `key_set`, `ksid`, and one of `request_id` / `ticket_id` |
| `device.endorse` | `device_id`, `install_id`, `device_kind`, `key_set`, `ksid`, `request_id`, `possess_hash` |
| `device.remove_request` (not chained) | `removed_did`, `removed_ksid`, `at`, `expires_at`, `nonce` |
| `device.removed` | the request's `removed_did`, `removed_ksid`, `at`, `expires_at`, `nonce`, plus `req_hash`, `cosigned_by_did`, `cosigned_by_ksid`, `cosigned_at`. `by_did`/`by_ksid` name the requester X; the co-signer Y signs. |
| `device.rotate` | `device_id`, `old_ksid` (= `by_ksid`), `key_set`, `ksid`, `possess_hash` |
| markers | `device_id`, `ksid` |

`req_hash` and `possess_hash` are SHA-256 of the other statement's exact signed
bytes. Signature bytes are never hashed into signed bytes and are never used
as ids.

## 8. Pairing MACs

    key_mac     = HMAC-SHA256(s, "taos/mac/v2" 00 "join.keymac"  00 TCJ2{account_id, device_id, device_kind, install_id, ksid, v:2})
    confirm_mac = HMAC-SHA256(s, "taos/mac/v2" 00 "join.confirm" 00 TCJ2{account_id, by_ksid, endorse_hash, gen, head, v:2})

`s` is the 60-bit pairing secret, keyed as its 8-byte big-endian form. The
server relays these MACs and cannot check them; clients must.

## 9. Sealing suite

`hpke-xwing-d06-hkdfsha256-a256gcm` is HPKE base mode with:

- the X-Wing KEM (ML-KEM-768 + X25519, HPKE KEM id 0x647a);
- HKDF-SHA256;
- AES-256-GCM.

The sealed output is `enc || ciphertext`. Plaintext is capped at 16 MiB and a sealed box at that plus 1136 bytes; larger data is chunked by the caller. All binding goes through
`info = "taos/hpke/v1" 00 purpose 00 context`, so a box sealed for one purpose
or context does not open as another.

The X-Wing private key is its 32-byte seed. SHAKE256(seed, 96) gives the
64-byte ML-KEM seed and then the X25519 private key, as in the X-Wing draft.
`external_xwing.json` holds the draft's keygen vectors and the HPKE-PQ draft's
X-Wing encryption vector. The tests check the library against both.

The `-d06` in the suite id is PROVISIONAL. It stays until the same vectors pass
in the JavaScript and Rust clients.

## 10. Vectors for other clients

`tests/vectors/cryptosuite/vectors.json` holds:

- per-algorithm keys, kids and signatures;
- negative encodings with stable error codes;
- TCJ2 accept and refuse sets;
- five roster key sets (including both phone shapes) and one engine-list key set, with their `ksid`;
- X-Wing key negatives (wrong length, invalid ML-KEM key, a bare X25519 key);
- frame separation by kind;
- a five-entry roster log (marker, two endorsements, a rotation, a removal) and
  the side statements;
- both MACs;
- an open-only sealed box.

Ed25519 and P-256 (RFC 6979) bytes are deterministic. ML-DSA signatures and the
sealed box are randomised, so a client verifies or opens them but does not
reproduce them.

To regenerate:

    python tests/vectors/cryptosuite/gen_cryptosuite_vectors.py

To compare without writing:

    python tests/vectors/cryptosuite/gen_cryptosuite_vectors.py --check

A copy in another repository must match `SHA256SUMS`.

Not included yet: the v1 to v2 upgrade statement. It is owed together with the
decision on existing v1 device rows.
