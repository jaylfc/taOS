### Fixed

- Lazy lifecycle wrapper now applies to whisper only; llama-cpp runs in router
  mode and is always-on by design (keep_alive_minutes: 0, no lazy block).
