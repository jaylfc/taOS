### Added
- Task priority aging in the resource scheduler: BACKGROUND and BATCH tasks gain +1 effective priority per aging interval (default 30 s), capped one level below INTERACTIVE_AGENT, preventing starvation. `ResourceRef.max_wait_ms` is now enforced as a deadline hint for queue waiting with fallback routing.
