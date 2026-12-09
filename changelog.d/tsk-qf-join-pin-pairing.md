### Added
- Join pairing is a real round-trip: joining a controller now runs the manual-PIN pairing (this machine shows its code, the owner approves it in taOS > Cluster > Add worker), claims a signing key, and registers the machine as a worker (item 4).
- New GET /api/setup/first-run/join/status polls the pairing; POST /api/setup/first-run/join returns the pairing code and worker identity.
- A pending pairing resumes after a restart: GET /api/setup/first-run reports it and the Setup app returns to the join page.
