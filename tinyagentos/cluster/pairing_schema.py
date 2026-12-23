"""Tables of the cluster pairing store."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS cluster_pairings (
    name                TEXT NOT NULL UNIQUE,
    signing_key         BLOB,
    pending_code_hash   TEXT,
    pending_url         TEXT,
    pending_platform    TEXT,
    pending_ts          REAL,
    claim_attempts      INTEGER NOT NULL DEFAULT 0,
    confirmed           INTEGER NOT NULL DEFAULT 0,
    created_ts          REAL,
    confirmed_ts        REAL,
    blocked             INTEGER NOT NULL DEFAULT 0,
    revoked             INTEGER NOT NULL DEFAULT 0,
    -- 'device' for a taOSusb board paired over BLE, 'worker' otherwise.
    -- Bound to the key at issuance: a device's own signed requests can never
    -- promote it to a worker (routes/cluster.py register_worker).
    kind                TEXT NOT NULL DEFAULT 'worker',
    -- The signed-in admin who confirmed or added this pairing.
    paired_by           TEXT NOT NULL DEFAULT ''
);

-- Manual (free-tier) pairing: the admin authorises a {url, code} pair in the
-- Cluster app BEFORE the worker is known by name, so this table is keyed by the
-- code hash, not the worker name. The worker then polls manual_claim with the
-- same code; that mints the key into cluster_pairings for its name and returns
-- the admin-supplied url as the authoritative address. Single-use, short TTL.
-- Single-use is enforced by DELETE-on-claim (not a consumed flag) so a claimed
-- or expired authorisation leaves no stale signing key at rest in the table.
CREATE TABLE IF NOT EXISTS cluster_manual_pairings (
    code_hash    TEXT PRIMARY KEY,
    url          TEXT NOT NULL,
    signing_key  BLOB NOT NULL,
    created_ts   REAL NOT NULL,
    paired_by    TEXT NOT NULL DEFAULT ''
);
"""
