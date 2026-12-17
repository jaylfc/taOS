### Fixed

- Controller startup no longer mints a hub identity keystore just to advertise the mDNS discovery service. The fingerprint is now looked up only when a hub identity already exists, so a cold node publishes taos.local without the discovery service (workers fall back to manual URL entry) instead of writing a stray identity.json into the data directory; nodes with an identity still advertise their fingerprint as before.
