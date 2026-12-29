### Changed

- Native Projects, Files tab: nothing looks or works differently. Its list, breadcrumb, live folder, upload and
  document reader moved to a shared place (`native/apps/common/files`) so that the coming native Files app and this
  tab use the same parts. No settings, restarts or upgrade steps.
- For developers: an app takes the parts with `taos_apps_use_file_parts(<target>)` and `import Taos.FileParts 1.0`;
  the engines take a `location` (`workspace`, `agent:<name>`, `project:<slug>`) where they took a project slug.
