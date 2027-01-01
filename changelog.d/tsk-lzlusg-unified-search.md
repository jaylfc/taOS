---
categories:
  "Added":
    - "Unified search palette: Messages and Files categories (taOS #140, tsk-lzlusg).
      The desktop search palette (Ctrl+K / Cmd+K) now searches chat messages
      (via the new membership-scoped GET /api/search/messages, over the
      conversations you are a member of) and library files (via the new
      GET /api/search/files, substring over library item titles), joining the
      existing apps and memory results. Plain substring semantics for this
      slice. The shared result-row markup was extracted into a ResultRow
      component so the palette stays within its size budget."
---