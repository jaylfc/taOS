### Fixed
- Doc-gate "apps" rule no longer fires on nested files inside existing apps (e.g. `ProjectsApp/ProjectLists.tsx`); narrowed `when_changed` globs to app entry points only (`*.tsx`, `*.ts`, `*/index.tsx`, `*/index.ts`).
