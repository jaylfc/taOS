### Added

- **Scheduler: NPU runtime label `ez_rknn_async` (#61)** — the RK3588 NPU backend now advertises an async runtime identity: `backend_catalog.py` gains `BACKEND_RUNTIME_LABELS` / `runtime_label_for()` labelling the `rkllama` type, `BackendEntry.runtime_label` (surfaced through `to_dict()`) reports it on every catalog entry, and `BackendResourceShape.runtime_label` carries it on the shape returned by `make_rk3588_npu_shape`, so the core-aware scheduler and the catalog see the same `ez_rknn_async` label. Non-NPU backends and shapes carry no label and capability sets are unchanged.
