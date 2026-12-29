### Fixed

- GPU lease admission no longer counts a swappable resident engine's memory as
  used. A card whose memory is held by a resident engine taOS could unload (an
  exclusive or default gpu_engines entry with an engine-ctl) now admits an honest
  VRAM claim "with swap" instead of answering 409, so holders no longer have to
  lie with vram_mb: 1. The claim names the engine the queue would unload in
  swap_engine and the card it resolved to in device; the claim itself unloads
  nothing (the queue does that on dispatch). A card held by another lease, or by
  an engine taOS cannot unload, is still refused.
