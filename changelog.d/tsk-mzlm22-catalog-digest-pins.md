### Fixed: Supply-chain pins for catalog installs

- Catalog-sourced Docker installs now require a digest-pinned image reference
  (``repo@sha256:...``); tag-only refs are rejected.
- Catalog-sourced pip installs now require ``--require-hashes``.
- Custom/unlisted installs may skip pins only after an explicit consent prompt
  via the ``{"consent\": true}`` request body field.
- Store install route (`POST /api/store/install-v2`) enforces the above via
  a ``needs_pin_consent`` 412 response for custom installs without consent.
