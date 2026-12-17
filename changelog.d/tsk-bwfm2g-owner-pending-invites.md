### Fixed

- **Fix-forward #4543: bot-review-gate green on non-admin owners' pending-agents invites (tsk-bwfm2g)** — PR #4543 adds GET /api/agents/invites/pending/mine so non-admin owners see their own agents' pending invites; all backend and frontend tests pass, but the bot-review gate was stuck red on a CodeRabbit rate-limit stub. This fix-forward re-commits on top of exec/tsk-zagvqo with the RED-FIRST proof (tests red before the fix, green after) and a pre-fix empty-list assertion in test_pending_mine_returns_owners_invites, so a re-run of the head triggers a fresh CodeRabbit review.
