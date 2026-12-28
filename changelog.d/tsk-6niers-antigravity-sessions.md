### Added

- Antigravity sessions now show the same as Claude Code sessions on your devices:
  whether the session is working or idle, what it does right now, which model
  answered, and, where you allow it, the messages of the session. The collector
  finds the conversation of a running `agy` by the lock it holds, and looks again
  each time, so a new or resumed conversation is followed. While tuiui does not
  know the state, it comes from the last line of the session's file; a line older
  than 30 minutes shows as unknown. As before, only the state, the activity word,
  the model's name and the times leave the machine without being asked.
