### Fixed

- **CI data-guard hook no longer masks worker failures (#2044)**: the pytest data-guard plugin's `pytest_testnodedown` read `node.workeroutput` unguarded. Under xdist, a worker that crashed before publishing its output has no `workeroutput` attribute, so the controller-side hook raised `AttributeError` and hid the real worker failure. The hook now tolerates a node without `workeroutput` (or one lacking the `data_mutations` key) and collects nothing in that case, so the underlying crash surfaces instead of being masked.
