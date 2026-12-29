### Fixed

- GPU lease admission no longer counts a swappable resident engine's memory as
  used. A card whose memory is held by a resident engine taOS could unload (an
  exclusive or default gpu_engines entry with an engine-ctl) now admits an honest
  VRAM claim "with swap" instead of answering 409, so holders no longer have to
  lie with vram_mb: 1. The claim names the engine the queue would unload in
  swap_engine and the card it resolved to in device; the claim itself unloads
  nothing (the queue does that on dispatch). A card held by another lease, or by
  an engine taOS cannot unload, is still refused.
- The swap admission only frees a card an engine actually lives on: an engine
  entry with no worker field is the controller's own, so it is swappable only on
  the controller's card, never on a remote worker's. And only the memory the
  engine really holds is reclaimable (its stated or measured resident figure);
  memory another program holds is not, and an engine with no known resident
  figure is refused rather than assumed to free the whole card.
