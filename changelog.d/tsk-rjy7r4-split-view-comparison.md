---
categories:
  "Added":
    - "Chat split-view agent comparison (taOS #137, tsk-rjy7r4). The Messages
      app gains a comparison mode: a toolbar toggle opens a side-by-side view
      that fans one shared prompt out to 2-4 agents in parallel (client-side
      fan-out via the new desktop/src/lib/compare.ts helper) and shows each
      agent's streaming response with a per-pane token count and latency.
      New CompareView component and use-compare-mode hook; no server fan-out
      endpoint and comparison sessions are not persisted, per the card scope."
---