### Fixed

- Image Edit (the LaMa erase service): onnxruntime no longer sends usage
  telemetry to its maker. Recent onnxruntime releases turn telemetry ON by
  default (seen with 1.32.0 on Linux, the version taOS pins) and open an HTTPS
  connection as soon as a model is loaded. The service now sets
  ORT_DISABLE_TELEMETRY=1 before onnxruntime loads; a value you set yourself
  stays (set ORT_DISABLE_TELEMETRY=0 to keep the telemetry). Before this, the
  telemetry was on.
