### Fixed
- Root-logger restore between tests is now order-independent: the save/restore logic lives in two helpers in tests/conftest.py, the restore uses setLevel() so child loggers drop their cached level verdict, and the env-var tests use monkeypatch instead of os.environ.
