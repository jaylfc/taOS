---
categories:
  "Added":
    - "Library watched-folder ingestor (taOS #128, tsk-7tvmao). A new
      tinyagentos/library_watcher.py watches a configured folder and feeds new
      or changed files into the existing Library pipeline (create_item +
      run_pipeline) without an explicit /api/library/ingest call. Incremental
      reprocessing: only files whose size or mtime changed are (re)ingested.
      New config endpoints GET/PUT /api/library/watched-folder (admin) set the
      watched folder; the watcher starts on app lifespan and degrades silently
      when unconfigured. The search_knowledge agent tool is intentionally not
      built here (separate concern) and the ingest route contract is unchanged."
---