RED test run (before fix) — `tests/test_controller_shutdown.py`:

```
tests/test_controller_shutdown.py::TestControllerShutdown::test_controller_exits_on_sigterm FAILED
tests/test_controller_shutdown.py:101: AssertionError: controller did not exit within 5s after SIGTERM
1 failed in 12.44s
```

GREEN test run (after fix) — `tests/test_controller_shutdown.py`:

```
tests/test_controller_shutdown.py ..                                                                   [100%]
2 passed in 19.57s
```
