```text
REPRODUCE (red, before fix):
$ uv run --group dev pytest tests/test_handover.py -q

F                                                    [100%]
=================================== FAILURES ===================================
____ TestControllerHandover.test_start_first_handover_no_refused_connection ____

...
E           AssertionError: old controller did not exit after handover

tests/test_handover.py:145: AssertionError
=========================== short test summary info ============================
FAILED tests/test_handover.py::TestControllerHandover::test_start_first_handover_no_refused_connection
1 failed in 26.96s
```
