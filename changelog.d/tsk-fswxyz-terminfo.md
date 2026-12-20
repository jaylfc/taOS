### Fixed

- App groups, agent containers and taOS OS images now install ncurses-term, so common terminals (foot, kitty, alacritty, wezterm, xterm-256color, tmux) are known inside guests.
- Agent terminal shells check the guest's terminfo with infocmp and fall back to xterm-256color with a one-line notice when the host TERM is unknown.
