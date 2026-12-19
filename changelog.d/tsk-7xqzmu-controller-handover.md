### Fixed

- Start-first controller handover: an update restarts the controller without an agent-visible error. The new controller is started on the inherited listening socket and proven healthy on /api/health before the old one stops accepting and drains, so clients never see a refused connection during a restart. (Tests: tests/test_handover.py.)
