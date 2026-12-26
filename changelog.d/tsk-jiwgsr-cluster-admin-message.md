### Fixed
- `taosctl cluster remove/revoke/block/unblock/drain/cancel-drain` now print an honest message to stderr and exit non-zero when the API returns 403, explaining that these actions require a signed-in admin person in the taOS desktop Cluster app and cannot be done from the command line.
