### Fixed

- A worker's `hardware.gpu` is now the primary COMPUTE card, not the first GPU
  by PCI address. On a mixed machine (an Intel iGPU at `0000:00:02.0` plus an
  NVIDIA discrete card) `detect_hardware` used to pick `all_gpus[0]`, and the
  probe sorts by PCI address, so the iGPU won and every reader of
  `hardware["gpu"]` (hardware tier id, VRAM accounting, GPU type, the scheduler,
  A2A lease callers) mis-tiered the worker as iGPU-class. A new `primary_gpu`
  helper picks the card that can run compute (`cuda`/`rocm`, or Apple Silicon)
  over one that cannot, then the larger `vram_mb`, then the existing list order,
  and `detect_hardware` uses it for `gpu=`. The controller also normalises a
  worker's stored hardware on register, heartbeat and database load, so a worker
  that has not upgraded yet and still sends the iGPU as `gpu` is corrected on
  ingest instead of being mis-tiered until it upgrades. (tsk-m3lqio)
