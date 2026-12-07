### Fixed
- taos-shell-session supervisor now restarts supervised components after any exit including clean exits (status 0), with the existing back-off and give-up rules for crash loops; exit codes still logged; only an explicit stop ends supervision
