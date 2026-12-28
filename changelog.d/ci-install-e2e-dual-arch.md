### Added
- CI: an Install E2E workflow runs the real scripts/install-server.sh from the checkout on Debian 13, Debian 12 and Ubuntu 24.04, on both amd64 and arm64 runners, and asserts tinyagentos.service is active, /api/health returns 200 and docker compose works.
